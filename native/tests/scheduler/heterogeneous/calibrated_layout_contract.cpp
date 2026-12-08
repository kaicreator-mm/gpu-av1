#include "hetero/calibrated_layout.hpp"
#include <array>
#include <iostream>
using namespace hetero;
void need(bool b){if(!b)throw std::logic_error("layout contract");}
int main(){try{
    std::array<std::pair<unsigned,unsigned>,2> a{{{1,24},{2,16}}};
    std::array<LayoutChoice,2> b{{{1,24,100},{2,16,90}}};
    need(choose_calibrated_layout(b,a).slots==2);
    b[0].cost_ns=90;need(choose_calibrated_layout(b,a).slots==1);
    bool denied=false;try{choose_calibrated_layout(std::span(b).first(1),a);}catch(const std::logic_error&){denied=true;}need(denied);
    b[1]={2,24,1};denied=false;try{choose_calibrated_layout(b,a);}catch(const std::logic_error&){denied=true;}need(denied);
    b[1]=b[0];denied=false;try{choose_calibrated_layout(b,a);}catch(const std::logic_error&){denied=true;}need(denied);
    std::cout<<"calibrated layout contracts PASS\n";return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
