#include "numeric_table_pack.hpp"
#include <algorithm>
#include <iostream>
using namespace gav1;
void need(bool x){if(!x)throw std::runtime_error("contract");}
int main(){
 std::vector<int> levels(3*4095),bases(15*(256+1024+4096));
 std::vector<int64_t> norms(45);
 for(unsigned sh=0;sh<3;++sh){auto* t=levels.data()+sh*4095;int step=4>>sh;t[0]=512/step+1;for(int j=0;j<t[0];++j)t[1+2*j]=-256+j*step;}
 for(size_t i=0;i<bases.size();++i)bases[i]=int(i%31)-15;
 for(size_t i=0;i<norms.size();++i)norms[i]=int64_t(i)*10000000000LL;
 auto a=pack_numeric_tables(levels,bases,norms);
 need(a.table==0&&a.basis==49144&&a.norm==371704&&a.bytes.size()==372064);
 need(std::memcmp(a.bytes.data()+a.table,levels.data(),levels.size()*sizeof(int))==0);
 need(std::memcmp(a.bytes.data()+a.basis,bases.data(),bases.size()*sizeof(int))==0);
 need(std::memcmp(a.bytes.data()+a.norm,norms.data(),norms.size()*sizeof(int64_t))==0);
 need(std::all_of(a.bytes.begin()+49140,a.bytes.begin()+49144,[](auto x){return x==0;}));
 auto b=pack_numeric_tables(levels,bases,norms);need(a.bytes==b.bytes);
 bases[0]=99;need(a.bytes!=pack_numeric_tables(levels,bases,norms).bytes);
 auto reject=[&]{try{pack_numeric_tables(levels,bases,norms);return false;}catch(const std::invalid_argument&){return true;}};
 levels[0]=2048;need(reject());levels[0]=129;
 levels[3]=levels[1];need(reject());levels[3]=-252;
 levels[3]=100;need(reject());levels[3]=-252;
 levels[1]=-254;need(reject());levels[1]=-256;
 norms.pop_back();need(reject());
 std::cout<<"layout=372064 bytes aligned, deterministic, exact bytes, 5 negative cases PASS\n";
}
