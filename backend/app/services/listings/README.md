# Listing Import v1

[Listings → Core](../../../../docs/parser-core.md) и [Redis](../../../../docs/redis-operations.md) задают правила импорта. [Результаты офлайн-разбора](OFFLINE-REPLAY.md).

## Python

`LiveParser.canonicalize(url)` возвращает `source`, `provider_mode`, строковый `listing_id` и `canonical_url` или типизированную ошибку. Live URL требует HTTPS, точного хоста и числового ASCII ID длиной 4–12 знаков без ведущего нуля. Credentials, порты и demo-пути отклоняются. Query и fragment исключаются.

`LiveParser.fetch_normalized(target)` возвращает валидированный envelope со снимком либо `kind=failure` и кодом. Снимок сохраняет исходную каноническую ссылку, UTC-время, строковые поля и целую рублёвую цену. Исходный люк и неподтверждённая оценка имеют значение `null`. Для подтверждённой пары «отличная цена» и `dealType=5` сумма берётся из привязанного к объявлению состояния виджета. Объём сериализуется JSON-числом, пропуски остаются `null`, явные нули сохраняются.

`LiveImportAdapter` вызывает валидатор Core и его `EgressCoordinator.snapshot`. Cache hit обслуживается без worker. Адаптер применяет текущую политику текста и фото также к ранее сохранённому снимку. При изменении политики переключите cache namespace и согласуйте обработку прежних ключей и AOF с владельцем Redis. На cache miss для каждого запроса, включая redirect, worker после проверки DNS/IP и TLS ждёт разрешения от родителя. Родитель резервирует slot и фиксирует старт в Redis. Worker проверяет дедлайн разрешения перед записью GET в сокет. После закрытия ответа родитель подтверждает исход. Если дочерний процесс потерян после возможной отправки, pending остаётся в Redis. Worker ограничен 15 с и 2 000 000 байтами, максимум тремя redirect того же объявления.

`invalid_url` и `unsupported_source` возвращаются до HTTP. `source_forbidden` означает явный запрет или проверку, `listing_unavailable` — снятие или отсутствие, `missing_price` — отсутствие корректной цены. `source_identity_mismatch` означает потерю подтверждённой идентичности, `source_invalid_response` — неподдерживаемый ответ, `source_unavailable` — временный сбой или недоступный gate. HTTP 429 передаёт типизированную длительность через IPC. Core отвечает 429 только после подтверждения записи cooldown. Некорректный заголовок использует общий fallback, чрезмерный срок переводит authority в paused. Автоматических повторов на запрет или ограничение нет.

Исторические `ListingData`, `DromHtmlProvider` и fixtures API 0.3.0 используются только для офлайн-совместимости. Исторический путь внешнего HTTP завершится `source_unavailable`.

## Локальный demo и тесты

В обычном запуске FastAPI выбирает `DemoParser` и шесть синтетических снимков v1. Команды подготовки отдельного проекта и запуска приведены в [Backend README](../../../README.md). Используйте отдельное имя проекта и отдельный каталог секретов. Если порт `127.0.0.1:8000` уже занят demo, запустите в новом проекте только тестовый профиль без `api-loopback`.

Из `backend/` выполните команды в POSIX shell. В Windows пути в `compose.env` должны быть в форме `C:/...`, если Compose запущен через PowerShell.

```bash
mkdir -p .local
sh prepare-compose.sh test .local/listing-import-test
test_stack() { docker compose --env-file .local/listing-import-test/compose.env -p drom-listing-import-test --profile test "$@"; }
test_stack up -d --wait --wait-timeout 60 postgres-test redis-test
test_stack build tests
test_stack run --rm --no-deps tests python -m pytest -q -p no:cacheprovider --tb=short -rs
```

Повтор локального разбора из корня worktree в PowerShell. Флаг `--inspect-description` учитывает текст только в памяти. Команда выводит счётчики, а `--mapping` отдельно создаёт локальный TSV с ID и URL. Хост фото ниже использован только для проверки сохранённой разметки.

```powershell
$env:PYTHONPATH = (Resolve-Path -LiteralPath 'backend').Path
python -B backend/tests/listings/replay_v1.py 'C:/DromProfit/ParserSamples' --host auto.drom.ru --photo-host s12.auto.drom.ru --inspect-description --mapping backend/.local/listing-import-test/offline-identities.tsv
```

## Подключение live после G3

FastAPI штатно выбирает live-адаптер при явном режиме и корректных параметрах. До smoke проверьте согласованные хосты, политику хранения, отдельный Redis с AOF `appendfsync always` и `noeviction`, generation и policy, разрешение на каждый hop и список URL. [Инструкция для Windows PowerShell](LIVE-STAND.md). Существующий demo-проект и его Redis authority к smoke не относятся.

| Переменная | Назначение |
| --- | --- |
| `DROM_LISTINGS_SOURCE=drom` | Явный запрос режима live. DTO использует `provider_mode=live` |
| `DROM_LISTINGS_ACCESS_APPROVED=yes` | Согласованный допуск программного импорта |
| `DROM_LISTINGS_HOSTS`, `DROM_LISTINGS_REDIRECT_HOSTS` | Точные списки хостов через запятую |
| `DROM_LISTINGS_DESCRIPTION_ALLOWED=yes` | Включить хранение исходного текста только при согласованной политике |
| `DROM_LISTINGS_MAX_REDIRECTS` | От 0 до 3, по умолчанию 3. Для первого smoke используется 0 |
| `DROM_LISTINGS_PHOTO_HOSTS` | Точные согласованные хосты фото, пустое значение выключает передачу URL |
| `DROM_LISTING_EGRESS_SCOPE`, `DROM_LISTING_EGRESS_GENERATION` | Общая Redis authority и ожидаемая generation |
| `DROM_REDIS_NAMESPACE` | Изолированное пространство cache и flight |
| `DROM_LISTING_HTTP_MIN_INTERVAL_MS`, `DROM_LISTING_WAIT_TIMEOUT_MS`, `DROM_LISTING_OPERATION_TIMEOUT_MS` | По умолчанию 3000, 10000 и 30000 мс |

Проверку `python -m app.infra_health egress` выполняйте внутри выделенного Backend. Transport limits 5/10/15 с и максимум три redirect можно уменьшить через `HttpLimits`. Для первого smoke заранее зафиксируйте общий бюджет, включая redirect, и минимальное число ссылок Team Lead. При 403, CAPTCHA, 429 или неопределённом состоянии остановите соответствующие обращения. Остановите Backend выделенного проекта командой `docker compose ... stop backend`. При паузе не удаляйте том или ключ authority. Восстановление требует подтверждённого исхода pending и соблюдения оставшегося cooldown. При потере AOF или неопределённой generation сохраняется pause до операционной сверки.
