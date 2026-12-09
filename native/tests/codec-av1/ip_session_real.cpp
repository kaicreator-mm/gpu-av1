#include "gav1/encoder.h"
#include <algorithm>
#include <fstream>
#include <iostream>
#include <limits>
#include <memory>
#include <stdexcept>
#include <vector>
using Bytes=std::vector<uint8_t>;
void need(bool x,const char* s){if(!x)throw std::runtime_error(s);}
void put(Bytes& b,uint64_t v,unsigned n){for(unsigned i=0;i<n;++i)b.push_back((v>>(8*i))&255);}
void write(const std::string& p,const uint8_t* b,size_t n){std::ofstream f(p,std::ios::binary);if(n)f.write(reinterpret_cast<const char*>(b),n);need(bool(f),"write");}
void write(const std::string& p,const Bytes& b){write(p,b.data(),b.size());}
int main(int argc,char** argv){try{
    need(argc==6,"algorithm source width height prefix");uint32_t w=std::stoul(argv[3]),h=std::stoul(argv[4]);size_t len=size_t(w)*h*3/2;
    need((w==640&&h==384)||(w==1920&&h==1080),"geometry");
    std::ifstream in(argv[2],std::ios::binary);Bytes frames[2]={Bytes(len),Bytes(len)};for(auto& f:frames){in.read(reinterpret_cast<char*>(f.data()),f.size());need(bool(in),"input extent");}
    gav1_encoder_config cfg{sizeof(cfg),w,h,30,1,2,208,1};gav1_ip_session* raw=nullptr;
    cfg.gop=1;need(gav1_ip_session_create(&cfg,argv[1],&raw)==GAV1_UNSUPPORTED&&!raw,"reject key-only config");
    cfg.gop=2;need(gav1_ip_session_create(&cfg,argv[1],&raw)==GAV1_OK&&raw,"create");
    std::unique_ptr<gav1_ip_session,decltype(&gav1_ip_session_destroy)> s(raw,gav1_ip_session_destroy);
    gav1_key_session* old=nullptr;need(gav1_key_session_create(&cfg,argv[1],&old)==GAV1_UNSUPPORTED&&!old,"old ABI unchanged");
    gav1_packet* pkt=nullptr;gav1_ip_diagnostics d{};d.struct_size=sizeof(d);
    need(gav1_ip_session_receive(raw,&pkt)==GAV1_AGAIN&&!pkt,"initial empty");
    need(gav1_ip_session_get_diagnostics(raw,&d)==GAV1_AGAIN,"no unpublished diagnostics");
    need(gav1_ip_session_submit(raw,frames[0].data(),len-1,0)==GAV1_INVALID,"short input");
    need(gav1_ip_session_submit(raw,frames[0].data(),len,std::numeric_limits<int64_t>::max())==GAV1_INVALID,"PTS overflow");
    Bytes recon,ivf{'D','K','I','F'};put(ivf,0,2);put(ivf,32,2);ivf.insert(ivf.end(),{'A','V','0','1'});put(ivf,w,2);put(ivf,h,2);put(ivf,30,4);put(ivf,1,4);put(ivf,2,4);put(ivf,0,4);
    std::unique_ptr<gav1_packet,decltype(&gav1_packet_destroy)> saved[2]={{nullptr,gav1_packet_destroy},{nullptr,gav1_packet_destroy}};
    for(unsigned i=0;i<2;++i){
        need(gav1_ip_session_submit(raw,frames[i].data(),len,i)==GAV1_OK,"real frame submit");
        if(!i){need(gav1_ip_session_submit(raw,frames[1].data(),len,1)==GAV1_AGAIN,"pending packet backpressure");}
        need(gav1_ip_session_get_diagnostics(raw,&d)==GAV1_OK&&d.frame_index==i&&d.key==1-i&&d.recon_size==len&&d.canonical_size&&d.tile_size,"committed diagnostics");
        const auto prefix=std::string(argv[5])+"-f"+std::to_string(i);
        write(prefix+".ledger",d.canonical,d.canonical_size);write(prefix+".proposals",d.proposals,d.proposals_size);write(prefix+".tile",d.tile,d.tile_size);
        recon.insert(recon.end(),d.recon,d.recon+d.recon_size);
        std::cout<<"{\"frame\":"<<i<<",\"key\":"<<d.key<<",\"sb\":"<<d.sb<<",\"candidates\":"<<d.candidates<<",\"ac\":"<<d.ac<<"}\n";
        need(gav1_ip_session_receive(raw,&pkt)==GAV1_OK&&pkt,"owned packet");saved[i].reset(pkt);pkt=nullptr;
        need(gav1_ip_session_receive(raw,&pkt)==GAV1_AGAIN&&!pkt,"drained");
        if(!i)need(gav1_ip_session_submit(raw,frames[1].data(),len,3)==GAV1_INVALID,"nonconsecutive pts");
        std::fill(frames[i].begin(),frames[i].end(),0);
    }
    need(gav1_ip_session_submit(raw,frames[1].data(),len,2)==GAV1_INVALID,"bounded GOP");
    need(gav1_ip_session_flush(raw)==GAV1_OK&&gav1_ip_session_receive(raw,&pkt)==GAV1_EOF&&!pkt,"flush EOF");
    s.reset();
    for(unsigned i=0;i<2;++i){gav1_packet_view v{};need(gav1_packet_get_view(saved[i].get(),&v)==GAV1_OK&&v.key==1-i&&v.pts==i&&v.dts==i&&v.duration==1,"packet survives owner");
      put(ivf,v.size,4);put(ivf,v.pts,8);ivf.insert(ivf.end(),v.data,v.data+v.size);}
    write(std::string(argv[5])+".ivf",ivf);write(std::string(argv[5])+".yuv",recon);
    raw=nullptr;need(gav1_ip_session_create(&cfg,argv[1],&raw)==GAV1_OK,"empty owner");s.reset(raw);need(gav1_ip_session_flush(raw)==GAV1_OK&&gav1_ip_session_receive(raw,&pkt)==GAV1_EOF&&!pkt,"empty flush");s.reset();
    raw=nullptr;need(gav1_ip_session_create(&cfg,"/nonexistent/gav1-algorithm.so",&raw)==GAV1_OK,"failure owner");s.reset(raw);
    need(gav1_ip_session_submit(raw,frames[0].data(),len,0)==GAV1_EXECUTION_FAILED,"actual backend failure");
    need(gav1_ip_session_receive(raw,&pkt)==GAV1_EXECUTION_FAILED&&!pkt&&gav1_ip_session_get_diagnostics(raw,&d)==GAV1_EXECUTION_FAILED&&gav1_ip_session_flush(raw)==GAV1_EXECUTION_FAILED&&gav1_ip_session_submit(raw,frames[0].data(),len,0)==GAV1_EXECUTION_FAILED,"failed owner latched");
    std::cout<<"{\"lifecycle\":\"PASS\",\"frames\":2}\n";return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}
