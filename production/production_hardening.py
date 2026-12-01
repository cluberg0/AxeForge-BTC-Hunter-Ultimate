#!/usr/bin/env python3
"""Make JSON optional-pointer guards explicit for target static analysis."""
from pathlib import Path
import sys

root = Path(sys.argv[1])
file = root / "upstream/main/core/turbo.cpp"
source = file.read_text()
for name in ("action", "confirm"):
    needle = "cJSON_IsString(" + name + ")"
    assert source.count(needle) == 1, (needle, source.count(needle))
    source = source.replace(needle, name + " && " + name + "->valuestring && " + needle)
file.write_text(source)
(root / "overlay/main/core/turbo.cpp").write_text(source)
print("Explicit optional JSON object/string null guards installed")
