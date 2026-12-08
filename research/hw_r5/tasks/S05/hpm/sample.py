#!/usr/bin/env python3
"""Optional diagnostic sampler; separate process, no GPU context or sync."""
import ctypes as c,subprocess,time,pathlib,json,sys,threading
class Util(c.Structure):_fields_=[('gpu',c.c_uint),('memory',c.c_uint)]
class Mem(c.Structure):_fields_=[('total',c.c_ulonglong),('free',c.c_ulonglong),('used',c.c_ulonglong)]
def nvml():
    try:
        lib=c.CDLL('libnvidia-ml.so.1')
        if lib.nvmlInit_v2():raise RuntimeError('NVML init')
        dev=c.c_void_p()
        if lib.nvmlDeviceGetHandleByIndex_v2(c.c_uint(0),c.byref(dev)):raise RuntimeError('NVML device')
        return lib,dev,None
    except Exception as e:return None,None,str(e)
def gpu(lib,dev,error):
    if lib is None:return {'status':'unobserved','reason':error}
    u=Util();m=Mem();out={'status':'sampled','provenance':'NVML rolling samples, not per-run exact activity'}
    out['util_gpu_percent']=u.gpu if not lib.nvmlDeviceGetUtilizationRates(dev,c.byref(u)) else None
    out['util_memory_percent']=u.memory if not lib.nvmlDeviceGetUtilizationRates(dev,c.byref(u)) else None
    out['memory_used_bytes']=m.used if not lib.nvmlDeviceGetMemoryInfo(dev,c.byref(m)) else None
    for name,fn,args in [('power_mw','nvmlDeviceGetPowerUsage',()),('temperature_c','nvmlDeviceGetTemperature',(c.c_uint(0),)),('sm_clock_mhz','nvmlDeviceGetClockInfo',(c.c_uint(1),))]:
        v=c.c_uint()
        try:out[name]=v.value if not getattr(lib,fn)(dev,*args,c.byref(v)) else None
        except AttributeError:out[name]=None
    return out
def snapshot(pid,lib,dev,error):
    t=time.monotonic_ns()
    cpus={v[0]:list(map(int,v[1:])) for l in pathlib.Path('/proc/stat').read_text().splitlines() if (v:=l.split()) and v[0].startswith('cpu')}
    proc={}
    for p in pathlib.Path(f'/proc/{pid}/task').glob('*/stat'):
        try:
            a=p.read_text().rsplit(')',1)[1].split();proc[p.parent.name]={'user_ticks':int(a[11]),'system_ticks':int(a[12]),'cpu':int(a[36])}
        except (FileNotFoundError,ProcessLookupError):pass
    return {'monotonic_ns':t,'cpu_ticks':cpus,'process_threads':proc,'gpu':gpu(lib,dev,error)}
def main():
    target=sys.argv[1];cmd=sys.argv[2:];lib,dev,error=nvml();samples=[]
    p=subprocess.Popen(cmd);deadline=time.monotonic()
    try:
        while p.poll() is None and len(samples)<4096:
            samples.append(snapshot(p.pid,lib,dev,error));deadline+=.05;time.sleep(max(0,deadline-time.monotonic()))
        rc=p.wait()
    finally:
        if lib is not None:lib.nvmlShutdown()
    pathlib.Path(target).write_text(json.dumps({'schema':'HPM-sampled-v1','period_ms':50,'pid':p.pid,'exit':rc,'samples':samples},indent=2)+'\n')
    return rc
if __name__=='__main__':sys.exit(main())
