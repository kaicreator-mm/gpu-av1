#pragma once
#include "hetero/semantic_graph.hpp"

namespace hetero {
// The application resolves conditions before sealing a finite frontier.
// Branches declare semantics only; inactive branches never enter the graph.
struct SemanticChoice {
    Id id{};
    std::span<const GraphDeclarationView> alternatives;
    std::optional<size_t> selected;
};
struct SealedExpansion {
    GraphDeclarationView common;
    std::span<const SemanticChoice> choices;
    bool sealed{};
};
SemanticGeneration expand_semantic_graph(const SealedExpansion&);

// A bounded stream of sealed semantic windows. Version watermarks prevent
// replay/ABA within the declared session; exported versions alone may be
// imported again. No actual execution, publication or retirement proof
// is created by advancing this cursor. Execution must independently
// satisfy the preceding-window dependency and all provider proofs.
enum class WindowStatus:uint8_t {ok,generation,declaration,session,stale_task,stale_version,
    import,export_version,commit_order,budget};
struct SemanticWindow {
    Id generation{},required_predecessor{};
    SemanticGraph graph;
    std::vector<DeclaredVersion> exports;
};
struct WindowGeneration {
    WindowStatus status{};
    DeclarationStatus declaration_status=DeclarationStatus::valid;
    std::optional<SemanticWindow> window;
};
class SemanticWindowCompiler {
public:
    explicit SemanticWindowCompiler(Id session):session_(session){}
    WindowGeneration compile(Id generation,const SealedExpansion&,std::span<const DataVersion> exports);
    Id generation()const noexcept{return generation_;}
    size_t tracked_objects()const noexcept{return latest_.size();}
private:
    Id session_{},generation_{},last_task_{};
    std::map<Id,Id> latest_,commits_;
    std::map<DataVersion,DeclaredVersion> exports_;
};
}
