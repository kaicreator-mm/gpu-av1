#pragma once
#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <span>
#include <stdexcept>
#include <vector>

namespace gav1::d01 {
// Single owner; one completed region-wave sequence per picture. Never
// cache completion proofs. Reference equality uses exact bytes, not hashes.
class ResidentFrameWindow {
public:
    static constexpr std::size_t frame_bytes=368640, waves_per_frame=300;
    explicit ResidentFrameWindow(unsigned limit):limit_(limit){
        check(limit==2||limit==4,"resident window bound");
    }
    bool begin(std::span<const uint8_t> reference){
        check(!failed_&&!active_&&frames_<limit_&&reference.size()==frame_bytes,"resident frame admission");
        bool same=frames_>0&&std::equal(reference.begin(),reference.end(),reference_.begin(),reference_.end());
        reference_.assign(reference.begin(),reference.end());
        active_=true;waves_=0;if(same)++reuses_;return same;
    }
    void wave(){check(!failed_&&active_&&waves_<waves_per_frame,"resident wave extent");++waves_;}
    void end(){check(!failed_&&active_&&waves_==waves_per_frame,"resident frame incomplete");active_=false;++frames_;}
    void fail() noexcept {failed_=true;}
    bool ready_to_close() const noexcept {return !failed_&&!active_&&frames_>0;}
    bool active() const noexcept {return active_;}
    unsigned frames() const noexcept {return frames_;}
    unsigned reuses() const noexcept {return reuses_;}
    unsigned waves() const noexcept {return waves_;}
private:
    void check(bool b,const char* why){if(!b){fail();throw std::runtime_error(why);}}
    unsigned limit_,frames_{},reuses_{},waves_{};bool active_{},failed_{};
    std::vector<uint8_t> reference_;
};
}
