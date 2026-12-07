#!/usr/bin/env python3
"""Final production recovery overlay; apply after V4/NVS and before journal/UI."""
from pathlib import Path
import sys

root = Path(sys.argv[1]).resolve()
source = Path(__file__).resolve().parent
up = root / 'upstream/main/core'

def once(text, old, new):
    assert text.count(old) == 1, (old[:100], text.count(old))
    return text.replace(old, new, 1)

p = up/'turbo.h'
s = p.read_text()
s = once(s, 'void start();', '''enum class RecoveryState:uint8_t{Boot,Preflight,Restore,Search,Verify,Hold,Degraded,WaitNetwork,WaitTelemetry,Recovery,Backoff,SafeMode,FatalLockout,UserStop};
struct RecoverySnapshot {RecoveryState state;unsigned attempts;uint32_t retry_ms;const char* telemetry_fault;const char* last_fault;};
RecoverySnapshot recovery_snapshot();
void recovery_phase(RecoveryState);
void recovery_wait(RecoveryState,unsigned attempts,uint32_t delay_ms);
Reason preflight();
bool restoring();void reject_restore();
bool reevaluation_candidate(Point&,float current_ghs,uint32_t healthy_since_ms);
void reevaluation_failed(const Point&);
void reevaluation_event(const char*);
void start();''')
p.write_text(s)
(root/'overlay/main/core/turbo.h').write_text(s)
(up/'recovery_policy.h').write_text((source/'recovery_policy.h').read_text())
(root/'overlay/main/core/recovery_policy.h').write_text((up/'recovery_policy.h').read_text())

p = up/'turbo.cpp'
s = p.read_text()
s = once(s, 'float last_score=0;', '''std::atomic<RecoveryState> recovery_state{RecoveryState::Boot};
std::atomic<unsigned> recovery_attempt{0};
std::atomic<uint32_t> recovery_deadline{0};
std::atomic<const char*> telemetry_fault{"none"};
std::atomic<Reason> last_fault{Reason::None};
std::atomic<bool> restored_seed{false},session_verified{false};
struct RejectedSeed{uint16_t f,mv;};RejectedSeed rejected_seeds[turbo_math::MapSize]{};unsigned rejected_count=0;
bool restore_rejected(const Point &p){for(unsigned q=0;q<rejected_count;q++)if(rejected_seeds[q].f==p.mhz&&rejected_seeds[q].mv==p.mv)return true;return false;}
std::atomic<unsigned> session_f{0},session_mv{0};std::atomic<float> session_ghs{0};
// Sole tuner owns these budgets. begin()/network retries do not reset them.
uint32_t reevaluation_attempt_ms=0;bool reevaluation_attempted=false;
struct ReevaluationFailure{uint16_t f=0,mv=0;uint32_t when=0;};
ReevaluationFailure reevaluation_failures[4]{};unsigned reevaluation_failure_next=0;
const char* recovery_text(RecoveryState s){switch(s){
case RecoveryState::Boot:return "boot";case RecoveryState::Preflight:return "preflight";
case RecoveryState::Restore:return "restore";case RecoveryState::Search:return "search";
case RecoveryState::Verify:return "verify";case RecoveryState::Hold:return "hold";
case RecoveryState::Degraded:return "degraded";case RecoveryState::WaitNetwork:return "wait_network";
case RecoveryState::WaitTelemetry:return "wait_telemetry";case RecoveryState::Recovery:return "recovery";
case RecoveryState::Backoff:return "backoff";case RecoveryState::SafeMode:return "safe_mode";
case RecoveryState::FatalLockout:return "fatal_lockout";case RecoveryState::UserStop:return "user_stop";}
return "safe_mode";}
float last_score=0;''')
a=s.index('bool fresh(){')
b=s.index('// Small, versioned archive:',a) if '// Small, versioned archive:' in s[a:] else s.index('struct CompactArchive',a)
# NVS overlay may replace storage types; health always ends before its storage block.
if 'struct DurableArchive' in s[a:b]:
    b=s.index('struct DurableArchive',a)
health='''bool telemetry_error(const char* detail){telemetry_fault=detail;return false;}
bool fresh(){
 const uint32_t sample=g_state.telemetry_ms.load(),hash=g_state.hash_counter_ms.load();
 // Read publication timestamps before the clock: a concurrent producer must
 // not turn a newer sample into an unsigned, apparently ancient age.
 const uint32_t now=uint32_t(esp_timer_get_time()/1000);
 if(!sample)return telemetry_error("telemetry_missing");
 if(now-sample>3000)return telemetry_error("telemetry_stale");
 // ASIC counter reset after a PLL write has a bounded grace period only.
 const uint32_t changed=clock_change_ms.load();
 const bool settling=active()&&changed&&now-changed<=10000;
 if(!hash&&!settling)return telemetry_error("hash_counter_missing");
 if(hash&&now-hash>10000&&!settling)return telemetry_error("hash_counter_stale");
 return true;
}
Reason health(bool search=true){
 const auto status=g_state.status;
 const bool waiting_network=status==SysStatus::Connecting||status==SysStatus::NoWifi||status==SysStatus::SetupAP;
 if(!board::is_powered()||(status!=SysStatus::Mining&&!waiting_network))return Reason::Supply;
 if(!g_state.time_synced){telemetry_error("clock_unsynchronized");return Reason::Telemetry;}
 const auto utc=time(nullptr);
 if(utc<1577836800 || utc>=4102444800LL){telemetry_error("clock_invalid");return Reason::Telemetry;}
 if(!fresh())return Reason::Telemetry;
 if(!g_state.temp_ok){telemetry_error("asic_sensor_unavailable");return Reason::Telemetry;}
 if(!g_state.vr_temp_ok){telemetry_error("vrm_sensor_unavailable");return Reason::Telemetry;}
 if(!std::isfinite(g_state.chip_temp_max)){telemetry_error("asic_temperature_nonfinite");return Reason::Telemetry;}
 if(!std::isfinite(g_state.vr_temp)){telemetry_error("vrm_temperature_nonfinite");return Reason::Telemetry;}
 if(g_state.chip_temp_max<0){telemetry_error("asic_temperature_range");return Reason::Telemetry;}
 if(g_state.vr_temp<0){telemetry_error("vrm_temperature_range");return Reason::Telemetry;}
 if(!std::isfinite(g_state.pin)){telemetry_error("power_nonfinite");return Reason::Telemetry;}
 if(g_state.pin<=0){telemetry_error("power_range");return Reason::Telemetry;}
 if(!std::isfinite(g_state.iin)){telemetry_error("input_current_nonfinite");return Reason::Telemetry;}
 if(g_state.iin<=0){telemetry_error("input_current_range");return Reason::Telemetry;}
 if(!std::isfinite(g_state.iout)){telemetry_error("output_current_nonfinite");return Reason::Telemetry;}
 if(g_state.iout<=0){telemetry_error("output_current_range");return Reason::Telemetry;}
 if(!std::isfinite(g_state.vin)){telemetry_error("input_voltage_nonfinite");return Reason::Telemetry;}
 if(!std::isfinite(g_state.vout)){telemetry_error("output_voltage_nonfinite");return Reason::Telemetry;}
 const uint32_t power=g_state.power_sample_ms.load(),power_now=uint32_t(esp_timer_get_time()/1000);
 if(!power){telemetry_error("power_sample_missing");return Reason::Telemetry;}
 if(power_now-power>3000){telemetry_error("power_sample_stale");return Reason::Telemetry;}
 // Finite electrical violations are hardware faults, never a transient sensor retry.
 if(g_state.vout<.8f||g_state.vout>1.32f||g_state.core_mv>1300)return Reason::Voltage;
 if(g_state.chip_temp_max>=65||g_state.vr_temp>=75||!g_state.fan_present[0]||g_state.fan_rpm[0]<600)return Reason::Thermal;
 auto level=psu::state().level;
 if(search&&level==psu::Level::Unknown){telemetry_error("psu_not_verified");return Reason::Telemetry;}
 if(g_state.vin<4.85f||g_state.vin>5.35f||g_state.iin>turbo_math::budget(30,psu_watts.load(),psu_amps.load(),g_state.vin,0,0,true).current_limit||g_state.iout>24.f||level==psu::Level::Weak||level==psu::Level::Bad)return Reason::Supply;
 const int connected_pool=active_pool();
 if(waiting_network||!g_state.pool_connected||connected_pool<0||!pools::ready(connected_pool))return Reason::Network;
 auto&cfg=settings::get();if(search&&(!cfg.autotune||cfg.chip_tune||cfg.pool_mode!=PoolMode::Failover))return Reason::Settings;
 for(auto off:cfg.chip_off)if(search&&off)return Reason::Settings;
 if(!std::isfinite(g_state.error_pct)){telemetry_error("asic_errors_nonfinite");return Reason::Telemetry;}
 if(g_state.error_pct<0||g_state.error_pct>100){telemetry_error("asic_errors_range");return Reason::Telemetry;}
 const uint32_t now=uint32_t(esp_timer_get_time()/1000),until=error_settle_until.load();
 const bool settling=active()&&until&&int32_t(until-now)>0;
 if(!settling&&g_state.error_pct>=(active()?4:1))return Reason::Errors;
 // Current telemetry is healthy again; historical failures remain in last_fault
 // and the pre-fault journal. Clearing this detail never clears a stop latch.
 telemetry_fault="none";
 return Reason::None;
}
'''
s=s[:a]+health+s[b:]
s=once(s, 'void sync_cap(uint16_t cap)', '''RecoverySnapshot recovery_snapshot(){const uint32_t now=uint32_t(esp_timer_get_time()/1000),deadline=recovery_deadline.load();return {recovery_state.load(),recovery_attempt.load(),int32_t(deadline-now)>0?deadline-now:0,telemetry_fault.load(),text(last_fault.load())};}
void recovery_phase(RecoveryState s){recovery_state=s;recovery_deadline=0;}
void recovery_wait(RecoveryState s,unsigned attempts,uint32_t delay_ms){recovery_state=s;recovery_attempt=attempts;recovery_deadline=uint32_t(esp_timer_get_time()/1000)+delay_ms;}
Reason preflight(){return health();}
bool restoring(){return restored_seed.load();}
void reject_restore(){if(!restore_rejected(seed)&&rejected_count<turbo_math::MapSize)rejected_seeds[rejected_count++]={seed.mhz,seed.mv};restored_seed=false;}
bool reevaluation_candidate(Point &out,float current_ghs,uint32_t healthy_since_ms){
 const uint32_t now=uint32_t(esp_timer_get_time()/1000);
 if(!active()||!unlocked()||cancelled()||reason()!=Reason::None||!session_verified.load()||
    now-healthy_since_ms<3600000u||!std::isfinite(current_ghs)||current_ghs<=0||
    (reevaluation_attempted&&now-reevaluation_attempt_ms<7200000u)||health()!=Reason::None)return false;
 const auto counters=miner::error_snapshot();
 if(!counters.valid||counters.transitioning||counters.sample_generation!=counters.mode_generation||
    now-counters.sample_ms>2*miner::CounterPeriodMs||!std::isfinite(counters.error_pct)||counters.error_pct>=1)return false;
 const float current_pll=asic::frequency(),budget=power_budget();
 if(!std::isfinite(current_pll)||current_pll<=0||!std::isfinite(budget)||g_state.pin>budget-.5f)return false;
 Guard g;if(!g.ok)return false;
 const auto utc=uint32_t(time(nullptr));bool found=false;
 // Only full remember()/verified archive entries are eligible; RAM short probes
 // never grant an automatic upward move. Current config changes clear this map.
 for(const auto &p:archive.points){
  float pll=0;bool quarantined=false;
  for(const auto &failed:reevaluation_failures)
   if(failed.f==p.mhz&&failed.mv==p.mv&&now-failed.when<21600000u)quarantined=true;
  if(quarantined||restore_rejected(p)||!turbo_math::valid(p)||p.cap!=requested_cap.load()||
     p.mhz>max_frequency()||p.mv>1300||p.time>utc||utc-p.time>86400||
     p.ghs<current_ghs*1.03f||!headroom(p.watts)||p.watts>budget-.5f||
     g_state.chip_temp_max>p.max_asic+5||g_state.vr_temp>p.max_vr+5||g_state.vin<p.min_vin-.1f||
     !asic::pll_supported(float(p.mhz),pll)||!std::isfinite(pll)||pll<=current_pll+.01f)continue;
  if(!found||p.ghs>out.ghs||(p.ghs==out.ghs&&p.watts<out.watts)){out=p;found=true;}
 }
 if(found){reevaluation_attempted=true;reevaluation_attempt_ms=now;}
 return found;
}
void reevaluation_failed(const Point &p){
 // At most three attempts fit in six hours; four entries retain every active
 // quarantine without allocating or writing flash.
 reevaluation_failures[reevaluation_failure_next++%4]={p.mhz,p.mv,uint32_t(esp_timer_get_time()/1000)};
}
void reevaluation_event(const char *event){
 journal::record(journal::Code::Transition,journal::Level::Info,unsigned(recovery_state.load()),unsigned(recovery_state.load()),event);
}
void sync_cap(uint16_t cap)''')
s=once(s, 'if(!enabled){stop(Reason::User);', 'if(!enabled){settings::get().autotune=false;settings::save();stop(Reason::User);if(!active()){queued=false;state=4;}')
s=once(s, 'void stop(Reason r){', '''void stop(Reason r){
 auto prior=fatal_reason.load();
 for(;;){
  const bool sticky=prior!=Reason::None&&prior!=Reason::Network&&prior!=Reason::Telemetry&&prior!=Reason::Frequency;
  const auto desired=sticky?prior:((r!=Reason::Errors&&r!=Reason::Power)?r:prior);
  if(fatal_reason.compare_exchange_weak(prior,desired)){if(sticky)r=desired;break;}
 }
 // FAULT_EDGE_SNAPSHOT
 if(r!=Reason::None&&r!=Reason::Frequency&&r!=Reason::Power&&r!=Reason::Hold)last_fault=r;
 if(r==Reason::Telemetry)recovery_phase(RecoveryState::WaitTelemetry);
 else if(r==Reason::Network)recovery_phase(RecoveryState::WaitNetwork);
 else if(r==Reason::User)recovery_phase(RecoveryState::UserStop);
 else if(r==Reason::Errors||r==Reason::Power)recovery_phase(RecoveryState::Degraded);
 else if(r!=Reason::None&&r!=Reason::Frequency)recovery_phase(RecoveryState::FatalLockout);
 session_verified=false;''')
s=once(s,'if(r!=Reason::Errors&&r!=Reason::Power)fatal_reason=r;why=r;','why=r;')
s=once(s, 'seed=a;', 'seed=a;restored_seed=false;session_verified=false;')
s=once(s, 'if(restored.mhz)seed=restored;', 'if(restored.mhz){seed=restored;restored_seed=true;}')
s=once(s, '   if(!turbo_math::valid(pt)||pt.mhz>max_frequency()', '   if(restore_rejected(pt)||!turbo_math::valid(pt)||pt.mhz>max_frequency()')
s=once(s, 'if(turbo_math::valid(p)&&p.mhz<=800&&p.mhz>=seed.mhz', 'if(!restore_rejected(p)&&turbo_math::valid(p)&&p.mhz<=800&&p.mhz>=seed.mhz')
s=once(s, 'if(!turbo_math::valid(p)||p.mhz>=below', 'if(restore_rejected(p)||!turbo_math::valid(p)||p.mhz>=below')
s=once(s, 'void start(){', 'void start(){\n rejected_count=0;')
s=once(s, 'settings::get().autotune=true;settings::save();', 'if(!settings::get().autotune){settings::get().autotune=true;settings::save();}')
s=once(s, 'if(!unlocked()||!queued.exchange(false))return false;', 'if(!queued.exchange(false))return false;\n if(!unlocked()){stop(Reason::Settings);state=4;return false;}')

s=once(s, 'void verified(uint16_t f,uint16_t mv,float ghs,float watts){', 'void verified(uint16_t f,uint16_t mv,float ghs,float watts){session_verified=true;session_f=f;session_mv=mv;session_ghs=ghs;recovery_phase(RecoveryState::Hold);')
s=once(s, 'void holding(Reason r){if(fatal_reason.load()!=Reason::None)return;why=r;state=3;cancel=false;over_power=0;}', '''void holding(Reason r){
 if(fatal_reason.load()!=Reason::None)return;
 // The argument records the completed search wall in the journal. A fully
 // verified HOLD has no current fault; old Power must not classify a later
 // throughput/error window or arm a new recovery epoch.
 (void)r;why=Reason::None;state=3;cancel=false;over_power=0;
}''')
s=once(s, 'float applied=0;asic::pll_supported', '''const uint32_t now_ms=uint32_t(esp_timer_get_time()/1000),deadline=recovery_deadline.load();
 const uint32_t retry_ms=int32_t(deadline-now_ms)>0?deadline-now_ms:0;
 n+=snprintf(b+n,12288-size_t(n),",\\\"recoveryState\\\":\\\"%s\\\",\\\"recoveryAttempt\\\":%u,\\\"retryInMs\\\":%lu,\\\"telemetryFault\\\":\\\"%s\\\",\\\"lastFault\\\":\\\"%s\\\",\\\"sessionVerified\\\":%s,\\\"sessionFreq\\\":%u,\\\"sessionMv\\\":%u,\\\"sessionGHs\\\":%.3f",recovery_text(recovery_state.load()),recovery_attempt.load(),(unsigned long)retry_ms,telemetry_fault.load(),text(last_fault.load()),session_verified.load()?"true":"false",session_f.load(),session_mv.load(),double(session_ghs.load()));
 float applied=0;asic::pll_supported''')
s=once(s, 'if(sec<=0||!std::isfinite(work)||work<0||!std::isfinite(square)||square<0||!std::isfinite(ghs)||ghs<=0){stop(Reason::Telemetry);return false;}', """if(!std::isfinite(sec)||sec<=0){telemetry_error("measurement_duration");stop(Reason::Telemetry);return false;}
 if(!std::isfinite(work)){telemetry_error("accepted_work_nonfinite");stop(Reason::Telemetry);return false;}
 if(work<0){telemetry_error("accepted_work_negative");stop(Reason::Telemetry);return false;}
 if(!std::isfinite(square)){telemetry_error("squared_work_nonfinite");stop(Reason::Telemetry);return false;}
 if(square<0){telemetry_error("squared_work_negative");stop(Reason::Telemetry);return false;}
 if(!std::isfinite(ghs)){telemetry_error("hashrate_nonfinite");stop(Reason::Telemetry);return false;}
 if(ghs<=0){telemetry_error("hashrate_range");stop(Reason::Telemetry);return false;}""")
s=once(s, 'if(!turbo_math::valid(p)){stop(Reason::Telemetry);return false;}', 'if(!turbo_math::valid(p)){telemetry_error("verified_point_invalid");stop(Reason::Telemetry);return false;}')
p.write_text(s)
(root/'overlay/main/core/turbo.cpp').write_text(s)

p=up/'tuner.cpp'
s=p.read_text()
s=once(s, '#include "core/turbo.h"', '#include "core/turbo.h"\n#include "core/recovery_policy.h"')
s=once(s, '    r=measure(WARMUP_S,WINDOW_S,MAX_ERR_PCT,WORST_CHIP_PCT);', '    turbo::recovery_phase(turbo::RecoveryState::Verify);\n    r=measure(WARMUP_S,WINDOW_S,MAX_ERR_PCT,WORST_CHIP_PCT);')
s=once(s, '    turbo::Point anchor;if(!turbo::begin(anchor))return;', '''    turbo::Point anchor;if(!turbo::begin(anchor)){
        if(board::is_powered()){
            const uint16_t safe_f=std::min<uint16_t>(525,board::freq_mhz());
            const uint16_t safe_mv=std::min<uint16_t>(1150,board::core_mv());
            if(!apply(safe_f,safe_mv,true))board::shutdown();
        }
        turbo::finish();return;
    }''')
s=once(s, '    if(apply(seed.mhz,seed.mv))climb(f,mv,ghs);', '''    bool can_hold=false;
    if(turbo::restoring()){
        turbo::recovery_phase(turbo::RecoveryState::Restore);
        if(apply(seed.mhz,seed.mv)){
            Result restored{};uint16_t voltage=seed.mv;
            if(turbo_confirm(restored,seed.mhz,voltage)&&restored.ghs>=seed.ghs*.95f&&
               turbo::remember(seed.mhz,voltage,restored.ghs,restored.pmax,restored.tmax,restored.vrmax)){
                f=seed.mhz;mv=voltage;ghs=restored.ghs;
                g_state.tuner.best_freq=f;g_state.tuner.best_mv=mv;g_state.tuner.best_ghs=ghs;
                turbo::verified(f,mv,ghs,restored.pmax);turbo::holding(turbo::Reason::None);can_hold=true;
            }
        }
        if(!can_hold&&turbo::recovery_ready()){
            turbo::reject_restore();
            if(apply(anchor.mhz,anchor.mv,true)){
                turbo::resume();fresh_readout();
                if(!turbo::cancelled()){turbo::recovery_phase(turbo::RecoveryState::Search);climb(f,mv,ghs);}
            }
        }
    }else{
        turbo::recovery_phase(turbo::RecoveryState::Search);
        if(apply(seed.mhz,seed.mv))climb(f,mv,ghs);
    }''')
s=once(s, '    bool can_hold=turbo_select(f,mv,ghs,reason,uint16_t(board::freq_mhz()+1));', '    if(!can_hold)can_hold=turbo_select(f,mv,ghs,reason,uint16_t(board::freq_mhz()+1));')
s=once(s, '        if(network_retries)*network_retries=0;\n', '')
s=once(s, '    if(reason==turbo::Reason::None)reason=turbo::reason();', '    const auto pending_reason=turbo::reason();\n    if(pending_reason!=turbo::Reason::None&&pending_reason!=turbo::Reason::Frequency&&pending_reason!=turbo::Reason::Power&&pending_reason!=turbo::Reason::Errors)reason=pending_reason;\n    if(reason==turbo::Reason::None)reason=pending_reason;')

s=once(s, '    while(can_hold&&board::is_powered()', '    uint32_t last_hold_archive_ms=uint32_t(esp_timer_get_time()/1000);\n    while(can_hold&&board::is_powered()')
s=once(s, '        if(r.verdict==Verdict::Stable)continue;', '''        if(r.verdict==Verdict::Stable){
            const uint32_t now=uint32_t(esp_timer_get_time()/1000);
            if(now-last_hold_archive_ms>=6u*60u*60u*1000u){
                // Refresh evidence after a full successful watch, at most four writes/day.
                // Storage failure remains a mining-independent degraded condition.
                if(!turbo::remember(f,mv,r.ghs,r.pmax,r.tmax,r.vrmax))break;
                last_hold_archive_ms=now;
            }
            // A complete 10 minute watch, after full VERIFY, ends the retry epoch.
            if(network_retries)*network_retries=0;
            turbo::recovery_wait(turbo::RecoveryState::Hold,0,0);
            continue;
        }''')
s=once(s, '    if(board::is_powered()&&!apply(anchor.mhz,anchor.mv,true))board::shutdown();', '''    const bool transient=turbo::RecoveryPolicy::transient(reason);
    if(board::is_powered()){
        const uint16_t safe_f=std::min<uint16_t>(transient?525:anchor.mhz,board::freq_mhz());
        const uint16_t safe_mv=std::min<uint16_t>(transient?1150:anchor.mv,board::core_mv());
        if(!apply(safe_f,safe_mv,true))board::shutdown();
    }''')
a=s.index('        static bool gamma_search_started = false;')
b=s.index('        static uint16_t seen_freq = 0;',a)
s=s[:a]+'''        static bool gamma_search_started=false;
        static turbo::RecoveryPolicy recovery;
        if(turbo::pending()){
            gamma_search_started=true;s_restart=false;
            unsigned retry_epoch=1;
            run_turbo_phase(&retry_epoch);
            if(!retry_epoch)recovery.stable_hold();
            recovery.failed(turbo::reason(),uint32_t(esp_timer_get_time()/1000));
            continue;
        }
        if(turbo::supported() && cfg.autotune){
            // This is the sole Gamma controller. Waiting never runs the stock tuner.
            auto failure=turbo::reason();
            const auto now=uint32_t(esp_timer_get_time()/1000);
            const auto health=turbo::preflight();
            static bool seed_lowered=false;
            if(!gamma_search_started&&!seed_lowered&&health==turbo::Reason::Errors&&board::freq_mhz()>525){
                seed_lowered=true;
                if(!apply(525,1150,true))board::shutdown();
                miner::reset_window();continue;
            }
            // A hardware/user latch arising while waiting supersedes transient recovery.
            if(health!=turbo::Reason::None&&!turbo::RecoveryPolicy::transient(health)&&
               (failure==turbo::Reason::None||turbo::RecoveryPolicy::transient(failure))){
                turbo::stop(health);recovery.failed(health,now);
                failure=turbo::reason();
            }
            const bool first=!gamma_search_started && failure==turbo::Reason::None;
            const bool retry=gamma_search_started&&turbo::RecoveryPolicy::transient(failure);
            if(!first&&!retry){
                turbo::recovery_wait(failure==turbo::Reason::User?turbo::RecoveryState::UserStop:turbo::RecoveryState::FatalLockout,recovery.attempts(),0);
            }else{
                const auto waiting=first?(health==turbo::Reason::Network?turbo::RecoveryState::WaitNetwork:health==turbo::Reason::Telemetry?turbo::RecoveryState::WaitTelemetry:turbo::RecoveryState::Preflight):recovery.waiting(health);
                turbo::recovery_wait(waiting,recovery.attempts(),recovery.remaining(now));
                if(turbo::unlocked()&&board::is_powered()&&
                   recovery.ready(health,now,g_state.telemetry_ms.load(),g_state.power_sample_ms.load(),g_state.hash_counter_ms.load())&&
                   turbo::request_search()){
                    gamma_search_started=true;
                    g_state.tuner.phase=TunerPhase::WarmUp;
                    turbo::recovery_phase(turbo::RecoveryState::Preflight);
                    note("FASTSEARCH: preflight complete; guarded restore/search");
                    continue;
                }
            }
            g_state.tuner.phase=TunerPhase::Off;
            vTaskDelay(pdMS_TO_TICKS(1000));
            continue;
        }
''' + s[b:]
# esp_timer is required by the production policy clock; do not use FreeRTOS ticks across wrap.
s=once(s, '#include "esp_log.h"', '#include "esp_log.h"\n#include "esp_timer.h"')
# Recovery is load reduction, not a simultaneous unverified undervolt. Keep
# voltage fixed throughout a soft-fault selector and require decreasing clocks.
# Normal SEARCH candidate selection may still use its explicitly measured MV.
s=once(s, '    turbo::Point candidate;\n    while(turbo::recovery_ready()', '''    const bool preserve_voltage=wall_reason==turbo::Reason::Power||wall_reason==turbo::Reason::Errors||
        wall_reason==turbo::Reason::Useful||g_state.tuner.phase==TunerPhase::Locked;
    const uint16_t recovery_mv=board::core_mv();
    turbo::Point candidate;
    while(turbo::recovery_ready()''')
s=once(s, '        if(!apply(candidate.mhz,candidate.mv,true))return false;', '''        if(preserve_voltage){
            float candidate_pll=0;const float current_pll=asic::frequency();
            if(!std::isfinite(current_pll)||current_pll<=0){turbo::stop(turbo::Reason::Pll);return false;}
            if(!asic::pll_supported(float(candidate.mhz),candidate_pll)||!std::isfinite(candidate_pll)||
               candidate_pll>=current_pll-.01f)continue;
        }
        const uint16_t voltage_request=preserve_voltage?recovery_mv:candidate.mv;
        if(preserve_voltage)below=candidate.mhz;
        if(!apply(candidate.mhz,voltage_request,true))return false;''')
s=once(s, '        uint16_t voltage=candidate.mv;', '        uint16_t voltage=voltage_request;')
old_reason='''        reason=turbo::reason();
        if(reason==turbo::Reason::None||reason==turbo::Reason::Frequency||reason==turbo::Reason::Voltage||reason==turbo::Reason::Hold)
            reason=r.verdict==Verdict::Power?turbo::Reason::Power:r.verdict==Verdict::Thermal?turbo::Reason::Thermal:turbo::Reason::Errors;'''
new_reason='''        reason=turbo::reason();
        // A completed window owns its verdict. Never substitute an old search
        // wall for current errors/heat, and never overwrite a hardware/user latch.
        const bool soft_reason=reason==turbo::Reason::None||reason==turbo::Reason::Frequency||
            reason==turbo::Reason::Power||reason==turbo::Reason::Errors;
        if(soft_reason){
            if(r.verdict==Verdict::Errors)reason=turbo::Reason::Errors;
            else if(r.verdict==Verdict::Thermal)reason=turbo::Reason::Thermal;
            else if(r.verdict==Verdict::Power)reason=turbo::Reason::Power;
        }'''
s=once(s,old_reason,new_reason)
reevaluate_phase=r'''enum class ReevaluationResult{Skipped,Held,Exit};
static ReevaluationResult turbo_reevaluate(uint16_t &f,uint16_t &mv,float &ghs,float current_ghs,uint32_t &healthy_since)
{
    turbo::Point candidate;
    if(!turbo::reevaluation_candidate(candidate,current_ghs,healthy_since))return ReevaluationResult::Skipped;
    if(held(candidate.mhz)!=candidate.mhz||!turbo::check())return ReevaluationResult::Skipped;
    const uint16_t previous_f=f,previous_mv=mv;
    const float previous_ghs=current_ghs;
    // Capture the healthy point before the first write, and failed telemetry
    // before any rollback. These are bounded journal events, never flash loops.
    turbo::reevaluation_event("reevaluate_start");
    if(!apply(candidate.mhz,candidate.mv,true)){
        turbo::reevaluation_event("reevaluate_fail");return ReevaluationResult::Exit;
    }
    turbo::resume();fresh_readout();
    Result verified{};uint16_t voltage=candidate.mv;
    if(turbo_confirm(verified,candidate.mhz,voltage)&&verified.ghs>=candidate.ghs*.95f&&
       verified.ghs>=previous_ghs*1.03f&&
       turbo::remember(candidate.mhz,voltage,verified.ghs,verified.pmax,verified.tmax,verified.vrmax)&&turbo::recovery_ready()){
        f=candidate.mhz;mv=voltage;ghs=verified.ghs;
        g_state.tuner.best_freq=f;g_state.tuner.best_mv=mv;g_state.tuner.best_ghs=ghs;
        turbo::verified(f,mv,ghs,verified.pmax);turbo::holding(turbo::Reason::None);
        turbo::reevaluation_event("reevaluate_pass");healthy_since=uint32_t(esp_timer_get_time()/1000);
        return ReevaluationResult::Held;
    }
    auto failure=turbo::reason();
    if(failure==turbo::Reason::None||failure==turbo::Reason::Frequency){
        failure=verified.verdict==Verdict::Thermal?turbo::Reason::Thermal:
            verified.verdict==Verdict::Power?turbo::Reason::Power:
            verified.verdict==Verdict::Errors?turbo::Reason::Errors:turbo::Reason::Useful;
        turbo::stop(failure);
    }
    turbo::reevaluation_event("reevaluate_fail");
    // Missing network/telemetry enters the existing WAIT policy. Critical/user
    // latches never authorize an automatic restore or another trial.
    if(failure!=turbo::Reason::Errors&&failure!=turbo::Reason::Power&&failure!=turbo::Reason::Useful)
        return ReevaluationResult::Exit;
    turbo::reevaluation_failed(candidate);
    if(!turbo::recovery_ready()||!apply(previous_f,previous_mv,true))return ReevaluationResult::Exit;
    turbo::resume();fresh_readout();voltage=previous_mv;
    if(!turbo_confirm(verified,previous_f,voltage)||verified.ghs<previous_ghs*.95f||
       !turbo::remember(previous_f,voltage,verified.ghs,verified.pmax,verified.tmax,verified.vrmax)||!turbo::recovery_ready())
        return ReevaluationResult::Exit;
    f=previous_f;mv=voltage;ghs=verified.ghs;
    g_state.tuner.best_freq=f;g_state.tuner.best_mv=mv;g_state.tuner.best_ghs=ghs;
    turbo::verified(f,mv,ghs,verified.pmax);turbo::holding(turbo::Reason::None);
    healthy_since=uint32_t(esp_timer_get_time()/1000);
    return ReevaluationResult::Held;
}
'''
s=once(s,'static void run_turbo_phase(unsigned *network_retries=nullptr)',reevaluate_phase+'\nstatic void run_turbo_phase(unsigned *network_retries=nullptr)')
s=once(s,'    uint32_t last_hold_archive_ms=uint32_t(esp_timer_get_time()/1000);','    uint32_t last_hold_archive_ms=uint32_t(esp_timer_get_time()/1000);\n    uint32_t healthy_hold_since_ms=last_hold_archive_ms;')
s=once(s,'            // A complete 10 minute watch, after full VERIFY, ends the retry epoch.', '''            const auto reevaluated=turbo_reevaluate(f,mv,ghs,r.ghs,healthy_hold_since_ms);
            if(reevaluated==ReevaluationResult::Exit)break;
            if(reevaluated==ReevaluationResult::Held)last_hold_archive_ms=uint32_t(esp_timer_get_time()/1000);
            // A complete 10 minute watch, after full VERIFY, ends the retry epoch.''')
s=once(s,'if((reason==turbo::Reason::Errors||reason==turbo::Reason::Power)&&turbo_select(f,mv,ghs,reason,f))continue;', '''if((reason==turbo::Reason::Errors||reason==turbo::Reason::Power)&&turbo_select(f,mv,ghs,reason,f)){
            healthy_hold_since_ms=uint32_t(esp_timer_get_time()/1000);continue;
        }''')
p.write_text(s)

# Publish failed TPS reads as missing now, not as a fresh copy of a previous value.
p=up/'board_bitaxe.cpp';s=p.read_text()
s=once(s, 'g_state.vr_temp_ok = !isnan(vr);', 'g_state.vr_temp_ok = isfinite(vr);')
s=once(s, 'if (!isnan(v)) g_state.vin = v;', 'g_state.vin = v;')
s=once(s, 'if (!isnan(vo)) g_state.vout = vo;  // a failed read keeps the last value', 'g_state.vout = vo;  // never reuse a failed voltage read')
s=once(s, 'if (!isnan(p)) g_state.pin = p + POWER_OFFSET_W;', 'g_state.pin = isfinite(p) ? p + POWER_OFFSET_W : NAN;')
s=once(s, '            g_state.power_sample_ms.store((uint32_t)(esp_timer_get_time()/1000));\n        return;', '            g_state.power_sample_ms.store((uint32_t)(esp_timer_get_time()/1000));\n        else g_state.power_sample_ms.store(0);\n        return;')
s=once(s, '        if (!s_powered) return;', '        if (!s_powered) {g_state.power_sample_ms.store(0);return;}')
p.write_text(s)
print('Production recovery: detailed telemetry, guarded 30-sample recovery/backoff, restore VERIFY/HOLD, critical/user lockout')

# Adapt actual-source harnesses to the narrow recovery interface.
p=root/'tests/turbo-stubs/stratum/pools.h';s=p.read_text();s=once(s,'namespace pools{','namespace pools{bool ready(int);');p.write_text(s)
p=root/'tests/turbo.cpp';s=p.read_text();s=once(s,'namespace pools{uint32_t session_id','namespace pools{bool ready(int){return true;}uint32_t session_id');p.write_text(s)
p=root/'tests/turbo_phase.py';s=p.read_text();s=once(s,'#include "core/turbo.h"','#include "core/turbo.h"\n#include "core/recovery_policy.h"')
s=once(s,'bool unlocked(){return true;}','bool unlocked(){return true;}static bool restore_seed=false,fail_begin=false,weak_restore=false;static unsigned rejected_restore=0;bool restoring(){return restore_seed;}void reject_restore(){++rejected_restore;restore_seed=false;}void recovery_phase(RecoveryState){}void recovery_wait(RecoveryState,unsigned,uint32_t){}')
s=once(s,'static void reset(){','static void reset(){turbo::restore_seed=false;')
# Confirm a saved seed is fully verified directly, without a short-probe climb.
s=once(s,'int main(){','int main(){\n reset();turbo::restore_seed=true;run_turbo_phase();assert(!probe_windows.empty()&&probe_windows.front()==WINDOW_S);for(auto w:probe_windows)assert(w!=FAST_WINDOW_S);')
s=once(s,'Point start_point(){return anchor;}', 'Point start_point(){auto p=anchor;if(weak_restore)p.ghs=1800;return p;}')
s=once(s,'bool begin(Point&a){queued=false;', 'bool begin(Point&a){queued=false;if(fail_begin){why=Reason::Telemetry;stop_flag=true;return false;}')
s=once(s,'static bool s_restart=false;', 'static int64_t phase_time_us=1000000;int64_t esp_timer_get_time(){return phase_time_us;}static bool long_hold=false;static unsigned remember_count=0;static bool s_restart=false;')
s=once(s,'static bool long_hold=false;', 'static turbo::Reason late_stop=turbo::Reason::None;static bool long_hold=false;')
s=once(s,'bool remember(uint16_t,uint16_t,float,float,float,float){return true;}', 'bool remember(uint16_t,uint16_t,float,float,float,float){++remember_count;return true;}')
s=once(s,' probe_f.push_back(f);',' phase_time_us+=int64_t(window)*1000000;\n probe_f.push_back(f);')
s=once(s,'if(hold_samples<=4)return r;', 'if(hold_samples<=(long_hold?150u:4u))return r;')
s=once(s,'  hold_f.push_back(f);++hold_samples;', '''  hold_f.push_back(f);++hold_samples;
  if(late_stop!=turbo::Reason::None){
   cfg.autotune=false;turbo::stop(late_stop);
   if(late_stop==turbo::Reason::HardwarePower){f=400;mv=1100;}
   return r;
  }''')
s=once(s,'static void reset(){','static void reset(){turbo::fail_begin=false;turbo::weak_restore=false;turbo::rejected_restore=0;phase_time_us=1000000;long_hold=false;remember_count=0;')
s=once(s,'static void reset(){','static void reset(){late_stop=turbo::Reason::None;')
s=once(s,'int main(){','int main(){\n reset();turbo::restore_seed=true;turbo::weak_restore=true;run_turbo_phase();assert(turbo::rejected_restore==1);bool climbed_after_reject=false;for(auto w:probe_windows)if(w==FAST_WINDOW_S)climbed_after_reject=true;assert(climbed_after_reject&&!hold_f.empty());\n reset();turbo::fail_begin=true;f=900;mv=1230;run_turbo_phase();assert(!turbo::queued&&!turbo::active()&&f==525&&mv==1150);\n reset();turbo::fail_begin=true;powered=false;run_turbo_phase();assert(calls.empty());\n reset();turbo::restore_seed=true;long_hold=true;run_turbo_phase();assert(remember_count>=2);')
s=once(s,'int main(){','int main(){\n reset();late_stop=turbo::Reason::User;run_turbo_phase();assert(turbo::reason()==turbo::Reason::User);\n reset();late_stop=turbo::Reason::HardwarePower;run_turbo_phase();assert(turbo::reason()==turbo::Reason::HardwarePower&&f==400&&mv==1100);')
s=once(s,'assert(turbo::selected.empty()&&hold_f.empty()&&f==786&&mv==1170);', 'assert(turbo::selected.empty()&&hold_f.empty()&&f==525&&mv==1150&&turbo::reason()==turbo::Reason::Power);')
s=once(s,'static std::vector<Point> candidates;static std::vector<unsigned> selected;', 'static std::vector<Point> candidates;static std::vector<unsigned> selected;static std::vector<Reason> hold_walls;')
s=once(s,'namespace gates{uint16_t max_freq()', '''namespace asic{float frequency(){return bm1370_pll::solve(float(f)).actual;}bool pll_supported(float target,float&actual){auto point=bm1370_pll::solve(target);actual=point.actual;return bool(point);}}
namespace gates{uint16_t max_freq()''')
s=once(s,'void holding(Reason r){if(!fatal){why=r;stop_flag=false;}}', 'void holding(Reason r){hold_walls.push_back(r);if(!fatal){why=Reason::None;stop_flag=false;}}')
s=once(s,'static std::vector<unsigned> probe_f,probe_mv,hold_f;', 'static std::vector<unsigned> probe_f,probe_mv,hold_f,hold_mv;')
s=once(s,'static unsigned hold_samples=0;', 'static unsigned hold_samples=0;static std::vector<turbo::Reason> hold_current_reasons;')
s=once(s,'AllUnstable,HoldDrift};', 'AllUnstable,HoldDrift,WindowErrors,WindowThermal};')
s=once(s,'  hold_f.push_back(f);++hold_samples;', '  hold_mv.push_back(mv);hold_current_reasons.push_back(turbo::reason());\n  hold_f.push_back(f);++hold_samples;')
s=once(s,'  if(scenario==Scenario::HoldDrift&&hold_samples==2)', '''  if(hold_samples==2&&(scenario==Scenario::WindowErrors||scenario==Scenario::WindowThermal)){
   turbo::why=turbo::Reason::Power; // emulate an inherited wall, without a new trip
   r.verdict=scenario==Scenario::WindowErrors?Verdict::Errors:Verdict::Thermal;return r;
  }
  if(scenario==Scenario::HoldDrift&&hold_samples==2)''')
s=once(s,'static void reset(){','static void reset(){scenario=Scenario::Frequency;turbo::hold_walls.clear();hold_mv.clear();hold_current_reasons.clear();')
s=once(s,'bool recovery_ready(){return !fatal;}', '''static bool reevaluation_enabled=false;static Point reevaluation_point{};
static std::vector<std::string> reevaluation_events;static std::vector<Point> quarantined;
bool reevaluation_candidate(Point &p,float,uint32_t healthy_since){
 if(!reevaluation_enabled||uint32_t(phase_time_us/1000)-healthy_since<3600000u)return false;
 reevaluation_enabled=false;p=reevaluation_point;return true;
}
void reevaluation_failed(const Point&p){quarantined.push_back(p);}
void reevaluation_event(const char*e){reevaluation_events.push_back(e);}
bool recovery_ready(){return !fatal;}''')
s=once(s,'static void reset(){','static void reset(){turbo::reevaluation_enabled=false;turbo::reevaluation_events.clear();turbo::quarantined.clear();')
s=once(s,'static unsigned hold_samples=0;', 'static turbo::Reason promotion_failure=turbo::Reason::None;static unsigned hold_samples=0;')
s=once(s,' if(window==FAST_WINDOW_S&&f>=863', ''' if(window==WINDOW_S&&f==825&&promotion_failure!=turbo::Reason::None){
  if(promotion_failure==turbo::Reason::Errors){r.verdict=Verdict::Errors;return r;}
  turbo::stop(promotion_failure);r.verdict=Verdict::Aborted;return r;
 }
 if(window==FAST_WINDOW_S&&f>=863''')
s=once(s,'static void reset(){','static void reset(){promotion_failure=turbo::Reason::None;')
hold_cases=r'''
 // Recovering a verified point reduces clock first and keeps its current MV.
 // Old short probes at lower voltage cannot silently underclock/undervolt HOLD.
 for(auto fault:{turbo::Reason::Errors,turbo::Reason::Power}){
  reset();scenario=Scenario::Frequency;f=825;mv=1210;
  turbo::candidates.push_back({800,1180,23,1600,0,1790000000,30,0,55,60,5.1f});
  turbo::stop(fault);g_state.tuner.phase=TunerPhase::Locked;
  uint16_t selected_f=825,selected_mv=1210;float selected_ghs=1650;
  assert(turbo_select(selected_f,selected_mv,selected_ghs,fault,825));
  assert(f==800&&mv==1210&&selected_f==800&&selected_mv==1210);
  assert(!probe_windows.empty()&&probe_windows.back()==WINDOW_S&&probe_mv.back()==1210);
  assert(turbo::reason()==turbo::Reason::None&&!turbo::cancelled());
 }
 // Rounded labels 688 and 687 can name the same 687.5 MHz PLL. Recovery must
 // skip that alias and apply a genuinely lower oscillator point.
 reset();scenario=Scenario::Frequency;f=688;mv=1210;
 turbo::candidates.push_back({675,1150,18,1350,0,1790000000,30,0,55,60,5.1f});
 turbo::candidates.push_back({687,1150,18,1374,0,1790000000,30,0,55,60,5.1f});
 turbo::stop(turbo::Reason::Errors);g_state.tuner.phase=TunerPhase::Locked;
 {uint16_t selected_f=688,selected_mv=1210;float selected_ghs=1375;
  assert(turbo_select(selected_f,selected_mv,selected_ghs,turbo::Reason::Errors,688));
  assert(selected_f==675&&selected_mv==1210&&f==675&&mv==1210);
  for(auto measured:probe_f)assert(measured!=687);
 }
 // A critical/user fault does not grant permission to apply a candidate.
 for(auto fault:{turbo::Reason::HardwarePower,turbo::Reason::Thermal,turbo::Reason::User}){
  reset();scenario=Scenario::Frequency;f=825;mv=1210;
  turbo::candidates.push_back({800,1180,23,1600,0,1790000000,30,0,55,60,5.1f});
  turbo::stop(fault);uint16_t selected_f=825,selected_mv=1210;float selected_ghs=1650;
  assert(!turbo_select(selected_f,selected_mv,selected_ghs,fault,825));
  assert(calls.empty()&&f==825&&mv==1210&&turbo::reason()==fault);
 }
 // A current window error is not re-labelled as a historic Power wall.
 reset();scenario=Scenario::WindowErrors;run_turbo_phase();
 assert(turbo::hold_walls.size()==2&&turbo::hold_walls.back()==turbo::Reason::Errors);
 reset();scenario=Scenario::WindowThermal;run_turbo_phase();
 assert(turbo::reason()==turbo::Reason::Thermal&&turbo::selected.size()==1);
 // More than 24h of healthy HOLD keeps the verified point and current reason
 // clear; periodic watches/checkpoints must not start another search epoch.
 reset();scenario=Scenario::SoftPower;long_hold=true;run_turbo_phase();
 assert(hold_samples>=145&&turbo::selected.size()==1&&turbo::hold_walls.size()==1);
 for(auto observed:hold_current_reasons)assert(observed==turbo::Reason::None);
 assert(turbo::reason()==turbo::Reason::User&&remember_count>=5);
 // The actual promotion phase waits a full hour, applies an archived saved
 // voltage and verifies once; success alone permits a new remembered point.
 reset();f=688;mv=1150;g_state.tuner.phase=TunerPhase::Locked;
 turbo::reevaluation_enabled=true;turbo::reevaluation_point={825,1210,24,1650,0,1790000000,30,0,55,60,5.1f};
 {uint16_t selected_f=688,selected_mv=1150;float selected_ghs=1376;uint32_t healthy_since=1000;
  phase_time_us=3600000000LL;
  assert(turbo_reevaluate(selected_f,selected_mv,selected_ghs,1376,healthy_since)==ReevaluationResult::Skipped);
  assert(calls.empty()&&remember_count==0);
  phase_time_us+=1000000;
  assert(turbo_reevaluate(selected_f,selected_mv,selected_ghs,1376,healthy_since)==ReevaluationResult::Held);
  assert(selected_f==825&&selected_mv==1210&&f==825&&mv==1210&&remember_count==1);
  assert(probe_windows.size()==1&&probe_windows[0]==WINDOW_S&&probe_mv[0]==1210);
  assert(turbo::reevaluation_events==std::vector<std::string>({"reevaluate_start","reevaluate_pass"}));
 }
 // A soft failure quarantines the candidate and fully verifies the exact
 // previously confirmed pair. It never uses an old low-voltage short probe.
 for(auto failed:{turbo::Reason::Errors,turbo::Reason::Power,turbo::Reason::Useful}){
  reset();f=688;mv=1150;promotion_failure=failed;phase_time_us=3601000000LL;
  turbo::reevaluation_enabled=true;turbo::reevaluation_point={825,1210,24,1650,0,1790000000,30,0,55,60,5.1f};
  uint16_t selected_f=688,selected_mv=1150;float selected_ghs=1376;uint32_t healthy_since=1000;
  assert(turbo_reevaluate(selected_f,selected_mv,selected_ghs,1376,healthy_since)==ReevaluationResult::Held);
  assert(f==688&&mv==1150&&selected_f==688&&selected_mv==1150&&remember_count==1);
  assert(probe_windows.size()==2&&probe_windows[0]==WINDOW_S&&probe_windows[1]==WINDOW_S);
  assert(turbo::quarantined.size()==1&&turbo::quarantined[0].mhz==825&&turbo::quarantined[0].mv==1210);
  assert(turbo::reevaluation_events==std::vector<std::string>({"reevaluate_start","reevaluate_fail"}));
 }
 for(auto failed:{turbo::Reason::User,turbo::Reason::Thermal,turbo::Reason::Voltage,turbo::Reason::Network,turbo::Reason::Telemetry}){
  reset();f=688;mv=1150;promotion_failure=failed;phase_time_us=3601000000LL;
  turbo::reevaluation_enabled=true;turbo::reevaluation_point={825,1210,24,1650,0,1790000000,30,0,55,60,5.1f};
  uint16_t selected_f=688,selected_mv=1150;float selected_ghs=1376;uint32_t healthy_since=1000;
  assert(turbo_reevaluate(selected_f,selected_mv,selected_ghs,1376,healthy_since)==ReevaluationResult::Exit);
  assert(remember_count==0&&probe_windows.size()==1&&turbo::quarantined.empty());
  assert(turbo::reason()==failed&&f==825); // no blind restore after a latch or missing telemetry/session
 }
'''
s=once(s,'int main(){','int main(){\n'+hold_cases)
p.write_text(s)

# Use the production status enum; the former two-state stub hid Connecting.
state_header=(root/'upstream/main/core/state.h').read_text()
status_start=state_header.index('enum class SysStatus')
status_enum=state_header[status_start:state_header.index('};',status_start)+2]
p=root/'tests/stubs/core/state.h'
p.write_text(once(p.read_text(),'enum class SysStatus:uint8_t{Booting,Mining};',status_enum))
p=root/'tests/recovery_policy.cpp';p.write_text((source/'recovery_policy_test.cpp').read_text())
p=root/'scripts/test.sh';s=p.read_text();anchor='python3 tests/turbo_phase.py';s=once(s,anchor,anchor+'\ng++ -std=c++17 -Wall -Wextra -Werror -fsanitize=address,undefined -fno-sanitize-recover=all -Itests/stubs -Ioverlay/main tests/recovery_policy.cpp -o "$T/recovery_policy"\n"$T/recovery_policy"');p.write_text(s)
p=root/'tests/turbo.cpp';s=p.read_text()
s=once(s,'#include "../overlay/main/core/turbo.cpp"','#include "../overlay/main/core/turbo.cpp"\n#include "core/recovery_policy.h"')
s=once(s,'static int64_t now_us=1000000;int64_t esp_timer_get_time(){return now_us;}', '''static unsigned publish_on_clock=0;
static int64_t publication_delay_us=1000;
static int64_t now_us=1000000;int64_t esp_timer_get_time(){
 const auto sampled=now_us;
 if(publish_on_clock){
  const auto mask=publish_on_clock;publish_on_clock=0;now_us+=publication_delay_us;
  if(mask&1)g_state.hash_counter_ms=uint32_t(now_us/1000);
  if(mask&2)g_state.telemetry_ms=uint32_t(now_us/1000);
 }
 return sampled;
}''')
s=once(s,'int main(){',"""int main(){
 // Publish after clock sampling but before the consumer could load stamps.
 // Both normal ticks and uint32 millisecond wrap must retain healthy HOLD.
 for(bool wrapping:{false,true})for(unsigned mask:{1u,2u,3u}){
  now_us=wrapping?(int64_t(UINT32_MAX)-1)*1000:1000000;
  reset();begin();turbo::holding(turbo::Reason::None);
  publication_delay_us=wrapping?3000:1000;publish_on_clock=mask;
  assert(turbo::fresh()&&publish_on_clock==0);
  assert(turbo::check()&&turbo::reason()==turbo::Reason::None);
 }
 now_us=1000000;
 turbo::start();
 // Diagnostic11: monitor changes Mining -> Connecting during a pool outage.
 // Classify that as network wait; keep the real power/sensor guards active.
 for(auto status:{SysStatus::Connecting,SysStatus::NoWifi,SysStatus::SetupAP}){
  reset();begin();g_state.status=status;g_state.pool_connected=false;
  assert(turbo::preflight()==turbo::Reason::Network);
  assert(!turbo::check()&&turbo::reason()==turbo::Reason::Network);
  assert(turbo::recovery_snapshot().state==turbo::RecoveryState::WaitNetwork);
  turbo::RecoveryPolicy retry;retry.failed(turbo::reason(),uint32_t(now_us/1000));turbo::finish();
  now_us+=200000000;fresh();
  assert(retry.waiting(turbo::preflight())==turbo::RecoveryState::WaitNetwork);
  assert(!retry.ready(turbo::preflight(),uint32_t(now_us/1000),g_state.telemetry_ms,g_state.power_sample_ms,g_state.hash_counter_ms));
  g_state.status=SysStatus::Mining;g_state.pool_connected=true;
  for(unsigned sample=1;sample<=30;++sample){
   now_us+=5000000;fresh();
   assert(turbo::preflight()==turbo::Reason::None);
   assert(retry.ready(turbo::preflight(),uint32_t(now_us/1000),g_state.telemetry_ms,g_state.power_sample_ms,g_state.hash_counter_ms)==(sample==30));
  }
  assert(turbo::request_search()&&turbo::pending());turbo::finish();
 }
 for(auto status:{SysStatus::Fault,SysStatus::Overheat,SysStatus::Paused,SysStatus::Booting}){
  reset();begin();g_state.status=status;assert(turbo::preflight()==turbo::Reason::Supply);
 }
 const turbo::Reason network_faults[]={turbo::Reason::Supply,turbo::Reason::Supply,turbo::Reason::Supply,turbo::Reason::Supply,turbo::Reason::Thermal,turbo::Reason::Voltage};
 for(unsigned fault=0;fault<6;++fault){
  reset();begin();g_state.status=SysStatus::Connecting;g_state.pool_connected=false;
  if(fault==0)powered=false;else if(fault==1)g_state.vin=4.5f;
  else if(fault==2)g_state.iin=7;else if(fault==3)g_state.iout=25;
  else if(fault==4)g_state.chip_temp_max=66;else g_state.vout=1.33f;
  assert(turbo::preflight()==network_faults[fault]);
 }
 for(auto latch:{turbo::Reason::HardwarePower,turbo::Reason::Thermal,turbo::Reason::Supply,turbo::Reason::Voltage,turbo::Reason::User}){
  reset();begin();turbo::stop(latch);g_state.status=SysStatus::Connecting;g_state.pool_connected=false;
  assert(!turbo::recovery_ready()&&turbo::reason()==latch);
 }
 auto telemetry_trip=[&](const char* expected){assert(!turbo::check()&&turbo::reason()==turbo::Reason::Telemetry);assert(!strcmp(turbo::recovery_snapshot().telemetry_fault,expected));assert(!turbo::recovery_ready());};
 reset();begin();g_state.telemetry_ms=0;telemetry_trip("telemetry_missing");
 reset();begin();now_us+=4000000;g_state.hash_counter_ms=uint32_t(now_us/1000);g_state.power_sample_ms=uint32_t(now_us/1000);telemetry_trip("telemetry_stale");
 reset();begin();g_state.hash_counter_ms=0;telemetry_trip("hash_counter_missing");
 reset();begin();now_us+=11000000;g_state.telemetry_ms=uint32_t(now_us/1000);g_state.power_sample_ms=uint32_t(now_us/1000);telemetry_trip("hash_counter_stale");
 reset();begin();g_state.power_sample_ms=0;telemetry_trip("power_sample_missing");
 reset();begin();now_us+=4000000;g_state.telemetry_ms=uint32_t(now_us/1000);g_state.hash_counter_ms=uint32_t(now_us/1000);telemetry_trip("power_sample_stale");
 reset();begin();g_state.temp_ok=false;telemetry_trip("asic_sensor_unavailable");
 reset();begin();g_state.vr_temp_ok=false;telemetry_trip("vrm_sensor_unavailable");
 reset();begin();g_state.time_synced=false;telemetry_trip("clock_unsynchronized");
 reset();begin();psu::v.level=psu::Level::Unknown;telemetry_trip("psu_not_verified");
 struct InvalidSample{float*field;const char*code;};
 InvalidSample invalid[]={{&g_state.chip_temp_max,"asic_temperature_nonfinite"},{&g_state.vr_temp,"vrm_temperature_nonfinite"},{&g_state.pin,"power_nonfinite"},{&g_state.iin,"input_current_nonfinite"},{&g_state.iout,"output_current_nonfinite"},{&g_state.vin,"input_voltage_nonfinite"},{&g_state.vout,"output_voltage_nonfinite"},{&g_state.error_pct,"asic_errors_nonfinite"}};
 for(auto sample:invalid)for(float value:{NAN,INFINITY,-INFINITY}){reset();begin();*sample.field=value;telemetry_trip(sample.code);}
 reset();begin();g_state.vout=1.33f;assert(!turbo::check()&&turbo::reason()==turbo::Reason::Voltage&&!turbo::recovery_ready());
 reset();begin();turbo::stop(turbo::Reason::HardwarePower);turbo::stop(turbo::Reason::Frequency);assert(turbo::reason()==turbo::Reason::HardwarePower);turbo::finish();
 reset();begin();turbo::stop(turbo::Reason::User);turbo::stop(turbo::Reason::Power);assert(turbo::reason()==turbo::Reason::User);turbo::finish();
 // A removed unlock is a consumed, latched failure, never a pending-loop spin.
 reset();assert(command(arm)==0);cfg.overclock=false;{turbo::Point a;assert(!turbo::begin(a));assert(!turbo::pending()&&turbo::reason()==turbo::Reason::Settings);}turbo::finish();
 // Current sensor diagnostics clear only after a fully healthy preflight.
 // The previous fault classification and its cancellation latch remain intact.
 auto recovered_telemetry=[&](){
   fresh();assert(turbo::preflight()==turbo::Reason::None);
   assert(!strcmp(turbo::recovery_snapshot().telemetry_fault,"none"));
   assert(!strcmp(turbo::recovery_snapshot().last_fault,"telemetry"));
   assert(turbo::reason()==turbo::Reason::Telemetry&&turbo::cancelled());
 };
 reset();begin();psu::v.level=psu::Level::Unknown;telemetry_trip("psu_not_verified");
 psu::v.level=psu::Level::Ok;recovered_telemetry();
 reset();begin();now_us+=4000000;g_state.hash_counter_ms=uint32_t(now_us/1000);g_state.power_sample_ms=uint32_t(now_us/1000);telemetry_trip("telemetry_stale");
 recovered_telemetry();
 reset();begin();g_state.pin=NAN;telemetry_trip("power_nonfinite");
 g_state.pin=23;g_state.pool_connected=false;
 assert(turbo::preflight()==turbo::Reason::Network);
 assert(!strcmp(turbo::recovery_snapshot().telemetry_fault,"power_nonfinite"));
 g_state.pool_connected=true;recovered_telemetry();
 // Stop survives reboot of the controller and can explicitly be restarted.
 reset();assert(command(arm)==0);assert(command("{\\\"enabled\\\":false}")==0);assert(!cfg.autotune&&!turbo::pending()&&!turbo::engaged());turbo::start();assert(!cfg.autotune);assert(command(arm)==0&&cfg.autotune);turbo::finish();cfg.overclock=false;
""");p.write_text(s)

# Rejected historic modes stay quarantined across searches in this boot, including
# both legacy startup seeds and regular candidate selection. A cold init clears
# the RAM quarantine so changed physical conditions can be evaluated afresh.
p=root/'tests/turbo.cpp';s=p.read_text();marker=' if(getenv("AXEFORGE_API_JSON"))'
assert s.count(marker)==1
case=r''' reset();begin();turbo::archive=turbo::Archive{};
 turbo::Point rejected{800,1170,23,1600,0,uint32_t(time(nullptr)),30,0,55,60,5.1f};
 turbo::archive.points[0]=rejected;turbo::seed=rejected;turbo::restored_seed=true;
 turbo::reject_restore();turbo::reject_restore();
 assert(turbo::rejected_count==1&&!turbo::restoring());
 turbo::probe(800,1170,1600,23,55,60);
 assert(!turbo::next_candidate(candidate));
 turbo::probe(775,1170,1550,22.5f,55,60);
 assert(turbo::next_candidate(candidate)&&candidate.mhz==775);
 turbo::finish();assert(command(arm)==0);
 {turbo::Point a;assert(turbo::begin(a));assert(turbo::start_point().mhz!=800);}
 assert(turbo::restore_rejected(rejected));turbo::finish();turbo::start();
 assert(!turbo::restore_rejected(rejected));
'''
p.write_text(s.replace(marker,case+marker,1))

# Exercise the real archive selector/budget, alongside the actual phase tests
# above. The only fake here supplies hardware/clock/NVS inputs to turbo.cpp.
p=root/'tests/turbo.cpp';s=p.read_text();marker=' if(getenv("AXEFORGE_API_JSON"))'
assert s.count(marker)==1
case=r'''
 auto prepare_reevaluation=[&](){
  reset();begin();turbo::archive=turbo::Archive{};turbo::probe_count=0;turbo::rejected_count=0;
  turbo::reevaluation_attempted=false;turbo::reevaluation_failure_next=0;
  for(auto &failed:turbo::reevaluation_failures)failed={};
  assert(remember_verified(825,1210,1650,24,55,60));
  g_state.freq_mhz=688;g_state.core_mv=1150;g_state.vout=1.15f;g_state.pin=18.7f;
  g_state.iin=18.7f/5.1f;g_state.expected_ghs=1376;g_state.error_pct=.5f;fresh();
  turbo::verified(688,1150,1376,18.7f);turbo::holding(turbo::Reason::None);
  return uint32_t(now_us/1000);
 };
 auto healthy_since=prepare_reevaluation();turbo::Point higher;
 now_us+=3599000000LL;fresh();
 const auto before_promotion_writes=nvs_writes;
 assert(!turbo::reevaluation_candidate(higher,1376,healthy_since));
 now_us+=1000000;fresh();
 assert(turbo::reevaluation_candidate(higher,1376,healthy_since)&&higher.mhz==825&&higher.mv==1210);
 assert(nvs_writes==before_promotion_writes);
 assert(!turbo::reevaluation_candidate(higher,1376,healthy_since));
 // Starting another phase after a network recovery does not reset the shared
 // two-hour attempt budget. No candidate can erase that anti-oscillation gate.
 turbo::finish();turbo::queued=true;
 {turbo::Point a;assert(turbo::begin(a));}
 turbo::verified(688,1150,1376,18.7f);turbo::holding(turbo::Reason::None);fresh();
 assert(!turbo::reevaluation_candidate(higher,1376,healthy_since));
 turbo::reevaluation_failed(higher);
 now_us+=7200000000LL;fresh();
 assert(!turbo::reevaluation_candidate(higher,1376,healthy_since)); // six-hour quarantine dominates two-hour retry
 now_us+=14401000000LL;fresh();
 assert(turbo::reevaluation_candidate(higher,1376,healthy_since));
 // RAM search peaks and stale/config-incompatible evidence never promote.
 healthy_since=prepare_reevaluation();now_us+=3600000000LL;fresh();
 turbo::archive=turbo::Archive{};turbo::probe(825,1210,1650,24,55,60);
 assert(!turbo::reevaluation_candidate(higher,1376,healthy_since));
 auto archive_point=turbo::Point{825,1210,24,1650,0,uint32_t(time(nullptr)),30,0,55,60,5.1f};
 turbo::archive.points[0]=archive_point;turbo::archive.points[0].time-=86401;
 assert(!turbo::reevaluation_candidate(higher,1376,healthy_since));
 turbo::archive.points[0]=archive_point;turbo::archive.points[0].cap=25;
 assert(!turbo::reevaluation_candidate(higher,1376,healthy_since));
 turbo::archive.points[0]=archive_point;turbo::archive.points[0].ghs=1400;
 assert(!turbo::reevaluation_candidate(higher,1376,healthy_since));
 turbo::archive.points[0]=archive_point;turbo::archive.points[0].watts=25.1f;
 assert(!turbo::reevaluation_candidate(higher,1376,healthy_since));
 turbo::archive.points[0]=archive_point;turbo::archive.points[0].mhz=687;
 assert(!turbo::reevaluation_candidate(higher,1376,healthy_since)); // same actual687.5MHz PLL as current688 label
 // Each hardware/telemetry/user fault prevents an upward write, regardless
 // of the historic score. The current error requirement is stricter than4%.
 for(unsigned fault=0;fault<5;++fault){
  healthy_since=prepare_reevaluation();now_us+=3600000000LL;fresh();
  if(fault==0)turbo::stop(turbo::Reason::User);
  if(fault==1)g_state.chip_temp_max=65;
  if(fault==2)g_state.vout=1.4f;
  if(fault==3)g_state.telemetry_ms=uint32_t(now_us/1000)-3001;
  if(fault==4)g_state.error_pct=1.1f;
  assert(!turbo::reevaluation_candidate(higher,1376,healthy_since));
 }
'''
p.write_text(s.replace(marker,case+marker,1))

# Failed TPS reads are published as missing, never retained as a fresh sample.
p=root/'tests/board_turbo.py';s=p.read_text()
s=once(s,'assert(g_state.vin==5.1f&&g_state.power_sample_ms.load()==1000); // retained value cannot impersonate fresh power telemetry','assert(!isfinite(g_state.vin)&&g_state.power_sample_ms.load()==0); // missing VIN invalidates the complete measurement immediately')
s=once(s,'tps546::v=5.1f;tps546::p=NAN;sample_power();assert(g_state.power_sample_ms.load()==1000);','tps546::v=5.1f;tps546::p=NAN;sample_power();assert(!isfinite(g_state.pin)&&g_state.power_sample_ms.load()==0);')
s=once(s,'tps546::p=17;tps546::i=NAN;sample_power();assert(g_state.power_sample_ms.load()==1000);','tps546::p=17;tps546::i=NAN;sample_power();assert(!isfinite(g_state.iout)&&g_state.power_sample_ms.load()==0);')
s=once(s,'tps546::i=15;sample_power();assert(g_state.power_sample_ms.load()==5000);','tps546::i=15;sample_power();assert(g_state.power_sample_ms.load()==5000);\n tps546::vo=NAN;sample_power();assert(!isfinite(g_state.vout)&&g_state.power_sample_ms.load()==0);\n tps546::vo=1.17f;sample_power();assert(g_state.vin==5.1f&&g_state.vout==1.17f&&g_state.power_sample_ms.load()==5000);')
p.write_text(s)

# Keep the strict production API contract synchronized; no additionalProperties escape.
import json
for path in [root/'overlay/docs/native-api.json',root/'upstream/docs/native-api.json']:
    document=json.loads(path.read_text())
    schema=document['paths']['/api/turbo']['get']['responses']['200']['content']['application/json']['schema']
    fields={
        'recoveryState':{'type':'string','enum':['boot','preflight','restore','search','verify','hold','degraded','wait_network','wait_telemetry','recovery','backoff','safe_mode','fatal_lockout','user_stop']},
        'recoveryAttempt':{'type':'integer','minimum':0},
        'retryInMs':{'type':'integer','minimum':0},
        'telemetryFault':{'type':'string'},
        'lastFault':{'type':'string'},
        'sessionVerified':{'type':'boolean'},
        'sessionFreq':{'type':'integer','minimum':0},
        'sessionMv':{'type':'integer','minimum':0},
        'sessionGHs':{'type':'number','minimum':0},
    }
    schema['properties'].update(fields)
    for key in fields:
        if key not in schema['required']:schema['required'].append(key)
    path.write_text(json.dumps(document,indent=2)+'\n')
