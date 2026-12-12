"""R6 A01 diagnostic accounting. No encoder launch or qualification authority."""
import hashlib
import json
import math
import sqlite3
import statistics
from contextlib import contextmanager

SOURCES = {
    'BBB360': 'd2d274b352bdf4284d79f20dd478c58f880c21a42eb05d4b1479701e0c2192fa',
    'Bigora': '558a6795ee384ce899980f5ca2aaa96a7fa07ff08aad6fc3ab0346a1c7579ec0',
}
ORDER = ('A', 'B', 'A', 'B', 'B', 'A', 'A', 'B')

def require(ok, message):
    if not ok:
        raise ValueError(message)

def sha(value):
    return isinstance(value, str) and len(value) == 64 and all(c in '0123456789abcdef' for c in value)

def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()

class Ledger:
    """Durable reservation consumes an attempt, even if launch/receipt is lost."""
    def __init__(self, path, plan):
        require(set(plan) == set(SOURCES), 'exact two tuning sources')
        for source, arms in plan.items():
            require(set(arms) == {'A', 'B'} and all(sha(v) for v in arms.values()) and arms['A'] != arms['B'], 'immutable arm manifest pins')
        self.plan = json.loads(json.dumps(plan))
        self.db = sqlite3.connect(path, timeout=10, isolation_level=None)
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.executescript('CREATE TABLE IF NOT EXISTS plan (id INTEGER PRIMARY KEY CHECK(id=1), pin TEXT NOT NULL); CREATE TABLE IF NOT EXISTS attempts (source TEXT, ordinal INTEGER, arm TEXT NOT NULL, manifest TEXT NOT NULL, PRIMARY KEY(source,ordinal)); CREATE TABLE IF NOT EXISTS terminal (source TEXT, ordinal INTEGER, status TEXT NOT NULL, receipt TEXT, PRIMARY KEY(source,ordinal));')
        with self.tx():
            self.db.execute('INSERT OR IGNORE INTO plan VALUES(1,?)', (digest(plan),))
            require(self.db.execute('SELECT pin FROM plan').fetchone()[0] == digest(plan), 'plan drift')

    @contextmanager
    def tx(self):
        self.db.execute('BEGIN IMMEDIATE')
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def reserve(self, source, arm, manifest):
        with self.tx():
            require(source in SOURCES and arm in ('A', 'B') and manifest == self.plan[source][arm], 'source/arm drift')
            total = self.db.execute('SELECT count(*) FROM attempts').fetchone()[0]
            n = self.db.execute('SELECT count(*) FROM attempts WHERE source=?', (source,)).fetchone()[0]
            require(total < 16 and n < 8, 'budget exhausted')
            require(self.db.execute("SELECT count(*) FROM attempts a LEFT JOIN terminal t USING(source,ordinal) WHERE t.status IS NULL OR t.status!='PASS'").fetchone()[0] == 0, 'pending or failed attempt: HOLD')
            require(arm == ORDER[n], 'prospective order')
            self.db.execute('INSERT INTO attempts VALUES(?,?,?,?)', (source,n,arm,manifest))
            return n

    def finish(self, source, ordinal, status, receipt=None):
        require(status in ('PASS','FAIL','ABORT') and (sha(receipt) if status == 'PASS' else receipt is None or sha(receipt)), 'terminal receipt')
        with self.tx():
            require(self.db.execute('SELECT 1 FROM attempts WHERE source=? AND ordinal=?', (source,ordinal)).fetchone(), 'no reservation')
            require(not self.db.execute('SELECT 1 FROM terminal WHERE source=? AND ordinal=?', (source,ordinal)).fetchone(), 'already terminal')
            self.db.execute('INSERT INTO terminal VALUES(?,?,?,?)', (source,ordinal,status,receipt))

    def rows(self):
        return self.db.execute('SELECT source,ordinal,arm,manifest,status,receipt FROM attempts LEFT JOIN terminal USING(source,ordinal) ORDER BY source,ordinal').fetchall()

    def close(self):
        self.db.close()

def interval_union(intervals):
    """Wall-clock union, not sum of concurrently executing intervals."""
    end = None
    total = 0
    for lo, hi in sorted(intervals):
        require(type(lo) is int and type(hi) is int and 0 <= lo <= hi, 'invalid interval')
        total += max(0, hi - max(lo, end if end is not None else lo))
        end = hi if end is None else max(end, hi)
    return total

def analyze(ledger, receipts):
    """Descriptive timing only. Caller supplies raw receipt readback, not assertions of product PASS."""
    rows = ledger.rows()
    require(len(rows) == 16 and all(row[4] == 'PASS' for row in rows), 'incomplete or failed budget: HOLD')
    require(len(receipts) == 16, 'exact receipt count')
    by_source = {source: [] for source in SOURCES}
    for source, ordinal, arm, manifest, _, pin in rows:
        r = receipts[(source,ordinal)]
        require(digest(r) == pin and r['manifest'] == manifest and r['source_sha256'] == SOURCES[source] and r['frames'] == 360, 'receipt identity')
        require(r['dual_decode_exact'] is True and r['resource_pass'] is True and r['released'] is True, 'correctness/resource HOLD')
        require(all(sha(r[k]) for k in ('ivf_sha256','recon_sha256','ledger_sha256','semantic_ledger_sha256')), 'output pins')
        require(all(type(r[k]) is int and r[k] > 0 for k in ('service_ns','encode_merge_ns','payload_bytes')) and r['service_ns'] >= r['encode_merge_ns'], 'timing/rate')
        require(type(r['y_psnr']) in (int,float) and math.isfinite(r['y_psnr']), 'quality')
        by_source[source].append(r)
    result = {}
    for source, rr in by_source.items():
        identities = {(r['ivf_sha256'],r['recon_sha256'],r['semantic_ledger_sha256'],r['payload_bytes'],r['y_psnr']) for r in rr}
        require(len(identities) == 1, 'same-strategy output drift: HOLD')
        from quality_tail import tail_compare
        pairs = []
        for i in (2,4,6):
            a,b = rr[i:i+2] if ORDER[i] == 'A' else rr[i:i+2][::-1]
            tail=tail_compare(a['frame_y_psnr'],b['frame_y_psnr'])
            require(tail['pass_tail'],'aligned-frame quality gate')
            pairs.append({'service_ratio':a['service_ns']/b['service_ns'], 'encode_merge_ratio':a['encode_merge_ns']/b['encode_merge_ns'],'quality_tail':tail})
        result[source] = {'pairs':pairs,'median_service_ratio':statistics.median(p['service_ratio'] for p in pairs),'median_encode_merge_ratio':statistics.median(p['encode_merge_ratio'] for p in pairs)}
    return {'sources':result,'physical_qualification':False,'formal_authority':False,'note':'descriptive paired ratios only; task/transfer/queue and raw receipt currentness still require evidence'}
