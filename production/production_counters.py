#!/usr/bin/env python3
"""Bind actual ASIC error samples to completed frequency/voltage generations.

Params: prepared project; --finalize-tests after production_qa copied fixtures.
Effects: patch actual miner/tuner/health, mirror production files, install tests.
Example: python3 production/production_counters.py /workspace/prepared
"""
from pathlib import Path
import sys

root = Path(next(arg for arg in sys.argv[1:] if arg != '--finalize-tests')).resolve()
source = Path(__file__).resolve().parent


def once(text, old, new):
    assert text.count(old) == 1, (old[:120], text.count(old))
    return text.replace(old, new, 1)


def write(relative, text):
    path = root / 'upstream/main' / relative
    path.write_text(text)
    mirror = root / 'overlay/main' / relative
    mirror.parent.mkdir(parents=True, exist_ok=True)
    mirror.write_text(text)


if '--finalize-tests' in sys.argv:
    from qa_counters import finalize
    finalize(root, source)
    print('Counter generation final fixtures: installed actual producer/health/apply regressions')
    sys.exit(0)

for payload in ('operating_counters.h', 'counter_pairs.inc'):
    write('mining/' + payload, (source / payload).read_text())
path = root / 'upstream/main/mining/miner.h'
write('mining/miner.h', once(path.read_text(), '#pragma once', '#pragma once\n#include "mining/operating_counters.h"'))
path = root / 'upstream/main/core/state.h'
write('core/state.h', once(path.read_text(), '    std::atomic<uint32_t> hash_counter_ms{0};', '''    std::atomic<uint32_t> hash_counter_ms{0};
    std::atomic<uint32_t> error_counter_ms{0}, error_counter_generation{0};'''))

path = root / 'upstream/main/mining/miner.cpp'
s = once(path.read_text(), '#include <math.h>', '#include <math.h>\n#include <cmath>')
s = once(s, 'static int64_t s_win_start;', 'static int64_t s_win_start;\n\n#include "mining/counter_pairs.inc"')
a = s.index('static void on_counter(')
b = s.index('// The chain occasionally', a)
s = s[:a] + '''static void on_counter(int chip, uint32_t cnt, bool is_error)
{
    if (chip < 0 || chip >= AF_NUM_ASICS) return;
    const int64_t now = esp_timer_get_time();
    bool invalid_rate = false;
    float ghs = 0;
    portENTER_CRITICAL(&s_win_mux);
    if (s_reset_counters.exchange(false)) counter_invalidate_locked();
    const int kind = is_error ? 1 : 0;
    if (!s_counter_cycle_open || s_error_snapshot.transitioning ||
        s_counter_cycle_generation != s_error_snapshot.mode_generation ||
        is_error != s_counter_expect_error || s_counter_seen[kind][chip]) {
        portEXIT_CRITICAL(&s_win_mux);
        return;
    }
    s_counter_seen[kind][chip] = true;
    s_counter_response_ms[kind][chip] = uint32_t(now / 1000);
    int64_t *pt = is_error ? s_prev_err_t : s_prev_t;
    uint32_t *pc = is_error ? s_prev_err : s_prev_cnt;
    if (!pt[chip]) {
        pt[chip] = now;
        pc[chip] = cnt;
        portEXIT_CRITICAL(&s_win_mux);
        return;
    }
    const int64_t dt = now - pt[chip];
    const uint32_t dc = cnt - pc[chip]; // genuine unsigned counter wrap
    pt[chip] = now;
    pc[chip] = cnt;
    if (dt > 0) {
        ghs = float(double(dc) * 4294967296. / double(dt) / 1000.);
        if (!hunter_math::rate_ok(ghs)) {
            invalid_rate = true;
            if (!is_error) {
                g_state.chip_ghs[chip] = 0;
                g_state.hash_counter_ms.store(0);
                s_prev_err_t[chip] = 0;
            }
        } else {
            s_counter_rate_valid[kind][chip] = true;
            s_counter_rate[kind][chip] = ghs;
            if (is_error) {
                g_state.chip_err_ghs[chip] = ghs;
                s_win_err[chip] += dc;
            } else {
                g_state.chip_ghs[chip] = ghs;
                s_win_valid[chip] += dc;
                s_win_us[chip] += dt;
                g_state.hash_counter_ms.store(uint32_t(now / 1000));
            }
        }
    }
    portEXIT_CRITICAL(&s_win_mux);
    if (invalid_rate) ESP_LOGW(TAG, "invalid counter rate ASIC %d: %.0f GH/s; fresh baseline", chip + 1, ghs);
}

''' + s[b:]
s = once(s, '''        // two READ_ALL bursts must not overlap, so space them out
        asic::read_register_all(asic::REG_NONCE_COUNT);''', '''        // A request generation is opened before the burst. Responses outside
        // its channel/window or crossing a hardware change cannot be published.
        const uint32_t counter_generation = counter_cycle_begin();
        if (!counter_generation) {vTaskDelay(pdMS_TO_TICKS(500));continue;}
        asic::read_register_all(asic::REG_NONCE_COUNT);''')
s = once(s, '        asic::read_register_all(asic::REG_HW_ERROR_COUNT);', '        if (counter_error_request(counter_generation)) asic::read_register_all(asic::REG_HW_ERROR_COUNT);')
s = once(s, '        g_state.error_pct = (total + err) > 0 ? 100.0f * err / (total + err) : 0;', '        counter_cycle_finish(counter_generation);')
# The old aggregate error accumulator no longer supplies the safety sample.
s = once(s, '        float total = 0, err = 0;', '        float total = 0;')
s = once(s, '            err += g_state.chip_err_ghs[i];\n', '')
# Snapshot the shared detection count once and make the fixed array's bound
# explicit at use; single-ASIC builds must never enter the multi-chip median.
s = once(s, '        int chips = g_state.chips_detected < AF_NUM_ASICS ? g_state.chips_detected : AF_NUM_ASICS;',
         '        const int detected = g_state.chips_detected;\n        const int chips = std::min(detected, int(AF_NUM_ASICS));')
s = once(s, '        if (++periods > 3 && chips > 1 && g_state.expected_ghs > 0) {',
         '        if (++periods > 3 && chips > 1 && chips <= AF_NUM_ASICS && g_state.expected_ghs > 0) {')
write('mining/miner.cpp', s)

path = root / 'upstream/main/core/tuner.cpp'
s = once(path.read_text(), '    if(turbo::unlocked()&&freq!=board::freq_mhz())turbo::changing();', '''    const bool point_changes = freq != board::freq_mhz() || mv != board::core_mv();
    if (point_changes) miner::point_changing();''')
a = s.index('static bool apply(')
b = s.index('\nstatic Result measure(', a)
apply = s[a:b]
apply = once(apply, '    return true;', '''    if (point_changes) {
        miner::point_changed();
        if (turbo::unlocked()) turbo::changing();
    }
    return true;''')
s = s[:a] + apply + s[b:]
write('core/tuner.cpp', s)

path = root / 'upstream/main/core/turbo.cpp'
s = path.read_text()
if '#include "mining/miner.h"' not in s:
    s = '#include "mining/miner.h"\n' + s
s = once(s, ''' // ASIC counter reset after a PLL write has a bounded grace period only.
 const uint32_t changed=clock_change_ms.load();
 const bool settling=active()&&changed&&now-changed<=10000;''', ''' // Missing nonce data may wait only for a completed operating point's
 // bounded counter baseline. Manual unlocked operation uses the same policy.
 const auto counters=miner::error_snapshot();
 if(counters.transitioning)return telemetry_error("counter_mode_transition");
 const bool settling=unlocked()&&counters.point_known&&!counters.transitioning&&
     now-counters.changed_ms<=miner::CounterRecoveryMaxMs;''')
a = s.index(' if(!std::isfinite(g_state.error_pct))')
b = s.index(' // Current telemetry is healthy again;', a)
s = s[:a] + ''' const auto counters=miner::error_snapshot();
 const uint32_t now=uint32_t(esp_timer_get_time()/1000);
 if(counters.transitioning){telemetry_error("counter_mode_transition");return Reason::Telemetry;}
 const bool matching=counters.valid&&counters.sample_generation==counters.mode_generation;
 if(!matching){
   const bool waiting=unlocked()&&counters.point_known&&now-counters.changed_ms<=miner::CounterRecoveryMaxMs;
   if(!waiting){telemetry_error(counters.sample_generation?"error_counter_previous_point":"error_counter_missing");return Reason::Telemetry;}
 }else{
   if(!counters.sample_ms){telemetry_error("error_counter_missing");return Reason::Telemetry;}
   if(now-counters.sample_ms>2*miner::CounterPeriodMs){telemetry_error("error_counter_stale");return Reason::Telemetry;}
   if(!std::isfinite(counters.actual_mhz)||fabsf(counters.actual_mhz-asic::frequency())>.01f||counters.core_mv!=g_state.core_mv){telemetry_error("error_counter_identity");return Reason::Telemetry;}
   if(!std::isfinite(counters.error_pct)){telemetry_error("asic_errors_nonfinite");return Reason::Telemetry;}
   if(counters.error_pct<0||counters.error_pct>100){telemetry_error("asic_errors_range");return Reason::Telemetry;}
   if(counters.error_pct>=(active()?4:1))return Reason::Errors;
 }
''' + s[b:]
# A blind two-second resume bypass cannot make the previous point's errors new.
s = once(s, ' error_settle_until=uint32_t(esp_timer_get_time()/1000)+2000;', ' error_settle_until=0; // freshness belongs to the actual paired ASIC counters')
write('core/turbo.cpp', s)
stub = root / 'tests/stubs/core/state.h'
stub.write_text(once(stub.read_text(), 'std::atomic<uint32_t> telemetry_ms{0},hash_counter_ms{0},power_sample_ms{0};', 'std::atomic<uint32_t> telemetry_ms{0},hash_counter_ms{0},power_sample_ms{0},error_counter_ms{0},error_counter_generation{0};'))
print('ASIC error producer: paired actual responses, completed point generation, bounded 15s baseline; immediate hardware guards retained')
