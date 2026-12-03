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
once('static unsigned nvs_writes=0;', 'static unsigned nvs_writes=0,nvs_opens=0,nvs_commits=0;static unsigned nvs_erases=0,nvs_entry_limit=0;static bool erase_fail=false;static int nvs_fault_error=ESP_FAIL;static bool torn_write=false;')
once('MinerState g_state{};static Settings cfg{};', 'MinerState g_state{};static Settings cfg{};static unsigned settings_saves=0;')
once('void save(){}', 'void save(){++settings_saves;}')
once('int nvs_open(const char*ns,int,nvs_handle_t*h){', 'int nvs_open(const char*ns,int,nvs_handle_t*h){++nvs_opens;')
once('int nvs_commit(nvs_handle_t){', 'int nvs_commit(nvs_handle_t){++nvs_commits;')
s = s.replace('if(write_fail)return ESP_FAIL;', 'if(write_fail)return nvs_fault_error;')
s = s.replace('if(write_fail||commit_fail)return ESP_FAIL;', 'if(write_fail||commit_fail)return nvs_fault_error;')
once('if(write_fail)return nvs_fault_error;', '''if(write_fail)return nvs_fault_error;
 if(nvs_entry_limit){unsigned used=0;for(const auto &v:saved)used+=2+unsigned((v.second.size()+31)/32);
  if(used+2+(n+31)/32>nvs_entry_limit)return 0x1105;}''')
once('void nvs_close(nvs_handle_t){pending.clear();}', '''int nvs_erase_key(nvs_handle_t,const char*k){
 if(erase_fail)return ESP_FAIL;
 if(!saved.count(k))return ESP_ERR_NVS_NOT_FOUND;
 assert(!strcmp(k,"map")||!strcmp(k,"map_v4"));++nvs_erases;saved.erase(k);return ESP_OK;
}
void nvs_close(nvs_handle_t){pending.clear();}''')
once('pending[k]={a,a+n};return ESP_OK;', 'pending[k]={a,a+n};if(torn_write&&!pending[k].empty())pending[k].resize(pending[k].size()/2);return ESP_OK;')
once('bench=write_fail=commit_fail=open_fail=read_fail=false;', 'bench=write_fail=commit_fail=open_fail=read_fail=torn_write=erase_fail=false;nvs_entry_limit=0;nvs_fault_error=ESP_FAIL;')
anchor = ' // The API reports the complete attempt count'
assert s.count(anchor) == 1
s = s.replace(anchor, r'''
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
 // Capacity cannot justify deleting the only migration source. Once a V5
 // copy is committed/read back, reclaim only recognized obsolete maps so the
 // second slot can fit. Wallet/configuration sentinels must remain byte-exact.
 turbo::Archive old_map{};old_map.points[0]=legacy.points[0];
 const auto *old_bytes=reinterpret_cast<const unsigned char*>(&old_map);
 saved["map"]={old_bytes,old_bytes+sizeof(old_map)};
 const auto keeper_key=std::string(durable_key());const auto keeper=saved.at(keeper_key);
 saved["wallet_fixture"]={1,2,3,4};const auto wallet=saved.at("wallet_fixture");
 unsigned budget=0;for(const auto &v:saved)budget+=2+unsigned((v.second.size()+31)/32);
 reset();begin();nvs_entry_limit=budget;const auto erased_before=nvs_erases;
 assert(remember_verified(825,1210,1660,24.7f,51,59));
 assert(turbo::persisted&&nvs_erases==erased_before+2);
 assert(!saved.count("map")&&!saved.count("map_v4"));
 assert(saved.at(keeper_key)==keeper&&saved.at("wallet_fixture")==wallet);
 turbo::finish();turbo::start();assert(turbo::persisted&&turbo::archive.points[0].mhz==825);
 // Failed erasure leaves both the recognized legacy and V5 keeper intact.
 saved["map"]={old_bytes,old_bytes+sizeof(old_map)};
 const auto erase_keeper_key=std::string(durable_key());const auto erase_keeper=saved.at(erase_keeper_key);
 reset();begin();erase_fail=true;
 assert(remember_verified(838,1230,1670,24.8f,51,59));
 assert(!turbo::persisted&&turbo::storage_stage==turbo::StorageStage::Cleanup);
 assert(saved.count("map")&&saved.at(erase_keeper_key)==erase_keeper);
 erase_fail=false;turbo::finish();turbo::start();assert(turbo::persisted&&turbo::archive.points[0].mhz==825);
 // Unknown/corrupt formats are never erased under a familiar key name.
 saved["map_v4"]={1,2,3};reset();begin();
 assert(remember_verified(838,1230,1670,24.8f,51,59));
 assert(saved.at("map_v4")==std::vector<unsigned char>({1,2,3}));
 // A failed cleanup commit cannot damage the verified V5 keeper.
 saved["map"]={old_bytes,old_bytes+sizeof(old_map)};
 const auto committed_key=std::string(durable_key());const auto committed=saved.at(committed_key);
 reset();begin();commit_fail=true;
 assert(remember_verified(850,1220,1680,24.9f,51,59));
 assert(!turbo::persisted&&turbo::storage_stage==turbo::StorageStage::Cleanup);
 assert(saved.at(committed_key)==committed&&saved.at("wallet_fixture")==wallet);
 commit_fail=false;turbo::finish();turbo::start();assert(turbo::persisted);
 // Without a V5 keeper, a full namespace retains its valid legacy source.
 saved.clear();saved["map_v4"]={legacy_bytes,legacy_bytes+sizeof(legacy)};
 turbo::finish();turbo::start();reset();begin();nvs_entry_limit=1;
 assert(remember_verified(800,1170,1600,23.5f,55,60));
 assert(!turbo::persisted&&saved.count("map_v4")&&!saved.count("map_v5a"));
 turbo::finish();

 // Reproduce the UI's configure -> enabled sequence with the physical layout
 // observed on Gamma: legacy 580/148-byte maps, one 176-byte V5 keeper and a
 // 128-byte journal record contributing to global NVS capacity. An unchanged
 // configuration must not discard RAM restore eligibility or the physical
 // keeper, including when flash would currently reject every write.
 reset();saved.clear();turbo::start();reset();begin();turbo::archive=turbo::Archive{};
 assert(sizeof(turbo::Archive)==580&&sizeof(turbo::CompactArchive)==148&&sizeof(turbo::StoredArchive)==176);
 assert(remember_verified(825,1210,1660,24.7f,51,59));turbo::finish();
 const auto ui_keeper_key=std::string(durable_key());const auto ui_keeper=saved.at(ui_keeper_key);
 const int ui_keeper_slot=turbo::archive_keeper_slot();const auto ui_generation=turbo::storage_sequence.load();
 const auto ui_config=turbo::config;
 const auto *ui_config_bytes=reinterpret_cast<const unsigned char*>(&ui_config);
 saved["config"]={ui_config_bytes,ui_config_bytes+sizeof(ui_config)};
 turbo::start();assert(turbo::storage_config_persisted&&turbo::archive.points[0].mhz==825);
 turbo::Archive ui_legacy{};ui_legacy.points[0]=turbo::archive.points[0];
 turbo::CompactArchive ui_v4{};ui_v4.points[0]=ui_legacy.points[0];
 const auto *ui_legacy_bytes=reinterpret_cast<const unsigned char*>(&ui_legacy);
 const auto *ui_v4_bytes=reinterpret_cast<const unsigned char*>(&ui_v4);
 saved["map"]={ui_legacy_bytes,ui_legacy_bytes+sizeof(ui_legacy)};
 saved["map_v4"]={ui_v4_bytes,ui_v4_bytes+sizeof(ui_v4)};
 saved["critical2_a"]=std::vector<unsigned char>(128,0x5a);
 saved["wallet_fixture"]={9,8,7,6};
 const auto ui_journal=saved.at("critical2_a"),ui_wallet=saved.at("wallet_fixture");
 assert(command("{\"enabled\":false}")==0);
 const auto ui_prior_reason=turbo::reason();const bool ui_prior_cancelled=turbo::cancelled();
 const auto ui_prior_stage=turbo::storage_stage.load();const int ui_prior_error=turbo::storage_error.load();
 const unsigned ui_writes=nvs_writes,ui_opens=nvs_opens,ui_commits=nvs_commits,ui_settings_saves=settings_saves;
 const auto ui_prior_cap=cfg.power_cap_w;const bool ui_prior_auto=cfg.autotune;
 open_fail=write_fail=commit_fail=true;
 assert(command("{\"action\":\"configure\",\"psuWatts\":30,\"psuAmps\":6,\"maxFreq\":1000,\"powerLimit\":30}")==0);
 assert(nvs_writes==ui_writes&&nvs_opens==ui_opens&&nvs_commits==ui_commits&&settings_saves==ui_settings_saves);
 assert(turbo::archive.points[0].mhz==825&&turbo::persisted&&turbo::archive_keeper_slot()==ui_keeper_slot&&turbo::storage_sequence==ui_generation);
 assert(turbo::reason()==ui_prior_reason&&turbo::cancelled()==ui_prior_cancelled&&cfg.power_cap_w==ui_prior_cap&&cfg.autotune==ui_prior_auto);
 assert(turbo::storage_stage==ui_prior_stage&&turbo::storage_error==ui_prior_error&&saved.at(ui_keeper_key)==ui_keeper);
 open_fail=write_fail=commit_fail=false;
 assert(command(arm)==0);{turbo::Point a;assert(turbo::begin(a));assert(turbo::restoring()&&turbo::start_point().mhz==825);}
 unsigned ui_capacity=0;for(const auto &v:saved)ui_capacity+=2+unsigned((v.second.size()+31)/32);
 nvs_entry_limit=ui_capacity;const unsigned ui_erased=nvs_erases;
 assert(remember_verified(825,1210,1660,24.7f,51,59));
 assert(turbo::persisted&&nvs_erases==ui_erased+2&&saved.count("map_v5b"));
 assert(!saved.count("map")&&!saved.count("map_v4"));
 assert(saved.at(ui_keeper_key)==ui_keeper&&saved.at("critical2_a")==ui_journal&&saved.at("wallet_fixture")==ui_wallet);
 turbo::finish();

 // A real configuration change invalidates RAM restore eligibility, but it
 // must retain a physical keeper and choose its alternate for a future map.
 const auto changed_keeper_key=std::string(durable_key());const auto changed_keeper=saved.at(changed_keeper_key);
 const int changed_slot=turbo::archive_keeper_slot();const auto changed_generation=turbo::storage_sequence.load();
 saved["map"]={ui_legacy_bytes,ui_legacy_bytes+sizeof(ui_legacy)};
 saved["map_v4"]={ui_v4_bytes,ui_v4_bytes+sizeof(ui_v4)};
 unsigned change_capacity=0;for(const auto &v:saved)change_capacity+=2+unsigned((v.second.size()+31)/32);
 nvs_entry_limit=change_capacity;const unsigned change_erases=nvs_erases;
 assert(command("{\"action\":\"configure\",\"psuWatts\":40,\"psuAmps\":8,\"maxFreq\":1000,\"powerLimit\":30}")==0);
 assert(nvs_erases==change_erases+2&&!saved.count("map")&&!saved.count("map_v4"));
 assert(saved.at("critical2_a")==ui_journal&&saved.at("wallet_fixture")==ui_wallet);
 assert(!turbo::persisted&&turbo::archive.points[0].mhz==0&&turbo::archive_keeper_slot()==changed_slot&&turbo::storage_sequence==changed_generation);
 assert(!strcmp(turbo::archive_keeper_state(),"previous_config")&&saved.at(changed_keeper_key)==changed_keeper);
 turbo::finish();turbo::start();
 assert(!turbo::persisted&&turbo::archive.points[0].mhz==0); // never restore an old PSU identity after reboot
 assert(turbo::archive_keeper_slot()==changed_slot&&!strcmp(turbo::archive_keeper_state(),"previous_config"));
 assert(saved.at(changed_keeper_key)==changed_keeper);

 // Direct runtime cap changes can leave no points eligible for the stored
 // identity. Never replace a valid backup with a falsely 'persisted' empty map.
 reset();cfg.power_cap_w=30;assert(turbo::request_search());{turbo::Point a;assert(turbo::begin(a));}
 turbo::archive=turbo::Archive{};turbo::config.cap=18;
 turbo::archive.points[0]={600,1150,17.5f,1200,1100,uint32_t(time(nullptr)),18,100,55,60,5.1f};
 const unsigned empty_writes=nvs_writes,empty_erases=nvs_erases;
 assert(remember_verified(800,1170,1600,23.5f,55,60));
 assert(!turbo::persisted&&turbo::storage_stage==turbo::StorageStage::NoPoints);
 // Even this older eligible point must not hide omission of the newly
 // verified point whose cap no longer matches the stored configuration.
 assert(turbo::archive_eligible(turbo::archive.points[0]));
 assert(nvs_writes==empty_writes&&nvs_erases==empty_erases&&saved.at(changed_keeper_key)==changed_keeper);
 turbo::finish();saved.clear();turbo::start();

 // A lone valid A remains the keeper even when a corrupt config prevents
 // RAM restoration. Repairing the same default config must commit that key,
 // retain A, and write the newly verified map only into alternate B.
 reset();assert(!turbo::storage_config_persisted);
 const unsigned bootstrap_writes=nvs_writes;
 assert(command("{\"action\":\"configure\",\"psuWatts\":30,\"psuAmps\":6,\"maxFreq\":1000,\"powerLimit\":30}")==0);
 assert(turbo::storage_config_persisted&&nvs_writes==bootstrap_writes+1&&saved.count("config"));
 begin();assert(remember_verified(825,1210,1660,24.7f,51,59));turbo::finish();
 const auto lone_a=saved.at("map_v5a"),good_config=saved.at("config");
 assert(!saved.count("map_v5b"));
 saved.at("config")[0]^=1;turbo::start();
 assert(!cfg.overclock&&!turbo::storage_config_persisted&&!turbo::persisted&&turbo::archive.points[0].mhz==0);
 assert(turbo::archive_keeper_slot()==0&&saved.at("map_v5a")==lone_a);
 reset();const unsigned repair_writes=nvs_writes;
 saved["map"]={ui_legacy_bytes,ui_legacy_bytes+sizeof(ui_legacy)};
 saved["map_v4"]={ui_v4_bytes,ui_v4_bytes+sizeof(ui_v4)};
 saved["critical2_a"]=ui_journal;saved["wallet_fixture"]=ui_wallet;
 unsigned repair_capacity=0;for(const auto &v:saved)repair_capacity+=2+unsigned((v.second.size()+31)/32);
 nvs_entry_limit=repair_capacity;const unsigned repair_erases=nvs_erases;
 assert(command("{\"action\":\"configure\",\"psuWatts\":30,\"psuAmps\":6,\"maxFreq\":1000,\"powerLimit\":30}")==0);
 assert(turbo::storage_config_persisted&&nvs_writes==repair_writes+1&&saved.at("config")==good_config);
 assert(nvs_erases==repair_erases+2&&!saved.count("map")&&!saved.count("map_v4"));
 assert(saved.at("critical2_a")==ui_journal&&saved.at("wallet_fixture")==ui_wallet);
 assert(turbo::archive.points[0].mhz==0&&turbo::archive_keeper_slot()==0&&saved.at("map_v5a")==lone_a);
 begin();assert(remember_verified(825,1210,1660,24.7f,51,59));
 assert(turbo::persisted&&turbo::archive_keeper_slot()==1&&saved.count("map_v5b")&&saved.at("map_v5a")==lone_a);
 turbo::finish();

 // A boot-time open failure cannot hide A from the recovered writer. The
 // keeper-only rescan in save must retain the fresh RAM measurement, choose B
 // and recompute its sequence after discovering the previous durable keeper.
 saved.clear();saved["map_v5a"]=lone_a;saved["config"]=good_config;
 open_fail=true;turbo::start();assert(!cfg.overclock&&turbo::archive_keeper_slot()<0&&!turbo::storage_config_persisted);
 open_fail=false;reset();
 read_fail=true;const unsigned unreadable_writes=nvs_writes,unreadable_erases=nvs_erases;
 assert(command("{\"action\":\"configure\",\"psuWatts\":30,\"psuAmps\":6,\"maxFreq\":1000,\"powerLimit\":30}")==500);
 assert(nvs_writes==unreadable_writes&&nvs_erases==unreadable_erases&&saved.at("map_v5a")==lone_a);
 read_fail=false;
 assert(command("{\"action\":\"configure\",\"psuWatts\":30,\"psuAmps\":6,\"maxFreq\":1000,\"powerLimit\":30}")==0);
 begin();assert(remember_verified(825,1210,1660,24.7f,51,59));
 assert(turbo::persisted&&turbo::archive_keeper_slot()==1&&saved.at("map_v5a")==lone_a&&saved.count("map_v5b"));
 turbo::finish();

 // A CRC-correct but empty newer B is not a valid keeper and must never
 // replace the nonempty A as the startup map or the writer's rollback copy.
 saved.clear();saved["map_v5a"]=lone_a;saved["config"]=good_config;
 turbo::StoredArchive empty_newer{};memcpy(&empty_newer,lone_a.data(),sizeof(empty_newer));
 for(auto &point:empty_newer.points)point=turbo::DiskPoint{};
 ++empty_newer.sequence;empty_newer.crc=turbo::archive_crc(&empty_newer,offsetof(turbo::StoredArchive,crc));
 const auto *empty_record=reinterpret_cast<const unsigned char*>(&empty_newer);
 saved["map_v5b"]={empty_record,empty_record+sizeof(empty_newer)};
 turbo::start();assert(turbo::persisted&&turbo::archive_keeper_slot()==0&&turbo::archive.points[0].mhz==825);
 assert(saved.at("map_v5a")==lone_a&&turbo::storage_sequence.load()+1==empty_newer.sequence);
 turbo::finish();saved.clear();turbo::start();

 // The most recent fully verified HOLD must survive four stronger historic
 // points. Previously a 688/1150 recovery was absent from both exported and
 // persisted top-four maps, despite persisted=true. Keep that point first and
 // use the remaining slots for the three strongest other frequency/mV pairs.
 reset();saved.clear();turbo::start();reset();begin();turbo::archive=turbo::Archive{};
 const uint32_t historical_time=uint32_t(time(nullptr))-90000;
 turbo::archive.points[0]={838,1230,24.3f,1671,1630,historical_time,30,100,55,60,5.1f};
 turbo::archive.points[1]={838,1210,25.2f,1670,1620,historical_time,30,100,55,60,5.1f};
 turbo::archive.points[2]={825,1210,24.3f,1647,1500,historical_time,30,100,55,60,5.1f};
 turbo::archive.points[3]={850,1220,24.9f,1643,1562,historical_time,30,100,55,60,5.1f};
 assert(turbo::save()&&turbo::persisted);
 const auto historic_key=std::string(durable_key());const auto historic_bytes=saved.at(historic_key);
 turbo::Point selected_before[4]{};assert(turbo::archive_snapshot(selected_before,4)==4);
 const auto old_recent_key=turbo::storage_recent_key.load();
 turbo::probe(900,1250,1800,24.f,55,60);
 assert(turbo::storage_recent_key==old_recent_key&&saved.at(historic_key)==historic_bytes);
 turbo::Point selected_after_probe[4]{};assert(turbo::archive_snapshot(selected_after_probe,4)==4);
 for(unsigned i=0;i<4;i++)assert(turbo::point_key(selected_after_probe[i])==turbo::point_key(selected_before[i]));
 g_state.chip_temp_max=40;g_state.vr_temp=43;
 assert(remember_verified(688,1150,1375,18.7f,40,43)&&turbo::persisted);
 assert(sizeof(turbo::StoredArchive)==176&&turbo::storage_recent_key==((uint32_t(688)<<16)|1150));
 const auto recent_keeper_key=std::string(durable_key());const auto recent_keeper=saved.at(recent_keeper_key);
 turbo::StoredArchive recent_record{};memcpy(&recent_record,recent_keeper.data(),sizeof(recent_record));
 assert(turbo::stored_valid(recent_record)&&recent_record.version==5);
 assert(recent_record.points[0].mhz==688&&recent_record.points[0].mv==1150);
 assert(recent_record.points[1].mhz==838&&recent_record.points[1].mv==1230);
 assert(recent_record.points[2].mhz==838&&recent_record.points[2].mv==1210);
 assert(recent_record.points[3].mhz==825&&recent_record.points[3].mv==1210);
 turbo::Point durable_snapshot[4]{};assert(turbo::archive_snapshot(durable_snapshot,4)==4);
 assert(turbo::archive_snapshot(nullptr,4)==0&&turbo::archive_snapshot(durable_snapshot,0)==0);
 for(unsigned i=0;i<4;i++){
  const auto exported=turbo::to_disk(durable_snapshot[i]);
  assert(!memcmp(&exported,&recent_record.points[i],sizeof(exported)));
 }
 // A rejected point cannot replace the recent key, alter flash, or cause a
 // successful persistence claim for the rejected measurement.
 const auto accepted_key=turbo::storage_recent_key.load();const unsigned rejected_writes=nvs_writes;
 assert(!turbo::remember(688,999,1400,18.5f,40,43));
 assert(turbo::storage_recent_key==accepted_key&&nvs_writes==rejected_writes&&saved.at(recent_keeper_key)==recent_keeper);
 turbo::finish();turbo::start();
 assert(turbo::persisted&&turbo::archive.points[0].mhz==688&&turbo::archive.points[0].mv==1150);
 reset();g_state.chip_temp_max=40;g_state.vr_temp=43;begin();
 assert(turbo::restoring()&&turbo::start_point().mhz==688&&turbo::start_point().mv==1150);
 write_fail=true;
 assert(remember_verified(700,1150,1390,19.f,40,43));
 assert(!turbo::persisted&&saved.at(recent_keeper_key)==recent_keeper);
 const auto volatile_key=turbo::storage_recent_key.load();assert(volatile_key==((uint32_t(700)<<16)|1150));
 // Keeper-only discovery must not import old points or overwrite the newly
 // validated in-RAM key when its write failed.
 turbo::storage_slot=-1;turbo::storage_sequence=0;
 assert(turbo::load_archive(1,false)&&turbo::storage_recent_key==volatile_key);
 turbo::Point volatile_snapshot[4]{};assert(turbo::archive_snapshot(volatile_snapshot,4)==4&&volatile_snapshot[0].mhz==700);
 write_fail=false;turbo::finish();turbo::start();
 assert(turbo::persisted&&turbo::storage_recent_key==accepted_key&&turbo::archive.points[0].mhz==688);
 assert(saved.at(recent_keeper_key)==recent_keeper);
 // Existing best-first V5 files remain readable. Select their newest
 // nonfuture timestamp as recent; do not assume their first point is recent.
 auto legacy_order=recent_record;std::swap(legacy_order.points[0],legacy_order.points[3]);
 ++legacy_order.sequence;legacy_order.crc=turbo::archive_crc(&legacy_order,offsetof(turbo::StoredArchive,crc));
 const auto *legacy_order_bytes=reinterpret_cast<const unsigned char*>(&legacy_order);
 saved[recent_keeper_key]={legacy_order_bytes,legacy_order_bytes+sizeof(legacy_order)};
 turbo::finish();turbo::start();assert(turbo::persisted&&turbo::storage_recent_key==accepted_key);
 turbo::Point compatible_snapshot[4]{};assert(turbo::archive_snapshot(compatible_snapshot,4)==4&&compatible_snapshot[0].mhz==688);
 // A future timestamp is history, never permission to mark that pair recent.
 turbo::archive.points[0].time=uint32_t(time(nullptr))+3600;
 turbo::restore_recent_point();assert(turbo::storage_recent_key==accepted_key);
 turbo::finish();saved.clear();turbo::start();

''' + anchor, 1)
p.write_text(s)
stub = root / "tests/stubs/nvs.h"
stub.write_text(stub.read_text() + "\nint nvs_erase_key(nvs_handle_t,const char*);\n")
print("V5 production controller regressions: dual-slot CRC, torn write, capacity, retry, config identity, legacy reclamation, latest verified pair plus three best, export/disk/reboot parity")
