# Приёмка финальных доработок Android

База 7136908dcbf043965e1b7c86b07464331872be02. Рабочая ветка codex/final-mvp-android. Целевая ветка integration/mvp-final-refinement. Проверки выполнены с синтетическими данными. Рабочий сервис остался на прежнем выпуске.

## Реализация

| Направление | Решение и основные файлы |
| --- | --- |
| Контракт 3.0.0 | generate_api.py, ApiModels.kt, ComparisonApi.kt и ApiJson.kt. Все 36 маршрутов. Обязательные nullable-поля проверяются по наличию ключа. Деньги и ревизии хранятся в Long. |
| Запросы | Смета передаётся атомарно вместе с кузовной записью или недостатком. Retrofit отправляет исходное валидированное тело с сохранением присутствия ключа. updateDefect использует общий механизм X-Confirmation-Token, X-Car-Revision и Idempotency-Key. |
| Таблица | NextComparisonTable.kt и ComparisonRowsSheet.kt. Плашки под итогом расположены вертикально, чтобы в узкой колонке сохранялся размер текста и области нажатия. Плашки открывают свои разделы. Ноль, отсутствие позиций и неоценённые расходы различены. |
| Кузов | BodyCondition.kt, NextBodyDiagram.kt и RecordForms.kt. Шесть состояний и четыре пары. Обе схемы используют общий Canvas и исходную геометрию. Вертикальное деление идёт по середине контура детали. Выбор доступен через схему и список. Доступное описание включает оба состояния. Счётчики берутся из BodySummary. |
| Недостатки и ДТП | NextCarDialog.kt и RecordLabels.kt. Положительный или пустой статус отправляется при выборе. Первая отрицательная запись открывается без PUT found. Сумма берётся у связанного расхода. Критичность и необходимость устранения независимы. |
| Ошибки и повторы | Сохранился действующий NextComparisonViewModel. Неоднозначный ответ сохраняет ключ и команду для повтора. При конфликте перечитывается агрегат. Серверный план определяет потери. Черновик остаётся до решения. |
| Room и Demo | NetworkComparisonRepository.kt хранит новый производный кэш в области v3 того же endpoint и сессии. Старый снимок удаляется адресно после успешной записи нового. Токен использует прежнюю область. Demo переносит старые поля с сохранением записей, оценок и UUID. |

Пример PUT детали без изменения оценки. Очистка отправляет поле с null, нулевая оценка отправляет 0. Эти тела проверены после сериализации Retrofit.

```json
{"status":"painted","work_kind":"replace","paint_thickness_um":null}
{"status":"painted","work_kind":"replace","paint_thickness_um":null,"estimated_work_amount":null}
{"status":"painted","work_kind":"replace","paint_thickness_um":null,"estimated_work_amount":0}
```

Визуальная семантика сверена с продуктовой спецификацией. Figma отклонила чтение файла. Сетка, формы Compose, исходная геометрия кузова и навигация сохранены.

## Проверки и артефакты

```powershell
python android/tools/generate_api.py
python android/tools/generate_api.py --check
cd android
.\gradlew.bat --offline :app:testDebugUnitTest :app:lintDebug :app:assembleDebug :app:connectedDebugAndroidTest
```

| Проверка | Результат |
| --- | --- |
| Генерация | Verified Android API from OpenAPI 3.0.0 |
| Unit | 62 успешных, 0 ошибок, 0 пропусков. Включены общие векторы wire и визуальных состояний, Retrofit, связанная оценка и существующие проверки ревизий и replay. |
| Lint и сборка | Debug APK и AndroidTest APK собраны. lintDebug пройден. |
| Instrumentation | 16 успешных, 0 ошибок, 10 условных пропусков прежних сетевых R2/R4 сценариев. Offline-задача Gradle остановилась на отсутствующем UTP 32.2.1. Собранный AndroidTest APK выполнен напрямую через AndroidJUnitRunner. |
| Обновление APK | На чистом эмуляторе Android 37.2 установка 1.0 / code 1 из 83a3114 заменена через adb install -r на 1.1 / code 2. Application ID ru.dedmos.dromprofit прежний. Сертификаты debug совпадают. Шесть синтетических карточек и созданная до обновления заметка сохранились. |
| Артефакт | app/build/outputs/apk/debug/app-debug.apk, SHA-256 7443d70db9b9ca8697dd75ab7d23cf03ad1e4ae7c481c5a6dbd0ca17e7d3a6e2, debug-подпись, автономный Demo. |

В прямом прогоне использовалась команда adb -s emulator-5574 shell am instrument -w -r ru.dedmos.dromprofit.test/androidx.test.runner.AndroidJUnitRunner.

Скриншоты из QA-эмулятора сохранены среди локальных артефактов проверки. Скриншоты, APK и журналы не добавлены в Git.

## Приёмка с Core 3.0.0

Core проверен на 01635b67c9d4a72b67ce3cc5357b88159e86f70e. Backend 2.1.0 из 83a3114 работал в отдельном локальном Compose-проекте. На том же тестовом томе и endpoint выполнена миграция 0006_product_analytics → 0007_final_refinement. OpenAPI runtime вернул 3.0.0. Использовался синтетический провайдер Demo. Endpoint эмулятора http://10.0.2.2:18080/ доступен через loopback хоста.

В сессии старого APK подготовлены синтетическая Camry, заметка, окрашенный капот с ремонтом и оценка 0 ₽. После adb install -r на том же эмуляторе совпали сертификаты и SHA-256 токена сессии. Совпали UUID машины и расхода, ревизия, текст заметки и оценка. Исторический капот перешёл в painted + repair.

FinalCoreUpgradeAcceptanceTest прошёл напрямую через AndroidJUnitRunner на эмуляторе. Retrofit клиента выполнил четыре цветовые комбинации, заменил ремонт на замену с сохранением ID и суммы расхода, сохранил недостаток без работ, затем проверил ноль, null, серверный 409, подтверждение и replay без новой ревизии. Отдельный smoke_refinement.py Core проверил положительную оценку, исключённый расход и первый/последний сценарии ДТП. Токены, журналы и синтетическая БД остаются только на стенде.

```powershell
.\gradlew.bat --offline :app:assembleDebug :app:assembleDebugAndroidTest '-PdromProfitApiBaseUrl=http://10.0.2.2:18080/'
adb -s emulator-5576 shell am instrument -w -r -e class ru.dedmos.dromprofit.data.next.FinalCoreUpgradeAcceptanceTest -e finalCoreUpgrade true ru.dedmos.dromprofit.test/androidx.test.runner.AndroidJUnitRunner
```

Локальный сетевой APK 1.1 / code 2 подписан debug-сертификатом. SHA-256 C76AC0E6BBD469CC15CF1CE9284F29363DF955709FBDCEE981547E79E7141D76. Для повторного прогона нужен свежий тестовый экземпляр со старым APK, той же синтетической сессией и одной Camry с заметкой AndroidCoreUpgradeQa.

## Незавершённая приёмка выпуска

- Проверена цепочка debug на эмуляторах. Подписанный release, совместимость сертификатов активных установок и физическое устройство остаются открытыми. PR сохраняется черновиком.
- Figma не предоставила доступ на чтение. Визуальная сверка опиралась на продуктовую спецификацию и исходный Android UI Kit.

[Техническое задание Android](../../docs/final-mvp-android.md) · [Общий контракт](../../shared/openapi.yaml)
