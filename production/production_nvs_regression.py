#!/usr/bin/env python3
"""Extend the existing actual-controller harness for V5 storage and faults."""
from pathlib import Path
import sys

root = Path(sys.argv[1]).resolve()
p = root / "tests/turbo.cpp"
s = p.read_text()

def once(old, new):
    global s
    assert s.count(old) == 1, (old[:100], s.count(old))
    s = s.replace(old, new, 1)

# A production verified point requires minutes of measurement; represent that
# elapsed time in the original instantaneous fixtures, retaining every scenario.
s = s.replace("turbo::remember(", "remember_verified(")
once("static void reset(){", '''static const char *durable_key(){return turbo::storage_slot==1?"map_v5b":"map_v5a";}
static bool remember_verified(uint16_t f,uint16_t mv,float gh,float watts,float chip=-1,float vr=-1){
 now_us+=61000000;fresh();turbo::heartbeat=uint32_t(now_us/1000);
 return turbo::remember(f,mv,gh,watts,chip,vr);
}
static void reset(){''')
s = s.replace('"map_v4"', 'durable_key()')
once('assert(!turbo::persisted&&turbo::storage_error!=ESP_OK);\n saved[durable_key()]=durable;',
     'assert(turbo::persisted&&turbo::storage_fallback); // damaged newest slot fell back to the valid copy\n saved[durable_key()]=durable;')
once('static unsigned nvs_writes=0;', 'static unsigned nvs_writes=0;static int nvs_fault_error=ESP_FAIL;static bool torn_write=false;')
s = s.replace('if(write_fail)return ESP_FAIL;', 'if(write_fail)return nvs_fault_error;')
s = s.replace('if(write_fail||commit_fail)return ESP_FAIL;', 'if(write_fail||commit_fail)return nvs_fault_error;')
once('pending[k]={a,a+n};return ESP_OK;', 'pending[k]={a,a+n};if(torn_write&&!pending[k].empty())pending[k].resize(pending[k].size()/2);return ESP_OK;')
once('bench=write_fail=commit_fail=open_fail=read_fail=false;', 'bench=write_fail=commit_fail=open_fail=read_fail=torn_write=false;nvs_fault_error=ESP_FAIL;')
anchor = ' // The API reports the complete attempt count'
assert s.count(anchor) == 1
s = s.replace(anchor, '''
 // V5 CRC rejects corruption outside the magic, and can retain the previous
 // valid slot after an interrupted write to its alternate. This executes the
 // same NVS loader and writer compiled for the device.
 reset();saved.clear();turbo::start();reset();begin();turbo::archive=turbo::Archive{};
 assert(remember_verified(800,1170,1600,23.5f,55,60));
 const auto first_slot=std::string(durable_key());const auto first_bytes=saved.at(first_slot);
 assert(remember_verified(825,1200,1650,24.f,55,60));
 const auto second_slot=std::string(durable_key());assert(first_slot!=second_slot);
 saved.at(second_slot)[sizeof(turbo::StoredArchive)/2]^=0x40;
 turbo::finish();turbo::start();assert(turbo::persisted&&turbo::storage_fallback);
 assert(turbo::archive.points[0].mhz==800&&saved.at(first_slot)==first_bytes);
 reset();begin();torn_write=true;
 assert(remember_verified(838,1230,1675,24.5f,55,60));
 assert(!turbo::persisted&&turbo::storage_stage==turbo::StorageStage::Readback);
 assert(saved.at(first_slot)==first_bytes);
 torn_write=false;turbo::finish();turbo::start();
 assert(turbo::persisted&&turbo::storage_fallback&&turbo::archive.points[0].mhz==800);

 // A retry is bounded by time, then flushes the retained RAM measurement
 // without requiring a new search/result. Hardware state is never disarmed.
 reset();begin();write_fail=true;nvs_fault_error=0x1105;
 assert(remember_verified(825,1200,1650,24.f,55,60));
 assert(!turbo::persisted&&turbo::storage_capacity&&turbo::storage_stage==turbo::StorageStage::Write);
 const auto failed_attempts=nvs_writes;
 for(unsigned tick=0;tick<1000;tick++)turbo::retry_storage();
 assert(nvs_writes==failed_attempts&&!turbo::persisted);
 write_fail=false;now_us+=61000000;fresh();turbo::retry_storage();
 assert(turbo::persisted&&!turbo::storage_capacity&&turbo::storage_error==ESP_OK);
 turbo::finish();turbo::start();assert(turbo::persisted&&turbo::archive.points[0].mhz==825);

 // Successful writes are rate-limited too; a freshly verified in-RAM update
 // is visibly volatile until the next checkpoint writes the latest snapshot.
 reset();begin();assert(remember_verified(825,1200,1650,24.f,55,60));
 const auto before_deferred=nvs_writes;
 assert(turbo::remember(838,1230,1675,24.5f,55,60));
 assert(!turbo::persisted&&turbo::storage_stage==turbo::StorageStage::Deferred);
 assert(nvs_writes==before_deferred);
 now_us+=61000000;fresh();turbo::retry_storage();
 assert(turbo::persisted&&nvs_writes==before_deferred+1);
 turbo::finish();turbo::start();assert(turbo::persisted&&turbo::archive.points[0].mhz==838);

 // Both corrupt copies are unusable. An existing V5 record bound to another
 // PSU/configuration is not bypassed via unbound legacy data.
 saved.at(first_slot)[0]^=1;saved.at(second_slot)[0]^=1;
 turbo::finish();turbo::start();assert(!turbo::persisted&&turbo::archive.points[0].mhz==0);
 reset();begin();assert(remember_verified(800,1170,1600,23.5f,55,60));
 turbo::Config changed;changed.watts=40;changed.amps=8;
 const auto *config_bytes=reinterpret_cast<const unsigned char*>(&changed);
 saved["config"]={config_bytes,config_bytes+sizeof(changed)};
 turbo::finish();turbo::start();assert(!turbo::persisted&&turbo::archive.points[0].mhz==0);
 saved.clear();turbo::CompactArchive legacy{};
 legacy.points[0]={800,1170,23.5f,1600,0,uint32_t(time(nullptr)),30,10,55,60,5.1f};
 const auto *legacy_bytes=reinterpret_cast<const unsigned char*>(&legacy);
 saved["map_v4"]={legacy_bytes,legacy_bytes+sizeof(legacy)};
 turbo::finish();turbo::start();assert(!turbo::persisted&&turbo::storage_stage==turbo::StorageStage::Legacy);
 assert(turbo::archive.points[0].mhz==800);reset();begin();
 assert(remember_verified(800,1170,1600,23.5f,55,60));
 assert(turbo::persisted&&saved.count("map_v4")&&saved.count(durable_key()));
 turbo::finish();

''' + anchor, 1)
p.write_text(s)
print("V5 production controller regressions: dual-slot CRC, torn write, capacity, retry, config identity and legacy migration")
