# Android — Dedmos

Читай общее AGENTS, продукт 1.1, целевой OpenAPI и shared fixtures. Работай в android/ на согласованной ветке. Сохранить review/android-integration с текущими Kotlin/Compose/ViewModel, Retrofit/OkHttp/Room, DI и navigation. Мобильный дизайн отдельной задачей. Не менять Backend/Web.

Адаптировать DTO к новому агрегату, экономике Backend, session token+token_type, Bearer, error codes, revision, idempotency и confirmation. Long/Long? для ₽ и revision, decimal как JSON number и проверяемые nullable/omit. Токен приватный, без логов, base URL конфигурируемый. Debug loopback только по согласованному адресу (10.0.2.2 эмулятор), release HTTPS. Room cache scoped по endpoint и сессии, изменение схемы не удаляет серверные данные. Демо без прямого обращения к Дрому. Не сохранять прежние публичные вызовы ради обратной совместимости.

В подготовленном SDK запускать gradlew.bat :app:testDebugUnitTest :app:lintDebug :app:assembleDebug; для устройства :app:connectedDebugAndroidTest. Проверить декодирование всех общих векторов, повтор после потери ответа и non-resurrection после удаления. Зафиксировать реальные результаты и ограничения среды.

## Рабочая ветка и совместимость

- После G1 работай в feature/mvp-next-android. Смотри [порядок интеграции](../docs/contract-workflow.md). До G1 проверяй новые форматы на синтетических векторах в изолированном окружении. Исходное приложение из review/android-integration использует API 0.3.0.
- Сохрани текущие UI Kit, компоненты и рабочие команды debug/demo. Сборку и проверку основных сценариев выполняй на JDK 21, с SDK Platform 37 и Build Tools 36.0.0. Для инструментальных тестов используй отдельное устройство или эмулятор и тестовый endpoint. Опиши настройку API и известные ограничения в отчёте. Изменения мобильного дизайна передаются отдельной задачей.
