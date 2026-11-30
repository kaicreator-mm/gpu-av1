"""Developer regression for the admitted finite wire slice; no reference encoder."""
import base64,hashlib,json,re,struct,subprocess,sys
from pathlib import Path
import wire
def run(args,**kw):return subprocess.run(args,check=True,timeout=20,**kw)
def digest(b):return hashlib.sha256(b).hexdigest()
def parse_obus(p):
    rows=[];i=0
    while i<len(p):
        h=p[i];i+=1;assert h&0x87==2;size=0
        for k in range(5):
            x=p[i];i+=1;size|=(x&127)<<(7*k)
            if x<128:break
        else:raise AssertionError('LEB bound')
        assert i+size<=len(p);rows.append((h>>3,p[i:i+size]));i+=size
    return rows
def compare_bits(data,fields):
    bits=''.join(f'{x:08b}' for x in data);off=0
    for f in fields:
        assert f['offset']==off and int(bits[off:off+f['width']],2)==f['value'];off+=f['width']
    assert bits[off]=='1' and set(bits[off+1:])<=set('0')
def main():
    dest=Path(sys.argv[1]);dest.mkdir(exist_ok=False)
    for n in (2,3,4):
        raw=bytes([128])*(wire.FRAME*n)
        cmd=[sys.executable,'-B',str(Path(wire.__file__))]
        a=run(cmd,input=raw,capture_output=True);b=run(cmd,input=raw,capture_output=True);assert a.stdout==b.stdout and not a.stderr and not b.stderr
        result=json.loads(a.stdout);assert result['admission']=='ACCEPTED'
        v=base64.b64decode(result['ivf'],validate=True);recon=base64.b64decode(result['recon'],validate=True);l=result['ledger']
        assert recon==raw and l['ivf_sha256']==digest(v) and l['recon_sha256']==digest(recon)
        assert struct.unpack('<4sHH4sHHIIII',v[:32])==(b'DKIF',0,32,b'AV01',192,256,30,1,n,0)
        i=32;dfg=[]
        for j in range(n):
            sz,pts=struct.unpack('<IQ',v[i:i+12]);i+=12;assert pts==j;dfg.append(sz)
            ob=parse_obus(v[i:i+sz]);i+=sz;assert [k for k,_ in ob]==([2,1,3,4] if j==0 else [2,3,4])
            assert ob[0][1]==b'' and len(ob[-2][1])==160 and len(ob[-1][1])==7
            compare_bits(ob[-2][1],l['frame'])
            if j==0:assert len(ob[1][1])==21;compare_bits(ob[1][1],l['sequence'])
            assert l['level']['frames'][j]['dfg_bytes']==sz
        assert i==len(v) and dfg==[197]+[174]*(n-1)
        assert len(l['tile']['symbols'])==48 and l['tile']['loaded_bits']==54 and l['tile']['trailing_bit_position']==39 and l['tile']['symbol_max_bits']==2
        p=dest/f'{n}.ivf';p.write_bytes(v);(dest/f'{n}.recon.yuv').write_bytes(recon);(dest/f'{n}.ledger.json').write_text(json.dumps(l,sort_keys=True,indent=2)+'\n')
        hashes={}
        for decoder in ('libaom-av1','libdav1d'):
            out=dest/f'{n}.{decoder}.yuv'
            run(['ffmpeg','-hide_banner','-loglevel','error','-c:v',decoder,'-i',str(p),'-f','rawvideo','-pix_fmt','yuv420p',str(out)])
            data=out.read_bytes();assert data==recon;hashes[decoder]=digest(data)
        probe=run(['ffprobe','-v','error','-show_entries','stream=width,height,profile,level,pix_fmt,r_frame_rate:frame=key_frame,pict_type','-of','json',str(p)],capture_output=True).stdout
        info=json.loads(probe);assert info['streams'][0]==dict(profile='Main',width=192,height=256,pix_fmt='yuv420p',level=0,r_frame_rate='30/1')
        assert info['frames']==[dict(key_frame=1,pict_type='I')]*n;(dest/f'{n}.probe.json').write_bytes(probe)
        trace=run(['ffmpeg','-hide_banner','-loglevel','info','-i',str(p),'-map','0:v','-c','copy','-bsf:v','trace_headers','-f','null','-'],capture_output=True).stderr
        (dest/f'{n}.trace.log').write_bytes(trace)
        # Compare FFmpeg field values against admitted ledger (array suffixes and repeated delta fields handled).
        text=trace.decode()
        for name,value in [('seq_profile',0),('still_picture',0),('reduced_still_picture_header',0),('timing_info_present_flag',1),('num_units_in_display_tick',1),('time_scale',9000),('equal_picture_interval',1),('num_ticks_per_picture_minus_1',299),('decoder_model_info_present_flag',0),('initial_display_delay_present_flag',1),('max_frame_width_minus_1',191),('max_frame_height_minus_1',255),('base_q_idx',128),('show_frame',1),('disable_cdf_update',1),('uniform_tile_spacing_flag',1),('segmentation_enabled',0),('tx_mode_select',0),('reduced_tx_set',1)]:
            matches=re.findall(r'\b'+name+r'\s+[01]+\s*=\s*(\d+)',text);assert matches and all(int(x)==value for x in matches),(name,matches)
        print(json.dumps(dict(frames=n,ivf_bytes=len(v),dfg=dfg,ivf_sha256=digest(v),recon_bytes=len(recon),recon_sha256=digest(recon),decoder_hashes=hashes,trace_sha256=digest(trace),buffer_peak=l['level']['peak_buffer_bits'])),flush=True)
    bad=[b'',bytes([128])*wire.FRAME,bytes([128])*(wire.FRAME*2-1),bytes([128])*(wire.FRAME*4+1),bytes([128])*(wire.FRAME*5),bytes([127])+bytes([128])*(wire.FRAME*2-1)]
    for raw in bad:
        a=subprocess.run([sys.executable,'-B',str(Path(wire.__file__))],input=raw,capture_output=True,timeout=10)
        assert a.returncode==2 and not a.stdout and json.loads(a.stderr)['admission']=='INVALID_REQUEST'
    print('C02_WIRE_PASS 3 streams 9 visible frames 6 rejected inputs',flush=True)
if __name__=='__main__':main()
