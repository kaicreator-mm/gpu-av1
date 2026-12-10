#pragma once
#include "hetero/contracts.hpp"
#include <stdexcept>
namespace gav1::r5 {
// Codec adapter binds a frame's producer to the existing neutral lifetime.
// No independent publication, reader completion, or credit authority.
class FrameDmaPool;
class ResidentFrame final {
    friend class FrameDmaPool;
    const hetero::Operation producer_;
    hetero::VersionLifetime life_;
    void acquire(const hetero::Operation& op){life_.acquire(op);}
    void retire(){life_.retire();}
    void quarantine()noexcept{life_.quarantine();}
public:
    ResidentFrame(hetero::DataVersion id,const hetero::Operation& op):producer_(op),life_(id,op){}
    ResidentFrame(const ResidentFrame&)=delete;
    ResidentFrame& operator=(const ResidentFrame&)=delete;
    bool produced_by(const hetero::Operation& op)const noexcept{return producer_==op;}
    hetero::DataVersion id()const noexcept{return life_.id();}
    bool available()const noexcept{return life_.available();}
    bool can_retire()const noexcept{return life_.can_retire();}
    void publish(const hetero::CompletionProof& p){life_.publish(p);}
    void release(const hetero::Operation& op,const hetero::CompletionProof& p){life_.release(op,p);}
    void seal(){life_.seal();}
    void commit(){life_.commit();}
};
}
