#!/usr/bin/env python3
"""Require an authorized, current-session fresh Stratum job before hashing/tuning."""
from pathlib import Path
import sys
root = Path(sys.argv[1]).resolve()
p = root / 'upstream/main/stratum/pools.cpp'
s = p.read_text()
def once(old, new):
    global s
    assert s.count(old) == 1, (old[:100], s.count(old))
    s = s.replace(old, new, 1)
once('    bool subscribed = false;', '    bool subscribed = false;\n    bool authorized = false; // guarded by job lock; reset each V1 session')
once('    p.subscribed = false;\n    xSemaphoreGive(p.lock);', '    p.subscribed = false;\n    p.authorized = false;\n    xSemaphoreGive(p.lock);')
once('''        } else if (rid == ID_AUTHORIZE) {
            if (!cJSON_IsTrue(result)) set_status(p, "Worker rejected - check address");''', '''        } else if (rid == ID_AUTHORIZE) {
            xSemaphoreTake(p.lock, portMAX_DELAY);
            p.authorized = cJSON_IsTrue(result);
            xSemaphoreGive(p.lock);
            if (!cJSON_IsTrue(result)) {
                set_status(p, "Worker rejected - check address");
                p.restart = true; // failed authorization cannot supply useful work
            }''')
once('''bool ready(int i)
{
    Pool &p = s_pools[i];
    xSemaphoreTake(p.lock, portMAX_DELAY);
    bool available = g_state.pools[i].connected && p.have_job && (p.proto == PoolProto::V2 || p.subscribed);
    xSemaphoreGive(p.lock);
    return available;
}''', '''bool ready(int i)
{
    if (i < 0 || i >= AF_MAX_POOLS) return false;
    Pool &p = s_pools[i];
    // Called from both the send barrier and tuner. Never block mining or its
    // watchdog indefinitely behind a dead pool task.
    if (!p.lock || xSemaphoreTake(p.lock, pdMS_TO_TICKS(100)) != pdTRUE) return false;
    const int64_t age = esp_timer_get_time() - p.received_us;
    bool available = !p.restart && g_state.pools[i].connected && p.have_job &&
        p.received_us > 0 && age >= 0 && age <= IDLE_RECONNECT_S * 1000000LL &&
        (p.proto == PoolProto::V2 || (p.subscribed && p.authorized));
    xSemaphoreGive(p.lock);
    return available;
}''')
# The V1 transport must recover when jobs arrive but share replies do not.
# A per-session baseline excludes disconnect cleanup from the next session.
once('static void run_v1(Pool &p, const PoolCfg &cfg)', '''static bool replies_failed(Pool &p,const hunter::WorkSnapshot &baseline)
{
    const auto current=hunter::work_snapshot(p.idx);
    if(current.failed==baseline.failed&&current.missing==baseline.missing)return false;
    pools::request_reconnect(p.idx);
    return true;
}

static void run_v1(Pool &p, const PoolCfg &cfg)''')
once('    p.bad_subscribe = false;\n    while (!p.restart && !p.bad_subscribe) {', '''    p.bad_subscribe = false;
    const auto reply_baseline=hunter::work_snapshot(p.idx);
    while (!p.restart && !p.bad_subscribe) {
        if(replies_failed(p,reply_baseline))break;''')
once('uint32_t session_id(int i){return i>=0&&i<AF_MAX_POOLS?s_pools[i].session.load():0;}', '''uint32_t session_id(int i){return i>=0&&i<AF_MAX_POOLS?s_pools[i].session.load():0;}
void request_reconnect(int i)
{
    if(i<0||i>=AF_MAX_POOLS)return;
    Pool &p=s_pools[i];
    if(!g_state.pools[i].connected||p.restart.exchange(true))return;
    net_health::error(i,net_health::Error::Read);
    set_status(p,"Share replies missing; reconnecting");
    // Do not notify the task or change config_epoch: either would skip the
    // ordinary 2..60 second transport backoff. The reader uses a bounded 200ms poll.
}''')
p.write_text(s)
header=root/'upstream/main/stratum/pools.h'
h=header.read_text()
assert h.count('uint32_t session_id(int pool);')==1
header.write_text(h.replace('uint32_t session_id(int pool);','uint32_t session_id(int pool);\nvoid request_reconnect(int pool);',1))
# This harness compiles the actual production ready() body and injects each
# constituent session failure. It does not maintain a second readiness policy.
test = Path(__file__).with_name('network_ready_test.py').read_text()
(root / 'tests/network_ready.py').write_text(test)
(root/'tests/network_replies.py').write_text(Path(__file__).with_name('network_replies_test.py').read_text())
test_runner=root/'scripts/test.sh'
test_runner.write_text(test_runner.read_text()+'\npython3 tests/network_replies.py\n')
print('Stratum readiness: authorization/fresh jobs; per-session missing-reply recovery preserves transport backoff')
