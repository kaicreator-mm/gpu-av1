#include "rdoq_native_abi.h"
#include "rdoq_generated.hpp"
#include <array>
#include <type_traits>
#include <bit>
static_assert(sizeof(R9TxbV1)==sizeof(Txb));
static_assert(std::is_trivially_copyable_v<Txb>);
extern "C" uint32_t r9_rdoq_abi_version(){return 1;}
extern "C" int r9_rdoq_v1(const R9TxbV1*j,const int32_t*c,int32_t*q,int32_t*d,uint16_t*e,const int16_t*scan,const int16_t*dq,const void*rate,uint32_t rsize,const void*ec,uint32_t esize){
 if(!j||!c||!q||!d||!e||!scan||!dq||!rate||!ec||rsize!=sizeof(LvMapCoeffCost)||esize!=sizeof(LvMapEobCost))return -1;
 auto t=std::bit_cast<Txb>(*j);
 if(t.tx_size>=19||t.tx_type>=16||!t.n||t.n>1024||t.n!=unsigned(get_txb_wide_tab[t.tx_size]*get_txb_high_tab[t.tx_size])||
 t.shift!=unsigned(av1_get_tx_scale_tab[t.tx_size])||t.plane>=2||t.is_inter||t.fast||t.use_sharpness||t.has_iq||t.delta_q_present>1||
 t.txb_skip_context<0||t.txb_skip_context>=13||t.dc_sign_context<0||t.dc_sign_context>=3||
 !t.eob||t.eob>t.n||*e!=t.eob||dq[0]<=0||dq[1]<=0)return 1;
 // Native provenance is authoritative. Retain this bounded check for
 // diagnostic entry; avoid arbitrary externally supplied rate tables.
 std::array<bool,1024> seen{};for(unsigned i=0;i<t.n;i++){int k=scan[i];if(k<0||unsigned(k)>=t.n||seen[k])return 1;seen[k]=true;}
 // Copy opaque native tables into local objects; do not type-pun a
 // differently declared C structure across the ABI boundary.
 LvMapCoeffCost cost;LvMapEobCost eobcost;
 std::memcpy(&cost,rate,sizeof(cost));std::memcpy(&eobcost,ec,sizeof(eobcost));
 optimize(t,c,q,d,e,scan,dq,nullptr,&cost,&eobcost);return 0;
}
