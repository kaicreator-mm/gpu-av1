"""Variable window ordered merge; independent decoder verifies every frame."""
import struct,subprocess
from hashlib import sha256
from schedule_portfolio import need
from wide_gop import FRAME,WIDTH,HEIGHT,FPS
def merge(sink,encoded,rows,ffmpeg,offset,timing,ordinal):
    # Decode validated worker output one frame at a time; no unbounded recon
    # buffers and no second encode. Verify every actual decoded pixel hash.
    cmd=[str(ffmpeg),'-nostdin','-v','error','-xerror','-threads','1','-c:v','libdav1d','-i',str(encoded/'selected.ivf'),'-map','0:v:0','-an','-pix_fmt','yuv420p','-fps_mode','passthrough','-f','rawvideo','-']
    with (encoded/'selected.ivf').open('rb') as f,subprocess.Popen(cmd,stdout=subprocess.PIPE) as p:
        try:
            need(f.read(32)==struct.pack('<4sHH4sHHIIII',b'DKIF',0,32,b'AV01',WIDTH,HEIGHT,FPS,1,len(rows),0),'expanded dual IVF header')
            for i,row in enumerate(rows):
                size,pts=struct.unpack('<IQ',f.read(12));packet=f.read(size);shown=p.stdout.read(FRAME)
                need(pts==i and 0<size<=50000 and len(packet)==size and len(shown)==FRAME and sha256(packet).hexdigest()==row['packet_sha256'] and sha256(shown).hexdigest()==row['recon_sha256'],'expanded dual ordered frame proof')
                w=row['evidence'];slots=w['slots'];related=w['timing']['related_bytes']
                need(len(slots)==8 and all(type(v) is int and 0<=v<=i for v in slots) and (i!=0 or slots==[0]*8) and 128<related<=size,'expanded dual slot/timing lineage')
                proof=timing.admit(offset+i,packet,related);timing.commit(offset+i,[offset+v for v in slots])
                sink.append_committed(offset+i,packet,shown,i==0,evidence=dict(gop=ordinal,local_index=i,worker_frame=w,global_timing=proof))
            need(f.read(1)==p.stdout.read(1)==b'' and p.wait(timeout=60)==0,'expanded dual decode EOF')
        finally:
            if p.poll() is None:p.kill();p.wait()
