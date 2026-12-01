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
p.write_text(s)
# This harness compiles the actual production ready() body and injects each
# constituent session failure. It does not maintain a second readiness policy.
test = Path(__file__).with_name('network_ready_test.py').read_text()
(root / 'tests/network_ready.py').write_text(test)
print('Stratum readiness: authorized + fresh current job, bounded lock and invalid slot guards')
