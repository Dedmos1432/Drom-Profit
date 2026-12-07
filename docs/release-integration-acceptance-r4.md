# Drom Profit · Общая интеграционная приёмка R4

## Источники и история

| Источник | Ветка | Проверенный SHA |
| --- | --- | --- |
| Main на GitHub | `origin/main` | `6d1b68747bfdaba4164609b2d0248019fe21b209` |
| D1–D6 | `feature/deployment` | `a73835b46ecc220bbbea3594547393227b6ed880`, входит в R1 |
| R1 | `origin/feature/review-fixes` | `575d4f203efe96d44cbd9a0daf56ffa8f59b4110` |
| R3-Fix | `origin/feature/formal-verification` | `22182126169b00c3da35146241595dcb2f5d4515` |
| R4-Analytics | `origin/feature/product-analytics` | `91f6d0cbe1f16ba3273705fb3360bbd36a3094e1`, функциональная база `3fe201bf4fa746571109b00e2bb86196043a02be` |
| Android R2 | `origin/codex/android-r2-r1` | `df691c9a228401319ebb41994a3b63f43266c755`, функциональная база `250b89b5976a40fd84b1c6d718c80deec86964a6` |
| D7.1–D7.3 | feature/d7-vps-preparation | ff189aa175a49785daa1931f9ea16f5286c4821c |

`git fetch origin`, `git ls-remote` и `git merge-base` подтвердили эти ссылки и происхождение. R1 — общий предок Android R2 и R4-Analytics. R3-Fix входит в R4-Analytics. D7.1–D7.3 лежат в отдельной линии от R4-Analytics. Второй merge добавил три отчёта D7 и два операторских скрипта. Вызовов к VPS для этой интеграции не было.

Граф проверенного кода

```text
D1–D6 — R1 — R3-Fix — R4 Analytics — 91f6d0c — d9d70d5 — a23fb31 — 3fff7e0 — 360e6ab — 19e2f23
         \                                     /
          828df28 — 250b89b — a68891b ---------/
                                 \
                                  df691c9 (настройки IDE)
```

Ветка `feature/release-integration` создана в отдельном worktree от `91f6d0c`. Коммит merge `d9d70d5725e64e1064f6c577d259330111c76ffb` сохраняет два функциональных Android-коммита и отчёт `a68891b`. В `docs/technical-review-remediation.md` обе стороны объединились автоматически, сведения Android R2, R3-Fix и аналитики сохранены. Из опубликованных Android-коммитов только `df691c9` исключён. Он добавлял `AndroidProjectSystem.xml`, `deploymentTargetSelector.xml` и `runConfigurations.xml` в `android/.idea`. Проверка 44 новых Git-объектов Android выявила эти IDE-файлы и совпадения в синтетических тестах. Приватных ключей, реальных токенов, секретов, APK и пользовательских данных в интегрированном диапазоне не обнаружено.

Проверенное приложение и instrumented-тесты до переноса эксплуатационной части — `19e2f23b270913fe50103da137d37ce092b220fd`. Коммит интегрированного кандидата с D7 — 62466e1b9c9b884405a47ac628381dab6535c418. Дополнительный коммит ветки публикует только документы. Backend, Web, OpenAPI и Alembic соответствуют `91f6d0c`. [R2](android-integration-acceptance-r2.md) · [R3](formal-verification-r3.md) · [R3-Fix](formal-verification-fixes-r3.md) · [R4-Analytics](product-analytics.md) · [Техническое ревью](technical-review-remediation.md)

## Контракт и изменения Android

Сравнение разобранных YAML показало, что 35 из 35 прежних операций и все прежние схемы совпадают. OpenAPI 2.1.0 добавляет только `POST /api/analytics/events`. Генератор теперь понимает одиночное целое значение версии и ограничения размера массива, сохраняет обязательные поля, Kotlin Long, BigDecimal, nullable, Retrofit и строгий Gson. Матрица содержит 36 маршрутов. `generate_api.py --check` прошёл, SHA проверен Android JVM-тестом. Новый маршрутизируемый DTO аналитики существует отдельно от команд изменения карточек и обрабатывает пустой ответ 204.

`X-Client-Platform: android` добавляется аннотациями Retrofit только в запросы типизированного Comparison API. Клиентские события и фоновый трафик аналитики не включены. Поэтому у Android доступны серверные создания сессии, попытки с наблюдаемым исходом, импорты и сохранения. Открытия приложения и функций, длительность по клиентским событиям и производные воронки, которым нужен `app_opened`, остаются недоступными.

I14 проверяет «Залог» и «Такси». I16 передаёт отдельные строки `legal.comment` и `usage.comment` с названием «Комментарий к проверке». Android берёт элементы из серверного плана, не отображает содержащийся в карточке текст комментария и не решает самостоятельно, нужно ли подтверждение. JVM декодировал и проверил строки всех 59 общих векторов, включая null и 0 ₽. Серверный набор из 59 векторов прошёл в общем pytest. HTTP-проба кандидата для обоих разделов прошла замену комментария, сохранность при неподтверждённом запросе, подтверждение новым ключом, повтор с тем же ключом и защиту устаревшей revision. [OpenAPI](../shared/openapi.yaml) · [Матрица Android](../android/docs/api-operations-r2.md) · [Общие векторы](../shared/fixtures/confirmation-plan-vectors.json)

## Изолированный Showcase и серверные результаты

Контур `drom-release-r4`, HTTPS `https://drom-profit.ru:30449` на `127.0.0.1`, отдельные образы `drom-release-r4-backend:local` и `drom-release-r4-web:local`, PostgreSQL, Redis, сертификаты и тома. Приложение работало во внутренних сетях. Синтетический транспорт взят из R2, с отдельным Redis namespace `release-integration-r4` и локальной synthetic authority. Использованы `deploy/compose.yaml`, `deploy/prepare-demo.sh`, локальный network override и копия `android/tools/acceptance/compose.r2.yaml` с адресом его Nginx. На стенде подтверждён head `0006_product_analytics`.

- После сборки production Backend и Web прошёл закрытый браузерный сценарий R4. В двух профилях получены три попытки, два добавленных автомобиля, семь сохранений, повтор пакета, отмена и revision conflict. При выключенной аналитике Web отправил ноль аналитических запросов.
- TLS-пробы с платформами Android и Web подтвердили независимые сессии, отсутствие доступа к чужой карточке, одинаковую экономику при одинаковых данных и смешанный импорт demo плюс synthetic Live. Повтор с исходным ключом не создаёт дубликат.
- HTTP-пробы подтвердили восемь ответов ошибок, включая 429 источника и Nginx с положительным Retry-After.
- Включённый сбор регистрировал события по `android` и `web`. Ошибка аналитического INSERT не помешала созданию сессии, импорту или торгу. При остановке Redis demo и запись продолжились, synthetic Live вернул 503 `source_unavailable`. После выключения аналитики число записанных событий не выросло, команда и повтор сохранили поведение.
- Создан новый шифрованный D5-архив на 58 734 байта. Восстановление в `drom-release-r4-restore` подтвердило head `0006_product_analytics`. CSV по участникам и агрегированная CSV совпали побайтно с источником. Чужие контейнеры, базы, тома и сертификаты в проверках не использовались.

| Проверка | Выполнено на R4 |
| --- | --- |
| Полный Backend, `python -m pytest -q -p no:cacheprovider -rs` | 784 прошли, 4 профильных Redis-сценария пропущены в стандартном запуске |
| Redis | AOF seed, проверка до и после рестарта, timeout и две проверки с остановкой Redis прошли отдельным профилем |
| OpenAPI и Alembic | Проверены в pytest, фактический production head подтверждён |
| Полный Web, повторы Windows/Linux | В последнем изолированном Windows-прогоне — 162 прошли, шесть превысили тайм-аут в comparison-flow. Браузерная production-приёмка прошла. |
| Web typecheck и lint | Оба прошли |
| Production Backend и Web | Собраны штатными Dockerfile, прежние предупреждения Vite о чанке и комментариях зависимости |
| Android JVM / lint | 53 прошли, Android lint 0 ошибок, 40 предупреждений, 1 подсказка |
| Android сборки | `assembleDebug`, `assembleDebugAndroidTest`, `assembleRelease` и закрытый интеграционный debug прошли на JDK 21, SDK 37.0 и Build Tools 36.0.0 |

## APK и TLS

Артефакты лежат в игнорируемом `deploy/.local/r4i/apk/` этого worktree.

| APK | Назначение | SHA-256 |
| --- | --- | --- |
| `app-offline-debug.apk` | Автономный demo | `115aa04b46428535ee4e309f6be3dc14e6479d78795db19644406cb90fa88557` |
| `app-integration-debug.apk` | Закрытый Showcase 30449, CA и DNS ограничены debug-вариантом | `866821a09a3e9c35a3287cab1b9669d98af051878f8b0ab2b1ebee097a24d654` |
| `app-integration-androidTest.apk` | Instrumented сценарии | `a3f0345aa3ee456bdd6adca8bbc08b193c631effa624b804be1a3ede075e38ff` |
| `app-release-unsigned.apk` | Production endpoint, артефакт для подписи | `5c74a063bd402750d0ff4561cdcdc568ad003b76f445a08f5fdaf6b49fee099e` |

В release подтверждён `https://drom-profit.ru/` и система доверия Android. Debug CA включён только в интеграционный APK. Release использует сетевой репозиторий, cleartext запрещён, а debug IP имеет пустое значение. Тест Retrofit проверяет путь `/api/…` от production origin. Demo-фото сопоставляются с точным списком шести путей на том же HTTPS origin. Пользовательский production TLS и DNS на VPS в этом этапе не проверялись.

Подпись выполняется на машине владельца с существующим release keystore. Сначала сохраните unsigned APK и его SHA-256, затем подпишите новый файл через Build Tools 36.0.0. Пароль вводится в интерактивном запросе, а релизная подпись сверяется с ожидаемым публичным отпечатком.

```powershell
apksigner sign --ks $approvedKeystore --ks-key-alias $approvedAlias --out app-release-signed.apk app-release-unsigned.apk
apksigner verify --verbose --print-certs app-release-signed.apk
Get-FileHash app-release-signed.apk -Algorithm SHA256
```

Unsigned APK не устанавливается как релиз. Keystore, пароли и локальные TLS-ключи в Git не помещались.

## Воспроизведение Android

Запускайте команды из каталога android с JDK 21, SDK Platform 37.0 и Build Tools 36.0.0.

```powershell

$showcaseCa = (Resolve-Path ../deploy/.local/r4i/showcase/ca.pem).Path
python -B tools/generate_api.py --check
.\gradlew.bat :app:testDebugUnitTest :app:lintDebug :app:assembleDebug :app:assembleDebugAndroidTest :app:assembleRelease --max-workers=2 --console=plain
.\gradlew.bat :app:assembleDebug :app:assembleDebugAndroidTest --max-workers=2 --console=plain `

  '-PdromProfitApiBaseUrl=https://drom-profit.ru:30449' '-PdromProfitTestIp=127.0.0.1' `

  "-PdromProfitTestCa=$showcaseCa"
adb -s emulator-5580 reverse tcp:30449 tcp:30449
adb -s emulator-5580 shell am instrument -w -e standPort 30449 -e standIp 127.0.0.1 -e r2Backend true `

  -e class ru.dedmos.dromprofit.data.next.R2BackendAcceptanceTest `

  ru.dedmos.dromprofit.test/androidx.test.runner.AndroidJUnitRunner
```


Скопируйте автономный APK до сборки интеграционного debug. Параметр `standPort` выбирает ровно 20449 или 30449 и сверяется с HTTPS URL и тестовым IP в APK. Пользовательский контур 18449 для instrumented-тестов не подходит.

## Мобильная и совместная приёмка

На стенде использовались эмулятор Android 17 API 37 с WHPX и локальный debug CA. Для сборки использованы JDK Temurin 21.0.7 и Gradle Wrapper 9.4.1. Первый запуск instrumentation столкнулся с системным ANR. После тёплого запуска приложение стартовало, но в AVD не было IPv4-маршрута к 10.0.2.2. Рабочий APK использует adb reverse и debug IP 127.0.0.1. HTTPS hostname, SNI и проверка CA остались по штатной схеме.

Фактически пройдены шесть JPEG через Android с декодированием bitmap, все 35 обычных маршрутов через типизированный Android repository, серверная экономика, смешанный импорт, revision, replay после потери ответа, план удаления комментария, подтверждение и изоляция. Android UI прошёл формы и работу с автомобилями. Отдельно прошли конфликт с сохранением черновика, два force-stop с сохранением сессии, заметки и результата удаления. Проверка 36-го маршрута аналитики с пустым 204 выполнена на JVM. В приложении он не вызывался.

Во время работы Android UI независимый production Web-профиль продолжал читать свою пустую сессию. После его перезагрузки записи Android в нём не появились. Результаты расчётов на одинаковых входах совпали в серверных пробах. В интервале мобильных проверок счётчик событий Android вырос с 18 до 94, Web — с 37 до 39. Сервер регистрировал события отдельно по платформам.

Две отдельные инструментальные фазы Android подтвердили чтение, заметку и demo-импорт при выключенной аналитике и при временном отказе INSERT в аналитическую таблицу. В обеих фазах Redis был остановлен, synthetic Live завершился управляемым 503, число аналитических строк сохранилось. Тестовые права INSERT затем восстановлены.

Ранее подтверждённые 26 сценариев R2 выполнялись на R1. Полная программа D6 и мутационная кампания R3 в этом этапе не повторялись. На R4 проверен Android Emulator. Физическое устройство и производственный публичный endpoint в приёмку не входили.

## Статус передачи

В минимальный пакет передачи вошли оба скрипта D7 и три отчёта D7.1–D7.3. Синтаксис PowerShell и shell проверен. Dockerfile, Compose, SQL-миграции и код Backend/Web в релизном дереве совпадают с опубликованным R4-Analytics. Новых тестовых серий после уточнения объёма не запускалось.

162 из 168 Web-тестов прошли в последнем прогоне после остановки эмулятора и стенда. Все шесть неуспехов — тайм-ауты файла comparison-flow при сохранённых настройках. В R4-Analytics тот же Web-код ранее прошёл 168 из 168. Ранее выполненные Web-повторы на этой машине дали 161/168 и 156/168 в Windows и 147/168 в Linux-контейнере. Типы, lint, сборка и закрытый browser smoke свежего кандидата прошли. Полную зелёную регрессию текущего запуска эта проверка не подтвердила.

Интеграционный Showcase, тестовый профиль, проект восстановления и выделенный AVD остановлены. Тома, копии, CSV и APK сохранены локально. Пользовательский Showcase на 18449 и контейнер общей live authority остались здоровыми. Main не обновлялась. VPS, DNS и TLS оставлены в подтверждённом D7 состоянии. Реальных запросов к Дрому не выполнялось.

Кандидат готов к передаче D8. Перед публичным переключением нужны зелёный полный Web-прогон, подпись release APK, публичный HTTPS и проверка webroot-продления, согласованный smoke Web/Android и расписание внешних копий. [Инструкция D8](d8-deployment-handoff.md)
