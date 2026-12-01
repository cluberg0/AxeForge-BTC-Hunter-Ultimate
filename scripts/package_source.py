#!/usr/bin/env python3
"""Export the exact fully patched app source corresponding to a verified OTA."""
import json
from pathlib import Path
import sys
import zipfile


def main():
    project = Path(sys.argv[1]).resolve()
    metadata = json.loads((project / "build-provenance.json").read_text())
    destination = project / "dist/source"
    destination.mkdir(parents=True, exist_ok=True)
    path = destination / ("axeforge-gamma601-source-" + metadata["commit"][:7] + ".zip")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for file in sorted((project / "upstream").rglob("*")):
            relative = file.relative_to(project / "upstream")
            if not file.is_file() or any(part in (".git", "managed_components", "__pycache__") for part in relative.parts) or relative.parts[0].startswith("build"):
                continue
            archive.write(file, "upstream/" + str(relative))
        for source, name in ((project / "LICENSE", "LICENSE"),
                             (project / "build-provenance.json", "build-provenance.json"),
                             (project / "reports/build-inputs.after.json", "source-manifest.json")):
            archive.write(source, name)
    with zipfile.ZipFile(path) as archive:
        assert archive.testzip() is None
        assert "upstream/main/core/turbo.cpp" in archive.namelist()
        assert "upstream/main/core/journal.cpp" in archive.namelist()
    print("Verified prepared source archive:", path)


if __name__ == "__main__":
    main()
