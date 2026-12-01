#include <cassert>
#include <cstdint>
#include <initializer_list>
#include "core/recovery_policy.h"
using turbo::Reason;
using turbo::RecoveryState;
using turbo::RecoveryPolicy;
int main(){
 RecoveryPolicy p;
 // Thirty different complete samples are mandatory; polling a cached sample cannot qualify.
 for(unsigned i=0;i<200000;i++)assert(!p.ready(Reason::None,i,1,1,1));
 for(unsigned i=2;i<=30;i++)assert(p.ready(Reason::None,i*1000,i,i,i)==(i==30));
 p.failed(Reason::Telemetry,30000);assert(p.attempts()==1&&p.remaining(30000)==120000);
 assert(p.waiting(Reason::Telemetry)==RecoveryState::WaitTelemetry);
 for(unsigned i=1;i<=30;i++)assert(!p.ready(Reason::None,30000+i*1000,i,i,i));
 assert(p.ready(Reason::None,150000,30,30,30));
 // Stale one-channel data never qualifies, even while other channels keep moving.
 p.failed(Reason::Telemetry,200000);
 for(unsigned i=1;i<100000;i++)assert(!p.ready(Reason::None,200000+i*1000,i,i,1));
 // Permanent sensor loss performs no new hardware attempts and remains safely waiting.
 for(unsigned i=1;i<100000;i++)assert(!p.ready(Reason::Telemetry,i*1000,i,i,i));
 assert(p.attempts()==2&&p.waiting(Reason::Telemetry)==RecoveryState::WaitTelemetry);
 // Backoff is bounded 2..10 minutes; continuous outage never wraps its attempt counter.
 for(unsigned i=0;i<100000;i++){
  p.failed(Reason::Network,i*1000);assert(p.attempts()<=5);
  assert(p.remaining(i*1000)>=120000&&p.remaining(i*1000)<=600000);
 }
 p.stable_hold();assert(p.attempts()==0);
 // Critical or manual reasons cannot become permission to tune on any healthy stream.
 for(auto reason:{Reason::Thermal,Reason::Supply,Reason::HardwarePower,Reason::Voltage,Reason::Pll,Reason::Controller,Reason::User,Reason::Settings}){
  RecoveryPolicy locked;locked.failed(reason,0);
  for(unsigned i=1;i<1000;i++)assert(!locked.ready(Reason::None,i*1000,i,i,i));
  assert(locked.waiting(Reason::None)==(reason==Reason::User?RecoveryState::UserStop:RecoveryState::FatalLockout));
 }
 RecoveryPolicy errors;
 for(unsigned cycle=0;cycle<3;cycle++)errors.failed(Reason::Errors,cycle*1000000);
 assert(errors.waiting(Reason::None)==RecoveryState::SafeMode);
 for(unsigned i=1;i<1000;i++)assert(!errors.ready(Reason::None,i*1000,i,i,i));
 // Wi-Fi failures affect backoff but must not consume ASIC recovery attempts.
 RecoveryPolicy mixed;
 for(unsigned cycle=0;cycle<12;cycle++)mixed.failed(Reason::Network,cycle*1000000);
 mixed.failed(Reason::Errors,13000000);
 assert(mixed.waiting(Reason::None)==RecoveryState::Backoff);
 mixed.failed(Reason::Telemetry,14000000);mixed.failed(Reason::Errors,15000000);
 assert(mixed.waiting(Reason::None)==RecoveryState::Backoff);
 mixed.failed(Reason::Errors,16000000);assert(mixed.waiting(Reason::None)==RecoveryState::SafeMode);
 mixed.stable_hold();mixed.failed(Reason::Errors,17000000);
 assert(mixed.waiting(Reason::None)==RecoveryState::Backoff);
 // Exhausted software-power candidates permit slow, guarded reassessment,
 // never the short network retry cadence or hardware-fault authorization.
 RecoveryPolicy limited;
 for(unsigned cycle=0;cycle<20;cycle++){
  const uint32_t now=cycle*10000000u;limited.failed(Reason::Power,now);
  assert(limited.waiting(Reason::None)==RecoveryState::Backoff);
  const uint32_t delay=limited.remaining(now);
  assert(delay>=1800000u&&delay<=7200000u);
  for(unsigned i=1;i<=30;i++)assert(!limited.ready(Reason::None,now+i*1000,i,i,i));
  assert(!limited.ready(Reason::None,now+delay-1,30,30,30));
  assert(limited.ready(Reason::None,now+delay,30,30,30));
 }
 // Monotonic uint32 rollover retains the exact backoff.
 RecoveryPolicy wrap;const uint32_t edge=UINT32_MAX-60000;wrap.failed(Reason::Network,edge);
 assert(wrap.remaining(edge)==120000&&wrap.remaining(edge+119999)==1&&wrap.remaining(edge+120000)==0);
}
