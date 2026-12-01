#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
root=$PWD
project=$(realpath "${1:-project}")
python3 scripts/provenance.py verify "$project"
(cd "$project" && bash scripts/build.sh)
python3 scripts/provenance.py verify "$project"
python3 scripts/provenance.py artifact "$project"
python3 "$project/verify_image.py" "$project/dist/unlock/$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["artifact"])' "$project/build-provenance.json")"
(cd "$project/dist/unlock" && sha256sum -c SHA256SUMS.txt)
