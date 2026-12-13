"""Instrument exact original mixed test without changing any assertion.
Emit individual failed count predicates and relevant physical counters before the existing rejection.
"""
import hashlib,sys
from pathlib import Path
src=Path(sys.argv[1]); out=Path(sys.argv[2]); expected=sys.argv[3]
b=src.read_bytes();assert hashlib.sha256(b).hexdigest()==expected
s=b.decode(); start=s.index("        if(finals!=2||result.published_frames")
end=s.index('            throw std::runtime_error("semantic actual counts");',start)
needle=s[start:end];expr=needle.strip()[3:-1]
# Split only top-level disjunctions; nested predicates remain intact.
parts=[];depth=0;j=0;i=0
while i<len(expr):
    c=expr[i]
    if c=="(":depth+=1
    elif c==")":depth-=1
    if depth==0 and expr[i:i+2]=="||":
        parts.append(expr[j:i].strip());j=i+2;i+=1
    i+=1
parts.append(expr[j:].strip())
assert len(parts)>20 and depth==0
statements=[]
for k,v in enumerate(parts):
    label=" ".join(v.split())
    import json
    statements.append("        if("+v+")std::cerr<<"+json.dumps("FAILED_PREDICATE "+str(k)+" "+label+"\n")+";\n")
statements.append('        std::cerr<<"ACTUAL_COUNTS batches="<<gs.batches<<" compared="<<gs.compared<<" blocks="<<gs.blocks<<" launches="<<gs.gpu_launches<<" proofs="<<gs.proofs<<" transfers="<<gs.transfers<<" peak_live="<<p.declared_peak_live<<" numeric_window="<<numeric_window<<" sb="<<p.sb<<" physical_tasks="<<physical_tasks<<"\\n";\n')
with out.open("x") as f:f.write(s[:start]+"".join(statements)+s[start:])
print("instrumented",len(parts),"unchanged original predicates")
