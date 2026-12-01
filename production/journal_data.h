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
}
