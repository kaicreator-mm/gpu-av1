#include "sparse_wire.hpp"
#include <iostream>
#include <limits>
using namespace gav1::r5::tx;
unsigned checks=0;
void need(bool b,const char* why){++checks;if(!b)throw std::runtime_error(why);}
template<class F>void reject(F f){bool b=false;try{f();}catch(const std::exception&){b=true;}need(b,"expected reject");}
int main(){try{
    for(unsigned count:{1u,8u,32u,64u}){
        std::vector<Block> b(count);std::vector<std::vector<uint8_t>> src(count),pred(count);
        for(unsigned i=0;i<count;++i){unsigned n=16u<<(i%3);src[i].assign(n*n,uint8_t(i+3));pred[i].assign(n*n,uint8_t(i+7));b[i].coeff.tx_size=n;b[i].qindex=32+i;b[i].ordinal=UINT32_MAX-i;b[i].source=src[i];b[i].prediction=pred[i];if(i%2){b[i].coeff.scan[0]=-12;b[i].coeff.scan[15]=63;b[i].coeff.eob=16;}}
        auto w=pack_sparse(b,count);auto l=plan_sparse(b,count);
        std::vector<uint8_t> stage(l.input_bytes+16,0xa5);std::vector<unsigned> off(2*count+4,UINT32_MAX);
        auto direct=pack_sparse_into(b,count,stage,off);
        need(direct.input_bytes==w.input.size()&&direct.output_bytes==w.output_bytes,"direct extent");
        need(std::equal(w.input.begin(),w.input.end(),stage.begin())&&std::equal(w.offsets.begin(),w.offsets.end(),off.begin()),"direct parity");
        need(std::all_of(stage.end()-16,stage.end(),[](auto x){return x==0xa5;})&&std::all_of(off.end()-4,off.end(),[](auto x){return x==UINT32_MAX;}),"canary");
        std::fill(stage.begin(),stage.end(),0xa5);std::fill(off.begin(),off.end(),UINT32_MAX);
        auto invalid=b;invalid.back().coeff.eob=17;reject([&]{pack_sparse_into(invalid,count,stage,off);});
        reject([&]{pack_sparse_into(b,count,std::span(stage).first(l.input_bytes-1),off);});
        reject([&]{pack_sparse_into(b,count,stage,std::span(off).first(2*count-1));});
        need(std::all_of(stage.begin(),stage.end(),[](auto x){return x==0xa5;})&&std::all_of(off.begin(),off.end(),[](auto x){return x==UINT32_MAX;}),"reject leaves staging unchanged");
        // Synthetic response records exercise publication only, not CUDA math.
        std::vector<uint8_t> response(l.output_bytes,37);std::vector<Result> results(count);
        auto put=[&](size_t i,uint32_t id,uint32_t status,int32_t score){auto* q=response.data()+l.offsets[2*i+1];std::memcpy(q,&id,4);std::memcpy(q+4,&status,4);std::memcpy(q+8,&score,4);};
        for(size_t i=0;i<count;++i){results[i].recon.reserve(l.pixels[i]);results[i].recon.assign(3,99);results[i].ordinal=42;put(i,l.ids[i],i%2?258:0,i%2?-1:7);}
        auto before=results;auto check_unchanged=[&]{need(results==before,"no partial publication");};
        put(count-1,123,0,7);reject([&]{unpack_sparse_into(l,response,results);});check_unchanged();
        put(count-1,l.ids[count-1],0,-1);reject([&]{unpack_sparse_into(l,response,results);});check_unchanged();
        put(count-1,l.ids[count-1],1,-1);reject([&]{unpack_sparse_into(l,response,results);});check_unchanged();
        put(count-1,l.ids[count-1],count%2?0:258,count%2?7:-1);
        reject([&]{unpack_sparse_into(l,std::span(response).first(response.size()-1),results);});check_unchanged();
        auto wrong=l;wrong.offsets[2*(count-1)+1]++;reject([&]{unpack_sparse_into(wrong,response,results);});check_unchanged();
        std::vector<Result> too_small(count);reject([&]{unpack_sparse_into(l,response,too_small);});need(too_small==std::vector<Result>(count),"no allocation on reject");
        unpack_sparse_into(l,response,results);
        for(size_t i=0;i<count;++i){auto& r=results[i];need(r.ordinal==l.ids[i]&&r.status==(i%2?258u:0u)&&r.sse==(i%2?-1:7),"result header");need(i%2?r.recon.empty():r.recon.size()==l.pixels[i]&&std::all_of(r.recon.begin(),r.recon.end(),[](auto v){return v==37;}),"result payload");}
        size_t ni=0,no=0;
        for(unsigned i=0;i<count;++i){auto p=src[i].size();need(w.offsets[2*i]==ni&&w.offsets[2*i+1]==no,"offsets");need(w.ids[i]==b[i].ordinal&&w.pixels[i]==p,"identity");std::array<int32_t,20> h{};std::memcpy(h.data(),w.input.data()+ni,80);uint32_t id;std::memcpy(&id,&h[2],4);need(h[0]==b[i].coeff.tx_size&&h[1]==int32_t(b[i].qindex)&&id==b[i].ordinal&&h[3]==b[i].coeff.eob,"header");for(unsigned k=0;k<16;++k)need(h[4+k]==b[i].coeff.scan[k],"coeff");need(std::equal(src[i].begin(),src[i].end(),w.input.begin()+ni+80),"source");need(std::equal(pred[i].begin(),pred[i].end(),w.input.begin()+ni+80+p),"prediction");ni+=80+2*p;no+=12+p;}
        need(w.input.size()==ni&&w.output_bytes==no&&ni<=count*(80+8192)&&no<=count*(12+4096),"bounded extent");
        auto bad=b;bad[0].coeff.eob=17;reject([&]{pack_sparse(bad,count);});bad=b;bad[0].qindex=0;reject([&]{pack_sparse(bad,count);});bad=b;bad[0].coeff.scan[0]=1024;reject([&]{pack_sparse(bad,count);});bad=b;bad[0].source=bad[0].source.first(1);reject([&]{pack_sparse(bad,count);});bad=b;bad[0].coeff.tx_size=8;reject([&]{pack_sparse(bad,count);});if(count>1){bad=b;bad[1].ordinal=bad[0].ordinal;reject([&]{pack_sparse(bad,count);});}reject([&]{pack_sparse(b,count-1);});
    }
    reject([]{pack_sparse({},64);});reject([]{pack_sparse({},65);});
    std::cout<<"B04_WIRE checks="<<checks<<" blocks=105 PASS\n";
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}
