#!/usr/bin/env bash
# Local one-shot tools only; host routing, effort and model settings stay untouched.
set -euo pipefail
umask 077
export DO_NOT_TRACK=1 CAVEMAN_TELEMETRY=0 CAVEMAN_CACHE_WARM=off
prefix=${AXEFORGE_CAVEMAN_PREFIX:-${XDG_DATA_HOME:-$HOME/.local/share}/axeforge-caveman}
export CAVEMAN_HOME=${AXEFORGE_CAVEMAN_HOME:-${XDG_STATE_HOME:-$HOME/.local/state}/axeforge-caveman}
cli="$prefix/cli/node_modules/.bin/caveman"
[ -x "$cli" ] || { echo 'Run bash tooling/caveman/bootstrap.sh, or use compact.py offline' >&2; exit 127; }
action=${1:-help}
if [ "$#" -gt 0 ]; then shift; fi
case "$action" in
  compress|shrink|retrieve|toon|convert|stats)
    exec "$cli" tools "$action" "$@" ;;
  learn)
    exec "$cli" learn --plain --no-remember --sources codex "$@" ;;
  blocks)
    case "${1:-}" in
      run|scan|list|lint|verify) exec "$CAVEMAN_HOME/bin/caveman-blocks" "$@" ;;
      *) echo 'Allowed Blocks actions: run, scan, list, lint, verify' >&2; exit 2 ;;
    esac ;;
  browse)
    # A data URL alone does not stop Chromium background traffic. Refuse any
    # namespace with a non-loopback IPv4/IPv6 route before starting a browser.
    python3 - <<'PY'
from pathlib import Path
ipv4 = Path('/proc/net/route').read_text().splitlines()[1:]
ipv6 = Path('/proc/net/ipv6_route').read_text().splitlines()
if any(line.split()[0] != 'lo' for line in ipv4 if line.split()) or any(line.split()[-1] != 'lo' for line in ipv6 if line.split()):
    raise SystemExit('Browse requires a loopback-only network namespace; see tooling/caveman/README.md')
PY
    exec "$cli" tools browse "$@" ;;
  version) exec "$cli" --version ;;
  telemetry) exec "$cli" telemetry off ;;
  help) printf '%s\n' 'compress | shrink | retrieve | toon | convert | stats | learn | blocks | browse | version | telemetry' ;;
  *) echo 'Provider routing, agent launch, model and effort controls are intentionally unavailable' >&2; exit 2 ;;
esac
