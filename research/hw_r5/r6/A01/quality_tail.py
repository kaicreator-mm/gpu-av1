"""Aligned frame-quality evidence. No production qualification."""
import math,re
from measurement import require

def parse_frame_psnr(rows):
    require(len(rows)==360,'quality frame extent')
    values=[]
    for i,row in enumerate(rows):
        fields=dict(re.findall(r'\b([a-z_]+):\s*([^\s]+)',row))
        require(fields.get('n')==str(i+1),'quality frame ordinal')
        v=fields.get('psnr_y')
        require(v is not None,'missing luma PSNR')
        # Represent exact luma reconstruction explicitly in canonical JSON.
        if v=='inf':values.append(None);continue
        y=float(v);require(math.isfinite(y) and y>=0,'invalid luma PSNR')
        values.append(y)
    return values

def tail_compare(a,b):
    require(len(a)==len(b)==360,'aligned frame extent')
    worst=0.0;bad=[];exact_to_loss=[]
    for i,(x,y) in enumerate(zip(a,b)):
        require(all(v is None or type(v) in (int,float) and math.isfinite(v) and v>=0 for v in (x,y)),'invalid frame PSNR')
        if x is None:
            if y is not None:exact_to_loss.append(i);bad.append(i)
        elif y is not None:
            loss=max(0.,x-y);worst=max(worst,loss)
            if loss>2.:bad.append(i)
    return dict(worst_finite_loss_db=worst,new_over_2db_frames=bad,exact_to_loss_frames=exact_to_loss,pass_tail=not bad)
