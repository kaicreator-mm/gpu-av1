"""Real CPU worker/ABI/ordering test. Synthetic ABI math, not AV1 arithmetic."""
import csv
import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile

def main():
    binary, fixture, workers, topology = sys.argv[1:]
    workers = int(workers)
    frame = 3110400
    # Independent fixture values and exact expected reconstruction.
    src = bytes((i * 7 + i // 97) % 256 for i in range(frame))
    ref = bytes((i * 11 + i // 131) % 256 for i in range(frame))
    expected = bytearray()
    for i in range(64):
        p = i % 3
        n = (16, 64, 32, 32)[i % 4]
        pw, ph = (960, 540) if p else (1920, 1080)
        bx, by = (i * 3) % (pw // n), (i * 5) % (ph // n)
        rx, ry = (bx + 1) % (pw // n), (by + 2) % (ph // n)
        offset = (0, 2073600, 2592000)[p]
        a, b = bytearray(), bytearray()
        for row in range(n):
            k = offset + (by*n+row)*pw+bx*n
            j = offset + (ry*n+row)*pw+rx*n
            a.extend(src[k:k+n])
            b.extend(ref[j:j+n])
        candidates = [bytes(max(0,min(255,x+d)) for x in b) for d in (-3,3)]
        scores = [sum((x-y)**2 for x,y in zip(a,c)) for c in candidates]
        expected.extend(candidates[int(scores[1]<scores[0])])
    expected *= 8
    with tempfile.TemporaryDirectory(prefix="score-dispatch-abi-") as d:
        path = pathlib.Path(d)
        (path/"source.yuv").write_bytes(src*4)
        (path/"ref.yuv").write_bytes(ref)
        out=path/"selected.bin"
        p=subprocess.run([binary,"unused-cubin",fixture,str(path/"source.yuv"),str(path/"ref.yuv"),str(out),"cpu","2","none",str(workers),topology],capture_output=True,text=True,timeout=40)
        if p.returncode==77:
            print(p.stderr.strip());return 77
        if p.returncode:
            raise RuntimeError(p.stdout+p.stderr)
        result=json.loads(p.stdout)
        assert out.read_bytes()==expected
        assert result["cpu_workers"]==workers and result["cpu_batches"]==64 and result["gpu_batches"]==0
        assert result["proofs"]==64 and sum(result["worker_batches"])==64
        assert result["cpu_peak_active"]==workers
        assert result["shape_classes"]>1 and result["exact"] and result["terminal_credits_zero"]
        with open(str(out)+".costs.csv") as f:
            rows=list(csv.DictReader(f))
        assert len(rows)==64 and {int(x["task"]) for x in rows}==set(range(1,65))
        assert all(int(x["lanes"])==workers and 0<int(x["worker_ns"])<=int(x["elapsed_ns"]) for x in rows)
        assert len({x["shape"] for x in rows})==result["shape_classes"]
        with open(str(out)+".catalog.csv") as f:
            catalog=list(csv.DictReader(f))
        assert len(catalog)==result["shape_classes"]
        assert all(int(x["lanes"])==workers and int(x["device"])==1 for x in catalog)
        with open(str(out)+".shapes.csv") as f:
            shapes=list(csv.DictReader(f))
        assert len(shapes)==len(catalog) and {x["shape"] for x in shapes}=={x["shape"] for x in rows}
        assert all(sum(int(x[k]) for k in ("y16","y32","y64","u16","u32","u64","v16","v32","v64"))==8 and int(x["candidates_per_group"])==2 for x in shapes)
        assert len(set(result["cpu_ids"]))==workers
        result.update({"shape_definitions":shapes,"cost_catalog":catalog,"test_only_abi":True,"independent_fixture_oracle":True,"output_bytes":len(expected),"sha256":hashlib.sha256(expected).hexdigest(),"observations":len(rows),"cost_catalog_rows":len(catalog)})
        print(json.dumps(result,sort_keys=True))
    return 0

if __name__=="__main__":
    sys.exit(main())
