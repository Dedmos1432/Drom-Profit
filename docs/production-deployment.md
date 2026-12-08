# Drom Profit — запуск production-стека

Профиль запускает MVP 2.0 на Linux `amd64` из готовых образов. На D3 HTTP и HTTPS доступны только на loopback, Backend использует API 2.0.0 и синтетический источник. Публичный доступ и реальные сертификаты относятся к D7/D8. [Защита production-стека](production-security.md) · [Аудит и приоритеты](production-readiness-audit.md)

## Состав

| Файл | Назначение |
| --- | --- |
| [deploy/compose.yaml](../deploy/compose.yaml) | Сервисы из готовых образов, два loopback-порта, сети, healthchecks, настройка ролей, одноразовые миграции, секреты, тома и ротация журналов. |
| [deploy/Dockerfile.web](../deploy/Dockerfile.web) и [фильтр контекста](../deploy/Dockerfile.web.dockerignore) | Multi-stage сборка с `npm ci`. Финальный образ содержит Nginx и статические файлы. Контекст сборки исключает локальные `node_modules`, `dist`, `.env*` и `.npmrc`. |
| [deploy/nginx.conf](../deploy/nginx.conf) | Шаблон Nginx с TLS, защитными заголовками, ограничениями входа, статикой и reverse proxy для `/api`. Журналы классифицируются по группам маршрутов. |
| [backend/Dockerfile](../backend/Dockerfile) и [фиксированные зависимости](../backend/requirements-production.txt) | Существующий runtime и стадия `production`, которая включает необходимые JSON из `shared/`. Runtime приложения не монтирует исходники. |
| [Шаблон env](../deploy/.env.example) и [генератор секретов](../backend/prepare-compose.sh) | Имена образов, порт и закрытый каталог файлов с отдельными случайными секретами. |
| [backend/redis.conf](../backend/redis.conf) | Действующая конфигурация Redis, подключается как read-only config. |

Nginx обслуживает HTTP `127.0.0.1:8080` и HTTPS `127.0.0.1:8443` по умолчанию, видит Backend через внутреннюю сеть `app` и передаёт ему канонический HTTPS-origin. У Nginx есть отдельная сеть `edge` для публикации порта. У Backend нет внешней сети. Он подключён к трём внутренним сетям `app`, `database` и `cache`. Одноразовые `provision` и `migrate` видят только PostgreSQL. У Backend, PostgreSQL и Redis нет опубликованных портов. Данные хранятся в именованных томах `<project>_postgres_data` и `<project>_redis_data`.

Сборка Vite с `--mode deployment` фиксирует real API с относительными URL `/api/…`. В этом режиме `VITE_API_MODE` и `VITE_API_BASE_URL` не переопределяют провайдера и адрес. Mock API отсекается при сборке, `mockServiceWorker.js` удаляется из статики. Обычные команды разработки Web сохраняют прежние настройки. [Конфигурация Web](../web/src/shared/config/env.ts) · [Вход Web](../web/src/main.tsx)

## Сборка вне VPS

Команды выполняются из корня checkout на машине сборки. Нужен Docker Buildx. Контекст `release_shared` передаёт три файла из той же ревизии, что и Backend. Dockerfile Web фиксирует digest Node/Nginx, команда Backend фиксирует Python, `requirements-production.txt` и платформу. Для другой архитектуры потребуется собственная сборка и приёмка.

```sh
release="v2.0.0-$(git rev-parse --short=12 HEAD)"
web_image="drom-profit-web:$release"
backend_image="drom-profit-backend:$release"

docker buildx build --platform linux/amd64 --load -t "$web_image" \
  -f deploy/Dockerfile.web .

docker buildx build --platform linux/amd64 --load --target production \
  --build-context release_shared=./shared \
  --build-arg PYTHON_IMAGE=python:3.14.10-slim-bookworm@sha256:e60ad028afdcdd14772a3d46decf0eaf616720f9102aeb4397a2045ff6718c3d \
  --build-arg REQUIREMENTS_FILE=requirements-production.txt \
  -t "$backend_image" -f backend/Dockerfile backend

docker image inspect --format '{{.Id}} {{.Architecture}} {{.Size}}' "$web_image" "$backend_image"
docker image save --output "drom-profit-$release.tar" "$web_image" "$backend_image"
sha256sum "drom-profit-$release.tar" > "drom-profit-$release.tar.sha256"
```

Перенесите архив, его checksum, `deploy/compose.yaml`, `deploy/.env.example`, `backend/redis.conf` и генератор секретов, сохранив пути файлов. На целевом хосте проверьте `sha256sum -c drom-profit-<release>.tar.sha256`, выполните `docker image load -i drom-profit-<release>.tar`, сравните ID образов и укажите соответствующие теги в env. Приложение и Nginx имеют `pull_policy: never`. PostgreSQL и Redis берутся по digest из Compose, их можно заранее загрузить из Docker Hub. Серверу не нужны Node.js, сборка Python-зависимостей или registry для собственных образов.

Храните ранее принятый архив вне VPS. Перед обновлением места должно хватать на архив и слои текущего и предыдущего релизов, временные файлы загрузки, тома, WAL/AOF и ротацию журналов. Порог D1 для предупреждения — менее 25% свободного места. Пиковое потребление диска на целевой платформе проверяется на D6/D7. [Бюджет диска](production-readiness-audit.md#хранение-обновление-и-восстановление)

## Закрытый запуск и секреты

На Linux подготовьте частный каталог вне репозитория. Используйте отдельное имя проекта для каждого контура и свободный локальный порт. Команда `prepare-compose.sh prod` создаёт новый каталог, генерирует случайные данные и не перезаписывает существующий каталог. Для перезапуска используйте прежние секреты, имя проекта и тома.

```sh
deploy_home="$HOME/.config/drom-profit/prod"
install -d -m 700 "$deploy_home"
test ! -e "$deploy_home/compose.env" &&
  sh backend/prepare-compose.sh prod "$deploy_home/secrets" &&
  install -m 600 deploy/.env.example "$deploy_home/compose.env"
```

В `compose.env` задайте следующие значения.

| Переменная | Значение |
| --- | --- |
| `DROM_PROD_WEB_IMAGE`, `DROM_PROD_BACKEND_IMAGE` | Два тега одной сборки, уже загруженные в Docker. |
| `DROM_PROD_SECRETS_DIR` | Абсолютный путь к `postgres.password`, `postgres.migration.password`, `postgres.runtime.password`, `postgres.backup.password`, `postgres.observer.password`, `redis.observer.password`, `redis.acl` и `redis.url`. Compose монтирует файлы read-only. PostgreSQL использует `POSTGRES_PASSWORD_FILE`, Backend и Alembic — разные `DROM_DATABASE_PASSWORD_FILE`, Redis client — `DROM_REDIS_URL_FILE`. Пустой пароль PostgreSQL и отсутствующие обязательные файлы блокируют соответствующий сервис. |
| `DROM_PROD_HTTP_PORT`, `DROM_PROD_HTTPS_PORT` | По умолчанию `8080` и `8443`. Публикация остаётся на `127.0.0.1`. |
| `DROM_PROD_TLS_DIR` | Закрытый внешний каталог с `fullchain.pem` и `privkey.pem` для `drom-profit.ru`. Контейнер Nginx читает read-only mount `/etc/drom-tls`. |
| `DROM_PROD_CSP_MODE`, `DROM_PROD_RATE_DRY_RUN`, `DROM_PROD_HSTS` | По умолчанию `enforce`, `off`, `off`. Report-Only/dry-run используются при закрытой проверке. HSTS включается после публичной проверки TLS и продления. |
| `DROM_DB_POOL_SIZE`, `DROM_DB_MAX_OVERFLOW` | Production по умолчанию 3 и 1. Время ожидания пула и соединения 5 с, pre-ping включён. |
| `DROM_PROD_PG_*` | Параметры PostgreSQL заданы в `compose.yaml`. Используйте проверенные значения D4 из `.env.example`. |
| `DROM_LISTINGS_PHOTO_HOSTS` | Пустое значение на D2. Параметр передаётся для будущей согласованной конфигурации. Допустимые точные фотохосты — `s12.auto.drom.ru`, `s31.auto.drom.ru`, `s.auto.drom.ru`; последний остаётся резервом `og:image`. |

Профиль по умолчанию использует `DROM_PROD_IMPORT_MODE=demo`. Значение `showcase` включает смешанную маршрутизацию, `live` обслуживает только разрешённые объявления Дрома. Подготовка authority выполняется отдельной процедурой. Закрытый Demo запускается командой `up -d --wait nginx` с PostgreSQL и без Redis. [Настройка режимов](DEMO_SHOWCASE.md) ACL, AOF, `appendfsync always`, `noeviction` и TTL кеша 1800 секунд переиспользуются. Сохранённые данные доступны при отказе Redis. [Эксплуатация Redis](redis-operations.md)

## Запуск, проверка и остановка

Один оператор выполняет запуск релиза под локальной блокировкой. Используйте один экземпляр `provision` и `migrate` данного проекта. PostgreSQL подтверждает готовность запросом `SELECT 1`. `provision` настраивает роли, `migrate` под своей ролью применяет Alembic head и открывает запуск Backend. Backend-проба использует приватный `/healthz` на loopback контейнера. Состояние readiness сверяет единственную ревизию Alembic через runtime-пул. Отдельная Redis-проба не влияет на доступность карточек. Nginx запускается после Backend и проверяет отдачу статики отдельно.

```sh
project=drom-production-local
compose() {
  docker compose --env-file "$deploy_home/compose.env" -p "$project" \
    -f deploy/compose.yaml "$@"
}

compose config --quiet
(
  flock -n 9 || exit 1
  compose up -d --no-build --wait --wait-timeout 120
) 9>"$deploy_home/release.lock"

compose ps -a
compose exec -T backend python -m alembic current
compose exec -T backend python -m app.infra_health backend
compose exec -T backend python -m app.infra_health redis
compose exec -T nginx nginx -t
curl --cacert "$test_ca/root.pem" --resolve drom-profit.ru:8443:127.0.0.1 \
  -fsS https://drom-profit.ru:8443/ -o /dev/null
compose logs --tail 50 provision migrate backend nginx
```

Статус после запуска — `0005_negotiation_v2 (head)`, `provision Exited (0)` и `migrate Exited (0)`. `/docs`, `/redoc`, `/openapi.json` и MSW недоступны на Nginx. Запросы к `/api/` сохраняют статус, тело и семантику заголовков Backend. Ответы API получают `Cache-Control: no-store`. `index.html` перепроверяется при загрузке, хешированные файлы `/assets/` кешируются как immutable. Access log пишет request ID, метод, класс маршрута, статус и длительность без URI/query, тела и авторизационных заголовков. Uvicorn access log отключён.

Для локальной проверки откройте Web и добавьте синтетическую ссылку `https://auto.drom.ru/demo/990000001.html` как текст поля импорта. Обновите страницу и убедитесь, что автомобиль остался в той же сессии. Для второго пользователя откройте отдельный профиль браузера. Адрес из примера обрабатывается локальным провайдером.

`compose stop` штатно завершает работающие процессы. `compose down` удаляет контейнеры и сети проекта, сохраняя тома. Перед обновлением проверьте наличие прежних секретов, совместимость схемы и наличие проверенной копии. Для D2 `migrate` работает с новой изолированной базой. На долговременных контурах решение об изменении схемы принимает оператор до запуска релиза. [Миграции и границы отката](data-model.md#миграционный-план)

У долгоживущих сервисов `unless-stopped`, одноразовые `provision` и `migrate` имеют `restart: "no"`. Перезапуск Docker не выполняет граф первоначального запуска Compose. Обычный reboot рассчитывает на готовую схему, восстановление соединений и повторный поиск Backend через Docker DNS. Хостовая настройка запуска Docker, автоматическое открытие готового HTTPS и проверка физического reboot относятся к D7. [Compose startup order](https://docs.docker.com/compose/how-tos/startup-order/)

## Технический мониторинг

Для обновления действующего D3 используйте `prod-monitor` с сохранением того же комплекта файловых секретов и томов. Для новых установок `prod` включает оба observer-секрета. Запускайте хостовый сборщик по инструкции, чтобы отслеживать память, дисковую нагрузку и работоспособность сервисов. [Диагностика, обновление D3 и действия оператора](production-monitoring.md)

### Включение продуктовой аналитики

Кандидат R4 ожидает Alembic head `0006_product_analytics` и публикует OpenAPI 2.1.0. Сначала выполните штатное резервирование и миграцию. Для согласованного пилота добавьте `DROM_ANALYTICS_ENABLED=yes` в env выбранного Compose-проекта и пересоздайте Backend. Значение `no` отключает запись и прекращает отправку с Web после получения флага. Операторские команды, права, срок хранения и порядок маркировки описаны отдельно. [Аналитика R4](product-analytics.md)

## Копия перед выпуском и возврат версии

Используйте `backup.py` и общую `release.lock`. Перед изменением схемы дождитесь подтверждённой внешней копии и сохраните обе пары готовых образов. Проверяйте head и immutable image ID до отката приложения. При несовместимой схеме восстановите проверенную копию в отдельный пустой проект и проведите HTTPS smoke перед ручным переключением. [Операции D5](production-backup-recovery.md)

Перед выпуском под Docker Engine 29 убедитесь, что оба готовых образа Nginx настроены на `/etc/drom-tls`. Образ, который читает `/run/drom-tls`, требует подготовки новым шаблоном при сохранении его статической Web-сборки. В Linux D6 этот путь перекрывался tmpfs. Проверяйте digest текущего и возвратного образов, `nginx -t` и HTTPS после каждого переключения. [Репетиция D6](production-load-acceptance-d6.md#резервирование-и-восстановление)

## Дальнейшие этапы

- **D3.** Закрытая конфигурация HTTPS, Host, доверенный прокси, CSP, стартовые входящие лимиты, роли PostgreSQL и правила ротации. [Политика и протокол D3](production-security.md)
- **D4.** Пул 3+1, облегчённая readiness, настройки PostgreSQL и технический мониторинг. [Сравнительные замеры D4](production-resources-d4.md)
- **D5.** Потоковая зашифрованная копия, доставка, restore, контроль нехватки диска и процедура Redis authority и отката. [Приёмка D5](production-backup-recovery.md#закрытая-приёмка-и-ресурсы)
- **D6.** Нагрузочная приёмка полной Linux VM, пересечение резервирования с нагрузкой и выбор тарифа. [Протокол D6](production-load-acceptance-d6.md)
- **D7.** VPS, firewall, DNS, выпуск и обновление сертификатов, рестарт хоста и согласование условий live для его IP.
- **D8.** Публичная приёмка и развёртывание утверждённого релиза после закрытия блокеров.

## Результаты локальной приёмки D2

Проект `drom-d2-20261206-fc12536`, порт `127.0.0.1:18082`, собственные тома PostgreSQL и Redis. Docker Desktop исчерпал автоматический пул подсетей. Для приёмки четыре проверенные непересекающиеся подсети заданы локальным Compose override. Общий Docker daemon и соседние стенды не перезапускались.

| Проверка | Результат |
| --- | --- |
| Сборки Linux amd64 | Web собрался с Node 24.23.0, `npm ci`, TypeScript и Vite 7.3.8. `nginx -t` прошёл, версия 1.28.3. Runtime Web не содержит Node, npm, TypeScript или MSW. Статика — 24 файла, 3 356 699 байт. JS 624,04 kB / 187,31 kB gzip, CSS 54,23 / 10,50 kB gzip. Vite предупредил о чанке >500 kB. Backend собрался с Python 3.14.10 и закреплёнными версиями, `pip check` прошёл. Runtime FastAPI сгенерировал 35 операций OpenAPI 2.0.0. |
| Запуск и секреты | Все четыре долгоживущих сервиса healthy, migrate завершился с кодом 0. На пустой базе достигнут `0005_negotiation_v2`. Повторный запуск на тех же томах сохранил head и пользовательское состояние. На Backend проверены отклонение отсутствующего/пустого файла пароля и чтение пароля со спецсимволами. |
| Web и граница API | Chrome в чистом профиле загрузил SPA, создал сессию, импортировал Camry и сохранил её после reload. Все запросы были локальными, активных Service Worker не было. Проверены gzip, кеш статики, revalidation HTML, отсутствие docs/MSW, JSON-ошибки API и redirect с корректным origin. Только порт Nginx опубликован. У Backend нет IPv4-маршрута по умолчанию. |
| Операции и заголовки | Две сессии изолированы. Чужие чтение и запись вернули 404. Через Nginx прошли Bearer, `Idempotency-Key`, `X-Car-Revision` и `X-Confirmation-Token`. Пятый проверяемый заголовок, `Retry-After`, пришёл с синтетическим 429 от отдельного временного upstream во внутренней сети. Access log не содержал синтетических маркеров query/заголовков или Bearer. |
| Экономика | Для цены объявления 2 300 000 ₽, согласованной цены 2 200 000 ₽, расхода 30 000 ₽ и преимущества 10 000 ₽ API вернул стоимость приобретения 2 230 000 ₽ и скорректированную стоимость 2 220 000 ₽. Replay с тем же ключом и stale revision отработали по контракту. |
| Отказы и восстановление | При остановке Redis сохранённые данные читались и синтетический импорт работал. После рестарта Redis абсолютная граница тестового cooldown сохранилась из AOF. При отказе PostgreSQL API вернул безопасный 500 и восстановился. При старте Backend до PostgreSQL зафиксирован один автоматический перезапуск Backend. Когда PostgreSQL поднялся, Backend стал healthy. Завершившийся migrate при этом не запускался. После `down` и `up --no-build` запись и тестовый cooldown сохранились. |
| Регрессии Web | Линт успешен. Первый прогон в Docker Desktop уложил 81 из 96 тестов в штатный лимит, 15 тестов в `comparison-flow` завершились ошибкой. Повтор с `--maxWorkers=1 --testTimeout=20000` дал 96/96. Конфигурация тестов в репозитории сохранена. |

| Образ | `docker image ls`, MB | Размер inspect, MB |
| --- | ---: | ---: |
| Nginx/Web | 98,9 | 28,85 |
| Backend | 276 | 65,63 |
| PostgreSQL | 625 | 156,04 |
| Redis | 175 | 45,05 |

Сумма размеров по `docker image ls` — около 1,18 ГБ без томов и кеша сборки. `docker save` двух прикладных образов дал архив 94 522 880 байт. `docker load` вернул оба исходных ID. Числа отражают представление образов в текущем Docker Desktop. Слои могут использоваться совместно.

| `docker stats --no-stream` после функционального прогона | RAM, МиБ | CPU, % одного логического ядра |
| --- | ---: | ---: |
| Nginx/Web | 2,8 | 0,00 |
| Backend | 86,2 | 9,27 |
| PostgreSQL | 24,1 | 0,04 |
| Redis | 3,6 | 0,45 |

В этой точечной выборке PostgreSQL занял на томе 47 912 КиБ, Redis — 20 КиБ. Хост Docker Desktop предоставлял 7,47 ГиБ. Статистика не включает ОС, Docker daemon, нагрузочные пики и диск будущего VPS. Условия достаточности 1 ГБ проверяются на D6. Реальных запросов к Дрому и публичной публикации не было.
