# Android · `codex/final-mvp-android`

**Владелец:** Dedmos. Исходный снимок проекта — `83a31142f1beca6ef561c18ddb3dcdc9beebf114`, принятый контракт API 3.0.0 — `eb0f30ea23d44c4069a9d5f777fea34af9246c51`. Ветку задачи создавать от полного SHA удалённой `integration/mvp-final-refinement`, опубликованного после приёмки контрактного PR. Указать этот SHA в PR реализации. [Порядок интеграции](contract-workflow.md)

## Зона и файлы

- `android/tools/generate_api.py`, `data/next/api/ApiModels.kt`, `ApiOperations.kt`, `ApiWrites.kt`, `ApiJson.kt`, `data/next/NetworkComparisonRepository.kt` — DTO и сериализация.
- `presentation/screens/next/` — `NextComparisonTable.kt`, `ComparisonRowsSheet.kt` и `records/NextCarDialog.kt`, `RecordForms.kt`, `RecordLabels.kt`, `NextBodyDiagram.kt`, `PriceAndNegotiation.kt`, `NegotiationPrices.kt`.
- `presentation/viewmodels/NextComparisonViewModel.kt` и `data/next/NextStorage.kt` — черновик, ревизии, повторы и кэш. Пути Kotlin приведены относительно `android/app/src/main/java/ru/dedmos/dromprofit/`.

## Приёмка

1. DTO 3.0.0 декодируются по контракту. Реальная JSON-команда различает отсутствующее поле оценки, явный `null` и `0`. Суммы и ревизии используют `Long`.
2. Шесть состояний кузова и четыре допустимые пары показаны на полной и компактной схеме. Область выбора и доступное текстовое описание сохраняются. Поле стоимости появляется при назначенных работах кузова или включённом признаке устранения недостатка.
3. Статус без потерь меняется после ответа. «Обнаружены…» открывает первую форму, отмена сохраняет прежний статус, успех открывает список и добавление следующей записи. План потерь показан по ответу Core. Неоднозначный сетевой исход сохраняет черновик и ключ повтора.
4. Плашки используют серверные суммы, открывают нужный раздел и показывают состояния из продукта. T подписан «Ориентир для торга». Компоновка следует действующим компонентам Android.
5. На изолированном endpoint проверено обновление установленного APK поверх старого с тем же package ID и подписью, увеличенным versionCode и сохранением сессии. Производный Room-кэш читается либо безопасно обновляется. Перед выпуском зафиксирована возможность обновления активных установок. [Политика выпуска](technical-specification.md#104-порядок-реализации-и-выпуска)

## Зависимости и границы

Сверить DTO и тесты с общим OpenAPI, формы и сценарии проверить против Core на стенде. С Xolopenya и №3 согласовать порядок обновления. Зона — `android/`. Поддержка двух API, серверная проекция, Backend, Web и production вне задачи. Проблемы с обновлением APK передать владельцам для решения до выпуска.

## Проверки

- Автоматически проверить генератор и `--check`, выполнить `gradlew.bat :app:testDebugUnitTest :app:lintDebug :app:assembleDebug` и `:app:connectedDebugAndroidTest` на выделенном устройстве. Расширить `ComparisonApiContractTest`, `NextRecordFormsTest`, `NextComparisonViewModelTest`, `NextBodyDiagramTest` и `NextComparisonRowsTest`. Покрыть JSON, обе схемы, отмену, повторы и план потерь.
- Вручную сохранить синтетическую карточку в прежнем подписанном APK, обновить приложение поверх и проверить сессию, карточку и запись. Проверить потерю сети при сохранении, повтор, плашки и доступность выбора детали.
