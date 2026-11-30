"""Developer checks of native diagnostic with generated reference streams."""
import os, subprocess, tempfile, struct, sys, hashlib
from pathlib import Path

exe=Path(sys.argv[1]).resolve()
env={**os.environ,'ASAN_OPTIONS':'detect_leaks=1:halt_on_error=1','UBSAN_OPTIONS':'halt_on_error=1'}
def invoke(path,expected=None,reason=None):
    args=[str(exe),str(path)]+([str(expected)] if expected else [])
    p=subprocess.run(args,capture_output=True,timeout=30,env=env,text=True)
    if reason is None:
        assert p.returncode==0 and p.stdout.startswith('NATIVE_DUAL_DECODE_PASS'),(p.returncode,p.stdout,p.stderr)
        print(p.stdout.strip())
    else:
        assert p.returncode==1 and p.stderr.strip()=='REJECT '+reason,(p.returncode,p.stdout,p.stderr,reason)
        print('EXPECTED_REJECT',reason)

def ffmpeg(args):
    subprocess.run(['ffmpeg','-hide_banner','-v','error','-nostdin','-y']+args,check=True,timeout=30)

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()

with tempfile.TemporaryDirectory() as td:
    d=Path(td); out=d/'expected.yuv'; fixtures=[]
    restricted=['-enable-cdef','0','-enable-restoration','0','-enable-filter-intra','0','-enable-intra-edge-filter','0']
    for name,size,n,g,extra in [('intra','320x180',12,1,[]),('inter','320x180',12,64,['-auto-alt-ref','0']),('restricted','320x180',4,1,restricted),('color','320x180',4,1,restricted+['-vf','setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=limited','-color_primaries','bt709','-color_trc','bt709','-colorspace','bt709','-color_range','tv']),('tile','256x256',4,1,restricted+['-tiles','2x2'])]:
        f=d/(name+'.ivf');fixtures.append(f)
        ffmpeg(['-f','lavfi','-i',f'testsrc2=size={size}:rate=30','-frames:v',str(n),'-pix_fmt','yuv420p','-c:v','libaom-av1','-cpu-used','8','-threads','2','-crf','35','-b:v','0','-g',str(g),'-lag-in-frames','0']+extra+['-f','ivf',str(f)])
        ffmpeg(['-c:v','libdav1d','-i',str(f),'-pix_fmt','yuv420p','-f','rawvideo',str(out)])
        print(name,sha(f),sha(out))
        invoke(f,out)
        if name=='intra':expected=out.read_bytes()
    raw=fixtures[0].read_bytes()
    cases=[(raw[:31],'IVF header'),(b'BAD!'+raw[4:],'IVF header'),(raw[:-1],'IVF packet size/count'),(raw[:24]+struct.pack('<I',13)+raw[28:],'IVF count'),(raw[:12]+struct.pack('<H',1919)+raw[14:],'IVF profile cap'),(raw[:32]+struct.pack('<I',0)+raw[36:],'IVF packet size/count')]
    for data,reason in cases:
        f=d/'bad.ivf';f.write_bytes(data);invoke(f,reason=reason)
    for data,reason in [(bytes([expected[0]^1])+expected[1:],'expected frame mismatch'),(expected[:-1],'expected size'),(expected+b'\0','expected trailing bytes')]:
        out.write_bytes(data);invoke(fixtures[0],out,reason)
print('NATIVE_DEVELOPER_PASS streams=5 reject=9')
