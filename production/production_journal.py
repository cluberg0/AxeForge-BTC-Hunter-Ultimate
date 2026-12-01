#!/usr/bin/env python3
"""Install bounded event journal after production NVS/recovery overlays."""
from pathlib import Path
import sys

root = Path(sys.argv[1]).resolve()
source = Path(__file__).resolve().parent
for name in ("journal.h", "journal_data.h", "journal.cpp"):
    for base in (root / "upstream/main/core", root / "overlay/main/core"):
        (base / name).write_text((source / name).read_text())


def edit(relative, old, new):
    p = root / "upstream" / relative
    s = p.read_text()
    assert s.count(old) == 1, (relative, old[:80], s.count(old))
    p.write_text(s.replace(old, new, 1))


edit("main/main.cpp", '#include "core/turbo.h"', '#include "core/turbo.h"\n#include "core/journal.h"')
edit("main/main.cpp", "    turbo::start();", "    turbo::start();\n    journal::start();")
edit("main/core/turbo.cpp", '#include "turbo.h"', '#include "turbo.h"\n#include "core/journal.h"')
edit("main/core/turbo.cpp", "void stop(Reason r){", "void stop(Reason r){const bool was_cancelled=cancelled();const auto previous_reason=reason();")
edit("main/core/turbo.cpp", " // FAULT_EDGE_SNAPSHOT", " if(!was_cancelled||previous_reason!=r)journal::record(journal::Code::Transition,r==Reason::User?journal::Level::Info:journal::Level::Error,state.load(),5,text(r));")
edit("main/core/turbo.cpp", "void holding(Reason r){", "void holding(Reason r){journal::record(journal::Code::Transition,journal::Level::Info,state.load(),3,text(r));")
edit("main/core/turbo.cpp", "void finish(){", "void finish(){journal::record(journal::Code::Transition,journal::Level::Info,state.load(),4,\"finished\");")
edit("main/core/turbo.cpp", "void recovery_phase(RecoveryState s){recovery_state=s;recovery_deadline=0;}", "void recovery_phase(RecoveryState s){const auto before=recovery_state.exchange(s);recovery_deadline=0;if(before!=s)journal::record(journal::Code::Transition,journal::Level::Info,unsigned(before),unsigned(s),\"recovery_phase\");}")
edit("main/core/turbo.cpp", "void recovery_wait(RecoveryState s,unsigned attempts,uint32_t delay_ms){recovery_state=s;recovery_attempt=attempts;recovery_deadline=uint32_t(esp_timer_get_time()/1000)+delay_ms;}", "void recovery_wait(RecoveryState s,unsigned attempts,uint32_t delay_ms){const auto before=recovery_state.exchange(s);const auto old_attempt=recovery_attempt.exchange(attempts);recovery_deadline=uint32_t(esp_timer_get_time()/1000)+delay_ms;if(before!=s||old_attempt!=attempts)journal::record(journal::Code::Transition,journal::Level::Info,unsigned(before),unsigned(s),\"recovery_wait\");}")
edit("main/stratum/pools.cpp", '#include "core/hunter.h"', '#include "core/hunter.h"\n#include "core/journal.h"')
edit("main/stratum/pools.cpp", '    set_status(p,"Share replies missing; reconnecting");', '    journal::record(journal::Code::Network,journal::Level::Error,1,0,"pool_reply_timeout");\n    set_status(p,"Share replies missing; reconnecting");')
edit("main/core/monitor.cpp", '#include "core/turbo.h"', '#include "core/turbo.h"\n#include "core/journal.h"')
edit("main/core/monitor.cpp", "static void emergency(SysStatus status, const char *why)\n{", "static void emergency(SysStatus status, const char *why)\n{\n    journal::record(journal::Code::Emergency,journal::Level::Fatal,unsigned(g_state.status),unsigned(status),why);")
edit("main/net/web.cpp", '#include "core/turbo.h"', '#include "core/turbo.h"\n#include "core/journal.h"')
edit("main/net/web.cpp", '{"/api/logs", HTTP_GET, logs_get, NULL},', '{"/api/logs", HTTP_GET, logs_get, NULL},\n        {"/api/diagnostics", HTTP_GET, journal::download, NULL},')
edit("main/net/web.cpp", '    ESP_LOGW(TAG, "OTA upload started (%d bytes)", req->content_len);', '    ESP_LOGW(TAG, "OTA upload started (%d bytes)", req->content_len);\n    journal::record(journal::Code::Ota,journal::Level::Info,0,1,"upload_started");')
edit("main/net/web.cpp", '    ESP_LOGW(TAG, "OTA written to %s, rebooting", w.partition()->label);', '    ESP_LOGW(TAG, "OTA written to %s, rebooting", w.partition()->label);\n    journal::record(journal::Code::Ota,journal::Level::Info,1,2,"upload_verified_reboot");')
edit("main/net/web.cpp", '        ESP_LOGE(TAG, "OTA refused: image is for \'%s\', this is \'%s\'", w.found_board(), AF_BOARD_ID);', '        ESP_LOGE(TAG, "OTA refused: image is for \'%s\', this is \'%s\'", w.found_board(), AF_BOARD_ID);\n        journal::record(journal::Code::Ota,journal::Level::Error,1,3,"wrong_board");')
edit("main/net/web.cpp", '        return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Upload rejected: not a valid AxeForge app image");', '        journal::record(journal::Code::Ota,journal::Level::Error,1,3,"upload_rejected");\n        return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Upload rejected: not a valid AxeForge app image");')
edit("main/net/web.cpp", '        ESP_LOGE(TAG, "OTA refused: %s", w.error());', '        ESP_LOGE(TAG, "OTA refused: %s", w.error());\n        journal::record(journal::Code::Ota,journal::Level::Error,1,3,"image_verification_failed");')
# Native turbo tests own a mocked journal sink; the separate journal regression
# compiles and exercises the real storage, ring and streaming implementation.
p = root / "tests/turbo.cpp"
s = p.read_text()
anchor = '#include "../overlay/main/core/turbo.cpp"'
assert s.count(anchor) == 1
s = s.replace(anchor, anchor + '\nnamespace journal { unsigned error_records=0;void record(Code, Level level, unsigned, unsigned, const char *) {if(level==Level::Error)++error_records;} }')
s = s.replace('int main(){', '''int main(){
 turbo::start();reset();begin();
 const auto error_events_before=journal::error_records;
 turbo::stop(turbo::Reason::Telemetry);
 assert(journal::error_records==error_events_before+1);
 for(unsigned i=0;i<1000;i++)turbo::stop(turbo::Reason::Telemetry);
 assert(journal::error_records==error_events_before+1);
 turbo::stop(turbo::Reason::HardwarePower);
 assert(journal::error_records==error_events_before+2);
 for(unsigned i=0;i<1000;i++)turbo::stop(turbo::Reason::Power);
 assert(turbo::reason()==turbo::Reason::HardwarePower&&journal::error_records==error_events_before+2);
 turbo::finish();
''', 1)
p.write_text(s)
(root / "overlay/main/core/turbo.cpp").write_text((root / "upstream/main/core/turbo.cpp").read_text())
p = root / "tests/api_safety.py"
s = p.read_text()
anchor = "namespace ota_guard {static void armed(const esp_partition_t*){++::armed;}}"
assert s.count(anchor) == 1
s = s.replace(anchor, "namespace journal {enum class Code{Ota};enum class Level{Info,Error};void record(Code,Level,unsigned,unsigned,const char*){}}\n" + anchor)
p.write_text(s)
p = root / "scripts/test.sh"
s = p.read_text()
assert "journal_regression.py" not in s
(root / 'tests/journal_regression.py').write_text((source / 'tests/journal_regression.py').read_text())
p.write_text(s + '\npython3 tests/journal_regression.py .\n')
print("Journal: 64 events, 128 telemetry samples, RTC and hourly dual-slot CRC critical checkpoints; streaming /api/diagnostics")
