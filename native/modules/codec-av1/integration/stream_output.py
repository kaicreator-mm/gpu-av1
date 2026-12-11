"""D01 preparation: bounded sink for already committed native AV1 pictures.
No scheduler, reference ownership, encoding fallback or product authority.
"""
import hashlib
import json
import os
from pathlib import Path
import selectors
import struct
import subprocess
import time


def need(ok, msg):
    if not ok:
        raise ValueError(msg)


def digest_file(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def decode_digest(ffmpeg, path, decoder, limit, timeout, log):
    cmd = [ffmpeg, '-nostdin', '-v', 'error', '-xerror', '-threads', '1',
           '-c:v', decoder, '-i', str(path), '-map', '0:v:0', '-an',
           '-pix_fmt', 'yuv420p', '-fps_mode', 'passthrough', '-f', 'rawvideo', '-']
    h = hashlib.sha256(); count = 0; deadline = time.monotonic() + timeout
    with log.open('xb') as err, subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err) as proc:
        try:
            with selectors.DefaultSelector() as sel:
                sel.register(proc.stdout, selectors.EVENT_READ)
                while True:
                    left = deadline - time.monotonic()
                    need(left > 0 and sel.select(left), 'decoder timeout')
                    data = os.read(proc.stdout.fileno(), 65536)
                    if not data:
                        break
                    count += len(data)
                    need(count <= limit, 'decoder overflow')
                    h.update(data)
            need(proc.wait(timeout=max(0.001, deadline-time.monotonic())) == 0, 'decoder failed')
            need(count == limit, 'decoder extent')
        finally:
            if proc.poll() is None:
                proc.kill(); proc.wait()
    return h.hexdigest()


class StreamOutput:
    def __init__(self, out, *, width, height, fps, frames, packet_cap=12500, context=None):
        need(all(type(x) is int for x in (width,height,fps,frames,packet_cap)), 'integer scope')
        need(64 <= width <= 1920 and 64 <= height <= 1080 and width%2 == height%2 == 0, 'geometry')
        need(1 <= fps <= 60 and 1 <= frames <= 36000 and 1 <= packet_cap <= 16*1024*1024, 'budget')
        self.out = Path(out); self.out.mkdir(mode=0o700)
        self.path = self.out/'candidate.ivf'; self.frames = frames; self.n = 0
        self.frame_bytes = width*height*3//2; self.packet_cap = packet_cap
        self.context = json.loads(json.dumps(context, sort_keys=True, allow_nan=False))
        self.journal = hashlib.sha256()
        self.recon = hashlib.sha256(); self.keys = []; self.failed = False; self.sealed = False
        self.stream = self.path.open('xb'); self.ledger = None
        try:
            self.ledger = (self.out/'frames.jsonl').open('x')
            self.stream.write(struct.pack('<4sHH4sHHIIII',b'DKIF',0,32,b'AV01',width,height,fps,1,frames,0))
        except BaseException:
            self.abort(); raise

    def abort(self):
        self.failed = True
        self.stream.close()
        if self.ledger is not None:
            self.ledger.close()

    def append_committed(self, index, packet, recon, key, *, evidence=None):
        try:
            need(not self.failed and not self.sealed and self.n == index < self.frames, 'ordered committed frame')
            need(type(packet) is bytes and 0 < len(packet) <= self.packet_cap, 'packet cap')
            need(type(recon) is bytes and len(recon) == self.frame_bytes, 'reconstruction extent')
            need(type(key) is bool and (index != 0 or key), 'key identity')
            self.stream.write(struct.pack('<IQ',len(packet),index)); self.stream.write(packet)
            row = dict(index=index,key=key,packet_sha256=hashlib.sha256(packet).hexdigest(),
                       recon_sha256=hashlib.sha256(recon).hexdigest(),bits=8*len(packet))
            if evidence is not None:
                need(type(evidence) is dict, 'evidence type')
                row['evidence'] = evidence
            line = json.dumps(row, sort_keys=True, separators=(',', ':'), allow_nan=False)+'\n'
            need(len(line.encode('utf-8')) <= 65536, 'journal record budget')
            self.ledger.write(line); self.journal.update(line.encode('utf-8'))
            self.recon.update(recon)
            if key: self.keys.append(index)
            self.n += 1
        except BaseException:
            self.abort(); raise

    def seal(self, ffmpeg='ffmpeg', ffprobe='ffprobe', timeout=3600):
        try:
            need(not self.failed and not self.sealed and self.n == self.frames, 'complete stream required')
            need(1 <= timeout <= 14400, 'timeout budget')
            for f in (self.stream,self.ledger):
                f.flush(); os.fsync(f.fileno()); f.close()
            ledger_sha = self.journal.hexdigest()
            need(digest_file(self.out/'frames.jsonl') == ledger_sha, 'journal drift')
            ivf_sha = digest_file(self.path); expected = self.recon.hexdigest()
            info = json.loads(subprocess.check_output([ffprobe,'-v','error','-select_streams','v:0','-show_packets',
                   '-show_entries','packet=pts,flags','-of','json',str(self.path)], timeout=timeout))
            packets = info['packets']
            need(len(packets) == self.frames and all(int(p['pts']) == i for i,p in enumerate(packets)), 'packet PTS/count')
            need([i for i,p in enumerate(packets) if 'K' in p['flags']] == self.keys, 'key flags')
            for decoder in ('libdav1d','libaom-av1'):
                got = decode_digest(ffmpeg,self.path,decoder,self.frames*self.frame_bytes,timeout,self.out/(decoder+'.log'))
                need(got == expected, 'reconstruction mismatch '+decoder)
            need(ivf_sha == digest_file(self.path), 'IVF drift')
            need(digest_file(self.out/'frames.jsonl') == ledger_sha, 'journal drift')
            receipt = dict(status='SCOPED_STREAM_DIAGNOSTIC',frames=self.frames,keys=self.keys,
                           ivf_sha256=ivf_sha,recon_sha256=expected,dual_decoder_exact=True,
                           ledger_sha256=ledger_sha,context=self.context,product_qualified=False)
            with (self.out/'report.json').open('x') as f:
                json.dump(receipt,f,indent=2); f.flush(); os.fsync(f.fileno())
            # Exclusive publication; no overwrite of a prior stream.
            os.link(self.path,self.out/'selected.ivf'); self.sealed = True
            return receipt
        except BaseException:
            self.abort(); raise
