#!/usr/bin/env python3
"""Fault injection against the production Stratum readiness function."""
from pathlib import Path
import subprocess
import tempfile
root = Path(__file__).resolve().parents[1]
s = (root / 'upstream/main/stratum/pools.cpp').read_text()
a = s.index('bool ready(int i)')
b = s.index('\nbool fetch_job(', a)
source = r'''
#include <cassert>
#include <cstdint>
#define AF_MAX_POOLS 4
#define IDLE_RECONNECT_S 180
#define pdTRUE 1
#define pdMS_TO_TICKS(x) (x)
enum class PoolProto {V1,V1Tls,V2};
struct Pool {bool restart=false;void*lock=(void*)1;bool have_job=true;int64_t received_us=1;PoolProto proto=PoolProto::V1;bool subscribed=true,authorized=true;};
Pool s_pools[4];
struct State {struct Slot {bool connected=true;} pools[4];} g_state;
bool lock_ok=true;int takes=0,gives=0;int64_t clock_us=1000000;
int xSemaphoreTake(void*,int timeout){assert(timeout==100);++takes;return lock_ok;}
void xSemaphoreGive(void*){++gives;}
int64_t esp_timer_get_time(){return clock_us;}
''' + s[a:b] + r'''
int main(){
 assert(ready(0));assert(!ready(-1)&&!ready(4));
 auto &p=s_pools[0];
 p.authorized=false;assert(!ready(0));p.authorized=true;
 p.subscribed=false;assert(!ready(0));p.subscribed=true;
 p.have_job=false;assert(!ready(0));p.have_job=true;
 p.restart=true;assert(!ready(0));p.restart=false;
 g_state.pools[0].connected=false;assert(!ready(0));g_state.pools[0].connected=true;
 p.received_us=0;assert(!ready(0));p.received_us=1;
 clock_us=180000001;assert(ready(0));++clock_us;assert(!ready(0));
 p.received_us=clock_us+1;assert(!ready(0));p.received_us=clock_us;
 lock_ok=false;int before=gives;assert(!ready(0)&&gives==before);lock_ok=true;
 p.lock=nullptr;assert(!ready(0));p.lock=(void*)1;
 p.proto=PoolProto::V2;p.subscribed=p.authorized=false;assert(ready(0));
 // 72 hours of churn must not turn a stale job into readiness or leak locks.
 for(int i=0;i<259200;++i){clock_us+=1000000;p.received_us=(i%200==0?clock_us:p.received_us);bool actual=ready(0);assert(actual==(clock_us-p.received_us<=180000000));}
 assert(takes==gives+1);
}
'''
with tempfile.TemporaryDirectory() as directory:
    p = Path(directory) / 'ready.cpp'
    p.write_text(source)
    binary = Path(directory) / 'ready'
    subprocess.run(['g++','-std=c++17','-Wall','-Wextra','-Werror','-fsanitize=address,undefined','-fno-sanitize-recover=all',str(p),'-o',str(binary)], check=True)
    subprocess.run([str(binary)], check=True, timeout=20)
print('PASS production Stratum readiness: authorization, stale/future/missing jobs, locks, 72h churn')
