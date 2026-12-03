# Изолированный стенд Listing Import в Windows

Команды выполняются из корня worktree Listing Import. Используется Docker Desktop с Compose 2.33.1+ и Git Bash из Git for Windows. Стенд готовится в режиме demo и использует отдельные volumes и секреты. Существующий W7 demo на портах 8000 и 5173 остаётся доступен.

## Подготовка и запуск

Проверьте, что порты 8001 и 5174 свободны, а имя проекта `drom-listing-import-live` принадлежит только этому стенду. При конфликте выберите другие loopback-порты и укажите соответствующий origin.

```powershell
Get-NetTCPConnection -LocalPort 8001,5174 -State Listen -ErrorAction SilentlyContinue
$bash = 'C:/Program Files/Git/bin/bash.exe'
New-Item -ItemType Directory -Force -Path 'backend/.local' | Out-Null
& $bash -c 'cd backend && sh prepare-compose.sh dev .local/listing-import-live'
if ($LASTEXITCODE -ne 0) { throw 'Compose secrets not prepared' }
$standDir = (Resolve-Path 'backend/.local/listing-import-live').Path.Replace('\','/')
$envFile = Join-Path $standDir 'compose.env'
$msysPath = '/' + $standDir.Substring(0,1).ToLowerInvariant() + $standDir.Substring(2) + '/'
$lines = (Get-Content -LiteralPath $envFile).Replace($msysPath, "$standDir/")
$generation = [Guid]::NewGuid().ToString('N')
$lines += @(
  'DROM_REDIS_NAMESPACE=listing-import-live'
  'DROM_LISTING_EGRESS_SCOPE=listing-import-live'
  "DROM_LISTING_EGRESS_GENERATION=$generation"
  'DROM_LISTING_SMOKE_PORT=8001'
  'DROM_CORS_ORIGINS=http://127.0.0.1:5174'
  'DROM_LISTINGS_MAX_REDIRECTS=0'
)
Set-Content -LiteralPath $envFile -Value $lines -Encoding ascii
```

Подготовка секретов выполняется один раз. При повторном запуске используйте тот же `compose.env` и generation. В новом сеансе PowerShell укажите `$envFile = (Resolve-Path 'backend/.local/listing-import-live/compose.env').Path`.

```powershell
$liveArgs = @('-f','backend/compose.yaml','-f','backend/compose.live.yaml',
  '--env-file',$envFile,'-p','drom-listing-import-live')
function LiveStack { docker compose @liveArgs @args }
LiveStack config --quiet
LiveStack build backend
LiveStack up -d --wait --wait-timeout 60 postgres redis backend api-loopback
LiveStack exec -T backend python -m alembic current
LiveStack exec -T backend python -m app.infra_health backend
LiveStack exec -T backend python -m app.infra_health redis
```

Из корня worktree в другом окне PowerShell запустите Web. При необходимости один раз установите зависимости через `npm.cmd --prefix web ci`. Реальный режим Web обращается к FastAPI и не запускает MSW.

```powershell
$env:VITE_API_MODE = 'real'
$env:VITE_API_BASE_URL = 'http://127.0.0.1:8001'
npm.cmd --prefix web run dev -- --host 127.0.0.1 --port 5174 --strictPort
```

В demo для проверки импорта используйте синтетическую ссылку `https://auto.drom.ru/demo/990000001.html`. Внешнего HTTP при таком импорте нет. PostgreSQL и Redis доступны внутри своих сетей Compose, API опубликован только на loopback.

## Явная инициализация Redis authority

Выполняйте один раз на заведомо новом выделенном томе после первого запуска в demo. Команда устанавливает запись через `SET NX`, проверяет отсутствие slot и не перезаписывает существующий state. Redis использует штатный ACL, отдельный secret, `appendfsync always`, `aof-load-truncated no` и `noeviction`.

```powershell
@'
import json
from app.redis_connection import RedisSettings
from app.services.egress import EgressCoordinator, Policy
from app.services.listing_cache import ListingCache

settings, policy = RedisSettings.from_env(), Policy.from_env()
if settings.namespace != 'listing-import-live' or policy.scope != 'listing-import-live':
    raise SystemExit('Unexpected scope or namespace')
with settings.connect() as client:
    gate = EgressCoordinator(ListingCache(client, settings), policy)
    if client.get(gate.keys[1]) is not None:
        raise SystemExit('HTTP slot already exists')
    state = {'generation': policy.generation, 'policy': policy.signature,
             'status': 'ready', 'next_start': 0, 'cooldown_until': 0}
    if not client.set(gate.keys[0], json.dumps(state), nx=True):
        raise SystemExit('Authority already exists')
    if client.pttl(gate.keys[0]) != -1 or not gate.ready():
        raise SystemExit('Authority is not ready')
'@ | docker compose @liveArgs exec -T backend python -B -
```

Проверьте `LiveStack exec -T backend python -m app.infra_health egress` до и после рестарта **только** Redis этого нового стенда. Во время P5 сохраняйте тот же scope, generation, policy и том. При потере состояния, неоднозначной generation или неизвестном исходе pending держите внешний импорт выключенным до сверки с владельцем Core. При известном cooldown дождитесь его окончания. Используйте `stop` для штатной остановки с сохранением томов.

## G3 и P5

- Подтвердите явный допуск, точный хост объявления, redirect-хосты и политику хранения текста и URL фото. В локальных материалах наблюдались `auto.drom.ru` и `s12.auto.drom.ru`.
- Убедитесь, что Backend, PostgreSQL и Redis работают в этом проекте, а persisted state готов в правильной generation. Для начала smoke убедитесь, что нет активного cooldown или pending. Штатные тесты используют синтетический HTTP и проверяют отдельный Redis permit для каждого hop.
- Получите от Team Lead конкретные URL и общий предел внешних HTTP hops. Для первого прогона оставьте `DROM_LISTINGS_MAX_REDIRECTS=0` и пустой redirect-allowlist. Тогда каждый первичный cache miss может отправить максимум один GET. Запускайте только одну контролируемую сессию последовательно, не повторяйте ошибки и не допускайте параллельных первичных импортов. Число первичных импортов не должно превышать подтверждённый бюджет. Проверки replay, дедупликации и cache hit выполняйте на уже принятом снимке.
- После выполнения условий замените в **локальном** `compose.env` `DROM_LISTINGS_SOURCE=demo` на `DROM_LISTINGS_SOURCE=drom` и добавьте `DROM_LISTINGS_ACCESS_APPROVED=yes`, `DROM_LISTINGS_HOSTS` и согласованные настройки текста и фото. Для текста используется `DROM_LISTINGS_DESCRIPTION_ALLOWED=yes`, для фото — `DROM_LISTINGS_PHOTO_HOSTS`. Пересоздайте Backend командой `LiveStack up -d --wait backend api-loopback` и проверьте readiness. Ссылки вводятся через существующий Web.
- Остановитесь при 403, CAPTCHA, 429, неизвестном redirect, несовпадении ID, отказе Redis, неопределённом pending или исчерпании бюджета. CDN-обращения браузера учитываются отдельно от HTTP hops Parser. Для отключения верните `DROM_LISTINGS_SOURCE=demo`, снимите допуск и пересоздайте Backend. При неопределённом состоянии сначала остановите его командой `LiveStack stop backend`.

Для публичного импорта используется `POST /api/cars/import`. Маршрут, формат `CarDetail` и OpenAPI 1.0.0 общие для demo и live.
