# Android — Dedmos

Читай общее AGENTS, актуальную продуктовую спецификацию, целевой OpenAPI и shared fixtures. Работай в android/ на согласованной ветке. Сохраняй интегрированную реализацию Kotlin/Compose/ViewModel, Retrofit/OkHttp/Room, DI и navigation. Мобильный дизайн отдельной задачей. Не менять Backend/Web.

Адаптировать DTO к новому агрегату, экономике Backend, session token+token_type, Bearer, error codes, revision, idempotency и confirmation. Long/Long? для ₽ и revision, decimal как JSON number и проверяемые nullable/omit. Токен приватный, без логов, base URL конфигурируемый. Debug loopback только по согласованному адресу (10.0.2.2 эмулятор), release HTTPS. Room cache scoped по endpoint и сессии, изменение схемы не удаляет серверные данные. Демо без прямого обращения к Дрому. Переходный режим допустим только после командного решения по установленным APK.

В подготовленном SDK запускать gradlew.bat :app:testDebugUnitTest :app:lintDebug :app:assembleDebug; для устройства :app:connectedDebugAndroidTest. Проверить декодирование всех общих векторов, повтор после потери ответа и non-resurrection после удаления. Зафиксировать реальные результаты и ограничения среды.

## Рабочая ветка и совместимость

- Android ведёт реализацию в `codex/final-mvp-android` от зафиксированной основы `integration/mvp-final-refinement`. Проверяй переход со строгого клиента 2.1.0, сессию, кэш и подпись APK на отдельном стенде. [Порядок интеграции](../docs/contract-workflow.md).
- Сохрани текущие UI Kit, компоненты и рабочие команды debug/demo. Сборку и проверку основных сценариев выполняй на JDK 21, с SDK Platform 37 и Build Tools 36.0.0. Для инструментальных тестов используй отдельное устройство или эмулятор и тестовый endpoint. Опиши настройку API и известные ограничения в отчёте. Изменения мобильного дизайна передаются отдельной задачей.
