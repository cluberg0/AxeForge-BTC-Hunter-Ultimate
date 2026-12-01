#!/usr/bin/env bash
# Install pinned local tools. Never wire an agent or a model-provider proxy.
set -euo pipefail
umask 077
export DO_NOT_TRACK=1 CAVEMAN_TELEMETRY=0 CAVEMAN_CACHE_WARM=off
prefix=${AXEFORGE_CAVEMAN_PREFIX:-${XDG_DATA_HOME:-$HOME/.local/share}/axeforge-caveman}
export CAVEMAN_HOME=${AXEFORGE_CAVEMAN_HOME:-${XDG_STATE_HOME:-$HOME/.local/state}/axeforge-caveman}
mkdir -p "$prefix" "$CAVEMAN_HOME/bin"
node -e 'const [a,b]=process.versions.node.split(".").map(Number);if(a<22||(a===22&&b<13))process.exit(1)'
expected='sha512-yLKXjT3N4tqO+2APLJSdqg/hXd3Cuwp8Wi1sZv7TaxTO9jENdyKSDTOmY++CDxTlfwX/OjBK9pdUPn1/c7gkHQ=='
actual=$(npm view @caveman-ai/cli@5.1.0 dist.integrity)
[ "$actual" = "$expected" ] || { echo 'Unexpected Caveman package integrity' >&2; exit 1; }
npm install --prefix "$prefix/cli" --ignore-scripts --no-audit --no-fund --silent @caveman-ai/cli@5.1.0
cli="$prefix/cli/node_modules/.bin/caveman"
"$cli" telemetry off
"$cli" setup --install --json
temporary=$(mktemp -d)
trap 'rm -rf "$temporary"' EXIT
base=https://github.com/caveman-ai/blocks/releases/download/v0.1.0-rc.5
asset=caveman-blocks_0.1.0-rc.5_linux_amd64.tar.gz
[ "$(uname -s)-$(uname -m)" = Linux-x86_64 ] || { echo 'Blocks bootstrap currently supports Linux x86_64' >&2; exit 1; }
curl -fLsS "$base/$asset" -o "$temporary/$asset"
curl -fLsS "$base/checksums.txt" -o "$temporary/checksums.txt"
(cd "$temporary" && sha256sum --ignore-missing -c checksums.txt)
python3 - "$temporary/$asset" "$temporary" <<'PY'
import pathlib, sys, tarfile
with tarfile.open(sys.argv[1]) as archive:
    members = [m for m in archive.getmembers() if pathlib.PurePosixPath(m.name).name == 'caveman-blocks']
    if len(members) != 1 or not members[0].isfile():
        raise SystemExit('Unexpected Blocks archive')
    content = archive.extractfile(members[0])
    pathlib.Path(sys.argv[2], 'caveman-blocks').write_bytes(content.read())
PY
install -m 755 "$temporary/caveman-blocks" "$CAVEMAN_HOME/bin/caveman-blocks"
"$CAVEMAN_HOME/bin/caveman-blocks" telemetry off
"$cli" --version
"$CAVEMAN_HOME/bin/caveman-blocks" --version
