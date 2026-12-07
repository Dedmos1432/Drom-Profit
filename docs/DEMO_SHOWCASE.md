# Дром Профит · Демонстрация R1

## Режимы импорта

| Сценарий | Сервер | Доступ к источнику |
| --- | --- | --- |
| Основной Showcase | `DROM_PROD_IMPORT_MODE=showcase` | Demo и согласованный Live в одной сессии. Параметр `DROM_LISTINGS_ACCESS_APPROVED=no` по умолчанию. |
| Автономный Demo | `DROM_PROD_IMPORT_MODE=demo` | Только шесть локальных объявлений. Для автономного запуска достаточно Nginx, FastAPI и PostgreSQL. |
| Live | `DROM_PROD_IMPORT_MODE=live`, прежний `drom` поддерживается | Только разрешённые ссылки Дрома. Для реального импорта требуется отдельный действующий допуск и подготовленная Redis authority. |

Сборка Web в каждом случае использует настоящий same-origin API 2.0.0. MSW нужен при разработке. Параметры открытого live требуют согласования scope, generation, точных хостов, политики и сети. R1 проверяет соответствующую ветку синтетически. Переход на Demo при ошибке выполняется вводом demo-ссылки в уже открытую форму. [Правила Redis](redis-operations.md) · [Эксплуатация](production-deployment.md)

Для последующего разрешённого подключения используется `deploy/compose.approved-listings.yaml` с явным `DROM_PROD_LISTING_EGRESS_NETWORK`, `DROM_LISTINGS_ACCESS_APPROVED=yes`, точными `DROM_LISTINGS_HOSTS` и отдельно подготовленными `DROM_LISTING_EGRESS_SCOPE` и `DROM_LISTING_EGRESS_GENERATION`. До включения согласуйте сеть и проверьте authority штатной read-only пробой. [Политика допуска](redis-operations.md)

## Каталог

| Автомобиль | Каноническая ссылка | Алиас | Локальный файл в `web/public/demo/vehicles/` |
| --- | --- | --- | --- |
| Toyota Camry | `https://auto.drom.ru/demo/990000001.html` | `demo/101.html` | `camry-xv50-silver.jpg` |
| Mazda 6 | `https://auto.drom.ru/demo/990000002.html` | `demo/103.html` | `mazda6-gj.jpg` |
| Kia Optima | `https://auto.drom.ru/demo/990000003.html` | — | `kia-optima-jf-2018.jpg` |
| Honda Accord | `https://auto.drom.ru/demo/990000004.html` | `demo/102.html` | `accord-ix.jpg` |
| Toyota RAV4 | `https://auto.drom.ru/demo/990000005.html` | `demo/105.html` | `rav4-xa40.jpg` |
| Nissan X-Trail | `https://auto.drom.ru/demo/990000006.html` | `demo/104.html` | `x-trail-t32.jpg` |

Алиасы ведут к текущим снимкам с каноническими ID. Например, `101` и `990000001` представляют одну карточку с актуальными синтетическими полями. Три короткие ссылки из API 0.3.0 относились к трём другим снимкам Camry и остались историческими. Изображения переиспользованы из комплекта проекта. Web разрешает только точный путь к локальному JPEG у демонстрационного photo origin `assets.example.test` и загружает его с Nginx того же сайта. Значение `https://assets.example.test/...` сохраняет формат HTTPS URI действующего контракта. [Единый каталог](../shared/fixtures/import-snapshots.json) · [Алиасы](../shared/fixtures/demo-aliases.json) · [Исходная атрибуция](../android/app/src/debug/assets/demo/vehicles/ATTRIBUTION.md)

## Подготовка образов

Нужны Docker Engine / Docker Desktop с Linux amd64 и Compose 2.33.1+. Для первой сборки нужны доступ к реестру и пакетному кешу. Перед выходом в автономный режим проверьте наличие четырёх готовых образов и подготовьте секреты и тестовый TLS на ноутбуке. Node 24.11.1 и npm 11.6.2 проверены локально. Образ сборки фиксирует Node 24.23.0, npm 11.21.3 и digest. Python 3.14.10, production-lock Python и образы Nginx, PostgreSQL и Redis сохранены. [Процедура переноса архивов и проверка digest](production-deployment.md#сборка-вне-vps)

Из корня репозитория в PowerShell или Linux выполните:

~~~sh
docker build --platform linux/amd64 -t drom-profit-r1-web:local -f deploy/Dockerfile.web .
docker build --platform linux/amd64 --build-context release_shared=shared --build-arg REQUIREMENTS_FILE=requirements-production.txt --target production -t drom-profit-r1-backend:local -f backend/Dockerfile backend
~~~

Проверьте PostgreSQL и Redis по digest из `deploy/compose.yaml` заранее. Держите готовые слои на устройстве до отключения сети. Команды запуска используют `--no-build --pull never`.

## Запуск на Linux

~~~sh
show="$HOME/.config/drom-profit/r1-showcase"
demo="$HOME/.config/drom-profit/r1-demo"
sh deploy/prepare-demo.sh showcase "$show"
sh deploy/prepare-demo.sh demo "$demo"

# Основной сценарий
docker compose -p drom-r1-showcase --env-file "$show/compose.env" -f deploy/compose.yaml up -d --no-build --pull never --wait nginx redis
# Резервный сценарий, когда основной контур недоступен
docker compose -p drom-r1-demo --env-file "$demo/compose.env" -f deploy/compose.yaml up -d --no-build --pull never --wait nginx
~~~

## Запуск на Windows

Из PowerShell в корне репозитория. Git for Windows используется для генерации файлов секрета и локального TLS.

~~~powershell
$bash = 'C:/Program Files/Git/bin/bash.exe'
$show = "$env:LOCALAPPDATA/DromProfit/r1-showcase".Replace('\','/')
$demo = "$env:LOCALAPPDATA/DromProfit/r1-demo".Replace('\','/')
$env:MSYS_NO_PATHCONV = '1'
& $bash deploy/prepare-demo.sh showcase $show
& $bash deploy/prepare-demo.sh demo $demo

docker compose -p drom-r1-showcase --env-file "$show/compose.env" -f deploy/compose.yaml up -d --no-build --pull never --wait nginx redis
# По необходимости запускается автономный резерв.
docker compose -p drom-r1-demo --env-file "$demo/compose.env" -f deploy/compose.yaml up -d --no-build --pull never --wait nginx
~~~

Подготовка выполняется один раз. В следующих запусках переиспользуйте частный каталог, имя и том. Ожидаемые порты Showcase — 18448/18449, Demo — 19448/19449. На VPS используйте один контур. Если автоматические IPv4-пулы Docker исчерпаны, задайте свободные непересекающиеся подсети для `edge`, `database` и `cache` отдельным compose override текущего проекта, сохранив `internal: true` для последних двух.

## Проверка и показ

Используйте `docker compose … ps` с теми же `-p`, `--env-file` и `-f`. PostgreSQL, Backend и Nginx должны быть healthy, а provision и migrate завершены с кодом 0. В автономном резерве Redis не запускается. Пример строгой локальной проверки TLS для Showcase:

~~~sh
curl --cacert "$show/ca.pem" --resolve drom-profit.ru:18449:127.0.0.1 -fsS https://drom-profit.ru:18449/demo-showcase.html
~~~

Откройте `https://drom-profit.ru:18449/` (основной) или `https://drom-profit.ru:19449/` (резерв). Для локальной проверки разрешите имя `drom-profit.ru` на `127.0.0.1` в отдельном браузерном профиле и доверяйте только сертификату своего проверенного стенда. Например, Chrome принимает `--host-resolver-rules="MAP drom-profit.ru 127.0.0.1"` и `--ignore-certificate-errors-spki-list=…` с SHA-256 публичного ключа локального leaf. Ключ проверяется командой `openssl x509 -in "$show/tls/fullchain.pem" -pubkey -noout | openssl pkey -pubin -outform DER | openssl dgst -sha256 -binary | openssl base64 -A`. Используйте отдельный `--user-data-dir`. Профиль резерва полностью работоспособен с выключенной внешней сетью.

Для пустой сессии откройте главную страницу в новом профиле. Для заполнения зайдите на `/demo-showcase.html`, нажмите **Подготовить витрину** и откройте выборку в том же профиле. Витрина сохраняет шесть машин через тот же Backend. Пользовательские записи в обычном импорте начинаются пустыми. [Сценарий показа](PRODUCT_DEMO.md)

### Отказ источника

В Showcase оставьте текущую вкладку и вставьте зарегистрированную demo-ссылку. При проблеме Redis карточки и запись остаются доступны. Наличие Redis проверяет `app.infra_health redis`, готовность authority — `app.infra_health egress`. При корпоративном DNS/VPN посмотрите в защищённом журнале `listing_import reason=source_dns_non_public_ip` или `source_dns_failure`. Проверку подготовьте синтетическим сценарием перед звонком. В работающем согласованном контуре наблюдайте код причины и условия допуска. При 429 уважайте указанный интервал. [Наблюдение и действия](production-monitoring.md)

### Остановка

Выполните `compose down` с тем же точным проектом и конфигурацией. Например, `docker compose -p drom-r1-demo --env-file "$demo/compose.env" -f deploy/compose.yaml down`. Именованные тома и частный каталог с сертификатом сохраняются. [Порядок резервирования и восстановления](production-backup-recovery.md)
