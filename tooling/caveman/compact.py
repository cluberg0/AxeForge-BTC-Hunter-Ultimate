#!/usr/bin/env python3
"""Local, stdlib-only compaction with a byte-exact private recovery copy.

Examples:
  python3 compact.py logs build.log
  python3 compact.py json response.json --keys id status
  python3 compact.py tests test.log
  python3 compact.py command --max-display-lines 40 -- python3 -m unittest
  python3 compact.py retrieve /path/from/raw/reference --output original.log

This is a local fallback, not the official Caveman engine. Command arguments are
passed directly to subprocess, without a shell. Commands receive no stdin.
Capture streams to disk; --max-capture-bytes is an optional, explicit hard limit
that terminates the process group and marks the capture incomplete.
"""

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile


FAILURE = re.compile(
    rb"(?:^\s*(?:\[[^\]\r\n]*\]\s*)*(?:FAIL(?:ED|URE|URES)?|ERRORS?|FATAL|PANIC|not ok)(?=[:\s]|$)"
    rb"|^\s*Traceback \(most recent call last\):"
    rb"|^\s*(?:[\w.]+(?:Error|Exception)|Exception in\b|Segmentation fault\b)(?=[:\s]|$)"
    rb"|^test\S.* \.\.\. (?:FAIL|ERROR)$|^\S+::\S+\s+FAILED(?:\s|$)"
    rb"|^make(?:\[\d+\])?: \*\*\*|:\s*(?:fatal\s+)?error:)", re.I
)
FAILURE_TOTAL = re.compile(rb"\b(\d+)\s+(?:failed|failures?|errors?)\b", re.I)
FAILURE_KEY_COUNT = re.compile(rb"\b(?:failures?|errors?)\s*[:=]\s*(\d+)\b", re.I)
ZERO_FAILURE_TOTAL = re.compile(
    rb"\b(?:0\s+(?:failed|failures?|errors?)|(?:failures?|errors?)\s*[:=]\s*0)\b", re.I
)
WARNING = re.compile(rb"\bwarn(?:ing|ings)?\b", re.I)
PASS_LINE = re.compile(
    rb"^(?:PASS(?:ED)?(?:\s*:\s*|\s+).+|test\S.* \.\.\. ok|"
    rb"ok [0-9]+(?: - .*)?|\S+::\S+ PASSED(?:\s+\[\s*[0-9]+%\])?)$"
)
PASS_SUMMARY = re.compile(rb"^\s*(\d+) passed(?: in .+)?\s*$")
PASS_SUFFIX = re.compile(rb"^.+\sPASS(?:;.*)?$")
MAX_PREVIEW_LINE_BYTES = 4096


def _private_file(cache_dir=None):
    if cache_dir is None:
        base = Path(os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache")))
        directory = base / "caveman-local" / "raw"
    else:
        directory = Path(cache_dir)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if directory.is_symlink():
        raise ValueError("raw cache directory must not be a symlink")
    directory.chmod(0o700)
    return tempfile.NamedTemporaryFile(mode="w+b", prefix="raw-", suffix=".bin", dir=directory, delete=False)


def _reference(path, digest, size):
    return {"path": str(Path(path).resolve()), "sha256": digest, "bytes": size}


def save_raw(data, cache_dir=None):
    with _private_file(cache_dir) as destination:
        destination.write(data)
        return _reference(destination.name, hashlib.sha256(data).hexdigest(), len(data))


def retrieve(path, output=None, expected_sha256=None):
    """Restore bytes, checking the entire digest before writing if requested."""
    if output is not None and Path(output).resolve() == Path(path).resolve():
        raise ValueError("restore destination must differ from the raw file")
    with open(path, "rb") as source:
        if expected_sha256:
            digest = hashlib.sha256()
            for chunk in iter(lambda: source.read(65536), b""):
                digest.update(chunk)
            if digest.hexdigest() != expected_sha256.lower():
                raise ValueError("raw SHA-256 does not match")
            source.seek(0)
        if output is None:
            destination = sys.stdout.buffer
            close_destination = False
        else:
            descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            os.fchmod(descriptor, 0o600)
            destination = os.fdopen(descriptor, "wb")
            close_destination = True
        try:
            for chunk in iter(lambda: source.read(65536), b""):
                destination.write(chunk)
        finally:
            if close_destination:
                destination.close()


def _line_record(line):
    try:
        return {"line": line.decode("utf-8"), "count": 1}
    except UnicodeDecodeError:
        return {"base64": base64.b64encode(line).decode("ascii"), "count": 1}


def line_runs(lines):
    """RLE of exact byte lines; newlines and missing final newlines are retained."""
    result = []
    previous = None
    for line in lines:
        if result and line == previous:
            result[-1]["count"] += 1
        else:
            result.append(_line_record(line))
        previous = line
    return result


def expand_runs(runs):
    """Reconstruct the exact bytes represented by logs/retained test lines."""
    return b"".join(
        (record["line"].encode("utf-8") if "line" in record else base64.b64decode(record["base64"], validate=True))
        * record["count"] for record in runs
    )


def compact_logs(data, raw):
    return {"mode": "logs", "status": "ok", "runs": line_runs(data.splitlines(keepends=True)), "raw": raw}


def _reject_constant(value):
    raise ValueError("non-JSON constant: " + value)


# Validate without converting numbers to binary floats or bounded integers.
JSON_DECODER = json.JSONDecoder(parse_int=str, parse_float=str, parse_constant=_reject_constant)


def _minify_json(text):
    result = []
    in_string = False
    escaped = False
    for character in text:
        if in_string:
            result.append(character)
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                in_string = False
        elif character == '"':
            in_string = True
            result.append(character)
        elif character not in " \t\r\n":
            result.append(character)
    return "".join(result)


def _project_object(value, keys):
    if not value.startswith("{"):
        raise ValueError("--keys requires a top-level JSON object")
    selected = []
    omitted = 0
    index = 1
    while value[index] != "}":
        start = index
        key, index = JSON_DECODER.raw_decode(value, index)
        index += 1  # Validated JSON guarantees a colon.
        _, end = JSON_DECODER.raw_decode(value, index)
        if key in keys:
            selected.append(value[start:end])
        else:
            omitted += 1
        index = end
        if value[index] == ",":
            index += 1
    return "{" + ",".join(selected) + "}", omitted


def compact_json(data, raw, keys=None):
    report = {"mode": "json", "status": "ok", "raw": raw}
    try:
        text = data.decode("utf-8")
        JSON_DECODER.decode(text)
        value = _minify_json(text)
        if keys is not None:
            value, omitted = _project_object(value, set(keys))
            report.update(projected=True, selected_keys=list(keys), omitted_count=omitted)
        # Kept as a lexeme and injected only after validation by render_report.
        # This preserves duplicate keys, arbitrarily large numbers and -0.
        report["_value_json"] = value
    except (UnicodeError, ValueError, RecursionError) as error:
        report.update(status="raw_fallback", error=str(error))
    return report


def _is_pass_record(content):
    if PASS_LINE.fullmatch(content):
        return True
    if not PASS_SUFFIX.fullmatch(content) or FAILURE.search(content):
        return False
    # A quoted/expected PASS in a real failure message is not a passing verdict.
    return not any(match.group(1).lstrip(b"0") for pattern in (FAILURE_TOTAL, FAILURE_KEY_COUNT)
                   for match in pattern.finditer(content))


def _is_failure_record(content):
    # A successful fault-injection test can describe failures/errors in its name.
    # Explicit PASS records and JSON diagnostics are not failing test verdicts.
    if _is_pass_record(content):
        return False
    diagnostic = content[9:] if content.startswith(b"API_JSON ") else content
    if diagnostic.lstrip().startswith((b"{", b"[")):
        try:
            JSON_DECODER.decode(diagnostic.decode("utf-8"))
            return False
        except (UnicodeError, ValueError, RecursionError):
            pass
    for pattern in (FAILURE_TOTAL, FAILURE_KEY_COUNT):
        if any(match.group(1).lstrip(b"0") for match in pattern.finditer(content)):
            return True
    return bool(FAILURE.search(ZERO_FAILURE_TOTAL.sub(b"", content)))


def compact_tests(data, raw):
    retained = []
    pass_count = 0
    pass_lines = 0
    summary_count = 0
    failure_lines = 0
    warning_lines = 0
    for line in data.splitlines(keepends=True):
        content = line.rstrip(b"\r\n")
        failure = _is_failure_record(content)
        warning = bool(WARNING.search(content))
        failure_lines += failure
        warning_lines += warning
        summary = PASS_SUMMARY.fullmatch(content)
        if summary:
            summary_count = max(summary_count, int(summary.group(1)))
        if not failure and not warning and _is_pass_record(content):
            pass_count += 1
            pass_lines += 1
        elif not failure and not warning and re.fullmatch(rb"\.+\s*(?:\[\s*[0-9]+%\])?", content):
            pass_count += len(content.split(b"[")[0].strip())
            pass_lines += 1
        else:
            # Conservatively retain everything except recognized passing lines,
            # including all stack frames, assertions and warning continuation.
            retained.append(line)
    status = "failed" if failure_lines else "warning" if warning_lines else "ok"
    return {
        "mode": "tests", "status": status, "passed": max(pass_count, summary_count),
        "collapsed_pass_lines": pass_lines, "failure_lines": failure_lines,
        "warning_lines": warning_lines, "retained": line_runs(retained), "raw": raw,
    }


def _stop_process_group(process):
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def _command_preview(path, max_lines):
    """Bound memory and display; prefer critical lines over an ordinary head."""
    head = []
    critical = []
    line_count = 0
    critical_count = 0
    failure_count = 0
    warning_count = 0
    clipped_lines = 0
    # readlines with a size bound also handles a child emitting one giant line.
    with open(path, "rb") as source:
        while True:
            first = source.readline(MAX_PREVIEW_LINE_BYTES + 1)
            if not first:
                break
            line_count += 1
            excerpt = first[:MAX_PREVIEW_LINE_BYTES]
            clipped = len(first) > MAX_PREVIEW_LINE_BYTES
            has_failure = _is_failure_record(first.rstrip(b"\r\n"))
            has_warning = bool(WARNING.search(first))
            is_critical = has_failure or has_warning
            # Scan the full line in bounded pieces, including cross-piece words.
            tail = first[-64:]
            piece = first
            while piece and not piece.endswith(b"\n"):
                piece = source.readline(MAX_PREVIEW_LINE_BYTES)
                if piece:
                    clipped = True
                    has_failure |= _is_failure_record((tail + piece).rstrip(b"\r\n"))
                    has_warning |= bool(WARNING.search(tail + piece))
                    is_critical = has_failure or has_warning
                    if is_critical and not (_is_failure_record(excerpt) or WARNING.search(excerpt)):
                        excerpt = (tail + piece)[:MAX_PREVIEW_LINE_BYTES]
                    tail = piece[-64:]
            clipped_lines += clipped
            failure_count += has_failure
            warning_count += has_warning
            record = {"line_number": line_count, **_line_record(excerpt)}
            record.pop("count")
            if clipped:
                record["clipped"] = True
            if is_critical:
                critical_count += 1
                if len(critical) < max_lines:
                    critical.append(record)
            elif len(head) < max_lines:
                head.append(record)
    chosen = critical + head[:max(0, max_lines - len(critical))]
    chosen.sort(key=lambda item: item["line_number"])
    return {
        "lines": chosen, "total_lines": line_count, "omitted_lines": line_count - len(chosen),
        "critical_lines": critical_count, "critical_lines_omitted": max(0, critical_count - len(critical)),
        "failure_lines": failure_count, "warning_lines": warning_count,
        "clipped_lines": clipped_lines,
        "notice": "Display only; complete captured bytes and all trace context are in raw.",
    }


def run_command(argv, cache_dir=None, max_display_lines=80, max_capture_bytes=None):
    if not argv:
        raise ValueError("command requires an executable and optional literal arguments after --")
    if max_display_lines < 1 or (max_capture_bytes is not None and max_capture_bytes < 1):
        raise ValueError("display and capture limits must be positive")
    digest = hashlib.sha256()
    size = 0
    incomplete = False
    launch_error = None
    with _private_file(cache_dir) as destination:
        try:
            process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                       stderr=subprocess.STDOUT, shell=False, start_new_session=True)
        except OSError as error:
            process = None
            launch_error = str(error)
        if process is not None:
            try:
                while True:
                    # One lookahead byte distinguishes EOF at the exact limit.
                    amount = 65536 if max_capture_bytes is None else min(65536, max_capture_bytes - size + 1)
                    chunk = process.stdout.read1(amount)
                    if not chunk:
                        break
                    destination.write(chunk)
                    digest.update(chunk)
                    size += len(chunk)
                    if max_capture_bytes is not None and size > max_capture_bytes:
                        incomplete = True
                        _stop_process_group(process)
                        break
            finally:
                process.stdout.close()
                process.wait()
        raw = _reference(destination.name, digest.hexdigest(), size)
    returncode = process.returncode if process is not None else 127
    report = {
        "mode": "command", "status": "capture_limit_exceeded" if incomplete else "failed" if returncode else "ok",
        "argv": list(argv), "returncode": returncode, "success": returncode == 0 and not incomplete,
        "capture_complete": not incomplete, "original_exit_status_available": not incomplete,
        "streams": "stdout+stderr", "raw": raw,
        "display": _command_preview(raw["path"], max_display_lines),
    }
    if launch_error:
        report["error"] = launch_error
    if incomplete:
        report.update(capture_limit_bytes=max_capture_bytes, original_exit_status_available=False,
                      error="Explicit capture limit exceeded; process group killed. Raw contains the exact captured prefix, including one lookahead byte.")
    return report


def render_report(report):
    value = report.get("_value_json")
    metadata = {key: item for key, item in report.items() if key != "_value_json"}
    result = json.dumps(metadata, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    if value is not None:
        result = result[:-1] + ',"value":' + value + "}"
    return result


def _positive(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be positive")
    return number


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    modes = parser.add_subparsers(dest="mode", required=True)
    for name in ("logs", "json", "tests"):
        sub = modes.add_parser(name)
        sub.add_argument("input", nargs="?", default="-", help="input file or - for stdin")
        sub.add_argument("--cache-dir", help="private raw cache directory")
        if name == "json":
            sub.add_argument("--keys", nargs="+", help="explicit top-level projection; omitted members are counted")
    command = modes.add_parser("command")
    command.add_argument("--cache-dir")
    command.add_argument("--max-display-lines", type=_positive, default=80)
    command.add_argument("--max-capture-bytes", type=_positive,
                         help="opt-in hard capture limit; stored prefix is bounded by this plus one lookahead byte")
    command.add_argument("argv", nargs=argparse.REMAINDER, help="-- executable [literal arguments ...]")
    for name in ("retrieve", "restore"):
        sub = modes.add_parser(name)
        sub.add_argument("raw_path")
        sub.add_argument("--output", "-o")
        sub.add_argument("--sha256", help="verify raw digest before restoring")
    args = parser.parse_args(argv)
    try:
        if args.mode in ("retrieve", "restore"):
            retrieve(args.raw_path, args.output, args.sha256)
            return 0
        if args.mode == "command":
            command_argv = args.argv[1:] if args.argv[:1] == ["--"] else args.argv
            report = run_command(command_argv, args.cache_dir, args.max_display_lines, args.max_capture_bytes)
            code = 125 if not report["capture_complete"] else report["returncode"]
            if code < 0:
                code = 128 - code
        else:
            if args.input == "-":
                data = sys.stdin.buffer.read()
            else:
                data = Path(args.input).read_bytes()
            raw = save_raw(data, args.cache_dir)
            if args.mode == "json":
                report = compact_json(data, raw, args.keys)
                code = 2 if report["status"] == "raw_fallback" else 0
            elif args.mode == "tests":
                report = compact_tests(data, raw)
                code = 1 if report["status"] == "failed" else 0
            else:
                report = compact_logs(data, raw)
                code = 0
        print(render_report(report))
        return code
    except (OSError, ValueError) as error:
        print(json.dumps({"mode": args.mode, "status": "error", "error": str(error)}, allow_nan=False))
        return 2


if __name__ == "__main__":
    sys.exit(main())
