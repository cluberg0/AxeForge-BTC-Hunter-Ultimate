turboReasons.useful_work_regression='Полезная работа снизилась при росте потребления';
const recoveryNames = {boot:'Запуск',preflight:'Проверка перед запуском',restore:'Восстановление рабочей точки',search:'Поиск',verify:'Длительная проверка',hold:'Удержание',degraded:'Сниженная нагрузка',wait_network:'Ожидание сети и Stratum',wait_telemetry:'Ожидание достоверных датчиков',recovery:'Восстановление',backoff:'Пауза перед повтором',safe_mode:'Безопасная блокировка',fatal_lockout:'Критическая блокировка',user_stop:'Остановлено пользователем'};
const telemetryNames = {"none": "нет", "telemetry_missing": "Нет общих показаний", "telemetry_stale": "Общие показания устарели", "hash_counter_missing": "Нет показаний счётчика ASIC", "hash_counter_stale": "Счётчик ASIC устарел", "power_sample_missing": "Нет показаний мощности", "power_sample_stale": "Данные мощности устарели", "clock_unsynchronized": "Время UTC не синхронизировано", "clock_invalid": "Время UTC вне допустимого диапазона", "asic_sensor_unavailable": "Датчик температуры ASIC недоступен", "vrm_sensor_unavailable": "Датчик температуры VRM недоступен", "asic_temperature_nonfinite": "ASIC: температура NaN или Inf", "vrm_temperature_nonfinite": "VRM: температура NaN или Inf", "asic_temperature_range": "ASIC: температура вне диапазона", "vrm_temperature_range": "VRM: температура вне диапазона", "power_nonfinite": "Мощность NaN или Inf", "power_range": "Мощность вне диапазона", "input_current_nonfinite": "Входной ток NaN или Inf", "input_current_range": "Входной ток вне диапазона", "output_current_nonfinite": "Выходной ток NaN или Inf", "output_current_range": "Выходной ток вне диапазона", "input_voltage_nonfinite": "Входное напряжение NaN или Inf", "output_voltage_nonfinite": "Напряжение ядра NaN или Inf", "asic_errors_nonfinite": "Процент ошибок ASIC NaN или Inf", "asic_errors_range": "Процент ошибок ASIC вне диапазона"};
Object.assign(telemetryNames,{psu_not_verified:'Ожидание проверки блока питания',measurement_duration:'Некорректная длительность измерения',accepted_work_nonfinite:'Принятая работа: NaN или Inf',accepted_work_negative:'Отрицательная принятая работа',squared_work_nonfinite:'Статистика работы: NaN или Inf',squared_work_negative:'Отрицательная статистика работы',hashrate_nonfinite:'Хешрейт: NaN или Inf',hashrate_range:'Хешрейт вне диапазона',verified_point_invalid:'Некорректная подтверждённая точка'});
Object.assign(telemetryNames,{counter_mode_transition:'Применяется новая частота или напряжение',error_counter_missing:'Нет измерения ошибок ASIC',error_counter_previous_point:'Счётчик ошибок относится к предыдущему режиму',error_counter_stale:'Измерение ошибок ASIC устарело',error_counter_identity:'Режим счётчика ошибок не совпадает с текущей точкой'});
const confirmedPoint = (f,mv,ghs) => f ? f+' МГц @ '+mv+' мВ ('+(Number(ghs||0)/1000).toFixed(3)+' TH/s)' : 'Нет подтверждённой точки';
function recoveryActive(x){return !!x?.armed || !!x?.recoveryState && !['boot','safe_mode','fatal_lockout','user_stop'].includes(x.recoveryState);}
function fastsearchDashboard(x){
 $('tsteps').textContent=Number.isInteger(x.totalSteps)&&x.totalSteps>=0?x.totalSteps:(Array.isArray(x.trials)?x.trials.length:0);
 const state=x.recoveryState;
 $('tph').textContent=state?'FASTSEARCH · '+(recoveryNames[state]||state):(x.armed?(x.state===3?'FASTSEARCH удержание':'FASTSEARCH поиск'):'FASTSEARCH пауза');
 $('tbest').textContent=confirmedPoint(x.bestFreq,x.bestMv,x.bestGHs)+(x.bestFreq?(x.sessionVerified&&x.bestFreq===x.sessionFreq&&x.bestMv===x.sessionMv?' · подтверждён':' · кандидат, требует VERIFY'):'');
 $('sessionPoint').textContent=x.sessionVerified?confirmedPoint(x.sessionFreq,x.sessionMv,x.sessionGHs):'Повторная проверка не завершена';
 const archive=(Array.isArray(x.points)?x.points:[]).filter(p=>p.frequency>0&&Number.isFinite(p.asicGHs)).sort((a,b)=>b.asicGHs-a.asicGHs)[0];
 $('archivePoint').textContent=archive?confirmedPoint(archive.frequency,archive.millivolts,archive.asicGHs)+' · требует проверки после загрузки':'Нет сохранённой карты';
 const last=x.lastFault&&x.lastFault!=='none'?x.lastFault:x.reason;
 let reason=!last||last==='none'?'нет':turboReasons[last]||last;
 if(last==='telemetry'&&x.telemetryFault&&x.telemetryFault!=='none')reason+=': '+(telemetryNames[x.telemetryFault]||x.telemetryFault);
 $('lastFault').textContent=reason;
 $('recoveryAction').textContent=state?(recoveryNames[state]||state):'Нет данных от контроллера';
 $('recoveryAttempts').textContent=Number.isInteger(x.recoveryAttempt)?x.recoveryAttempt:'—';
 $('recoveryNext').textContent=x.retryInMs>0?Math.ceil(x.retryInMs/1000)+' с':'—';
 $('nvsStatus').textContent=x.persisted?'Карта сохранена':('Карта в RAM · NVS '+(x.storageStage||'')+' '+(x.storageError||''));
 const pools=Array.isArray(S.pools)?S.pools:[];
 for(const [id,index] of [['primaryPool',0],['backupPool',1]]){
  const p=pools[index];
  $(id).textContent=!p||!p.enabled?'Отключён':p.host+' · '+(p.connected?(p.workPct>0?'работает':'подключён, ожидает работу'):'нет соединения');
 }
 $('tnote').textContent=state?(recoveryNames[state]||state)+(x.retryInMs>0?' · повтор через '+Math.ceil(x.retryInMs/1000)+' с':''):'Причина: '+reason;
}

function fastsearchUnavailable(){
 $('tph').textContent='FASTSEARCH · статус недоступен';
 $('tnote').textContent='Ожидание ответа контроллера. Последний режим не подтверждён актуальным статусом.';
 $('sessionPoint').textContent='Нет актуального подтверждения';
 $('recoveryAction').textContent='Нет связи с контроллером';
 $('recoveryNext').textContent=$('recoveryAttempts').textContent='—';
 $('nvsStatus').textContent='Нет актуальных данных';
}
