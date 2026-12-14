#pragma once
#include "gav1/key_profile.h"
#include <stdexcept>
extern "C" GAV1_API gav1_status gav1_set_native_qindex(unsigned q);
extern "C" GAV1_API unsigned gav1_get_native_qindex(void);
namespace gav1 {
inline unsigned native_qindex(){return gav1_get_native_qindex();}
inline void set_native_qindex(unsigned q){
 if(gav1_set_native_qindex(q)!=GAV1_OK)throw std::runtime_error("unsupported or already configured native Q");
}
inline bool native_gpu_intra(){const auto q=native_qindex();return q>=128&&q<=208;}
inline unsigned native_qcontext(){const auto q=native_qindex();return q<=20?0:q<=60?1:q<=120?2:3;}
}
