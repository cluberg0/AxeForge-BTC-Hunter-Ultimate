#!/usr/bin/env python3
"""Install independent safety/fault matrices against the final production sources."""
from pathlib import Path
import shutil
import sys
root = Path(sys.argv[1])
shutil.copyfile(Path(__file__).with_name('qa_safety.py'), root / 'tests' / 'production_safety.py')
p = root / 'scripts/test.sh'
s = p.read_text()
assert 'python3 tests/production_safety.py' not in s
p.write_text(s + '\npython3 tests/production_safety.py\n')
print('Installed production apply ordering/fault injection and 72-hour network policy simulation')
# New controller cases may issue POST commands after the earlier GET fixture.
# Capture an actual fresh GET immediately before strict schema validation.
p = root / 'tests/turbo.cpp'
s = p.read_text()
marker = ' if(getenv("AXEFORGE_API_JSON"))'
assert s.count(marker) == 1
s = s.replace(marker, ' httpd_req_t final_request{};assert(turbo::get(&final_request)==0);auto*final_json=cJSON_Parse(response.c_str());assert(final_json&&cJSON_IsObject(final_json));cJSON_Delete(final_json);\n'+marker, 1)
p.write_text(s)
