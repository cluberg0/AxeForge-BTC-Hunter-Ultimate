#!/usr/bin/env python3
"""Guard increased power against statistically significant accepted-work loss."""
from pathlib import Path
import shutil
import sys
root = Path(sys.argv[1])
p = root / 'upstream/main/core/turbo.cpp'
s = p.read_text()
def once(old, new):
    global s
    assert s.count(old) == 1, (old[:90], s.count(old))
    s = s.replace(old, new, 1)
once('float baseline_useful=0,', 'double baseline_effective=0;float baseline_watts=0;float baseline_useful=0,')
once('baseline_useful=0;clock_change_ms=0;', 'baseline_useful=0;baseline_effective=0;baseline_watts=0;clock_change_ms=0;')
once('case Reason::Power:return "power";', 'case Reason::Power:return "power";case Reason::Useful:return "useful_work_regression";')
once('if(accepted>=30&&effective>=30&&baseline_useful==0)baseline_useful=last_useful;', '''// Weighted share sums provide an effective Poisson count. Sparse solo
 // shares and variable-difficulty windows must never drive clock changes.
 if(accepted>=30&&effective>=30&&last_useful>0){
   if(baseline_useful>0&&baseline_effective>=30&&
      g_state.pin>baseline_watts+std::max(.5f,baseline_watts*.02f)){
     const double relative_sigma=std::sqrt(1./effective+1./baseline_effective);
     // A two-sided 95% uncertainty allowance plus a 5% practical floor.
     // Stop extra consumption only when useful-work loss exceeds both.
     const double loss=1.-double(last_useful)/baseline_useful;
     if(loss>std::max(.05,1.96*relative_sigma)){
       stop(Reason::Useful);return false;
     }
   }
   if(baseline_useful==0||(g_state.pin<=baseline_watts&&last_useful>baseline_useful)){
     baseline_useful=last_useful;baseline_effective=effective;baseline_watts=g_state.pin;
   }
 }''')
s = s.replace('r==Reason::Errors||r==Reason::Power)', 'r==Reason::Errors||r==Reason::Power||r==Reason::Useful)')
s = s.replace('r!=Reason::Errors&&r!=Reason::Power)', 'r!=Reason::Errors&&r!=Reason::Power&&r!=Reason::Useful)')
s = s.replace('why.load()!=Reason::Power&&why.load()!=Reason::Errors)', 'why.load()!=Reason::Power&&why.load()!=Reason::Errors&&why.load()!=Reason::Useful)')
p.write_text(s)
(root/'overlay/main/core/turbo.cpp').write_text(s)
for p in [root/'upstream/main/core/recovery_policy.h',root/'overlay/main/core/recovery_policy.h']:
    policy=p.read_text()
    assert policy.count('return r==Reason::Power;')==1
    p.write_text(policy.replace('return r==Reason::Power;', 'return r==Reason::Power || r==Reason::Useful;',1))
for p in [root/'upstream/main/core/turbo.h', root/'overlay/main/core/turbo.h']:
    s = p.read_text()
    assert s.count('Hold,HardwarePower};') == 1
    p.write_text(s.replace('Hold,HardwarePower};', 'Hold,HardwarePower,Useful};'))
# A failed meaningful useful-work window is a bounded soft search wall.
p = root/'upstream/main/core/tuner.cpp'
s = p.read_text()
s = s.replace('(reason==turbo::Reason::Errors||reason==turbo::Reason::Power)', '(reason==turbo::Reason::Errors||reason==turbo::Reason::Power||reason==turbo::Reason::Useful)')
p.write_text(s)
p = root/'tests/turbo_phase.py'
s = p.read_text().replace('Hold,HardwarePower};', 'Hold,HardwarePower,Useful};').replace('r!=Reason::Power&&r!=Reason::Errors)', 'r!=Reason::Power&&r!=Reason::Errors&&r!=Reason::Useful)')
p.write_text(s)
# Exercise the real controller latch and bounded candidate machinery too.
p = root/'tests/turbo.cpp'
s = p.read_text()
marker=' if(getenv("AXEFORGE_API_JSON"))'
assert s.count(marker)==1
case=r''' // Useful-work regression is a SOFT wall, not an ASIC fault or permission
 // to bypass critical hardware protection. This compiles the actual turbo.cpp.
 reset();begin();turbo::archive=turbo::Archive{};
 turbo::probe(800,1170,1600,23,55,60);
 g_state.freq_mhz=850;g_state.core_mv=1220;g_state.pin=23;
 turbo::window_begin();now_us+=300000000;fresh();
 const double unit_work=1600.*300.*1e9/4294967296.;
 work.accepted+=1000;work.work+=unit_work;work.squared+=unit_work*unit_work/1000.;
 assert(turbo::window_end(1600));
 g_state.pin=25;turbo::window_begin();now_us+=300000000;fresh();
 work.accepted+=1000;work.work+=unit_work*.5;work.squared+=unit_work*unit_work*.25/1000.;
 assert(!turbo::window_end(1700)&&turbo::reason()==turbo::Reason::Useful);
 assert(turbo::fatal_reason.load()==turbo::Reason::None&&turbo::recovery_ready());
 assert(turbo::next_candidate(candidate,850)&&candidate.mhz==800);
 g_state.freq_mhz=candidate.mhz;g_state.core_mv=candidate.mv;g_state.pin=23;
 turbo::resume();assert(!turbo::cancelled()&&turbo::check());
 turbo::window_begin();now_us+=300000000;fresh();
 work.accepted+=1000;work.work+=unit_work;work.squared+=unit_work*unit_work/1000.;
 assert(turbo::window_end(1600));
 assert(turbo::remember(800,1170,1600,23,55,60));
 turbo::verified(800,1170,1600,23);turbo::holding(turbo::Reason::Useful);
 assert(!turbo::cancelled()&&turbo::recovery_snapshot().state==turbo::RecoveryState::Hold);
 turbo::stop(turbo::Reason::HardwarePower);turbo::resume();
 assert(turbo::cancelled()&&!turbo::recovery_ready());turbo::finish();
'''
p.write_text(s.replace(marker,case+marker,1))
shutil.copyfile(Path(__file__).with_name('qa_useful.py'),root/'tests/production_useful.py')
p = root/'scripts/test.sh'
s = p.read_text()
assert 'python3 tests/production_useful.py' not in s
p.write_text(s+'\npython3 tests/production_useful.py\n')
print('Installed statistically guarded useful-work/power regression wall')
