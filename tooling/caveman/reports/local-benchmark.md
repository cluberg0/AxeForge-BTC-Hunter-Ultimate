# Local Caveman reference token benchmark

2026-12-01T03:20:20.297035+00:00

Independent **tiktoken 0.12.0 / o200k_base** counts; these are not measured GPT-6 billing or cost savings.
Output includes complete stdout plus complete stderr, metadata and recovery references. Negative values mean expansion.

| Case | Input tokens | Output tokens | Savings | Exit | Raw byte exact |
|---|---:|---:|---:|---:|---|
| adapter logs: native regression | 3,120 | 3,675 | -17.79% | 0 | True |
| adapter logs: actual build | 61,388 | 73,796 | -20.21% | 0 | True |
| adapter JSON: full manifest | 105,716 | 100,105 | 5.31% | 0 | True |
| adapter JSON: manifest key projection | 105,716 | 159 | 99.85% | 0 | True |
| adapter tests: native regression | 3,120 | 2,553 | 18.17% | 0 | True |
| adapter command: controlled exit 7 | 734 | 331 | 54.90% | 7 | True |
| Read Less: build.log (auto) | 61,388 | 61,424 | -0.06% | 0 | n/a |
| Read Less: build-manifest.json (auto) | 105,716 | 105,752 | -0.03% | 0 | n/a |
| Read Less: build.log (--type log) | 61,388 | 46,833 | 23.71% | 0 | True |
| Read Less: build.log (shrink --file) | 61,388 | 45,864 | 25.29% | 0 | True |
| Blocks: registered json-peek fixture | 177 | 206 | -16.38% | 0 | n/a |
| Browse: preverified Pricing query | 216,577 | 89 | 99.96% | 0 | n/a |

## Interpretation

- o200k_base is a named reference encoding; GPT-6 billed tokens and monetary savings were not measured.
- JSON minification removes insignificant whitespace; raw recovery, not minification alone, restores original formatting bytes.
- Exact-line RLE is reversible but JSON envelopes can expand ordinary logs; negative savings are reported.
- Tests and command displays are projections with complete raw recovery; their displayed details are selected or collapsed.
- Manifest --keys and Blocks json-peek select or truncate information; their ratios are not lossless compression ratios.
- Read Less ratios measure compressed views. Successful byte-exact CCR retrieval does not prove every fact remains visible in the compressed view.
- Browse is a separately verified local HTTP fixture; its query-filtered ratio is not a general compression benchmark.
- Controlled exit-7 command is a functional guard, not a representative production savings workload.
- Recovery retrieval reintroduces original tokens when used; retrieval cost, surrounding prompts, remote APIs and live agent integration were not measured.
- Private recovery stores persist outside Git at /workspace/caveman-metrics/benchmark-state; keep them private and delete when no longer needed.
- All benchmark CLI calls inherited network isolation and privacy environment. No packet capture was taken; the namespace had no external network path.

Waste Fixes: Local analysis only; no measurable live-history token savings established. No implementation or cache warming requested.

The JSON report records fixture hashes, exact commands, separate stdout/stderr counts, native metadata, retrieval checks, network evidence and runtime identity.
