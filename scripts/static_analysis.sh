#!/usr/bin/env bash
# Native analyzers use the production harness compiler flags and then the IDF DB.
set -euo pipefail
cd "$(dirname "$0")/.."
project=$(realpath "${1:-project}")
mkdir -p "$project/reports"
host_includes=()
if [ -n "${AXEFORGE_HOST_SYSROOT:-}" ]; then
  host_includes=(-I "$AXEFORGE_HOST_SYSROOT/usr/include" -I "$AXEFORGE_HOST_SYSROOT/usr/include/cjson")
fi
python3 -m compileall -q -x '/project/|/__pycache__/' .
cppcheck --version | tee "$project/reports/cppcheck-version.txt"
cppcheck --enable=warning,performance,portability --error-exitcode=1 --std=c++17 --check-level=exhaustive \
  --template=gcc -I "$project/tests/turbo-stubs" -I "$project/tests/guardian-stubs" \
  -I "$project/tests/stubs" -I "$project/overlay/main" -I "$project/upstream/main" \
  "${host_includes[@]}" "$project/upstream/main/core/turbo.cpp" 2>&1 | tee "$project/reports/cppcheck.txt"
clang-tidy --version | tee "$project/reports/clang-tidy-version.txt"
clang-tidy "$project/upstream/main/core/turbo.cpp" -checks='clang-analyzer-*,bugprone-*' -warnings-as-errors='clang-analyzer-*' \
  -- -std=c++17 -I "$project/tests/turbo-stubs" -I "$project/tests/guardian-stubs" \
  -I "$project/tests/stubs" -I "$project/overlay/main" -I "$project/upstream/main" -I /usr/include/cjson "${host_includes[@]}" \
  2>&1 | tee "$project/reports/clang-tidy-native.txt"
AXEFORGE_JOURNAL_STATIC=1 python3 "$project/tests/journal_regression.py" "$project"
