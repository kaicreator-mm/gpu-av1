#include "rate_control.h"
#include "gav1/entropy.h"
#include "gav1/coeff.h"
#include <array>
#include <vector>
#include <iostream>
#include <memory>
#include <algorithm>
#include <stdexcept>
unsigned checks=0;
void need(bool b,const char* m){++checks;if(!b)throw std::runtime_error(m);}
gav1_r5_rate_state get(gav1_r5_rate* s){gav1_r5_rate_state v{};need(gav1_r5_rate_get(s,&v)==GAV1_OK,"get");return v;}
bool same(gav1_r5_rate_state a,gav1_r5_rate_state b){return a.frames==b.frames&&a.bits==b.bits&&a.drained_bits==b.drained_bits&&a.underflow_bits==b.underflow_bits&&a.fullness==b.fullness&&a.qindex==b.qindex&&a.complexity==b.complexity&&a.pending==b.pending;}
// Actual native entropy bytes for a controlled coefficient-symbol workload.
// Uniform diagnostic CDFs, NOT a standard tile or encoder rate-point test.
unsigned payload(unsigned complexity,unsigned q){
    std::array<uint16_t,18> cdf{16384,32768,8192,16384,24576,32768,10922,21845,32768,5461,10922,16384,21845,27306,32768,0,0,0};
    std::vector<gav1_symbol> symbols;unsigned blocks=std::max(1u,complexity*16/(q-112));
    for(unsigned b=0;b<blocks;++b){
        gav1_sparse_coeff c{};c.tx_size=16u<<(b%3);c.scan[0]=(b%2?1:-1)*int(3+complexity/16);c.scan[1]=int(b%5)-2;c.eob=c.scan[1]?2:1;
        std::array<gav1_coeff_row,GAV1_COEFF_ROWS_MAX> rows{};size_t n=0;uint8_t cul,dc;
        need(gav1_coeff_plan(&c,0,0,1,rows.data(),rows.size(),&n,&cul,&dc)==GAV1_OK,"coeff symbols");
        for(size_t i=0;i<n;++i){auto r=rows[i];unsigned alpha=r.field==2?6:r.field==5||r.field==8?3:r.field==6||r.field==7?4:2,offset=alpha==6?9:alpha==3?6:alpha==4?2:0;need(r.symbol>=0&&unsigned(r.symbol)<alpha,"symbol alphabet");symbols.push_back({offset,uint16_t(alpha),uint16_t(r.symbol)});}
    }
    std::vector<uint8_t> data((15+13*symbols.size()+7)/8);std::vector<gav1_entropy_state> states(symbols.size());size_t written=0;
    need(gav1_entropy_encode(symbols.data(),symbols.size(),cdf.data(),cdf.size(),data.data(),data.size(),&written,states.data())==GAV1_OK,"entropy payload");
    return written*8;
}
int main(){try{
    unsigned trials=0,commits=0,under=0;
    for(unsigned rate:{300000u,600000u,1200000u}){
        gav1_r5_rate_config cfg{sizeof(cfg),rate,rate*2,rate,160};gav1_r5_rate* raw=nullptr;need(gav1_r5_rate_create(&cfg,&raw)==GAV1_OK,"create");std::unique_ptr<gav1_r5_rate,decltype(&gav1_r5_rate_destroy)> s(raw,gav1_r5_rate_destroy);
        for(unsigned frame=0;frame<12;++frame){
            auto prev=get(raw);gav1_r5_plan p{},next{};gav1_r5_decision d{};unsigned complexity=std::array<unsigned,4>{128,384,768,256}[frame%4];need(gav1_r5_rate_begin(raw,complexity,&p)==GAV1_OK,"begin");need(gav1_r5_rate_begin(raw,complexity,&next)==GAV1_INVALID,"one pending");std::array<unsigned,3> qs{},bs{};unsigned n=0;
            auto pending=get(raw);need(gav1_r5_rate_observe(raw,p.token+1,p.qindex,32,&next,&d)==GAV1_INVALID&&same(pending,get(raw)),"stale unchanged");
            gav1_status status;
            do{need(n<3,"trial bound");qs[n]=p.qindex;bs[n]=payload(complexity,p.qindex);for(unsigned j=0;j<n;++j)need(qs[j]!=qs[n],"distinct trial");++n;++trials;status=gav1_r5_rate_observe(raw,p.token,p.qindex,bs[n-1],&next,&d);if(status==GAV1_AGAIN)p=next;}while(status==GAV1_AGAIN);
            need(status==GAV1_OK,"feasible packet");unsigned best=UINT32_MAX,q=0;for(unsigned i=0;i<n;++i)if(bs[i]<=p.room_bits){unsigned delta=bs[i]>p.budget_bits?bs[i]-p.budget_bits:p.budget_bits-bs[i];if(delta<best||(delta==best&&qs[i]<q)){best=delta;q=qs[i];}}
            need(d.qindex==q&&d.trial_count==n,"observed best");auto bad=d;++bad.bits;need(gav1_r5_rate_commit(raw,&bad)==GAV1_INVALID&&same(pending,get(raw)),"forged commit unchanged");
            need(gav1_r5_rate_commit(raw,&d)==GAV1_OK,"commit");++commits;auto v=get(raw);need(v.frames==prev.frames+1&&v.bits==prev.bits+d.bits&&v.fullness<=cfg.buffer_bits&&v.fullness+v.drained_bits==cfg.initial_fullness+v.bits,"buffer conservation");need(gav1_r5_rate_commit(raw,&d)==GAV1_INVALID,"duplicate commit");
        }
        auto v=get(raw);under+=v.underflow_bits!=0;std::cout<<"RATE_DIAG target="<<rate<<" frames="<<v.frames<<" bits="<<v.bits<<" fullness="<<v.fullness<<" underflow="<<v.underflow_bits<<" q="<<v.qindex<<"\n";
    }
    gav1_r5_rate_config cfg{sizeof(cfg),30,10,10,240};gav1_r5_rate* s=nullptr;need(gav1_r5_rate_create(&cfg,&s)==GAV1_OK,"tiny buffer");gav1_r5_plan p{},n{};gav1_r5_decision d{};need(gav1_r5_rate_begin(s,128,&p)==GAV1_OK,"tiny begin");need(gav1_r5_rate_observe(s,p.token,p.qindex,100,&n,&d)==GAV1_EXECUTION_FAILED,"unreachable hold");need(gav1_r5_rate_abort(s,p.token)==GAV1_OK,"abort");auto v=get(s);need(!v.frames&&!v.bits&&v.fullness==10&&!v.pending,"abort unchanged");gav1_r5_rate_destroy(s);
    std::cout<<"C01_RATE checks="<<checks<<" commits="<<commits<<" trials="<<trials<<" underflow_sessions="<<under<<" PASS\n";
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}
