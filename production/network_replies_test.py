#!/usr/bin/env python3
"""Fault injection against production V1 reply observer and reconnect request."""
from pathlib import Path
import subprocess
import tempfile
root = Path(__file__).resolve().parents[1]
text = (root/'upstream/main/stratum/pools.cpp').read_text()
a = text.index('static bool replies_failed(')
b = text.index('\nstatic void run_v1(',a)
observer = text[a:b]
a = text.index('void request_reconnect(int i)')
b = text.index('\nvoid start()',a)
request = text[a:b]
# Reader integration is mandatory: a helper existing without a live call cannot
# pass this test. The baseline must be created anew before its actual loop.
a = text.index('static void run_v1(')
b = text.index('// ------------------------------------------------------------------ Stratum V2',a)
reader = text[a:b]
assert reader.count('const auto reply_baseline=hunter::work_snapshot(p.idx);') == 1
assert reader.index('const auto reply_baseline=') < reader.index('while (!p.restart')
assert reader.index('if(replies_failed(p,reply_baseline))break;') < reader.index('esp_transport_poll_read(')
# Requests must not turn reconnect into a manual-configuration event or wake
# through the pool task's bounded delay.
assert 'config_epoch.' not in request and 'xTaskNotify' not in request
code = r'''
#include <atomic>
#include <cassert>
#include <cstdint>
#include <cstring>
#define AF_MAX_POOLS 4
struct Pool {int idx=0;std::atomic<bool>restart{false};std::atomic<uint32_t>config_epoch{7};};
Pool s_pools[4];
struct {struct Slot {bool connected=true;}pools[4];}g_state;
namespace hunter {struct WorkSnapshot {uint32_t missing=0,failed=0;};WorkSnapshot work[4]{};WorkSnapshot work_snapshot(int p){return work[p];}}
namespace net_health {enum class Error{Read};unsigned errors[4]{};void error(int p,Error){++errors[p];}}
namespace journal {enum class Code{Network};enum class Level{Error};unsigned events=0;void record(Code,Level,unsigned before,unsigned after,const char*reason){assert(before==1&&after==0&&!strcmp(reason,"pool_reply_timeout"));++events;}}
unsigned status_updates[4]{};
void set_status(Pool&p,const char*message){assert(!strcmp(message,"Share replies missing; reconnecting"));++status_updates[p.idx];}
namespace pools {void request_reconnect(int);}
''' + observer + '\nnamespace pools {\n' + request + '\n}\n' + r'''
int main(){
 for(int i=0;i<4;++i)s_pools[i].idx=i;
 pools::request_reconnect(-1);pools::request_reconnect(4);
 for(unsigned i=0;i<4;++i)assert(!s_pools[i].restart&&net_health::errors[i]==0);
 Pool &active=s_pools[0];const auto initial=hunter::work_snapshot(0);
 // The socket can deliver jobs indefinitely; no faults implies no reconnect.
 for(unsigned jobs=0;jobs<100000;++jobs)assert(!replies_failed(active,initial));
 hunter::work[0].missing=1;
 assert(replies_failed(active,initial)&&active.restart&&net_health::errors[0]==1);
 assert(!s_pools[1].restart&&s_pools[0].config_epoch==7);
 for(unsigned repeat=0;repeat<100000;++repeat)assert(replies_failed(active,initial));
 assert(net_health::errors[0]==1&&status_updates[0]==1&&journal::events==1); // one edge per session
 // A genuinely new session captures post-disconnect counters, so historic
 // missed requests cannot cause a reconnect loop in the healthy new session.
 active.restart=false;hunter::work[0].missing+=20;
 const auto restored=hunter::work_snapshot(0);
 for(unsigned jobs=0;jobs<100000;++jobs)assert(!replies_failed(active,restored));
 hunter::work[0].failed=1;
 assert(replies_failed(active,restored)&&active.restart&&net_health::errors[0]==2);
 // Failure/recovery on one pool must leave standby sockets untouched.
 assert(!s_pools[1].restart&&!s_pools[2].restart&&!s_pools[3].restart);
 active.restart=false;g_state.pools[0].connected=false;
 pools::request_reconnect(0);assert(!active.restart&&net_health::errors[0]==2);
 // Unsigned counter rollover remains a visible new fault, not a reset loop.
 g_state.pools[0].connected=true;hunter::work[0].missing=UINT32_MAX;
 const auto edge=hunter::work_snapshot(0);hunter::work[0].missing=0;
 assert(replies_failed(active,edge)&&active.restart&&net_health::errors[0]==3&&journal::events==3);
}
'''
with tempfile.TemporaryDirectory() as directory:
    source=Path(directory)/'replies.cpp';binary=Path(directory)/'replies'
    source.write_text(code)
    subprocess.run(['g++','-std=c++17','-Wall','-Wextra','-Werror','-fsanitize=address,undefined','-fno-sanitize-recover=all',str(source),'-o',str(binary)],check=True)
    subprocess.run([str(binary)],check=True,timeout=20)
print('PASS production V1 missing-reply observer: live jobs/no ACK, session baseline, repeated faults, pool isolation, no backoff bypass, counter wrap')
