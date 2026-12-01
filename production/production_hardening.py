#!/usr/bin/env python3
"""Make JSON optional-pointer guards explicit for target static analysis."""
from pathlib import Path
import sys

root = Path(sys.argv[1])
file = root / "upstream/main/core/turbo.cpp"
source = file.read_text()
for name in ("action", "confirm"):
    needle = "cJSON_IsString(" + name + ")"
    assert source.count(needle) == 1, (needle, source.count(needle))
    source = source.replace(needle, name + " && " + name + "->valuestring && " + needle)
file.write_text(source)
(root / "overlay/main/core/turbo.cpp").write_text(source)
print("Explicit optional JSON object/string null guards installed")

# Preserve the original float coercion for %.0f call sites, but pass exactly
# the number of arguments each overload accepts. Literal messages never enter
# the printf-format path. This also works with the target Cppcheck2.7 parser.
p = root / "upstream/main/core/tuner.cpp"
text = p.read_text()
old = """static void note(const char *fmt, float a = 0, float b = 0)
{
    snprintf(g_state.tuner.note, sizeof(g_state.tuner.note), fmt, a, b);
    ESP_LOGI(TAG, "%s", g_state.tuner.note);
}"""
new = """static void note(const char *message)
{
    snprintf(g_state.tuner.note, sizeof(g_state.tuner.note), "%s", message);
    ESP_LOGI(TAG, "%s", g_state.tuner.note);
}
static void note(const char *fmt, float a)
{
    snprintf(g_state.tuner.note, sizeof(g_state.tuner.note), fmt, double(a));
    ESP_LOGI(TAG, "%s", g_state.tuner.note);
}
static void note(const char *fmt, float a, float b)
{
    snprintf(g_state.tuner.note, sizeof(g_state.tuner.note), fmt, double(a), double(b));
    ESP_LOGI(TAG, "%s", g_state.tuner.note);
}"""
assert text.count(old) == 1
p.write_text(text.replace(old, new, 1))

p = root / "upstream/main/stratum/pools.cpp"
text = p.read_text()
old_status = """static void set_status(Pool &p, const char *fmt, const char *arg = "")
{
    snprintf(g_state.pools[p.idx].status, sizeof(g_state.pools[p.idx].status), fmt, arg);
}"""
new_status = """static void set_status(Pool &p, const char *message)
{
    snprintf(g_state.pools[p.idx].status, sizeof(g_state.pools[p.idx].status), "%s", message);
}
static void set_status(Pool &p, const char *fmt, const char *arg)
{
    snprintf(g_state.pools[p.idx].status, sizeof(g_state.pools[p.idx].status), fmt, arg);
}"""
assert text.count(old_status) == 1
p.write_text(text.replace(old_status, new_status, 1))
