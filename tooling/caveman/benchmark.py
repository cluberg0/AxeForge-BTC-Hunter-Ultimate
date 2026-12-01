#!/usr/bin/env python3
"""Measure local output with independent o200k_base BPE counts, offline.

Install requirements-metrics.txt in a user-local venv and prewarm tiktoken's
static encoding cache BEFORE entering the isolated namespace. Example:
  unshare -Urn -- /path/to/venv/bin/python tooling/caveman/benchmark.py \
    --native-log /path/to/native.log --manifest /path/to/build-manifest.json \
    --build-log /path/to/build.log --cli /path/to/caveman \
    --engine /path/to/caveman-engine --proxy /path/to/caveman-proxy \
    --blocks /path/to/caveman-blocks \
    --state-dir /private/path/benchmark-state

These are reference encoding counts, NOT measured GPT-6 billing or monetary
savings. Every displayed stdout byte and every stderr byte is counted, including
metadata and recovery references. Negative savings are retained. No model,
provider proxy, agent wrapper, or external network is used.
"""

import argparse
import base64
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import socket
import subprocess
import sys

import tiktoken


ROOT = Path(__file__).resolve().parents[2]
PRIVACY = {"DO_NOT_TRACK": "1", "CAVEMAN_TELEMETRY": "0", "CAVEMAN_CACHE_WARM": "off"}
ENCODING_SHA256 = "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def run(argv, env, data=None):
    return subprocess.run([str(arg) for arg in argv], input=data, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, cwd=ROOT, env=env, timeout=60, check=False)


def network_evidence():
    interfaces = [name for _, name in socket.if_nameindex()]
    ipv4 = Path("/proc/net/route").read_text().splitlines()[1:]
    ipv6 = Path("/proc/net/ipv6_route").read_text().splitlines()
    # Linux lists unusable loopback rejects in ipv6_route even with no routes.
    external_v6 = [line for line in ipv6 if line.split()[-1] != "lo"]
    if interfaces != ["lo"] or ipv4 or external_v6:
        raise RuntimeError("run under unshare -Urn: only loopback and no external routes are allowed")
    return {"namespace": os.readlink("/proc/self/ns/net"), "interfaces": interfaces,
            "ipv4_routes": ipv4, "ipv6_nonloopback_routes": external_v6,
            "isolation": "fresh user/network namespace; no external network path"}


def decode_runs(records):
    return b"".join((item["line"].encode() if "line" in item else
                     base64.b64decode(item["base64"], validate=True)) * item["count"]
                    for item in records)


def parsed_json(data):
    # Compare member order, duplicate members, exact integers and decimal values.
    return json.loads(data, object_pairs_hook=list, parse_float=Decimal)


class Metrics:
    def __init__(self, env):
        self.env = env
        if importlib.metadata.version("tiktoken") != "0.12.0":
            raise RuntimeError("metrics requires tiktoken==0.12.0")
        self.encoder = tiktoken.get_encoding("o200k_base")
        self.rows = []

    def count(self, data):
        return len(self.encoder.encode(data.decode("utf-8", errors="strict"), disallowed_special=()))

    def add(self, name, source, result, **extra):
        before = self.count(source)
        out = self.count(result.stdout)
        err = self.count(result.stderr)
        row = {"case": name, "input_bytes": len(source), "input_sha256": sha(source),
               "input_tokens": before, "stdout_bytes": len(result.stdout),
               "stdout_sha256": sha(result.stdout), "stdout_tokens": out,
               "stderr_bytes": len(result.stderr), "stderr_tokens": err,
               "output_tokens": out + err,
               "savings_percent": round((1 - (out + err) / before) * 100, 4) if before else None,
               "exit_code": result.returncode, **extra}
        self.rows.append(row)
        return row


def adapter_case(metrics, args, name, mode, path, extra=()):
    source = path.read_bytes()
    argv = [sys.executable, ROOT / "tooling/caveman/compact.py", mode, path,
            "--cache-dir", args.state_dir / "raw", *extra]
    result = run(argv, metrics.env)
    report = json.loads(result.stdout)
    raw = report["raw"]
    restored = run([sys.executable, ROOT / "tooling/caveman/compact.py", "retrieve",
                    raw["path"], "--sha256", raw["sha256"]], metrics.env)
    exact = restored.returncode == 0 and restored.stdout == source and raw["sha256"] == sha(source)
    checks = {"raw_retrieve_exit_code": restored.returncode, "raw_byte_exact": exact,
              "raw_sha256_matches": raw["sha256"] == sha(source)}
    if mode == "logs":
        checks["display_rle_byte_exact"] = decode_runs(report["runs"]) == source
    elif mode == "json" and not extra:
        checks["json_value_matches"] = dict(parsed_json(result.stdout))["value"] == parsed_json(source)
    elif mode == "tests":
        retained = decode_runs(report["retained"])
        diagnostics = [line for line in source.splitlines(keepends=True) if line.startswith(b"API_JSON ")]
        checks["api_diagnostics_retained"] = all(line in retained for line in diagnostics)
        checks["passing_fixture_not_marked_failed"] = report["failure_lines"] == 0 and result.returncode == 0
    assert all(value for key, value in checks.items() if key != "raw_retrieve_exit_code"), checks
    assert result.returncode in (0, 1) and not result.stderr, result.stderr.decode()
    return metrics.add(name, source, result, source_path=str(path), command=list(map(str, argv)),
                       category="projection with byte-exact raw recovery" if extra or mode == "tests"
                       else "lossless JSON minification with raw recovery" if mode == "json"
                       else "lossless exact-line RLE with raw recovery",
                       metadata={key: report[key] for key in report if key not in
                                 ("runs", "retained", "value")}, checks=checks)


def command_case(metrics, args):
    script = ("import sys\nfor i in range(120): print('status: controlled command fixture')\n"
              "print(sys.argv[1])\nprint('ERROR: deliberate exit 7', file=sys.stderr)\nsys.exit(7)")
    literal = "literal;$(not-a-shell)"
    source = ("status: controlled command fixture\n" * 120 + literal +
              "\nERROR: deliberate exit 7\n").encode()
    argv = [sys.executable, ROOT / "tooling/caveman/compact.py", "command",
            "--cache-dir", args.state_dir / "raw", "--max-display-lines", "6", "--",
            sys.executable, "-u", "-c", script, literal]
    result = run(argv, metrics.env)
    report = json.loads(result.stdout)
    raw = report["raw"]
    restored = run([sys.executable, ROOT / "tooling/caveman/compact.py", "retrieve",
                    raw["path"], "--sha256", raw["sha256"]], metrics.env)
    checks = {"exit_7_preserved": result.returncode == report["returncode"] == 7,
              "failed_status": report["status"] == "failed" and not report["success"],
              "error_visible": b"ERROR: deliberate exit 7" in result.stdout,
              "capture_complete": report["capture_complete"],
              "raw_retrieve_exit_code": restored.returncode,
              "raw_byte_exact": restored.stdout == source,
              "raw_sha256_matches": raw["sha256"] == sha(source),
              "literal_argument_preserved": literal.encode() in restored.stdout}
    assert restored.returncode == 0 and all(value for key, value in checks.items()
                                          if key != "raw_retrieve_exit_code"), checks
    metrics.add("adapter command: controlled exit 7", source, result,
                category="controlled functional fixture; display projection with raw recovery",
                command=list(map(str, argv)), metadata=report, checks=checks)


def native_case(metrics, args, path, forced_type=None, shrink=False):
    source = path.read_bytes()
    argv = [args.cli, "tools", "shrink", "--file", path] if shrink else [args.cli, "tools", "compress"]
    if forced_type:
        argv.extend(("--type", forced_type))
    result = run(argv, metrics.env, None if shrink else source)
    metadata = json.loads(result.stderr)
    assert result.returncode == 0, metadata
    handle = metadata.get("recovery_handle")
    checks = {"recovery_handle_emitted": bool(handle)}
    if handle:
        restored = run([args.cli, "tools", "retrieve", handle], metrics.env)
        checks.update(raw_retrieve_exit_code=restored.returncode,
                      raw_byte_exact=restored.returncode == 0 and restored.stdout == source,
                      retrieved_sha256=sha(restored.stdout))
        assert checks["raw_byte_exact"], checks
    else:
        checks["stdout_is_original"] = result.stdout == source
        assert checks["stdout_is_original"], "changed native output without a recoverable handle"
    label = "Read Less: " + path.name + (" (shrink --file)" if shrink else
             " (--type " + forced_type + ")" if forced_type else " (auto)")
    metrics.add(label, source, result, source_path=str(path),
                command=list(map(str, argv)), metadata=metadata, checks=checks,
                category="native compressed view; semantic completeness not established")


def blocks_case(metrics, args):
    path = ROOT / ".blocks/fixtures/json-peek/sample.json"
    source = path.read_bytes()
    argv = [args.blocks, "run", "json-peek", "--path", path.relative_to(ROOT), "--depth", "2"]
    result = run(argv, metrics.env)
    metadata = json.loads(result.stdout)
    assert result.returncode == 0 and path.read_bytes() == source, metadata
    metrics.add("Blocks: registered json-peek fixture", source, result, source_path=str(path),
                command=list(map(str, argv)), category="shape/sample projection; not lossless",
                metadata=metadata, checks={"source_unchanged": True,
                                           "no_recovery_guarantee": True})


def browse_evidence(metrics, path):
    if path is None:
        return {"available": False, "limitation": "No preverified Browse fixture supplied."}
    evidence = json.loads(path.read_text())
    fixture_dir = path.parent / "loopback-http"
    recovered = (fixture_dir / "recover.stdout").read_bytes()
    snapshot = (fixture_dir / "snapshot.stdout").read_bytes()
    stderr = (fixture_dir / "snapshot.stderr").read_bytes()
    status = int((fixture_dir / "snapshot.status").read_text())
    result = subprocess.CompletedProcess([], status, snapshot, stderr)
    row = metrics.add("Browse: preverified Pricing query", recovered, result,
                      category="query-filtered AX-tree projection; NOT general compression",
                      metadata=json.loads(snapshot),
                      checks={"recovered_tree_contains_plan_200": b"Plan 200" in recovered},
                      source_evidence=str(path))
    return {"available": True, "verified_functionally": evidence["functional_verified"],
            "source_evidence": str(path), "transport": evidence["transport"],
            "independent_reference_tokens": row["input_tokens"],
            "complete_snapshot_tokens": row["output_tokens"],
            "limitations": evidence["limitations"] + [
                "Retokenized prior artifacts; Browse was not rerun by this benchmark.",
                "Source is the recovered AX tree, not HTML or independent precapture bytes.",
                "Query selection omits page content; this ratio cannot establish general compression savings."]}


def markdown(report):
    lines = ["# Local Caveman reference token benchmark", "", report["generated_at"], "",
             "Independent **tiktoken 0.12.0 / o200k_base** counts; these are not measured GPT-6 billing or cost savings.",
             "Output includes complete stdout plus complete stderr, metadata and recovery references. Negative values mean expansion.", "",
             "| Case | Input tokens | Output tokens | Savings | Exit | Raw byte exact |",
             "|---|---:|---:|---:|---:|---|"]
    for row in report["cases"]:
        exact = row.get("checks", {}).get("raw_byte_exact", "n/a")
        lines.append(f"| {row['case']} | {row['input_tokens']:,} | {row['output_tokens']:,} | "
                     f"{row['savings_percent']:.2f}% | {row['exit_code']} | {exact} |")
    lines.extend(["", "## Interpretation", ""] + ["- " + item for item in report["limitations"]])
    lines.extend(["", "Waste Fixes: " + report["waste_fixes"]["conclusion"], "",
                  "The JSON report records fixture hashes, exact commands, separate stdout/stderr counts, native metadata, retrieval checks, network evidence and runtime identity.", ""])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("native-log", "manifest", "build-log", "cli", "engine", "proxy", "blocks", "state-dir"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--browse-evidence", type=Path)
    parser.add_argument("--prior-attempts", type=Path, help="optional recorded earlier attempts; evidence only")
    parser.add_argument("--output", type=Path, default=ROOT / "tooling/caveman/reports/local-benchmark.json")
    args = parser.parse_args()
    network = network_evidence()
    args.state_dir = args.state_dir.resolve()
    if args.state_dir == ROOT or ROOT in args.state_dir.parents:
        raise RuntimeError("private recovery state must be outside the repository")
    args.state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    args.state_dir.chmod(0o700)
    env = {**os.environ, **PRIVACY, "CAVEMAN_HOME": str(args.state_dir / "native-home"),
           "CAVEMAN_ENGINE_BIN": str(args.engine), "CAVEMAN_PROXY_BIN": str(args.proxy)}
    metrics = Metrics(env)
    version = run([args.cli, "--version"], env)
    engine_version = run([args.engine, "version", "--json"], env)
    assert version.returncode == engine_version.returncode == 0
    adapter_case(metrics, args, "adapter logs: native regression", "logs", args.native_log)
    adapter_case(metrics, args, "adapter logs: actual build", "logs", args.build_log)
    adapter_case(metrics, args, "adapter JSON: full manifest", "json", args.manifest)
    adapter_case(metrics, args, "adapter JSON: manifest key projection", "json", args.manifest,
                 ("--keys", "artifact", "commit", "imageSize"))
    adapter_case(metrics, args, "adapter tests: native regression", "tests", args.native_log)
    command_case(metrics, args)
    native_case(metrics, args, args.build_log)
    native_case(metrics, args, args.manifest)
    native_case(metrics, args, args.build_log, "log")
    native_case(metrics, args, args.build_log, shrink=True)
    blocks_case(metrics, args)
    browse = browse_evidence(metrics, args.browse_evidence)
    learn_argv = [args.cli, "learn", "--plain", "--no-remember", "--sources", "codex", "--since", "7d"]
    learn = run(learn_argv, env)
    report = {"schema_version": 1, "generated_at": datetime.now(timezone.utc).isoformat(),
              "tokenizer": {"implementation": "tiktoken", "version": "0.12.0", "encoding": "o200k_base",
                            "encoding_sha256": ENCODING_SHA256,
                            "encoding_cache_prewarmed_outside_namespace": True,
                            "encoding_static_mirror": "https://raw.githubusercontent.com/zurawiki/tiktoken-rs/main/tiktoken-rs/assets/o200k_base.tiktoken",
                            "billing_measurement": False},
              "measurement": "input bytes vs sum of independent BPE counts for entire stdout and stderr; no byte/character token estimate",
              "network": network, "privacy_env": PRIVACY,
              "reproduction": {"argv": ["unshare", "-Urn", "--", sys.executable, *sys.argv],
                               "environment": {key: env[key] for key in (*PRIVACY, "TIKTOKEN_CACHE_DIR") if key in env}},
              "runtime": {"cli": json.loads(version.stdout), "engine": json.loads(engine_version.stdout),
                          "cli_path": str(args.cli), "engine_path": str(args.engine),
                          "proxy_path": str(args.proxy),
                          "engine_sha256": sha(args.engine.read_bytes()),
                          "adapter_sha256": sha((ROOT / "tooling/caveman/compact.py").read_bytes()),
                          "blocks_sha256": sha(args.blocks.read_bytes())},
              "cases": metrics.rows, "browse": browse,
              "prior_attempts": json.loads(args.prior_attempts.read_text()) if args.prior_attempts else [],
              "waste_fixes": {"command": list(map(str, learn_argv)), "exit_code": learn.returncode,
                              "stdout": learn.stdout.decode(), "stderr": learn.stderr.decode(),
                              "observed_session_count": 0 if b"sessions found: none" in learn.stderr else None,
                              "conclusion": "Local analysis only; no measurable live-history token savings established. No implementation or cache warming requested."},
              "limitations": [
                  "o200k_base is a named reference encoding; GPT-6 billed tokens and monetary savings were not measured.",
                  "JSON minification removes insignificant whitespace; raw recovery, not minification alone, restores original formatting bytes.",
                  "Exact-line RLE is reversible but JSON envelopes can expand ordinary logs; negative savings are reported.",
                  "Tests and command displays are projections with complete raw recovery; their displayed details are selected or collapsed.",
                  "Manifest --keys and Blocks json-peek select or truncate information; their ratios are not lossless compression ratios.",
                  "Read Less ratios measure compressed views. Successful byte-exact CCR retrieval does not prove every fact remains visible in the compressed view.",
                  "Browse is a separately verified local HTTP fixture; its query-filtered ratio is not a general compression benchmark.",
                  "Controlled exit-7 command is a functional guard, not a representative production savings workload.",
                  "Recovery retrieval reintroduces original tokens when used; retrieval cost, surrounding prompts, remote APIs and live agent integration were not measured.",
                  "Private recovery stores persist outside Git at " + str(args.state_dir) + "; keep them private and delete when no longer needed.",
                  "All benchmark CLI calls inherited network isolation and privacy environment. No packet capture was taken; the namespace had no external network path."]}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    args.output.with_suffix(".md").write_text(markdown(report))
    print(json.dumps({"report": str(args.output), "cases": len(metrics.rows),
                      "raw_recovery_checks_passed": True, "waste_fixes_exit_code": learn.returncode}))
    return 0 if learn.returncode == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
