#pragma once
// Resident native reference upload, with R8 operation/reader proofs.
// Native owner provides exact padded frame arena and retains its wrapper.
#include "device_session.hpp"
#include "segment_graph.hpp"
#include "hetero/cuda_completion.hpp"
#include <cstring>
namespace r9svt {
struct ResidentView {FrameBinding binding;uint64_t device;};
class ResidentFrames:public std::enable_shared_from_this<ResidentFrames>{
 struct Frame {std::unique_ptr<hetero::VersionLifetime> lifetime;uint64_t address{},bytes{};unsigned readers{};};
 hetero::CudaDriver& api_;std::shared_ptr<DeviceSession> session_;LaneView lane_;
 std::vector<Frame> frames_;const std::thread::id owner_=std::this_thread::get_id();
 enum class Upload {idle,prepared,submitted,visible,failed};
 Upload state_=Upload::idle;size_t uploading_{};std::optional<hetero::Operation> producer_;
 static void need(bool b,const char*m){if(!b)throw std::logic_error(m);}
 static void check(int rc,const char*m){if(rc)throw std::runtime_error(std::string(m)+":"+std::to_string(rc));}
 void owned()const{need(owner_==std::this_thread::get_id(),"frame owner");}
 Frame& frame(size_t i,hetero::Id epoch){
  owned();auto& f=frames_.at(i);need(f.lifetime&&f.lifetime->id().version==epoch,"frame version");return f;
 }
 void poison()noexcept{state_=Upload::failed;if(uploading_<frames_.size()&&frames_[uploading_].lifetime)frames_[uploading_].lifetime->quarantine();}
public:
 ResidentFrames(hetero::CudaDriver& api,std::shared_ptr<DeviceSession> session,LaneView lane)
 :api_(api),session_(std::move(session)),lane_(lane),frames_(session_->frame_count()){
  need(lane.pinned&&lane.pinned_bytes&&lane.stream&&lane.event&&!frames_.empty(),"upload lane");
 }
 bool idle()const{owned();if(state_!=Upload::idle)return false;for(auto& f:frames_)if(f.lifetime)return false;return true;}
 // Build version BEFORE producer admission (R8 contract). Source bytes
 // copied to exclusive precharged staging, native wrapper hold transferred
 // into session slot. Owner must explicitly stop/abort if preparation fails.
 void prepare(size_t i,hetero::Id epoch,std::span<const uint8_t> source,std::shared_ptr<void> native_hold,const hetero::Operation& op){
  owned();need(state_==Upload::idle&&i<frames_.size()&&!frames_[i].lifetime&&native_hold&&source.data()&&source.size()<=session_->frame_capacity(i)&&!source.empty()&&source.size()<=lane_.pinned_bytes,"upload prepare");
  auto life=std::make_unique<hetero::VersionLifetime>(session_->frame_version(i,epoch),op);
  uint64_t address=session_->acquire_frame(i,epoch,source.size(),std::move(native_hold));
  auto& f=frames_[i];f.lifetime=std::move(life);f.address=address;f.bytes=source.size();
  std::memmove(lane_.pinned,source.data(),source.size());uploading_=i;producer_=op;state_=Upload::prepared;
 }
 std::unique_ptr<hetero::CompletionEvent> submit(const hetero::Operation& op){
  owned();need(state_==Upload::prepared&&producer_&&*producer_==op,"upload operation");
  auto self=shared_from_this();size_t i=uploading_;
  try{return std::make_unique<hetero::CudaCompletion>(op,[self,i]{
    self->state_=Upload::submitted;auto&f=self->frames_[i];auto&l=self->lane_;
    check(self->api_.h2d(f.address,l.pinned,f.bytes,l.stream),"frame upload");
    check(self->api_.record(l.event,l.stream),"frame event");
   },[self]{
    need(self->state_==Upload::submitted,"upload event state");int rc=self->api_.query(self->lane_.event);if(rc==600)return false;
    check(rc,"frame event query");self->state_=Upload::visible;return true;
   },[self]{self->poison();return self->api_.ctx_sync()==0;});
  }catch(...){poison();throw;}
 }
 void publish(const hetero::CompletionProof& proof){
  owned();need(state_==Upload::visible&&producer_&&proof.matches(*producer_),"upload proof");
  frames_[uploading_].lifetime->publish(proof);producer_.reset();state_=Upload::idle;
 }
 ResidentView acquire_reader(size_t i,hetero::Id epoch,const hetero::Operation& reader){
  auto& f=frame(i,epoch);need(state_!=Upload::failed&&f.readers<4096,"frame reader bound");
  f.lifetime->acquire(reader);++f.readers;auto v=f.lifetime->id();
  return {{v.session,v.object,v.version,1,v.object,f.bytes},f.address};
 }
 void release_reader(size_t i,hetero::Id epoch,const hetero::Operation& reader,const hetero::CompletionProof& proof){frame(i,epoch).lifetime->release(reader,proof);}
 void seal(size_t i,hetero::Id epoch){frame(i,epoch).lifetime->seal();}
 void commit(size_t i,hetero::Id epoch){frame(i,epoch).lifetime->commit();}
 void retire(size_t i,hetero::Id epoch){
  auto&f=frame(i,epoch);need(state_!=Upload::failed&&f.lifetime->can_retire(),"frame readers/commit pending");
  f.lifetime->retire();session_->retire_frame(i,epoch);f={};
 }
};
}
