// Included inside turbo's private namespace. Only verified points reach here.
// Alternating NVS blobs preserve a previous valid generation across interrupted
// writes. NVS remains responsible for its page-level power-loss guarantees.
struct CompactArchive { uint32_t magic=0x43545034; Point points[4]{}; };
struct DiskPoint {
 uint16_t mhz,mv; float watts,ghs,useful_ghs; uint32_t time;
 uint16_t cap,replies; float max_asic,max_vr,min_vin;
};
struct StoredArchive {
 uint32_t magic; uint16_t version,bytes; uint32_t sequence,hardware;
 float watts,amps; uint16_t maximum,cap; DiskPoint points[4]; uint32_t crc;
};
enum class StorageStage:unsigned { None,Open,Read,Integrity,Write,Commit,Readback,Deferred,Legacy,Cleanup,NoPoints };
std::atomic<int> storage_error{0};
std::atomic<StorageStage> storage_stage{StorageStage::None};
std::atomic<uint32_t> storage_sequence{0},storage_free_entries{0},storage_revision{0};
std::atomic<bool> storage_dirty{false},storage_fallback{false},storage_capacity{false};
uint32_t storage_attempt_ms=0; bool storage_attempted=false;
std::atomic<int> storage_slot{-1};
std::atomic<const char*> storage_keeper{"none"};
std::atomic<bool> storage_config_persisted{false};
// Set only after remember() has accepted a complete validated measurement.
// Short probes never enter this key or the durable archive selection.
std::atomic<uint32_t> storage_recent_key{0};
std::atomic<unsigned> storage_recent_cap{0};
const char *storage_stage_name(){switch(storage_stage.load()){
 case StorageStage::Open:return "open";case StorageStage::Read:return "read";
 case StorageStage::Integrity:return "integrity";case StorageStage::Write:return "write";
 case StorageStage::Commit:return "commit";case StorageStage::Readback:return "readback";
 case StorageStage::Deferred:return "deferred";case StorageStage::Legacy:return "legacy_migration";
 case StorageStage::Cleanup:return "legacy_cleanup";
 case StorageStage::NoPoints:return "no_compatible_points";
 default:return "ok";
}}
uint32_t archive_crc(const void *data,size_t size){
 uint32_t crc=0xffffffffu;auto *bytes=static_cast<const unsigned char*>(data);
 for(size_t i=0;i<size;i++){crc^=bytes[i];for(unsigned bit=0;bit<8;bit++)crc=(crc>>1)^((crc&1)?0xedb88320u:0u);}
 return ~crc;
}
Point from_disk(const DiskPoint &p){return {p.mhz,p.mv,p.watts,p.ghs,p.useful_ghs,p.time,p.cap,p.replies,p.max_asic,p.max_vr,p.min_vin};}
DiskPoint to_disk(const Point &p){return {p.mhz,p.mv,p.watts,p.ghs,p.useful_ghs,p.time,p.cap,p.replies,p.max_asic,p.max_vr,p.min_vin};}
uint32_t point_key(const Point &p){return (uint32_t(p.mhz)<<16)|p.mv;}
bool archive_eligible(const Point &p){return turbo_math::valid(p)&&p.mhz<=config.maximum&&p.cap<=config.cap;}
bool archive_ranked_before(const Point &a,const Point &b){
 if(a.ghs!=b.ghs)return a.ghs>b.ghs;
 if(a.time!=b.time)return a.time>b.time;
 if(a.watts!=b.watts)return a.watts<b.watts;
 if(a.mhz!=b.mhz)return a.mhz<b.mhz;
 if(a.mv!=b.mv)return a.mv<b.mv;
 return a.cap<b.cap;
}
// Caller owns Guard. Preserve the most recently fully validated eligible pair,
// then the three strongest other frequency/voltage pairs. Both persistence and
// diagnostics use this bounded selector; no historical best-score UI is changed.
unsigned select_archive_points(Point (&out)[4]){
 for(auto &p:out)p=Point{};
 const auto now=time(nullptr);
 const bool valid_now=now>=1577836800&&now<4102444800LL;
 const Point *recent=nullptr;
 const auto key=storage_recent_key.load();const auto cap=storage_recent_cap.load();
 if(valid_now&&key)for(const auto &p:archive.points){
  if(archive_eligible(p)&&point_key(p)==key&&p.cap==cap&&p.time<=uint32_t(now)&&
     (!recent||p.time>recent->time))recent=&p;
 }
 // A newer verified RAM point filtered by the current configuration (or a
 // clock correction) cannot be silently omitted while claiming persisted.
 // Keep the previous physical slot and let save report NoPoints instead.
 if(key&&!recent)return 0;
 // Old V5 records were sorted by GH/s, so import their newest nonfuture UTC
 // rather than treating the old first/highest record as the last held point.
 // Equal timestamps preserve archive order, including the new recent-first slot.
 if(valid_now&&!recent)for(const auto &p:archive.points){
  if(archive_eligible(p)&&p.time<=uint32_t(now)&&(!recent||p.time>recent->time))recent=&p;
 }
 unsigned count=0;if(recent)out[count++]=*recent;
 while(count<4){
  const Point *best=nullptr;
  for(const auto &p:archive.points){
   if(!archive_eligible(p))continue;
   bool duplicate=false;for(unsigned i=0;i<count;i++)if(point_key(p)==point_key(out[i]))duplicate=true;
   if(!duplicate&&(!best||archive_ranked_before(p,*best)))best=&p;
  }
  if(!best)break;
  out[count++]=*best;
 }
 return count;
}
// Only called after a configuration-compatible V5 map was actually imported.
// Keeper-only scans must leave a freshly validated RAM point and its key intact.
void restore_recent_point(){
 storage_recent_key=0;storage_recent_cap=0;
 const auto now=time(nullptr);if(now<1577836800||now>=4102444800LL)return;
 const Point *recent=nullptr;
 for(const auto &p:archive.points)if(archive_eligible(p)&&p.time<=uint32_t(now)&&(!recent||p.time>recent->time))recent=&p;
 if(recent){storage_recent_key=point_key(*recent);storage_recent_cap=recent->cap;}
}
bool stored_integrity(const StoredArchive &s){
 if(!supported()||s.magic!=0x41544635u||s.version!=5||s.bytes!=sizeof(s)||s.hardware!=0x06011370u||
    !s.sequence||s.crc!=archive_crc(&s,offsetof(StoredArchive,crc))||
    !turbo_math::psu_valid(s.watts,s.amps)||!turbo_math::max_valid(s.maximum,s.cap))return false;
 bool nonempty=false;
 for(const auto &p:s.points)if(p.mhz){
  if(!turbo_math::valid(from_disk(p))||p.mhz>s.maximum||p.cap>s.cap)return false;
  nonempty=true;
 }
 return nonempty;
}
bool stored_valid(const StoredArchive &s){
 return stored_integrity(s)&&s.watts==config.watts&&s.amps==config.amps&&s.maximum==config.maximum&&s.cap==config.cap;
}
void storage_failure(StorageStage stage,esp_err_t e){
 storage_stage=stage;storage_error=int(e);storage_capacity=(e==0x1105||e==0x110d);persisted=false;
 ESP_LOGW("turbo","NVS %s failed: %s",storage_stage_name(),esp_err_to_name(e));
}
bool load_archive(nvs_handle_t h,bool restore_allowed=true);
esp_err_t reclaim_legacy(nvs_handle_t h){
 // Never reclaim the migration source until a committed V5 copy has been
 // read back with valid hardware/CRC/sequence. A previous PSU configuration
 // remains a protected physical backup; it never grants restore eligibility.
 if(storage_slot<0)return ESP_OK;
 StoredArchive keeper{};size_t n=sizeof(keeper);
 const auto read=nvs_get_blob(h,storage_slot?"map_v5b":"map_v5a",&keeper,&n);
 if(read!=ESP_OK||n!=sizeof(keeper)||!stored_integrity(keeper)||keeper.sequence!=storage_sequence.load())return ESP_OK;
 storage_keeper=stored_valid(keeper)?"current_config":"previous_config";
 bool nonempty=false;for(const auto &p:keeper.points)nonempty=nonempty||p.mhz;
 if(!nonempty)return ESP_OK;
 bool changed=false;
 Archive legacy{};n=sizeof(legacy);
 if(nvs_get_blob(h,"map",&legacy,&n)==ESP_OK&&n==sizeof(legacy)&&legacy.magic==Archive{}.magic){
  bool known=true;for(const auto &p:legacy.points)if(p.mhz&&!turbo_math::valid(p))known=false;
  if(known){const auto e=nvs_erase_key(h,"map");if(e!=ESP_OK)return e;changed=true;}
 }
 CompactArchive compact{};n=sizeof(compact);
 if(nvs_get_blob(h,"map_v4",&compact,&n)==ESP_OK&&n==sizeof(compact)&&compact.magic==0x43545034){
  bool known=true;for(const auto &p:compact.points)if(p.mhz&&!turbo_math::valid(p))known=false;
  if(known){const auto e=nvs_erase_key(h,"map_v4");if(e!=ESP_OK)return e;changed=true;}
 }
 return changed?nvs_commit(h):ESP_OK;
}
bool save(){
 storage_dirty=true;persisted=false;
 const auto now=uint32_t(esp_timer_get_time()/1000);
 // At most one write attempt/minute, including retries. A new measurement
 // remains in RAM until the next permitted checkpoint; never claim it saved.
 if(storage_attempted&&uint32_t(now-storage_attempt_ms)<60000){
  if(storage_error.load()==ESP_OK)storage_stage=StorageStage::Deferred;
  return false;
 }
 StoredArchive next{};uint32_t revision=0;
 {Guard g;if(!g.ok)return false;
  next.magic=0x41544635u;next.version=5;next.bytes=sizeof(next);next.hardware=0x06011370u;
  next.watts=config.watts;next.amps=config.amps;next.maximum=config.maximum;next.cap=config.cap;
  Point selected[4]{};const unsigned count=select_archive_points(selected);
  for(unsigned i=0;i<count;i++)next.points[i]=to_disk(selected[i]);
  revision=storage_revision.load();
 }
 storage_attempted=true;storage_attempt_ms=now;
 bool nonempty=false;for(const auto &p:next.points)nonempty=nonempty||p.mhz;
 if(!nonempty){storage_failure(StorageStage::NoPoints,ESP_FAIL);return false;}
 nvs_stats_t stats{};if(nvs_get_stats(nullptr,&stats)==ESP_OK)storage_free_entries=uint32_t(stats.free_entries);
 nvs_handle_t h;esp_err_t e=nvs_open("af_turbo",NVS_READWRITE,&h);
 if(e!=ESP_OK){storage_failure(StorageStage::Open,e);return false;}
 // A failed boot read/configuration must not hide a lone valid physical copy.
 // Discover its slot/sequence without importing any points into the live map.
 if(storage_slot<0&&!load_archive(h,false)){nvs_close(h);return false;}
 next.sequence=storage_sequence.load()+1;if(!next.sequence)next.sequence=1;
 next.crc=archive_crc(&next,offsetof(StoredArchive,crc));
 e=reclaim_legacy(h);
 if(e!=ESP_OK){nvs_close(h);storage_failure(StorageStage::Cleanup,e);return false;}
 const int slot=storage_slot==0?1:0;const char *key=slot?"map_v5b":"map_v5a";
 e=nvs_set_blob(h,key,&next,sizeof(next));StorageStage failed=StorageStage::Write;
 if(e==ESP_OK){failed=StorageStage::Commit;e=nvs_commit(h);}
 if(e==ESP_OK){
  failed=StorageStage::Readback;StoredArchive check{};size_t n=sizeof(check);
  e=nvs_get_blob(h,key,&check,&n);
  if(e==ESP_OK&&(n!=sizeof(check)||!stored_valid(check)||check.crc!=next.crc||check.sequence!=next.sequence))e=ESP_FAIL;
 }
 nvs_close(h);
 if(e!=ESP_OK){storage_failure(failed,e);return false;}
 storage_slot=slot;storage_sequence=next.sequence;storage_keeper="current_config";storage_error=ESP_OK;
 storage_stage=StorageStage::None;storage_capacity=false;storage_fallback=false;
 {Guard g;if(!g.ok)return false;const bool current=storage_revision.load()==revision;storage_dirty=!current;persisted=current;}
 return persisted.load();
}
void retry_storage(){
 if(storage_dirty.load()&&(!storage_attempted||uint32_t(uint32_t(esp_timer_get_time()/1000)-storage_attempt_ms)>=60000))save();
}
bool load_archive(nvs_handle_t h,bool restore_allowed){
 StoredArchive selected{},keeper{};bool good=false,seen=false,fault=false,have_keeper=false,read_failed=false;int selected_slot=-1,keeper_slot=-1;
 for(int slot=0;slot<2;slot++){
  StoredArchive record{};size_t n=sizeof(record);
  const auto e=nvs_get_blob(h,slot?"map_v5b":"map_v5a",&record,&n);
  if(e==ESP_ERR_NVS_NOT_FOUND)continue;
  seen=true;
  if(e!=ESP_OK){storage_failure(StorageStage::Read,e);storage_keeper="unreadable";fault=true;read_failed=true;continue;}
  if(n!=sizeof(record)||!stored_integrity(record)){storage_failure(StorageStage::Integrity,ESP_FAIL);storage_keeper="corrupt";fault=true;continue;}
  if(!have_keeper||int32_t(record.sequence-keeper.sequence)>0){keeper=record;keeper_slot=slot;have_keeper=true;}
  if(!restore_allowed)continue;
  if(!stored_valid(record)){storage_failure(StorageStage::Integrity,ESP_FAIL);fault=true;continue;}
  if(!good||int32_t(record.sequence-selected.sequence)>0){selected=record;selected_slot=slot;good=true;}
 }
 if(good){
  for(unsigned i=0;i<4;i++)archive.points[i]=from_disk(selected.points[i]);
  restore_recent_point();
  storage_slot=selected_slot;storage_sequence=selected.sequence;storage_keeper="current_config";persisted=true;
  storage_error=ESP_OK;storage_stage=StorageStage::None;storage_fallback=fault;return true;
 }
 if(have_keeper){storage_slot=keeper_slot;storage_sequence=keeper.sequence;storage_keeper="previous_config";storage_fallback=fault;}
 // Once a V5 archive exists, do not bypass a failed hardware/config binding
 // by silently importing an unbound legacy map.
 if(seen||!restore_allowed)return have_keeper||!read_failed;
 Archive legacy{};size_t n=sizeof(legacy);auto e=nvs_get_blob(h,"map",&legacy,&n);
 bool migrated=false;
 if(e==ESP_OK){
  bool valid=n==sizeof(legacy)&&legacy.magic==archive.magic;
  for(const auto &p:legacy.points)if(p.mhz&&!turbo_math::valid(p))valid=false;
  if(valid){archive=legacy;migrated=true;}else storage_failure(StorageStage::Integrity,ESP_FAIL);
 }else if(e!=ESP_ERR_NVS_NOT_FOUND)storage_failure(StorageStage::Read,e);
 CompactArchive compact{};n=sizeof(compact);e=nvs_get_blob(h,"map_v4",&compact,&n);
 if(e==ESP_OK){
  bool valid=n==sizeof(compact)&&compact.magic==0x43545034;
  for(const auto &p:compact.points)if(p.mhz&&!turbo_math::valid(p))valid=false;
  if(valid){archive=Archive{};for(unsigned i=0;i<4;i++)archive.points[i]=compact.points[i];migrated=true;}
  else storage_failure(StorageStage::Integrity,ESP_FAIL);
 }else if(e!=ESP_ERR_NVS_NOT_FOUND)storage_failure(StorageStage::Read,e);
 if(migrated){
  // Legacy has no configuration identity. Keep only candidates within current
  // limits and require a full live revalidation before a V5 write.
  for(auto &p:archive.points)if(p.mhz>config.maximum||p.cap>config.cap)p=Point{};
  persisted=false;storage_stage=StorageStage::Legacy;storage_error=ESP_OK;
 }
 return true;
}
