# Drom Profit · Backend для Android R2

| Роль | Ветка | Проверенный SHA | Схема |
| --- | --- | --- | --- |
| История исправлений R1 | [feature/review-fixes](https://github.com/Dedmos1432/Drom-Profit/tree/feature/review-fixes) | `575d4f203efe96d44cbd9a0daf56ffa8f59b4110` | Основа R3-Fix |
| Основной кандидат R2 | [feature/formal-verification](https://github.com/Dedmos1432/Drom-Profit/tree/feature/formal-verification) | `22182126169b00c3da35146241595dcb2f5d4515` | OpenAPI 2.0.0, 35 операций, `0005_negotiation_v2` |
| Финальная проверка совместимости | [feature/product-analytics](https://github.com/Dedmos1432/Drom-Profit/tree/feature/product-analytics) | `3fe201bf4fa746571109b00e2bb86196043a02be` | OpenAPI 2.1.0, 36 операций, `0006_product_analytics` |

Закончите типизацию DTO, локализацию confirmation plan, экономику, revision, идемпотентность и сборку debug APK на R3-Fix. Затем повторите тот же сценарий на R4 с выключенной аналитикой. Все прежние 35 операций сохранены. R1 входит в R3-Fix, R3-Fix входит в R4. Ветка R4 содержит отдельный коммит с этой инструкцией и инструментами. Для запуска команда ниже фиксирует именно проверенный Backend SHA.

## Получение кода

Выполняйте из существующего клона командного репозитория в PowerShell. Нужны Git for Windows с Bash и OpenSSL, Docker Desktop с Linux amd64 и Compose 2.33.1+, Python 3 для проверки HTTPS и Android SDK Platform Tools для подключения устройства. Для первой сборки нужны доступ к реестрам образов и пакетным кешам. В новом клоне используйте [командный репозиторий](https://github.com/Dedmos1432/Drom-Profit).

```powershell
git fetch origin
git merge-base --is-ancestor 22182126169b00c3da35146241595dcb2f5d4515 origin/feature/formal-verification
if ($LASTEXITCODE) { throw 'R3 commit is missing from its published branch' }
git merge-base --is-ancestor 3fe201bf4fa746571109b00e2bb86196043a02be origin/feature/product-analytics
if ($LASTEXITCODE) { throw 'R4 commit is missing from its published branch' }
git worktree add --detach ../drom-android-r3 22182126169b00c3da35146241595dcb2f5d4515
git worktree add --detach ../drom-android-r4 3fe201bf4fa746571109b00e2bb86196043a02be
git worktree add --detach ../drom-android-handoff origin/feature/product-analytics
git -C ../drom-android-r3 rev-parse HEAD
git -C ../drom-android-r4 rev-parse HEAD
git -C ../drom-android-handoff rev-parse HEAD
```

## Стенд Windows

Скрипт собирает production Backend и Web из выбранного checkout и запускает штатный Compose Showcase с отдельными PostgreSQL, Redis, Nginx и петлевыми портами. Он проверяет полный SHA и при первой подготовке генерирует отдельные пароли и локальный CA через `prepare-demo.sh`. Внешний импорт закрыт конфигурацией и внутренней сетью. Скрипт использует проекты `drom-android-r3` и `drom-android-r4`, теги образов с SHA, разные порты и разные тома. Существующий пользовательский Showcase на 18449 не участвует.

```powershell
$handoff = (Resolve-Path ../drom-android-handoff).Path
$r3 = (Resolve-Path ../drom-android-r3).Path
$r4 = (Resolve-Path ../drom-android-r4).Path
$manage = "$handoff/tools/android-backend.ps1"
$state = "$env:LOCALAPPDATA/DromProfit/android-backend"

& $manage -Candidate r3 -Action build -Repository $r3
& $manage -Candidate r3 -Action up -Repository $r3
& $manage -Candidate r3 -Action status -Repository $r3
docker exec drom-android-r3-postgres-1 psql -XAt -U drom -d drom_profit -c 'SELECT version_num FROM alembic_version'
python -B "$handoff/tools/android_backend_smoke.py" r3 --ca "$state/r3/ca.pem"

& $manage -Candidate r4 -Action build -Repository $r4
& $manage -Candidate r4 -Action up -Repository $r4
& $manage -Candidate r4 -Action status -Repository $r4
docker exec drom-android-r4-postgres-1 psql -XAt -U drom -d drom_profit -c 'SELECT version_num FROM alembic_version'
python -B "$handoff/tools/android_backend_smoke.py" r4 --ca "$state/r4/ca.pem"
```

Ожидайте четыре healthy-сервиса и `provision`/`migrate` с кодом 0. Серверный smoke проверяет HTTPS, пустую сессию, шесть demo-импортов и JPEG, запись, revision и replay. Он использует только loopback и хранит Bearer в памяти. Повторный запуск сразу после предыдущего может упереться в штатный лимит Nginx. Перед повтором выдержите 40 секунд. Проверка HTTPS без записи в Windows. Schannel сохраняет проверку имени и цепочки. Опция `--ssl-revoke-best-effort` учитывает отсутствие точки проверки отзыва у локального CA.

```powershell
curl.exe --ssl-revoke-best-effort --noproxy '*' --cacert "$state/r3/ca.pem" --resolve drom-profit.ru:28449:127.0.0.1 -fsS -o NUL https://drom-profit.ru:28449/demo-showcase.html
curl.exe --ssl-revoke-best-effort --noproxy '*' --cacert "$state/r4/ca.pem" --resolve drom-profit.ru:28459:127.0.0.1 -fsS -o NUL https://drom-profit.ru:28459/demo-showcase.html
```

При конфликте сетей проверьте `docker network ls`, `docker network inspect` и маршруты хоста. Скрипт назначает `10.231.213.0/27` и `10.231.214.0/27` для app и отдельные /28 для edge, database и cache. Если эти диапазоны заняты, выберите свободный префикс для выбранного проекта в локальной копии скрипта. Согласованно меняются app subnet, диапазон и IP Nginx, которому доверяет FastAPI. Если конфликтуют только дополнительные сети, измените одноимённый `networks.yaml` частного каталога на свободные /28. Сохраните `internal: true` основной конфигурации для database и cache.

Остановка сохраняет секреты, CA и именованные тома. Для повторного запуска используйте прежние параметры `up`. Выберите тот же проект и CA. Срок локального TLS — 14 дней. Новый CA требует отдельного debug-профиля доверия. [Showcase и Linux-команды подготовки](DEMO_SHOWCASE.md) · [D5 и откат](production-backup-recovery.md)

```powershell
& $manage -Candidate r3 -Action down -Repository $r3
& $manage -Candidate r4 -Action down -Repository $r4
```

## Android Emulator и устройство по USB

Origin R3 — `https://drom-profit.ru:28449`, R4 — `https://drom-profit.ru:28459`. Имя должно оставаться в URL. Nginx проверяет TLS SNI и Host. Для стандартного запущенного Emulator и устройства с разрешённым USB debugging выберите serial из `adb devices`.

```powershell
adb devices
adb -s <serial> reverse tcp:28449 tcp:28449
adb -s <serial> reverse tcp:28459 tcp:28459
adb -s <serial> reverse --list
```

В рабочей ветке R2 настройте **только debug-вариант**:

1. Передайте `-PdromProfitApiBaseUrl=https://drom-profit.ru:28449` в сборку debug APK. Для R4 измените порт на 28459.
2. Установите для API-клиента и загрузчика локальных demo-фото точечный debug DNS: при запросе имени `drom-profit.ru` возвращайте IPv4 `127.0.0.1` для ADB reverse. Для прочих имён делегируйте системному DNS. У OkHttp это делается через `Dns` и `InetAddress.getByAddress`. Прокси для локального debug-клиента не требуется, при системном прокси задайте прямое соединение именно этому клиенту. На Emulator допустим также `10.0.2.2` в таком же правиле DNS с тем же hostname и портом. Подстановка IP выполняется резолвером, URL сохраняется. В проверенном checkout загрузка фото в `VehicleMedia.kt` использует `HttpURLConnection`, поэтому настройка OkHttp для API сама по себе её не охватывает. В R2 передайте загрузчику фото тот же debug-транспорт с проверкой origin и запретом редиректов. Системное разрешение имени на тестовом устройстве, настроенное отдельно, также подходит обоим клиентам.
3. Поместите **публичный** `ca.pem` выбранного проекта в debug resources. В debug Network Security Config для точного домена `drom-profit.ru` задайте `cleartextTrafficPermitted="false"` и `<trust-anchors><certificates src="@raw/drom_android_ca" /></trust-anchors>`. В остальном оставьте штатную валидацию TLS и hostname. Ключ CA, ключ сервера, секреты и тестовый CA для release не нужны.
4. После проверки снимите перенаправление командой `adb -s <serial> reverse --remove tcp:28449` и аналогично для 28459.

На компьютере проверены строгий TLS, имя, порт и Host для обоих origin. APK, ADB-туннель и фактическое поведение debug DNS и Network Security Config на устройстве проверяет Dedmos. Android-код этим пакетом не менялся.

## Локальные фотографии

Каждый исходный URI состоит из точного origin `https://assets.example.test` и одного из путей ниже. Android подставляет origin выбранного стенда для этих HTTPS URI без query и fragment и запрашивает путь в локальном Nginx. Остальные URI не подлежат такой подстановке. Запрос к внешнему `assets.example.test` не нужен.

| Demo-ссылка | Автомобиль | Исходный image_url | Локальный путь |
| --- | --- | --- | --- |
| `https://auto.drom.ru/demo/990000001.html` | Toyota Camry | `https://assets.example.test/demo/vehicles/camry-xv50-silver.jpg` | `/demo/vehicles/camry-xv50-silver.jpg` |
| `https://auto.drom.ru/demo/990000002.html` | Mazda 6 | `https://assets.example.test/demo/vehicles/mazda6-gj.jpg` | `/demo/vehicles/mazda6-gj.jpg` |
| `https://auto.drom.ru/demo/990000003.html` | Kia Optima | `https://assets.example.test/demo/vehicles/kia-optima-jf-2018.jpg` | `/demo/vehicles/kia-optima-jf-2018.jpg` |
| `https://auto.drom.ru/demo/990000004.html` | Honda Accord | `https://assets.example.test/demo/vehicles/accord-ix.jpg` | `/demo/vehicles/accord-ix.jpg` |
| `https://auto.drom.ru/demo/990000005.html` | Toyota RAV4 | `https://assets.example.test/demo/vehicles/rav4-xa40.jpg` | `/demo/vehicles/rav4-xa40.jpg` |
| `https://auto.drom.ru/demo/990000006.html` | Nissan X-Trail | `https://assets.example.test/demo/vehicles/x-trail-t32.jpg` | `/demo/vehicles/x-trail-t32.jpg` |

## Confirmation plan и проверка R2

На R3-Fix Backend добавляет отдельный элемент при потере общего комментария. Поля имеют значения `kind=inspection`, `key=legal.comment` либо `usage.comment`, `title=Комментарий к проверке`, `amount=null`, `included=null`. Покажите элемент в соответствующей группе по данным плана без текста комментария. Проверьте `pledge → Залог`, `taxi → Такси`, незнакомые ключи, null и 0 ₽, одноимённые строки, связанные расходы, устаревшую revision, токен подтверждения и отмену. В комплекте 59 общих векторов. [Фикстуры](../shared/fixtures/confirmation-plan-vectors.json) · [Исправления R3-Fix](formal-verification-fixes-r3.md)

Для синтетической проверки ветви live используйте тесты подставного транспорта по инструкции Showcase, отдельно от мобильного стенда. У Android Showcase есть только demo-импорт. План завершения R2 включает тесты DTO и отображения, APK на эмуляторе и при наличии устройства по USB, затем тот же сценарий против R4.

## R4 и аналитика

Для обычной приёмки `up` выставляет `DROM_ANALYTICS_ENABLED=no`. На R4 можно повторить короткий серверный сценарий с флагом `-Analytics`:

```powershell
& $manage -Candidate r4 -Action up -Repository $r4 -Analytics
python -B "$handoff/tools/android_backend_smoke.py" r4 --ca "$state/r4/ca.pem" --mode on
& $manage -Candidate r4 -Action up -Repository $r4
```

Backend сам пишет создание сессии, попытку с наблюдаемым исходом, успешный или неуспешный импорт и новое сохранение. Добавьте `X-Client-Platform: android` в общий сетевой слой для атрибуции. Без него такие наблюдения имеют платформу `unknown`. Клиентские события открытий можно добавить после завершения R2.

`POST /api/analytics/events` принимает существующий Bearer, версию 1, платформу `android` и события `app_opened`, `import_submitted`, `feature_opened`. Используйте до 20 событий и 8192 байт на запрос. Рекомендуемый буфер 50, отправка примерно через 15 секунд при наличии событий и один повтор на сетевой сбой. ID `import_submitted` совпадает с UUID команды. Повтор сохраняет ID и исходное время. Читайте `X-Product-Analytics: on|off` из `GET /api/cars`. На off трафик аналитики прекращается. До появления клиентских открытий соответствующие показатели Android недоступны. [OpenAPI](../shared/openapi.yaml) · [Каталог и правила R4](product-analytics.md)

Штатный сервис `migrate` применяет нужный head перед запуском. Храните R3 и R4 в отдельных проектах и томах. При возврате к R3 используется его БД с `0005_negotiation_v2` либо отдельное восстановление принятой D5-копии. [Процедура D5](production-backup-recovery.md)

## Контрольная серверная проверка

Оба production Backend/Web собраны. Оба Showcase прошли TLS на указанных origin с отдельными CA, контроль состояния, шесть demo-импортов и шесть JPEG. По каждому API проверены обычная запись, повтор импорта и записи с прежним ключом и ответ `revision_conflict`. На R4 без сбора таблица аналитики была пуста. С включённым сбором запросы с заголовком `android` дали ровно 14 событий. Зафиксированы 1 сессия, 6 попыток, 6 успехов и 1 сохранение. Повторы не добавили событий. В тестовой БД временный отказ INSERT в аналитику сохранил доступность обычной операции. После выключения сбора и `down` / `up` сохранились карточки, сессии и аналитические строки.

В третьем временном проекте штатная миграция прошла с `0005_negotiation_v2` до `0006_product_analytics` и сохранила синтетическую сессию. Все проекты этой проверки остановлены с сохранением томов. Пользовательский Showcase и общая live authority оставались вне проверок. Использовались локальные fixtures и HTTPS-запросы к loopback.
