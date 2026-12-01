#!/usr/bin/env python3
"""Audit real Python generators and JavaScript extracted from final embedded HTML."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def collect_python(destination):
    files = list(ROOT.glob("*.py"))
    for directory in ("production", "scripts"):
        files.extend((ROOT / directory).rglob("*.py"))
    manifest = {}
    for source in sorted(files):
        if "__pycache__" in source.parts:
            continue
        relative = source.relative_to(ROOT)
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        manifest[str(relative)] = hashlib.sha256(source.read_bytes()).hexdigest()
    (destination / "pyproject.toml").write_text('[project]\nname = "axeforge-production-generators"\nversion = "0.0.0"\n[tool.pyright]\ninclude = ["."]\n')
    return manifest


def collect_web(project, destination):
    html = project / "upstream/main/web/index.html"
    scripts = re.findall(r"<script(?:\s[^>]*)?>(.*?)</script>", html.read_text(), re.S)
    sources = [script for script in scripts if script.strip()]
    if not sources:
        raise ValueError("Final production HTML contains no inline JavaScript")
    destination.mkdir(parents=True)
    manifest = {"htmlSha256": hashlib.sha256(html.read_bytes()).hexdigest(), "scripts": []}
    for number, script in enumerate(sources):
        name = f"inline-{number}.js"
        (destination / name).write_text(script)
        manifest["scripts"].append({"file": name, "bytes": len(script.encode()), "sha256": hashlib.sha256(script.encode()).hexdigest()})
        subprocess.run(["node", "--check", str(destination / name)], check=True)
    (destination / "package.json").write_text(json.dumps({"name": "axeforge-embedded-web", "version": "0.0.0", "private": True}))
    (destination / "tsconfig.json").write_text(json.dumps({"compilerOptions": {"allowJs": True, "checkJs": False, "noEmit": True}, "include": ["*.js"]}))
    return manifest


def main():
    project = Path(sys.argv[1]).resolve()
    audit = project / "architecture-audit"
    if audit.exists():
        shutil.rmtree(audit)
    generators = audit / "generators"
    generators.mkdir(parents=True)
    manifest = {"python": collect_python(generators), "web": collect_web(project, audit / "web")}
    (audit / "source-manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    subprocess.run(["deslop-please", "--version"], check=True)
    for directory, language in ((generators, "python"), (audit / "web", "javascript")):
        subprocess.run(["deslop-please", "--language", language], cwd=directory, check=True)
    print("Architecture audit passed: exact Python sources and", len(manifest["web"]["scripts"]), "embedded JavaScript scripts")


if __name__ == "__main__":
    main()
