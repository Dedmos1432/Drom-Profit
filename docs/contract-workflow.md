# Drom Profit — фиксация контракта и рабочие ветки

## Статус кандидата

База G0 — `origin/main` на `b75ea2e189cebd70136e8a3031b95155b95f6a99`. Исходный Android — `origin/review/android-integration` на `e0dee67fc1063b601cd888e9ef8cc3bf8baadc24`. В `chore/mvp-contract` хранится один кандидат OpenAPI 1.0.0 вместе со схемами, документацией и векторами. `integration/mvp-next` до G1 является предварительной интеграционной основой. Развёртывание обновлённого MVP требует реализации и приёмки.

Актуальные источники — [продукт 1.1](product-specification.md), [техническая спецификация](technical-specification.md), [данные](data-model.md), [Parser–Core](parser-core.md), [Redis](redis-operations.md), [OpenAPI](../shared/openapi.yaml) и [синтетические fixtures](../shared/fixtures/README.md). [Закрытие REV-01–16](technical-review-resolution.md) описывает подготовку пакета. Для Web сверяйтесь с финальной Figma «Drom Profit — MVP Design (Copy)» и [закрытием A01–A20](../reference/Drom-Profit-Figma-Audit-Resolution.md). Ссылку на командную копию Figma закрепляет Web / Team Lead. [План реализации](implementation-plan.md)

Прежние `docs/MVP.md`, `docs/architecture.md`, `docs/calculation-rules.md`, прежние интеграционный бэклог и runbook, аудиты и release/demo заметки описывают путь первоначального MVP. Документация текущего кода в `backend/`, `web/` и Android review содержит команды и свойства реализации API 0.3.0. Для запуска первоначального MVP используйте [снимок GitHub main](https://github.com/Dedmos1432/Drom-Profit/tree/b75ea2e189cebd70136e8a3031b95155b95f6a99).

## G1 и готовность владельцев

Для фиксации запишите подтверждения всех владельцев на один commit кандидата. Сверьте статические векторы, TS codegen и compile smoke, Kotlin DTO, Redis fail-closed, порядок replay и план миграций. Kotlin должен подтвердить сериализацию и декодирование новых общих векторов, включая token + token_type, типизированные 409, строгие Long, nullable/omit и Decimal как число. Используйте синтетические данные и изолированное окружение. [Команды контрактных проверок](../tools/README.md)

При подготовке веток подтверждения владельцев и результат Kotlin DTO 1.0.0 не представлены. Пока G1 открыт, команды ниже отложены и зависимая реализация не начинается. Доступны подготовка инструментов, тестовых стендов и проверка состава Android.

| Владелец | Рабочая ветка | Первые задачи после G1 |
| --- | --- | --- |
| №1 Web / Team Lead, Xolopenya | `feature/mvp-next-web` | W1: типы, MSW, общий fixture adapter и API/cache/revision |
| №2 Android, Dedmos | `feature/mvp-next-android` | A2: Kotlin DTO, Retrofit, авторизация, revision и replay |
| №3 Core Backend | `feature/mvp-next-backend` | B1 и B7: модель PostgreSQL, атомарность и replay |
| №4 Listing Import | `feature/mvp-next-import` | P1 и P3: typed adapter, demo fixtures и обработка ошибок |

## Создание веток после G1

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
