#include "transfer_slots.hpp"
#include <iostream>
using r7::TransferSlots;
template<class F>bool rejects(F f){try{f();return false;}catch(const std::logic_error&){return true;}}
int main(){
 TransferSlots s(2);auto a=s.acquire(10),b=s.acquire(11);
 if(!rejects([&]{s.acquire(12);})||!rejects([&]{s.computed(a,10);})||!rejects([&]{s.uploaded(a,11);}))return 1;
 s.uploaded(b,11);s.computed(b,11);s.downloaded_and_consumed(b,11);
 auto c=s.acquire(12);if(c.slot!=b.slot||c.generation==b.generation||!rejects([&]{s.uploaded(b,11);}))return 2;
 s.uploaded(a,10);s.computed(a,10);if(!rejects([&]{s.acquire(13);}))return 3;
 s.abort();if(s.empty()||!rejects([&]{s.downloaded_and_consumed(a,10);})||!rejects([&]{s.acquire(14);}))return 4;
 s.drained(c,12);if(s.empty())return 5;s.drained(a,10);if(!s.empty())return 6;
 if(!rejects([&]{s.drained(a,10);}))return 7;
 std::cout<<"credit/order/reference/generation/abort/drain exact\n";
}
