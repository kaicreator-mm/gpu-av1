"""C02 exact admitted finite video writer. No encoder library or reference bitstream."""
import base64,binascii,hashlib,json,struct,sys
from fractions import Fraction as Q
W,H=192,256
FRAME=W*H*3//2
MAX_RAW=FRAME*4
def need(x,msg):
    if not x:raise ValueError(msg)
class Bits:
    def __init__(self):self.bits=[];self.ledger=[]
    def put(self,name,n,v):
        need(type(v) is int and 0<=v<1<<n,'field range')
        self.ledger.append(dict(name=name,offset=len(self.bits),width=n,value=v))
        self.bits.extend((v>>i)&1 for i in range(n-1,-1,-1))
    def uvlc(self,name,v):
        n=(v+1).bit_length()-1;self.put(name,2*n+1,v+1)
    def finish(self,size=None):
        n=len(self.bits);size=(n+8)//8 if size is None else size
        need(size*8>n,'trailing bits');self.bits.extend([1]+[0]*(size*8-n-1))
        return bytes(sum(self.bits[j+i]<<(7-i) for i in range(8)) for j in range(0,len(self.bits),8))
def leb(n):
    need(0<=n<1<<32,'OBU size');o=[]
    while n>=128:o.append(128|(n&127));n>>=7
    return bytes(o+[n])
def obu(kind,payload):return bytes([(kind<<3)|2])+leb(len(payload))+payload
def seq(geometry=(192,256),cdef=False,restoration=False):
    need(geometry in ((192,256),(640,384),(1920,1088),(1920,1080)),'sequence geometry')
    w,h=geometry;large=geometry==(640,384);hd=geometry in ((1920,1088),(1920,1080))
    wb,hb=(11,11) if hd else (10,9) if large else (8,8)
    b=Bits()
    for k,n,v in [('seq_profile',3,0),('still_picture',1,0),('reduced_still_picture_header',1,0),('timing_info_present_flag',1,1),('num_units_in_display_tick',32,1),('time_scale',32,9000),('equal_picture_interval',1,1)]:b.put(k,n,v)
    b.uvlc('num_ticks_per_picture_minus_1',299)
    for k,n,v in [('decoder_model_info_present_flag',1,0),('initial_display_delay_present_flag',1,1),('operating_points_cnt_minus_1',5,0),('operating_point_idc',12,0),('seq_level_idx',5,8 if hd else int(large)),*([('seq_tier',1,0)] if hd else []),('initial_display_delay_present_for_this_op',1,1),('initial_display_delay_minus_1',4,0),('frame_width_bits_minus_1',4,wb-1),('frame_height_bits_minus_1',4,hb-1),('max_frame_width_minus_1',wb,w-1),('max_frame_height_minus_1',hb,h-1)]:b.put(k,n,v)
    for k in ('frame_id_numbers_present_flag','use_128x128_superblock','enable_filter_intra','enable_intra_edge_filter','enable_interintra_compound','enable_masked_compound','enable_warped_motion','enable_dual_filter','enable_order_hint','seq_choose_screen_content_tools','seq_force_screen_content_tools','enable_superres','enable_cdef','enable_restoration','high_bitdepth','mono_chrome','color_description_present_flag','color_range'):b.put(k,1,int(bool(cdef)) if k=='enable_cdef' else int(bool(restoration)) if k=='enable_restoration' else 0)
    b.put('chroma_sample_position',2,0);b.put('separate_uv_delta_q',1,0);b.put('film_grain_params_present',1,0)
    need(len(b.bits)==163+wb+hb-16+int(hd),'sequence field count')
    return obu(1,b.finish()),b.ledger
def filter_fields(levels):
    need(type(levels) is tuple and len(levels)==5 and all(type(v) is int and 0<=v<=63 for v in levels[:4]) and type(levels[4]) is int and 0<=levels[4]<=7,"filter levels")
    need(levels[0] or levels[1] or not (levels[2] or levels[3]),"chroma filter requires luma")
    fields=[("loop_filter_level0",6,levels[0]),("loop_filter_level1",6,levels[1])]
    if levels[0] or levels[1]:fields += [("loop_filter_level_u",6,levels[2]),("loop_filter_level_v",6,levels[3])]
    return fields+[("loop_filter_sharpness",3,levels[4]),("loop_filter_delta_enabled",1,0)]

def cdef_fields(params):
    if params is None:return []
    d,p,s,u,v=params
    need(3<=d<=6 and 0<=p<=15 and 0<=u<=15 and s in (0,1,2,4) and v in (0,1,2,4),"CDEF params")
    return [("cdef_damping_minus_3",2,d-3),("cdef_bits",2,0),("cdef_y_pri_strength",4,p),
            ("cdef_y_sec_strength",2,3 if s==4 else s),("cdef_uv_pri_strength",4,u),("cdef_uv_sec_strength",2,3 if v==4 else v)]
def restoration_fields(tap):
    if tap is None:return []
    from restoration_wire import config,is_yuv,is_sgr
    config(tap)
    uv=2 if is_yuv(tap) else 0
    return [("lr_type_y",2,1 if tap=="switchable" else 3 if is_sgr(tap) else 2),("lr_type_u",2,uv),("lr_type_v",2,uv),("lr_unit_shift",1,0)]+([("lr_uv_shift",1,1)] if uv else [])
def header(qindex=128,levels=(0,0,0,0,0),cdef=None,restoration=None,intra_tx=False):
    need(type(qindex) is int and 121<=qindex<=255,"qctx3 qindex")
    b=Bits()
    for k,n,v in [('show_existing_frame',1,0),('frame_type',2,0),('show_frame',1,1),('disable_cdf_update',1,1),('frame_size_override_flag',1,0),('render_and_frame_size_different',1,0),('uniform_tile_spacing_flag',1,1),('increment_tile_cols_log2',1,0),('increment_tile_rows_log2',1,0),('base_q_idx',8,qindex),('delta_coded_YDc',1,0),('delta_coded_UDc',1,0),('delta_coded_UAc',1,0),('using_qmatrix',1,0),('segmentation_enabled',1,0),('delta_q_present',1,0),*filter_fields(levels),*cdef_fields(cdef),*restoration_fields(restoration),('tx_mode_select',1,int(bool(intra_tx))),('reduced_tx_set',1,1)]:b.put(k,n,v)
    need(len(b.bits)==42+12*int(bool(levels[0] or levels[1]))+16*int(cdef is not None)+sum(n for _,n,_ in restoration_fields(restoration)),'frame field count')
    return obu(3,b.finish(160)),b.ledger
# Normative 10.additional.tables.md, pinned release, rows 1415,1617..19,1224..25,1309..10.
PART=(20137,21547,23078,29566,29837,30261,30524,30892,31724,32768)
SKIP=((31671,32768),(16515,32768),(4576,32768))
Y=(15588,17027,19338,20218,20682,21110,21825,23244,24189,28165,29093,30466,32768)
UV=(22631,24152,25378,25661,25986,26520,27055,27923,28244,30059,30941,31961,32768)
def symbols():
    for y in range(4):
        for x in range(3):
            ctx=int(x>0)+int(y>0)
            for name,s,cdf in [('partition',0,PART),('skip',1,SKIP[ctx]),('y_mode',0,Y),('uv_mode',0,UV)]:yield x,y,ctx,name,s,cdf
def cutoff(r,cdf,s):return r if s<0 else (((r>>8)*((32768-cdf[s])>>6))>>1)+4*(len(cdf)-s-1)
def tile():
    lo,r,L=0,32768,15;trace=[]
    for x,y,ctx,name,s,cdf in symbols():
        lower,upper=cutoff(r,cdf,s),cutoff(r,cdf,s-1);w=upper-lower
        need(w>0,'empty interval')
        k=16-w.bit_length();lo=(lo+lower)<<k;r=w<<k;L+=k
        trace.append(dict(x=x,y=y,skip_context=ctx,field=name,symbol=s,renorm=k,range=r,loaded_bits=L,interval_low=lo))
    p=lo+((16383-lo)%32768)
    need(lo<=p<lo+r and p<1<<L,'representative')
    raw=((1<<L)-1)^p;pad=(-L)%8
    data=(raw<<pad).to_bytes((L+7)//8,'big')
    # Replay parsing process separately on actual generated data, including final padding.
    stream=int.from_bytes(data,'big');total=len(data)*8;pos=15;R=32768;v=32767^(stream>>(total-15))
    for row,(_,_,_,_,s,cdf) in zip(trace,symbols()):
        z=next(j for j in range(len(cdf)) if v>=cutoff(R,cdf,j))
        need(z==s,'symbol replay mismatch')
        upper,lower=cutoff(R,cdf,z-1),cutoff(R,cdf,z)
        R=upper-lower;v-=lower;k=16-R.bit_length()
        R<<=k;need(pos+k<=total,'read bounds')
        new=(stream>>(total-pos-k))&((1<<k)-1);pos+=k;v=new^(((v+1)<<k)-1)
        need(0<=v<R and R==row['range'],'decoder range')
        row['replay_value']=v
    end=pos-15;remaining=total-pos
    need(len(data)==7 and pos==54 and R==33867 and end==39 and remaining==2,'tile shape')
    need(stream&((1<<(total-end))-1)==1<<(total-end-1),'termination')
    return obu(4,data),dict(symbols=trace,loaded_bits=pos,final_range=R,symbol_max_bits=remaining,trailing_bit_position=end,payload_bytes=len(data))
def reconstruct():
    # Actual DC prediction in raster SB order; neighbors come from prior reconstructed blocks.
    planes=[]
    for w,h,bs in [(W,H,64),(W//2,H//2,32),(W//2,H//2,32)]:
        out=bytearray(w*h)
        for y in range(0,h,bs):
            for x in range(0,w,bs):
                samples=[]
                if y:samples.extend(out[(y-1)*w+x:(y-1)*w+x+bs])
                if x:samples.extend(out[(y+j)*w+x-1] for j in range(bs))
                dc=(sum(samples)+len(samples)//2)//len(samples) if samples else 128
                for j in range(bs):out[(y+j)*w+x:(y+j)*w+x+bs]=bytes([dc])*bs
        planes.append(bytes(out))
    return b''.join(planes)
def timing(packets,related_bytes):
    need(2<=len(packets)<=4,'frame count')
    compressed=related_bytes-128;unc=W*H*15//8
    need(compressed>0 and Q(unc,compressed)>=Q(5,2),'compression ratio')
    rate=1500000;size=0;rows=[];fullness=sum(len(x)*8 for x in packets);peak=fullness
    need(peak<=rate,'buffer capacity')
    for i,p in enumerate(packets):
        size+=len(p)*8;rem=Q(7000+80*i,9000);end=rem+Q(80,9000);show=Q(7080+300*i,9000)
        arrival=Q(size,rate);need(arrival<=rem and end<=show and rem<1,'timing')
        fullness-=len(p)*8
        rows.append(dict(index=i,dfg_bytes=len(p),cumulative_bits=size,last_arrival=str(arrival),removal=str(rem),decode_end=str(end),presentation=str(show),fullness_after=fullness,decoder_refs=[i]*8,player_buffers=list(range(i+1))))
    need(fullness==0 and [len(p) for p in packets]==[197]+[174]*(len(packets)-1),'DFG shape')
    return dict(level='2.0',compressed_size=compressed,uncompressed_size=unc,compression_ratio=str(Q(unc,compressed)),minimum_ratio='5/2',display_rate=1474560,decode_rate=5529600,peak_buffer_bits=peak,buffer_capacity_bits=rate,frames=rows)
class InvalidInput(ValueError):pass
def encode(raw):
    if type(raw) is not bytes or len(raw)%FRAME or not 2<=len(raw)//FRAME<=4:raise InvalidInput('unsupported input length')
    if raw.count(128)!=len(raw):raise InvalidInput('unsupported input samples')
    count=len(raw)//FRAME;s,sl=seq();h,hl=header();t,tl=tile();recon=reconstruct()
    need(recon==raw[:FRAME],'prediction mismatch')
    packets=[obu(2,b'')+(s if i==0 else b'')+h+t for i in range(count)]
    ledger=timing(packets,len(h)+len(t))
    ivf=struct.pack('<4sHH4sHHIIII',b'DKIF',0,32,b'AV01',W,H,30,1,count,0)
    for i,p in enumerate(packets):ivf+=struct.pack('<IQ',len(p),i)+p
    return ivf,recon*count,dict(sequence=sl,frame=hl,tile=tl,level=ledger,ivf_sha256=hashlib.sha256(ivf).hexdigest(),recon_sha256=hashlib.sha256(recon*count).hexdigest())
def main():
    try:
        raw=sys.stdin.buffer.read(MAX_RAW+1)
        ivf,recon,ledger=encode(raw)
        # A single atomic JSON projection; never emit partial video on rejection.
        result=dict(admission='ACCEPTED',ivf=base64.b64encode(ivf).decode(),recon=base64.b64encode(recon).decode(),ledger=ledger)
        out=json.dumps(result,separators=(',',':'),allow_nan=False)
    except InvalidInput as e:
        print(json.dumps(dict(admission='INVALID_REQUEST',reason=str(e))),file=sys.stderr);return 2
    except Exception as e:
        print(json.dumps(dict(process_failure=str(e),primary_type=type(e).__name__)),file=sys.stderr);return 1
    print(out);return 0
if __name__=='__main__':raise SystemExit(main())
