#!/usr/bin/env python3
"""Fault-test actual production window_end(), not a duplicate score formula."""
from pathlib import Path
import subprocess
import tempfile
root=Path(__file__).resolve().parents[1]
s=(root/'upstream/main/core/turbo.cpp').read_text()
a=s.index('bool window_end(');b=s.index('\nbool remember(',a)
code=r'''
#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
struct Snapshot {double work=0,squared=0;uint32_t accepted=0,rejected=0;};
static Snapshot first{},current{};
namespace hunter {Snapshot work_snapshot(int){return current;}}
static int pool=0;static int64_t window_started=1000000,now=301000000;
int64_t esp_timer_get_time(){return now;}
struct {float expected_ghs=1600,pin=23;}g_state;
static float last_useful=0,last_score=0,baseline_useful=0,baseline_watts=0;
static double baseline_effective=0;static unsigned last_replies=0;
enum class Reason {None,Telemetry,Network,Errors,Useful};static Reason reason=Reason::None;
void stop(Reason r){reason=r;}
void telemetry_error(const char*){}
'''+s[a:b]+r'''
static void clear(){first=current={};last_useful=last_score=baseline_useful=baseline_watts=0;baseline_effective=0;last_replies=0;reason=Reason::None;g_state.pin=23;}
static void sample(double rate,unsigned count,double neff=0){
 current.accepted=count;current.work=rate*300.*1e9/4294967296.;current.squared=current.work*current.work/(neff?neff:count);
}
int main(){
 clear();sample(1600,1000);assert(window_end(1600)&&baseline_effective>=999);
 g_state.pin=25;sample(800,1000);assert(!window_end(1700)&&reason==Reason::Useful);
 clear();sample(1600,1000);assert(window_end(1600));g_state.pin=25;sample(1550,1000);assert(window_end(1700)); // within sampling noise
 clear();sample(1600,30);assert(window_end(1600));g_state.pin=25;sample(1200,30);assert(window_end(1700)); // thirty shares cannot prove a25% difference
 clear();sample(1600,29);assert(window_end(1600)&&baseline_effective==0);g_state.pin=25;sample(100,29);assert(window_end(1700)); // sparse solo stays physical
 clear();sample(1600,1000,2);assert(window_end(1600)&&baseline_effective==0);g_state.pin=25;sample(100,1000,2);assert(window_end(1700)); // weighted difficulty uncertainty
 clear();sample(1600,1000);assert(window_end(1600));g_state.pin=22;sample(800,1000);assert(window_end(1700)); // no extra consumption
 clear();sample(1600,1000);assert(window_end(1600));g_state.pin=23.4;sample(800,1000);assert(window_end(1700)); // sub-margin sensor variation
 clear();sample(1600,1000);assert(window_end(1600));g_state.pin=25;sample(1000,1000);assert(!window_end(1700)); // higher physical rate cannot conceal useful-work loss
 clear();sample(1600,1000);current.work=NAN;assert(!window_end(1600)&&reason==Reason::Telemetry);
 // The old two-reject/1% rule incorrectly classified these healthy
 // connected windows as Network and downclocked HOLD every ten-minute check.
 for(unsigned accepted:{0u,2u,30u,150u,1000u}){
  clear();if(accepted)sample(1600,accepted);current.rejected=2;
  assert(window_end(1600)&&reason==Reason::None);
 }
 clear();sample(1600,1000);current.rejected=20;assert(!window_end(1600)&&reason==Reason::Useful);
 clear();sample(1600,990);current.rejected=10;assert(window_end(1600)&&reason==Reason::None); // observed 1%, lower confidence bound below 1%
 clear();sample(1600,10000);current.rejected=5;assert(window_end(1600)&&reason==Reason::None); // enough rejects alone do not prove an elevated rate
 clear();current.rejected=5;assert(!window_end(1600)&&reason==Reason::Useful); // all five replies reject; no useful work
 clear();assert(window_end(1600)&&reason==Reason::None); // zero replies is sparse solo evidence, not Network
 clear();sample(1600,1000);assert(!window_end(1000)&&reason==Reason::Errors);
 std::puts("PASS production useful work: significant degradation blocks extra power; physical-rate bait, sparse/weighted noise, uncertainty, low-power exceptions and invalid samples");
}
'''
with tempfile.TemporaryDirectory() as d:
 p=Path(d)/'useful.cpp';exe=Path(d)/'useful';p.write_text(code)
 subprocess.run(['g++','-std=c++17','-Wall','-Wextra','-Werror','-fsanitize=address,undefined','-fno-sanitize-recover=all',str(p),'-o',str(exe)],check=True)
 subprocess.run([str(exe)],check=True)
