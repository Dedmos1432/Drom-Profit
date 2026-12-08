# Дром Профит

## Финальные доработки MVP

[Порядок интеграции](docs/contract-workflow.md) и [целевой OpenAPI 3.0.0](shared/openapi.yaml) описывают следующий выпуск. Текущая реализация в контрактной ветке соответствует MVP 2.1.0.

## MVP 2.1.0 · пользовательский пилот

Web, Android и FastAPI используют [OpenAPI 2.1.0](https://github.com/Dedmos1432/Drom-Profit/blob/83a31142f1beca6ef561c18ddb3dcdc9beebf114/shared/openapi.yaml) с 36 операциями. Backend хранит выборки и записи в PostgreSQL, а Redis обслуживает кеш снимков и координацию внешнего импорта. Alembic head — `0006_product_analytics`. В Demo используются синтетические объявления. [Финальная интеграция MVP](docs/mvp-final-integration.md)

### Локальный запуск для приёмки

1. Создайте отдельный Compose-проект с собственными PostgreSQL и Redis. Запустите Backend в режиме `demo` и задайте точный origin Web в `DROM_CORS_ORIGINS`. [Команды Backend](backend/README.md#запуск)
2. Запустите Web с `VITE_API_MODE=real` и укажите адрес локального API в `VITE_API_BASE_URL`. В отдельном браузерном профиле импортируйте любое из [синтетических объявлений](shared/fixtures/import-snapshots.json). [Команды Web](web/README.md#подключение-core)
3. Для проверки перезапуска используйте именованные тома demo-проекта. Тестовый PostgreSQL использует временное хранилище. [Миграции и тестирование](backend/README.md#миграции)

Для технического показа используйте Showcase или автономный Demo. [Запуск, ссылки и фотографии](docs/DEMO_SHOWCASE.md)

### Границы релиза

- Android по умолчанию использует production API. Распространяемый APK проходит отдельную подпись и приёмку на устройстве. Для автономного показа доступен явный debug-профиль Demo. [Сборка Android](android/README.md)
- Live-импорт требует согласованного доступа, настроенного Redis-контура и разрешения на каждый HTTP hop. [Условия live-импорта](backend/app/services/listings/LIVE-STAND.md)
- Production D8 открыт для ограниченного пилота на [drom-profit.ru](https://drom-profit.ru/) в режиме Showcase. Состояние аналитики, Live-описаний и границы пилота зафиксированы в [приёмке D8](docs/production-deployment-final-acceptance-d8.md).

### Спецификация и интеграция

- [Требования продукта и 50 критериев](docs/product-specification.md) · [Техническая спецификация](docs/technical-specification.md) · [План](docs/implementation-plan.md)
- [OpenAPI](shared/openapi.yaml) · [Parser–Core](docs/parser-core.md) · [PostgreSQL](docs/data-model.md) · [Redis](docs/redis-operations.md)
- [Общие fixtures](shared/fixtures/README.md) · [Команды проверок](tools/README.md) · [Интеграционные сценарии](docs/integration-tests.md)
- [Порядок интеграции G1 и владельцы](docs/contract-workflow.md) · [Интеграция R4](docs/release-integration-acceptance-r4.md) · [Финальная интеграция и работа от main](docs/mvp-final-integration.md)

### Локальный стенд Listing Import и согласованный Live

Поднимите отдельный Compose-проект с собственными томами PostgreSQL и Redis. Начните с Demo. Используйте loopback-порты `8001` для API и `5174` для Web. На новом устройстве создайте локальную конфигурацию заново. Каталог `backend/.local/` исключён из Git. [Запуск стенда и инициализация Redis](backend/app/services/listings/LIVE-STAND.md)

Для локальной обёртки ручного запуска создайте `backend/.local/import-live/access.json`. Начните с отключённого допуска.

```json
{
  "access_approved": false,
  "listing_hosts": ["auto.drom.ru"],
  "photo_hosts": ["s31.auto.drom.ru"]
}
```

До согласования доступа используйте `access_approved: false`. Указывайте только точные согласованные имена хостов. Для штатного Compose сопоставьте `listing_hosts` с `DROM_LISTINGS_HOSTS`, а `photo_hosts` — с `DROM_LISTINGS_PHOTO_HOSTS`. Для галереи и JSON-LD доступны `s12.auto.drom.ru` и `s31.auto.drom.ru`, а `s.auto.drom.ru` используется только для резервного `og:image`. При допуске всех трёх хостов укажите `DROM_LISTINGS_PHOTO_HOSTS=s12.auto.drom.ru,s31.auto.drom.ru,s.auto.drom.ru` и добавьте те же точные HTTPS origins в существующий `img-src`. Политика CSP для production задаётся в конфигурации Nginx. [Развёртывание](docs/production-deployment.md)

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

### Демонстрация MVP 2.0

Актуальный показ использует настоящие Web и Backend в Showcase или автономном Demo. [Запуск, ссылки и фотографии](docs/DEMO_SHOWCASE.md) · [Сценарий показа](docs/PRODUCT_DEMO.md)

Команды старого MVP доступны в историческом снимке API 0.3.0. [Исторический снимок](https://github.com/Dedmos1432/Drom-Profit/tree/b75ea2e189cebd70136e8a3031b95155b95f6a99)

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
