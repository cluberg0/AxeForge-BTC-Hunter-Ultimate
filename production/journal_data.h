#pragma once
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <type_traits>

namespace journal_data {
struct Sample {
    uint32_t uptime_ms = 0, utc = 0, telemetry_age = UINT32_MAX;
    uint32_t hash_age = UINT32_MAX, power_age = UINT32_MAX;
    uint32_t heap = 0, min_heap = 0, alloc_failures = 0;
    float requested_mhz = 0, actual_mhz = 0, core_mv = 0, ghs = 0, errors = 0;
    float asic_c = 0, vrm_c = 0, watts = 0, vin = 0, vout = 0, iin = 0, iout = 0;
    uint16_t fan_rpm = 0, task_count = 0, journal_stack_min = 0;
    uint8_t flags = 0, phase = 0;
    uint32_t recovery_attempt = 0, retry_ms = 0;
    int32_t archive_error = 0;
    uint8_t recovery_state = 0, archive_persisted = 0;
    char telemetry_fault[40]{}, last_fault[40]{}, archive_stage[24]{};
};
struct Event {
    uint64_t id = 0;
    uint32_t boot_id = 0;
    Sample sample{};
    uint16_t before = 0, after = 0;
    uint8_t level = 0, code = 0;
    char reason[40]{};
};
template<class T, size_t Capacity> struct Ring {
    static_assert(Capacity > 0, "bounded ring must have capacity");
    static_assert((Capacity & (Capacity - 1)) == 0, "capacity must divide sequence rollover");
    T items[Capacity]{};
    uint32_t next = 0;
    size_t count = 0;
    void push(const T &item) { items[next++ % Capacity] = item; if (count < Capacity) ++count; }
    bool at(uint32_t position, T &out) const {
        // uint32 modular subtraction handles sequence rollover.
        if (uint32_t(next - position) == 0 || uint32_t(next - position) > count) return false;
        out = items[position % Capacity]; return true;
    }
};
inline uint32_t crc32(const void *data, size_t len) {
    auto p = static_cast<const uint8_t *>(data); uint32_t crc = ~0u;
    while (len--) { crc ^= *p++; for (unsigned i = 0; i < 8; ++i) crc = (crc >> 1) ^ (0xedb88320u & (0u - (crc & 1))); }
    return ~crc;
}
struct Checkpoint {
    uint32_t magic = 0x4a524e35, version = 1, bytes = sizeof(Checkpoint), generation = 0;
    uint32_t saved_utc = 0, count = 0;
    Event events[4]{};
    uint32_t reserved = 0;
    uint32_t crc = 0;
};
static_assert(std::is_trivially_copyable<Checkpoint>::value, "persistent journal must be plain data");
inline void seal(Checkpoint &c) { c.crc = crc32(&c, offsetof(Checkpoint, crc)); }
inline bool valid(const Checkpoint &c) {
    if (c.magic != 0x4a524e35 || c.version != 1 || c.bytes != sizeof(c) || c.count > 4 || c.reserved != 0 ||
        c.crc != crc32(&c, offsetof(Checkpoint, crc))) return false;
    for (unsigned i = 0; i < c.count; ++i) {
        const auto &e = c.events[i];
        if (e.code > 8 || e.level > 3 || !memchr(e.reason, 0, sizeof(e.reason)) ||
            !memchr(e.sample.telemetry_fault, 0, sizeof(e.sample.telemetry_fault)) ||
            !memchr(e.sample.last_fault, 0, sizeof(e.sample.last_fault)) ||
            !memchr(e.sample.archive_stage, 0, sizeof(e.sample.archive_stage))) return false;
    }
    return true;
}
inline bool newer(uint32_t a, uint32_t b) { return int32_t(a - b) > 0; }
// Serialize arbitrary float bit patterns as valid JSON, including broken sensors.
inline bool finite(float x) { return x == x && x <= 3.402823466e+38F && x >= -3.402823466e+38F; }

// Flash stores one bounded critical snapshot. RAM and RTC keep the complete
// Event/Checkpoint above, including the legacy 1120-byte checkpoint layout.
// No packed structs or unaligned accesses; CRC covers every byte before itself.
struct CompactCritical {
    uint64_t event_id = 0;
    uint32_t magic = 0x4a524e36, generation = 0, saved_utc = 0, boot_id = 0;
    uint32_t uptime_ms = 0, utc = 0;
    int32_t archive_error = 0;
    char reason[40]{};
    uint16_t metrics[12]{};
    uint16_t ages[3]{};
    uint16_t before = 0, after = 0, recovery_attempt = 0;
    uint16_t version = 2, bytes = sizeof(CompactCritical);
    uint8_t level = 0, code = 0, flags = 0, phase = 0;
    uint8_t recovery_state = 0, archive_persisted = 0, telemetry_detail = 255, archive_stage = 255;
    uint32_t crc = 0;
};
static_assert(sizeof(CompactCritical) == 128, "flash journal format must remain 128 bytes");
static_assert(offsetof(CompactCritical, crc) + sizeof(uint32_t) == sizeof(CompactCritical), "CRC must cover trailing bytes");
inline void seal(CompactCritical &c) { c.crc = crc32(&c, offsetof(CompactCritical, crc)); }
inline const char *telemetry_detail_text(unsigned code) {
    static const char *const names[] = {"none", "telemetry_missing", "telemetry_stale", "hash_counter_missing", "hash_counter_stale",
        "clock_unsynchronized", "clock_invalid", "asic_sensor_unavailable", "vrm_sensor_unavailable", "asic_temperature_nonfinite",
        "vrm_temperature_nonfinite", "asic_temperature_range", "vrm_temperature_range", "power_nonfinite", "power_range",
        "input_current_nonfinite", "input_current_range", "output_current_nonfinite", "output_current_range", "input_voltage_nonfinite",
        "output_voltage_nonfinite", "power_sample_missing", "power_sample_stale", "psu_not_verified", "asic_errors_nonfinite",
        "asic_errors_range", "window_metrics_invalid", "verified_point_invalid",
        "counter_mode_transition", "error_counter_missing", "error_counter_previous_point", "error_counter_stale", "error_counter_identity"};
    return code < sizeof(names) / sizeof(names[0]) ? names[code] : nullptr;
}
inline const char *archive_stage_text(unsigned code) {
    static const char *const names[] = {"ok", "open", "read", "integrity", "write", "commit", "readback", "deferred", "legacy_migration", "legacy_cleanup", "no_compatible_points"};
    return code < sizeof(names) / sizeof(names[0]) ? names[code] : nullptr;
}
inline uint8_t compact_code(const char *text, const char *(*lookup)(unsigned)) {
    for (unsigned i = 0; const char *name = lookup(i); ++i) if (!strcmp(text, name)) return uint8_t(i);
    return 255; // Unknown future details remain absent, never relabelled "none".
}
inline bool valid(const CompactCritical &c) {
    if (c.magic != 0x4a524e36 || c.version != 2 || c.bytes != sizeof(c) || !c.generation ||
        c.code > 8 || c.level > 3 || (c.telemetry_detail != 255 && !telemetry_detail_text(c.telemetry_detail)) ||
        (c.archive_stage != 255 && !archive_stage_text(c.archive_stage)) ||
        c.crc != crc32(&c, offsetof(CompactCritical, crc)) || !memchr(c.reason, 0, sizeof(c.reason))) return false;
    for (const char *p = c.reason; *p; ++p) {
        const char x = *p;
        if (!((x >= 'a' && x <= 'z') || (x >= 'A' && x <= 'Z') ||
              (x >= '0' && x <= '9') || x == '_' || x == '-')) return false;
    }
    return true;
}
inline uint16_t quantize(float value, float scale, float offset = 0) {
    const float scaled = (value + offset) * scale;
    // Missing/nonfinite/out-of-range remains missing, never a plausible zero.
    if (!finite(scaled) || scaled < 0 || scaled > 65534.f) return UINT16_MAX;
    return uint16_t(scaled + .5f);
}
inline float dequantize(uint16_t value, float scale, float offset = 0) {
    return value == UINT16_MAX ? __builtin_nanf("") : float(value) / scale - offset;
}
inline uint16_t compact_age(uint32_t ms) { return ms == UINT32_MAX ? UINT16_MAX : uint16_t(ms > 65534 ? 65534 : ms); }
inline uint32_t expand_age(uint16_t ms) { return ms == UINT16_MAX ? UINT32_MAX : ms; }
inline CompactCritical compact(const Event &e, uint32_t generation, uint32_t saved_utc) {
    CompactCritical c{}; c.event_id = e.id; c.generation = generation; c.saved_utc = saved_utc;
    c.boot_id = e.boot_id; c.uptime_ms = e.sample.uptime_ms; c.utc = e.sample.utc;
    c.archive_error = e.sample.archive_error; memcpy(c.reason, e.reason, sizeof(c.reason));
    const auto &s = e.sample;
    c.metrics[0] = quantize(s.requested_mhz, 8); c.metrics[1] = quantize(s.actual_mhz, 8);
    c.metrics[2] = quantize(s.core_mv, 1); c.metrics[3] = quantize(s.ghs, 10);
    c.metrics[4] = quantize(s.errors, 100); c.metrics[5] = quantize(s.asic_c, 100, 100);
    c.metrics[6] = quantize(s.vrm_c, 100, 100); c.metrics[7] = quantize(s.watts, 100);
    c.metrics[8] = quantize(s.vin, 1000); c.metrics[9] = quantize(s.vout, 1000);
    c.metrics[10] = quantize(s.iin, 1000); c.metrics[11] = quantize(s.iout, 1000);
    c.ages[0] = compact_age(s.telemetry_age); c.ages[1] = compact_age(s.hash_age); c.ages[2] = compact_age(s.power_age);
    c.before = e.before; c.after = e.after; c.recovery_attempt = uint16_t(s.recovery_attempt > 65535 ? 65535 : s.recovery_attempt);
    c.level = e.level; c.code = e.code; c.flags = s.flags & 15; c.phase = s.phase;
    c.recovery_state = s.recovery_state; c.archive_persisted = s.archive_persisted;
    c.telemetry_detail = compact_code(s.telemetry_fault, telemetry_detail_text);
    c.archive_stage = compact_code(s.archive_stage, archive_stage_text);
    seal(c); return c;
}
inline Event expand(const CompactCritical &c) {
    Event e{}; e.id = c.event_id; e.boot_id = c.boot_id; e.before = c.before; e.after = c.after;
    e.level = c.level; e.code = c.code; memcpy(e.reason, c.reason, sizeof(e.reason));
    auto &s = e.sample; s.uptime_ms = c.uptime_ms; s.utc = c.utc; s.archive_error = c.archive_error;
    s.requested_mhz = dequantize(c.metrics[0], 8); s.actual_mhz = dequantize(c.metrics[1], 8);
    s.core_mv = dequantize(c.metrics[2], 1); s.ghs = dequantize(c.metrics[3], 10);
    s.errors = dequantize(c.metrics[4], 100); s.asic_c = dequantize(c.metrics[5], 100, 100);
    s.vrm_c = dequantize(c.metrics[6], 100, 100); s.watts = dequantize(c.metrics[7], 100);
    s.vin = dequantize(c.metrics[8], 1000); s.vout = dequantize(c.metrics[9], 1000);
    s.iin = dequantize(c.metrics[10], 1000); s.iout = dequantize(c.metrics[11], 1000);
    s.telemetry_age = expand_age(c.ages[0]); s.hash_age = expand_age(c.ages[1]); s.power_age = expand_age(c.ages[2]);
    s.recovery_attempt = c.recovery_attempt; s.flags = c.flags | 128; // marks omitted full-sample fields
    s.phase = c.phase; s.recovery_state = c.recovery_state; s.archive_persisted = c.archive_persisted;
    if (const char *detail = telemetry_detail_text(c.telemetry_detail)) memcpy(s.telemetry_fault, detail, strlen(detail) + 1);
    if (const char *stage = archive_stage_text(c.archive_stage)) memcpy(s.archive_stage, stage, strlen(stage) + 1);
    return e;
}
}
