# Backend

Core Backend Drom Profit обслуживает анонимные выборки автомобилей, пользовательские записи и расчёт стоимости через REST API 3.0.0.

## Стек

Python 3.14.10, FastAPI, Pydantic 2, SQLAlchemy 2, Psycopg 3, PostgreSQL 17.6, Alembic и Redis 7.4.8. Зависимости устанавливаются из [requirements.txt](requirements.txt) и [requirements-dev.txt](requirements-dev.txt).

## Структура проекта

| Путь | Назначение |
|---|---|
| `app/main.py`, `app/routes.py`, `app/wire.py` | FastAPI, маршруты и HTTP DTO |
| `app/domain.py`, `app/store.py`, `app/schema_v2.py` | Пользовательские записи, экономика, PostgreSQL и replay |
| `app/services/` | `demo_adapter.py` — граница Parser–Core, `listing_cache.py` — кэш снимков, `egress.py` — координация запросов |
| `migrations/`, `tests/` | Alembic и серверные проверки |

## Конфигурация

Клонируйте репозиторий вместе с `shared/`. Выполняйте команды из `backend/`. Нужны Docker Engine, Compose 2.33.1+ с поддержкой `gw_priority`, POSIX shell и OpenSSL. Первая сборка загружает образы и Python-зависимости.

Создайте отдельные секреты для разработки и тестов. При повторном запуске используйте те же каталоги и имена проектов.

```bash
mkdir -p .local
sh prepare-compose.sh dev .local/core-demo
sh prepare-compose.sh test .local/core-test

dev() { docker compose --env-file .local/core-demo/compose.env -p drom-core-demo "$@"; }
test_stack() { docker compose --env-file .local/core-test/compose.env -p drom-core-test --profile test "$@"; }
```

Локальные настройки задаются в соответствующем `compose.env`. Каталог `.local/` исключён из Git. Скрипт создаёт пароль PostgreSQL и файлы Redis URL и ACL. Compose монтирует файлы Redis как секреты.

| Переменная | Назначение |
|---|---|
| `DROM_LISTINGS_SOURCE` | По умолчанию `demo` с [шестью синтетическими снимками](../shared/fixtures/import-snapshots.json). `showcase` объединяет локальные и разрешённые реальные импорты в одной выборке. `live` и совместимый `drom` используют [параметры live-стенда](app/services/listings/LIVE-STAND.md). |
| `DROM_CORS_ORIGINS` | Точные origins Web через запятую, например `http://localhost:5173`. По умолчанию список пуст. |
| `DROM_DB_POOL_SIZE`, `DROM_DB_MAX_OVERFLOW` | 10 постоянных и 5 дополнительных соединений на процесс по умолчанию. |
| `DROM_DATABASE_URL`, `DROM_TEST_DATABASE_URL` | Compose задаёт отдельные DSN для API и pytest. При запуске Python вне Compose используются `postgresql+psycopg` и отдельная локальная тестовая БД `drom_profit_test`. |
| `DROM_REDIS_URL_FILE` | Путь к файлу с Redis URL. При запуске Python вне Compose можно задать `DROM_REDIS_URL` с адресом отдельного Redis. |
| `DROM_REDIS_CONNECT_TIMEOUT_MS`, `DROM_REDIS_COMMAND_TIMEOUT_MS` | Тайм-ауты подключения и команды, 250 и 500 мс по умолчанию. |
| `DROM_REDIS_NAMESPACE`, `DROM_LISTING_CACHE_TTL_SECONDS` | Пространство имён кэша и TTL, 1800 с по умолчанию. |

Остальные настройки Redis описаны в [redis-operations.md](../docs/redis-operations.md).

## Запуск

Для подключения Web добавьте его origin в `.local/core-demo/compose.env` перед запуском. Освободите порт `127.0.0.1:8000`.

```bash
dev build backend
dev up -d --wait --wait-timeout 60 backend redis api-loopback
dev exec -T backend python -m app.infra_health backend
dev exec -T backend python -m app.infra_health redis
curl -fsS --retry 5 --retry-all-errors --max-time 10 http://127.0.0.1:8000/openapi.json >/dev/null
```

PostgreSQL и Redis доступны внутри сети Compose. На хост публикуется только API через `api-loopback`. Backend readiness проверяет HTTP и Alembic head. Redis readiness проверяет аутентифицированный `PING` и доступ к пространству кэша. При отказе Redis demo-импорт читает fixture, сохранённые данные и PostgreSQL replay доступны.

Для остановки используйте `stop`. Именованные тома сохраняются.

```bash
dev stop
test_stack stop
```

При остановке тестового PostgreSQL его временные данные исчезают.

## Миграции

При запуске Compose сервис `migrate` выполняет `alembic upgrade head` и завершается с кодом 0. Текущая ревизия — `0005_negotiation_v2`.

Backend и Web используют API 2.0.0. Для проверки миграций используйте отдельный проект и синтетический снимок базы. Переход существующих demo/live баз требует согласованного окна, остановки Core 1.0 и проверенной копии PostgreSQL. [Порядок переключения](../docs/technical-specification.md#93-план-переноса-postgresql-и-переключения)

```bash
dev exec -T backend python -m alembic current
dev logs migrate backend
```

Миграции 0001–0005 применяются последовательно на чистой БД. Переход с 0003 сохраняет сессии и останавливается при наличии legacy-карточек. Перенос действующей базы выполняется отдельно по согласованной схеме G2b. [Модель данных и миграционный план](../docs/data-model.md#миграционный-план)

### Репетиция восстановления 0004 → 0005

В отдельном тестовом проекте подготовьте исходную БД на 0004_core_v1 с синтетическими записями. Для наполнения можно использовать seed_v1 из tests/test_negotiation_migration.py. Снимите pg_dump в custom-формате, восстановите pg_restore --exit-on-error в другую пустую БД и сравните таблицы исходника и восстановленной БД. Примените 0005 только к восстановленной копии. Проверьте сессию, карточки и связанные записи и сравните acquisition_cost и comparison_total через API. Downgrade Alembic для 0005 запрещён. Новое сохранённое состояние S = P потребует переноса данных при откате после запуска записей 2.0. [Тест миграции](tests/test_negotiation_migration.py)

## API

Базовый адрес — `http://127.0.0.1:8000/api`. Создайте сессию через `POST /api/session` и передавайте `Authorization: Bearer <token>` в остальных операциях. Для `POST /api/cars/import` используйте URL из `import-snapshots.json`.

Для команд изменения выборки передавайте UUID в `Idempotency-Key`. Для изменений существующей машины укажите `X-Car-Revision`. Если сервер вернул план подтверждения, отправьте `X-Confirmation-Token` с новым ключом. [OpenAPI 2.0.0](../shared/openapi.yaml) · [Архив 1.0.0](../shared/contracts/1.0.0/openapi.yaml)

[Swagger UI](http://127.0.0.1:8000/docs) и [сгенерированный OpenAPI JSON](http://127.0.0.1:8000/openapi.json) доступны без токена. Swagger UI загружает ресурсы с CDN.

### Граница с Listing Import

`ImportAdapter` вызывает `Parser.canonicalize(url)` и `Parser.fetch_normalized(target)`, проверяет identity и типизированный результат. Core владеет транзакцией импорта, Redis-кэшем и координатором. Listing Import отвечает за канонизацию, транспорт и нормализацию. [Контракт Parser–Core](../docs/parser-core.md)

`ListingCache` хранит проверенные снимки, время получения и время кэширования. `EgressCoordinator` управляет flight и slot, разрешением на старт и сохранением cooldown до ответа `429`. Проверка `python -m app.infra_health egress` требует заданных scope и generation и записи Redis с совпадающей политикой. Откат AOF с прежней generation автоматически не определяется.

Штатный запуск FastAPI выбирает `LiveImportAdapter` в режиме `drom` с явным допуском и валидной конфигурацией. Cache miss требует готовой Redis authority и отдельного разрешения на каждый HTTP hop. При ошибке конфигурации или недоступном gate импорт возвращает 503, сохранённые данные доступны через PostgreSQL. [Отдельный Compose-проект, запуск Web и условия G3](app/services/listings/LIVE-STAND.md).

<a name="тесты"></a>

## Тестирование

Тестовый контейнер подключается к отдельному `drom_profit_test` по loopback в сетевом пространстве `postgres-test`. PostgreSQL использует tmpfs и отдельную схему для каждого теста. Redis использует отдельную сеть, учётные данные и том.

```bash
test_stack up -d --wait --wait-timeout 60 postgres-test redis-test
test_stack build tests
test_stack run --rm --no-deps tests python -m pytest -q -p no:cacheprovider --tb=short -rs
test_stack run --rm --no-deps \
  -v "$PWD/../tools:/srv/tools:ro" -v "$PWD/../docs:/srv/docs:ro" -v "$PWD/../assets:/srv/assets:ro" \
  tests sh -ec 'python --version && python -m pip check && PYTHONPYCACHEPREFIX=/tmp/drom-pycache python -m compileall -q app migrations tests && python /srv/tools/check_contract_fixtures.py && python /srv/tools/check_pydantic_vectors.py'
```

Миграции, схему и HTTP lifecycle можно проверить отдельно.

```bash
test_stack run --rm --no-deps tests python -m pytest -q -p no:cacheprovider \
  tests/test_migrations.py tests/test_money_migration.py tests/test_core_schema.py \
  tests/test_core_http.py tests/test_negotiation_migration.py tests/test_negotiation_v2.py
```

### Redis на синтетическом транспорте

Фазы восстановления AOF, остановки и тайм-аута Redis запускаются отдельно от общего pytest-прогона.

```bash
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

### Demo smoke

Запустите локальный demo-проект по инструкции выше. Smoke создаёт отдельную сессию, импортирует карточку и удаляет её с подтверждением. Выполните из `backend/` с Python 3 на хосте.

```bash
python3 tests/smoke_demo.py
dev restart backend
dev up -d --wait --wait-timeout 60 backend redis api-loopback
python3 tests/smoke_demo.py
```

## Первоначальный MVP · историческая справка

<a name="создание-локального-env"></a>

Для API 0.3.0 используйте отдельный checkout исходной версии. [Исторический README Backend и создание .env](https://github.com/Dedmos1432/Drom-Profit/blob/b75ea2e189cebd70136e8a3031b95155b95f6a99/backend/README.md#создание-локального-env)

### Интеграционный стенд API 3.0.0

Выполняйте команды из `backend/`. Для демонстрации и тестов используются отдельные проекты `drom-final-core-demo` и `drom-final-core-test`. Создайте каталоги секретов один раз.

```bash
mkdir -p .local
sh prepare-compose.sh dev .local/final-core-demo
sh prepare-compose.sh test .local/final-core-test
printf '%s\n' 'DROM_CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173' >> .local/final-core-demo/compose.env
cat > .local/final-core-ports.yaml <<'YAML'
services:
  api-loopback:
    command: ["18080", "backend", "8000"]
    ports: !override ["127.0.0.1:18080:18080"]
YAML
dev() { docker compose -f compose.yaml -f .local/final-core-ports.yaml --env-file .local/final-core-demo/compose.env -p drom-final-core-demo "$@"; }
test_stack() { docker compose --env-file .local/final-core-test/compose.env -p drom-final-core-test --profile test "$@"; }
dev build backend
dev up -d --wait postgres redis
dev exec -T postgres psql -U drom -d drom_profit -Atc 'SELECT current_database(), current_user'
dev up -d --wait backend redis api-loopback
dev exec -T backend python -m alembic heads
dev exec -T backend python -m alembic current
DROM_SMOKE_API=http://127.0.0.1:18080 python3 tests/smoke_refinement.py
```

Ожидаемая ревизия базы — `0007_final_refinement`. Если стандартные диапазоны Docker заняты, задайте свободные непересекающиеся подсети в локальном Compose override через `networks.<имя>.ipam.config`. Сети Backend, PostgreSQL и Redis сохраняют `internal: true`, а профиль приложения использует `DROM_LISTINGS_SOURCE=demo`.

Web на том же ПК использует `http://127.0.0.1:18080`. Его точный origin задаётся в `compose.env`. Для Android Emulator с доступом к loopback хоста используется `http://10.0.2.2:18080` в debug-конфигурации с разрешённым HTTP. Для устройства с ADB можно пробросить `adb reverse tcp:18080 tcp:18080` и подключиться к `http://127.0.0.1:18080` на устройстве. Стенд слушает loopback хоста. Для доступа с другого компьютера нужен согласованный туннель. Остановка через `dev stop` и `test_stack stop` сохраняет именованные тома демо-стенда.

Создайте сессию через `POST /api/session` и передавайте `Authorization: Bearer <token>`. В `POST /api/cars/import` передайте UUID в `Idempotency-Key` и JSON `{"url":"https://auto.drom.ru/demo/990000001.html"}`. Доступны шесть ссылок с ID `990000001`–`990000006` из [синтетических снимков](../shared/fixtures/import-snapshots.json). Для команд по автомобилю добавьте `X-Car-Revision` из последнего `CarDetail`.

| Команда | JSON и ожидаемый результат |
|---|---|
| `PUT /api/cars/{car_id}/body/hood` | `{"status":"painted","work_kind":"repair","paint_thickness_um":null,"estimated_work_amount":30000}` создаёт один расход. В ответе `repair_required: true`. |
| Смена ремонта на замену | `{"status":"painted","work_kind":"replace","paint_thickness_um":null}` сохраняет UUID, сумму и учёт. `replacement_required_count` учитывает эту деталь. |
| `POST /api/cars/{car_id}/defects` | `{"title":"Синтетический недостаток","severity":"minor","requires_remediation":false}` сохраняет недостаток без расхода и устанавливает `technical_status: "found"`. |
| `PUT /api/cars/{car_id}/defects/{item_id}` | При `requires_remediation: true` значение `"estimated_work_amount":0` сохраняет нулевую оценку. Пропущенный ключ сохраняет сумму существующей связи, явный `null` очищает её. |
| Снятие работ | Кузов принимает `work_kind: null`, недостаток — `requires_remediation: false`. Если у удаляемой связи есть сумма, сервер возвращает `409 confirmation_required` с планом и токеном. |

Сумма в ответе читается из `expenses[].amount` по `body_part_id` или `technical_defect_id`. Для подтверждения повторите команду с новым `Idempotency-Key`, исходной ревизией и `X-Confirmation-Token` из плана. При потере успешного ответа повторите команду с теми же телом, ревизией, ключом и токеном, если он использовался. Исторический replay сохраняет исходную ревизию, поэтому клиент применяет ответ с учётом уже известной ревизии. Клиенту 2.1.0 со строгим декодированием нужен обновлённый APK для работы с обязательными полями ответа 3.0.0.

### Проверка восстановления с 0006

На синтетической копии проверьте `current_database()` и Alembic-ревизию. Снимите `pg_dump -Fc` до миграции, восстановите через `pg_restore --exit-on-error --single-transaction` в пустую БД отдельного экземпляра и сравните ревизии, владельцев, UUID, суммы и учёт. После `alembic upgrade head` сверяйте `GET /api/cars/{car_id}` и строки связей с исходным снимком. Сценарий `migration.0006_existing_links` и отказ при несогласованных связях проверяет `tests/test_final_refinement_migration.py`.

Для возврата к точке 0006 восстановите проверенную копию в отдельную пустую БД. API 2.1.0 не выражает назначенную замену (`work_kind=replace`) и недостаток без работ (`requires_remediation=false`). После появления таких записей восстановление снимка требует отдельного решения по сохранению новых данных.
