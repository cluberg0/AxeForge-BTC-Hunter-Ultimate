#!/usr/bin/env python3
"""Exercise actual counter producer and install counter-aware native fixtures.

Params: none when copied to prepared tests. Effects: native ASan/UBSan tests.
Example: python3 tests/production_counters.py
"""
from pathlib import Path
import subprocess
import tempfile


def once(text, old, new):
    assert text.count(old) == 1, (old[:120], text.count(old))
    return text.replace(old, new, 1)


MOCK = r'''
static miner::ErrorSnapshot counter_sample;
static bool counter_automatic=true;
namespace miner {
ErrorSnapshot error_snapshot(){auto v=counter_sample;if(counter_automatic){v.error_pct=g_state.error_pct;v.actual_mhz=asic::frequency();v.core_mv=g_state.core_mv;}return v;}
void point_changing(){counter_sample=error_snapshot();counter_automatic=false;counter_sample.transitioning=true;counter_sample.valid=false;g_state.hash_counter_ms=0;}
void point_changed(){counter_sample.transitioning=false;counter_sample.point_known=true;counter_sample.valid=false;if(++counter_sample.mode_generation==0)counter_sample.mode_generation=1;counter_sample.changed_ms=uint32_t(esp_timer_get_time()/1000);counter_sample.actual_mhz=asic::frequency();counter_sample.core_mv=g_state.core_mv;}
}
'''


HEALTH_CASES = r'''
 // Published error data belongs to one completed frequency AND voltage pair.
 // New nonce freshness cannot relabel a previous point's error percentage.
 reset();begin();g_state.error_pct=4.6f;
 assert(!turbo::check()&&turbo::reason()==turbo::Reason::Errors);
 assert(turbo::recovery_ready());
 miner::point_changing();g_state.freq_mhz=712;miner::point_changed();turbo::changing();turbo::resume();
 assert(counter_sample.error_pct==4.6f&&!counter_sample.valid);
 now_us+=2900000;g_state.telemetry_ms=g_state.power_sample_ms=g_state.hash_counter_ms=uint32_t(now_us/1000);
 assert(turbo::check()); // same physical diag7 lag: NEW nonce, OLD 4.6%
 counter_sample.error_pct=4.6f;counter_sample.valid=true;counter_sample.sample_generation=counter_sample.mode_generation;
 counter_sample.sample_ms=uint32_t(now_us/1000);
 assert(!turbo::check()&&turbo::reason()==turbo::Reason::Errors); // fresh bad pair is immediate
 turbo::resume();assert(!turbo::check()&&turbo::reason()==turbo::Reason::Errors); // no blind resume grace
 reset();begin();miner::point_changing();g_state.core_mv=1180;miner::point_changed();turbo::changing();
 assert(turbo::check());now_us+=15001000;g_state.telemetry_ms=g_state.power_sample_ms=g_state.hash_counter_ms=uint32_t(now_us/1000);
 assert(!turbo::check()&&turbo::reason()==turbo::Reason::Telemetry);
 assert(!strcmp(turbo::recovery_snapshot().telemetry_fault,"error_counter_previous_point"));
 reset();begin();miner::point_changing();miner::point_changed();g_state.pin=30.1f;
 assert(!turbo::check()&&turbo::reason()==turbo::Reason::HardwarePower);
 reset();begin();miner::point_changing();miner::point_changed();g_state.chip_temp_max=66;
 assert(!turbo::check()&&turbo::reason()==turbo::Reason::Thermal);
 reset();begin();miner::point_changing();miner::point_changed();g_state.vin=4.7f;
 assert(!turbo::check()&&turbo::reason()==turbo::Reason::Supply);
 reset();begin();miner::point_changing();miner::point_changed();g_state.fan_rpm[0]=0;
 assert(!turbo::check()&&turbo::reason()==turbo::Reason::Thermal);
 reset();begin();counter_automatic=false;counter_sample.actual_mhz+=1;
 assert(!turbo::check()&&turbo::reason()==turbo::Reason::Telemetry);
 assert(!strcmp(turbo::recovery_snapshot().telemetry_fault,"error_counter_identity"));
 reset();begin();counter_sample.sample_ms=uint32_t(now_us/1000)-10001;
 assert(!turbo::check()&&turbo::reason()==turbo::Reason::Telemetry);
 assert(!strcmp(turbo::recovery_snapshot().telemetry_fault,"error_counter_stale"));
 reset();begin();miner::point_changing();miner::point_changed();g_state.pool_connected=false;
 assert(!turbo::check()&&turbo::reason()==turbo::Reason::Network);
 reset();begin();miner::point_changing();miner::point_changed();cfg.chip_tune=true;
 assert(!turbo::check()&&turbo::reason()==turbo::Reason::Settings);
 reset();begin();counter_sample.mode_generation=UINT32_MAX;miner::point_changing();miner::point_changed();
 assert(counter_sample.mode_generation==1&&!counter_sample.valid);
'''


def finalize(root, source):
    p = root / 'tests/turbo.cpp'
    s = p.read_text()
    s = once(s, 'float frequency(){return float(g_state.freq_mhz);}', 'float frequency(){return bm1370_pll::solve(float(g_state.freq_mhz)).actual;}')
    marker = 'namespace psu{static State v{};const State&state(){return v;}}'
    s = once(s, marker, marker + '\n' + MOCK)
    s = once(s, 'g_state.power_sample_ms=t;}', '''g_state.power_sample_ms=t;
 counter_automatic=true;counter_sample={};counter_sample.valid=counter_sample.point_known=true;
 counter_sample.sample_generation=counter_sample.mode_generation;counter_sample.sample_ms=t;
 counter_sample.changed_ms=t-20000;counter_sample.actual_mhz=asic::frequency();counter_sample.core_mv=g_state.core_mv;
}''')
    s = once(s, 'reset();begin();turbo::changing();g_state.hash_counter_ms=0;', 'reset();begin();miner::point_changing();miner::point_changed();turbo::changing();g_state.hash_counter_ms=0;')
    s = once(s, 'now_us+=11000000;g_state.telemetry_ms=uint32_t(now_us/1000);g_state.power_sample_ms=uint32_t(now_us/1000);assert(!turbo::check()&&turbo::reason()==turbo::Reason::Telemetry);', 'now_us+=15001000;g_state.telemetry_ms=uint32_t(now_us/1000);g_state.power_sample_ms=uint32_t(now_us/1000);assert(!turbo::check()&&turbo::reason()==turbo::Reason::Telemetry);')
    a = s.index(' // The old point\'s error counter may settle for two seconds')
    b = s.index(' // A low user request', a)
    s = s[:a] + HEALTH_CASES + '\n' + s[b:]
    p.write_text(s)

    # These harnesses compile the actual apply() body. Keep the existing safety
    # vectors, and assert BEGIN/COMPLETE ordering at every injected write fault.
    for name in ('production_safety.py', 'turbo_phase.py'):
        p = root / 'tests' / name
        s = p.read_text()
        if name == 'production_safety.py':
            s = once(s, 'static unsigned fail=0,writes=0,checks=0,changes=0,stops=0;', '''static unsigned fail=0,writes=0,checks=0,changes=0,stops=0;
static unsigned counter_begins=0,counter_completes=0;
namespace miner {void point_changing(){++counter_begins;}void point_changed(){++counter_completes;}}''')
            s = once(s, 'f=from_f;v=from_v;fail=fault;writes=checks=changes=stops=0;', 'f=from_f;v=from_v;fail=fault;writes=checks=changes=stops=0;counter_begins=counter_completes=0;')
            s = once(s, '   bool ok=apply(target_f,target_v);', '''   bool ok=apply(target_f,target_v);
   assert(counter_begins==unsigned(from_f!=target_f||from_v!=target_v));
   assert(counter_completes==unsigned(ok&&(from_f!=target_f||from_v!=target_v)));''')
        else:
            marker = '#define ESP_LOGI'
            i = s.index(marker)
            s = s[:i] + 'namespace miner {void point_changing(){}void point_changed(){}}\n' + s[i:]
        p.write_text(s)

    p = root / 'tests/counter_actual.py'
    s = p.read_text()
    s = once(s, 'body=s[a:b]', '''body=s[a:b]
state=s[s.index('// --- hashrate counters'):s.index('static void invalidate_pool')]
state=state.replace('static int64_t s_win_start;', '')''')
    a = s.index('static std::atomic<bool>s_reset_counters')
    b = s.index("'''+('constexpr bool fixed", a)
    s = s[:a] + '''struct State{std::atomic<uint32_t>hash_counter_ms{0},error_counter_ms{0},error_counter_generation{0};float chip_ghs[1]{},chip_err_ghs[1]{},error_pct=0;}g_state;
static int64_t tick=1000000;int64_t esp_timer_get_time(){return tick;}
using portMUX_TYPE=int;
#define portMUX_INITIALIZER_UNLOCKED 0
#include "mining/miner.h"
namespace asic {float frequency(){return 825;}}
namespace board {uint16_t core_mv(){return 1210;}}
''' + s[b:]
    s = once(s, "+body+r'''", "+state+body.replace('static void on_counter(', 'static void actual_on_counter(')+r'''\nstatic void on_counter(int chip,uint32_t cnt,bool error){counter_cycle_begin();if(error)counter_error_request(s_counter_cycle_generation);actual_on_counter(chip,cnt,error);}\n")
    s = s.replace('#define portENTER_CRITICAL(x) ((void)0)', '#define portENTER_CRITICAL(x) ((void)(x))').replace('#define portEXIT_CRITICAL(x) ((void)0)', '#define portEXIT_CRITICAL(x) ((void)(x))')
    # Keep the actual pair lifecycle exercised too, although this legacy suite's
    # per-vector adapter calls only the raw handler.
    s = once(s, 'int main(){', 'int main(){counter_cycle_finish(0);')
    p.write_text(s)
    (root / 'tests/production_counters.py').write_text((source / 'qa_counters.py').read_text())
    p = root / 'scripts/test.sh'
    p.write_text(p.read_text() + '\npython3 tests/production_counters.py\n')


def actual_producer_test(root):
    s = (root / 'upstream/main/mining/miner.cpp').read_text()
    a = s.index('// --- hashrate counters')
    b = s.index('static void invalidate_pool', a)
    state = s[a:b].replace('static int64_t s_win_start;', '')
    a = s.index('static void on_counter(')
    b = s.index('// The chain occasionally', a)
    body = s[a:b]
    code = r'''
#include <atomic>
#include <cassert>
#include <cstring>
#include <cstdint>
#include <cmath>
#include <cstdio>
#include "core/hunter_math.h"
#include "mining/miner.h"
#define AF_NUM_ASICS 1
#define portENTER_CRITICAL(x) ((void)(x))
#define portEXIT_CRITICAL(x) ((void)(x))
#define ESP_LOGW(...) ((void)0)
using portMUX_TYPE=int;
#define portMUX_INITIALIZER_UNLOCKED 0
struct {std::atomic<uint32_t> hash_counter_ms{0},error_counter_ms{0},error_counter_generation{0};float chip_ghs[1]{},chip_err_ghs[1]{},error_pct=0;}g_state;
static int64_t tick=1000000;int64_t esp_timer_get_time(){return tick;}
namespace asic {static float actual=825;float frequency(){return actual;}}
namespace board {static uint16_t mv=1210;uint16_t core_mv(){return mv;}}
''' + state + body + r'''
static uint32_t nonce=1000,errors=10;
static void pair(unsigned delta=1500,unsigned bad=0,bool missing=false){
 auto gen=counter_cycle_begin();on_counter(0,nonce,false);tick+=500000;
 assert(counter_error_request(gen));if(!missing)on_counter(0,errors,true);tick+=500000;counter_cycle_finish(gen);
 nonce+=delta;errors+=bad;tick+=4000000;
}
int main(){
 miner::point_changing();miner::point_changed();auto first=miner::error_snapshot();
 assert(!first.valid&&first.point_known&&!first.transitioning&&first.actual_mhz==825&&first.core_mv==1210);
 pair();assert(!miner::error_snapshot().valid);pair();auto good=miner::error_snapshot();
 assert(good.valid&&good.error_pct==0&&good.sample_ms==6000&&good.sample_generation==good.mode_generation);
 assert(g_state.error_counter_ms==good.sample_ms&&g_state.error_counter_generation==good.mode_generation);
 // New nonce is not publication: the actual previous error snapshot survives
 // until both real responses finish, without a renewed timestamp.
 auto gen=counter_cycle_begin();on_counter(0,nonce,false);assert(miner::error_snapshot().sample_ms==good.sample_ms);
 miner::point_changing();asic::actual=712.5f;miner::point_changed();
 assert(!counter_error_request(gen));on_counter(0,errors,true);counter_cycle_finish(gen);assert(!miner::error_snapshot().valid);
 // Queued data outside a request window must not seed the new baseline.
 on_counter(0,UINT32_MAX,true);tick+=5000000;pair();assert(!miner::error_snapshot().valid);
 pair(1500,100);assert(miner::error_snapshot().valid);pair();auto bad=miner::error_snapshot();
 assert(bad.valid&&bad.error_pct>4&&bad.actual_mhz==712.5f);
 auto stamp=bad.sample_ms;pair(1500,0,true);assert(miner::error_snapshot().sample_ms==stamp);
 pair();assert(miner::error_snapshot().sample_ms==stamp);pair();assert(miner::error_snapshot().sample_ms!=stamp);
 // Voltage-only changes invalidate just as PLL changes do; generation wraps
 // to nonzero and the old sample can never match the new mode.
 s_error_snapshot.mode_generation=UINT32_MAX;miner::point_changing();board::mv=1220;miner::point_changed();
 assert(miner::error_snapshot().mode_generation==1&&!miner::error_snapshot().valid&&miner::error_snapshot().core_mv==1220);
 pair(0);pair(0);auto baseline_stamp=miner::error_snapshot().sample_ms;pair(0);assert(!miner::error_snapshot().valid&&miner::error_snapshot().sample_ms==baseline_stamp);
 // A manual/external board write without tuner markers is discovered at the
 // next request. It opens a new generation and requires a complete baseline,
 // never relabelling a previous point's nonzero error rate or rate denominator.
 pair(1500,100);pair();assert(miner::error_snapshot().valid&&miner::error_snapshot().error_pct>4);
 auto external_gen=miner::error_snapshot().mode_generation;board::mv=1230;pair();
 assert(!miner::error_snapshot().valid&&miner::error_snapshot().mode_generation!=external_gen&&miner::error_snapshot().core_mv==1230);
 pair();assert(miner::error_snapshot().valid&&miner::error_snapshot().error_pct==0);
 gen=counter_cycle_begin();on_counter(0,nonce,false);tick+=500000;assert(counter_error_request(gen));on_counter(0,errors,true);
 asic::actual=700;counter_cycle_finish(gen);assert(!miner::error_snapshot().valid&&miner::error_snapshot().actual_mhz==700);
 pair();assert(!miner::error_snapshot().valid);pair();assert(miner::error_snapshot().valid&&miner::error_snapshot().actual_mhz==700);
 auto known=miner::error_snapshot();asic::actual=NAN;assert(counter_cycle_begin()==0);
 assert(!miner::error_snapshot().valid&&miner::error_snapshot().mode_generation==known.mode_generation&&miner::error_snapshot().changed_ms==known.changed_ms);
 tick+=16000000;assert(counter_cycle_begin()==0&&miner::error_snapshot().changed_ms==known.changed_ms);
 asic::actual=687.5f;pair();assert(!miner::error_snapshot().valid);pair();assert(miner::error_snapshot().valid&&miner::error_snapshot().actual_mhz==687.5f);
 // An incomplete apply remains invalid/transitioning, with no grace renewed
 // by requests, nonce callbacks, resume, or power/pausing reset polling.
 miner::point_changing();assert(counter_cycle_begin()==0);assert(miner::error_snapshot().transitioning&&!miner::error_snapshot().valid);
 std::puts("PASS actual counter producer: generation/begin/complete, baseline, paired response freshness, old-error lag, crossing cycles, missing reply, zero denominator, genuine >4%, voltage-only, external/manual identity change and uint32 generation wrap");
}
'''
    with tempfile.TemporaryDirectory() as d:
        cpp, exe = Path(d) / 'counter.cpp', Path(d) / 'counter'
        cpp.write_text(code)
        subprocess.run(['g++', '-std=c++17', '-Wall', '-Wextra', '-Werror', '-g', '-O1',
                        '-fsanitize=address,undefined', '-fno-sanitize-recover=all',
                        '-I' + str(root / 'upstream/main'), str(cpp), '-o', str(exe)], check=True)
        subprocess.run([str(exe)], check=True)


if __name__ == '__main__':
    actual_producer_test(Path(__file__).resolve().parents[1])
