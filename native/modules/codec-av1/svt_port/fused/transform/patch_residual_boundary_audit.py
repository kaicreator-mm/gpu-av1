"""Private shadow audit of the omitted transform energy side effect.
No route/admission changes; only selected native GPU shadow calls are audited.
"""
from pathlib import Path
import sys

def once(s,a,b):
    if s.count(a)!=1:
        raise ValueError('anchor count: '+a)
    return s.replace(a,b,1)

p=Path(sys.argv[1]); out=Path(sys.argv[2]); s=p.read_text()
a='static _Atomic uint64_t r9_residual_used,r9_residual_checked,r9_residual_eligible;'
s=once(s,a,a+'\nstatic _Atomic uint64_t r9_energy_checked,r9_energy_nonzero,r9_energy_tx16,r9_energy_tx32,r9_energy_native_tx_ns;')
a=' if(r9_residual_call)fprintf(stderr,"R9_RESIDUAL_LIVE'
s=once(s,a,''' if(r9_residual_call)fprintf(stderr,"R9_RESIDUAL_BOUNDARY energy_checked=%" PRIu64 " nonzero_before=%" PRIu64 " tx16=%" PRIu64 " tx32=%" PRIu64 " native_tx_ns=%" PRIu64 "\\n",atomic_load(&r9_energy_checked),atomic_load(&r9_energy_nonzero),atomic_load(&r9_energy_tx16),atomic_load(&r9_energy_tx32),atomic_load(&r9_energy_native_tx_ns));
'''+a)
a='''        svt_aom_estimate_transform(r9_residual,r9_stride,coeff,NOT_USED_VALUE,txsize,r9_energy,bit_depth,tx_type,PLANE_TYPE_Y,r9_shape);
        if(memcmp(coeff,r9_residual_c,n_coeffs*4))abort();'''
s=once(s,a,'''        if(!r9_energy)abort();
        uint64_t before_energy=*r9_energy,t=r9_now();
        svt_aom_estimate_transform(r9_residual,r9_stride,coeff,NOT_USED_VALUE,txsize,r9_energy,bit_depth,tx_type,PLANE_TYPE_Y,r9_shape);
        atomic_fetch_add(&r9_energy_native_tx_ns,r9_now()-t);
        if(*r9_energy!=before_energy){fprintf(stderr,"R9 residual energy side effect mismatch tx=%d\\n",txsize);abort();}
        atomic_fetch_add(&r9_energy_checked,1);
        atomic_fetch_add(&r9_energy_nonzero,before_energy!=0);
        if(txsize==TX_16X16)atomic_fetch_add(&r9_energy_tx16,1);
        else if(txsize==TX_32X32)atomic_fetch_add(&r9_energy_tx32,1);
        else abort();
        if(memcmp(coeff,r9_residual_c,n_coeffs*4))abort();''')
out.write_text(s)
