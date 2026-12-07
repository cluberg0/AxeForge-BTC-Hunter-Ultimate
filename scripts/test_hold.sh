#!/usr/bin/env bash
# Focused checks for diagnostic7's operating-point counters and HOLD recovery.
set -euo pipefail
cd "$(dirname "$0")/.."
root=$PWD
project=$(realpath "${1:-project}")
python3 scripts/provenance.py verify "$project"
test_dir=$(mktemp -d)
trap 'rm -rf "$test_dir"' EXIT
cjson_flags=()
if [ -n "${HOLD_CJSON_PREFIX:-}" ]; then
  cjson_flags=("-I$HOLD_CJSON_PREFIX/include" "-L$HOLD_CJSON_PREFIX/lib")
fi
cd "$project"
mkdir -p reports/hold-recovery
g++ -std=c++17 -Wall -Wextra -Werror -fsanitize=address,undefined -fno-sanitize-recover=all \
  -Itests/turbo-stubs -Itests/guardian-stubs -Itests/stubs -Ioverlay/main -Iupstream/main \
  "${cjson_flags[@]}" tests/turbo.cpp -lcjson -o "$test_dir/turbo"
AXEFORGE_API_JSON=1 "$test_dir/turbo" | tee reports/hold-recovery/turbo.log
python3 - <<'PY'
import json
import pathlib
import sys
import jsonschema

sys.path.insert(0, 'scripts')
from check_native_api import json_schema

reference = json.loads(pathlib.Path('overlay/docs/native-api.json').read_text())
schema = json_schema(reference['paths']['/api/turbo']['get']['responses']['200']['content']['application/json']['schema'])
lines = [line[9:] for line in pathlib.Path('reports/hold-recovery/turbo.log').read_text().splitlines() if line.startswith('API_JSON ')]
if not lines:
    raise RuntimeError('Actual controller did not export its API response')
for line in lines:
    jsonschema.validate(json.loads(line), schema)
print('PASS strict actual Turbo GET schema')
PY
g++ -std=c++17 -Wall -Wextra -Werror -fsanitize=address,undefined -fno-sanitize-recover=all \
  -Itests/stubs -Ioverlay/main tests/recovery_policy.cpp -o "$test_dir/recovery_policy"
"$test_dir/recovery_policy"
python3 tests/turbo_phase.py
python3 tests/production_counters.py
python3 tests/journal_regression.py .
node --check "$root/production/web/fastsearch-status.js"
cd "$root"
python3 scripts/provenance.py verify "$project"
