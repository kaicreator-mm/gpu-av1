"""Bounded native 1080p closed-GOP baseline; not the C02 rolling graph.

The owning V100 service must admit the workload and pin the executable/assets.
No resizing, holdout access, default promotion or new reference ownership.
"""
import hashlib
import json
import struct
from pathlib import Path
from time import perf_counter_ns
from schedule_portfolio import digest, need
from stream_output import StreamOutput, digest_file

WIDTH, HEIGHT, FPS = 1920, 1080, 30
FRAME = WIDTH*HEIGHT*3//2
TUNING = '970f342bb7160da6d1223029f7b0491d2aea18cfb09bb174ab8d790a8b402115'


def groups(frames):
    need(type(frames) is int and 8 <= frames <= 360, 'wide baseline frame bound')
    # The inherited 1080p encoder admits 2..4 pictures per closed GOP.
    q,r=divmod(frames,4)
    return [4]*(q-1)+[3,2] if r==1 else [4]*q+([r] if r else [])


def calibration(manifest, family, frames):
    groups(frames)
    need(digest(manifest)==TUNING, 'frozen tuning manifest drift')
    rows=[r for r in manifest['families'] if r['family']==family]
    need(len(rows)==1, 'tuning family required')
    row=rows[0];p=Path(row['path'])
    need(p.is_absolute() and p.resolve()==p and p.stat().st_size==360*FRAME, 'tuning extent')
    need(digest_file(p)==row['normalized_sha256'], 'tuning source drift')
    return p,dict(family=family,parent_sha256=row['normalized_sha256'],first_frame=0,frames=frames,
                  geometry=[WIDTH,HEIGHT],fps=FPS,transform='none; contiguous prefix of frozen normalized tuning')


def packets(ivf,n):
    need(type(ivf) is bytes and len(ivf)>=32, 'wide IVF extent')
    need(struct.unpack_from('<4sHH4sHHIIII',ivf)==(b'DKIF',0,32,b'AV01',WIDTH,HEIGHT,FPS,1,n,0), 'wide IVF header')
    pos=32;out=[]
    for i in range(n):
        need(pos+12<=len(ivf), 'wide packet header')
        size,pts=struct.unpack_from('<IQ',ivf,pos);pos+=12
        need(pts==i and 0<size<=16*1024**2 and pos+size<=len(ivf), 'wide packet extent/PTS')
        out.append(ivf[pos:pos+size]);pos+=size
    need(pos==len(ivf), 'wide IVF trailing bytes')
    return out


def native_encoder(native_lib,motion_lib,cubin=None):
    """Factory for the inherited actual 1080p edge profile, filters disabled."""
    from encode_cli import NativeCPU, execute
    from codec_aligned import edge_pad
    def encode(raw,n):
        native=NativeCPU(native_lib,(1920,1088),max_frames=4,qindex=208)
        ivf,recon,ledger,metrics=execute(raw,(0,),native,motion_lib,cubin,
            visible_geometry=(WIDTH,HEIGHT),radius=16,rd_zero=True,half=True,
            adaptive=True,adaptive_inter=True,partition_motion=True,gpu_adaptive=cubin is not None)
        return ivf,recon,ledger,metrics
    return encode,lambda shown:edge_pad(shown,(WIDTH,HEIGHT))


def stitch(source,out,*,frames,context,encode,pad,gpu=False,rolling=False,frontier=False,graph=False,filtered=False,timeout=900):
    """Bounded GOP consumer; validate actual ledger and final fresh dual decode."""
    sizes=groups(frames);need(type(gpu) is bool and type(rolling) is bool and type(frontier) is bool and type(graph) is bool and type(filtered) is bool and (not filtered or rolling) and (not frontier or gpu and rolling) and (not graph or rolling and not frontier), 'explicit wide route')
    ctx=dict(context,route=(('wide-rolling-graph-gpu' if gpu else 'wide-rolling-graph-cpu') if graph else 'wide-rolling-frontier' if frontier else 'wide-rolling-gpu' if gpu else 'wide-rolling-cpu') if rolling else 'legacy-wide-gpu' if gpu else 'legacy-wide-cpu',qindex=208,
             profile=('1920x1080 rolling B05 graph; no loop filters' if graph else '1920x1080 rolling reference; no loop filters or graph' if rolling else '1920x1080 inherited closed GOP; no loop filters; not rolling graph'),gop_sizes=sizes)
    if filtered:ctx['profile']=ctx['profile'].replace('no loop filters','native visible CPU deblock/CDEF; no restoration')
    sink=StreamOutput(out,width=WIDTH,height=HEIGHT,fps=FPS,frames=frames,packet_cap=16*1024**2,context=ctx)
    source_sha=hashlib.sha256();i=0;timings=[]
    try:
        start=perf_counter_ns()
        for gi,n in enumerate(sizes):
            raw=source.read(n*FRAME);need(type(raw) is bytes and len(raw)==n*FRAME,'wide source extent');source_sha.update(raw)
            t=perf_counter_ns();ivf,recon,ledger,metrics=encode(raw,n);elapsed=perf_counter_ns()-t
            pk=packets(ivf,n);need(type(recon) is bytes and len(recon)==n*FRAME,'wide recon extent')
            rows=ledger['frames'];need(len(rows)==n,'wide ledger extent')
            if graph:
                from wide_region_graph import verify_graph_frames
                need(metrics['wide_graph']==verify_graph_frames(rows),'wide graph GOP receipt')
            else:need('wide_graph' not in metrics,'unexpected graph route')
            if filtered:
                from wide_filters import verify_filter_frames
                need(metrics['wide_filter']==verify_filter_frames(rows),'wide filter GOP receipt')
            else:need('wide_filter' not in metrics,'unexpected wide filter')
            device=metrics['device']
            if gpu:need(device is not None and device['context_destroyed'] is True and not device['cleanup_errors'] and device['ac']>0,'wide GPU evidence')
            else:need(device is None,'unexpected wide device')
            record=dict(gop=gi,first=i,frames=n,ledger=ledger,metrics=metrics,encode_ns=elapsed)
            path=sink.out/f'gop-{gi:03d}.json'
            with path.open('x') as f:json.dump(record,f,sort_keys=True,allow_nan=False)
            h=digest_file(path)
            for j,(packet,row) in enumerate(zip(pk,rows)):
                shown=recon[j*FRAME:(j+1)*FRAME]
                need(row['index']==j and type(row['key']) is bool and (row['key'] if j==0 else rolling or not row['key']) and row['recon_sha256']==hashlib.sha256(pad(shown)).hexdigest(),'wide native ledger identity')
                evidence=dict(gop=gi,local_index=j,gop_receipt_sha256=h)
                if rolling:evidence['rolling']=row['rolling']
                if filtered:
                    need(row['wide_filter']['visible_sha256']==hashlib.sha256(shown).hexdigest(),'wide filter visible publication')
                    evidence['wide_filter']=row['wide_filter']
                sink.append_committed(i,packet,shown,row['key'],evidence=evidence)
                i+=1
            timings.append(elapsed)
        need(i==frames,'wide frame count')
        sink.context.update(source_prefix_sha256=source_sha.hexdigest(),gop_encode_ns=timings,wall_ns=perf_counter_ns()-start)
        return sink.seal(timeout=timeout)
    except BaseException:
        sink.abort();raise
