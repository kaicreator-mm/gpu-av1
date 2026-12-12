"""Native C ABI adapter for the existing rolling provider, not a new encoder.

Caller owns task authorization, assets and resource lifetime. This synchronous
single-lane adapter does not replace the neutral multi-lane planner. Packets
are tentative until the full stream passes the existing publication checks.
"""
import ctypes as C
import hashlib
from pathlib import Path
from schedule_portfolio import need
from stream_output import digest_file
from wide_gop import FRAME, packets
from wide_pipeline import stream_groups, verify_strategy, validate_strategy, lane_strategy

P=C.c_void_p
EMIT=C.CFUNCTYPE(C.c_int,P,P,C.c_size_t,C.c_uint32,C.c_uint32)
ENCODE=C.CFUNCTYPE(C.c_int,P,P,C.c_size_t,C.c_uint32,C.c_uint64,EMIT,P)
class Config(C.Structure):
    _fields_=[('struct_size',C.c_uint32),('frames',C.c_uint32),('encode',ENCODE),('opaque',P)]
class View(C.Structure):
    _fields_=[('data',P),('size',C.c_size_t),('pts',C.c_int64),('dts',C.c_int64),('duration',C.c_uint32),('key',C.c_uint32)]

def encode_stream(*,library,sha256,source,frames,encode,pad,options,authorize,on_packet):
    sizes=stream_groups(frames)
    need(callable(authorize) and authorize() is True,'external task admission required')
    path=Path(library);need(path.is_absolute() and path.resolve()==path and digest_file(path)==sha256,'wide ABI pin')
    lib=C.CDLL(str(path))
    def bind(name,args,result=C.c_int):
        f=getattr(lib,'r5_wide_'+name);f.argtypes=args;f.restype=result;return f
    need(bind('stream_abi',[],C.c_uint32)()==1,'wide stream ABI')
    create=bind('stream_create',[C.POINTER(Config),C.POINTER(P)])
    submit=bind('stream_submit',[P,P,C.c_size_t,C.c_int64])
    receive=bind('stream_receive',[P,C.POINTER(P)])
    flush=bind('stream_flush',[P]);destroy=bind('stream_destroy',[P],None)
    view=bind('packet_get_view',[P,C.POINTER(View)]);release=bind('packet_destroy',[P],None)
    state=dict(group=0,first=0,received=0,error=None)
    @ENCODE
    def provider(_,data,length,n,first,emit,opaque):
        try:
            need(state['group']<len(sizes) and n==sizes[state['group']] and first==state['first'] and length==n*FRAME,'ABI GOP identity')
            ivf,recon,ledger,metrics=encode(C.string_at(data,length),n)
            pk=packets(ivf,n);rows=ledger['frames']
            need(len(recon)==n*FRAME and len(rows)==n,'ABI provider extent')
            verify_strategy(rows,metrics,options)
            for i,row in enumerate(rows):
                shown=recon[i*FRAME:(i+1)*FRAME]
                need(row['index']==i and row['key'] is (i==0) and hashlib.sha256(pad(shown)).hexdigest()==row['recon_sha256'],'ABI reconstruction proof')
                if options['filter_pin'] is not None:
                    need(row['wide_filter']['visible_sha256']==hashlib.sha256(shown).hexdigest(),'ABI filtered publication')
            for i,packet in enumerate(pk):
                buf=C.create_string_buffer(packet)
                need(emit(opaque,buf,len(packet),i,int(i==0))==0,'ABI emit refused')
            state['group']+=1;state['first']+=n;return 0
        except BaseException as exc:
            state['error']=exc;return 6
    cfg=Config(C.sizeof(Config),frames,provider,None);session=P()
    need(create(C.byref(cfg),C.byref(session))==0,'ABI create')
    def drain(terminal=False):
        while True:
            packet=P();rc=receive(session,C.byref(packet))
            if rc in (4,5):
                need(rc==(5 if terminal else 4),'ABI drain state');return
            need(rc==0 and packet.value,'ABI receive')
            try:
                v=View();need(view(packet,C.byref(v))==0 and v.pts==v.dts==state['received'] and v.duration==1,'ABI packet order')
                on_packet(C.string_at(v.data,v.size),v.pts,bool(v.key))
                state['received']+=1
            finally:release(packet)
    try:
        for i in range(frames):
            raw=source.read(FRAME);need(type(raw) is bytes and len(raw)==FRAME,'ABI source extent')
            buf=C.create_string_buffer(raw);rc=submit(session,buf,len(raw),i)
            if state['error'] is not None:raise state['error']
            need(rc==0,'ABI submit');drain()
        need(source.read(1)==b'' and digest_file(path)==sha256,'ABI source EOF/library drift')
        need(flush(session)==0,'ABI flush');drain(True)
        need(state['received']==frames and state['group']==len(sizes),'ABI completion')
        return dict(frames=frames,groups=len(sizes),formal_authority=False)
    finally:destroy(session)


def execute_native(*,library,sha256,source,source_sha256,frames,assets,route,authorize,on_packet,graph_pins=None,filter_pin=None,gpu_filters=False):
    """Single-lane actual rolling provider; no standalone authority or fallback.

    Raw input is hash-pinned before dispatch and checked again on completion.
    Consumer must withhold final publication until its dual decode succeeds.
    """
    import os
    from wide_pair import pin_files
    from wide_pipeline import ROUTES
    need(route in ROUTES,'explicit ABI route')
    scope=dict(route=route,frames=frames,source_sha256=source_sha256,assets=assets,graph_pins=graph_pins,
               filter_pin=filter_pin,gpu_filters=gpu_filters,library_sha256=sha256)
    need(callable(authorize) and authorize(scope) is True,'external task admission required')
    strategy=validate_strategy(dict(lanes=[dict(route=route)]),graph_pins,filter_pin,gpu_filters)
    options=lane_strategy(strategy,route);paths=pin_files(assets)
    source=Path(source);need(source.is_absolute() and source.resolve()==source and source.stat().st_size==frames*FRAME and digest_file(source)==source_sha256,'ABI raw source pin')
    gpu=route!='rolling-cpu';frontier=route=='rolling-frontier'
    need(len(os.sched_getaffinity(0))==1 and os.environ.get('OMP_NUM_THREADS')=='1','single-lane ABI environment')
    need(os.environ.get('GPU_AV1_EXPERIMENTAL_FRONTIER','0')==str(int(frontier)) and
         not any(v!='0' for k,v in os.environ.items() if k.startswith('GPU_AV1_EXPERIMENTAL_') and k!='GPU_AV1_EXPERIMENTAL_FRONTIER'),'ABI provider flags')
    from wide_rolling import native_rolling_encoder
    encode,pad=native_rolling_encoder(paths['native'],paths['cubin'].read_bytes() if gpu else None,frontier=frontier,**options,**({'motion':True} if route=='rolling-motion' else {}))
    def checked(raw,n):
        ivf,recon,ledger,metrics=encode(raw,n);device=metrics['device']
        if gpu:
            need(device is not None and device['context_destroyed'] is True and not device['cleanup_errors'] and device['ac']>0,'ABI GPU evidence')
            if frontier:
                f=metrics['frontier_binding']
                need(f['groups']==device['frame_epoch']['admitted_frontier_groups'] and device['frontier_saved_launches']>0,'ABI frontier evidence')
            if route=='rolling-motion':
                from wide_rolling import verify_motion
                need(metrics.get('wide_motion')==verify_motion(device,sum(not row['key'] for row in ledger['frames'])),'ABI motion proof')
        else:need(device is None,'unexpected ABI device')
        pin_files(assets);validate_strategy(dict(lanes=[dict(route=route)]),graph_pins,filter_pin,gpu_filters)
        return ivf,recon,ledger,metrics
    with source.open('rb') as f:
        result=encode_stream(library=library,sha256=sha256,source=f,frames=frames,encode=checked,pad=pad,
            options=options,authorize=lambda:True,on_packet=on_packet)
    need(digest_file(source)==source_sha256,'ABI raw source drift')
    return dict(result,route=route,source_sha256=source_sha256,product_qualified=False)
