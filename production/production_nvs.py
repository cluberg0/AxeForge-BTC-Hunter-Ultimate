#!/usr/bin/env python3
"""Install versioned, bounded storage into the production tuner and harness."""
from pathlib import Path
import json
import sys

root = Path(sys.argv[1]).resolve()
source = root / "upstream/main/core/turbo.cpp"
text = source.read_text()
start = text.index("// Small, versioned archive:")
end = text.index("\n}\nvoid sync_cap", start)
storage = Path(__file__).with_name("turbo_storage.inc").read_text()
text = text[:start] + storage + text[end:]
text = "#include <cstddef>\n" + text
start = text.index("void start(){")
end = text.index("bool manual_check", start)
text = text[:start] + '''void start(){
 if(!mu)mu=xSemaphoreCreateMutex();
 if(!mu)return;
 archive=Archive{};config=Config{};persisted=false;storage_error=ESP_OK;
 storage_stage=StorageStage::None;storage_sequence=0;storage_slot=-1;storage_keeper="none";storage_config_persisted=false;
 storage_dirty=false;storage_fallback=false;storage_capacity=false;
 storage_recent_key=0;storage_recent_cap=0;
 storage_attempted=false;storage_attempt_ms=0;storage_revision=0;
 nvs_handle_t h;const auto opened=nvs_open("af_turbo",NVS_READONLY,&h);
 if(opened==ESP_OK){
  Config c;size_t n=sizeof(c);const auto e=nvs_get_blob(h,"config",&c,&n);
  bool config_ok=true;
  if(e==ESP_OK){
   if(n==sizeof(c)&&c.magic==config.magic&&turbo_math::psu_valid(c.watts,c.amps)&&turbo_math::max_valid(c.maximum,c.cap)){config=c;storage_config_persisted=true;}
   else {config_ok=false;storage_failure(StorageStage::Integrity,ESP_FAIL);}
  }else if(e!=ESP_ERR_NVS_NOT_FOUND){config_ok=false;storage_failure(StorageStage::Read,e);}
  if(config_ok)load_archive(h);
  else {load_archive(h,false);settings::get().overclock=false;why=Reason::Storage;}
  nvs_close(h);
 }else if(opened!=ESP_ERR_NVS_NOT_FOUND){
  storage_failure(StorageStage::Open,opened);settings::get().overclock=false;why=Reason::Storage;
 }
 psu_watts=config.watts;psu_amps=config.amps;limit=config.maximum;requested_cap=config.cap;
 sync_cap(settings::get().power_cap_w);safe_boot();
}
''' + text[end:]

def once(old, new):
    global text
    assert text.count(old) == 1, (old[:90], text.count(old))
    text = text.replace(old, new, 1)

once("archive.points[slot]=p;point_generation[slot]=generation;", "archive.points[slot]=p;point_generation[slot]=generation;storage_recent_key=point_key(p);storage_recent_cap=p.cap;++storage_revision;")
once("bool check(){\n", "bool check(){\n retry_storage();\n")
once('n+=snprintf(b+n,12288-size_t(n),"],\\\"storageError\\\":%d,\\\"totalSteps\\\":%u,\\\"points\\\":[",storage_error.load(),total_steps);',
     'n+=snprintf(b+n,12288-size_t(n),"],\\\"storageError\\\":%d,\\\"storageStage\\\":\\\"%s\\\",\\\"storageGeneration\\\":%lu,\\\"storageFreeEntries\\\":%lu,\\\"storageCapacityError\\\":%s,\\\"storageFallback\\\":%s,\\\"totalSteps\\\":%u,\\\"points\\\":[",storage_error.load(),storage_stage_name(),(unsigned long)storage_sequence.load(),(unsigned long)storage_free_entries.load(),storage_capacity.load()?"true":"false",storage_fallback.load()?"true":"false",total_steps);')
once('nvs_handle_t h;if(nvs_open("af_turbo",NVS_READWRITE,&h)!=ESP_OK)return httpd_resp_send_err(req,HTTPD_500_INTERNAL_SERVER_ERROR,"storage unavailable");bool saved=nvs_set_blob(h,"config",&c,sizeof(c))==ESP_OK&&nvs_commit(h)==ESP_OK;nvs_close(h);if(!saved)return httpd_resp_send_err(req,HTTPD_500_INTERNAL_SERVER_ERROR,"storage failed");',
'''Guard configuration_guard;
  if(!configuration_guard.ok)return httpd_resp_send_err(req,HTTPD_500_INTERNAL_SERVER_ERROR,"busy");
  if(engaged())return httpd_resp_send_err(req,HTTPD_400_BAD_REQUEST,"Search became active; stop it before configuration");
  // The UI submits configure before every start. An identical configuration
  // must preserve its verified map, physical keeper and stop intent, with no
  // flash write or settings mutation.
  const bool unchanged=c.watts==config.watts&&c.amps==config.amps&&c.maximum==config.maximum&&c.cap==config.cap;
  if(unchanged&&storage_config_persisted.load())
   return httpd_resp_sendstr(req,"PSU and search settings unchanged; archive retained");
  nvs_handle_t h;auto error=nvs_open("af_turbo",NVS_READWRITE,&h);
  if(error!=ESP_OK){storage_failure(StorageStage::Open,error);return httpd_resp_send_err(req,HTTPD_500_INTERNAL_SERVER_ERROR,"storage unavailable");}
  if(storage_slot<0&&!load_archive(h,false)){nvs_close(h);return httpd_resp_send_err(req,HTTPD_500_INTERNAL_SERVER_ERROR,"archive keeper unreadable");}
  error=reclaim_legacy(h);
  if(error!=ESP_OK){nvs_close(h);storage_failure(StorageStage::Cleanup,error);return httpd_resp_send_err(req,HTTPD_500_INTERNAL_SERVER_ERROR,"archive cleanup failed");}
  error=nvs_set_blob(h,"config",&c,sizeof(c));auto stage=StorageStage::Write;
  if(error==ESP_OK){stage=StorageStage::Commit;error=nvs_commit(h);}nvs_close(h);
  if(error!=ESP_OK){storage_failure(stage,error);return httpd_resp_send_err(req,HTTPD_500_INTERNAL_SERVER_ERROR,"storage failed");}
  storage_config_persisted=true;
  if(unchanged)return httpd_resp_sendstr(req,"PSU and search settings persisted; archive retained");
  // A changed configuration invalidates automatic RAM restore eligibility.
  // Retain the last verified physical slot/generation until a newly verified
  // operating point has committed to its alternate slot.
  archive=Archive{};storage_recent_key=0;storage_recent_cap=0;++storage_revision;storage_dirty=false;persisted=false;
  storage_keeper=storage_slot.load()>=0?"previous_config":"none";
  storage_error=ESP_OK;storage_stage=StorageStage::None;''')
source.write_text(text)
(root / "overlay/main/core/turbo.cpp").write_text(text)
for base in [root / "upstream/main/core", root / "overlay/main/core"]:
    header = base / "turbo.h"
    h = header.read_text()
    h = h.replace("void start();", "void start();\nbool archive_persisted();int archive_storage_error();const char *archive_storage_stage();\nint archive_keeper_slot();const char *archive_keeper_state();\nunsigned archive_snapshot(Point *out,unsigned capacity);", 1)
    header.write_text(h)
text = source.read_text().replace("void sync_cap(uint16_t cap)", "bool archive_persisted(){return persisted.load();}\nint archive_storage_error(){return storage_error.load();}\nconst char *archive_storage_stage(){return storage_stage_name();}\nint archive_keeper_slot(){return storage_slot.load();}\nconst char *archive_keeper_state(){return storage_keeper.load();}\nunsigned archive_snapshot(Point *out,unsigned capacity){if(!out||!capacity)return 0;Guard g;if(!g.ok)return 0;Point selected[4]{};const unsigned count=std::min(capacity,select_archive_points(selected));for(unsigned i=0;i<count;i++)out[i]=selected[i];return count;}\nvoid sync_cap(uint16_t cap)", 1)
source.write_text(text)
(root / "overlay/main/core/turbo.cpp").write_text(text)

for path in [root / "overlay/docs/native-api.json", root / "upstream/docs/native-api.json"]:
    document = json.loads(path.read_text())
    def visit(node):
        if isinstance(node, dict):
            props = node.get("properties", {})
            if "storageError" in props or ("persisted" in props and "points" in props):
                props.update({
                    "totalSteps": {"type": "integer", "minimum": 0, "description": "Total completed or aborted measurement attempts in this search; trials retains the last 16."},
                    "storageError": {"type": "integer", "description": "Last NVS read/write/commit error; zero means success."},
                    "storageStage": {"type": "string", "enum": ["ok", "open", "read", "integrity", "write", "commit", "readback", "deferred", "legacy_migration", "legacy_cleanup", "no_compatible_points"]},
                    "storageGeneration": {"type": "integer", "minimum": 0},
                    "storageFreeEntries": {"type": "integer", "minimum": 0},
                    "storageCapacityError": {"type": "boolean"},
                    "storageFallback": {"type": "boolean"},
                })
                for field in ["totalSteps", "storageError"]:
                    if field not in node.get("required", []):
                        node.setdefault("required", []).append(field)
            for child in node.values():
                visit(child)
        elif isinstance(node, list):
            for child in node:
                visit(child)
    visit(document)
    path.write_text(json.dumps(document, indent=2) + "\n")
print("Production NVS V5: alternating CRC/config-bound slots, read-back, bounded retry; reclaim recognized legacy only after verified V5")
