#pragma once
#include "gav1/key_encoder.hpp"
#include "hetero/semantic_window.hpp"
namespace gav1 {
// One bounded closed GOP. Owns the existing neutral compiler, not another
// planner. begin/complete are synchronous codec-owner boundary checks;
// compiler advancement is not an execution proof. No retry after failure.
class VersionedGop {
public:
    VersionedGop(hetero::Id session,uint32_t width,uint32_t height);
    VersionedGop(const VersionedGop&)=delete;
    VersionedGop& operator=(const VersionedGop&)=delete;
    hetero::SemanticWindow begin(const InterFrontier&);
    hetero::Id task_id(const InterStageTask&)const;
    void complete(const InterFrontier&);
    void abort()noexcept{failed_=true;}
    bool finished()const noexcept{return !failed_&&!active_&&phase_==Phase::done;}
    hetero::Id generation()const noexcept{return compiler_.generation();}
    size_t tracked_objects()const noexcept{return compiler_.tracked_objects();}
    size_t reference_imports()const noexcept{return reference_imports_;}
    size_t published_frames()const noexcept{return published_;}
private:
    enum class Phase {prepare,raster,finish,publish,done};
    hetero::DataVersion version(CodecBuffer)const;
    hetero::Id session_,frame_=1,next_=1,sb_;
    uint32_t width_,height_;
    std::array<size_t,3> extents_;
    size_t visible_;
    hetero::SemanticWindowCompiler compiler_;
    Phase phase_=Phase::prepare;
    bool active_{},failed_{};
    std::map<hetero::DataVersion,CodecBytes> prior_;
    std::vector<CodecBuffer> exports_;
    const CodecBinding* pending_bindings_{};
    size_t pending_count_{},pending_tasks_{};
    size_t reference_imports_{},published_{};
};
}
