"""Actual C ABI differential against independent Python frame/scan contracts."""
import argparse,ctypes as C,sys,random,json,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/"g06i"))
from encode_cli import NativeCPU
from codec_aligned import edge_pad
import ac_wire as ac
class Coeff(C.Structure):
    _fields_=[("tx_size",C.c_uint16),("eob",C.c_uint16),("scan",C.c_int16*16)]
class View(C.Structure):
    _fields_=[("visible_width",C.c_uint32),("visible_height",C.c_uint32),("padded_width",C.c_uint32),("padded_height",C.c_uint32),("epoch",C.c_uint64),("plane",C.POINTER(C.c_uint8)*3),("stride",C.c_size_t*3),("bytes",C.c_size_t*3)]
def main():
    p=argparse.ArgumentParser();p.add_argument("--lib",type=Path,required=True);p.add_argument("--native-input",type=Path,required=True);p.add_argument("--small-input",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    sha=lambda b:hashlib.sha256(b).hexdigest()
    lib=C.CDLL(str(a.lib.resolve()));ptr=C.c_void_p
    lib.gav1_frame_create.argtypes=[C.c_uint32,C.c_uint32,C.c_uint64,ptr,C.c_size_t,C.POINTER(ptr)]
    lib.gav1_frame_get_view.argtypes=[ptr,C.POINTER(View)];lib.gav1_frame_destroy.argtypes=[ptr];lib.gav1_frame_destroy.restype=None
    lib.gav1_coeff_pack.argtypes=[C.c_uint16,C.POINTER(C.c_int32),C.c_size_t,C.POINTER(Coeff)]
    lib.gav1_coeff_unpack.argtypes=[C.POINTER(Coeff),C.POINTER(C.c_int32),C.c_size_t]
    assert lib.gav1_data_abi_version()==1
    frames=[]
    for path,w,h,expected in ((a.small_input,640,384,"b422499a5225796bcc20cc092c9c6fd1b9b71e52c5c79cbe62dcd068d5488b96"),(a.native_input,1920,1080,"0aed5919cdebf1fa70d13c9e126600ad67ef183c8e35a1d34f8050597a820daa")):
        allraw=path.read_bytes();assert sha(allraw)==expected
        raw=allraw[:w*h*3//2];buf=C.create_string_buffer(raw);f=ptr()
        assert lib.gav1_frame_create(w,h,11,buf,len(raw),C.byref(f))==0
        try:
            C.memset(buf,0,len(raw));v=View();assert lib.gav1_frame_get_view(f,C.byref(v))==0
            got=b"".join(C.string_at(v.plane[i],v.bytes[i]) for i in range(3));ref=edge_pad(raw,(w,h)) if h==1080 else raw
            assert got==ref and v.epoch==11 and (v.visible_width,v.visible_height)==(w,h)
            frames.append(dict(geometry=[w,h],bytes=len(got),sha256=sha(got)))
        finally:lib.gav1_frame_destroy(f)
    rng=random.Random(3);cases=0;rejects=0
    for n in (16,32,64):
        length=min(n,32)**2;scan=ac.scan_for(n)
        for eob in range(17):
            for _ in range(10):
                v=[0]*length
                for i in range(eob):v[scan[i]]=rng.randint(-1023,1023) if i==0 else rng.randint(-63,63)
                if eob and not v[scan[eob-1]]:v[scan[eob-1]]=1
                ac.validate_coeff(v,n);arr=(C.c_int32*length)(*v);out=(C.c_int32*length)();z=Coeff()
                assert lib.gav1_coeff_pack(n,arr,length,C.byref(z))==0 and z.eob==eob and list(z.scan)==[v[i] for i in scan]
                assert lib.gav1_coeff_unpack(C.byref(z),out,length)==0 and list(out)==v
                cases+=1
        for index,value in ((scan[0],1024),(scan[1],-64),(length-1,1)):
            arr=(C.c_int32*length)();arr[index]=value;z=Coeff();z.eob=99
            assert lib.gav1_coeff_pack(n,arr,length,C.byref(z))==1 and z.eob==99;rejects+=1
    result=dict(schema="hw-r3.p01.data-abi.v1",exact=True,abi=1,coeff_cases=cases,rejected_coeff_cases=rejects,frames=frames,library_sha256=sha(a.lib.read_bytes()),scope="native data ABI only, no encoder implementation, no actual asynchronous allocation or GPU execution")
    a.out.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n");print(json.dumps(result,sort_keys=True))
if __name__=="__main__":main()
