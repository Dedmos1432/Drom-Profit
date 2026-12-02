# Drom Profit — план реализации после фиксации контракта

Продуктовые решения — спецификация 1.1. В интеграционной основе зафиксирован контракт API 1.0.0. Реализация, зависимости, инфраструктура и миграции входят в отдельные задачи. [Решение Team Lead и рабочие ветки](contract-workflow.md)

## Условия и параллельность

| Gate | Результат | Зависимые работы |
|---|---|---|
| G0 Общая база | GitHub main b75ea2e, Android review e0dee67, проверить SHA и статус, сохранить уникальные Android-изменения отдельным PR. Корневой и локальные AGENTS объединить в contract PR. | Подготовка стендов и согласование файловых границ. |
| G1 Контракт | Team Lead подтвердил согласование общего OpenAPI 1.0.0, документации и fixtures. G1 закрыт для текущей итерации Web и Core Backend. Kotlin DTO 1.0.0 пока не проверены. Проверка перенесена на возобновление Android. | Web начинает с MSW и общих fixtures, Core Backend — с согласованным демонстрационным provider. Android и обновление Listing Import отложены. |
| G2a Чистая БД | PostgreSQL из test Compose, прогон 0001–0003 и будущего head, изолированный Redis с synthetic transport, без рабочих данных и live. | Core domain и транзакционные тесты. |
| G2b Перевод данных | Отдельная read-only инвентаризация, owner-approved mapping/archive, backup и проверка restore, движение на согласованный снимок. | Live миграция. Состояние старых данных не блокирует G2a, Web, Parser и DTO. |
| G3 Live egress | Redis persisted control state, проверены shared permit per hop, cooldown и отсутствие прямого fallback. Подтверждён список разрешённых хостов и допустимое хранение. Отдельный ограниченный smoke только программным модулем. | Live импорт и интеграция с источником. |
| G4 Runtime | Реальный FastAPI / маршруты / схемы без подмены app.openapi, smoke CarDetail на новом Alembic head, согласованный Web интеграционный тест, отдельный Android отчёт SDK. | Интеграционный выпуск после cutover. |

## Задачи по владельцам

| Владелец | Старт и первые задачи | Дальнейшие задачи и зависимости |
|---|---|---|
| №3 Core Backend | Сейчас **B1 и B7 одновременно**: базовая PostgreSQL модель, owner scope, revision, replay+lease, commit и ошибки. На первом этапе для сценария импорта используется согласованный демонстрационный provider. Затем B3/B4: уточнения, торг, отчёт, осмотры, заметки. | B5 derived и B6 full projection поверх B3/B4. B2 Core ImportAndAdd и typed adapter после P1, готовые Redis client/cache/store, Compose, health/readiness и миграционная стратегия. B8 runtime API/SQL проверки, G2b отдельно. |
| №4 Listing Import | На следующем этапе **P1**: canonical ID, typed contract, локальный адаптер demo по 6 snapshots; P3: ошибки worker, безопасный 429 и Retry-After. Эти границы согласовать с №3 до отдельных изменений. | P2: поля/описание/оценка и разрешённость. P4: общий egress rate gate, slot per HTTP hop, single-flight и fail-closed code-paths вместе с №3. Интеграция B2/P4 выполняется по одному договору. P5 live smoke после G3. |
| №1 Web / Team Lead | Сейчас W1: TS codegen, MSW, адаптер общих fixtures и API/cache/revision. W2–W3: таблица 0/1/2/5/6+, Figma, модальные паттерны, dirty/focus/sticky. | W4–W6: виджеты, проверки, экономика и SVG. Работы на MSW не ждут B8. W7: реальный локальный Backend, браузер и AC, фирменные цвета/шрифты по оригинальному UI Kit. |
| №2 Android | При возобновлении подготовить SDK, проверить Kotlin DTO 1.0.0 на общих fixtures и продолжить A2: Kotlin DTO/Retrofit/ContractJson, auth, strict null/Long/decimal и confirmation/retry. | A3: адаптация Room cache по endpoint и сессии, локальная миграция при необходимости. A4: тесты APK/JVM/device по готовности SDK и B8. Новый мобильный UI отдельно. |

На текущем этапе параллельно идут B1+B7 с согласованным демонстрационным provider и W1 на MSW и общих fixtures. После возобновления Listing Import идут P1+P3 и согласованная интеграция B2/P4. B3–B6 и W2–W6 выполняются по своим зависимостям. Android возвращается отдельным этапом с проверкой Kotlin DTO 1.0.0 перед продолжением A2–A4. После реализации следуют B8 и изолированные интеграционные проверки. Условия G2b, G3 и G4 сохраняются для последующих этапов. Метрики и контроль Redis общие для №3/№4. Доменный replay и import reservation остаются в PostgreSQL. Ручной расчёт на клиенте допустим только как черновой preview торга.

## Версии и команды проверки

Репозиторий: Python Docker 3.14.0, FastAPI ≥0.165<1, Pydantic ≥2.12<3, SQLAlchemy ≥2.0.44<2.1, Psycopg 3.3, Alembic ≥1.17<2, PostgreSQL 17.6. Web lock: React 19.x, Vite 7.x, TS 5.9.x, openapi-typescript 7.x, Node ^20.19 или ^22.13 или ≥24. Android review: Kotlin 2.2.10, AGP 9.2.1, Gradle 9.4.1, Compose BOM 2026.02.01, Retrofit 3, Room 2.8.4, JDK 21, API 37/Build Tools 36.0.0. Закрепить фактические версии/lock/digest в будущих PR, Redis/redis-py — в инфраструктурном. Обычная версия на этой машине не заменяет воспроизводимую среду.

- В отдельной копии пакета: python tools/check_contract_fixtures.py. Официальная метасхема приложена в tools/. Установленные jsonschema и PyYAML достаточны для checker.
- Backend: тестовый Compose-профиль в отдельном project/volume, команды pytest и Alembic из backend/README.md. Тестируется PostgreSQL, не SQLite. Для Docker local проверить наличие Linux engine и Compose с поддержкой gw_priority. Compose live только на согласованном стенде.
- Web из web/: npm ci для подготовленной изолированной среды, npm run api:generate, npm run typecheck, npm run lint, npm run test, npm run build.
- Android из review-основы: gradlew.bat :app:testDebugUnitTest :app:lintDebug :app:assembleDebug в подготовленном SDK, инструментальные проверки :app:connectedDebugAndroidTest. Проверка мобильного интерфейса только в согласованном объёме.

## Definition of done

Закрытие всех 50 AC с доказательствами, чистый head и контролируемый upgrade, реальный runtime contract, изоляция, rollback и replay, защищённый Redis gate, Web по Figma, Android совместимость. Матрица [интеграционных сценариев](integration-tests.md). Runtime OpenAPI строится без подмены исходным YAML при сравнении. Браузер 0/1/2/5/6+, все 8 раскрытий, клавиатура и несколько SVG. Разрешение на импорт имеется, сетевой smoke и политика хранения проверяются отдельно. Неподтверждённые SDK/runtime/линтеры обозначаются явно. Пакет сохраняет исходный аудит как исторический контекст, основной источник истины после утверждения — новый контракт.
