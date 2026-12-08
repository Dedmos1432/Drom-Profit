# Общие синтетические векторы

## Кандидат финальных доработок · API 3.0.0

[refinement-vectors.json](refinement-vectors.json) фиксирует примеры запросов и доменных исходов, в том числе совместимость команд, атомарный переход первой записи, оценку, миграцию и подписи плашек. `wire` проверяет JSON-форму. `body`, `defects`, `linkedExpenses` и `migration` задают состояния до и после. `statusTransitions` использует относительные к машине пути, сохраняет ожидаемые данные при 409 и фиксирует результат после подтверждения. `confirmationOverrides` заменяет одноимённые случаи из `confirmation-plan-vectors.json` в проверках нового Core и клиентов. Текущий набор подтверждений 2.1.0 остаётся воспроизводимым до переключения реализационных тестов. `badges` — клиентские ожидания на входных записях и готовых серверных суммах.

При реализации прогнать векторы на FastAPI с отдельным PostgreSQL, Web с MSW и Android на общем контракте. Статическая проверка структуры запроса не заменяет проверку доменного результата и сетевого повтора.

## Архив контракта 1.0.0

- comparison-six.json — шесть CarDetail с прежними числовыми эталонами. Они не претендуют на точное воспроизведение каждой ячейки Figma.
- negative-total.json — отдельный CarDetail с итогом −50 000 ₽. empty-comparison.json — пустой список.
- import-snapshots.json — шесть нормализованных снимков Demo и Showcase с форматом фото `https://assets.example.test/demo/vehicles/…`. Web сопоставляет этот origin с локальной статикой. `demo-aliases.json` содержит ровно пять совместимых ссылок на эти же снимки. import-clean-partial.json — пример 201 с частичными данными, без пользовательских записей и с 13 unchecked деталей. Идентификаторы и даты синтетические. URL на /demo/ не отправлять в сеть.
- http-contract-vectors.json — статус, headers, body и положительные/отрицательные ответы.
- override-vectors.json, validation-vectors.json, aggregate-vectors.json — поля, nullable, decimal, бизнес-валидация и инварианты CarDetail.
- parser-core-vectors.json — проверяемые исходы внутреннего адаптера.
- retry-after-vectors.json — HTTP-date, delta-seconds, fallback и неуменьшение cooldown.
- replay-vectors.json и redis-vectors.json — статические эталонные переходы, опорные для будущих тестов гонок PostgreSQL/Redis. Не использовать их как подтверждение сетевого runtime.

Из корня пакета запустить python tools/check_contract_fixtures.py. Для demo использовать отдельный provider adapter и namespace, pipeline импорта начинает с чистого снимка. Для браузерной приёмки нужны Figma и отдельные скриншоты.


## Фикстуры первоначального MVP

Старые JSON остались по прежним путям для Web, Backend и перенесённой Android-витрины. Они описывают API 0.3.0 и историческую экономическую модель.

- [demo-cars.json](demo-cars.json) — сохранённые карточки прежнего API.
- [import-listings.json](import-listings.json) — прежние ответы preview.
- [calculation-tests.json](calculation-tests.json) и [money-contract-tests.json](money-contract-tests.json) — векторы прежнего калькулятора и денежных границ.
- [demo-showcase.json](demo-showcase.json) и [demo-showcase-assessments.json](demo-showcase-assessments.json) — демонстрационная выборка и оценки для неё.

Векторы 1.0.0 остаются доступными для Web и архивных проверок. Экономика, HTTP и миграция Core 2.0 проверяются [утверждённым набором 2.0.0](../proposals/negotiation-2.0.0/README.md). [Требования и переход](../../docs/contract-workflow.md)
