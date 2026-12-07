# Проверки production-кандидата Gamma601

Отчёт обновляется по фактическим результатам интеграционной сборки. Исходная база `926f05f`, конечный SHA и образ указаны в приложенном `build-manifest.json` и успешном Actions.

## Метод

Проверяются извлечённые и полностью пропатченные production-исходники. Turbo native harness включает тот же модуль, что ESP-IDF; тесты фаз извлекают функции из конечного tuner.cpp. Журнал тестируется компиляцией настоящего journal.cpp с подменой платформенных API. ASan/UBSan применяются к host C++ тестам; LeakSanitizer работает в обычном запуске без ptrace. Это не анализ всех возможных гонок FreeRTOS и не стенд физических датчиков.

## Покрытие сценариев

| Сценарий | Автоматическая проверка | Граница доказательства |
|---|---|---|
| Cold/warm boot, reboot | load/init, restore seed, полноценная VERIFY перед HOLD | Реальный старт ESP32 не проведён |
| Wi-Fi/router/DNS/пул | readiness, reconnect/backoff, failover/failback policy,72h simulated churn | Радио/DHCP/DNS роутера требуют стенда |
| Потеря NTP | clock sync gate, самостоятельные часы/возраст измерений | NTP-сервер физически не отключался |
| Telemetry missing/stale/NaN/Inf | production health matrix +30 независимых измерений +backoff | Не электрофизическая проверка I²C |
| Постоянно отсутствующий датчик | ожидание/блокировка без разрешения разгона | Аппаратный monitor дополнительно сохраняет штатные cutoffs |
| PLL/ASIC/порядок напряжения |7201 PLL vectors, voltage/frequency apply fault matrix, ограниченный выбор точек | Реальный сигнал PLL не измерялся |
| VIN/ток/мощность/температура/вентилятор | защитные границы и latch, safe fallback, soft/hard separation | Электрические пределы не провоцировались на плате |
| Полезная работа | значимое ухудшение при росте мощности, sparse/weighted uncertainty cases | Shares стохастические; выигрыш на реальном пуле не доказан |
| NVS full/write/commit | capacity0x1105, повторные flash faults, retry, reboot fixtures | Эмулятор NVS, не flash power-cut стенд |
| Повреждение/прерванная запись карты |CRC, поколения двух копий, torn record, конфигурационная привязка | NVS atomic page guarantees предоставляет ESP-IDF |
| Долгая история |4096 проб,16 последних хронологических записей | Ограниченный объём RAM, не хранение всей истории |
| Ручной stop | автопоиск отключается и настройка сохраняется | Перезагрузка самого MCU требует проверки |
| Экспорт | production exporter +browser HTTP download/share fallback | WebKit engine с mobile viewport; физический iPhone не использовался |
| OTA/настройки | ESP image structure, version/SHA, неизменная partition table/NVS protection | Реальная OTA и восстановление после power-cut не проведены |

## Известные границы

- Нет прямого доступа к Gamma601 или локальной сети пользователя. Пользователь установил `8f01d78` поверх старой прошивки и предоставил два диагностических файла; контролируемые отключения питания и сетевые испытания на стенде не проводились.
- Программный бюджет рассчитывается с резервом; TPS мощность с поправкой на плату не является независимым измерением входа. Данные тока входа на Gamma могут быть расчётными.
- JSON ограничен кольцами RAM и критическим checkpoint, это не безразмерный архив. Flash checkpoint ограничен по частоте; последние события до внезапного полного отключения питания могут не успеть попасть во flash. RTC помогает только при сохранении соответствующей памяти при reset.
- Исправленный flash-формат хранит одно последнее критическое событие в записи128 байт с предыдущим резервным слотом; RAM64 и RTC4 остаются полными. Квантование:0.125MHz,1mV,0.1GH/s,0.01%/C/W,0.001V/A; возраст насыщается на65534ms. Heap/task/fan/retry/lastFault отсутствуют в flash-снимке и экспортируются как null. Размеры известных собственных NVS-blobs доступны без экспорта значений настроек.
- Panic/brownout/watchdog отображаются причиной перезагрузки; полный core dump/stacktrace не создаётся при отсутствии настроенного coredump раздела. Таблица разделов не менялась.
- Диагностика показывает число задач и минимум стека задачи журнала; это не полный crash dump всех стеков FreeRTOS.
- Симуляции и статический анализ не доказывают отсутствие всех утечек/гонок во всём ESP-IDF, совместимость всех роутеров и физическую стабильность разгона.

- Исходный `g_state` содержит общие поля без полной блокировки многополевых снимков; атомарные метки свежести не являются доказательством отсутствия всех гонок. TSan на ESP32 не выполнялся.

## Журналы установленного устройства — 2026-12-01

Проверены два JSON от пользователя, один boot94175755, uptime38m54s и93m10s. FASTSEARCH восстановился после программного ограничения25.5W и отдельно после причиныNetwork, прошёлVERIFY и удерживал825MHz/1210mV; последнее непрерывноеHOLD около25min. Финально1.677TH/s/24.62W,ASIC49.5C/VRM56.5C,1406accepted/2rejected,missing/failed0,allocationFailures0. Это ограниченное наблюдение, не доказательство72-часовой стабильности.

Подтверждена нерешённая в установленном8f01d78 нехватка NVS: journalError0x1105/write, затем archiveError0x1105/write иarchivePersisted:false. В коде найдены неочищаемый текущийpsu_not_verified и оконная реакцияNetwork на всего дваreject. Сетевой переход совпал с границей двух600s окон; конкретные дельты окна не записаны, поэтому единственная причина перехода не доказана. Новая итерация исправлений требует прохождения CI/проверки новогоBIN и повторной проверки NVS на устройстве; до этого старый образ нельзя считать завершённым production-решением.

После исправлений локально прошли actualproduction C++17/Werror/ASan/UBSan дляконтроллера и журнала; constrained NVS с сохранениемkeeper/чужихданных, erase/commit/reboot/corrupt/unknown-format; два600s окна с двумяreject; статистически значимое ухудшение→Useful→пониженная точка→VERIFY→HOLD; реальныеsession/missing/failed→Network; снятиеcurrenttelemetrydetail безснятияlatch;128B вместо1120B, CRC/legacy/dual-slot/RTC/потоковыйJSON; phase/network/useful истрогаяTurbo GET schema. Результаты нового CI/BIN приведены ниже; физическая проверка заполненной NVS ожидается.

Третий экспорт8f01d78:12h23m без перезагрузки, последнее непрерывноеHOLD4h55m35s. Последние128samples (~63.5min) все825MHz/HOLD, средние1.610TH/s/23.63W,ASIC42.875–44.375C/VRM47.5–49.25C,минимальныйheap неизменен,allocationFailures0. Primary11337accepted/23rejected/0missing/0failed. ОшибкаNVS0x1105 сохраняется,623used/133free. Кольцо не покрывает все12часов; дополнительныеNetwork-classified переходы видны только в criticalсобытиях. Причина потери связи с роутером не доказана.

Исправленный `fe7ec112c4fd35607758de6f517835277b0364f6` прошёл полный [CI46642745437](https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/actions/runs/46642745437), включая ESP-IDF5.3.2/ESP32-S3, целевой Cppcheck и Chromium/WebKit. Независимо скачаны и сверены BIN/manifest/SourceZIP/все подготовленные compilerinputs. НовыйBIN2029648bytes, SHA256 `c051b401e3df62fd9052410d764899c5761d97694a300e61b072db59d58a4d43`, запас OTA2164656bytes. Это успешные сборка и автоматические проверки нового кандидата; устранение0x1105 на конкретной заполненной NVS требует его установки и новых журналов.

[Исправленный prerelease](https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/releases/tag/v1.4.10-PROD-fe7ec11) опубликован через [Actions46763188568](https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/actions/runs/46763188568). Все10assets проверены по сервернымSHA256 до публикации. Независимая загрузка публичныхBIN/manifest/SHA256SUMS после публикации подтвердила размер2029648 и тотжеSHA256. Новая прошивка ещё не проверена на устройстве; наблюдения12h23m относятся кстарой8f01d78.

## Повторная физическая проверкаfe7ec11 — 2026-12-02

Журнал5:2h7m46s работы, HOLD825MHz/1210mV около31m32s,1.636TH/s/24W,ASIC46C/VRM51.75C,1934accepted/2rejected/0missing/0failed,allocationFailures0,telemetryFaultnone. ТекущийNVS0x1105 остался: compactA128байт успешно записан примерно через час, следующий B — нет; поколения9/12. Старыеmap580/map_v4148 иV5a176 остались,629used/127free. Поэтому реальное устранениеNVS наfe7ec11 не подтверждено.

Воспроизведён сброс archive/storage_slot при Configure с теми же параметрами; интерфейс выполняет Configure перед Start. Новое исправление сохраняет карту и физическую копию, отделяет CRC/целостность от совместимости текущего БП, повторно обнаруживает keeper после сбоя чтения, не записывает пустые карты и сообщает keeper-поля в JSON. ExactAPI вызов пользователя журнал не содержит; гипотеза сессии не выдаётся за записанный факт.

Локальные actualproduction ASan/UBSan/Werror и строгая схемаTurbo GET прошли: Configure→Start, no-op безNVS/settings/latch reset, заполненная модельNVS с темиже580/148/176/128B, configchange/repair доconfigwrite, failedbootopen/read/retry, сохранностьA при записиB, neweremptyB не вытесняетнепустуюA, NoPoints+backoff. Journalformat128B неизменён, его sanitizer/CRC/RTC/stream tests PASS. Результаты полного CI/BIN приведены ниже; физическая проверка полного цикла сохранения ожидается. Модель ёмкости не эмулирует размещение страниц ESP-IDF.

`9b804e071b19c848fe5f11c174c9cde4b1b61d2e` прошёл полный [CI46785447505](https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/actions/runs/46785447505), включая итоговую подготовку, все native/ASan/UBSan/API/static gates, Deslop, Chromium/WebKit, ESP-IDF5.3.2/ESP32-S3, targetCppcheck иOTAпроверку. Независимая повторная загрузка артефактов подтвердила ESP image, manifest иполный SourceZIP/хеши текущих compilerinputs. BIN2031024bytes, SHA256 `9834597e88b4ab4fc9088c63c9bc1cdaab4285414ec8c1d7cd0d7ed7c13b765c`,запасOTA2163280bytes. Новый образ готов к повторному пользовательскому испытанию; успешная реальная запись двух слотов и72h стабильность пока не подтверждены.

[Новый prerelease9b804e0](https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/releases/tag/v1.4.10-PROD-9b804e0) опубликован через [Actions46787151315](https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/actions/runs/46787151315): проверены все10assets по именам/размерам/SHA256 до публикации. Независимая публичная загрузкаBIN/manifest/SHA256SUMS после неё PASS:2031024bytes и9834597e88b4ab4fc9088c63c9bc1cdaab4285414ec8c1d7cd0d7ed7c13b765c. Физический результат новой прошивки ещё открыт; данные журнала5 относятся кfe7ec11.

## Успешное сохранение на устройстве9b804e0 — журнал6

Пользовательский журнал после9h44m43s работы подтверждает текущие `archivePersisted:true`, `journalPersisted:true`, ошибки0/stageok, отсутствиеcapacityLimited, совпадение поколений15/15 иkeeperA/current_config. Оба176B слотаV5 иоба128B слотаcompactjournal присутствуют; старыеmap580/map_v4148 удалены. NVS614used/142free вместо629/127 вжурнале5. Это физическое подтверждение работы миграции и последующих записей на ранее заполненном устройстве. Образ остался9b804e0; новыйBIN не собирался.

ТекущееHOLD825MHz/1210mV,1.643TH/s/24.36W,ASIC48.25C/VRM54.5C. Последние128samples (~63.5min) всеHOLD, средние1.660TH/s/24.51W,ASIC≤51C/VRM≤57C,allocationFailures0,минимумстеказадачижурнала2708. Primary8996accepted/17rejected/0missing/0failed. Кольцо64events отражает главным образомstandby-pool reconnect (~5.25h); полную9.7h историю оно не содержит.

Текущаязагрузкаce38e1f5 сохранила начальнуюjournal0x1105 на31.188s иTelemetry/psu_not_verified на41.182s при525MHz. Тогда общие/hash/power данные были актуальны706/993/706ms; неисправность датчиков илиБП этим не доказана. СейчасtelemetryFaultnone,lastFaulttelemetry — история. События8850d721 относятся кпредыдущейзагрузке. Ошибки при запуске не выдаются за текущийNVSсбой.

Статус испытаний: NVSmigration/savedupdates наустройстве PASS по предоставленному журналу; непрерывныйuptime9h44m подтверждён,24–72h иповедение приотключениипитания ещёнепроверены. Прямого доступа кплате нет. Продолжить туже версию/настройки до24h и72h, затем отдельно проверить контролируемую перезагрузку и долговечность сохранения.

## Профильная проверка HOLD по журналу7 — 2026-12-03

Сохранён исходный checkpoint3038907. Профильный runner проверяет фактические turbo.cpp/tuner.cpp/producer/journal: C++17/Werror/ASan/UBSan, строгий Turbo GET, старый counter предыдущей точки и лаг NEWnonce/OLDerror, voltage-only/manual изменения, отсутствующие ответы, rollback/hardware/User, HOLD больше24h, ограниченную архивную переоценку и сохранение последней проверенной низкой точки. Локально и в Actions эти проверки прошли. Новые поля журнала не меняют layout Event/Sample/Checkpoint.

Первыйrun47075855038 скомпилировал83fc9a9, но целевой Cppcheck остановил выпуск из-за границы массива multi-chip median вminer.cpp. Этот образ не выдаётся. После реального исправления snapshot/clamp/bounds исходникa30e9e5bc6f6ed9f5000c08d1ffe7eb30bdaa21c прошёл [run47077315884](https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/actions/runs/47077315884), включая повторные профильные проверки, сборку ESP32-S3/ESP-IDF5.3.2, целевой Cppcheck5модулей и проверку OTA. Повтора неизменённого исходника не было.

Независимо скачаны OTA/Source, сверены ESP image,manifest,все prepared/compilerinputs. BIN2039248bytes, SHA256 `3d00b26ac49869076f8bc041d1d85e8114fab7ed748b897d5d3b92b7a9d58ebd`,запас вOTA2155056bytes. АртефактGamma601-Production-OTA-a30e9e5bc6f6ed9f5000c08d1ffe7eb30bdaa21c доступен в указанномrun. Полный набор/Deslop/browser-аудит намеренно не запускались по запросу пользователя. На реальном устройстве новыйBIN ещё не испытан; журнал7 относится к9b804e0 и показывает падение производительности после26h.

## Журнал11: остановка после сетевого сбоя — 2026-12-07

aaa4a10 достиг48h19m34s на томжеboot1546578600, но критерий автономного восстановления не прошёл. Первая сохранённая потеря сети завершилась восстановлением825/1210 и420s VERIFY/HOLD. При следующей потере на171862.959s контроллер безопасно снизилсядо525/1150. На171892.687s monitor перевёл системуMining(4)->Connecting(3); через79ms health() вернулаSupply и включилаFatalLockout. Сеть вернуласьчерез7s, основнойпул —ещёчерез9s, однако FASTSEARCH осталсявыключен: reasonSupply,phaseOff,stateFatalLockout12,attempt2,retry0. Кконцуфайла —около35min на525MHz/1.056TH/s. Напряжение5.2031V,ток3.0541A,мощность15.8909W,температуры31.5/36C вмоментблокировки не подтверждают физический отказБП.

Причина вproduction-коде: любойstatus!=Mining считалсяSupply, который waiting-ветка сохраняет как постоянный аппаратный отказ. Исправление допускаетConnecting/NoWifi/SetupAP к прежним проверкам датчиков/предела питания, затем возвращаетNetwork. Поиск требуетMining,готовойStratum-сессии,30новыхполныхизмерений,backoff ипрежнейVERIFY. Board-off/Fault/Overheat и аппаратные/User-блокировки сохраняются.

Регрессия компилирует фактический controller; SysStatus копируется из production-header вместо старого двухзначного stub. Проверены3сетевыхстатуса,ожидание/возвратчерез30измерений,4блокирующихсистемныхсостояния,6одновременныхаппаратныхнарушений и5сохранённыхlatch-причин. Старыйgate воспроизводимо падает на новой проверкеNetwork; исправленный проходит. Профильный ASan/UBSan runner с RecoveryPolicy/API/phase/counter/journal/JS/provenance прошёл (`/workspace/network11-final-tests.log`). В prepared-исходниках противaaa4a10 изменены толькоturbo.cpp/version.txt. [Единственная новая OTA-сборка](https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/actions/runs/47818668926) дляcd3002a прошла: CI-профиль, ESP-IDF5.3.2/ESP32-S3, целевой Cppcheck, OTA/provenance/source packaging.

Скачанные OTA16060110545/Source16060070238 независимо сверены с доверенным verifier, SHA256, manifest,292prepared hashes икомпиляционнымmanifest1549entries. BIN`1.4.10-PROD-cd3002a`,2,039,248bytes,запас4MiB OTA2,155,056bytes; SHA256`695148cdb627592ec2c76558890874553d21937fa0ad286867559e5a92469cd9`. Файлы `/workspace/deliverables/axeforge-gamma601-cd3002a/ota`, исходники иartifact-verification.json рядом. Новый образ требует отдельного физического испытания: разрыв сети60–90s с сохранённым питанием, затем автоматические preflight/RESTORE/VERIFY/HOLD и24–72h работы. Аппаратные/User-защиты не обходить.

NVS: текущий archivePersistedtrue/error0; историческая4357на42h впоследствии устранена retry. Journal имеетвалиднуюflash-копию,error0,saved56/RAM57; последнее критическое событие моложе часового checkpoint. Последующийhash_counter_stale имеетвозраст17570ms при сетевомсбое, ане0msкакпрежняягонка. Полный48h-журнал вытеснен кольцами; повторные сборки/full audit/физическое испытание новойправки не проводились.

## Журнал10 установленногоaaa4a10 — 2026-12-06

Установлен именно доставленный образ: ELF SHA256 из диагностики совпал с app descriptor проверенного BIN. Boot1546578600, software reset3, аптайм13h00m28s. Текущий HOLD825MHz/1220mV,1.678TH/s/24.27W,ASIC45.75C/VRM51.75C. Пара не менялась12h56m32s; поколения счётчиков2/2,validtrue,возраст2.524s.

Все128 samples за63m30s находятся вLocked/HOLD: средние1.660TH/s/24.112W,errors0–0.3925% (среднее0.1161%),allocationFailures0,journal stack minimum2788. Повторного hash_counter_stale в сохранённых событиях нет. Единственное сохранённое критическое событие текущей загрузки — startup psu_not_verified на73.210s при525/1150; последующее восстановление достигло825/1220. СейчасtelemetryFaultnone/reasonCode0,retry/attempt0;lastFaulttelemetry — история. Power/OTA/upload_rejected из других критических записей относятся к предыдущемуboot663902437.

NVS: ошибки0,обаpersistedtrue,поколения45/45,обеV5 иcompact-копии присутствуют,614used/142free. Primary12243accepted/19rejected (~0.155%),missing/failed0. Все64 RAM-события —32пары переподключений резервногоpool1,работающего сwork0; на основнойpool0 их переносить нельзя. Кольца ограничены: полный журнал13h здесь не сохранён, поэтому отсутствие сохранённого сбоя не доказывает его отсутствие за всё время. Аптайм также не равен длительностиHOLD. Следующий этап —тотжеобраз/настройки до24/48/72h; по журналу10 код и BIN не менялись, тесты/сборка не повторялись.

## Журнал9: проверка гонки времени — 2026-12-05

На том же bootId достигнут аптайм25h25m19s. Текущий HOLD825MHz/1220mV,1.633TH/s/24.23W длится47m49s. NVS: ошибки0, persistedtrue, поколения39/39. Это подтверждает восстановление после сбоев, но не25h непрерывного HOLD. В журнале есть реальные сетевой сбой,5.1603% ASIC errors и превышение программного бюджета25.5W на875/1220; последнее завершилось полной VERIFY и HOLD825/1220 с сохранением напряжения.

Повторный hash_counter_stale сопровождается возрастом0ms. Найдена гонка: fresh() читала clock перед опубликованными метками. Новая метка могла оказаться на1ms впереди clock и дать unsigned-переполнение. Исправлен только порядок чтения. Шесть сценариев конкурентной публикации проверяют hash/general/both и перенос32-bit таймера. Отрицательный контроль: тот же production-контроллер со старым порядком падает на новой проверке; исправленный проходит. Сохранены проверки настоящих missing/stale/NaN/Inf и аппаратных блокировок.

Первоначальный профильный `scripts/test_hold.sh` прошёл: ASan/UBSan actual-controller, API schema, phase/HOLD, counter producer, journal, JS syntax, provenance. Лог `/workspace/hold9-focused.log`. На этом этапе чистая подготовка была заблокирована404 upstream `IsSasoriDev/AxeForge`; тесты выполнялись после стандартного применения всех патчей на свежем локальном клоне сохранённогоv1.4.10 (`e84c651c36a4b5f91c537577704245ded032592d`).

Продолжение: исходный pristine shallow Git-клон сохранён в `vendor`, SHA256`a0d963989250ac48cd881cba2874ae8beaa82d9fa66daeedbaf4b4ac636b9122`; подготовка проверяет checksum, Git fsck, точный commit и чистый tree до патчей. Стандартная подготовка и профильные тесты повторно прошли для нового сборочного исходника `aaa4a10`, без URL rewrite. Повреждённый cache отклонён до clone/apply. По сравнению с доставленнымa30e9e5 в prepared hashes изменились только `main/core/turbo.cpp` и `version.txt`. Лог `/workspace/hold9-offline-tests.log`. [Единственная OTA-сборка](https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/actions/runs/47487061166) прошла: подготовка/профильные тесты, ESP-IDF5.3.2/ESP32-S3, целевой Cppcheck, OTA/provenance/source packaging. Полный аудит и физическая проверка исправления не выполнялись.

Независимо скачаны OTA15919225602/Source15918946613. Проверены ESP image, SHA256, идентичность manifest/коммита,292prepared hashes и1549resolved compiler inputs. Образ`1.4.10-PROD-aaa4a10`,2,039,232bytes; запас в неизменённом4MiB OTA2,155,072bytes. SHA256`40f19fdf4e402389a1abdafb700711cb77f426603c3fcc0fa9eaa1063f6994d0`. Файлы `/workspace/deliverables/axeforge-gamma601-aaa4a10/ota`, исходники и`artifact-verification.json` рядом. Следующий этап — OTA на устройство и24–72h по HARDWARE_TEST_PLAN.md; опубликован артефакт Actions, без заявления полного release-аудита.

## Журнал8 установленногоa30e9e5 — 2026-12-04

Аптайм6h11m14s. ТекущийHOLD838запрошенных/837.5фактическихMHz,1210mV,1.640TH/s/24.73W,ASIC48.5C/VRM55.5C. Последняя подтверждённая838/1210 стоитпервой вэкспорте и сохранена. Счётчикиknown/valid,transitioningfalse, поколения4/4, возраст4.098s; после последнегоHOLD29samples даютсредние1.652TH/s/24.68W,errors0.0983–0.857%,allocationFailures0.

На5h46m58.720s отмеченTelemetry/hash_counter_stale. Контроллер снизилсядо525/1150, выдержалbackoff, восстановил837.5/1210 на20980.139s ипосле420s VERIFY вернулсявHOLD на21400.270s. Полныйцикл9m41.550s включал7min проверкинарабочейчастоте, анепростоя. ТеперьtelemetryFaultnone,lastFaulttelemetry—история,retry/attempt0. ПоследнееHOLDдлится14m34s,суточнаястабильностьэтимфайломнеподтверждена.

В снимке событияhashCounterAgeMs уже0,прочиеосновныевозрасты221ms. Возможное поступление ответа между проверкой и записью не позволяет доказать фактический10s обрыв, его причину или неисправностьASIC. По этому событию таймауты и код не менялись. Текущие ошибкиNVS0,обаpersistedtrue,поколения33/33,обаV5/compactслота присутствуют. Primary5616accepted/12rejected/0missing/0failed;pool1—резерв. Следующий этап:таже прошивка/настройки до24h,затем72h;полнаяпотеряпитанияещёнепроверена. Обновлены только отчёты, без новой сборки.

## Результаты исходного кандидата8f01d78

Локальная чистая интеграция прошла: весь native ASan/UBSan набор и строгие5 API-контракты, журнал и fault injection, Chromium/WebKit, Deslop Python/3 inlineJS, Cppcheck/Clang-Tidy host production-конфигураций. Логи зафиксированы в PROGRESS.md. Все исходные регрессионные сценарии сохранены; изменены ожидания там, где контракт теперь требует немедленного отсутствующего показания вместо старого значения и down-only safe rollback.

Финальная сборка ESP-IDF 5.3.2, native/ASan/UBSan, Deslop, Chromium/WebKit, проверка OTA и целевой Cppcheck четырёх модулей прошли в [Actions 46564329961](https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/actions/runs/46564329961) для `8f01d783f6560d55dce96ba20ff652ba092f08f4`. Скачанный образ независимо проверен: 2 020 336 байт; SHA256 `24ac4ebc500426436f9665f931dd3b512b962c3f874af235dd8bc84d51e99ef7`. BIN, manifest и исходники совпадают. Аппаратные испытания и физический iPhone не проверялись.

[Публичный prerelease](https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/releases/tag/v1.4.10-PROD-8f01d78) опубликован через [Actions 46602891521](https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/actions/runs/46602891521). Проверены SHA256 всех 10 assets до публикации и прямое публичное скачивание BIN после неё. Начальная ошибка upload HTTP401 устранена выполнением публикации внутри Actions. Firmware повторно не компилировалась: выпущен именно проверенный образ исходного успешного run. Markdown assets сохраняют снимок истории на начало публикации; этот файл содержит актуальный итог.
