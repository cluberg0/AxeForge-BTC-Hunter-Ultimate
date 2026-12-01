#!/usr/bin/env python3
"""Analyze resolved production compile commands inside the ESP-IDF container."""
import json
from pathlib import Path
import subprocess
import sys


def main():
    project = Path(sys.argv[1]).resolve()
    reports = project / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    database = project / "upstream/build_gamma/compile_commands.json"
    if not database.is_file():
        raise ValueError("Build ESP-IDF firmware before target static analysis")
    commands = json.loads(database.read_text())
    modules = {"main/core/turbo.cpp", "main/core/tuner.cpp", "main/core/journal.cpp", "main/stratum/pools.cpp"}
    selected = [entry for entry in commands
                if any(entry["file"].endswith("/"+module) for module in modules)]
    if len(selected) != len(modules):
        raise ValueError("Actual compile database is missing a production controller/journal/Stratum module")
    for entry in selected:
        if not Path(entry["file"]).is_file() or not Path(entry["directory"]).is_dir():
            raise ValueError("Run target analysis in the ESP-IDF build container; compile paths are unavailable")
    filtered = reports / "compile_commands.production.json"
    filtered.write_text(json.dumps(selected, indent=2) + "\n")
    version = subprocess.check_output(["cppcheck", "--version"], text=True)
    (reports / "cppcheck-idf-version.txt").write_text(version)
    print(version, end="")
    help_text = subprocess.check_output(["cppcheck", "--help"], text=True)
    command = ["cppcheck", "--project=" + str(filtered), "--enable=warning,performance,portability",
               "--error-exitcode=1", "--std=c++17", "--template=gcc"]
    # IDF 5.3.2's base distro may have an older supported Cppcheck. That
    # release's default analysis remains active when exhaustive mode is absent.
    if "--check-level" in help_text:
        command.append("--check-level=exhaustive")
    result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    (reports / "cppcheck-idf.txt").write_text(result.stdout)
    print(result.stdout)
    result.check_returncode()


if __name__ == "__main__":
    main()
