"""Full-video input adapter for the bounded native GOP executor.

External owner supplies admitted placement and resource lifetime. Neither input
adapter grants task authority, selects candidates, or starts a new scheduler.
"""
import os
import subprocess
from contextlib import contextmanager
from pathlib import Path
from schedule_portfolio import need, identity, digest
from stream_output import digest_file
from wide_pipeline import run, stream_groups, validate_strategy, validate_plan
from wide_pair import pin_files
from wide_gop import FRAME
from wide_quantizer import supported, check_scope


class ExactInput:
    """Read an exact extent from file/pipe; wait for decoder success at EOF."""
    def __init__(self,stream,finish):
        self.stream=stream;self.finish=finish;self.eof=False
    def read(self,n):
        need(type(n) is int and 0<n<=4*FRAME and not self.eof,'input read extent')
        data=bytearray()
        while len(data)<n:
            b=self.stream.read(n-len(data));need(type(b) is bytes,'binary input')
            if not b:
                self.finish();self.eof=True;break
            data.extend(b)
        return bytes(data)


@contextmanager
def raw_input(path,frames,sha):
    path=Path(path);need(path.is_file() and path.stat().st_size==frames*FRAME,'normalized input extent')
    need(digest_file(path)==sha,'normalized input pin')
    with path.open('rb') as f:
        yield ExactInput(f,lambda:None)


@contextmanager
def demux_input(path,source_sha,ffmpeg,log):
    """No resize, filtering, seek, frame truncation, or implicit FPS conversion."""
    path=Path(path);need(path.is_file() and digest_file(path)==source_sha,'container source pin')
    cmd=[str(ffmpeg),'-nostdin','-v','error','-xerror','-threads','1','-i',str(path),'-map','0:v:0','-an','-sn','-dn','-pix_fmt','yuv420p','-fps_mode','passthrough','-f','rawvideo','pipe:1']
    with Path(log).open('xb') as err,subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=err,start_new_session=True) as p:
        try:
            def finish():
                need(p.wait(timeout=30)==0,'source decoder failed')
                need(digest_file(path)==source_sha,'container source drift')
            yield ExactInput(p.stdout,finish)
        finally:
            if p.poll() is None:
                p.kill();p.wait()


def execute(*,source,out,frames,source_sha256,normalized_sha256,source_mode,plan,assets,context,authorize,timeout=900,decode_timeout=3600,graph_pins=None,filter_pin=None,gpu_filters=False,qindex=208,gop=None):
    """Run in the existing admitted service; source geometry/FPS pinned first.

    For demux, an independently established normalized YUV SHA is mandatory.
    Source format conversion is restricted to YUV420p; no geometry conversion.
    """
    need(supported(qindex),'entry qindex scope')
    stream_groups(frames);need(source_mode in ('raw','demux') and identity(source_sha256,64) and identity(normalized_sha256,64),'source identity')
    need(callable(authorize),'external task admission required')
    # Do not touch assets or dispatch a provider before external authorization.
    requested=dict(graph_pins=graph_pins,filter_pin=filter_pin,gpu_filters=gpu_filters)
    context=dict(context,strategy=requested,strategy_id=digest(requested),qindex=qindex)
    need(authorize(plan,context) is True,'external task admission required')
    validate_plan(plan,frames,os.sched_getaffinity(0));validate_strategy(plan,**requested)
    paths=pin_files(assets)
    if source_mode=='raw':need(source_sha256==normalized_sha256,'raw input identity')
    else:
        import json
        from fractions import Fraction
        info=json.loads(subprocess.check_output([str(paths['ffprobe']),'-v','error','-select_streams','v:0','-show_entries','stream=width,height,avg_frame_rate','-of','json',str(source)],timeout=30))
        need(len(info['streams'])==1,'one source video stream')
        m=info['streams'][0];need((m['width'],m['height'],Fraction(m['avg_frame_rate']))==(1920,1080,30),'source geometry/FPS')
    # Use inherited real visible edge padding, not an arbitrary caller callback.
    import encode_cli
    from codec_aligned import edge_pad
    out=Path(out);ctx=dict(context,source_mode=source_mode,container_sha256=source_sha256,normalized_sha256=normalized_sha256)
    manager=raw_input(source,frames,source_sha256) if source_mode=='raw' else demux_input(source,source_sha256,paths['ffmpeg'],out.with_name(out.name+'.source.log'))
    with manager as f:
        if gop is not None:
            need(type(gop) is int and gop==120 and frames<=120 and source_mode=='raw' and len(plan['lanes'])==1 and not graph_pins and filter_pin is None and not gpu_filters,'persistent entry scope')
            from wide_persistent import run as persistent
            return persistent(f,out,frames=frames,assets=assets,context_info=ctx,expected_source_sha256=normalized_sha256,qindex=qindex,route=plan['lanes'][0]['route'],decode_timeout=decode_timeout)
        return run(f,out,frames=frames,plan=plan,assets=assets,context=ctx,pad=lambda shown:edge_pad(shown,(1920,1080)),expected_source_sha256=normalized_sha256,timeout=timeout,decode_timeout=decode_timeout,qindex=qindex,**requested)
