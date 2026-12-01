# Firmware engineering rules

- Review the actual extracted and patched firmware sources, not just patch generators.
- Follow deep modules and narrow interfaces. Keep recovery state owned by the tuner, hardware constraints owned by the protection layer, and persistent journal storage behind a bounded interface.
- Review module cycles, tangled dependencies, leaked fields and shallow wrappers. Fix root causes, not symptoms or suppressions.
- Use deslop-please (https://github.com/deterministic-machines/deslop-please) only for supported languages; verify the Python/JS/TS port and pin its version before CI integration. For C/C++, use Cppcheck and Clang-Tidy with the actual build configuration.
- Never bypass temperature, voltage, current, power or ASIC protections. Revalidate saved operating points before resuming tuning; use bounded retries and backoff.
- Exclude credentials, pool secrets and Wi-Fi passwords from journals. Bound memory and flash writes.
- Run native regression, fault injection, ASan/UBSan where supported, WebKit download checks, and OTA structure and SHA256 verification. Do not disable tests or suppress findings to obtain a passing build.
- Report actual commit and CI evidence; distinguish compilation, simulation and physical testing. Do not claim physical testing without evidence.

## Caveman: local context compression

- Keep answers concise; preserve technical detail, reasoning depth, complete code and required validation. The firmware engineering rules above remain mandatory.
- Before verbose reads, use `.blocks/json-peek.py` for JSON shape. For known logs, prefer `bash tooling/caveman/native.sh compress --type log < FILE`; auto-detection can pass text through unchanged. Offline fallback: `python3 tooling/caveman/compact.py logs|json|tests FILE`. Read raw context when a summary is insufficient.
- Use `compact.py command -- executable args` for noisy commands. Preserve the real exit status; inspect every failure and warning, never hide a failing check behind a summary.
- Originals remain private and byte-exact: `compact.py retrieve RAW_PATH --sha256 SHA --output FILE`. Compressed views are navigation aids, not evidence that omitted content passed review.
- Installed native tools: `bash tooling/caveman/native.sh compress|shrink|retrieve|learn|blocks`. If missing, use the stdlib adapter; explicit installation uses `bash tooling/caveman/bootstrap.sh`.
- Always keep `DO_NOT_TRACK=1`, `CAVEMAN_TELEMETRY=0`, `CAVEMAN_CACHE_WARM=off`. Never enable provider routing, model replacement, turn-effort reduction, thinking removal, cache warming, paid APIs or cloud sync.
- Browse requires a separate loopback-only network namespace; preserve browser administrative policy and the shared browser. See `tooling/caveman/README.md` for verified capabilities and limitations.
- Optional official style skill: `.agents/skills/caveman/SKILL.md`. `/caveman off` stops terse prose; it does not disable engineering checks or raw-output recovery.

<!-- caveman-blocks:start -->
Blocks: read .blocks/INDEX.md before writing a script.
<!-- caveman-blocks:end -->
