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
        self.metrics=[]
    def inverse_batch(self,index,descriptors):
        if self.closed or not self.last<index<=3 or len(descriptors)!=BLOCKS or self.batches>=3:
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
        if self.closed: raise RuntimeError("already closed")
        try:
            self.process.stdin.write(struct.pack("<I",0xffffffff));self.process.stdin.flush()
            self.process.stdin.close()
            if self.process.stdout.read(1):raise RuntimeError("unexpected extra worker output")
            code=self.process.wait(timeout=10)
            if code:raise RuntimeError("resident close failure")
            self.log.seek(0);records=[json.loads(x) for x in self.log.read().decode().splitlines()]
            if [r["kind"] for r in records]!=["open"]+["batch"]*self.batches+["close"] or records[-1]["batches"]!=self.batches:
                raise RuntimeError("worker close/metrics mismatch")
            return dict(records=records,ipc=self.metrics,session_wall_ms=(time.monotonic()-self.start)*1000)
        finally:
            self.closed=True
            self.log.close()
            self.process.stdout.close()
    def abort(self):
        # Do not send more work or accept any partial result. Closing the input
        # makes the native worker drain/close its own context on EOF.
        if not self.closed:
            try:
                self.process.stdin.close()
                self.process.stdout.close()
                self.process.wait(timeout=10)
            finally:
                self.closed=True;self.log.close()
