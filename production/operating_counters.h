#pragma once
#include <cstdint>

namespace miner {
constexpr uint32_t CounterPeriodMs = 5000;
constexpr uint32_t CounterRecoveryMaxMs = 3 * CounterPeriodMs;
struct ErrorSnapshot {
    uint32_t mode_generation = 1, sample_generation = 0;
    uint32_t changed_ms = 0, sample_ms = 0;
    float error_pct = 0, actual_mhz = 0;
    uint16_t core_mv = 0;
    bool valid = false, transitioning = false, point_known = false;
};
// BEGIN invalidates before the first hardware write; COMPLETE publishes the
// identity only after every PLL/rail write has succeeded.
void point_changing();
void point_changed();
ErrorSnapshot error_snapshot();
}
