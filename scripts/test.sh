#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
project=$(realpath "${1:-project}")
python3 scripts/provenance.py verify "$project"
(cd "$project" && bash scripts/test.sh)
(cd "$project" && python3 tests/network_ready.py)
python3 scripts/provenance.py verify "$project"
