#pragma once
#include <cstdint>
#include <stdexcept>
namespace hetero {
enum class AsyncStage : unsigned {descriptor,frame,compute,download};
// Owner-local gate. Only actual provider completion may call complete().
// A resident frame satisfies the initial dependency without a DMA event.
class AsyncStageGate {
    unsigned pending_{},done_{};
    bool failed_{};
    static constexpr unsigned bit(AsyncStage s){return 1u<<static_cast<unsigned>(s);}
    static constexpr unsigned uploads=3u;
public:
    explicit AsyncStageGate(bool frame_resident):done_(frame_resident?2u:0u){}
    bool ready(AsyncStage s,bool serialized=false)const noexcept{
        const auto k=static_cast<unsigned>(s);
        if(k>=4||failed_||(serialized&&pending_)||((pending_|done_)&bit(s)))return false;
        if(s==AsyncStage::compute)return (done_&uploads)==uploads;
        if(s==AsyncStage::download)return (done_&bit(AsyncStage::compute))!=0;
        return true;
    }
    void begin(AsyncStage s,bool serialized=false){if(!ready(s,serialized))throw std::logic_error("async stage not ready");pending_|=bit(s);}
    void complete(AsyncStage s){
        if(static_cast<unsigned>(s)>=4||failed_||!(pending_&bit(s)))throw std::logic_error("async stage completion");
        pending_&=~bit(s);done_|=bit(s);
    }
    void fail()noexcept{failed_=true;}
    bool failed()const noexcept{return failed_;}
    unsigned pending()const noexcept{return pending_;}
    bool terminal()const noexcept{return !failed_&&!pending_&&done_==15u;}
    bool completed(AsyncStage s)const noexcept{return static_cast<unsigned>(s)<4&&(done_&bit(s));}
    // Logical slots: pinned desc/out, device desc/out/frame, pinned frame,
    // scratch, immutable static table. Independent uploads may retire
    // their own pinned buffers while another upload is pending.
    bool can_retire(unsigned slot)const noexcept{
        if(failed_||slot>=8)return false;
        constexpr unsigned use[4]={ (1u<<0)|(1u<<2), (1u<<4)|(1u<<5), (1u<<2)|(1u<<3)|(1u<<4)|(1u<<6)|(1u<<7), (1u<<1)|(1u<<3) };
        for(unsigned i=0;i<4;++i)if((pending_&(1u<<i))&&(use[i]&(1u<<slot)))return false;
        return true;
    }
};
}
