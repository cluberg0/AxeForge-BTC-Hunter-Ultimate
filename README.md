# AxeForge BTC Hunter Ultimate — Gamma601

Текущий кандидат **HOLD/восстановление 1.4.10-PROD-aaa4a10**: [OTA ZIP: BIN, SHA256SUMS, manifest](https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/actions/runs/47487061166/artifacts/15919225602), [точные исходники](https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/actions/runs/47487061166/artifacts/15918946613), [успешная сборка](https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/actions/runs/47487061166). Исправлена гонка времени, способная создавать ложный `hash_counter_stale`; сохранены исправления журнала7. Профильные ASan/UBSan-тесты, сборка ESP-IDF5.3.2, целевой Cppcheck и независимая проверка образа/исходников прошли. Полный аудит и физическое испытание нового BIN не выполнялись. Подробности — [TEST_REPORT.md](TEST_REPORT.md).

Архивный [релиз9b804e0](https://github.com/cluberg0/AxeForge-BTC-Hunter-Ultimate/releases/tag/v1.4.10-PROD-9b804e0) исправил Configure→Start/NVS; журнал7 выявил последующее снижение производительности. Следующийa30e9e5 исправил счётчики ASIC/HOLD; журналы8–9 подтвердили восстановление и сохранение NVS, но выявили гонку актуальности, устранённую в текущем кандидате.

В предыдущем `fe7ec11` журнал пользователя подтвердил повторную0x1105: компактная копия сохранилась, но следующая запись журнала и карты не поместилась. Этот результат не выдаётся за успех NVS; причина и проверки дополнительного исправления описаны в [TEST_REPORT.md](TEST_REPORT.md).

Локальная интеграция Caveman: [установка, реально работающие функции и измерения токенов](tooling/caveman/README.md). Она не меняет прошивку, модель или глубину рассуждений.

Прошивка Bitaxe Gamma601, ESP32-S3, один BM1370. Исходная основа [AxeForge v1.4.10](https://github.com/IsSasoriDev/AxeForge/tree/v1.4.10), commit `e84c651c36a4b5f91c537577704245ded032592d`, GPL-3.0. Production-разработка продолжается от `fix/nvs-fastsearch-1105` без отката предыдущих исправлений.

FASTSEARCH — единственный автоматический контроллер Gamma. Короткий поиск не означает подтверждение: выбранная точка проходит полный прогрев/измерение и только затем HOLD. Восстановление сети и временной телеметрии проходит через безопасный режим, preflight, свежие измерения, ограниченный backoff и повторную VERIFY. Опасное питание, перегрев, аппаратная ошибка или ручная остановка не дают автоматического разрешения нового разгона.

Карты V5 содержат до четырёх проверенных режимов с CRC/версиями/привязкой к аппаратуре и питанию, две чередующиеся копии и ограниченные записи. Ошибка flash не останавливает исправный майнинг. Настройки Wi-Fi, пулов и кошелька не стираются.

В «Система» доступны «Скачать полный журнал» и «Отправить диагностику». `GET /api/diagnostics` потоково выдаёт ограниченный JSON: manifest, events, telemetry, fastsearch, system, nvs, network, crash. Он содержит измерения до аварийного отката и критические события предыдущего запуска при наличии checkpoint, без паролей и авторизации.

## Сборка и проверка

Единый источник последовательности патчей — [scripts/prepare.sh](scripts/prepare.sh). ZIP сохраняется как историческая закреплённая основа. Все конечные изменения находятся в отслеживаемых генераторах и `production/`; `project/upstream` — воспроизводимая производная. Не применяйте старую сокращённую последовательность overlay из архивных workflow.

```sh
bash scripts/prepare.sh             # новый project/, существующий не перезаписывает
bash scripts/test.sh                # фактический production C++, ASan/UBSan
bash scripts/static_analysis.sh
python3 scripts/architecture_audit.py project
python3 project/tests/browser.py
BROWSER=webkit python3 project/tests/browser.py
# После активации ESP-IDF строго v5.3.2:
bash scripts/build.sh
```

Native зависимости: g++, make, mbedTLS, cJSON, Python PyYAML/jsonschema, Node.js. Browser: Playwright1.62.0, Chromium/WebKit. Версии Deslop и индексаторов закреплены в [production workflow](.github/workflows/single-tuner-v2.yml). Проверяется реальный JS конечного HTML; фиктивные исходники не создаются. Cppcheck/Clang-Tidy проверяют production/native-конфигурацию. Тесты и сборка сверяют отпечатки исходников и зеркала turbo/UI.

Версия `1.4.10-PROD-<SHA7>`, имя BIN и manifest привязаны к сборочному коммиту. `build-manifest.json` фиксирует дату, SHA256 входов/образа и размер. Устаревшие workflow остановлены с объяснением; публикации BIN из фиксированных старых run больше нет.

## Установка и границы проверки

- [OTA с iPhone и откат](OTA_UPDATE.md)
- [Изменения](CHANGELOG.md)
- [Фактические проверки и ограничения](TEST_REPORT.md)
- [Ход работы и ссылки на CI](PROGRESS.md)
- [Физическое испытание 24–72 часа](HARDWARE_TEST_PLAN.md)

Не прошивайте ZIP или таблицу разделов через OTA. Результат CI — кандидат для пользовательского испытания, а не доказанная физическая стабильность. Исторические 838MHz/1230mV и 800MHz/1210mV не являются гарантированными настройками и не применяются вслепую. Максимум исследования 1000MHz/1300mV не отключает ограничения тока, напряжения, вентилятора и температур.
