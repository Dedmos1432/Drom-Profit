# Drom Profit Core Backend

FastAPI хранит анонимные выборки в PostgreSQL 17.6 и реализует API 1.0.0. [OpenAPI](../shared/openapi.yaml)

## Docker Compose для API 1.0.0

Выполняйте команды из `backend/`. Нужны Docker Engine, Compose с поддержкой `gw_priority` и OpenSSL. Первая сборка загружает образы и Python-зависимости. Имена проектов ниже выделены для локальной разработки и тестов. Скрипт создаёт секреты один раз и откажется перезаписывать существующий каталог.

```bash
mkdir -p .local
sh prepare-compose.sh dev .local/core-stage51-dev
sh prepare-compose.sh test .local/core-stage51-test

dev() { docker compose --env-file .local/core-stage51-dev/compose.env -p drom-core-stage51-dev "$@"; }
test_stack() { docker compose --env-file .local/core-stage51-test/compose.env -p drom-core-stage51-test --profile test "$@"; }
```

### Разработка и demo API

```bash
dev build backend
dev up -d --wait --wait-timeout 60 backend redis api-loopback
dev exec -T backend python -m app.infra_health backend
dev exec -T backend python -m app.infra_health redis
curl -fsS http://127.0.0.1:8000/openapi.json >/dev/null
```

Миграции применяет одноразовый сервис `migrate`. PostgreSQL healthcheck выполняет аутентифицированный `SELECT 1`. Проверка Backend запрашивает локальный HTTP и сверяет текущую ревизию БД с Alembic head. Проверка Redis выполняет аутентифицированный `PING`. Redis не входит в зависимости готовности API, поэтому сохранённые данные и demo-сценарии доступны при его остановке.

Redis 7.4.8 закреплён по digest и доступен только во внутренней сети проекта. У него нет порта на хосте. ACL разрешает только команды кэша и координации и ограничивает их ключами `drom:listing:*`, `drom:flight:*` и `drom:egress:*`. Удаление разрешено только для flight и slot. Используются выделенный том, AOF с `appendfsync always` и `noeviction`. Контейнер Backend читает URL из `DROM_REDIS_URL_FILE`. Подключение ограничено 250 мс, команда 500 мс по умолчанию. Значения задаются через `DROM_REDIS_CONNECT_TIMEOUT_MS` и `DROM_REDIS_COMMAND_TIMEOUT_MS`. Для теста вне Compose можно задать `DROM_REDIS_URL` с адресом отдельного Redis.

`DROM_REDIS_NAMESPACE` задаёт окружение ключей кэша, `DROM_LISTING_CACHE_TTL_SECONDS` задаёт TTL (1800 с по умолчанию). При cache miss, испорченной записи или отказе Redis demo читает локальный fixture. Проверка `app.infra_health redis` проверяет `PING` и чтение в пространстве кэша без записи. События `listing_cache outcome=hit|miss|invalid_miss|redis_fault|configuration_fault` в журнале Backend пригодны для подсчёта частоты и доли попаданий. События содержат только исход операции.

Для ранее созданных локальных секретов выполните обновление ACL на остановленных проектах. Обе команды сохраняют пароли и тома.

```bash
sed -i 's/ -@all +ping$/ -@all +ping +getrange +pttl +time +set +multi +exec +discard ~drom:listing:*/' \
  .local/core-stage51-dev/redis.acl .local/core-stage51-test/redis.acl
sed -i 's| +discard ~drom:listing:\*$| +discard +eval +get ~drom:listing:* ~drom:flight:* ~drom:egress:* (+del ~drom:flight:* ~drom:egress:*:slot)|' \
  .local/core-stage51-dev/redis.acl .local/core-stage51-test/redis.acl
sed -i 's|^user default off$|user default off resetpass -@all +select +multi +exec +set +del +pexpireat ~drom:listing:* ~drom:flight:* ~drom:egress:*|' \
  .local/core-stage51-dev/redis.acl .local/core-stage51-test/redis.acl
```

Redis 7.4 использует отключённого пользователя `default` при воспроизведении транзакций AOF. Его ACL разрешает операции восстановления, а `off resetpass` закрывает клиентскую аутентификацию.

### G2a и HTTP lifecycle

```bash
test_stack up -d --wait --wait-timeout 60 postgres-test redis-test
test_stack build tests
test_stack exec -T postgres-test postgres --version
test_stack run --rm --no-deps -e DROM_REDIS_URL_FILE=/run/secrets/redis_url tests python -m app.infra_health redis
test_stack run --rm --no-deps tests python -m pytest -q -p no:cacheprovider \
  tests/test_migrations.py tests/test_money_migration.py tests/test_core_schema.py \
  tests/test_core_http.py
```

Тестовый контейнер подключается к `drom_profit_test` по loopback в сетевом пространстве `postgres-test`. PostgreSQL хранит тестовые данные в tmpfs, pytest выделяет отдельную схему каждому тесту. Redis для тестов использует отдельную внутреннюю сеть, учётные данные и отдельный том.

### Redis-кэш и отказ Redis

```bash
test_stack run --rm --no-deps tests python -m pytest -q -p no:cacheprovider tests/test_listing_cache.py
test_stack stop redis-test
test_stack run --rm --no-deps -e DROM_TEST_REDIS_EXPECT_DOWN=1 tests python -m pytest -q \
  -p no:cacheprovider tests/test_listing_cache.py -k redis_is_stopped
test_stack up -d --wait --wait-timeout 60 redis-test
```

Для каждого сценария кэша используется отдельный тестовый namespace. Значения уходят по TTL.

### Координация Redis на синтетическом транспорте

`EgressCoordinator` предоставляет Core-операции flight и slot, выдаёт одноразовое разрешение на старт и сохраняет cooldown до возврата `429`. Прямое сохранение live-снимка в кэш закрыто. Публикация через координатор требует активного flight и успешного завершения hop. В журнале `listing_egress` фиксируются только исходы `wait`, `429`, `503` и `redis_fault`.

Проверка `python -m app.infra_health egress` требует `DROM_LISTING_EGRESS_SCOPE`, `DROM_LISTING_EGRESS_GENERATION` и запись управления с совпадающей политикой. Backend не инициализирует эту запись. Пустое состояние, несовпадение generation и незавершённый запрос без действующего slot оставляют внешние запросы закрытыми. Redis останавливает запуск при обрезанном AOF. При известной или возможной потере состояния требуется операционная сверка, новая generation и учёт остатка cooldown. Откат AOF с сохранённой generation сам по себе не обнаруживается. Выдача разрешения на реальном HTTP hop, нормализация заголовка `Retry-After` и операционная процедура восстановления входят в совместную работу с Listing Import.

```bash
test_stack up -d --wait --wait-timeout 60 postgres-test redis-test
test_stack build tests
test_stack run --rm --no-deps tests python -m pytest -q -p no:cacheprovider \
  tests/test_redis_egress.py tests/test_listing_cache.py

restart_id=$(openssl rand -hex 8)
restart_check() {
  test_stack run --rm --no-deps -e DROM_TEST_EGRESS_RESTART_ID="$restart_id" \
    -e DROM_TEST_EGRESS_RESTART_PHASE="$1" tests python -m pytest -q -p no:cacheprovider \
    tests/test_redis_egress.py -k aof_restart
}
restart_check seed
restart_check verify
test_stack restart redis-test
test_stack up -d --wait --wait-timeout 60 redis-test
restart_check verify

test_stack pause redis-test
(
  trap 'test_stack unpause redis-test' EXIT
  test_stack run --rm --no-deps -e DROM_TEST_REDIS_EXPECT_DOWN=1 -e DROM_TEST_REDIS_EXPECT_TIMEOUT=1 \
    tests python -m pytest -q -p no:cacheprovider tests/test_redis_egress.py -k redis_stopped
)

test_stack stop redis-test
test_stack run --rm --no-deps -e DROM_TEST_REDIS_EXPECT_DOWN=1 tests python -m pytest -q \
  -p no:cacheprovider tests/test_redis_egress.py tests/test_listing_cache.py -k 'redis_stopped or redis_is_stopped'
test_stack up -d --wait --wait-timeout 60 redis-test
```

### Полный Backend-прогон и demo smoke

После запуска `postgres-test` и `redis-test` и сборки `tests` выполните:

```bash
test_stack run --rm --no-deps tests python -m pytest -q -p no:cacheprovider --tb=short -rs
test_stack run --rm --no-deps \
  -v "$PWD/../tools:/srv/tools:ro" -v "$PWD/../docs:/srv/docs:ro" -v "$PWD/../assets:/srv/assets:ro" \
  tests sh -ec 'python --version && python -m pip check && PYTHONPYCACHEPREFIX=/tmp/drom-pycache python -m compileall -q app migrations tests && python /srv/tools/check_contract_fixtures.py && python /srv/tools/check_pydantic_vectors.py'
```

Фазы восстановления AOF, остановки и тайм-аута Redis запускаются отдельными командами из предыдущего раздела. В непрерывном прогоне эти тесты пропускаются.

```bash
dev build backend
dev up -d --wait --wait-timeout 60 backend redis
dev exec -T backend python -m app.infra_health backend
dev exec -T backend python -m app.infra_health redis
dev exec -T backend python - < tests/smoke_demo.py
dev restart backend
dev up -d --wait --wait-timeout 60 backend redis
dev exec -T backend python - < tests/smoke_demo.py
```

Smoke использует отдельную анонимную сессию и удаляет импортированную demo-карточку через подтверждение. Запускать его следует только в локальном demo-проекте.

### Остановка

```bash
dev down
test_stack down
```

Эти команды адресуют только указанные проекты и сохраняют именованные тома. При остановке тестового PostgreSQL его временные данные исчезают.

## Первоначальный MVP · историческая справка

На Linux нужен Docker Engine со сборщиком образов. На Windows и macOS используйте Docker Desktop. В Windows выберите режим Linux containers. Для публикации портов нужен Engine с поддержкой приоритета шлюза сети. Конфигурация проверена на Engine 29. Compose **2.33.1 или новее** поддерживает используемый параметр `gw_priority`. Версии сервера и Compose показывают `docker version` и `docker compose version`.

Клонируйте репозиторий целиком, вместе с `shared/`. Из корня перейдите в `backend/` командой `cd backend`. Все команды ниже выполняются из этого каталога.

### Создание локального .env

Команды создают `.env` из `.env.example` и записывают случайный пароль. Существующий файл остается прежним. Храните его для повторных запусков с тем же volume.

**Linux и macOS — Bash** (нужен `openssl`). Новый файл получает права `600`.

```bash
if [[ ! -e .env && ! -L .env ]]; then
  (
    umask 077
    set -o noclobber
    password=$(openssl rand -hex 32) &&
      sed "s/^POSTGRES_PASSWORD=$/POSTGRES_PASSWORD=$password/" .env.example > .env
  )
fi
```

**Windows — PowerShell**. Файл наследует права папки. Используйте личную папку с ограниченным доступом. Права можно проверить на вкладке **Безопасность** в свойствах файла.

```powershell
if (-not (Test-Path -LiteralPath .env)) {
    $bytes = [byte[]]::new(32)
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    $password = [BitConverter]::ToString($bytes).Replace('-', '').ToLowerInvariant()
    $template = Get-Content -LiteralPath .env.example -Raw
    $content = $template -replace '(?m)^POSTGRES_PASSWORD=(?=\r?$)', "POSTGRES_PASSWORD=$password"
    $stream = [IO.File]::Open((Join-Path $PWD.Path '.env'), [IO.FileMode]::CreateNew)
    $writer = [IO.StreamWriter]::new($stream)
    try { $writer.Write($content) } finally { $writer.Dispose() }
}
```

### Запуск

```text
docker compose -p drom-mvp-integration up --build -d --wait
docker compose -p drom-mvp-integration ps -a
```

Используйте один и тот же `-p drom-mvp-integration` для запуска, тестов, миграций и остановки. Compose использует это имя для собственных локальных образов и тома. Перед запуском проверьте, что порты 8000 и 55432 свободны. Порт 55433 требуется только для тестов из venv.

Политика `missing` позволяет Compose получить официальные образы PostgreSQL и Python для TCP-прокси при отсутствии локальной копии. При сборке Backend Docker использует базовый образ Python, а pip получает wheels из PyPI. Для автономного запуска заранее загрузите оба базовых образа и соберите образы проекта, затем выполните `docker compose -p drom-mvp-integration up --no-build --pull never -d --wait`.

Compose запускает PostgreSQL, дожидается его healthcheck и применяет `alembic upgrade head` в одноразовом сервисе `migrate`. Нормальное состояние этого сервиса после миграции — `Exited (0)`. Затем стартует API под UID 10001. Его HTTP-healthcheck проверяет ответ `/openapi.json`, а при старте само приложение проверяет доступ к таблице сессий. Для диагностики используйте `docker compose -p drom-mvp-integration logs migrate backend`. Контракт и fixtures все сервисы Python читают из `../shared`, смонтированного только для чтения.

- REST доступен по [127.0.0.1:8000/api](http://127.0.0.1:8000/api/cars). Для начала работы создайте сессию через `POST /api/session`.
- [Swagger UI](http://127.0.0.1:8000/docs) и [OpenAPI JSON](http://127.0.0.1:8000/openapi.json) доступны без токена. Стандартный Swagger UI FastAPI загружает ресурсы в браузере с CDN. При запрете внешней сети используйте JSON или локальный YAML.
- Порты хоста слушают только loopback. Сервисы `api-loopback`, `postgres-loopback` и `postgres-test-loopback` передают TCP в соответствующую внутреннюю сеть. API, PostgreSQL и тесты остаются во внутренних сетях Docker. Фактическую публикацию API показывает `docker compose -p drom-mvp-integration port api-loopback 8000`. Данные основной БД хранятся в именованном volume.

### Разработка, миграции и остановка

```text
docker compose -p drom-mvp-integration -f compose.yaml -f compose.dev.yaml up --build -d --wait
docker compose -p drom-mvp-integration run --rm migrate
docker compose -p drom-mvp-integration run --rm migrate python -m alembic check
docker compose -p drom-mvp-integration down
```

В режиме разработки изменения `app/**/*.py` видны Uvicorn через bind mount с автоперезагрузкой. После изменений зависимостей или миграций пересоберите образ. Обычный `down` сохраняет данные в volume. Для временной остановки достаточно `docker compose -p drom-mvp-integration stop`.

### Настройки

| Переменная | Назначение |
|---|---|
| `POSTGRES_PASSWORD` | Пароль локальной БД. Compose передает его контейнерам через окружение. |
| `DROM_DATABASE_URL`, `DROM_TEST_DATABASE_URL` | Для запуска с хоста используются loopback-порты 55432 и 55433. Контейнеры получают свои DSN из Compose. |
| `DROM_DB_POOL_SIZE`, `DROM_DB_MAX_OVERFLOW` | По умолчанию 10 постоянных и 5 дополнительных соединений на процесс. |
| `DROM_CORS_ORIGINS` | Точные origins Web через запятую, например `http://localhost:5173`. |
| `DROM_LISTINGS_SOURCE` | `demo` по умолчанию. Пустое значение выбирает `demo`. `drom` явно включает сетевой провайдер с обязательными настройками доступа. |
| `DROM_LISTINGS_ACCESS_APPROVED` | Локальный флаг `yes`, обязательный для `drom`. Его задают после получения письменного разрешения правообладателя. |
| `DROM_LISTINGS_HOSTS`, `DROM_LISTINGS_REDIRECT_HOSTS` | Точные разрешённые хосты через запятую для входных ссылок и межхостовых перенаправлений. Список входных хостов обязателен для `drom`. |
| `DROM_LISTINGS_FIXTURE` | При запуске вне Compose можно указать путь к разрешённому локальному JSON. Compose использует общий набор из read-only `../shared`. |
| `DROM_LISTINGS_EXTRA_FIXTURE` | Дополнительный JSON для Demo Provider. В стенде витрины используется `/srv/shared/fixtures/demo-showcase.json`. |

### Альтернативный запуск через venv

Нужен Python 3.11+ и свободный порт 8000. Подготовьте `.env` как описано выше. Для venv используются простые строки `ИМЯ=значение` из `.env.example`. PostgreSQL и прокси по-прежнему работают в Docker. Для автономного запуска заранее загрузите `postgres:17.6-bookworm` и `python:3.14.0-slim-bookworm` в локальное хранилище Docker.

**Linux и macOS — Bash**

```bash
python3 -m venv .venv
source .venv/bin/activate
set -a
. ./.env
set +a
export PGPASSWORD="$POSTGRES_PASSWORD"
```

**Windows — PowerShell**. Добавление Python из venv в `PATH` действует только в текущем окне и позволяет обойтись без запуска `Activate.ps1`.

```powershell
py -3 -m venv .venv
$env:Path = "$(Join-Path $PWD.Path '.venv/Scripts');$env:Path"
Get-Content -LiteralPath .env | ForEach-Object {
    if ($_ -match '^([A-Za-z_][A-Za-z0-9_]*)=(.*)$') {
        Set-Item -LiteralPath "Env:$($Matches[1])" -Value $Matches[2]
    }
}
$env:PGPASSWORD = $env:POSTGRES_PASSWORD
```

Далее команды одинаковы. Установка зависимостей нужна один раз. Для установки из локального каталога `wheelhouse/` используйте `python -m pip install --no-index --find-links=./wheelhouse -r requirements-dev.txt`.

```text
python -m pip install -r requirements-dev.txt
docker compose -p drom-mvp-integration up --pull never -d --wait postgres-loopback
python -m alembic upgrade head
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### Транзакции

Синхронные обработчики FastAPI используют SQLAlchemy и Psycopg в рабочих потоках. Проверка Bearer завершается до выполнения бизнес-операции. Она освобождает соединение до ожидания асинхронного импортера. Пул общий для чтения и записи.

Изменение карточки или вложенного объекта выполняется в `READ COMMITTED`. Первым блокируется принадлежащий владельцу автомобиль через `SELECT … FOR UPDATE`. Расходы, преимущества и заметки загружаются после блокировки. Денежный фактор и сброс подтверждения фиксируются вместе. Операция записи затрагивает одну карточку, ожидание ее блокировки ограничено 3 с. Список, карточка, саммари и сравнение формируют весь результат в одной транзакции `REPEATABLE READ READ ONLY`. Обработчик закрывает сессию чтения и возвращает соединение до валидации HTTP-ответа. PATCH вложенного объекта завершает транзакцию даже при совпадении переданных полей. В этом случае подтверждения сохраняются.

### Перенос существующих данных

Первичная ревизия `0001_core` создает схему в новой БД. Сервис не читает и не удаляет старые SQLite-файлы. Если данные понадобятся, сначала остановите запись старой версии и сделайте согласованную резервную копию SQLite средствами SQLite backup, включая данные из WAL. Проверьте копию и перенос на отдельной PostgreSQL. До записи проверьте диапазоны, текст с нулевыми байтами, дубли ключей, ссылки и ограничения. В одной транзакции перенесите сессии, карточки и затем вложенные записи, сохранив ID, хеши токенов, NULL и флаги. Сверьте числа строк, контрольные суммы и результаты расчетов. Переключение DSN требует отдельного решения после проверки. Сохраните исходную копию для возврата. При откате отдельно сверьте записи, созданные после переключения.

## Денежный контракт и миграция 0002

Core проверяет целые рубли и возвращает `422 amount_out_of_range` при выходе отдельной суммы или известного итога группы за согласованный диапазон. Расходы и преимущества проверяются под блокировкой карточки. Отклонённая запись сохраняет прежние данные и подтверждения.

На согласованном снимке старой базы запустите `python -m app.money_audit` из `backend/` с локально заданным `DROM_DATABASE_URL`. Команда использует read-only транзакцию и возвращает агрегированные количества. Перед `alembic upgrade head` остановите старых писателей. Миграция повторяет аудит под блокировкой, добавляет именованные проверки столбцов и отменяется при нарушениях. [Порядок выкладки и отката](../docs/MONEY_CONTRACT.md#проверка-старых-данных-и-миграция)

## Проверка через Swagger

1. Выполните `POST /api/session`. Введите полученный токен в **Authorize** без префикса `Bearer`. Клиент хранит токен между запусками для доступа к своей выборке.
2. Для демонстрационного предпросмотра отправьте `{"url":"https://auto.drom.ru/demo/1.html"}` в `POST /api/cars/import`. Результат с `source=demo` берется из [синтетических данных](../shared/fixtures/import-listings.json). Для сохранения отправьте подтвержденные данные в `POST /api/cars`. При ручном вводе передайте `source=manual`, `brand`, `model` и `price`.
3. Добавьте расходы, преимущества и заметки во вложенных маршрутах. Введите `amount: null` для неизвестной суммы и `amount: 0` для известной нулевой суммы. После проверки данных подтвердите рассмотренные категории через `PATCH /api/cars/{car_id}`.
4. Получите карточку и `GET /api/cars/{car_id}/summary`. Для сравнения отправьте минимум два уникальных ID своих карточек в `POST /api/comparison`.

Сравнение возвращает элементы в порядке запроса. При неполных данных разницы предварительные. При двойном учете оснащения разницы возвращаются как `null`. Для конфликтов факторов внутри одной карточки API возвращает `422` с кодами `duplicate_factor` или `conflicting_equipment`.

## Импортер

Фабрика приложения создаёт адаптер один раз на экземпляр FastAPI. Штатный Uvicorn создаёт один экземпляр приложения и импортера на процесс. Адаптер делегирует выбор источника `importer_from_env()`. Demo Provider загружает три синтетические записи из `shared/fixtures/import-listings.json` и работает автономно. В тестах `create_app(importer=...)` принимает асинхронный callable, возвращающий `app.schemas.ListingData`. [Фабрика приложения](app/main.py) · [Адаптер](app/services/listing_import.py)

Маршрут проверяет тело и Bearer. Авторизация возвращает соединение PostgreSQL в пул до ожидания импортера. Адаптер преобразует неизменяемый dataclass через `ListingData.model_validate(data.as_dict())`. Предпросмотр доступен по `POST /api/cars/import`. Для записи используйте отдельный `POST /api/cars` с отредактированными данными. [Маршрут](app/api/cars.py) · [Авторизация](app/api/sessions.py)

| HTTP | Код | Условие |
|---|---|---|
| 400 | `invalid_url` | Строка URL не проходит проверку Core или Parser. |
| 401 | `unauthorized` | Bearer отсутствует или недействителен. |
| 403 | `source_forbidden` | Запрет источника, ограничение частоты или страница проверки. |
| 404 | `listing_unavailable` | В demo-наборе отсутствует запись с допустимым URL либо сетевой источник пометил объявление недоступным. |
| 422 | `validation_error` | Ошибка структуры запроса. |
| 502 | `parse_error` | Ошибка разбора либо результат не проходит валидацию Core. |
| 503 | `source_unavailable` | Ошибка доступности источника. |

Ответ ошибки содержит `code` и пользовательское `message`. Неожиданные исключения обрабатываются существующим обработчиком `500 internal_error`. В demo-режиме доступны `https://auto.drom.ru/demo/1.html`, `/demo/2.html` и `/demo/3.html` на том же хосте. Parser приводит регистр хоста к нижнему и отбрасывает query и fragment. Он требует HTTPS, точный хост и путь объявления с `.html`. Явные порты и учётные данные в URL отклоняются.

Предпросмотр и детальный GET передают `image_urls`. Список, POST и PATCH возвращают основную ссылку `image_url`. Три demo-объявления показывают состояния с тремя, одной и нулём фотографий. Ссылки ведут на локальные JPG в Web. Миграция `0003_car_gallery` переносит основные фотографии старых карточек в упорядоченный массив. При откате сохраняется только основной снимок. [Контракт и команды проверки галереи](../docs/PHOTO_GALLERY_CONTRACT.md)

## Локальная проверка сохранённых объявлений

Шесть сохранённых страниц проверены без обращения к источнику. Сетевую конфигурацию Core можно проверить с подставным транспортом. [Манифест, команды и результаты](../docs/REAL_LISTING_VALIDATION.md)

### Разрешённый сетевой тест

Подключите `compose.live.yaml` явно и используйте отдельный Compose-проект. Дополнительную сеть с исходящим доступом получает только Backend. PostgreSQL остаётся во внутренней сети, его прокси на хост вынесен в профиль `host-db`. API по-прежнему доступен через loopback. Команды и текущий блокер доступа описаны в отчёте этапа 8.4.2. [Сетевой стенд](../docs/LIVE_LISTING_VALIDATION.md)

## Подключение Web на этапе 8.3

1. В локальном окружении Backend задайте `DROM_CORS_ORIGINS=http://localhost:5173` или точный origin вашего Web. Запустите Backend командой выше.
2. В рабочем дереве Web установите `VITE_API_MODE=real` и `VITE_API_BASE_URL=http://127.0.0.1:8000`. Выполните `npm ci` и `npm run dev` из каталога `web/`.
3. Проверьте анонимную сессию, предпросмотры `/demo/1.html`–`/demo/3.html`, редактирование, сохранение, восстановление сессии, расходы, преимущества, заметки, Summary, Comparison и ошибки. Для ссылок `101–105` в режиме real используйте отдельный Compose-проект и заполните сессию через Web. [Запуск витрины](../docs/DEMO_SHOWCASE.md)

## Тесты

Тестовый контейнер использует сетевой namespace отдельного `postgres-test` и подключается к `drom_profit_test` по loopback. Каждый тест мигрирует собственную временную схему. Для запуска pytest из venv запустите сервис `postgres-test-loopback`, который публикует тестовую БД на порту 55433 хоста. Для первого запуска тестового образа нужна согласованная сборка.

```text
docker compose -p drom-mvp-integration --profile test build tests
docker compose -p drom-mvp-integration --profile test up -d --wait postgres-test
docker compose -p drom-mvp-integration --profile test run --rm --no-deps tests python -m pytest --collect-only -q -p no:cacheprovider
docker compose -p drom-mvp-integration --profile test run --rm --no-deps tests
docker compose -p drom-mvp-integration --profile test run --rm --no-deps tests python -m pytest -q -p no:cacheprovider tests/listings/test_listings_http_worker.py
docker compose -p drom-mvp-integration --profile test stop postgres-test
```

Единый прогон собирает тесты Core, `tests/listings` и `tests/test_listing_integration.py`. Общий `conftest.py` использует `socket.AF_UNIX`. Для полного прогона на Windows используйте Linux-контейнеры. Отдельные тесты Parser могут запускаться без PostgreSQL в его исходном Python-окружении.

Для нагрузочной проверки используйте отдельный Compose-проект `drom-mvp-performance`. Явный запуск `tests/load_postgres.py` поднимает один Uvicorn внутри Linux-контейнера. По умолчанию проверяются 1, 10, 25, 50, 75 и 100 конкурентных клиентов, по 5 сценариев и 9 запросов за сценарий. Настройки `DROM_LOAD_CLIENTS`, `DROM_LOAD_ROUNDS` и `DROM_LOAD_WAVES` задают состав прогона. `DROM_LOAD_GALLERY_PHOTOS=28` добавляет синтетические ссылки в карточки и проверку детального GET в каждом сценарии. JSON содержит задержки по маршрутам, RPS, HTTP-статусы, SQLSTATE и метрики пула, потоков и процесса. [Команды нагрузочного прогона](../docs/BACKEND_PERFORMANCE.md#воспроизведение)
