#!/usr/bin/env python3
"""Fault-inject the compiled production journal, including HTTP streaming/NVS."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile

project = Path(sys.argv[1] if len(sys.argv) > 1 else "project").resolve()
with tempfile.TemporaryDirectory(prefix="axeforge-journal-") as tmp:
    root = Path(tmp)
    # Include the actual production API declaration. Installed test copies use
    # the prepared header; direct developer runs can use its source payload.
    counters_header = project / "upstream/main/mining/operating_counters.h"
    if not counters_header.exists():
        counters_header = Path(__file__).resolve().parents[1] / "operating_counters.h"
    assert counters_header.is_file(), "Production operating_counters.h is required"
    stubs = {
        "core/state.h": f'#include "{project}/upstream/main/core/state.h"\n',
        "core/board_config.h": "#pragma once\n#define AF_NUM_ASICS 1\n",
        "core/hunter.h": "#pragma once\n#include <cstdint>\nnamespace hunter{struct WorkSnapshot{uint32_t missing=0,failed=0;};WorkSnapshot work_snapshot(int);}\n",
        "core/settings.h": "#pragma once\n#include <cstdint>\nstruct Settings{uint16_t freq_mhz=525;};namespace settings{Settings&get();}\n",
        "core/turbo.h": f'#include "{project}/upstream/main/core/turbo.h"\nnamespace turbo{{int archive_keeper_slot();const char *archive_keeper_state();}}\n',
        "mining/operating_counters.h": f'#include "{counters_header}"\n',
        "asic/bm13xx.h": "#pragma once\nnamespace asic{float frequency();bool pll_supported(float,float&);}\n",
        "net/wifi.h": "#pragma once\nnamespace wifi{bool connected();}\n",
        "stratum/pools.h": "#pragma once\n#include <cstdint>\nnamespace pools{uint32_t session_id(int);}\n",
        "esp_attr.h": "#pragma once\n#define RTC_NOINIT_ATTR\n",
        "esp_system.h": "#pragma once\n#include <cstdint>\nenum{ESP_RST_POWERON=1,ESP_RST_PANIC=4,ESP_RST_INT_WDT=5,ESP_RST_TASK_WDT=6,ESP_RST_WDT=7,ESP_RST_BROWNOUT=9};int esp_reset_reason();uint32_t esp_get_free_heap_size();uint32_t esp_get_minimum_free_heap_size();\n",
        "esp_random.h": "#pragma once\n#include <cstdint>\nuint32_t esp_random();\n",
        "esp_heap_caps.h": "#pragma once\n#include <cstddef>\n#include <cstdint>\nint heap_caps_register_failed_alloc_callback(void(*)(size_t,uint32_t,const char*));\n",
        "freertos/task.h": "#pragma once\nunsigned uxTaskGetNumberOfTasks();unsigned uxTaskGetStackHighWaterMark(void*);void vTaskDelay(unsigned);int xTaskCreate(void(*)(void*),const char*,unsigned,void*,int,void*);\n",
        "esp_app_desc.h": "#pragma once\n#include <cstdint>\nstruct esp_app_desc_t{char version[32],date[16],time[16],idf_ver[32];uint8_t app_elf_sha256[32];};const esp_app_desc_t*esp_app_get_description();\n",
    }
    for name, text in stubs.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    harness = root / "journal.cpp"
    harness.write_text(r'''
#include <cassert>
#include <cmath>
#include <cstring>
#include <iostream>
#include <limits>
#include <map>
#include <string>
#include <vector>
#include "core/journal.cpp"
MinerState g_state{};
namespace settings{Settings&get(){static Settings s;return s;}}
static int64_t clock_us=30000000;
int64_t esp_timer_get_time(){return clock_us;}
uint32_t esp_random(){return 0x12345678;}
int esp_reset_reason(){return ESP_RST_POWERON;}
uint32_t esp_get_free_heap_size(){return 100000;}
uint32_t esp_get_minimum_free_heap_size(){return 80000;}
int heap_caps_register_failed_alloc_callback(void(*)(size_t,uint32_t,const char*)){return 0;}
unsigned uxTaskGetNumberOfTasks(){return 14;}
unsigned uxTaskGetStackHighWaterMark(void*){return 1024;}
void vTaskDelay(unsigned){}
int xTaskCreate(void(*)(void*),const char*,unsigned,void*,int,void*){return pdPASS;}
const esp_app_desc_t*esp_app_get_description(){static esp_app_desc_t d{"candidate-test","Dec 01 2026","12:01:00","v5.3.2",{1}};return &d;}
namespace asic{float frequency(){return float(g_state.freq_mhz);}bool pll_supported(float f,float&a){a=f;return true;}}
namespace pools{uint32_t session_id(int i){return unsigned(i+10);}}
namespace wifi{bool connected(){return true;}}
namespace hunter{WorkSnapshot work_snapshot(int i){return {unsigned(i+3),unsigned(i+7)};}}
namespace miner{ErrorSnapshot counters{};ErrorSnapshot error_snapshot(){return counters;}}
namespace turbo {
bool active(){return true;}bool pending(){return false;}Reason reason(){return Reason::Telemetry;}uint16_t max_frequency(){return 1000;}float power_budget(){return 25.5;}
RecoverySnapshot recovery_snapshot(){return {RecoveryState::WaitTelemetry,3,120000,"power_sample_stale","telemetry"};}
int archive_error=0x1105;bool archive_persisted(){return false;}int archive_storage_error(){return archive_error;}const char*archive_storage_stage(){return "write";}
int archive_keeper_slot(){return 0;}const char*archive_keeper_state(){return "verified";}
unsigned archive_snapshot(Point *p,unsigned count){if(!count)return 0;*p=Point{800,1210,24,1634,1600,1700000000,30,200,55,60,5};return 1;}
}
static std::map<std::string,std::vector<unsigned char>> saved,pending;
static bool fail_open=false,fail_write=false,fail_commit=false,fail_send=false;
static size_t write_limit=128;
static unsigned writes=0,commits=0,chunks=0,max_chunk=0;static std::string output;
int nvs_open(const char*ns,int,nvs_handle_t*h){assert(!strcmp(ns,"af_journal")||!strcmp(ns,"af_turbo"));if(fail_open)return ESP_FAIL;*h=!strcmp(ns,"af_journal")?1:2;return ESP_OK;}
int nvs_get_blob(nvs_handle_t h,const char*k,void*p,size_t*n){if(h==2)return ESP_ERR_NVS_NOT_FOUND;auto it=saved.find(k);if(it==saved.end())return ESP_ERR_NVS_NOT_FOUND;if(p&&*n<it->second.size())return ESP_FAIL;*n=it->second.size();if(p)memcpy(p,it->second.data(),*n);return ESP_OK;}
int nvs_set_blob(nvs_handle_t,const char*k,const void*p,size_t n){++writes;if(n>write_limit)return 0x1105;if(fail_write)return ESP_FAIL;auto*b=static_cast<const unsigned char*>(p);pending[k]={b,b+n};return ESP_OK;}
int nvs_commit(nvs_handle_t){++commits;if(fail_commit)return ESP_FAIL;for(auto&p:pending)saved[p.first]=p.second;return ESP_OK;}
void nvs_close(nvs_handle_t){pending.clear();}
int nvs_get_stats(const char*,nvs_stats_t*s){s->used_entries=40;s->free_entries=100;s->total_entries=140;return ESP_OK;}
int httpd_resp_send_chunk(httpd_req_t*,const char*b,int n){++chunks;if(fail_send)return ESP_FAIL;assert(n>=0&&n<=1024);if(unsigned(n)>max_chunk)max_chunk=unsigned(n);if(b)output.append(b,size_t(n));return ESP_OK;}
int httpd_resp_set_type(httpd_req_t*,const char*){return ESP_OK;}
int httpd_resp_set_hdr(httpd_req_t*,const char*,const char*){return ESP_OK;}
static void reload(bool keep_rtc){
 journal::critical={};journal::events={};journal::last_flash_ms=0;journal::last_saved_utc=0;
 journal::storage_error=0;journal::storage_stage=0;
 if(!keep_rtc)memset(journal::rtc_checkpoint,0,sizeof(journal::rtc_checkpoint));
 journal::load();
}
int main(){
 using namespace journal_data;
 Ring<int,8> ring;int value=0;
 for(unsigned i=0;i<100000;++i)ring.push(int(i));
 assert(ring.count==8&&!ring.at(1,value)&&ring.at(99999,value)&&value==99999);
 ring={};ring.next=UINT32_MAX-3;for(unsigned i=0;i<16;++i)ring.push(int(i));
 assert(ring.count==8&&ring.at(ring.next-1,value)&&value==15&&!ring.at(ring.next-9,value));
 Checkpoint valid_checkpoint;seal(valid_checkpoint);assert(valid(valid_checkpoint));
 auto *raw=reinterpret_cast<unsigned char*>(&valid_checkpoint);
 for(size_t i=0;i<sizeof(valid_checkpoint);++i){raw[i]^=1;assert(!valid(valid_checkpoint));raw[i]^=1;}
 assert(sizeof(Checkpoint)==1120&&sizeof(CompactCritical)==128);
 // The real NVS surface rejects the old physical footprint while accepting
 // the new record; no capacity predicate or successful dummy write bypasses it.
 assert(nvs_set_blob(1,"critical_a",&valid_checkpoint,sizeof(valid_checkpoint))==0x1105);
 assert(saved.empty()&&pending.empty());writes=0;
 g_state.status=SysStatus::Mining;g_state.time_synced=true;g_state.tuner.phase=TunerPhase::Measuring;g_state.tuner.trial_freq=838;
 g_state.freq_mhz=838;g_state.core_mv=1230;g_state.pin=25.3f;g_state.vin=5.1f;g_state.vout=1.23f;
 g_state.iin=4.96f;g_state.iout=19;g_state.chip_temp_max=56;g_state.vr_temp=63;
 g_state.hashrate_ghs=1675.123f;g_state.error_pct=.12345f;
 g_state.telemetry_ms=30000;g_state.hash_counter_ms=29000;g_state.power_sample_ms=28000;
 miner::counters.mode_generation=7;miner::counters.sample_generation=6;
 miner::counters.changed_ms=29000;miner::counters.sample_ms=28000;
 miner::counters.error_pct=4.5999f;miner::counters.actual_mhz=687.5f;
 miner::counters.core_mv=1150;miner::counters.valid=true;miner::counters.point_known=true;
 journal::start();
 const auto storage_edge=journal::events.next;
 for(unsigned i=0;i<1000;++i)journal::observe_storage();
 assert(journal::events.next==storage_edge);
 turbo::archive_error=0;journal::observe_storage();assert(journal::events.next==storage_edge+1);
 turbo::archive_error=0x1105;journal::observe_storage();assert(journal::events.next==storage_edge+2);
 assert(journal::critical.events[journal::critical.count-1].code==unsigned(journal::Code::Storage));
 journal::record(journal::Code::Transition,journal::Level::Error,3,8,"telemetry");
 const auto &fault=journal::critical.events[journal::critical.count-1];
 assert(fault.sample.actual_mhz==838&&fault.sample.requested_mhz==838&&fault.sample.watts==25.3f);
 assert(fault.sample.recovery_attempt==3&&fault.sample.archive_error==0x1105);
 const Event original_fault=fault;
 auto compact_fault=compact(fault,7,1700000000);assert(valid(compact_fault));
 auto *compact_bytes=reinterpret_cast<unsigned char*>(&compact_fault);
 for(size_t i=0;i<sizeof(compact_fault);++i){compact_bytes[i]^=1;assert(!valid(compact_fault));compact_bytes[i]^=1;}
 auto expanded=expand(compact_fault);
 assert(expanded.id==fault.id&&!strcmp(expanded.reason,"telemetry")&&expanded.sample.flags&128);
 assert(!strcmp(expanded.sample.telemetry_fault,"power_sample_stale")&&!strcmp(expanded.sample.archive_stage,"write"));
 auto no_points=fault;strcpy(no_points.sample.archive_stage,"no_compatible_points");
 const auto no_points_disk=compact(no_points,8,0);
 assert(no_points_disk.archive_stage==10&&valid(no_points_disk));
 assert(!strcmp(expand(no_points_disk).sample.archive_stage,"no_compatible_points"));
 const char *counter_details[]={"counter_mode_transition","error_counter_missing","error_counter_previous_point","error_counter_stale","error_counter_identity"};
 for(unsigned i=0;i<5;i++){
  auto counter_fault=fault;strcpy(counter_fault.sample.telemetry_fault,counter_details[i]);
  const auto counter_disk=compact(counter_fault,10+i,0);
  assert(counter_disk.telemetry_detail==28+i&&valid(counter_disk));
  assert(!strcmp(expand(counter_disk).sample.telemetry_fault,counter_details[i]));
 }
 assert(std::fabs(expanded.sample.ghs-fault.sample.ghs)<=.051f&&std::fabs(expanded.sample.errors-fault.sample.errors)<=.0051f);
 assert(std::fabs(expanded.sample.vin-fault.sample.vin)<=.00051f&&expanded.sample.hash_age==1000);
 auto incomplete=fault;incomplete.sample.watts=std::numeric_limits<float>::quiet_NaN();
 incomplete.sample.telemetry_age=UINT32_MAX;incomplete.sample.hash_age=70000;
 auto incomplete_roundtrip=expand(compact(incomplete,9,0));
 assert(!std::isfinite(incomplete_roundtrip.sample.watts)&&incomplete_roundtrip.sample.telemetry_age==UINT32_MAX&&incomplete_roundtrip.sample.hash_age==65534);
 g_state.freq_mhz=525;g_state.tuner.trial_freq=525;g_state.pin=14;
 journal::persist_if_due();assert(writes==1&&saved.size()==1&&journal::storage_error==0);
 journal::record(journal::Code::Sensors,journal::Level::Error,6,0,"sensor_loss");
 journal::persist_if_due();assert(writes==1); // hourly write budget
 clock_us+=3600000000LL;fail_commit=true;journal::persist_if_due();
 assert(writes==2&&saved.size()==1&&journal::storage_stage==5);
 fail_commit=false;journal::persist_if_due();assert(writes==2); // failure backoff
 clock_us+=3600000000LL;journal::persist_if_due();assert(writes==3&&saved.size()==2);
 // Physical power loss discards RTC and an interrupted/corrupt newest slot.
 assert(saved.at("critical2_a").size()==128&&saved.at("critical2_b").size()==128);
 saved["critical2_b"][30]^=1;reload(false);
 assert(journal::active_slot==0&&journal_data::valid(journal::critical)&&journal::flash_format==2);
 assert(journal::critical.events[journal::critical.count-1].sample.actual_mhz==838);
 assert(journal::critical.events[journal::critical.count-1].sample.flags&128);
 httpd_req_t compact_request{};assert(journal::download(&compact_request)==ESP_OK);
 const std::string compact_export=output;output.clear();
 // A backwards UTC correction or unsynchronized early reboot must not turn
 // the flash budget into one write per reboot.
 const unsigned prior_writes=writes;const auto saved_clock=clock_us;
 journal::last_flash_ms=0;journal::last_saved_utc=journal::utc_now()+3600;
 journal::record(journal::Code::Sensors,journal::Level::Error,6,0,"clock_rollback");
 journal::persist_if_due();assert(writes==prior_writes);
 journal::last_saved_utc=0;g_state.time_synced=false;clock_us=30000000;
 journal::persist_if_due();assert(writes==prior_writes);
 g_state.time_synced=true;clock_us=saved_clock;
 // RTC retains a pre-fault event across an immediate software/watchdog reset.
 journal::record(journal::Code::Emergency,journal::Level::Fatal,2,5,"vin_drop");
 auto rtc_generation=journal::critical.generation;auto rtc_count=journal::critical.count;
 reload(true);assert(journal::critical.generation==rtc_generation&&journal::critical.count==rtc_count);
 // A valid 1120-byte legacy blob is accepted read-only and migrated into a
 // separate compact key. Neither user namespaces nor the old key is erased.
 saved.clear();pending.clear();Checkpoint legacy{};legacy.generation=20;legacy.count=1;
 legacy.events[0]=original_fault;legacy.saved_utc=0;seal(legacy);
 const auto*legacy_bytes=reinterpret_cast<const unsigned char*>(&legacy);
 saved["critical_a"]={legacy_bytes,legacy_bytes+sizeof(legacy)};
 const auto legacy_backup=saved.at("critical_a");reload(false);
 assert(journal::flash_format==1&&journal::have_flash&&journal::saved_generation==0);
 assert(journal::critical.events[0].sample.actual_mhz==838&&!(journal::critical.events[0].sample.flags&128));
 journal::persist_if_due();assert(journal::flash_format==2&&saved.at("critical2_a").size()==128&&saved.at("critical_a")==legacy_backup);
 // A corrupt new format can fall back to the untouched legacy checkpoint.
 saved["critical2_a"][20]^=1;reload(false);
 assert(journal::flash_format==1&&journal::critical.generation==20);
 // Restore a verified compact copy, keep a four-event full RTC checkpoint at
 // the same generation, and verify reset prefers the complete RTC data.
 journal::last_saved_utc=0;journal::last_flash_ms=0;
 journal::persist_if_due();assert(journal::flash_format==2);
 for(unsigned i=0;i<3;++i)journal::record(journal::Code::Emergency,journal::Level::Error,2,5,"sensor_loss");
 journal::last_flash_ms=0;journal::last_saved_utc=0;journal::persist_if_due();
 assert(journal::critical.count==4);rtc_generation=journal::critical.generation;
 reload(true);assert(journal::critical.generation==rtc_generation&&journal::critical.count==4);
 // Full-capacity export, including NaN/Inf, has valid JSON and bounded chunks.
 for(unsigned i=0;i<4096;++i){g_state.pin=i%2?std::numeric_limits<float>::quiet_NaN():std::numeric_limits<float>::infinity();journal::record(journal::Code::Transition,journal::Level::Info,i,i+1,"search");}
 for(unsigned i=0;i<4096;++i)journal::telemetry.push(journal::sample());
 miner::counters.mode_generation=9;miner::counters.sample_generation=9;
 miner::counters.changed_ms=uint32_t(clock_us/1000)-2000;
 miner::counters.sample_ms=uint32_t(clock_us/1000)-1000;
 miner::counters.error_pct=std::numeric_limits<float>::quiet_NaN();
 httpd_req_t request{};assert(journal::download(&request)==ESP_OK&&max_chunk==1024);
 assert(output.find("\"watts\":null")!=std::string::npos&&output.find("SSID")==std::string::npos);
 const std::string full_export=output;output.clear();
 miner::counters.sample_ms=0;miner::counters.valid=false;miner::counters.transitioning=true;miner::counters.point_known=false;
 miner::counters.error_pct=1.5f;miner::counters.actual_mhz=std::numeric_limits<float>::infinity();
 assert(journal::download(&request)==ESP_OK);
 std::cout<<"{\"compactExport\":"<<compact_export<<",\"fullExport\":"<<full_export<<",\"missingCountersExport\":"<<output<<"}";
 output.clear();chunks=0;fail_send=true;assert(journal::download(&request)==ESP_FAIL&&chunks==1);
 return 0;
}
''')
    executable = root / "journal-test"
    command = [
        "g++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-g",
        "-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-fno-omit-frame-pointer",
        f"-I{root}", f"-I{project / 'tests/stubs'}", f"-I{project / 'upstream/main'}",
        str(harness), "-o", str(executable),
    ]
    if os.environ.get("AXEFORGE_JOURNAL_STATIC") == "1":
        (project / "reports").mkdir(parents=True, exist_ok=True)
        analysis = subprocess.run(["clang-tidy", str(project / "upstream/main/core/journal.cpp"),
                                   "-checks=clang-analyzer-*,bugprone-*", "-warnings-as-errors=clang-analyzer-*",
                                   "--", "-std=c++17", f"-I{root}", f"-I{project / 'tests/stubs'}",
                                   f"-I{project / 'upstream/main'}"],
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        (project / "reports/clang-tidy-journal.txt").write_text(analysis.stdout)
        print(analysis.stdout)
        analysis.check_returncode()
        sys.exit(0)
    subprocess.run(command, check=True)
    result = subprocess.run([str(executable)], capture_output=True, text=True)
    if result.returncode:
        sys.stderr.write(result.stderr)
        result.check_returncode()
    exports = json.loads(result.stdout)
    compact_document = exports["compactExport"]
    compact_sample = compact_document["crash"]["criticalEvents"][-1]["telemetry"]
    assert compact_sample["sampleFormat"] == "flash-compact-v2"
    assert compact_sample["heap"] is None and compact_sample["fanRpm"] is None
    assert compact_sample["telemetryFault"] == "power_sample_stale"
    assert compact_sample["archiveStage"] == "write"
    raw_counters = compact_document["system"]["asicCounters"]
    assert raw_counters["pointGeneration"] == 7 and raw_counters["sampleGeneration"] == 6
    assert raw_counters["sampleValid"] is True  # raw validity must not hide a prior-point sample
    assert abs(raw_counters["errorPct"] - 4.5999) < 0.0001
    assert compact_sample["actualMHz"] == 838
    assert abs(compact_sample["watts"] - 25.3) < 0.001
    document = exports["fullExport"]
    assert len(document["events"]) == 64
    assert len(document["telemetry"]) == 128
    assert document["system"]["firmwareVersion"] == "candidate-test"
    assert "current system snapshot" in document["manifest"]["asicCountersScope"]
    assert document["manifest"]["recoveryStates"][5] == "hold"
    assert document["manifest"]["recoveryStates"][9] == "recovery"
    assert document["manifest"]["tunerPhases"][4] == "locked"
    counters = document["system"]["asicCounters"]
    assert counters["pointGeneration"] == counters["sampleGeneration"] == 9
    assert counters["sampleAgeMs"] == 1000 and counters["sampleValid"] is True
    assert counters["pointChangedMs"] + 1000 == counters["sampleMs"]
    assert counters["actualMHz"] == 687.5 and counters["coreMv"] == 1150
    assert counters["errorPct"] is None  # NaN must still be valid JSON
    missing_counters = exports["missingCountersExport"]["system"]["asicCounters"]
    assert missing_counters["sampleMs"] == 0 and missing_counters["sampleAgeMs"] is None
    assert missing_counters["sampleValid"] is False and missing_counters["transitioning"] is True
    assert missing_counters["pointKnown"] is False and missing_counters["errorPct"] is None
    assert missing_counters["actualMHz"] is None
    assert all("asicCounters" not in event["telemetry"] for event in document["events"])
    assert document["fastsearch"]["confirmedPoints"][0]["frequency"] == 800
    assert document["nvs"]["archiveError"] == 0x1105
    assert document["nvs"]["archiveKeeperSlot"] == 0
    assert document["nvs"]["archiveKeeperState"] == "verified"
    assert document["manifest"]["flashJournal"]["recordBytes"] == 128
    assert document["manifest"]["flashJournal"]["criticalCapacity"] == 1
    assert document["nvs"]["journalFlashFormat"] == "compact-v2"
    assert document["nvs"]["journalHasValidCopy"] is True
    blob_sizes = {group["namespace"]: {entry["key"]: entry for entry in group["keys"]}
                  for group in document["nvs"]["knownBlobs"]}
    assert set(blob_sizes) == {"af_turbo", "af_journal"}
    assert blob_sizes["af_journal"]["critical_a"]["bytes"] == 1120
    assert blob_sizes["af_journal"]["critical2_a"]["bytes"] == 128
    assert blob_sizes["af_turbo"]["map_v5a"]["present"] is False
    assert document["network"]["pools"][0]["missingReplies"] == 3
    assert document["network"]["pools"][0]["failedSubmissions"] == 7
    assert any(e["telemetry"]["actualMHz"] == 838 for e in document["crash"]["criticalEvents"])
    assert all(e["telemetry"]["watts"] is None for e in document["events"])
    print(f"Journal actual-production ASan/UBSan: 1120-byte legacy rejected/128-byte compact fits, quantization/missing/CRC, legacy migration without erase, dual-slot commit/power-loss/corruption fallback, four full RTC events, ring rollover, 4096 events/samples, reboot/UTC flash budget, valid NaN/Inf JSON, bounded streaming/disconnect PASS ({len(result.stdout)} export bytes)")
