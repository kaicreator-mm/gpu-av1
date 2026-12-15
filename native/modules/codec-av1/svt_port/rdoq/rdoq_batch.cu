// One independent native TXB per thread. Keep the reverse scan and context
// updates serial within the TXB. Group similar shapes in the host scheduler.
// All arenas and rate table indices are validated and retained by caller.
#include "rdoq_generated.hpp"
struct Job { Txb txb; uint32_t coeff_off,scan_off,iq_off,rate_index,eob_rate_index,dq_off; };
extern "C" __global__ void r9_rdoq_batch(const Job*jobs,uint32_t count,
 const TranLow*coeff,TranLow*q,TranLow*dq,const int16_t*scan,const int16_t*dequant,
 const QmVal*iq,const LvMapCoeffCost*cost,const LvMapEobCost*ec,uint16_t*eobs){
 uint32_t i=blockIdx.x*blockDim.x+threadIdx.x;if(i>=count)return;
 Job j=jobs[i];uint16_t e=j.txb.eob;
 optimize(j.txb,coeff+j.coeff_off,q+j.coeff_off,dq+j.coeff_off,&e,
 scan+j.scan_off,dequant+j.dq_off,j.txb.has_iq?iq+j.iq_off:nullptr,cost+j.rate_index,ec+j.eob_rate_index);
 eobs[i]=e;
}
