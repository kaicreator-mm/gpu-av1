"""Intra uniform TX depth selection, 64 prediction -> four TX32.

Each TX32 predicts from reconstructed preceding transform samples rather
than reusing a single 64x64 DC prediction. No chroma TX size change.
"""
import adaptive_partition as ap

# AV1 Default_Tx_64x64_Cdf / Default_Tx_32x32_Cdf, pinned spec.
CDF={64:((5782,11475,32768),(5782,11475,32768),(16803,22759,32768)),
     32:((12986,15180,32768),(12986,15180,32768),(24302,25602,32768))}
def depth_cdf(t,x,y,size):
    def width(c):return 0 if c is None else c[4] if len(c)>4 else c[0]
    ctx=int(width(t.cell(x,y-1))>=size)+int(width(t.cell(x-1,y))>=size)
    return CDF[size][ctx],ctx

def depth_rows(t,x,y,size,split):
    ap.ac.need(not split or size==64,"intra TX profile")
    cdf,ctx=depth_cdf(t,x,y,size);rows=[]
    ap.add(rows,"tx_depth",int(split),cdf,t.index,x,y,ctx)
    return rows

def read_depth(e,t,x,y,size):
    d=e.read(depth_cdf(t,x,y,size)[0])
    ap.ac.need(d==0 or (d==1 and size==64),"intra TX depth")
    return bool(d)

def profile(t,x,y,local):
    a,l=ap.sub_contexts(t,x,y,local)
    p=ap.sub_profile(a,l,ap.sub_sign_weights(t,y))
    # TX32 intra always uses DCT_DCT; no inter_tx_type symbol.
    p.pop("tx_type_cdf",None)
    return p

def predict(t,x,y,i,j,parts):
    px=(x+i)*32;py=(y+j)*32
    top=(parts[i]["recon"][-32:] if j else [t.edge(0,px+k,py-1) for k in range(32)] if py else [])
    last=min(31,t.visible_height-py-1) if t.visible_height is not None else 31
    left=([parts[j*2]["recon"][min(k,last)*32+31] for k in range(32)] if i else
          [t.edge(0,px-1,py+min(k,last)) for k in range(32)] if px else [])
    values=top+left
    return (sum(values)+len(values)//2)//len(values) if values else 128

def candidate(t,native,samples,x,y,ordinal):
    local={};parts=[];preds=[]
    for j in range(2):
        for i in range(2):
            a,b=x+i,y+j;pred=predict(t,x,y,i,j,parts)
            cs=ap.candidates(native,ap.quadrant(samples,i,j),pred,32,0,a,b,t.index,ordinal,profile(t,a,b,local),True)
            c=min(cs,key=lambda c:(c["sse"]+native.rd_lambda*c["bits"],c["bits"],c["sse"],c["key"]))
            local[a,b]=c["context"];parts.append(c);preds.append(pred)
    return dict(recon=ap.combine_subs(parts),sse=sum(c["sse"] for c in parts),bits=sum(c["bits"] for c in parts),
        rows=[r for c in parts for r in c["rows"]],context=(0,0),subcontexts=list(local.values()),
        nonzero=any(c["nonzero"] for c in parts),key=tuple(v for c in parts for v in c["key"]),
        dc_q=0,sse_dc=sum(c["sse_dc"] for c in parts),subparts=parts,intra_predictions=preds)

def decode(e,t,inverse,x,y,ordinal,qindex,skip):
    local={};parts=[];vectors=[]
    for j in range(2):
        for i in range(2):
            a,b=x+i,y+j;pred=predict(t,x,y,i,j,parts)
            v,c=([0]*1024,(0,0)) if skip else ap.read_coeff(e,0,profile(t,a,b,local))
            r=inverse(dict(size=32,qindex=qindex,ordinal=ordinal,coeff=v,prediction=[pred]*1024))
            ap.ac.need(r["status"]=="OK" and len(r["recon"])==1024,"intra TX inverse")
            local[a,b]=c;parts.append(r);vectors.append(v)
    return dict(recon=ap.combine_subs(parts),subcontexts=list(local.values())),vectors
