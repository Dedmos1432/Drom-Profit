# Воспроизведение R3

Модели находятся в `rules.smt2`, `economy.smt2`, `linked.smt2`, `contracts.smt2` и `showcase.smt2`. `check_models.py` загружает их через Python API Z3 и добавляет именованные предпосылки. Режимы запросов и правила с источниками описаны в [таблице трассировки](traceability.md). Версия пакета Z3 закреплена для проверок R3 отдельно от приложения.

## Z3 и тесты инструментов

Из корня репозитория в Windows PowerShell:

```powershell
python -m pip install --target backend/.local/r3-tools z3-solver==4.16.0.0 radon==6.0.1
$env:PYTHONPATH = (Resolve-Path backend/.local/r3-tools).Path
python -B tools/formal-verification/check_models.py --output backend/.local/r3-z3.json
python -B tools/formal-verification/test_tools.py
```

В Linux из корня репозитория:

```bash
python3 -m pip install --target backend/.local/r3-tools z3-solver==4.16.0.0 radon==6.0.1
export PYTHONPATH="$PWD/backend/.local/r3-tools"
python3 -B tools/formal-verification/check_models.py --output backend/.local/r3-z3.json
python3 -B tools/formal-verification/test_tools.py
```

## Изолированный Backend

Из `backend/` выполните `bash ./prepare-compose.sh test .local/r3-tests`. В Windows запускайте Git Bash: он создаёт пути вида `/c/Users/…`. Если Compose запускается из PowerShell, приведите эти пути в локальном `.local/r3-tests/compose.env` к виду `C:/Users/…`. Значения учётных данных выводить не требуется.

Создайте внутренние тестовые сети с обычными автоматическими адресами через файл `.local/r3-tests-networks.yaml`:

```yaml
networks:
  test-database:
    internal: true
  test-redis:
    internal: true
```

При исчерпании пулов Docker назначьте две свободные локальные подсети через `ipam.config` в этом файле. Во время R3 использовались `10.230.118.0/28` и `10.230.118.16/28`.

```bash
docker compose --env-file .local/r3-tests/compose.env -p drom-r3-tests -f compose.yaml -f .local/r3-tests-networks.yaml --profile test up -d --wait postgres-test redis-test
docker compose --env-file .local/r3-tests/compose.env -p drom-r3-tests -f compose.yaml -f .local/r3-tests-networks.yaml --profile test build tests
docker network inspect drom-r3-tests_test-database drom-r3-tests_test-redis --format '{{.Name}} internal={{.Internal}}'
```

Для покрытия и воспроизведения контрпримеров скопируйте `backend/tests/` в `backend/.local/r3-tests/with-witnesses/`, затем положите `witnesses.py` туда под именем `r3_witnesses.py`. Монтируйте этот каталог в контейнер как `/srv/backend/tests:ro`. Команда внутри тестового контейнера:

```bash
python -m pytest -q -p no:cacheprovider --tb=short tests/r3_witnesses.py tests/test_contract.py tests/test_core_domain.py tests/test_core_demo_domain_http.py tests/test_core_http.py tests/test_core_import_transactions.py tests/test_import_modes.py tests/test_negotiation_v2.py tests/test_money_contract.py tests/test_redis_egress.py -rs
```

Для покрытия установите колесо coverage.py 7.13.4 для целевого Linux/Python 3.14 в временный каталог контейнера с `pip --no-index --target` из bind mount. Добавьте этот каталог в `PYTHONPATH` и замените `python -m pytest` на `python -m coverage run --branch --source app -m pytest`. Для воспроизведения остановки, паузы и AOF используйте [фазы Backend README](../../backend/README.md#тесты) с проектом `drom-r3-tests`.

## Мутации

Из корня сохраните чистую Web-копию под `deploy/.local/r3/source` с файлами `web`, `shared` и `assets`. Можно извлечь `git archive HEAD web shared assets` в этот каталог. Установите зависимости в копии командой `npm ci` (в Windows `npm.cmd ci`). Штатный набор запускается там же командой `npm test`.

Выполните из корня:

```text
python -B tools/formal-verification/mutations.py backend
python -B tools/formal-verification/mutations.py web
```

Новые диагностические тесты можно запустить вместе с ранее выжившими заменами:

```text
python -B tools/formal-verification/mutations.py backend --only B07 B09 --witnesses
python -B tools/formal-verification/mutations.py web --only W02 W04 W10 --witnesses
```

Для отдельного чистого Web-прогона скопируйте `web-witnesses.ts` в `src/r3-witnesses.test.ts` временной Web-копии, вызовите `npm test -- src/r3-witnesses.test.ts` и удалите временный файл перед штатным прогоном.

На Linux при необходимости используйте `python3`. Отобрать отдельные случаи можно флагом `--only B07 B09` либо `--only W02 W04`. Сначала инструмент проверяет исходный целевой набор. Все замены выполняются по одной в временной копии. Каждый файл восстанавливается после прогона, контейнер тестов удаляется. Результаты и логи записываются под `backend/.local/r3-tests/mutation-*`. Класс `killed` требует имени упавшего теста, сбои запуска и компиляции учитываются отдельно. Набор состоит из вручную подобранных замен.

Выполните `docker compose --env-file .local/r3-tests/compose.env -p drom-r3-tests -f compose.yaml -f .local/r3-tests-networks.yaml --profile test down` из `backend/`, когда все прогоны завершены.

## Статический анализ

```text
python -B -m radon cc -s -n B backend/app/domain.py backend/app/store.py backend/app/services/import_modes.py backend/app/services/listings/urls.py backend/app/services/egress.py
npx --yes --package=jscpd@4.0.5 jscpd backend/app web/src android/app/src/main/java/ru/dedmos/dromprofit/data/next android/app/src/main/java/ru/dedmos/dromprofit/presentation/screens/next --format python,typescript,tsx,kotlin --ignore "**/schema.ts,**/*.test.ts,**/*.test.tsx,**/*.d.ts,**/__pycache__/**,**/static/**" --min-lines 6 --min-tokens 65 --reporters console,json --output backend/.local/r3-tests/clones
```

Числа, проверенные контрпримеры и решения для согласования приведены в [историческом отчёте R3](../../docs/formal-verification-r3.md).

## Повторная проверка R3-Fix

```text
python -B tools/formal-verification/check_models.py --fix --output backend/.local/r3-fix-tests/z3.json
python -B tools/formal-verification/test_tools.py
python -B tools/formal-verification/mutations.py backend --fix
python -B tools/formal-verification/mutations.py web --fix
```

Команды R3-Fix используют тестовый проект `drom-r3-fix-tests`, настройки `backend/.local/r3-fix-tests/compose.env` и сетевой override `backend/.local/r3-fix-tests-networks.yaml`. Для Web извлеките `git archive HEAD web shared assets` в `deploy/.local/r3-fix/source` и выполните `npm ci` в `source/web`. Мутации запускают штатные файлы регрессии. Результаты пишутся в отдельные локальные каталоги R3-Fix.

Для браузерной приёмки подготовьте [изолированный Showcase](../../docs/DEMO_SHOWCASE.md) в `deploy/.local/r3-fix/showcase` с отдельными образами, тестовыми томами и loopback-портами 28448/28449. Запустите Vite с `VITE_API_MODE=mock`, `VITE_MOCK_SCENARIO=empty` и флагами `--host 127.0.0.1 --port 28590 --strictPort`. Выполните из корня:

```text
npm install --prefix deploy/.local/r3-fix/browser --no-save playwright-core@1.58.2
node tools/formal-verification/browser-r3-fix.mjs
```

В Windows вместо `npm` используйте `npm.cmd`. Переменная `R3_CHROME` указывает путь к Chromium, если он отличается от стандартного Windows Chrome. Скрипт использует локальный сертификат из подготовленного каталога, закрепляет его публичный ключ в отдельном браузерном процессе и проверяет оба провайдера. [Отчёт R3-Fix](../../docs/formal-verification-fixes-r3.md)
