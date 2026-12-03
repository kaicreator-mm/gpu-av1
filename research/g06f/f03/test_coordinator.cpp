#include "coordinator.hpp"
#include <cassert>
#include <iostream>
struct Close { unsigned cleanup_errors; bool quarantined; std::string first_cleanup_error; };
int main() {
    for (bool quarantine : {false,true}) {
        unsigned dispatched=0, published=0;
        try {
            run_and_publish(4,[&](unsigned i) {
                ++dispatched;
                return i==1 ? Close{1,quarantine,"first injected close error"} : Close{0,false,""};
            },[&]{++published;});
            assert(false);
        } catch(const std::runtime_error& e) {
            assert(std::string(e.what()).find("first injected close error")!=std::string::npos);
        }
        assert(dispatched==2 && published==0);
    }
    unsigned dispatched=0,published=0;
    run_and_publish(4,[&](unsigned){++dispatched; return Close{0,false,""};},[&]{++published;});
    assert(dispatched==4 && published==1);
    try {
        run_and_publish(1,[](unsigned){return Close{0,true,"unknown completion"};},[&]{assert(false);});
        assert(false);
    } catch (const std::runtime_error&) {}
    std::cout << "PASS coordinator 4 cases\n";
}
