"""Apply SIMD-only delta to the isolated compact candidate, never the shared source."""
import hashlib,json,sys
from pathlib import Path
p=Path(sys.argv[1])/"native/modules/codec-av1/physical/src/resident_numeric.cpp"
data=p.read_bytes()
blob=lambda b:hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()
if blob(data)!="3e53ae1702b523378765a58ab4c60738e556bd07":raise ValueError("compact source identity")
s=data.decode()
def change(a,b):
    global s
    if s.count(a)!=1:raise ValueError("source anchor drift "+a[:70])
    s=s.replace(a,b)
change('#include "gav1/resident_numeric.hpp"', '#include "gav1/resident_numeric.hpp"\n#include "compact_restore_simd.hpp"')
change('''     if(compact&&(lane==0||lane==3)){''','''     uint64_t sse=0;
     if(compact&&(lane==0||lane==3)){''')
change('''       auto t=native_numeric_tables();std::array<std::map<int,int>,3> result;
       for(unsigned shape=0;shape<3;++shape){auto* v=t.levels.data()+shape*4095;for(int i=0;i<v[0];++i)result[shape].emplace(v[2+2*i],v[1+2*i]);}''','''       auto t=native_numeric_tables();std::array<std::array<int,2047>,3> result;
       for(unsigned shape=0;shape<3;++shape){result[shape].fill(1000);auto* v=t.levels.data()+shape*4095;for(int i=0;i<v[0];++i)result[shape].at(v[2+2*i]+1023)=v[1+2*i];}''')
change('''      int delta=0;if(lane==0){const auto& l=levels[d.n==16?0:d.n==32?1:2];auto it=l.find(q[0]);need(it!=l.end(),"compact canonical level");delta=it->second;}
      for(unsigned t=0;t<nn;++t){const auto at=d.origin+(t/d.n)*d.stride+t%d.n;pixels[t]=uint8_t(std::clamp(int(pool[frame_bytes+at])+delta,0,255));}''','''      int delta=0;if(lane==0){const auto& l=levels[d.n==16?0:d.n==32?1:2];delta=l.at(q[0]+1023);need(delta>=-256&&delta<=256,"compact canonical level");}
      sse=compact_research::restore_sse(pool.data()+d.origin,pool.data()+frame_bytes+d.origin,d.stride,d.n,delta,pixels.data(),true);''')
change('''      std::copy_n(p,nn,pixels.begin());
     }
     uint64_t sse=0;for(unsigned t=0;t<nn;++t){int x=int(pool[d.origin+(t/d.n)*d.stride+t%d.n])-pixels[t];sse+=x*x;}''','''      if(compact)sse=compact_research::restore_sse(pool.data()+d.origin,p,d.stride,d.n,0,pixels.data(),false);
      else{std::copy_n(p,nn,pixels.begin());for(unsigned t=0;t<nn;++t){int x=int(pool[d.origin+(t/d.n)*d.stride+t%d.n])-pixels[t];sse+=x*x;}}
     }''')
tmp=p.with_suffix(".cpp.simd-tmp");tmp.write_text(s);tmp.replace(p)
print(json.dumps({"path":str(p),"blob":blob(s.encode())}))
