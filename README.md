# Дром Профит

## MVP 2.0

В ветке `feature/mvp-next-import` Web и FastAPI работают по [OpenAPI 2.0.0](shared/openapi.yaml). Backend хранит выборки и записи в PostgreSQL, а Redis обслуживает кеш снимков и координацию внешнего импорта. Alembic head — `0005_negotiation_v2`. В demo используются синтетические объявления.

### Локальный запуск для приёмки

1. Создайте отдельный Compose-проект с собственными PostgreSQL и Redis. Запустите Backend в режиме `demo` и задайте точный origin Web в `DROM_CORS_ORIGINS`. [Команды Backend](backend/README.md#запуск)
2. Запустите Web с `VITE_API_MODE=real` и укажите адрес локального API в `VITE_API_BASE_URL`. В отдельном браузерном профиле импортируйте любое из [синтетических объявлений](shared/fixtures/import-snapshots.json). [Команды Web](web/README.md#подключение-core)
3. Для проверки перезапуска используйте именованные тома demo-проекта. Тестовый PostgreSQL использует временное хранилище. [Миграции и тестирование](backend/README.md#миграции)

### Границы релиза

- Android остаётся клиентом исторического API 0.3.0. Адаптация к 2.0.0 запланирована отдельно. [Совместимость Android](docs/ANDROID_INTEGRATION.md)
- Live-импорт требует согласованного доступа, настроенного Redis-контура и разрешения на каждый HTTP hop. [Условия live-импорта](backend/app/services/listings/LIVE-STAND.md)
- Исследовательский режим и production-конфигурация относятся к следующим этапам. [Рекомендации для VPS](docs/vps-resource-plan.md)

### Спецификация и интеграция

- [Требования продукта и 50 критериев](docs/product-specification.md) · [Техническая спецификация](docs/technical-specification.md) · [План](docs/implementation-plan.md)
- [OpenAPI](shared/openapi.yaml) · [Parser–Core](docs/parser-core.md) · [PostgreSQL](docs/data-model.md) · [Redis](docs/redis-operations.md)
- [Общие fixtures](shared/fixtures/README.md) · [Команды проверок](tools/README.md) · [Интеграционные сценарии](docs/integration-tests.md)
- [Статус G1, владельцы и ветки](docs/contract-workflow.md) · [Закрытие REV-01–16](docs/technical-review-resolution.md)

### Локальный стенд Listing Import и согласованный Live

Для ветки `feature/mvp-next-import` поднимите отдельный Compose-проект с собственными томами PostgreSQL и Redis. Начните с Demo. Используйте loopback-порты `8001` для API и `5174` для Web. На новом устройстве создайте локальную конфигурацию заново. Каталог `backend/.local/` исключён из Git. [Запуск стенда и инициализация Redis](backend/app/services/listings/LIVE-STAND.md)

Для локальной обёртки ручного запуска создайте `backend/.local/import-live/access.json`. Начните с отключённого допуска.

```json
{
  "access_approved": false,
  "listing_hosts": ["auto.drom.ru"],
  "photo_hosts": ["s31.auto.drom.ru"]
}
```

До согласования доступа используйте `access_approved: false`. Указывайте только точные согласованные имена хостов. Для штатного Compose сопоставьте `listing_hosts` с `DROM_LISTINGS_HOSTS`, а `photo_hosts` — с `DROM_LISTINGS_PHOTO_HOSTS`. В опубликованном примере указан `s31.auto.drom.ru`, ранее использовавшийся `s12.auto.drom.ru` также поддерживается. Если для конкретного стенда согласованы оба хоста, укажите `DROM_LISTINGS_PHOTO_HOSTS=s12.auto.drom.ru,s31.auto.drom.ru` и добавьте в существующий `img-src` точные origins `https://s12.auto.drom.ru https://s31.auto.drom.ru`. CSP действующего развёртывания задаётся при хостинге, в этой ветке нет общего правила `img-src` для Web.

## Первоначальный MVP · историческая справка

Команды и описания ниже относятся к версии на [исходном commit main](https://github.com/Dedmos1432/Drom-Profit/tree/b75ea2e189cebd70136e8a3031b95155b95f6a99). Для воспроизведения используйте отдельный checkout на этом commit. Указанные ниже сценарии, архитектура, экономика и вычисленные суммы описывают API 0.3.0.

Дром Профит помогает покупателю подержанного автомобиля собрать отобранные им машины в одну выборку и сравнить варианты. Цена объявления видна сразу, а необходимый ремонт, оснащение и замечания по истории и осмотру приходится учитывать отдельно. Приложение объединяет эти данные и показывает, насколько они меняют сравнение.

### Возможности и статус MVP

- Выборка сохраняется в анонимной сессии. Автомобили можно добавить вручную либо импортировать из демонстрационного объявления, проверить и отредактировать до сохранения.
- Карточка показывает фотографии, характеристики, расходы, преимущества и заметки. Для суммы можно указать, что она неизвестна, и отдельно подтвердить рассмотренные группы.
- Summary показывает итоги по одной машине. Comparison сравнивает два и более варианта и объясняет предварительный статус и предупреждения.

Демонстрационная ветка `integration/mvp` включает Web, Core Backend, Demo Parser и PostgreSQL. Web `real` использует локальный сервер и сохраняет изменения в БД. Web `mock` воспроизводит сценарии на локальных данных. Код Android находится в `review/android-integration` и проходит отдельную приёмку. Kotlin-клиент проверен на JVM на этапе 8.7.3, APK и запуск на устройстве остаются открытыми. [Готовность демонстрации и PR](docs/MVP_RELEASE_READINESS.md)

### Архитектура и репозиторий

Web на React, TypeScript и Vite обращается по REST JSON к FastAPI. Backend использует Pydantic, SQLAlchemy, PostgreSQL 17.6 и Alembic, а Parser работает внутри Backend. Docker Compose запускает сервер и базу. Контракт API — OpenAPI 0.3.0. [Архитектура](docs/architecture.md)

| Каталог | Содержимое |
| --- | --- |
| `backend/` | API, Parser, Compose, миграции и серверные тесты |
| `web/` | Web, real/mock, фотографии, подготовка витрины и тесты |
| `shared/` | OpenAPI и общие синтетические fixtures |
| `docs/` | Требования, контракты, инструкции и отчёты |
| `android/` | Инструкции. Код клиента в review-ветке |

### Экономическая модель

`P` — цена автомобиля, `R` — сумма известных необходимых расходов, `B` — сумма известной персональной ценности преимуществ. `C = P + R` — предполагаемые затраты на приобретение. `E = C − B` — скорректированная стоимость для сравнения. E зависит от введённых пользователем сумм. Фактическая цена сделки определяется условиями покупки, а рыночная оценка требует отдельных данных. Неизвестная сумма хранится как `null`. Ноль означает явно заявленное нулевое значение. При неизвестных суммах или неподтверждённых группах оценка предварительная. [Правила расчёта](docs/calculation-rules.md) · [Денежный контракт](docs/MONEY_CONTRACT.md)

### Быстрый запуск на Windows

Нужны Docker Desktop с Linux-контейнерами, Compose 2.33.1+, Chrome, npm и Node.js из диапазона в `web/package.json`. Проверьте свободные loopback-порты 8000 и 5174. При первом запуске создайте локальный `showcase.env` и отдельный профиль Chrome по инструкции. [Подготовка с нуля](docs/DEMO_SHOWCASE.md#запуск-на-windows)

Из каталога `backend`:

```powershell
$demoEnv = Join-Path $env:LOCALAPPDATA 'DromProfit\showcase.env'
Remove-Item Env:POSTGRES_PASSWORD -ErrorAction SilentlyContinue
$env:DROM_LISTINGS_SOURCE = 'demo'
$env:DROM_LISTINGS_EXTRA_FIXTURE = '/srv/shared/fixtures/demo-showcase.json'
$env:DROM_CORS_ORIGINS = 'http://127.0.0.1:5174'
docker compose --env-file $demoEnv -p drom-mvp-demo up --build -d --wait api-loopback
```

Во втором терминале из каталога `web`:

```powershell
npm.cmd ci
$env:VITE_API_MODE = 'real'
$env:VITE_API_BASE_URL = 'http://127.0.0.1:8000'
npm.cmd run dev -- --host 127.0.0.1 --port 5174 --strictPort
```

В отдельном профиле Chrome откройте [подготовку витрины](http://127.0.0.1:5174/demo-showcase.html). Нажмите **Подготовить витрину**, дождитесь сообщения об успехе и откройте выборку. Для повтора используйте тот же профиль, адрес и PostgreSQL-том. [Повторный запуск и остановка](docs/INTEGRATION_RUNBOOK.md#быстрый-демонстрационный-запуск)

### Демонстрационная витрина

Toyota Camry, Honda Accord, Mazda 6, Nissan X-Trail и Toyota RAV4 имеют по три локальные иллюстрации. Подготовка записывает оценки через API в отдельной сессии. Для изменения данных во время показа используйте тестовую карточку в другом профиле Chrome. [Контрольные результаты](docs/DEMO_SHOWCASE.md) · [Сценарий на 5–7 минут](docs/PRODUCT_DEMO.md)

### API и тестирование

Локальный адрес API — `127.0.0.1:8000`. Доступны [Swagger UI](http://127.0.0.1:8000/docs), [работающий контракт](http://127.0.0.1:8000/openapi.json) и [OpenAPI 0.3.0](https://github.com/Dedmos1432/Drom-Profit/blob/b75ea2e189cebd70136e8a3031b95155b95f6a99/shared/openapi.yaml).

- Backend проверяется pytest в отдельной PostgreSQL через Compose-профиль `test`. [Команды](backend/README.md#тесты)
- Web из `web` — `npm.cmd run test -- --maxWorkers=2`, `npm.cmd run typecheck`, `npm.cmd run lint` и `npm.cmd run build`. [Инструкция Web](web/README.md)
- Ранее прошли 445 Backend-тестов и 111 Web-тестов. Этап 8.9 проверяет запуск и готовность демонстрационной витрины. [Результаты этапа](docs/MVP_RELEASE_READINESS.md)

### Ограничения и документация

Объявления и записи витрины синтетические. Сетевой импорт настоящих объявлений и использование оригинальных фотографий Дрома ожидают письменного согласования. Семантика рыночной оценки требует подтверждения. В MVP доступны заметки по осмотру и истории автомобиля, автоматический анализ отчётов и диагностика вне текущего объёма. Пользовательские аккаунты, межплатформенная синхронизация и справочник `factor_key` отложены. Android проходит отдельную приёмку. Дальнейший функциональный аудит Web зависит от обратной связи.

- [Требования MVP](docs/MVP.md) · [Интеграционный бэклог](docs/INTEGRATION_BACKLOG.md)
- [Runbook](docs/INTEGRATION_RUNBOOK.md) · [Интеграция Web и Backend](web/docs/BACKEND_INTEGRATION.md)
- [Фотогалерея](docs/PHOTO_GALLERY_CONTRACT.md) · [Сетевой импорт](docs/LIVE_LISTING_VALIDATION.md) · [Аудит Android](docs/ANDROID_AUDIT.md)
