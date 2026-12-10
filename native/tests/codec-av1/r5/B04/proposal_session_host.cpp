#include "proposal_session.hpp"
#include <iostream>
#include <stdexcept>
using gav1::r5::tx::test::ProposalSession;
int main(){try{
    unsigned checks=0;
    auto need=[&](bool b){++checks;if(!b)throw std::runtime_error("session contract");};
    for(unsigned i=0;i<128;++i){
        ProposalSession s;
        need(s.owner()&&s.can_close());need(!s.finish(true));
        need(s.begin());need(!s.begin()&&!s.can_close()&&!s.close());
        bool foreign_rejected=false;
        std::thread other([&]{foreign_rejected=!s.owner()&&!s.begin()&&!s.finish(true)&&!s.can_close()&&!s.close();});other.join();need(foreign_rejected);
        need(s.finish(true)&&s.can_close());need(s.begin());
        need(s.finish(false));need(!s.begin()&&!s.finish(true));need(s.can_close());
        need(s.close());need(!s.begin()&&!s.close()&&!s.can_close());
    }
    std::cout<<"B04_SESSION_HOST checks="<<checks<<" cycles=128 PASS\n";
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
