#!/usr/bin/env python3
"""Execute actual apply() under rail/PLL faults; simulate 72h network failover."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
s = (root / 'upstream/main/core/tuner.cpp').read_text()
a = s.index('static bool apply(')
b = s.index('\nstatic Result measure(', a)
apply = s[a:b]
code = r'''
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <vector>
#include "core/net_policy.h"
struct {struct {uint16_t trial_freq=0,trial_mv=0;}tuner;}g_state;
static uint16_t f=525,v=1150;
static bool enabled=true,healthy=true,unlocked=true;
static unsigned fail=0,writes=0,checks=0,changes=0,stops=0;
struct Write {char kind;uint16_t value;};static std::vector<Write> trace;
static uint16_t held(uint16_t target){return target;}
namespace turbo {
enum class Reason {Pll,Supply};
bool active(){return enabled;}bool check(){++checks;return healthy;}
bool unlocked(){return ::unlocked;}void changing(){++changes;}void stop(Reason){++stops;}
}
namespace board {
uint16_t clamp_freq(uint16_t target){return target>1000?1000:target<100?100:target;}
uint16_t clamp_mv(uint16_t target){return target>1300?1300:target<1000?1000:target;}
uint16_t freq_mhz(){return f;}uint16_t core_mv(){return v;}
bool set_freq_mhz(uint16_t target){trace.push_back({'f',target});if(++writes==fail)return false;f=target;return true;}
bool set_core_mv(uint16_t target){trace.push_back({'v',target});if(++writes==fail)return false;v=target;return true;}
}
''' + apply + r'''
int main(){
 const uint16_t frequencies[]={525,600,800,838,1000},voltages[]={1000,1150,1210,1300};
 unsigned cases=0;
 for(auto from_f:frequencies)for(auto from_v:voltages)for(auto target_f:frequencies)for(auto target_v:voltages){
  for(unsigned fault=0;fault<=3;fault++){
   f=from_f;v=from_v;fail=fault;writes=checks=changes=stops=0;trace.clear();healthy=true;
   bool ok=apply(target_f,target_v);
   if(fault&&fault<=trace.size())assert(!ok&&writes==fault&&stops==1);
   else assert(ok&&f==target_f&&v==target_v&&stops==0);
   // Any intermediate crossing must carry at least the endpoint voltage
   // needed by that frequency: voltage goes up before upclock; downclock
   // completes before voltage goes down. A failed write stops immediately.
   uint16_t seen_f=from_f,seen_v=from_v;
   for(unsigned i=0;i<trace.size();i++){
    const auto &w=trace[i];
    if(w.kind=='f'){
      if(w.value>seen_f)assert(seen_v>=target_v);
      if(i+1!=fault)seen_f=w.value;
    }else{
      if(w.value<seen_v)assert(seen_f<=target_f);
      if(i+1!=fault)seen_v=w.value;
    }
   }
   ++cases;
  }
  f=from_f;v=from_v;healthy=false;writes=checks=stops=0;trace.clear();fail=0;
  bool ok=apply(target_f,target_v);
  if(target_f>from_f||target_v>from_v)assert(!ok&&writes==0&&checks==1);
  else assert(ok&&f==target_f&&v==target_v); // a bad sensor must allow safe load reduction
 }
 // Every reconnect remains bounded; a short transient never resets the epoch.
 unsigned backoff=2;for(unsigned failure=0;failure<100000;failure++){
   backoff=net_policy::next_backoff(backoff,false);assert(backoff>=2&&backoff<=60);
 }assert(net_policy::next_backoff(backoff,true)==2);
 // A 72-hour policy simulation: nightly router reboot, primary DNS/pool
 // outages, primary flapping, changed Stratum sessions and all-pools-down.
 // This is policy simulation, not a claim of socket/Wi-Fi hardware testing.
 net_policy::Failover policy;uint32_t ids[4]={1,1,0,0};bool ok[4]{};
 uint64_t fallback=0,offline=0,primary=0;
 int64_t primary_up_since=0;bool prev0=false;int previous=-1;
 for(unsigned second=1;second<=72*3600;second++){
   unsigned day_second=second%86400;
   bool router_down=day_second<90;
   bool dns_down=(day_second>=18000&&day_second<18120);
   bool flap=day_second>=30000&&day_second<30100&&(second%20<10);
   bool backup_down=day_second>=50000&&day_second<50030;
   ok[0]=!router_down&&!dns_down&&!flap;ok[1]=!router_down&&!backup_down;ok[2]=ok[3]=false;
   if(ok[0]&&!prev0){ids[0]++;primary_up_since=second;}
   int chosen=policy.choose(ok,ids,int64_t(second)*1000000);
   if(!ok[0]&&!ok[1]){assert(chosen==-1);++offline;}
   else {assert(chosen>=0&&chosen<2&&ok[chosen]);if(chosen)++fallback;else ++primary;}
   // Failback to a preferred primary is allowed only after its current
   // session has continuously provided healthy work for thirty seconds.
   if(previous==1&&chosen==0&&ok[1])assert(second-primary_up_since>=30);
   if(previous>=0&&!ok[previous]&&(ok[0]||ok[1]))assert(chosen>=0);
   previous=chosen;prev0=ok[0];
 }
 assert(fallback>0&&offline>0&&primary>250000);
 std::printf("PASS production apply: %u ordered transition/fault cases; 100000 backoff faults; 72h failover simulation (%llu primary/%llu backup/%llu offline seconds)\n",cases,(unsigned long long)primary,(unsigned long long)fallback,(unsigned long long)offline);
}
'''
with tempfile.TemporaryDirectory() as d:
    cpp = Path(d) / 'safety.cpp'
    binary = Path(d) / 'safety'
    cpp.write_text(code)
    subprocess.run(['g++', '-std=c++17', '-g', '-O1', '-Wall', '-Wextra', '-Werror',
                    '-fsanitize=address,undefined', '-fno-sanitize-recover=all',
                    '-I' + str(root / 'upstream/main'), str(cpp), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)

# Read the final Gamma production telemetry producer: failed individual I2C
# channels must invalidate the complete sample immediately, even during a
# rapid sequence of intermittent bus errors.
s = (root / 'upstream/main/core/board_bitaxe.cpp').read_text()
a = s.index('        float v = tps546::vin();')
b = s.index('\n    }\n    // DS4432U path', a)
power = s[a:b]
code = r'''
#include <atomic>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <math.h>
#define AF_INA260 0
#define POWER_OFFSET_W 5.f
struct {float vin=NAN,vout=NAN,iout=NAN,pin=NAN,iin=NAN;std::atomic<uint32_t>power_sample_ms{0};}g_state;
static int64_t tick=1000000;int64_t esp_timer_get_time(){return tick;}
namespace tps546 {static float input=5.1f,output=1.17f,current=15.f,power=17.f;
float vin(){return input;}float vout(){return output;}float iout(){return current;}float pout(){return power;}}
static void sample(){
''' + power + r'''
}
int main(){
 float* channels[]={&tps546::input,&tps546::output,&tps546::current,&tps546::power};
 const float valid[]={5.1f,1.17f,15.f,17.f},bad[]={NAN,INFINITY,-INFINITY,0.f,-1.f};
 for(unsigned n=0;n<4096;n++){
  for(unsigned c=0;c<4;c++)*channels[c]=valid[c];
  tick+=1000000;sample();assert(g_state.power_sample_ms.load()==uint32_t(tick/1000));
  const unsigned channel=n%4;const float fault=bad[(n/4)%5];*channels[channel]=fault;
  tick+=1000000;sample();assert(g_state.power_sample_ms.load()==0);
  if(!isfinite(fault)){
   if(channel==0)assert(!isfinite(g_state.vin));
   if(channel==1)assert(!isfinite(g_state.vout));
   if(channel==2)assert(!isfinite(g_state.iout));
   if(channel==3)assert(!isfinite(g_state.pin));
  }
 }
 std::puts("PASS production Gamma telemetry: 4096 alternating good/failed power samples, NaN/Inf/negative/zero each channel; no stale value or freshness renewal");
}
'''
with tempfile.TemporaryDirectory() as d:
    cpp = Path(d) / 'power.cpp'
    binary = Path(d) / 'power'
    cpp.write_text(code)
    subprocess.run(['g++', '-std=c++17', '-g', '-O1', '-Wall', '-Wextra', '-Werror',
                    '-fsanitize=address,undefined', '-fno-sanitize-recover=all',
                    str(cpp), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
