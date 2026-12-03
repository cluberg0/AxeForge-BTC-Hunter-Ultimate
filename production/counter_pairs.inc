// Included in miner.cpp after its raw counter/window state. All producer state,
// including baselines shared with the tuner, is protected by s_win_mux.
static miner::ErrorSnapshot s_error_snapshot;
static uint32_t s_counter_cycle_generation = 0;
static bool s_counter_cycle_open = false, s_counter_expect_error = false;
static bool s_counter_seen[2][AF_NUM_ASICS]{};
static bool s_counter_rate_valid[2][AF_NUM_ASICS]{};
static uint32_t s_counter_response_ms[2][AF_NUM_ASICS]{};
static float s_counter_rate[2][AF_NUM_ASICS]{};
static bool s_counter_baseline = false;

static void counter_invalidate_locked()
{
    s_error_snapshot.valid = false;
    g_state.error_counter_ms.store(0);
    g_state.error_counter_generation.store(0);
    g_state.hash_counter_ms.store(0);
    s_counter_cycle_open = false;
    s_counter_baseline = false;
    memset(s_prev_t, 0, sizeof(s_prev_t));
    memset(s_prev_err_t, 0, sizeof(s_prev_err_t));
}

static bool counter_actual_valid(float actual, uint16_t mv)
{
    return std::isfinite(actual) && actual > 0 && mv > 0;
}

static bool counter_identity_matches(float actual, uint16_t mv)
{
    return counter_actual_valid(actual, mv) &&
        fabsf(s_error_snapshot.actual_mhz - actual) <= .01f && s_error_snapshot.core_mv == mv;
}

static void counter_complete_locked(float actual, uint16_t mv, uint32_t now)
{
    counter_invalidate_locked();
    if (!counter_actual_valid(actual, mv)) return;
    if (++s_error_snapshot.mode_generation == 0) s_error_snapshot.mode_generation = 1;
    s_error_snapshot.changed_ms = now;
    s_error_snapshot.actual_mhz = actual;
    s_error_snapshot.core_mv = mv;
    s_error_snapshot.point_known = true;
    s_error_snapshot.transitioning = false;
}

namespace miner {
void point_changing()
{
    portENTER_CRITICAL(&s_win_mux);
    s_error_snapshot.transitioning = true;
    counter_invalidate_locked();
    portEXIT_CRITICAL(&s_win_mux);
}
void point_changed()
{
    const float actual = asic::frequency();
    const uint16_t mv = board::core_mv();
    const uint32_t now = uint32_t(esp_timer_get_time() / 1000);
    portENTER_CRITICAL(&s_win_mux);
    counter_complete_locked(actual, mv, now);
    portEXIT_CRITICAL(&s_win_mux);
}
ErrorSnapshot error_snapshot()
{
    portENTER_CRITICAL(&s_win_mux);
    const auto value = s_error_snapshot;
    portEXIT_CRITICAL(&s_win_mux);
    return value;
}
}

static uint32_t counter_cycle_begin()
{
    const float actual = asic::frequency();
    const uint16_t mv = board::core_mv();
    const uint32_t now = uint32_t(esp_timer_get_time() / 1000);
    portENTER_CRITICAL(&s_win_mux);
    if (s_reset_counters.exchange(false)) counter_invalidate_locked();
    if (!counter_actual_valid(actual, mv)) {
        counter_invalidate_locked();
        portEXIT_CRITICAL(&s_win_mux);
        return 0;
    }
    // Board initialization or an external/manual path may change the hardware
    // without going through apply(). Discover the identity, discard baselines,
    // and measure it anew; an old sample is never relabelled as the new point.
    if (!s_error_snapshot.transitioning && s_error_snapshot.point_known &&
        !counter_identity_matches(actual, mv)) counter_complete_locked(actual, mv, now);
    s_counter_cycle_open = !s_error_snapshot.transitioning;
    s_counter_cycle_generation = s_error_snapshot.mode_generation;
    memset(s_counter_seen, 0, sizeof(s_counter_seen));
    memset(s_counter_rate_valid, 0, sizeof(s_counter_rate_valid));
    s_counter_expect_error = false;
    const auto generation = s_counter_cycle_open ? s_counter_cycle_generation : 0;
    portEXIT_CRITICAL(&s_win_mux);
    return generation;
}

static bool counter_error_request(uint32_t generation)
{
    portENTER_CRITICAL(&s_win_mux);
    const bool ready = s_counter_cycle_open && !s_error_snapshot.transitioning &&
        generation == s_error_snapshot.mode_generation && generation == s_counter_cycle_generation;
    if (ready) s_counter_expect_error = true;
    portEXIT_CRITICAL(&s_win_mux);
    return ready;
}

static void counter_cycle_finish(uint32_t generation)
{
    const float actual = asic::frequency();
    const uint16_t mv = board::core_mv();
    portENTER_CRITICAL(&s_win_mux);
    if (!generation || !s_counter_cycle_open || s_error_snapshot.transitioning ||
        generation != s_error_snapshot.mode_generation || generation != s_counter_cycle_generation) {
        portEXIT_CRITICAL(&s_win_mux);
        return;
    }
    if (!counter_actual_valid(actual, mv)) {
        counter_invalidate_locked();
        portEXIT_CRITICAL(&s_win_mux);
        return;
    }
    if (s_error_snapshot.point_known && !counter_identity_matches(actual, mv)) {
        counter_complete_locked(actual, mv, uint32_t(esp_timer_get_time() / 1000));
        portEXIT_CRITICAL(&s_win_mux);
        return;
    }
    s_counter_cycle_open = false;
    bool complete = true, rates = true;
    float valid = 0, errors = 0;
    const uint32_t now = uint32_t(esp_timer_get_time() / 1000);
    uint32_t oldest = now;
    for (int chip = 0; chip < AF_NUM_ASICS; ++chip) {
        for (int kind = 0; kind < 2; ++kind) {
            complete = complete && s_counter_seen[kind][chip];
            rates = rates && s_counter_rate_valid[kind][chip];
            const uint32_t stamp = s_counter_response_ms[kind][chip];
            if (now - stamp > now - oldest) oldest = stamp;
        }
        valid += s_counter_rate[0][chip];
        errors += s_counter_rate[1][chip];
    }
    if (!complete) {
        // A missing channel must neither renew freshness nor become a later
        // mixed-window denominator. Require a complete new baseline.
        memset(s_prev_t, 0, sizeof(s_prev_t));
        memset(s_prev_err_t, 0, sizeof(s_prev_err_t));
        s_counter_baseline = false;
    } else if (!s_counter_baseline) {
        s_counter_baseline = true;
    } else if (rates && valid + errors > 0 && std::isfinite(valid + errors)) {
        s_error_snapshot.error_pct = 100.f * errors / (valid + errors);
        s_error_snapshot.sample_ms = oldest;
        s_error_snapshot.sample_generation = generation;
        // The first complete boot cycle can establish an unchanged point.
        if (!s_error_snapshot.point_known) {
            s_error_snapshot.actual_mhz = actual;
            s_error_snapshot.core_mv = mv;
            s_error_snapshot.point_known = true;
        }
        s_error_snapshot.valid = true;
        g_state.error_pct = s_error_snapshot.error_pct;
        g_state.error_counter_generation.store(generation);
        g_state.error_counter_ms.store(oldest);
    }
    portEXIT_CRITICAL(&s_win_mux);
}
