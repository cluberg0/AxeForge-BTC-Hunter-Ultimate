# Caveman: локальные инструменты

Установлены официальный CLI **5.1.0**, подписанные компоненты `bin-v5.1.0` и Blocks **0.1.0-rc.5**. Версии, commit SHA и npm integrity закреплены в [versions.json](versions.json). Инструкции изучены в официальных `INSTALL.md`, `docs/technical/cli-reference.md`, `configuration.md` и `learn.md`.

## Что действительно работает

| Функция | Результат проверки |
|---|---|
| Read Less | `shrink --file` и `compress --type log` работают локально; оригинал восстанавливается через CCR побайтно. Автоопределение типа на исследованных файлах оставляло текст без сжатия. |
| Waste Fixes | Локальный `learn` запускается без сети. Найдено 0 доступных историй Codex; экономия на живых сессиях не измерена. Прогрев кеша отключён. |
| Blocks | `json-peek` установлен, проверен и выполняется; индекс и skill сохранены в репозитории. Это запрос структуры JSON, а не восстановимое сжатие всех значений. |
| Browse | Снимок, read-only eval, восстановление и закрытие проверены на локальной HTTP-странице в отдельном network namespace. Внешних маршрутов не было; общий Chrome не затронут. `data:` запрещён административной политикой Chromium — политика не менялась. |

Полное перехватывание запросов управляемого Codex не подключено. Провайдерный proxy, `enable`, запуск агента через Caveman и настройки усилия рассуждений намеренно не используются. Вместо них новые сессии получают инструкции из `AGENTS.md` и вызывают локальные инструменты. Модель, конфигурация Codex и hooks не изменены.

## Установка и конфиденциальность

Требуются Linux x86_64, Node.js >=22.13, Python >=3.10, npm, curl и sha256sum:

```sh
bash tooling/caveman/bootstrap.sh
bash tooling/caveman/native.sh version
```

Установка загружает только пакеты и бинарные компоненты из npm/GitHub, проверяет npm integrity и контрольную сумму Blocks. Проверку подписанных компонентов выполняет официальный CLI. npm lifecycle scripts, audit и fund отключены. В репозиторий не добавляются `node_modules` или бинарники.

Состояние по умолчанию находится в `~/.local/state/axeforge-caveman`, CLI — в `~/.local/share/axeforge-caveman`. Пути переопределяются через `AXEFORGE_CAVEMAN_HOME` и `AXEFORGE_CAVEMAN_PREFIX`. Установщик не выполняет onboarding, не меняет agent routing и не задаёт модель или reasoning profile.

Перед каждым вызовом обёртка задаёт `DO_NOT_TRACK=1`, `CAVEMAN_TELEMETRY=0`, `CAVEMAN_CACHE_WARM=off`. Установщик также сохраняет `telemetry off` для CLI и Blocks. Регистрация, платные API, cloud sync и серверное сжатие не требуются. Сырые оригиналы адаптера хранятся вне Git: каталоги 0700, файлы 0600. Эти инструменты не заменяют редактирование секретов перед публикацией.

## Команды

```sh
# Оригинал остаётся доступен через ссылку CCR в результате.
bash tooling/caveman/native.sh shrink --file /path/build.log
bash tooling/caveman/native.sh compress --type log < /path/build.log
bash tooling/caveman/native.sh retrieve CCR_HANDLE

# Проверенный встроенный блок читает только файл проекта.
bash tooling/caveman/native.sh blocks run json-peek --path .blocks/fixtures/json-peek/sample.json
bash tooling/caveman/native.sh learn --since 7d

# Самодостаточный fallback без npm, сети и модели.
python3 tooling/caveman/compact.py json /path/diagnostics.json
python3 tooling/caveman/compact.py json /path/diagnostics.json --keys manifest system nvs
python3 tooling/caveman/compact.py tests /path/native-test.log
python3 tooling/caveman/compact.py command -- executable literal_arguments
python3 tooling/caveman/compact.py retrieve RAW_PATH --sha256 SHA256 --output /path/original.log
```

Fallback удаляет только незначимые пробелы JSON, сохраняет исходные числовые лексемы и повторяющиеся ключи. `--keys` является явной проекцией: количество исключённых полей и ссылка на оригинал остаются видимыми. Текстовый RLE группирует только точные повторы строк. Сводка тестов сохраняет предупреждения, ошибки и диагностический контекст; ожидаемые fault-injection результаты не превращаются в ложные падения.

Командный адаптер не использует shell и возвращает код дочернего процесса. Вывод сохраняется потоково; ограничен размер представления, а не оригинала. Явный `--max-capture-bytes` может остановить процесс: тогда результат отмечает неполный захват и неизвестный первоначальный код завершения. Сводка не является доказательством успешного теста — проверяйте exit code и при необходимости исходный журнал.

Browse разрешён обёрткой только при отсутствии не-loopback маршрутов. Для него создавайте отдельный `unshare -Urn` namespace, поднимайте только `lo`, используйте собственный профиль Chromium и локальный HTTP fixture. Проверка применяла отдельный launcher с `--no-sandbox` внутри mapped-root namespace. Не меняйте системные URL-политики и не используйте общий браузер. Для обычного чтения исходников Browse не нужен.

## Реальная экономия

Независимая токенизация: `tiktoken==0.12.0`, `o200k_base`. Это контрольная BPE-метрика, а не измерение биллинга текущей модели. В стоимость выхода включены метаданные и ссылки на оригиналы.

| Проверка | До | После | Экономия |
|---|---:|---:|---:|
| Read Less `shrink`, настоящий build.log | 61 388 | 45 864 | 25,29% |
| Read Less, явный тип log | 61 388 | 46 833 | 23,71% |
| Fallback, настоящий вывод native-тестов | 3 120 | 2 553 | 18,17% |
| Fallback, полная минификация манифеста | 105 716 | 100 105 | 5,31% |
| Контролируемая команда с exit 7 | 734 | 331 | 54,90% |

Все проверенные оригиналы восстановлены побайтно. Команда с ошибкой сохранила exit 7 и строку ERROR. Это не обещание одинаковой экономии на любом входе: RLE обычных журналов увеличил результат на 17,79–20,21%, маленький Blocks fixture — на 16,38%. У Browse большой процент относится к поисковой проекции accessibility tree, а не универсальному сжатию. Без необходимости не загружайте весь файл в контекст.

Отчёты: [JSON](reports/local-benchmark.json), [Markdown](reports/local-benchmark.md), [предыдущие попытки](reports/benchmark-attempts.json). Они содержат hashes, команды, ограничения и отрицательные результаты.

## Повторение проверок

```sh
python3 -m unittest discover -s tooling/caveman -p test_compact.py
bash tooling/caveman/native.sh blocks verify --check
```

Для измерений установите отдельное окружение из `requirements-metrics.txt` и заранее подготовьте локальный кеш `o200k_base`. Проверенный SHA256 статического encoding-файла: `446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d`. Сам benchmark выполняется без внешней сети:

```sh
unshare -Urn -- /path/metrics/bin/python tooling/caveman/benchmark.py \
  --native-log /path/native.log --manifest /path/build-manifest.json \
  --build-log /path/build.log --cli /path/caveman --engine /path/caveman-engine \
  --proxy /path/caveman-proxy --blocks /path/caveman-blocks \
  --state-dir /private/path/outside-repository
```

12 benchmark-сценариев и 10 unit-тестов прошли. Полные firmware-тесты или сборка для этой интеграции не запускались; код прошивки не менялся.
