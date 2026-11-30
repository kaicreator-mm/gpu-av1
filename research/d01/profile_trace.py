#!/usr/bin/env python3
"""Reference encoder header diagnostics; not an AV1 validator or candidate."""
import hashlib,json,re,subprocess,tempfile
from pathlib import Path

LIMIT=4*1024*1024
RESTRICTED=['-aq-mode','0','-enable-cdef','0','-enable-restoration','0','-enable-intrabc','0','-enable-filter-intra','0','-enable-intra-edge-filter','0','-enable-masked-comp','0','-enable-interintra-comp','0','-enable-dual-filter','0','-enable-ref-frame-mvs','0','-enable-rect-partitions','0','-enable-ab-partitions','0','-enable-1to4-partitions','0','-enable-palette','0','-use-intra-dct-only','1','-aom-params','enable-order-hint=0:enable-warped-motion=0:sb-size=64']
ZERO='enable_filter_intra enable_intra_edge_filter enable_interintra_compound enable_masked_compound enable_warped_motion enable_dual_filter enable_order_hint enable_superres enable_cdef enable_restoration use_128x128_superblock'.split()

def run(args):
    p=subprocess.run(args,capture_output=True,check=True,timeout=30)
    if len(p.stderr)>LIMIT: raise ValueError('trace exceeds diagnostic cap')
    return p

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def trace(raw):
    sections=[];active=None;packet=-1
    for line in raw.splitlines():
        m=re.match(r'^\[trace_headers @ [^]]+\] (.*)$',line)
        if not m:continue
        s=m[1]
        if s.startswith('Packet:'):
            packet+=1;active=None
        elif s in ('Sequence Header','Frame Header','OBU header','Tile Group','Temporal Delimiter','Extradata'):
            active=None
            if s in ('Sequence Header','Frame Header'):
                active=dict(packet=packet,section=s,fields=[]);sections.append(active)
        elif active is not None:
            f=re.fullmatch(r'(\d+)\s+(\S+)\s+([01]+)\s+=\s+(-?\d+)\s*',s)
            if f:active['fields'].append(dict(bit=int(f[1]),name=f[2],bits=f[3],value=int(f[4])))
    return sections

def vals(section):
    return {f['name']:f['value'] for f in section['fields'] if not f['name'].startswith('trailing_')}

def main():
    with tempfile.TemporaryDirectory(prefix='s1-profile-') as temp:
        d=Path(temp)
        for name,size,extra in [('default','320x180',[]),('restricted','320x180',RESTRICTED),('bt709','320x180',RESTRICTED+['-vf','setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=limited','-color_primaries','bt709','-color_trc','bt709','-colorspace','bt709','-color_range','tv']),('tile2x2','256x256',RESTRICTED)]:
            path=d/(name+'.ivf');tiles='2x2' if name=='tile2x2' else '1x1'
            args=['ffmpeg','-hide_banner','-v','error','-f','lavfi','-i',f'testsrc2=size={size}:rate=30','-frames:v','4','-pix_fmt','yuv420p','-c:v','libaom-av1','-cpu-used','8','-threads','2','-crf','35','-b:v','0','-g','1','-lag-in-frames','0','-tiles',tiles]+extra+['-f','ivf','-y',str(path)]
            run(args)
            raw=run(['ffmpeg','-hide_banner','-i',str(path),'-map','0:v:0','-c','copy','-bsf:v','trace_headers','-f','null','-']).stderr.decode()
            sections=trace(raw);seq=[vals(x) for x in sections if x['section']=='Sequence Header' and x['packet']>=0];frames=[vals(x) for x in sections if x['section']=='Frame Header']
            assert len(seq)==len(frames)==4 and all(v==seq[0] for v in seq)
            s=seq[0];assert all(s[k]==0 for k in ('seq_profile','still_picture','reduced_still_picture_header','high_bitdepth','mono_chrome'))
            assert all(f['show_existing_frame']==0 and f['frame_type']==0 and f['show_frame']==1 for f in frames)
            assert all('refresh_frame_flags' not in f and 'primary_ref_frame' not in f for f in frames)
            if name!='default':assert all(s[k]==0 for k in ZERO)
            if name=='bt709':assert all(s[k]==1 for k in ('color_description_present_flag','color_primaries','transfer_characteristics','matrix_coefficients')) and s['color_range']==0
            assert all(f['tile_cols_log2']==f['tile_rows_log2']==(1 if tiles=='2x2' else 0) for f in frames)
            if tiles=='1x1':assert all('context_update_tile_id' not in f and 'tile_size_bytes_minus1' not in f for f in frames)
            else:assert all(0<=f['context_update_tile_id']<4 and 0<=f['tile_size_bytes_minus1']<=3 for f in frames)
            outs=[]
            for dec in ('libdav1d','libaom-av1'):
                p=d/(name+dec+'.yuv');run(['ffmpeg','-hide_banner','-v','error','-c:v',dec,'-i',str(path),'-pix_fmt','yuv420p','-f','rawvideo','-y',str(p)]);outs.append(p)
            w,h=map(int,size.split('x'));assert outs[0].stat().st_size==outs[1].stat().st_size==4*w*h*3//2 and sha(outs[0])==sha(outs[1])
            print(json.dumps(dict(name=name,ivf_sha256=sha(path),decoded_sha256=sha(outs[0]),decoded_bytes=outs[0].stat().st_size,sections=sections,encoder_args=args[1:-1]+['OUTPUT.ivf']),sort_keys=True),flush=True)
    print('PROFILE_TRACE_PASS variants=4 frames=16 dual_decoder_agreement=4')
if __name__=='__main__':main()
