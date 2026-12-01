#pragma once
#include "core/turbo.h"

// Owned and stepped exclusively by tuner_task. This policy never touches hardware.
namespace turbo {
class RecoveryPolicy {
    unsigned attempts_=0, asic_errors_=0, limited_attempts_=0, good_=0;
    uint32_t deadline_=0, sample_=0, power_=0, hash_=0;
    Reason failed_=Reason::None;
public:
    static bool limited(Reason r) { return r==Reason::Power; }
    static bool transient(Reason r) {
        return r==Reason::Network || r==Reason::Telemetry || r==Reason::Errors || limited(r);
    }
    unsigned attempts() const { return attempts_; }
    void stable_hold() { attempts_=0; asic_errors_=0; limited_attempts_=0; }
    void failed(Reason r,uint32_t now) {
        failed_=r; good_=0; sample_=power_=hash_=0;
        if(r==Reason::Errors && asic_errors_<3)++asic_errors_;
        if(attempts_<5)++attempts_;
        if(limited(r)){
            if(limited_attempts_<4)++limited_attempts_;
            deadline_=now+1800000u*limited_attempts_;
        }else deadline_=now+120000u*attempts_;
    }
    uint32_t remaining(uint32_t now) const {
        return int32_t(deadline_-now)>0 ? deadline_-now : 0;
    }
    RecoveryState waiting(Reason health) const {
        if(!transient(failed_) && failed_!=Reason::None)
            return failed_==Reason::User ? RecoveryState::UserStop : RecoveryState::FatalLockout;
        if(failed_==Reason::Errors && asic_errors_>=3)return RecoveryState::SafeMode;
        if(health==Reason::Network)return RecoveryState::WaitNetwork;
        if(health==Reason::Telemetry)return RecoveryState::WaitTelemetry;
        if(health!=Reason::None)return RecoveryState::SafeMode;
        return RecoveryState::Backoff;
    }
    bool ready(Reason health,uint32_t now,uint32_t sample,uint32_t power,uint32_t hash) {
        if(waiting(health)==RecoveryState::FatalLockout || waiting(health)==RecoveryState::UserStop ||
           (failed_==Reason::Errors && asic_errors_>=3))return false;
        if(health!=Reason::None || !sample || !power || !hash){good_=0;return false;}
        // Count independent complete samples, not repeated polling of cached data.
        if(sample!=sample_ && power!=power_ && hash!=hash_) {
            sample_=sample;power_=power;hash_=hash;
            if(good_<30)++good_;
        }
        return good_>=30 && !remaining(now);
    }
};
}
