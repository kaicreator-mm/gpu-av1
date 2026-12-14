// R8 engineering Q selection and inter-only numeric-table admission.
#include "gav1/native_quantizer.hpp"
#include "gav1/numeric_table_pack.hpp"
#include <array>
#include <cstdlib>
#include <iostream>
#include <stdexcept>
#include <vector>
void need(bool b){if(!b)throw std::runtime_error("R8 Q contract");}
int main(int argc,char**argv){
 need(argc==2);
 unsigned q=std::stoul(argv[1]);
 need(gav1_get_native_qindex()==208);
 need(gav1_set_native_qindex(7)!=GAV1_OK&&gav1_get_native_qindex()==208);
 gav1::set_native_qindex(q);
 need(gav1_get_native_qindex()==q);
 need(gav1_set_native_qindex(208)!=GAV1_OK&&gav1_get_native_qindex()==q);
 need(gav1::native_gpu_intra()==(q>=128&&q<=208));
 need(gav1::native_qcontext()==(q<=20?0:q<=60?1:q<=120?2:3));
 std::vector<int> levels(3*4095),bases(15*(256+1024+4096));
 std::vector<int64_t> norms(45,1);
 // A strictly ordered bounded inter domain, deliberately NOT enough for intra.
 for(unsigned sh=0;sh<3;++sh){
  auto* t=levels.data()+4095*sh;t[0]=3;
  t[1]=-19;t[2]=-7;t[3]=0;t[4]=0;t[5]=21;t[6]=8;
 }
 auto reject=[&](bool inter){try{gav1::pack_numeric_tables(levels,bases,norms,inter);return false;}catch(const std::invalid_argument&){return true;}};
 need(reject(false));auto a=gav1::pack_numeric_tables(levels,bases,norms,true);
 need(a.bytes.size()==372064);
 levels[4]=1;need(reject(true));levels[4]=0;
 levels[2]=-1024;need(reject(true));levels[2]=-7;
 levels[1]=-257;need(reject(true));levels[1]=-19;
 levels[5]=-1;need(reject(true));levels[5]=21;
 levels[0]=2048;need(reject(true));levels[0]=3;
 need(gav1::pack_numeric_tables(levels,bases,norms,true).bytes==a.bytes);
 std::cout<<"Q="<<q<<" canonical DSO state and inter-only domain negatives PASS\n";
}
