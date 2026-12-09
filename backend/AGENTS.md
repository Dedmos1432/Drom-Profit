# Core Backend — разработчик №3

Читай корневой AGENTS и технические docs. Зона backend/, кроме app/services/listings/ и tests/listings/. Работай в согласованной feature-ветке. Модульный FastAPI/Pydantic/SQLAlchemy, PostgreSQL/Alembic. Проверка Bearer и owner обязательна у машины и каждого дочернего объекта. Случайный токен, хеш в БД, no-store, exact CORS, безопасные ошибки. Не доверять клиентскому session_id.

Авторитетный CarDetail и экономика из одного агрегата. Импорт одной командой, канонический URL и DTO/ошибки по Parser–Core. Не менять снимок пользовательским PATCH. Source, derived, revision, replay и commit в одной транзакции PostgreSQL. Для импорта отдельный PostgreSQL lease, короткие фазы до/после сети. Не перемещать user replay в Redis.

Redis client/cache и общий gate согласуются с №4. Сеть вне длительных транзакций. Redis fail-closed для live. Совместные тесты AOF/restart, cooldown, every-hop permit, ownership и no stale replay. Не трогать рабочие БД/Redis. Контрактный PR сам по себе не доказывает runtime: сравнить реальный FastAPI openapi без статической подмены.

Из backend/ проверять отдельный Compose project/profile test по README, pytest, Alembic head и smoke CarDetail. В CI использовать только synthetic fixtures. Подготовить инструкции по запуску и реальный результат проверок. Во время contract-only PR не вносить runtime/migration changes.

## Рабочая ветка и изоляция

- Core ведёт реализацию в `codex/final-mvp-core` от зафиксированной основы `integration/mvp-final-refinement`. Сохраняй SQLAlchemy 2.x с Psycopg 3 и конфигурацию из окружения. [Порядок интеграции](../docs/contract-workflow.md).
- Ведущие сценарии тестов: расчёты по новым общим примерам, валидация, изоляция сессий, проверка дочерних ресурсов, атомарность, conflict/replay и runtime OpenAPI. Снаружи передаются только согласованные ошибки и заголовки. Ссылка на отчёт хранится без загрузки или разбора PDF.
- Для целевых тестов используй отдельный Compose project и тестовые тома по командам pytest/Alembic из [README Backend](README.md#тесты). Отдельно проверяй целевой runtime после инфраструктурных и реализационных PR.
