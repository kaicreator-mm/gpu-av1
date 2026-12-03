#!/usr/bin/env python3
"""Selected inter inverse IPC, one process/context/stream, one in flight."""
import json
import struct
import subprocess
import time

IN=5123
OUT=9218
BLOCKS=36
class ResidentInverse:
    def __init__(self,worker,cubin,log_path):
        self.start=time.monotonic()
        self.log=open(log_path,"w+b")
        self.process=subprocess.Popen([str(worker),str(cubin)],stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,stderr=self.log)
        self.last=0
        self.batches=0
        self.closed=False
        self.failed=False
        self.wait_confirmed=False
        self.metrics=[]
    def inverse_batch(self,index,descriptors):
        if self.closed or self.failed or not self.last<index<=3 or len(descriptors)!=BLOCKS or self.batches>=3:
            raise ValueError("invalid resident batch")
        t=time.monotonic()
        data=[]
        for i,d in enumerate(descriptors):
            n=64 if i%3==0 else 32
            if d["size"]!=n or d["qindex"]!=128 or d["ordinal"]!=index*36+i or len(d["coeff"])!=1024 or len(d["prediction"])!=n*n:
                raise ValueError("descriptor shape/order")
            data.extend([n,128,d["ordinal"]]+d["coeff"]+d["prediction"]+[0]*(4096-n*n))
        payload=struct.pack("<I"+"i"*len(data),index,*data)
        self.process.stdin.write(payload);self.process.stdin.flush()
        packet=self.process.stdout.read(OUT*BLOCKS*4)
        if len(packet)!=OUT*BLOCKS*4:
            raise RuntimeError("short resident result; abort without publishing")
        ints=struct.unpack("<"+"i"*(OUT*BLOCKS),packet)
        result=[]
        for i,d in enumerate(descriptors):
            row=ints[i*OUT:(i+1)*OUT];n=d["size"]
            if row[0]!=d["ordinal"] or row[1]!=0 or any(row[1026+n*n:5122]) or any(row[5122+n*n:]):
                raise RuntimeError("resident result status, identity or padding mismatch")
            result.append(dict(ordinal=row[0],status="OK",dequant=list(row[2:1026]),
                residual=list(row[1026:1026+n*n]),recon=list(row[5122:5122+n*n])))
        self.last=index;self.batches+=1
        self.metrics.append(dict(frame=index,ipc_total_ms=(time.monotonic()-t)*1000))
        return result
    def finish(self):
        if self.closed or self.failed:raise RuntimeError("resident unavailable")
        try:
            self.process.stdin.write(struct.pack("<I",0xffffffff));self.process.stdin.flush()
            self.process.stdin.close()
            if self.process.stdout.read(1):raise RuntimeError("unexpected extra worker output")
            code=self.process.wait(timeout=10);self.wait_confirmed=True
            if code:raise RuntimeError("resident close failure")
            self.log.seek(0);records=[json.loads(x) for x in self.log.read().decode().splitlines()]
            if [r["kind"] for r in records]!=["open"]+["batch"]*self.batches+["close"] or records[-1]["batches"]!=self.batches:
                raise RuntimeError("worker close/metrics mismatch")
            self.process.stdout.close();self.log.close();self.closed=True
            return dict(records=records,ipc=self.metrics,session_wall_ms=(time.monotonic()-self.start)*1000)
        except BaseException:
            self.failed=True
            raise
    def abort(self,primary=None):
        # A failed wait is not a completed close. Poison the session regardless
        # of cleanup outcome; the bounded service is the ultimate hard stop.
        self.failed=True;errors=[]
        def attempt(label,fn):
            try:return True,fn()
            except BaseException as exc:
                errors.append(label+": "+str(exc));return False,None
        if not self.closed:
            attempt("stdin close",self.process.stdin.close)
            attempt("stdout close",self.process.stdout.close)
            if not self.wait_confirmed:
                ok,code=attempt("wait",lambda:self.process.wait(timeout=10))
                self.wait_confirmed=ok
                if ok and code:errors.append("worker exit: "+str(code))
            attempt("log close",self.log.close)
            self.closed=self.wait_confirmed
        if primary is not None:
            primary.resident_cleanup_errors=errors
            primary.resident_wait_confirmed=self.wait_confirmed
            if errors:primary.add_note("resident cleanup: "+"; ".join(errors))
            raise primary
        if errors or not self.wait_confirmed:
            raise RuntimeError("resident abort not clean: "+repr(errors))
