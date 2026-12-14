# AXEFORGE production development — 2026-11-30

## Verified baseline

- Repository: https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate
- Target branch: `fix/nvs-fastsearch-1105`, initial HEAD `926f05f7af4b43e34215412765d5d891872b69a0` (remote refs fetched at start).
- All remote branch tips inspected. Other iOS branches are unrelated. No useful firmware commits reverted.
- Latest failed run: https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/actions/runs/46147728355 — native tests pass, prepared-web Deslop fails before browser/build because inline HTML JavaScript was never extracted into a JS project.
- Newer verified baseline success than supplied seed: https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/actions/runs/46088856672 at `77ccef0c2f74e166d903524e6bd6dee8898c6b10`; artifacts still available at audit time. They are not the new deliverable.
- Extracted ZIP and applied every production overlay in workflow order. Upstream pinned `e84c651c36a4b5f91c537577704245ded032592d`, ESP-IDF 5.3.2, Gamma601 ESP32-S3/BM1370.

## Confirmed defects and integration ownership

- Recovery: Telemetry is fatal-latched while automatic retry handles only Network. All sensor faults share one code. Recovery agent owns guarded FSM, diagnostic causes and startup verify/hold.
- Persistence: compact map_v4 has no CRC/backup. NVS agent owns dual-slot bound archive and flash retry/error stages.
- Diagnostics: existing download only filtered current-boot text; journal agent owns bounded structured RAM/critical flash events and streaming export.
- UI: UI agent owns visible System download/share and Russian state rendering; Chromium/WebKit automation.
- Pipeline: multiple outdated overlay chains and fixed-old-run release publisher. Pipeline agent owns one prepare/test/build entry point, Deslop real JS extraction, stale workflow guards and artifact provenance.
- QA: independent production-code safety review, native sanitizer regressions and simulated faults; root owns integration/network/session audit and final artifact verification.

## Executed checks

- Existing complete patch chain applies cleanly; existing single tuner validation and JS syntax pass.
- New production Stratum readiness harness: PASS ASan/UBSan, authorization, subscribed state, missing/stale/future jobs, lock timeout, invalid indices, simulated 72h churn.
- Original current-session readiness did not require successful V1 authorization; fixed in final network overlay. No search can rely solely on a TCP socket being connected.

## Current constraints

- No physical Bitaxe attached; address 192.168.31.110 is user's private LAN. Physical fault injection, electrical calibration, iPhone hardware, power-loss OTA and 24–72h stability cannot be certified here.
- Local environment has no ESP-IDF initially. GitHub Actions is authenticated and is the intended pinned ESP-IDF build path.
- Local host native/browser packages installed in user sysroot if system package helper unavailable.

Work is in progress. No new BIN has yet been built or labelled ready.

## Integration update — 2026-12-01

- Production modules now under `production/`; root `scripts/prepare.sh` owns exact network→NVS→regressions→recovery→journal→UI→useful work→hardening→QA order.
- Implemented actual authorized/fresh Stratum readiness, detailed telemetry causes and recovery FSM, archive VERIFY→HOLD, six-hour full-watch map refresh, persistent USER_STOP.
- V5 archive uses two CRC/config-bound records and read-back; complete actual Turbo harness passed sanitizer fault scenarios during module development.
- Journal:64 RAM events/128 samples/4 critical records; pre-fault telemetry, RTC + hourly dual-slot flash checkpoint, reset cause/heap/tasks/PLL/network/OTA. Streamed JSON stress export135334bytes, memory independent of full JSON size.
- Full existing Chromium and WebKit suites plus new production download/share/status checks passed on final UI module (`/workspace/ui-chromium-final.log`, `/workspace/ui-webkit-final.log`). Actual iPhone remains untested.
- Pinned Deslop fork0.1.6 commit `acb918de6bc44d3add02840b6a6e450e30c00636`; GitHub confirms fork parent/source deterministic-machines/deslop-please. Python and all3 actual embedded JS scripts pass without suppressions. No TypeScript sources exist, so no false TS invocation.
- Local Cppcheck and Clang-Tidy actual Turbo checks passed critical analyzer gate; optional JSON pointers now explicitly guarded. Style warnings remain visible in evidence.
- Clean integration caught missing journal sink in extracted OTA harness; fixed installer preserves actual OTA validation and mocks event sink only; real journal tested separately.
- Independent second review found begin/preflight rollback race, stale restore re-selection, and late critical-latch precedence; fixes and extra regressions are being integrated before build.
- Disabled six obsolete firmware workflows on GitHub (`disabled_manually`), including the fixed-old-run publisher, so the default branch cannot dispatch stale OTA publication. Unrelated iOS workflows untouched; production workflow420985405 remains enabled.
- No new OTA image yet. Next gates: fresh full integration, commit/push, ESP-IDF5.3.2 CI, image/partition/SHA and exact-source artifact verification.

## Local integration gates passed — 2026-12-01 00:30 UTC

- Fresh full native suite (`/workspace/integration-final4-native.log`) PASS: actual controller, strict5 API contracts, PLL7201 vectors,4096 trial history,256 flash-failure sequences, dual-copy CRC/torn writes, telemetryNaN/Inf/freshness, queued-start/down-only rollback, archive rejection/fresh search,1000 duplicate fault edges,1600 apply-fault cases,100000 backoff faults,72h failover simulation and4096 bad/good sensor samples. ASan/UBSan/LSan enabled where harness supports them.
- Final Chromium and WebKit full suites PASS, including local HTTP download, manifest parsing, optional share gesture and size bound, narrow layouts and explicit unverified-candidate label.
- Deslop pinned Python+3 real inlineJS PASS; Cppcheck and Clang-Tidy native production Turbo/journal critical analyzer checks PASS. Style warnings remain visible, not suppressed.
- Legacy tests expecting retained stale values were updated to require immediate NaN/freshness0; legacy fallback expectation updated to down-only safe525. Existing failure scenarios retained.
- Critical/manual fault latch survives late soft stops; pending start health race handled; archived pair quarantine clears only at controller boot; PSU must be verified before auto search. Software Power/Useful re-evaluation uses30–120min, separate from2–10min network/telemetry. Three ASIC-error attempts counted independently.
- Firmware/source freeze ready for commit and pinned ESP-IDF CI. Local ESP32 binary compilation has not been claimed.

## CI iteration1

- Source commit `986c761b64c9b75ac4b6fbea57026d67863e513d`, run https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/actions/runs/46545747139 .
- Native/static/Deslop gates PASS on GitHub runner. Browser dependency setup failed: Python playwright1.58.2 does not exist (Node/package version confusion); no firmware compilation occurred.
- Correct pin is1.62.0, verified via installed local Python metadata and package index. All successful local browser runs used1.62.0. Workflow/documentation corrected; firmware source payload unchanged.

## CI iteration2 and final Stratum fix

- Run https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/actions/runs/46545987774 at `d45935bec585ca8a7c27a9904d3808c825674819`: native/static/Deslop/Chromium/WebKit PASS; ESP-IDF5.3.2 compilation PASS and image verification PASS (intermediate2019568bytes, not distributed).
- Target Cppcheck2.7 caught uninitialized Stream buffer and unnecessary printf arguments in the baseline note wrapper. Initialized the bounded buffer and replaced the wrapper with arity0/1/2 float overloads, preserving numeric conversion and avoiding suppressions.
- Final network audit found jobs-without-share-replies can keep a TCP session alive indefinitely. Added current-session missing/failed observer in the real V1 reader, per-pool deduplicated reconnect without tasknotify/config-epoch bypass, and pre-fallback `pool_reply_timeout` event. Diagnostic export includes missingReplies/failedSubmissions.
- Fresh `/workspace/session-recovery-final`: full native/strictAPI/ASan/UBSan, reply observer+100000duplicates+session baseline+isolation, journal135499byte bounded export, Deslop and host static gates PASS. Existing Chromium/WebKit bytes unchanged from successful CI.
- Target Cppcheck now analyzes the resolved compile database of Turbo, tuner, journal and Stratum pools inside the IDF container. Next CI must pass all gates before release.

## CI iteration3 / final journal completion

- Run46547167143 compiled and verified Gamma image2020096bytes, but targetCppcheck incorrectly selected MbedTLS's non-8-bit-char #error branch because compile_commands omits implicit compiler builtins.
- Analyzer now records genuine Xtensa compiler predefines, verifies __CHAR_BIT__==8 and supplies that fact plus the32-bit target model. No warning suppression or disabled check.
- Added explicit bounded NVSfailure/recovery journal edges, including startup read failure;1000 identical errors emit no duplicate event. RTC/flash validation accepts the appended storage event code. Full native/sanitizer/Deslop checks pass; stressJSON136289bytes.
- Logs: /workspace/final-check-test.log, /workspace/final-check-deslop.log, /workspace/final-check-static.log. Final target rebuild required before release.

## Latest constrained verification

- Run46562384377 at b26c56c compiled the ESP32-S3 image, but target analysis found the same surplus-format-argument pattern in Stratum set_status. Split literal-message and formatted-message overloads without suppressing the diagnostic.
- The latest user protocol prohibits full builds and full suites. Only a focused production formatter check is authorized; the fix will be committed with CI skipped. A new verified OTA/release remains blocked until a full production build is authorized again.

## Verified firmware artifact

- User subsequently resumed production delivery. Workflow_dispatch46564329961 passed every configured gate at `8f01d783f6560d55dce96ba20ff652ba092f08f4`.
- Independent downloaded-image/source/manifest validation passed. BIN2020336bytes, SHA256 `24ac4ebc500426436f9665f931dd3b512b962c3f874af235dd8bc84d51e99ef7`; source ZIP347 upstream files, all bundled hashes match. Hardware testing remains outstanding.
- Files: `/workspace/deliverables/axeforge-gamma601/`. Release asset upload returnedHTTP401 at uploads.github.com; kept release464226307 as DRAFT, with0assets and no public tag. The validated Actions artifact remains available. No old BIN was substituted.

## Caveman integration

- Official CLI5.1.0 and signed companions installed; Blocks0.1.0-rc.5 checksum verified. Official skill and read-only json-peek block are tracked. AGENTS uses local tools automatically without provider routing or model/effort changes.
- Telemetry and cache warming disabled before CLI use. Browse and benchmark tests used network namespaces without external routes; no paid API calls. Codex configuration/hooks fingerprints stayed unchanged.
- Read Less25.29%, native-test summary18.17%, fullJSONminification5.31% under independent o200k_base counting; byte-exact retrieval verified. Negative RLE/Blocks results and empty Waste Fixes history are recorded rather than hidden.
- Scoped validation:10 adapter unit tests and12 benchmark cases. No firmware source changes or firmware rebuilds belong to this integration.

## Verified publication through Actions

- Added an optional publication-only dispatch to the existing production workflow. It skips compilation and uses a write token only in the publish job; no firmware inputs changed.
- Publisher checks the exact successful source run, repository, branch, workflow and all production gates, rejects expired/duplicate artifacts, verifies current firmware input hashes, OTA image/SHA/manifest and every bundled compiler input. Existing tags and remote asset digests must match before the draft becomes a prerelease; latest stable is preserved.
- Six focused negative/positive tests, real source-run metadata preflight, actual OTA/source validation and independent code review passed. Local transport archive files are excluded from the staged artifact fixture; uncompiled source documentation is not mistaken for compiler input.
- Publication result will be recorded after the GitHub runner completes; source build remains `8f01d783f6560d55dce96ba20ff652ba092f08f4` / run46564329961.

## Public delivery complete

- Publisher run https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/actions/runs/46602891521 SUCCESS; compile job correctly skipped. Existing draft became public prerelease; latest stable was preserved.
- Release: https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/releases/tag/v1.4.10-PROD-8f01d78 . All10 asset names, sizes and GitHub SHA256 digests matched before draft=false.
- Direct public BIN download independently returned2020336bytes and SHA256 `24ac4ebc500426436f9665f931dd3b512b962c3f874af235dd8bc84d51e99ef7`.
- Assets include OTA, SHA256SUMS, build manifest, exact prepared source ZIP, artifact-verification.json, CHANGELOG, TEST_REPORT, PROGRESS, OTA instructions and24–72h hardware plan. Markdown assets preserve the pre-publication history snapshot; current repository reports record delivery completion.
- No physical device was flashed or tested; no hardware stability claim was added. Firmware source remains the validated8f01d78 version.

## User hardware feedback and corrective iteration — 2026-12-01

- Two user-provided diagnostic exports from installed `1.4.10-PROD-8f01d78` share boot94175755. Uptime advanced from2333.907s to5590.154s; these are user device observations, not a local power-cut or72h test. No raw diagnostics, wallet or network identifiers are committed.
- Latest sample: HOLD825MHz/1210mV,1676.7665GH/s,24.6202W,ASIC49.5C/VRM56.5C,errors0.1025%,primary1406accepted/2rejected/0missing/0failed,allocationFailures0. Previous power wall at850MHz/25.5616W caused verified825MHz fallback.
- Network-classified stop at3509.458s recovered through525MHz/backoff/RESTORE/VERIFY to825MHz and HOLD4080.140s. Latest continuous HOLD1510.014s (~25min). No primary-session or Wi-Fi disconnect event covers that interval; two rejected shares at exactly two600s HOLD windows implicate the old rejection guard, but per-window counts were not exported, so the sole physical cause is not proven.
- NVS journal1120-byte blob failed0x1105/write at31.188s. V5 map first saved at2309.445s, then the update failed0x1105/write at4080.140s; latest `archivePersisted:false`. Stats619used/137free do not reveal page placement or prove blob allocation capacity. Hourly journal retry did not clear the error.
- Root code confirmed a stale `psu_not_verified` detail after successful health checks; voltage/temperature data do not establish a faulty PSU.
- Corrective work: bounded compact flash journal; recognized legacy-map reclamation only behind a CRC/config/sequence-verified V5 keeper; rejection confidence gate using soft Useful recovery; successful-health detail reset. Targeted actual-production regressions and CI/artifact verification remain pending for this iteration.
- Focused applied-source checks PASS in `/workspace/gamma-postinstall-fix`: actual turbo.cpp C++17/Werror/ASan/UBSan including constrained NVS/erase/commit/reboot/unknown-format/foreign-sentinel cases; actual journal.cpp128B/legacy1120B-capacity/CRC/dual-slot/RTC/stream tests; useful-work/Wilson; tuner phase; network-ready/missing-reply/backoff; strict actual Turbo GET schema; source/mirror provenance. Independent read-only NVS and recovery/useful reviews found no blocker. These tests do not reproduce ESP-IDF page GC on the user's filled partition. Full CI and a new verified OTA are the next gates.

## Corrective build and extended user observation

- Third export still runs8f01d78, sameboot94175755, uptime44582.910s (12h23m). Latest HOLD started26847.999s and lasted17734.911s (4h55m35s). Last128samples cover3810.992s, all825MHz/HOLD: mean1610.2617GH/s/23.6308W; ASIC42.875–44.375C,VRM47.5–49.25C,errors0.1062–1.0225%,minimumHeap unchanged8084796,allocationFailures0. Primary11337accepted/23rejected/0missing/0failed. This supports recovery/continuity, not a72h proof or proof of zero leaks.
- Filled-NVS failure remains on8f01d78: archivePersisted:false,archive/journal0x1105/write,623used/133free. Additional retained Network-classified stops occur at22698.820s and26275.908s; limited rings cannot reconstruct all12h. Do not attribute them to the router without transport evidence.
- Commit `fe7ec112c4fd35607758de6f517835277b0364f6` passed every production gate in https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/actions/runs/46642745437 : native sanitizers/static analysis, pinned Deslop real Python/JS, Chromium/WebKit, ESP-IDF5.3.2 ESP32-S3 build, target Cppcheck, source provenance and OTA verification.
- Independently downloaded OTA+Source artifacts and validated the genuine ESP image, complete prepared-source hashes/current compiler inputs, exact artifact file set and manifest. Image `1.4.10-PROD-fe7ec11`:2029648bytes, SHA256 `c051b401e3df62fd9052410d764899c5761d97694a300e61b072db59d58a4d43`,2164656bytes spare in unchanged4MiB OTA partition. Local delivery files: `/workspace/deliverables/axeforge-gamma601-fe7ec11`.
- New firmware has not been installed on the user's device yet. Actual reclamation/compact writes on its filled NVS and24–72h stability remain hardware gates. Previous8f01d78 prerelease notes now disclose the confirmed issues; its binaries were not modified. Verified release publication is the final delivery step.
- Corrective release published: https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/releases/tag/v1.4.10-PROD-fe7ec11 ; publication-only run https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/actions/runs/46763188568 SUCCESS, compile job correctly skipped. All10assets/serverSHA256 validated before publication. Independent public BIN+manifest+SHA256SUMS download PASS,2029648bytes,exactfe7ec112 source/hash above. README now points to the corrective candidate. No hardware success for this new image is claimed.

## Second physical NVS result and Configure→Start root cause — 2026-12-02

- User export5 confirms installedfe7ec11, boot2286999329,uptime7665.587s (~2h7m46s), HOLD825MHz/1210mV for1892.191s (~31m32s),1.636TH/s/23.999W,ASIC46C/VRM51.75C,1934accepted/2rejected/0missing/0failed,allocationFailures0,currenttelemetryFaultnone. A soft power wall at862.5MHz/25.5005W correctly led to825MHz/VERIFY/HOLD.
- NVS failure is NOT fully resolved in installedfe7ec11. Journal failed31.244s, saved compactA at3631.653s, then failed B at7231.939s. A128B is valid (savedGeneration9/RAM12), so this is a failed update, not loss of all copies. Archive stillfalse/0x1105/write. Live keys:config16/map580/map_v4148/map_v5a176/critical2_a128; B slots absent;629used/127free.
- Reproduced actual source defect: HTML turboStart always calls Configure; backend previously reset RAM archive and storage_slot=-1 even for unchanged configuration. This disabled legacy reclamation and selected A again. The export does not audit the specific Configure request, so attribution of this session remains code-supported rather than a logged API trace.
- Fix: no-op unchanged persisted configuration; retain a physical historical keeper separately from restore eligibility; discover unknown keeper after failed boot reads before computing write sequence/slot; clean only recognized obsolete maps behind a valid nonempty keeper; reject empty archives; expose keeper diagnostics. Invalid-config repair performs cleanup before config write. No global NVS erase or partition changes.
- Focused actual turbo.cpp C++17/Werror/ASan/UBSan and strict Turbo GET PASS: same-config no writes/settings/latch reset, actual Configure→Start, constrained580/148/176+128B fixture, genuine config changes, corrupt-config repair, boot open/read failures, older nonemptyA/newer emptyB, NoPoints and previous-copy/sentinel preservation. Actual journal.cpp sanitizer/stream/CRC/RTC/migration tests PASS. Independent review identified and drove the failed-boot/empty-record cases. Full CI/new OTA and physical validation remain pending.

## Keeper fix verified build

- Commit `9b804e071b19c848fe5f11c174c9cde4b1b61d2e` passed all production gates in https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/actions/runs/46785447505 : exact prepared source/mirrors, native sanitizers/strict API/static analysis, pinned Deslop actual Python/embedded JS, Chromium/WebKit, ESP-IDF5.3.2 ESP32-S3 build, target Cppcheck and OTA/source provenance. Final independent read-only storage review found no remaining blocker in the changed paths.
- Independently downloaded OTA+Source and validated ESP image, manifest, complete prepared source/current compiler inputs and exact artifact file set. Version1.4.10-PROD-9b804e0,2031024bytes, SHA256 `9834597e88b4ab4fc9088c63c9bc1cdaab4285414ec8c1d7cd0d7ed7c13b765c`,2163280bytes spare in the unchanged4MiB OTA partition. Delivery files `/workspace/deliverables/axeforge-gamma601-9b804e0`.
- fe7ec11 prerelease now explicitly records the recurring physical NVS failure. New image has not been tested on the user device. OTA/hardware instructions request a log at firstHOLD and70–80min later so an hourly flash retry after archive cleanup is observed. Publication is the remaining delivery step; physical NVS/24–72h validation remains open.
- Keeper fix published: https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/releases/tag/v1.4.10-PROD-9b804e0 ; publication-only https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/actions/runs/46787151315 SUCCESS, gamma compile correctly skipped. All10asset names/sizes/serverSHA256 checked before publication. Independent public BIN/manifest/SHA256SUMS download PASS:2031024bytes,9834597e88b4ab4fc9088c63c9bc1cdaab4285414ec8c1d7cd0d7ed7c13b765c,source9b804e071b19c848fe5f11c174c9cde4b1b61d2e. Physical repeated-write validation remains pending; no claim that the user's NVS is already fixed.

## First successful physical NVS result — 2026-12-02

- User diagnostic6 runs9b804e0, currentboot3459834357/ce38e1f5, uptime35083.120s (9h44m43s), software reset reason3. Current HOLD825MHz/1210mV,1642.7388GH/s,24.3566W,ASIC48.25C/VRM54.5C;primary8996accepted/17rejected/0missing/0failed;allocationFailures0.
- Real-device NVS result now successful: archivePersisted:true/error0/stageok; journalPersisted:true/error0/stageok/capacityLimited:false; savedGeneration15=RAM15; keeperA/current_config. Both V5a/b176B andcompactjournalA/B128B exist; oldmap580/map_v4148 are absent.614used/142free versus629/127 in diagnostic5. This confirms migration and subsequent saved updates on the filled device, not just the host model.
- Currentboot retained initial journal0x1105 at31.188s and telemetry/psu_not_verified at41.182s on safe525MHz. They recovered; current telemetryFaultnone and lastFaulttelemetry is historical. Two other retained events are from priorboot8850d721 and must not be interpreted as current failures.
- Last128telemetry samples cover63.5min, all825MHz/HOLD: mean1660.4013GH/s/24.5133W,ASIC48.125–51C/VRM54.5–57C,errors0–0.313%,0allocationFailures,journalstackminimum2708.64event ring contains only standby-pool churn over~5.25h; it is not a complete9.7h event history.
- Independent read-only journal review agrees. No firmware changes, build or new BIN were necessary for this result. Continue the same version/settings to24h, then72h; controlled reboot/power-cut durability has not been established by this log. Firmware source remains9b804e071b19c848fe5f11c174c9cde4b1b61d2e and the published binary is unchanged.

## Diagnostic7 HOLD recovery checkpoint — 2026-12-03

- Same9b804e0 boot reached95095.016s (~26h25m), but currentHOLD fell to687.5MHz/1150mV (~1.35TH/s). Two repeated Errors decisions demonstrably reused the previous operating point's identical ASIC counter timestamp. The original departure from825/1210 precedes the retained64events, so its initiating cause is unknown.
- Current NVS is saved/error0/generation23=23. A transient archive0x1105 occurred at88077.798s and recovered at90722.990s; no global erase is justified. The current low confirmed point was excluded from the old four-highest-GH/s archive selection.
- Preserved in-flight related changes: coherent paired ASIC counter generations across completed frequency/voltage changes; HOLD verdict/history separation and voltage-preserving recovery; bounded archive-only reevaluation; current verified point plus three other archive points; counter diagnostics and state enum metadata. V5/176B and compact journal128B layouts remain unchanged.
- This checkpoint is not a verified firmware release. Unified production preparation/profile tests are pending. User requested only related files/tests, no parallel agents/full audit, and one build after tests pass. No new BIN is claimed.
- Checkpoint303890783bc3534513cf138230be366f5ae7e50c saved and pushed before verification. Fresh production preparation passed. Actual counter producer, tuner phase and journal ASan/UBSan checks passed. Actual turbo.cpp passed with cJSON from ESP-IDF5.3.2's pinned submoduleacc76239bee01d8e9c858ae2cab296704e52d916 in a user-owned prefix; the host lacks libcjson-dev/root/sudo.
- Local SDK image setup failed before any firmware compilation: Docker could not register an ESP-IDF layer (`no space left on device`). No daemon/global cache pruning or privilege changes were attempted. A transparent workflow_dispatch hold_recovery mode runs only the related tests before one OTA build; normal full-audit defaults remain unchanged. The new focused runner validates actual Turbo GET, actual tuner/counter/journal code and source provenance.
- The complete focused runner passed in `/workspace/gamma-hold7-focused`: actual controller ASan/UBSan, strict Turbo GET schema, actual HOLD/reevaluation phase, paired-counter producer, journal/serialization and changed JavaScript syntax; production source/mirror checks passed before and after. Log `/workspace/gamma-hold7-focused.log`. Firmware compilation has not yet been attempted; one hold_recovery Actions build is authorized after these passing checks.
- Single scoped build dispatched for83fc9a953fe76ba47d58ebf78c8d8281c63e2965: https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/actions/runs/47075855038 . Remote focused tests passed; the ESP32-S3 build is running. Full suite/Deslop/browser audit steps are intentionally skipped only for this explicit mode. No parallel agents or second firmware build were started.
- Run47075855038 compiled and verified the ESP32-S3 image, but failed the targeted Cppcheck gate in newly covered miner.cpp: multi-chip median's sorted+chips bound for an AF_NUM_ASICS=1 build. No BIN from that failed run is delivered. A related source fix snapshots chips_detected once, clamps it, and explicitly bounds the median block. Any subsequent build is for this actual code change, after repeating only the focused checks; no analyzer suppression was added.
- After that guard change the focused runner passed again in `/workspace/gamma-hold7-array-bound`; log `/workspace/gamma-hold7-array-tests.log`. No unrelated audit or agents were run. The next scoped build is for the changed miner code, not a rerun of an unchanged failed source.
- Final changed sourcea30e9e5bc6f6ed9f5000c08d1ffe7eb30bdaa21c passed scoped run https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/actions/runs/47077315884 : focused ASan/UBSan/API/phase/counter/journal checks, one build of the changed source, ESP-IDF5.3.2 ESP32-S3 image/partition checks, targeted Cppcheck5modules, provenance and source packaging. Full suite/Deslop/browser audit were not run. In total the earlier source was compiled once and rejected by targeted analysis; only after the actual guard change was the final source compiled. No unchanged build was rerun.
- Independently downloaded final OTA+Source and validated ESP image, complete prepared-source/compiler-input hashes, manifest and exact file set. Image1.4.10-PROD-a30e9e5,2039248bytes, SHA256 `3d00b26ac49869076f8bc041d1d85e8114fab7ed748b897d5d3b92b7a9d58ebd`,2155056bytes spare in unchanged4MiB OTA partition. Files: `/workspace/deliverables/axeforge-gamma601-a30e9e5/ota`; source ZIP and verification JSON are in its parent directory. No image from failedrun47075855038 is delivered.
- HOLD-only work is complete for available scoped checks. The new image is a device-test candidate, not a physical stability claim. Code, checkpoint and results are saved in GitHub; no new full-audit release publication is claimed.

## Diagnostic8: recovery on installed HOLD candidate — 2026-12-04

- Installeda30e9e5, currentboot663902437,uptime22274.455s (6h11m14s),software reset3. Current HOLD requests838MHz, effectivePLL837.5MHz/1210mV,1639.6882GH/s/24.7332W,ASIC48.5C/VRM55.5C. Latest confirmed838/1210 is first in the exported archive and saved in this session.
- One current-boot Telemetry/hash_counter_stale event at20818.720s caused safe525/1150, bounded backoff, RESTORE to837.5/1210 at20980.139s, full420s VERIFY and HOLD21400.270s. Total fault-to-HOLD581.550s; most of this was mining at restored frequency during VERIFY, not total downtime. The retry epoch reset after600s healthyHOLD; currentattempt/retry0 andcurrenttelemetryFaultnone.
- The fault's journal snapshot already shows hashCounterAgeMs0 with general/power age221ms. The check and event snapshot are not atomic, so this log alone cannot establish an actual10s UART outage, its cause or a hardware defect. No timeout weakening or code change was inferred from this one event.
- Current paired counters are valid/known/nontransitioning, pointGeneration4=sampleGeneration4,sampleAge4098ms. After latestHOLD,29samples average1652.211GH/s/24.6799W,errors0.0983–0.857%,allocationFailures0,journalstackminimum2788. Current latestHOLD is874.185s (~14m34s), not6h of uninterruptedHOLD.
- NVS currently all0/ok,archive/journalPersistedtrue,savedGeneration33=RAM33,keeperA/current_config,614used/142free,bothV5/bothcompactslots present. Older NVS/OTA critical events have differentbootIds and are not current errors. Activepool0:5616accepted/12rejected/0missing/0failed; retained pool1 reconnects concern standbywork0.
- This provides device evidence of safe telemetry recovery and restored performance, while24–72h stability is still open. Continue the same image/settings to24h. Only reports were updated; no agents, firmware changes, audits or rebuilds were run for diagnostic8.

## Diagnostic9: timestamp race in HOLD — 2026-12-05

- Initial git status/diff were clean. Same boot663902437 reached25h25m19s; this is reboot-free uptime, not uninterrupted HOLD. Current825MHz/1220mV,1.633TH/s,24.23W,ASIC45.5C/VRM51.5C; latest HOLD47m49s. Archive/journal persisted, errors0, generations39/39. Primary23510accepted/39rejected/8missing/2failed; backup5accepted. Only the retained window is available.
- A second hash_counter_stale event at15h00m08.985s again has hashCounterAgeMs0. The snapshot alone cannot establish cause, but source inspection found a reproducible ordering defect: fresh() sampled now before loading concurrently published timestamps, allowing unsigned age underflow. Read timestamps first; no timeout relaxation, synthetic timestamp or NVS/settings change.
- Separate real protection events were retained: network recovery,5.1603% ASIC errors during VERIFY, and25.6523W at875/1220 exceeding25.5W software budget. The latter recovered through850/1220 to825/1220, completed420s VERIFY and returned to HOLD. No voltage collapse to1150mV.
- Added six deterministic producer-interleaving checks for hash/general timestamps, normal ticks and32-bit millisecond wrap. Focused `scripts/test_hold.sh /workspace/gamma-hold9-cached` passed: actual-controller ASan/UBSan, strict API schema, production phase/HOLD, actual counter producer, journal regression, JavaScript syntax and source mirror verification. Negative control compiled the same controller/tests with only the former clock ordering restored in memory: it aborted at the new freshness assertion, as expected. Test log: `/workspace/hold9-focused.log`.
- Clean upstream preparation failed: `https://github.com/IsSasoriDev/AxeForge.git`, tagv1.4.10, returns Repository not found; GitHub API also returns404. Tests used a fresh clone of the existing local tag, commit`e84c651c36a4b5f91c537577704245ded032592d`, through a process-local Git URL rewrite; all patches were then reapplied through the standard prepare script. No checkout or preparation script was changed to conceal the outage.
- OTA build is blocked by that unavailable upstream dependency; no Actions build was launched to repeat the known checkout failure, and no new BIN is claimed. Existing verified image remainsa30e9e5. Scope remains HOLD/recovery only; no agents, full audit, firmware settings or NVS changes.

## Restore pinned preparation for diagnostic9 OTA — 2026-12-05

- Resumed from clean67129c4. Added a2,180,649-byte pristine bare shallow cache of originalv1.4.10/e84c651, SHA256`a0d963989250ac48cd881cba2874ae8beaa82d9fa66daeedbaf4b4ac636b9122`. Export uses original Git objects, not a previously patched tree; Git fsck passed. Original LICENSE remains in the source tree. No remote credentials, hooks or reflogs are included.
- The sole prepare path now checks cache SHA256/Git integrity, clones locally, then runs the original clean-tree/exact-commit checks and all existing patches. Cache bytes and upstream commit/tree are recorded by provenance. Firmware changes remain only the diagnostic9 freshness-order fix; no NVS or partition changes.
- Standard fresh preparation passed without the process-local URL rewrite or remote upstream access. Corrupted-cache fault injection was rejected before clone/apply. Focused ASan/UBSan/API/phase/counter/journal/JS/provenance checks passed locally (`/workspace/hold9-offline-tests.log`). Comparing prepared hashes against the delivereda30e9e5 changes exactly`main/core/turbo.cpp` and`version.txt`; the cache did not alter unrelated firmware.
- Source`aaa4a10714a6355366c56d350a2834a4cca89b5f` pushed. One scoped build passed: https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/actions/runs/47487061166 . Actions preparation/focused tests, ESP-IDF5.3.2 ESP32-S3 build, target Cppcheck and OTA/source verification all succeeded. No parallel agents, full audits or repeated firmware builds.
- Independently downloaded OTA15919225602 and Source15918946613 through the GitHub connector after direct CLI blob download returned403. Trusted local validation checked ESP image, exact source/manifest identity,292prepared hashes and1549resolved compiler inputs. Version`1.4.10-PROD-aaa4a10`, buildUTC2026-12-05T06:08:19Z,2,039,232bytes, unchanged4MiB OTA partition (2,155,072bytes spare), SHA256`40f19fdf4e402389a1abdafb700711cb77f426603c3fcc0fa9eaa1063f6994d0`.
- Deliverables: `/workspace/deliverables/axeforge-gamma601-aaa4a10/ota` (BIN/checksums/manifest), sibling`source` and`artifact-verification.json`. README/current candidate and OTA/24–72h instructions updated. No public Release is claimed: existing publication gates require full audits, intentionally outside this scoped run. Physical validation of the new timing fix is pending; existing device logs belong toa30e9e5.

## Diagnostic10: installed timing fix, 13h field observation — 2026-12-06

- Initial status/diff clean at e66ab0a. Installed`1.4.10-PROD-aaa4a10`; device ELF SHA256`2bb96cc363339bc5a714f7329fbc43170644cb940667bdc63ace9f0e36b5e093` exactly matches the app descriptor in the independently verified delivered BIN. Current boot1546578600,software reset3,uptime46828.361s (13h00m28s).
- Current HOLD825MHz/1220mV,1678.0991GH/s,24.2667W,ASIC45.75C/VRM51.75C,VIN5.1016V. Completed point unchanged since236.022s (12h56m32s),paired generations2/2,valid/nontransitioning,counter age2.524s. All128 retained telemetry samples cover63m30s in phaseLocked/HOLD: mean1660.3441GH/s/24.1121W,ASIC43.5–45.625C/VRM49–51.75C,errors0–0.3925% (mean0.1161%),allocationFailures0,journal stack minimum2788. This does not establish13h of uninterrupted HOLD or prove absence of memory leaks.
- No hash_counter_stale is present in retained events/critical snapshots. The sole retained current-boot critical event is startup`psu_not_verified` at73.210s on525/1150; later recovery reached the current point. PresenttelemetryFaultnone,reasonCode0,retry/attempt0;lastFaulttelemetry is history. Other retained power/OTA events belong to previousboot663902437; the historical upload_rejected record is not evidence that the current image failed to install.
- NVS current errors0,archive/journalPersistedtrue,savedGeneration45=RAM45,keepercurrent_config,bothV5/bothcompact slots present,614used/142free. Mainpool12243accepted/19rejected (~0.155%),missingReplies0/failedSubmissions0. All64 RAM events in the retained~5h window are32 disconnect/reconnect pairs for idle backup pool1 (work0), not primary pool0; no tuner transitions are retained there. Older events have been overwritten, so a whole-uptime network/fault history is unavailable.
- Field evidence supports continuing the same candidate/settings to24/48/72h. Only these reports were updated; no firmware changes, agents, new test runs, full audit or build for diagnostic10. No physical sensor/power fault injection was performed.

## Diagnostic11: network status misclassified as fatal Supply — 2026-12-07

- Initial git status/diff clean at69008e4. Same installedaaa4a10/boot1546578600 reached48h19m34s. A prior network failure recovered through RESTORE/full420s VERIFY toHOLD825/1210 at168712.941s. At171862.959s another network failure lowered safely to525/1150. Monitor changed Mining(4)->Connecting(3) at171892.687s;79ms later preflight returnedSupply and latchedFatalLockout. Network returned at171899.687s and primary reconnected at171908.688s, but the tuner remained525/1150 for the final~35min.
- Source root cause: health() returnedSupply for every non-Mining status, so the existing waiting branch promoted normal Connecting to a nonrecoverable hardware latch. Captured values at the latch wereVIN5.2031V,IIN3.0541A,15.8909W,ASIC31.5C/VRM36C; this transition does not establish a physical PSU failure. Actual board-off/Fault/Overheat paths remain blocking.
- Scoped fix admits Connecting/NoWifi/SetupAP into the existing sensor/electrical checks, then returnsNetwork until Mining and Stratum readiness. It never makesNetwork a healthy preflight or clears a hardware/user latch. Native fixtures now copy the actual production SysStatus enum; added actual-controller/policy outage/recovery and simultaneous hardware-fault tests. Existing RecoveryPolicy tests added to the focused runner.
- Current archive persisted/error0; earlier42h capacity4357 recovered. Flash journal has a valid copy,error0,generation56/57 pending within the hourly checkpoint interval; this is not current write failure. No repeated race-style hash_counter_stale is established; the later stale snapshot has a real17570ms counter age during the network outage, not age0.
- First scoped run stopped on an incorrect new fixture assumption: internalfatal_reason also stores transient Network phase cancellation. The actual Network reason/WaitNetwork transition had passed. Replaced that assertion with the public recovery snapshot state; backoff/sample/hardware-latch expectations remain. Fresh final sourcecd3002a passed the scoped ASan/UBSan/controller/API/RecoveryPolicy/phase/counter/journal/JS/provenance checks (`/workspace/network11-final-tests.log`). Negative control compiled the same controller/tests with only the old non-Mining gate restored in memory; it aborted on the new Network classification assertion as expected.
- Prepared-source comparison againstaaa4a10 changes only`main/core/turbo.cpp` and`version.txt`. Source`cd3002a524aa17cd65faef41c63a0419d99e69c5` pushed; one scoped Actions run passed: https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/actions/runs/47818668926 . CI profile/preparation, ESP-IDF5.3.2 ESP32-S3 build, target Cppcheck and OTA/source verification succeeded. Neither checkpointc422695 nor unchanged firmware was built. No parallel agents or broad audit; no unrelated firmware, partition or NVS changes.
- Independently downloaded OTA16060110545/Source16060070238 through the GitHub connector. Trusted local validation checked ESP image, SHA256, exact manifest/source identity and compiled input manifest (292prepared/1549resolved entries). Version`1.4.10-PROD-cd3002a`,buildUTC2026-12-07T12:21:25Z,2,039,248bytes,2,155,056bytes spare in unchanged4MiB OTA; SHA256`695148cdb627592ec2c76558890874553d21937fa0ad286867559e5a92469cd9`.
- BIN/checksums/manifest: `/workspace/deliverables/axeforge-gamma601-cd3002a/ota`; sibling`source` and`artifact-verification.json`. Candidate links, OTA guide and a60–90s network-outage physical test updated. Full-audit Release publication was not attempted; Actions artifacts are the delivery. Physical validation of the new recovery fix is pending; diagnostic11 belongs to the precedingaaa4a10 image.

## Diagnostic12: 6d11h uptime and automatic fallback — 2026-12-14

- Previous local checkout was unavailable; recovered the authorized branch from GitHub, clean at7e545c2. Re-downloaded the existing OTA artifact16060110545; BIN SHA256 is still`695148cdb627592ec2c76558890874553d21937fa0ad286867559e5a92469cd9`. Device ELF SHA256`ceee1d5a75a423da977315d46c0a54ffe5c96a5a237c0ff222c5d30fff469b1f` matches the deliveredcd3002a app descriptor exactly.
- Boot1583724050/software reset3,uptime558673.426s (6d11h11m13s). Current requested813/effectivePLL812.5MHz,1220mV,1615.8208GH/s,23.2227W,ASIC40.25C/VRM43.75C,VIN5.125V. Point unchanged50h18m09.746s; last retained return toHOLD at378003.754s is50h11m09.672s before export. CurrentReasonNone,telemetryFaultnone,retry/attempt0;lastFaulterrors is historical. Paired counters91/91,valid/nontransitioning,age1.130s.
- All128 samples over63m30.395s areLocked/HOLD. Mean1570.9846GH/s/22.7321W,errors mean0.6672%/peak1.5017% (current0.0516%),ASIC33.375–40.75C/VRM35.75–43.5C. Error rates remain a performance concern; the file does not establish a hardware defect or warrant forcing a historical higher point. AllocationFailures0,taskCount30,journal stack minimum2708; these counters do not prove absence of leaks.
- Retained recovery evidence:875/1220 exceeded the25.5W software budget at25.6903W, then837.5/1220 passed420s VERIFY/HOLD. A later safe reevaluation of837.5/1220 failed with1.5376% errors; the controller restored812.5/1220, completed another420s VERIFY and returned toHOLD. No525MHz/FatalLockout stall is present in this retained sequence.
- Recurring archive4357/0x1105 remains a known limitation:321536.590s failure recovered at322918.642s (23m02.052s);365162.338s failure recovered at365222.347s (60.009s). Mining continued inHOLD while persistence retried. Currentarchive/journalPersistedtrue,errors0,generations70/70,keepercurrent_config,bothV5/bothcompact copies present,614used/142free. This is successful recovery from capacity errors, not proof that the capacity problem is eliminated.
- Primary138981accepted/253rejected (~0.1817%),24missing/5failed; backup21accepted,32missing/6failed,currentlyidle. Retained64 events span319179.519–378004.558s; they do not contain a complete Connecting/outage/reconnection test chain or the whole6-day history. Controlled router-restart recovery cannot be certified from this file alone. The field observation exceeds72h uptime, not72h uninterruptedHOLD.
- Updated reports/current-candidate field status only. No firmware changes, agents, test suites or builds for diagnostic12. Continue normal AUTO operation; track ASIC error trends and recurringNVS capacity failures. A controlled60–90s network interruption remains the direct physical regression for diagnostic11.
