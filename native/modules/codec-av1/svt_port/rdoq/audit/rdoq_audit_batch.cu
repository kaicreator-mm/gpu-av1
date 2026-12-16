// Diagnostic-only direct GPU output of internal optimize_b state.
#include "rdoq_audit.hpp"
struct Job { Txb txb; uint32_t coeff_off,scan_off,iq_off,rate_index,eob_rate_index,dq_off; };
static_assert(sizeof(Job)==96 && sizeof(RdAudit)==24,"audit ABI");
extern "C" __global__ void r9_rdoq_audit_batch(const Job*jobs,uint32_t count,
 const TranLow*coeff,TranLow*q,TranLow*dq,const int16_t*scan,const int16_t*dequant,
 const QmVal*iq,const LvMapCoeffCost*cost,const LvMapEobCost*ec,uint16_t*eobs,RdAudit*audit,uint8_t*culs){
 unsigned i=blockIdx.x*blockDim.x+threadIdx.x;if(i>=count)return;
 Job j=jobs[i];uint16_t e=j.txb.eob;
 optimize(j.txb,coeff+j.coeff_off,q+j.coeff_off,dq+j.coeff_off,&e,
 scan+j.scan_off,dequant+j.dq_off,j.txb.has_iq?iq+j.iq_off:nullptr,cost+j.rate_index,ec+j.eob_rate_index,audit+i);
 eobs[i]=e;
 unsigned cul=0;for(unsigned k=0;k<e;++k){int v=q[j.coeff_off+scan[j.scan_off+k]];cul+=v<0?-int64_t(v):v;if(cul>=63){cul=63;break;}}
 int dc=q[j.coeff_off];if(dc<0)cul|=64;else if(dc>0)cul+=128;culs[i]=cul;
}
