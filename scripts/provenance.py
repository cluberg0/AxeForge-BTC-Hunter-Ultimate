#!/usr/bin/env python3
"""Bind a prepared firmware, its native tests and its OTA to exact source inputs."""
import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def source_inputs():
    files = [ROOT / "AxeForge-ONESEARCH-build.zip", ROOT / "fastsearch_fix.patch"]
    files += list(ROOT.glob("*.py"))
    for directory in ("production", "scripts", "vendor"):
        files += [p for p in (ROOT / directory).rglob("*")
                  if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"]
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(files)}


def prepared_inputs(project):
    raw = subprocess.check_output([sys.executable, str(project / "scripts/source_manifest.py"), str(project / "upstream")], text=True)
    # IDF resolves managed components during configure. The build script separately
    # fingerprints those resolved dependencies before and after compilation.
    return {key: value for key, value in json.loads(raw).items()
            if not key.startswith("managed_components/") and key != "dependencies.lock"}


def verify(project, metadata):
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    if commit != metadata["commit"]:
        raise ValueError("Checkout commit changed: prepare a fresh project for this commit")
    if metadata["inputs"] != source_inputs():
        raise ValueError("Production generator inputs changed: prepare a fresh project before testing/building")
    if metadata["prepared"] != prepared_inputs(project):
        raise ValueError("Prepared firmware changed after preparation: regenerate from tracked production sources")
    for filename in ("turbo.cpp", "turbo.h"):
        if (project / "overlay/main/core" / filename).read_bytes() != (project / "upstream/main/core" / filename).read_bytes():
            raise ValueError("Native test source differs from production: " + filename)
    if (project / "overlay/main/web/index.html").read_bytes() != (project / "upstream/main/web/index.html").read_bytes():
        raise ValueError("Browser source differs from production HTML")
    print("Verified production source and test mirrors:", metadata["commit"], metadata["version"])


def main():
    command, directory = sys.argv[1:]
    project = Path(directory).resolve()
    path = project / "build-provenance.json"
    if command == "prepare":
        import yaml
        reference = json.loads((project / "overlay/docs/native-api.json").read_text())
        document = project / "upstream/docs/openapi.yaml"
        merged = yaml.safe_load(document.read_text())
        merged["paths"].update(reference["paths"])
        document.write_text(yaml.safe_dump(merged, sort_keys=False, allow_unicode=True))
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        version = "1.4.10-PROD-" + commit[:7]
        previous = (project / "upstream/version.txt").read_text().strip()
        for relative in ("verify_image.py", "tests/image.py"):
            file = project / relative
            file.write_text(file.read_text().replace(previous, version))
        (project / "upstream/version.txt").write_text(version + "\n")
        metadata = {"schema": 1, "commit": commit, "version": version,
                    "upstreamCommit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=project / "upstream", text=True).strip(),
                    "upstreamTree": subprocess.check_output(["git", "rev-parse", "HEAD^{tree}"], cwd=project / "upstream", text=True).strip(),
                    "preparedUtc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    "sourceDateEpoch": int(subprocess.check_output(["git", "show", "-s", "--format=%ct", "HEAD"], cwd=ROOT, text=True)),
                    "artifact": "axeforge-gamma601-" + version + ".bin",
                    "inputs": source_inputs(), "prepared": prepared_inputs(project)}
        path.write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n")
    else:
        metadata = json.loads(path.read_text())
        verify(project, metadata)
        if command == "artifact":
            distribution = project / "dist/unlock"
            original = distribution / "axeforge-gamma-BTC-HUNTER-TURBO1000-ONESEARCH.bin"
            image = distribution / metadata["artifact"]
            original.rename(image)
            digest = hashlib.sha256(image.read_bytes()).hexdigest()
            (distribution / "SHA256SUMS.txt").write_text(digest + "  " + image.name + "\n")
            metadata["sha256"] = digest
            metadata["imageSize"] = image.stat().st_size
            metadata["buildUtc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
            metadata["resolvedBuildInputs"] = json.loads((project / "reports/build-inputs.after.json").read_text())
            (distribution / "build-manifest.json").write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
