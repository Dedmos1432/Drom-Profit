# Drom Profit — фиксация контракта и рабочие ветки

## Финальные доработки MVP

Исходный снимок разработки — `origin/main` на `83a31142f1beca6ef561c18ddb3dcdc9beebf114`. Продуктовая основа кандидата — принятый контракт API 3.0.0 на `eb0f30ea23d44c4069a9d5f777fea34af9246c51`. Интеграционная ветка — `integration/mvp-final-refinement`.

1. Перед публикацией сверить удалённый `main`, состояние локального дерева, одноимённые ветки и связанные PR. Если интеграционная ветка ещё не опубликована, создать её от указанного снимка `main` как базу PR.
2. Опубликовать кандидат в `codex/final-mvp-contract`. Открыть один контрактный PR из этой ветки в `integration/mvp-final-refinement` для согласования всех документов, контракта и общих векторов. Три задачи реализации входят в пакет документации.
3. После согласования четырьмя владельцами принять контракт в интеграционную ветку. Ответственный фиксирует полный SHA вершины удалённой `integration/mvp-final-refinement` в решении по PR. До публикации этого SHA рабочие ветки реализации не создавать.
4. Всем трём владельцам создавать ветки от одного зафиксированного SHA, проверив его после `git fetch origin`. В PR реализации указывать исходный SHA и целевую интеграционную ветку. Если ветка сдвинулась, свериться с опубликованным SHA прежде, чем брать новую основу.

| Ветка | Ответственный | Задача |
|---|---|---|
| `codex/final-mvp-contract` | Xolopenya, Dedmos, №3 и №4 | Согласовать один PR для OpenAPI, спецификаций, модельных инвариантов и общих векторов. Потребность в переходной проекции проверить перед выпуском по установленным APK. |
| [`codex/final-mvp-core`](final-mvp-core.md) | №3 | Миграция после 0006, правила Core, replay и runtime OpenAPI. |
| [`codex/final-mvp-web`](final-mvp-web.md) | Xolopenya | Web по Figma, формы, DTO и проверка клиента. |
| [`codex/final-mvp-android`](final-mvp-android.md) | Dedmos | Android DTO, формы, обновление APK и проверка на устройстве. |

№4 участвует в ревью общего контракта, векторов и границы Parser–Core. Правки парсера и Redis для этой итерации не требуются. PR реализации идут в `integration/mvp-final-refinement` после согласования общей основы. Согласованный PR в `main` возможен после совместной приёмки. Выпуск рабочего сервиса и миграция его базы требуют отдельного решения. Использовать отдельный стенд, синтетические данные и проверенный способ восстановления.

На этапе подготовки изменяются спецификации, целевой OpenAPI и векторы. Runtime, миграции и сгенерированные клиенты обновляются по задачам реализации. Снимок 2.1.0 доступен по зафиксированному SHA. Ожидаемое расхождение кандидата с живым OpenAPI и текущим codegen фиксировать в проверках. Ветки владельцев и PR создаются по согласованному порядку. [Технический план](technical-specification.md#10-финальные-доработки-mvp--api-300) · [Наборы векторов](../shared/fixtures/README.md)

## История интеграции G1 и API 2.0.0

Команды и названия веток ниже приведены для воспроизведения прошлых этапов.

### API 2.0.0 для цены после переговоров

Продуктовая спецификация 1.2 и API 2.0.0 утверждены для экономики. В ветке `feature/mvp-next-import` Backend и Web используют [актуальный OpenAPI](../shared/openapi.yaml), а [снимок 1.0.0](../shared/contracts/1.0.0/openapi.yaml) остаётся воспроизводимым. Публикация Backend и Web выполняется вместе после совместной проверки. Android в этом этапе не адаптируется. [Правила перехода](technical-specification.md#93-план-переноса-postgresql-и-переключения)

## Зафиксированная версия G1

База G0 — `origin/main` на `b75ea2e189cebd70136e8a3031b95155b95f6a99`. Исходный Android — `origin/review/android-integration` на `e0dee67fc1063b601cd888e9ef8cc3bf8baadc24`. Согласованный снимок OpenAPI 1.0.0, схем и векторов опубликован в `chore/mvp-contract` на `e0635f19701d6737cf28b90f22d3a06ea16591d7`. `integration/mvp-next` — основа разработки. Развёртывание обновлённого MVP требует реализации и приёмки.

Источники с учётом обновления экономики — [продукт 1.2](product-specification.md), [техническая спецификация](technical-specification.md), [данные](data-model.md), [Parser–Core](parser-core.md), [Redis](redis-operations.md), [OpenAPI](../shared/openapi.yaml) и [синтетические fixtures](../shared/fixtures/README.md). [Закрытие REV-01–16](technical-review-resolution.md) описывает подготовку пакета. Для Web сверяйтесь с финальной Figma «Drom Profit — MVP Design (Copy)» и [закрытием A01–A20](../reference/Drom-Profit-Figma-Audit-Resolution.md). Ссылку на командную копию Figma закрепляет Web / Team Lead. [План реализации](implementation-plan.md)

Прежние `docs/MVP.md`, `docs/architecture.md`, `docs/calculation-rules.md`, прежние интеграционный бэклог и runbook, аудиты и release/demo заметки описывают путь первоначального MVP. Актуальные инструкции в `backend/` и `web/` относятся к API 2.0.0. Android review относится к API 0.3.0. Для запуска первоначального MVP используйте [снимок GitHub main](https://github.com/Dedmos1432/Drom-Profit/tree/b75ea2e189cebd70136e8a3031b95155b95f6a99).

## Решение Team Lead по G1

02.12.2026 Team Lead подтвердил согласование технического контракта разработчиками. **G1 закрыт для текущей итерации Web и Core Backend.** Они начинают параллельно на одной интеграционной основе и используют согласованный OpenAPI 1.0.0, продукт 1.1, Parser–Core, Redis-архитектуру и общие fixtures.

**Kotlin DTO 1.0.0 пока не проверены.** Проверка перенесена на этап возобновления Android и больше не блокирует старт Web и Core Backend. При возобновлении Android нужно подтвердить сериализацию и декодирование новых общих векторов, включая token + token_type, типизированные 409, строгие Long, nullable/omit и Decimal как число. Используйте синтетические данные и изолированное окружение. [Команды контрактных проверок](../tools/README.md)

| Владелец | Рабочая ветка | Статус и первые задачи |
| --- | --- | --- |
| №1 Web / Team Lead, Xolopenya | `feature/mvp-next-web` | Старт сейчас. W1: TS codegen, MSW, общие fixtures и API/cache/revision. |
| №3 Core Backend | `feature/mvp-next-backend` | Старт сейчас. B1 и B7: модель PostgreSQL, атомарность и replay. Для сценария импорта на первом этапе используется согласованный демонстрационный provider. |
| №4 Listing Import | `feature/mvp-next-import` | Ветка создана для следующего этапа. Обновление модуля и задачи P1/P3 отложены. |
| №2 Android, Dedmos | `feature/mvp-next-android` | Ветка создана для следующего этапа. Разработка отложена. При возобновлении проверить Kotlin DTO 1.0.0 и продолжить A2. |

## Общая основа рабочих веток

Коммит в `integration/mvp-next`, который фиксирует это решение G1, — общая стартовая точка четырёх веток. Право начать работу на текущем этапе относится к Web и Core Backend.

### Порядок первичного создания веток

Team Lead отмечает подтверждённый SHA интеграционной основы. В PowerShell укажите этот SHA переменной `$approvedBase` и выполните команды. Проверки останавливают создание, если основа изменилась или имя уже занято.

```powershell
git fetch origin
if ($LASTEXITCODE -ne 0) { throw 'git fetch failed' }
$base = git rev-parse --verify origin/integration/mvp-next
if ($LASTEXITCODE -ne 0 -or $base -ne $approvedBase) { throw 'Use the approved integration SHA' }

$branches = @(
    'feature/mvp-next-web',
    'feature/mvp-next-backend',
    'feature/mvp-next-import',
    'feature/mvp-next-android'
)
$remoteNames = git ls-remote --heads origin @branches
if ($LASTEXITCODE -ne 0 -or $remoteNames) { throw 'Check the remote branch names' }
$localNames = git branch --list @branches
if ($LASTEXITCODE -ne 0 -or $localNames) { throw 'Check the local branch names' }

foreach ($branch in $branches) {
    git branch --no-track $branch $base
    if ($LASTEXITCODE -ne 0) { throw "Branch creation failed: $branch" }
}
git push --atomic -u origin @branches
if ($LASTEXITCODE -ne 0) { throw 'Check the push result before retrying' }
git ls-remote --heads origin @branches
```

При уже существующем имени сверьте SHA и историю ветки с владельцем. Все четыре ветки должны получить один и тот же подтверждённый commit. После публикации каждый разработчик из чистого локального checkout выполняет `git fetch origin` и соответствующую команду.

| Разработчик | Команда |
| --- | --- |
| Web | `git switch --track -c feature/mvp-next-web origin/feature/mvp-next-web` |
| Core Backend | `git switch --track -c feature/mvp-next-backend origin/feature/mvp-next-backend` |
| Listing Import | `git switch --track -c feature/mvp-next-import origin/feature/mvp-next-import` |
| Android | `git switch --track -c feature/mvp-next-android origin/feature/mvp-next-android` |

## Дальнейшая интеграция

Каждый владелец работает в своей ветке и отправляет завершённые задачи отдельными коммитами в PR с базой `integration/mvp-next`. Общие изменения OpenAPI, схем и векторов согласуются со всеми четырьмя владельцами и идут одним PR. Регулярно интегрируйте принятые изменения. `main` обновляется согласованным PR после интеграции и приёмки продукта.
