#!/usr/bin/env bash
# The sole supported preparation path for production firmware and host tests.
set -euo pipefail
cd "$(dirname "$0")/.."
root=$PWD
project=${1:-project}
if [ -e "$project" ]; then
  echo "Refusing to overwrite $project; choose a fresh destination to preserve edits." >&2
  exit 1
fi
mkdir -p "$project"
project=$(realpath "$project")
unzip -q AxeForge-ONESEARCH-build.zip -d "$project"
(cd "$root/vendor" && sha256sum -c SHA256SUMS.txt)
upstream_cache=$(mktemp -d)
trap 'rm -rf "$upstream_cache"' EXIT
tar -xzf "$root/vendor/axeforge-v1.4.10.git.tar.gz" -C "$upstream_cache"
git -C "$upstream_cache/upstream.git" fsck --strict --no-dangling
# apply.py still checks the exact upstream commit and clean tree before patching.
(cd "$project" && git -c advice.detachedHead=false clone --quiet --branch v1.4.10 "file://$upstream_cache/upstream.git" upstream && python3 apply.py upstream)
for script in fastsearch_overlay one_tuner_overlay single_tuner_ui single_tuner_js diagnostics_share single_tuner_backend one_tuner_recovery_v3 one_tuner_nvs_v3 one_tuner_nvs_v4 single_tuner_version single_tuner_validate single_tuner_browser_test fastsearch_regression; do
  (cd "$project" && python3 "$root/$script.py" "$project")
done
for script in production_network production_nvs production_nvs_regression production_recovery production_counters production_journal production_ui production_useful production_hardening production_qa; do
  (cd "$project" && python3 "$root/production/$script.py" "$project")
done
python3 "$root/production/production_counters.py" --finalize-tests "$project"
python3 scripts/provenance.py prepare "$project"
python3 scripts/provenance.py verify "$project"
