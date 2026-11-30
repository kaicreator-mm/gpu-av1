"""Positive actual kernel/graph sanitizer suite (separate intentional API error tests)."""
from pathlib import Path
from driver import Device,compile_kernel
from test_device import metric_test,trial_test,payload_test
from test_event_adapter import check,plan
def main():
    binary=compile_kernel(Path(__file__).with_name('kernels.cu').read_bytes())
    with Device(binary) as d:
        a=sum(metric_test(d,n) for n in (1,8,32,128))
        b=sum(trial_test(d,n) for n in (1,32,128,1024))
        c=payload_test(d)
        for mode in ('serial','streams','graph'):
            check(d,plan(8,8),mode)
            check(d,plan(4,4,True),mode)
        print('SANITIZER_POSITIVE_PASS',a,b,c,'sessions=6',flush=True)
if __name__=='__main__':main()
