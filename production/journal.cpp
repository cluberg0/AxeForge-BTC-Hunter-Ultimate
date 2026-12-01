#include "core/journal.h"
#include "core/journal_data.h"
#include "core/state.h"
#include "core/settings.h"
#include "core/hunter.h"
#include "core/turbo.h"
#include "asic/bm13xx.h"
#include "stratum/pools.h"
#include "net/wifi.h"
#include "esp_app_desc.h"
#include "esp_attr.h"
#include "esp_system.h"
#include "esp_random.h"
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "nvs.h"
#include <atomic>
#include <cstdarg>
#include <cstdio>
#include <cstring>
#include <ctime>

namespace journal {
namespace {
using namespace journal_data;
constexpr uint32_t FlashIntervalMs = 3600000;
Ring<Event, 64> events;
Ring<Sample, 128> telemetry;
Checkpoint critical;
// No C++ initializer: retained bytes must survive software/watchdog/panic resets.
alignas(Checkpoint) RTC_NOINIT_ATTR uint8_t rtc_checkpoint[sizeof(Checkpoint)];
portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;
std::atomic<unsigned> allocation_failures{0};
std::atomic<int> storage_error{0}, storage_stage{0};
std::atomic<bool> ready{false};
uint32_t boot_id = 0, event_sequence = 0, saved_generation = 0, last_flash_ms = 0, last_saved_utc = 0;
int active_slot = -1;
bool have_flash = false;

uint32_t now_ms() { return uint32_t(esp_timer_get_time() / 1000); }
uint32_t utc_now() {
    const auto t = time(nullptr);
    return g_state.time_synced && t >= 1577836800 && t < 4102444800LL ? uint32_t(t) : 0;
}
uint32_t age(uint32_t now, uint32_t stamp) { return stamp ? now - stamp : UINT32_MAX; }
void token(char *out, size_t capacity, const char *in) {
    size_t i = 0;
    for (; in && in[i] && i + 1 < capacity; ++i) {
        const char c = in[i]; out[i] = (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_' || c == '-' ? c : '_';
    }
    out[i] = 0;
}
Sample sample() {
    Sample s{}; s.uptime_ms = now_ms(); s.utc = utc_now();
    s.telemetry_age = age(s.uptime_ms, g_state.telemetry_ms.load());
    s.hash_age = age(s.uptime_ms, g_state.hash_counter_ms.load());
    s.power_age = age(s.uptime_ms, g_state.power_sample_ms.load());
    s.heap = esp_get_free_heap_size(); s.min_heap = esp_get_minimum_free_heap_size();
    s.alloc_failures = allocation_failures.load();
    s.requested_mhz = turbo::active() && g_state.tuner.trial_freq ? g_state.tuner.trial_freq : settings::get().freq_mhz;
    float actual = 0; asic::pll_supported(asic::frequency(), actual); s.actual_mhz = actual;
    s.core_mv = g_state.core_mv; s.ghs = g_state.hashrate_ghs; s.errors = g_state.error_pct;
    s.asic_c = g_state.chip_temp_max; s.vrm_c = g_state.vr_temp; s.watts = g_state.pin;
    s.vin = g_state.vin; s.vout = g_state.vout; s.iin = g_state.iin; s.iout = g_state.iout;
    s.fan_rpm = g_state.fan_rpm[0]; s.task_count = uint16_t(uxTaskGetNumberOfTasks());
    s.flags = uint8_t((g_state.time_synced ? 1 : 0) | (g_state.temp_ok ? 2 : 0) |
        (g_state.vr_temp_ok ? 4 : 0) | (g_state.pool_connected ? 8 : 0));
    const auto recovery = turbo::recovery_snapshot();
    s.recovery_state = uint8_t(recovery.state); s.recovery_attempt = recovery.attempts; s.retry_ms = recovery.retry_ms;
    s.archive_error = turbo::archive_storage_error(); s.archive_persisted = turbo::archive_persisted();
    token(s.telemetry_fault, sizeof(s.telemetry_fault), recovery.telemetry_fault);
    token(s.last_fault, sizeof(s.last_fault), recovery.last_fault);
    token(s.archive_stage, sizeof(s.archive_stage), turbo::archive_storage_stage());
    s.phase = uint8_t(g_state.tuner.phase); return s;
}
void allocation_failed(size_t, uint32_t, const char *) { ++allocation_failures; }
const char *level_text(unsigned v) { static const char *const a[] = {"INFO", "WARN", "ERROR", "FATAL"}; return v < 4 ? a[v] : "ERROR"; }
const char *code_text(unsigned v) {
    static const char *const a[] = {"boot", "transition", "pll", "network", "sensors", "emergency", "ota", "heap", "nvs"};
    return v < 9 ? a[v] : "unknown";
}
const char *stage_text(int v) { static const char *const a[] = {"ok", "open", "read", "integrity", "write", "commit", "task"}; return v >= 0 && v < 7 ? a[v] : "unknown"; }

// One bounded buffer, independent of total diagnostic size. No cJSON tree or
// concatenated log allocation. A disconnected client stops the export promptly.
class Stream {
    httpd_req_t *req; char bytes[1024]{}; size_t used = 0;
    esp_err_t status = ESP_OK;
public:
    explicit Stream(httpd_req_t *r) : req(r) {}
    bool ok() const { return status == ESP_OK; }
    void flush() { if (used && ok()) status = httpd_resp_send_chunk(req, bytes, used); used = 0; }
    void text(const char *s) {
        while (*s && ok()) { if (used == sizeof(bytes)) flush(); if (ok()) bytes[used++] = *s++; }
    }
    void format(const char *fmt, ...) {
        char part[256]; va_list args; va_start(args, fmt); int n = vsnprintf(part, sizeof(part), fmt, args); va_end(args);
        if (n < 0 || size_t(n) >= sizeof(part)) { status = ESP_FAIL; return; }
        text(part);
    }
    void number(const char *key, float value) {
        if (finite(value)) format(",\"%s\":%.4f", key, double(value)); else format(",\"%s\":null", key);
    }
    esp_err_t finish() { flush(); return ok() ? httpd_resp_send_chunk(req, nullptr, 0) : status; }
};
void write_sample(Stream &o, const Sample &s) {
    o.format("{\"uptimeMs\":%lu,\"utc\":", (unsigned long)s.uptime_ms);
    if (s.utc) o.format("%lu", (unsigned long)s.utc); else o.text("null");
    o.format(",\"telemetryAgeMs\":%lu,\"hashCounterAgeMs\":%lu,\"powerAgeMs\":%lu", (unsigned long)s.telemetry_age, (unsigned long)s.hash_age, (unsigned long)s.power_age);
    o.format(",\"heap\":%lu,\"minimumHeap\":%lu,\"allocationFailures\":%lu", (unsigned long)s.heap, (unsigned long)s.min_heap, (unsigned long)s.alloc_failures);
    o.format(",\"taskCount\":%u,\"journalStackMinimum\":%u,\"fanRpm\":%u,\"flags\":%u,\"phase\":%u", s.task_count, s.journal_stack_min, s.fan_rpm, s.flags, s.phase);
    o.format(",\"recoveryState\":%u,\"recoveryAttempt\":%lu,\"retryMs\":%lu,\"archivePersisted\":%s,\"archiveError\":%ld", s.recovery_state, (unsigned long)s.recovery_attempt, (unsigned long)s.retry_ms, s.archive_persisted ? "true" : "false", (long)s.archive_error);
    o.format(",\"telemetryFault\":\"%s\",\"lastFault\":\"%s\",\"archiveStage\":\"%s\"", s.telemetry_fault, s.last_fault, s.archive_stage);
    o.number("requestedMHz", s.requested_mhz); o.number("actualMHz", s.actual_mhz); o.number("coreMv", s.core_mv);
    o.number("hashrateGHs", s.ghs); o.number("hardwareErrorPct", s.errors); o.number("asicC", s.asic_c); o.number("vrmC", s.vrm_c);
    o.number("watts", s.watts); o.number("vin", s.vin); o.number("vout", s.vout); o.number("iin", s.iin); o.number("iout", s.iout); o.text("}");
}
void write_event(Stream &o, const Event &e) {
    o.format("{\"id\":\"%08lx-%08lx\",\"bootId\":%lu,\"level\":\"%s\",\"module\":\"firmware\",\"code\":\"%s\"", (unsigned long)(e.id >> 32), (unsigned long)uint32_t(e.id), (unsigned long)e.boot_id, level_text(e.level), code_text(e.code));
    o.format(",\"previousState\":%u,\"newState\":%u,\"reason\":\"%s\",\"telemetry\":", e.before, e.after, e.reason);
    write_sample(o, e.sample); o.text("}");
}
void load() {
    Checkpoint best{}; bool found = false;
    nvs_handle_t h; esp_err_t err = nvs_open("af_journal", NVS_READONLY, &h);
    if (err == ESP_OK) {
        for (int slot = 0; slot < 2; ++slot) {
            Checkpoint c{}; size_t n = sizeof(c); err = nvs_get_blob(h, slot ? "critical_b" : "critical_a", &c, &n);
            if (err == ESP_OK && n == sizeof(c) && valid(c)) {
                if (!found || newer(c.generation, best.generation)) { best = c; found = true; active_slot = slot; }
            } else if (err != ESP_ERR_NVS_NOT_FOUND) { storage_error = err == ESP_OK ? ESP_FAIL : err; storage_stage = err == ESP_OK ? 3 : 2; }
        }
        nvs_close(h);
    } else if (err != ESP_ERR_NVS_NOT_FOUND) { storage_error = err; storage_stage = 1; }
    have_flash = found;
    if (found) { critical = best; saved_generation = best.generation; last_saved_utc = best.saved_utc; }
    Checkpoint rtc{}; memcpy(&rtc, rtc_checkpoint, sizeof(rtc));
    if (valid(rtc) && (!found || newer(rtc.generation, critical.generation))) critical = rtc;
    for (unsigned i = 0; i < critical.count; ++i) events.push(critical.events[i]);
}
void persist_if_due() {
    const uint32_t now = now_ms(), utc = utc_now();
    // Retry failures no faster than hourly, including dirty events from earlier
    // boots when UTC is known. Before NTP, a previous flash copy delays writes.
    if (now < 30000 || (last_flash_ms && now - last_flash_ms < FlashIntervalMs)) return;
    if (!last_flash_ms && have_flash && ((utc && last_saved_utc && (utc < last_saved_utc || utc - last_saved_utc < 3600)) || ((!utc || !last_saved_utc) && now < FlashIntervalMs))) return;
    Checkpoint copy{};
    portENTER_CRITICAL(&mux); copy = critical; portEXIT_CRITICAL(&mux);
    if (copy.generation == saved_generation) return;
    last_flash_ms = now; copy.saved_utc = utc; seal(copy);
    nvs_handle_t h; esp_err_t err = nvs_open("af_journal", NVS_READWRITE, &h); int stage = 1;
    if (err == ESP_OK) {
        stage = 4; err = nvs_set_blob(h, active_slot == 0 ? "critical_b" : "critical_a", &copy, sizeof(copy));
        if (err == ESP_OK) { stage = 5; err = nvs_commit(h); }
        nvs_close(h);
    }
    storage_error = err; storage_stage = err == ESP_OK ? 0 : stage;
    if (err == ESP_OK) { active_slot = active_slot == 0 ? 1 : 0; saved_generation = copy.generation; last_saved_utc = utc; have_flash = true; }
}
void observe_storage() {
    static int archive_previous = 0, journal_previous = 0;
    const int archive_error = turbo::archive_storage_error(), journal_error = storage_error.load();
    if (archive_error != archive_previous) {
        record(Code::Storage, archive_error ? Level::Error : Level::Info, unsigned(archive_previous), unsigned(archive_error), archive_error ? "archive_storage_failed" : "archive_storage_recovered");
        archive_previous = archive_error;
    }
    if (journal_error != journal_previous) {
        record(Code::Storage, journal_error ? Level::Error : Level::Info, unsigned(journal_previous), unsigned(journal_error), journal_error ? "journal_storage_failed" : "journal_storage_recovered");
        journal_previous = journal_error;
    }
}
void worker(void *) {
    unsigned old_status = ~0u, old_phase = ~0u, old_flags = ~0u, old_alloc = 0;
    uint32_t old_sessions[AF_POOLS]{}; bool old_connected[AF_POOLS]{}, old_wifi = false;
    float old_frequency = -1;
    uint32_t last_sample = 0;
    while (true) {
        vTaskDelay(pdMS_TO_TICKS(1000));
        observe_storage();
        const Sample s = sample();
        const auto status = unsigned(g_state.status), phase = unsigned(g_state.tuner.phase);
        if (old_status != status) record(Code::Transition, status == unsigned(SysStatus::Fault) || status == unsigned(SysStatus::Overheat) ? Level::Error : Level::Info, old_status, status, "system_status");
        if (old_phase != phase) record(Code::Transition, Level::Info, old_phase, phase, "tuner_phase");
        if (old_frequency != s.actual_mhz && finite(s.actual_mhz) && s.actual_mhz >= 0 && s.actual_mhz <= 65535) record(Code::Pll, Level::Info, unsigned(old_frequency > 0 ? old_frequency : 0), unsigned(s.actual_mhz), "applied_pll");
        if ((old_flags & 8) != (s.flags & 8)) record(Code::Network, s.flags & 8 ? Level::Info : Level::Warn, old_flags & 8, s.flags & 8, "pool_connection");
        if ((old_flags & 6) != (s.flags & 6)) record(Code::Sensors, (s.flags & 6) == 6 ? Level::Info : Level::Error, old_flags & 6, s.flags & 6, "sensor_validity");
        if ((old_flags & 1) != (s.flags & 1)) record(Code::Network, s.flags & 1 ? Level::Info : Level::Warn, old_flags & 1, s.flags & 1, "utc_synchronization");
        if (s.alloc_failures != old_alloc) record(Code::Heap, Level::Error, old_alloc, s.alloc_failures, "allocation_failed");
        const bool current_wifi = wifi::connected();
        if (current_wifi != old_wifi) record(Code::Network, current_wifi ? Level::Info : Level::Warn, old_wifi, current_wifi, "wifi_connection");
        old_wifi = current_wifi;
        for (unsigned i = 0; i < AF_POOLS; ++i) {
            const auto session = pools::session_id(int(i)); const bool connected = g_state.pools[i].connected;
            if (old_sessions[i] != session || old_connected[i] != connected) {
                char reason[40]; snprintf(reason, sizeof(reason), "pool_%u_session_%lu", i, (unsigned long)session);
                record(Code::Network, connected ? Level::Info : Level::Warn, old_connected[i], connected, reason);
            }
            old_sessions[i] = session; old_connected[i] = connected;
        }
        old_status = status; old_phase = phase; old_flags = s.flags; old_frequency = s.actual_mhz; old_alloc = s.alloc_failures;
        if (!last_sample || s.uptime_ms - last_sample >= 30000) {
            Sample t = s; t.journal_stack_min = uint16_t(uxTaskGetStackHighWaterMark(nullptr));
            portENTER_CRITICAL(&mux); telemetry.push(t); portEXIT_CRITICAL(&mux); last_sample = s.uptime_ms;
        }
        persist_if_due();
    }
}
}
void record(Code code, Level level, unsigned before, unsigned after, const char *reason) {
    if (!ready.load()) return;
    Event e{}; e.boot_id = boot_id; e.sample = sample(); e.before = uint16_t(before); e.after = uint16_t(after); e.level = uint8_t(level); e.code = uint8_t(code);
    // A fixed token alphabet makes even a mistakenly supplied string safe JSON;
    // callers must still use internal codes so credentials never enter the ring.
    token(e.reason, sizeof(e.reason), reason);
    portENTER_CRITICAL(&mux);
    e.id = (uint64_t(boot_id) << 32) | ++event_sequence; events.push(e);
    if (level >= Level::Error || (code == Code::Ota && after == 2)) {
        if (critical.count == 4) { for (unsigned i = 1; i < 4; ++i) critical.events[i - 1] = critical.events[i]; } else ++critical.count;
        critical.events[critical.count - 1] = e; ++critical.generation; seal(critical);
        memcpy(rtc_checkpoint, &critical, sizeof(critical));
    }
    portEXIT_CRITICAL(&mux);
}
void start() {
    if (ready.load()) return;
    boot_id = esp_random(); load(); ready = true;
    heap_caps_register_failed_alloc_callback(allocation_failed);
    const auto reset = esp_reset_reason();
    const bool abnormal = reset == ESP_RST_PANIC || reset == ESP_RST_INT_WDT || reset == ESP_RST_TASK_WDT || reset == ESP_RST_WDT || reset == ESP_RST_BROWNOUT;
    record(Code::Boot, abnormal ? Level::Error : Level::Info, 0, unsigned(reset), "esp_reset_reason");
    observe_storage();
    if (xTaskCreate(worker, "event_journal", 6144, nullptr, 1, nullptr) != pdPASS) { storage_error = ESP_FAIL; storage_stage = 6; }
}
esp_err_t download(httpd_req_t *req) {
    httpd_resp_set_type(req, "application/json; charset=utf-8");
    httpd_resp_set_hdr(req, "Content-Disposition", "attachment; filename=\"bitaxe-diagnostics.json\"");
    httpd_resp_set_hdr(req, "Cache-Control", "no-store");
    Stream o(req); uint32_t first_event, end_event, first_sample, end_sample;
    portENTER_CRITICAL(&mux);
    end_event = events.next; first_event = end_event - uint32_t(events.count);
    end_sample = telemetry.next; first_sample = end_sample - uint32_t(telemetry.count);
    portEXIT_CRITICAL(&mux);
    o.text("{\"manifest\":{\"schema\":1,\"format\":\"bounded-json\",\"redacted\":true,\"eventCapacity\":64,\"telemetryCapacity\":128,\"criticalCapacity\":4,\"flashIntervalSeconds\":3600,\"samplingSeconds\":30,\"concurrentOverwritePossible\":true},\"events\":[");
    bool comma = false;
    for (uint32_t i = first_event; i != end_event && o.ok(); ++i) {
        Event e{}; portENTER_CRITICAL(&mux); bool found = events.at(i, e); portEXIT_CRITICAL(&mux);
        if (found) { if (comma) o.text(","); write_event(o, e); comma = true; }
    }
    o.text("],\"telemetry\":["); comma = false;
    for (uint32_t i = first_sample; i != end_sample && o.ok(); ++i) {
        Sample s{}; portENTER_CRITICAL(&mux); bool found = telemetry.at(i, s); portEXIT_CRITICAL(&mux);
        if (found) { if (comma) o.text(","); write_sample(o, s); comma = true; }
    }
    o.text("],\"system\":{\"bootId\":"); o.format("%lu,\"resetReason\":%u,\"status\":%u,", (unsigned long)boot_id, unsigned(esp_reset_reason()), unsigned(g_state.status));
    const auto *app = esp_app_get_description();
    o.format("\"firmwareVersion\":\"%s\",\"buildDate\":\"%s\",\"buildTime\":\"%s\",\"idfVersion\":\"%s\",\"elfSha256\":\"", app->version, app->date, app->time, app->idf_ver);
    for (unsigned i = 0; i < 32; ++i) o.format("%02x", unsigned(app->app_elf_sha256[i]));
    o.text("\",\"sample\":"); write_sample(o, sample()); o.text("},\"fastsearch\":{");
    o.format("\"active\":%s,\"pending\":%s,\"reasonCode\":%u,\"maximumMHz\":%u", turbo::active() ? "true" : "false", turbo::pending() ? "true" : "false", unsigned(turbo::reason()), turbo::max_frequency());
    o.number("effectivePowerW", turbo::power_budget());
    o.text(",\"confirmedPoints\":["); turbo::Point points[4]{}; const auto count = turbo::archive_snapshot(points, 4);
    for (unsigned i = 0; i < count; ++i) {
        const auto &p = points[i]; if (i) o.text(",");
        o.format("{\"frequency\":%u,\"millivolts\":%u,\"utc\":%lu", p.mhz, p.mv, (unsigned long)p.time);
        o.number("asicGHs", p.ghs); o.number("acceptedGHs", p.useful_ghs); o.number("watts", p.watts);
        o.number("maxAsicC", p.max_asic); o.number("maxVrmC", p.max_vr); o.number("minVin", p.min_vin); o.text("}");
    }
    o.text("]");
    o.text("},\"nvs\":{");
    nvs_stats_t stats{}; const auto capacity_err = nvs_get_stats(nullptr, &stats);
    o.format("\"journalError\":%d,\"journalStage\":\"%s\",\"capacityError\":%d", storage_error.load(), stage_text(storage_stage.load()), capacity_err);
    o.format(",\"archivePersisted\":%s,\"archiveError\":%d,\"archiveStage\":\"%s\"", turbo::archive_persisted() ? "true" : "false", turbo::archive_storage_error(), turbo::archive_storage_stage());
    if (capacity_err == ESP_OK) o.format(",\"usedEntries\":%lu,\"freeEntries\":%lu", (unsigned long)stats.used_entries, (unsigned long)stats.free_entries);
    o.text("},\"network\":{\"pools\":[");
    for (unsigned i = 0; i < AF_POOLS; ++i) {
        const auto &p = g_state.pools[i];
        const auto ledger = hunter::work_snapshot(int(i));
        o.format("%s{\"index\":%u,\"enabled\":%s,\"connected\":%s,\"workPercent\":%u,\"jobs\":%lu,\"accepted\":%lu,\"rejected\":%lu", i ? "," : "", i, p.enabled ? "true" : "false", p.connected ? "true" : "false", unsigned(p.work_pct), (unsigned long)p.jobs, (unsigned long)p.accepted, (unsigned long)p.rejected);
        o.format(",\"missingReplies\":%lu,\"failedSubmissions\":%lu}", (unsigned long)ledger.missing, (unsigned long)ledger.failed);
    }
    Checkpoint c{}; portENTER_CRITICAL(&mux); c = critical; portEXIT_CRITICAL(&mux);
    o.text("]},\"crash\":{\"criticalEvents\":[");
    for (unsigned i = 0; i < c.count && o.ok(); ++i) { if (i) o.text(","); write_event(o, c.events[i]); }
    o.text("]}}"); return o.finish();
}
}
