# Android R2 — интеграция с Backend R1

Дата проверки — 7 декабря 2026. Ветка Android — `codex/android-r2-r1`. Основа и проверенный Backend — `575d4f203efe96d44cbd9a0daf56ffa8f59b4110`, `origin/feature/review-fixes`. `main` осталась на `6d1b68747bfdaba4164609b2d0248019fe21b209`. OpenAPI — 2.0.0, PostgreSQL Alembic head — `0005_negotiation_v2`.

Кандидат Android-кода — `250b89b5976a40fd84b1c6d718c80deec86964a6`. Локальные коммиты — `828df28df2d7b4a53a533369bad602c7803e0cea` (рабочий клиент и JVM) и `250b89b5976a40fd84b1c6d718c80deec86964a6` (стенд, instrumented и UI). Следующий отдельный коммит содержит только этот отчёт, README и дополнение R1. Push/merge не выполнялись.

## Замечания и исправления

| Замечание R1 | Изменение R2 |
| --- | --- |
| Ручной сетевой JSON и расхождение DTO | Генерируемые DTO, 35 явных Retrofit-методов, валидируемый Gson-конвертер и проверка SHA контракта |
| Две реализации API | Проверены вход приложения, Hilt и variant factories. Активный API 2.0 отделён от исторического API 0.3 |
| Reserved origin фото | Шесть точных разрешённых путей преобразуются в origin стенда с сохранением HTTPS-порта |
| Неясные отказы импорта | Сохраняются безопасное сообщение Backend и положительный целочисленный `Retry-After` |
| Сырые названия confirmation plan | Полные словари legal/usage/body/inspection, пользовательские названия сохраняются, неизвестный ключ имеет русский fallback |
| Непроверенная интеграция | Production Android-репозиторий проверен на настоящем R1 через Nginx, PostgreSQL и Redis, внешний транспорт синтетический |
| Неявный локальный расчёт | Сохранённые A/C/T/G читаются из ответа Backend. Цена в черновике явно помечена «Предпросмотр · цена ещё не сохранена» |

Backend, Web, общие fixtures, OpenAPI, миграции и production Compose не изменены. Синтетический транспорт и Compose override находятся в `android/tools/acceptance`.

## Аудит активного слоя

Вход `MainActivity → ProfitApp → NextComparisonRoute → NextComparisonViewModel → NextComparisonUseCases → ComparisonRepository`. Hilt `NextDataModule` использует `createNextRepository` соответствующего варианта.

| Вариант | Реализация |
| --- | --- |
| debug, пустой `dromProfitApiBaseUrl` | `DemoComparisonRepository`, Room, общие синтетические fixtures и фотографии Android assets |
| debug, заданный endpoint | `NetworkComparisonRepository → ComparisonApi`, без подстановки demo после ошибки |
| release | Только `NetworkComparisonRepository`. При отсутствующем или неразрешённом endpoint понятная ошибка настройки |

`NextApi` теперь typealias для типизированного `ComparisonApi`. `getCars`, `getCar`, session и все команды используют одну реализацию и один конвертер. Список всех 35 операций с методом, путём и Kotlin-методом генерируется из контракта. [Полная матрица](../android/docs/api-operations-r2.md)

Исторические `data/NetworkCarRepository.kt`, `domain/repository/CarRepository`, старые use cases/ViewModels/screens, `DataModule`, `NetworkRepositoryFactory` и variant factories сохранены. Они реализуют прежние session/list/import/detail/compare и изменения записей API 0.3, используют собственные модели, Retrofit-интерфейс и Room mirror. На них продолжают ссылаться старые ViewModels, DI и регрессионные тесты. Навигация `ProfitApp` их не открывает. Hilt создаёт зависимости по требованию, новый экран не запрашивает старый `CarRepository`. Удаление потребует отдельной задачи с удалением всей исторической цепочки.

`NextStorage.NextJson` сохранён для внутреннего формата Room, автономного debug и адаптера уже проверенного DTO в существующие доменные `RecordData`. В активном HTTP-пути нет ручного извлечения полей ответа `ResponseBody`. Доменные Map и `WriteCommand.body` остаются совместимым внутренним представлением форм. Перед отправкой команда преобразуется в конкретный DTO с валидацией. Это ограниченное исключение позволяет сохранить UI, Room и независимость domain от data.

## DTO и сериализация

`android/tools/generate_api.py`, версия 1.0, читает ровно `shared/openapi.yaml`. Зависимость разработки — Python 3.13 и PyYAML 6.0.2. Дополнительных Android runtime-библиотек нет. Генерируются модели, enum, правила полей/уточнений, Retrofit, диспетчер записей, реестр операций и матрица. `--check` сравнивает все результаты с файлами. SHA-256 UTF-8 OpenAPI с переводами строк LF — `9e0d43148735aa1c3b76a30bf721ce2246cda89578a571b4211d0f3d41132476`. Нормализация CRLF делает генерацию одинаковой на Windows и Linux, содержимое общего контракта не меняется.

Gson 2.11 сохранён. `ApiModelAdapter` проверяет обязательность независимо от nullable, неизвестные поля и enum, вложенные модели, типы элементов списков, длины, диапазоны, шаблоны и точность decimal. Деньги и revision — `Long`, decimal — `BigDecimal`. Дробные/экспоненциальные/строковые представления JSON integer отклоняются. Проверяется завершённость JSON. `204` возвращает `Unit`/null и не декодируется как автомобиль.

`OverrideInput.value` и `Override.value` — `JsonElement`, поскольку тип определяется полем в URL/DTO. Генератор создаёт правила всех 13 уточнений, валидируемые до записи и после чтения. Это единственный произвольный scalar DTO. Код ошибки — String для предусмотренных Nginx ошибок и будущих безопасных причин. Остальные известные enum типизированы, неизвестное значение даёт понятную ошибку некорректного ответа. Confirmation plan типизирован, `confirmation_required` без плана отклоняется.

`serializeNulls` сохраняет явный null. Отсутствующая обязательная сумма отличается от `amount: null`. Необязательный comment может отсутствовать, при исходящей записи нормализуется в null в соответствии с текущим контрактом.

## Данные, фото, локализация

Канонические demo ID — `990000001`–`990000006`. Старые alias читаются из `shared/fixtures/demo-aliases.json`. В сетевом режиме каталог определяет Backend. Автономный debug читает актуальные root assets из shared fixtures, при первом создании подставляет актуальные снимки R1 и преобразует только известные demo-фото в bundled assets. Сохранённая пользовательская выборка не перезаписывается.

`NetworkPhotos` распознаёт точный `https://assets.example.test:443`, шесть известных raw paths, отсутствие query/userinfo/fragment и формирует `/demo/vehicles/<name>` от origin API. Запрос к reserved host не отправляется. Произвольный путь, traversal, другой origin и порт отклоняются. Настоящие разрешённые фото не подменяются локальными. Ошибка загрузки оставляет нейтральную заглушку. OkHttp фото использует ту же TLS/DNS-конфигурацию, отключённые redirects, ограничение 8 МиБ и 4 млн пикселей.

Confirmation использует короткие русские названия Web R1, включая «Залог», «Такси», названия всех 13 деталей кузова и видов проверки. Пользовательские названия расходов, преимуществ, ДТП, дефектов и автомобиля сохранены. Полнота словарей сверяется с генерируемыми enum. Unknown key не выводится техническим текстом.

## Экономика и согласованность Web

В production нет пересчёта сохранённого серверного результата. Тест через реальный Backend проверяет `A=Q+E`, `C=Q+E−B`, `T=P−E+B`, `G=Q−T`, где Q — согласованная цена либо P. Зелёная метка равна B. Проверены null и 0, отсутствие/равенство/изменение Q, предварительный результат при включённом неизвестном расходе, включение/исключение, автоматическое преимущество, связанный расход, отрицательная C и неположительная T. Состояние Q=P повторно сохраняется без увеличения revision.

Прочитаны production Web `ComparisonTable.tsx`, `economy.ts`, `NegotiationPanel.tsx`, `confirmation-losses.ts` и `presentation.ts`. Android использует те же поля исходной/согласованной цены, E/B/A/C/T/G, статусы и группировку связанных потерь. Поля неизвестных данных сохраняют null. Проверка Web здесь статическая, отдельная интерактивная Web-приёмка и её результаты принадлежат R1. Android UI-проверки ниже выполняются отдельно от HTTP-проверок.

## Закрытый стенд R1

Docker project — `drom-android-r2`, HTTP 20448, HTTPS 20449, hostname/SNI/Host `drom-profit.ru`. CA и секреты созданы штатным `deploy/prepare-demo.sh showcase` в `%LOCALAPPDATA%/DromProfit/android-r2-575d4f2`, вне Git. Backend/Web собраны из указанного R1 с закреплёнными Dockerfile. PostgreSQL/Redis используют digest из `deploy/compose.yaml`, отдельные тома и namespace `android-r2`.

`r2_backend.py` заменяет только socket transport sandbox worker по образцу существующего R1 `test_import_modes.py`. Настоящие FastAPI, parser, PostgreSQL, idempotency и Redis gate продолжают работать. Разрешены только synthetic ID `990100001`, `990100002`, `990100403`, `990100429`, `990100503`. Worker возвращает локальный синтетический HTML либо заданную ошибку, вызывает настоящий `before_send`. Backend работает во внутренних Docker-сетях. Создана новая отдельная synthetic authority, существующие live authority не используются.

Профиль Android с `dromProfitTestIp` разрешает DNS только для hostname стенда и направляет его на `10.0.2.2`/`127.0.0.1`. Остальные имена отклоняются, включая фото синтетического Live. URL и SNI не меняются. Тестовый CA добавляется только в debug и только для hostname endpoint. Trust-all, отключение hostname verification, разрешение общего cleartext и системная установка CA не используются.

### Воспроизведение

Для свежей подготовки из корня соберите образы и выполните штатный prepare-demo один раз

```powershell
docker build -f backend/Dockerfile -t drom-profit-r2-backend:local .
docker build -f web/Dockerfile -t drom-profit-r2-web:local .
$r2private = "$env:LOCALAPPDATA/DromProfit/android-r2-575d4f2".Replace('\', '/')
& "$env:ProgramFiles/Git/bin/bash.exe" deploy/prepare-demo.sh showcase $r2private
```

В созданном приватном compose.env задайте следующие несекретные параметры, сохраняя созданные ключи, CA и секреты

| Параметр | Значение стенда R2 |
| --- | --- |
| `DROM_PROD_BACKEND_IMAGE` | `drom-profit-r2-backend:local` |
| `DROM_PROD_WEB_IMAGE` | `drom-profit-r2-web:local` |
| `DROM_PROD_HTTP_PORT` / `DROM_PROD_HTTPS_PORT` | `20448` / `20449` |
| `DROM_PROD_APP_SUBNET` / `DROM_PROD_APP_IP_RANGE` | `10.232.62.0/27` / `10.232.62.16/28` |
| `DROM_PROD_NGINX_APP_IP` | `10.232.62.2`, соответствует forwarded allow IP в тестовом override |
| `DROM_PROD_IMPORT_MODE` / `DROM_LISTINGS_ACCESS_APPROVED` | `showcase` / `no` |

Проверьте отсутствие пересечения выбранной подсети с другими Docker-проектами. Для повторного запуска переиспользуйте подготовленные образы, частный каталог и отдельные тома. Не запускайте prepare-demo поверх сохранённого каталога.

Из корня запустите закрытую синтетическую фазу

```powershell
$r2env = "$env:LOCALAPPDATA/DromProfit/android-r2-575d4f2/compose.env"
$env:DROM_R2_ROOT = $PWD.Path.Replace('\', '/')
$env:DROM_R2_SYNTHETIC_PHASE = 'negative'
docker compose -p drom-android-r2 --env-file $r2env -f deploy/compose.yaml -f android/tools/acceptance/compose.r2.yaml up -d --no-build --pull never --wait nginx redis
```

Образы стенда — `drom-profit-r2-backend:local` и `drom-profit-r2-web:local`. В приватном compose.env задаются `DROM_PROD_*` имена штатного prepare-demo. Не используйте этот override на production. Подробный порядок подготовки и сборки образов находится в R1. [DEMO_SHOWCASE](DEMO_SHOWCASE.md)

Из `android`

```powershell
$env:JAVA_HOME = 'C:/Program Files/Android/Android Studio/jbr'
.\gradlew.bat :app:assembleDebug :app:assembleDebugAndroidTest `
  '-PdromProfitApiBaseUrl=https://drom-profit.ru:20449/' `
  '-PdromProfitTestIp=10.0.2.2' `
  "-PdromProfitTestCa=$env:LOCALAPPDATA/DromProfit/android-r2-575d4f2/ca.pem"
adb -s emulator-5572 install -r app/build/outputs/apk/debug/app-debug.apk
adb -s emulator-5572 install -r app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
adb -s emulator-5572 shell am instrument -w -e class ru.dedmos.dromprofit.data.next.R2BackendAcceptanceTest -e r2Backend true ru.dedmos.dromprofit.test/androidx.test.runner.AndroidJUnitRunner
adb -s emulator-5572 shell am instrument -w -e class ru.dedmos.dromprofit.presentation.R2UiAcceptanceTest -e r2Ui true ru.dedmos.dromprofit.test/androidx.test.runner.AndroidJUnitRunner
```

UI-сценарий требует пустых данных приложения на отдельном тестовом устройстве. На используемом пользователем устройстве не выполняйте `pm clear`. Backend-проверка создаёт собственные анонимные сессии и не требует очистки данных.

После полного UI-прогона используйте `R2UiRestartAcceptanceTest` с аргументом `r2Restart=conflict`, затем `adb -s emulator-5572 shell am force-stop ru.dedmos.dromprofit` и `r2Restart=verify-and-delete`, ещё один force-stop и `r2Restart=verify-deleted`. Запускайте фазы последовательно, без очистки данных приложения. Для отдельных strict Demo/Live прогонов временно задаётся `DROM_PROD_IMPORT_MODE`, пересоздаются только Backend/Nginx указанного проекта и класс `R2BackendAcceptanceTest` получает `r2Mode=demo` либо `r2Mode=live`. Затем восстанавливается Showcase. Во всех вариантах сохраняется synthetic override и внутренние сети.

Для отказа Redis остановите только Redis этого проекта, выполните тот же класс с `-e r2RedisDown true`, затем сразу запустите Redis с теми же параметрами Compose. Для отрицательных HTTP-проб после мобильного прогона выполните `python android/tools/acceptance/negative_checks.py`. Они проверяют восемь ошибок, включая настоящий Nginx limiter, и сохраняют только безопасные результаты. Пробы не заменяют UI-приёмку.

## Версии и команды

| Компонент | Проверенная версия |
| --- | --- |
| JDK | JetBrains Runtime 21.0.10, runtime 21.0.10+-14961533-b1163.108 |
| Gradle Wrapper | 9.4.1, checksum в wrapper properties |
| AGP / Kotlin / KSP | 9.2.1 / 2.2.10 / 2.3.4 |
| Compose BOM | 2026.02.01 |
| Retrofit / Gson | 3.0.0 / 2.11.0 |
| Room / Hilt / Coroutines | 2.8.4 / 2.59.2 / 1.10.2 |
| SDK / Build Tools | compile 37.0 revision 2 / 36.0.0 |
| target / minimum API | 36 / 26 |
| Эмулятор | отдельный DromProfitR2, Android 37.2 Google APIs Play Store x86_64, 1080×2340, density 440 |
| Генератор | версия 1.0, Python 3.13, PyYAML 6.0.2 |

Версии библиотек закреплены в `android/gradle/libs.versions.toml`, Gradle и checksum в wrapper properties. Установленный JDK и SDK приведены выше. Системные версии глобально не менялись.

```powershell
# Из android, автономный debug и проверки
.\gradlew.bat :app:testDebugUnitTest :app:lintDebug :app:assembleDebug :app:assembleDebugAndroidTest :app:assembleRelease --offline --max-workers=3 --console=plain
.\gradlew.bat :app:connectedDebugAndroidTest
# Генерация, из корня, в отдельном Python venv с requirements-contract.txt
python android/tools/generate_api.py --check
```

Release APK создаётся unsigned, без публикации. Для реального сервера задаётся HTTPS `dromProfitApiBaseUrl`. Debug-only CA/IP и assets не входят в release.

## Результаты проверок

Проверки выполнены отдельными профилями, UI-действия не подменяются HTTP-проверками.

| Проверка | Результат |
| --- | --- |
| Генератор `--check`, SHA OpenAPI | Успешно |
| JVM | 51 passed |
| Debug / release unsigned | Сборки успешны |
| Lint debug | 0 errors, 24 warnings, 1 hint, преимущественно существующие предупреждения версий/target SDK |
| Автономная инструментальная регрессия | 12 passed, 8 opt-in сценариев skipped, runner OK (20 tests), 119,891 с |
| Настоящий R1 через Android repository | 35/35 операций, экономика, потеря ответа после commit и replay без дубликата, conflict, confirmation/cancel, foreign GET/POST isolation, удаление/не-воскрешение — успешно, итоговый прогон 9,615 с |
| Фото через Android TLS | 6/6 успешно загружены и декодированы |
| Полный UI на настоящем R1 | Успешно, 126,414 с. Шесть фото, формы всех разделов, смешанный импорт, подтверждение/отмена, торг и Activity recreation |
| UI conflict | Успешно, 28,128 с. Конкурентная запись создаётся настоящим API, черновик сохраняется, явное повторное сохранение проходит |
| UI process restart | Успешно, 18,987 + 13,063 с. Два настоящих `am force-stop`, сохранены session/заметка/состояние удаления |
| Redis остановлен | Успешно, 2,115 с. Android читает карточки, создаёт заметку и два demo-импорта, Live отклоняется с 503 `source_unavailable` |
| Строгие Demo / Live | Успешно, 8,151 / 3,319 с. Каждый режим принимает свой источник, отвергает другой с 400 `unsupported_source`, без fallback |
| Ошибки настоящего R1/Nginx через TLS | Все 8 HTTP-проб успешны — invalid_url, unsupported_source, listing_unavailable, duplicate_listing, source_forbidden, source_unavailable, source_rate_limited, edge_rate_limited. Обе 429 сохраняют положительный Retry-After |
| Конфигурация стенда | Compose `config --quiet` успешен, фактический Alembic head подтверждён CLI |
| Release/обычный debug | Архивы APK не содержат тестовый CA и тестовую network security XML |

### Покрытие 26 сценариев мобильной приёмки

| № | Сценарий | Фактическая проверка |
| --- | --- | --- |
| 1 | Новая сессия | UI, production repository, PostgreSQL |
| 2 | Шесть demo-импортов | UI и repository |
| 3 | Шесть фотографий | UI проверяет Image semantics всех шести, отдельный Android HTTP-тест декодирует все шесть bitmap |
| 4 | Demo + synthetic Live | UI и repository в одной сессии |
| 5 | Сравнение | UI таблица, исходные цены и фото |
| 6 | Отчёт | UI, API PUT/DELETE |
| 7 | Уточнение | UI год, API PUT/DELETE |
| 8 | ДТП | UI создание, API CRUD |
| 9 | Юридические данные | UI залог, API статусы/категории |
| 10 | Эксплуатация | UI такси, API статусы/категории |
| 11 | Кузов | UI SVG капота, окраска, ремонт, decimal толщины |
| 12 | Недостаток | UI и API CRUD |
| 13 | Связанный расход | UI стоимость, API null/0/положительное значение |
| 14 | Ручной расход | UI и API CRUD |
| 15 | Преимущество | UI и API CRUD/automatic amount |
| 16 | Включение | UI связанного расхода, API expense/benefit inclusion |
| 17 | Заметка | UI и API CRUD |
| 18 | Согласованная цена | UI сохранение, API PUT/DELETE и Q=P no-op |
| 19 | Итог/цель | UI отображение, JVM presentation и реальные серверные формулы/пограничные состояния через Android repository |
| 20 | Все записи | UI overview |
| 21 | Подтверждение | UI смена статуса и удаление машины, API связанные потери |
| 22 | Отмена | UI отмена и повторное подтверждение, API дополнительно читает неизменённый залог до подтверждения |
| 23 | Revision conflict | UI с реальным конкурирующим запросом, обновление карточки и сохранность черновика |
| 24 | Replay | Instrumented interceptor закрывает настоящий успешный ответ после записи R1 и бросает IOException. Повтор того же WriteAttempt возвращает единственную заметку из PostgreSQL replay. JVM ViewModel проверяет неизменность ключа. В UI потеря ответа не инъецируется |
| 25 | Удаление автомобиля | UI подтверждение, API 204/404/replay invalidation |
| 26 | Перезапуск | Activity recreation и два настоящих перезапуска процесса с сохранением сессии/данных/удаления |

Во время подготовки UI-теста исправлены его селекторы и закрытие клавиатуры. Первый прогон одновременно со сборкой получил сетевой тайм-аут до третьего запроса на Nginx. Изолированный итоговый UI-прогон успешен при прежних сетевых тайм-аутах и лимитах. Глобальные тайм-ауты не увеличивались.

При совместном выполнении fault/сборочных проверок собственная baseline synthetic authority сохранила неразрешённый pending-маркер. Gate корректно запретил новые внешние отправки. Маркер оставлен для диагностики. Отрицательные пробы перенесены в явно заданную новую synthetic phase `negative` с отдельным scope через `DROM_R2_SYNTHETIC_PHASE`. Это ручная изоляция фаз приёмки, прежние authority не сбрасываются и не меняются. Параметр относится только к закрытому harness, штатная production-конфигурация не изменена.

Артефакты текущей проверки находятся в игнорируемом `android/app/build/outputs/r2`. Приватные сертификаты/ключи, anonymous token и полные журналы запросов в Git не сохраняются.

### Артефакты и завершение стенда

| Артефакт | SHA-256 |
| --- | --- |
| `android/app/build/outputs/r2/app-offline-debug.apk` | `1E9CEC3C3B4C2153E1E8F350FAC9507AAD1395678A9BC3DF906FEA6BE1F8EA3D` |
| `android/app/build/outputs/r2/app-stand-debug.apk` | `0884C9F953C9A377480A36C58395AC5B6344C5FCB0367F668F44301B29FE9BAA` |
| `android/app/build/outputs/apk/release/app-release-unsigned.apk` | `3EBA1B067042A018C16294A9178397DB820F7C5EC918F5D124A4D697B9D10B1F` |

Первый APK работает автономно. Второй предназначен для закрытого стенда из этого отчёта. Скриншоты подтверждения, торга, шести машин и смешанного импорта находятся в `android/app/build/outputs/r2/ui-success-previews`. Журналы разделены на `offline-instrumentation`, `backend-instrumentation`, `ui-instrumentation`, `ui-conflict`, `ui-verify-and-delete`, `ui-verify-deleted`, `redis-down-instrumentation`, `mode-demo-instrumentation`, `mode-live-instrumentation`, `negative-http`, `final-build`, `kotlin-toolchain`.

Идентификаторы образов из фактического `docker image inspect .Id` — Backend `sha256:1e15fff1c7f68a58871ac73d2b90512e5dc55c0de364f99f031afe4c8e2dcc39`, Web `sha256:55787d3ce25dd8a015333e255f679003dfb1067939fe616abfa5981f26b16269`. `dependencyInsight` подтвердил фактический Kotlin compiler 2.2.10.

После приёмки выполнен `compose down` только для `drom-android-r2`, без удаления томов. Эмулятор `emulator-5572` остановлен. Отдельные PostgreSQL/Redis тома, приватный каталог CA и данные выделенного AVD сохранены. Существующие чужие контейнеры, ветки и `.idea` не изменялись.

## Ограничения

Реальные запросы к Дрому не выполнялись. Успех синтетического Live подтверждает интеграцию Android/Core/parser/Redis, реальный допуск и доступность внешнего источника остаются отдельной приёмкой. Устройство использует Android 37.2, отдельный прогон минимального API 26 и физического телефона не проводился. Локальные release сборки unsigned и не опубликованы. Z3, мутационное тестирование, исследовательский режим и аналитика в R2 не входят.

Потеря ответа инъецировалась на уровне instrumented production repository, не в UI. Согласованность Web дополнительно проверялась по его production-коду, интерактивный Web-прогон R2 не выполнялся. Приёмка предназначена для передачи на общую проверку R2, разрешение реального Live и публикация приложения в неё не входят.

## Изменённые файлы

Полный список относительно проверенного R1, включая документацию

```text
android/.gitignore
android/README.md
android/app/build.gradle.kts
android/app/src/androidTestDebug/java/ru/dedmos/dromprofit/data/next/R2BackendAcceptanceTest.kt
android/app/src/androidTestDebug/java/ru/dedmos/dromprofit/presentation/R2UiAcceptanceTest.kt
android/app/src/androidTestDebug/java/ru/dedmos/dromprofit/presentation/R2UiRestartAcceptanceTest.kt
android/app/src/debug/AndroidManifest.xml
android/app/src/debug/java/ru/dedmos/dromprofit/data/next/DemoComparisonRepository.kt
android/app/src/debug/java/ru/dedmos/dromprofit/data/next/DemoProfiles.kt
android/app/src/main/java/ru/dedmos/dromprofit/data/NetworkPhotos.kt
android/app/src/main/java/ru/dedmos/dromprofit/data/next/EndpointClient.kt
android/app/src/main/java/ru/dedmos/dromprofit/data/next/NetworkComparisonRepository.kt
android/app/src/main/java/ru/dedmos/dromprofit/data/next/api/ApiDomain.kt
android/app/src/main/java/ru/dedmos/dromprofit/data/next/api/ApiJson.kt
android/app/src/main/java/ru/dedmos/dromprofit/data/next/api/ApiModels.kt
android/app/src/main/java/ru/dedmos/dromprofit/data/next/api/ApiOperation.kt
android/app/src/main/java/ru/dedmos/dromprofit/data/next/api/ApiOperations.kt
android/app/src/main/java/ru/dedmos/dromprofit/data/next/api/ApiOverrideRules.kt
android/app/src/main/java/ru/dedmos/dromprofit/data/next/api/ApiWrites.kt
android/app/src/main/java/ru/dedmos/dromprofit/data/next/api/ComparisonApi.kt
android/app/src/main/java/ru/dedmos/dromprofit/domain/next/ComparisonRepository.kt
android/app/src/main/java/ru/dedmos/dromprofit/domain/usecases/comparison/NextComparisonUseCases.kt
android/app/src/main/java/ru/dedmos/dromprofit/presentation/components/VehicleMedia.kt
android/app/src/main/java/ru/dedmos/dromprofit/presentation/screens/next/NextOperationDialog.kt
android/app/src/main/java/ru/dedmos/dromprofit/presentation/screens/next/records/ConfirmationLabels.kt
android/app/src/main/java/ru/dedmos/dromprofit/presentation/screens/next/records/PriceAndNegotiation.kt
android/app/src/main/java/ru/dedmos/dromprofit/presentation/viewmodels/NextComparisonViewModel.kt
android/app/src/test/java/ru/dedmos/dromprofit/data/next/ApiBoundaryTest.kt
android/app/src/test/java/ru/dedmos/dromprofit/data/next/ApiFixtures.kt
android/app/src/test/java/ru/dedmos/dromprofit/data/next/ComparisonApiContractTest.kt
android/app/src/test/java/ru/dedmos/dromprofit/presentation/R2PresentationTest.kt
android/app/src/test/resources/r2/car-detail.json
android/docs/api-operations-r2.md
android/tools/acceptance/compose.r2.yaml
android/tools/acceptance/negative_checks.py
android/tools/acceptance/r2_backend.py
android/tools/acceptance/tls_client.py
android/tools/generate_api.py
android/tools/requirements-contract.txt
docs/android-integration-acceptance-r2.md
docs/technical-review-remediation.md
```

## Дополнение после R3-01

Работа продолжена в `codex/android-r2-r1` поверх Android `df691c9a228401319ebb41994a3b63f43266c755`. Проверены Backend R1 `575d4f203efe96d44cbd9a0daf56ffa8f59b4110` и опубликованный R3-Fix `22182126169b00c3da35146241595dcb2f5d4515`. Результаты R3 и согласованная семантика взяты из [отчёта R3](https://github.com/Dedmos1432/Drom-Profit/blob/22182126169b00c3da35146241595dcb2f5d4515/docs/formal-verification-r3.md), [отчёта R3-Fix](https://github.com/Dedmos1432/Drom-Profit/blob/22182126169b00c3da35146241595dcb2f5d4515/docs/formal-verification-fixes-r3.md) и [трассировки](https://github.com/Dedmos1432/Drom-Profit/blob/22182126169b00c3da35146241595dcb2f5d4515/tools/formal-verification/traceability.md).

SHA проверенного Android `f755fe9640ce38ca253817e1f329719fe938f6b5`. Список изменений доступен через `git show --name-only f755fe9`. Рабочие изменения сосредоточены в `NextOperationDialog.kt`, `ConfirmationLabels.kt` и `NextComparisonTable.kt`. Gradle подключает общие векторы к JVM-тестам, штатные тесты перечислены ниже.

| Правила | Что проверено |
| --- | --- |
| R3-01, I10–I14 | Подписи «Залог» и «Такси» из R2 подтверждены на устройстве. Таблица и диалог используют общий словарь коротких названий. Тест полноты сверяет категории и детали кузова с enum OpenAPI, покрывает все виды потерь, пользовательский текст и родовые подписи известных видов с неизвестным ключом. Дефекты с одинаковым названием и разными ID остаются отдельными, расход привязан по ID источника. При удалении машины диалог показывает возвращённые сервером позиции. |
| Совместимость R3-Fix | `legal.comment` и `usage.comment` приходят как элементы действующего вида `inspection`, с `amount=null` и `included=null`. Android показывает строку «Комментарий к проверке» только при её наличии в плане. На R1 такая строка отсутствует. Проверены очистка комментария при сохранении прежнего статуса и сохранность текста после отмены сброса. DTO и контракт подходят для обоих кандидатов. |
| E02, E09, I11 | Пройдены отсутствующая, нулевая и положительная скидки и её удаление. В плане проверены неизвестная, нулевая, положительная и исключённая оценки расходов. Настоящий Backend возвращает также исключённое автоматическое преимущество с оценкой 0 ₽. |
| E12–E16 | 19 общих векторов проходят через DTO и модель представления с точным `Long`. Проверены знаки отклонения, отрицательный итог, нулевая и отрицательная цель, большие числа до 2×10¹² ₽. В Compose для обоих неположительных случаев показано сообщение о недоступной цели, оценка отклонения отсутствует. |
| R01–R05 | Старая revision и токен дают `revision_conflict`. Текущая revision и старый токен возвращают актуальный план. Просмотр плана и оба отказа сохраняют исходную карточку. Явное подтверждение удаляет нужные сведения, независимые заметка и расход сохраняются. Повтор подтверждённой команды возвращает сохранённый результат, изменённое тело с тем же ключом отклоняется. Изоляция сессий уже проверена в R2. |

### Штатные тесты и запуск

- JVM. `R2PresentationTest`, `NextConfirmationLossesTest`, `NegotiationVectorsTest`, `ComparisonApiContractTest`, `NextComparisonViewModelTest`. Векторы читаются напрямую из [общего файла переговоров](../shared/proposals/negotiation-2.0.0/vectors.json).
- Compose на устройстве. `NextConfirmationAndPricesTest` и `NextComparisonRowsTest`. Используются production-компоненты с синтетическими входами.
- Backend через Android. `R2BackendAcceptanceTest#r3ConfirmationPlansAndStaleTokens`. Используются production Retrofit/Gson и закрытый Nginx/PostgreSQL/Redis.
- Экраны Android через тот же Backend. `R2UiAcceptanceTest#r3LocalizedPlansCancelAndRecoverFromStaleConfirmation`. После отмены данные сверяются чтением карточки, затем конкурирующая запись делает первоначальный план устаревшим. Пользователь видит конфликт, состояние формы сохраняется и требуется новое явное подтверждение.

Сборка из `android` — `gradlew.bat :app:testDebugUnitTest :app:lintDebug :app:assembleDebug :app:assembleDebugAndroidTest`. Для сетевых прогонов используйте параметры CA, IP и URL из раздела «Воспроизведение». На отдельном эмуляторе с двумя APK из той же сборки:

```powershell
$runner = 'ru.dedmos.dromprofit.test/androidx.test.runner.AndroidJUnitRunner'
adb -s emulator-5572 shell am instrument -w -e class 'ru.dedmos.dromprofit.presentation.NextConfirmationAndPricesTest,ru.dedmos.dromprofit.presentation.NextComparisonRowsTest' $runner
adb -s emulator-5572 shell am instrument -w -e class 'ru.dedmos.dromprofit.data.next.R2BackendAcceptanceTest#r3ConfirmationPlansAndStaleTokens' -e r3Backend r1 $runner
adb -s emulator-5572 shell am instrument -w -e class 'ru.dedmos.dromprofit.presentation.R2UiAcceptanceTest#r3LocalizedPlansCancelAndRecoverFromStaleConfirmation' -e r3Ui r1 $runner
```

Экранный прогон требует пустых данных приложения на выделенном эмуляторе. Для R3-Fix повторите с аргументом `fix` на соответствующем Backend. Стенд `drom-android-r3` использовал отдельные тома, CA закрытого R2-стенда и synthetic phase `r3android`. R3-Fix собран локально из проверенного образа R1 и единственного изменённого runtime-файла `backend/app/domain.py` из архива Git `2218212`. Переключение сделано через `DROM_PROD_BACKEND_IMAGE`, TLS и ограничения Nginx сохранены. Ожидание при edge 429 применяется только в тесте и сохраняет исходный `WriteAttempt`.

| Прогон | Результат |
| --- | --- |
| JVM | 54 пройдены, 0 ошибок |
| Сборка Android | Debug и instrumented APK собраны, lint — 0 ошибок, 24 предупреждения и 1 подсказка |
| Compose | 5 пройдены, включая статусы таблицы, связанные потери и торг |
| Сеть через Android | Целевой тест прошёл на обоих Backend. R1 — 4,473 с, R3-Fix — 4,879 с |
| Сквозной экран Android | Целевой UI-сценарий прошёл на обоих Backend. R1 — 50,849 с, R3-Fix — 53,321 с |

Журналы и скриншоты сохранены в `android/app/build/outputs/r3`. UI-проверка использует один эмулятор Android 17. Реальные запросы к Дрому отсутствовали. Формальная модель Z3, мутации, Web-приёмка и полный набор из 59 комбинаций Backend/MSW относятся к опубликованному R3-Fix. Объём Android-проверки приведён в таблицах выше.
