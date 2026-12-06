# Проверки пакета

- python tools/check_contract_fixtures.py — проверки архивного OpenAPI 1.0.0, payload и протокольных векторов. Среда PyYAML и jsonschema. Подложка openapi-3.0-schema.yaml — схема OAI 3.0.x от 2021-09-28, из [официального release tag 3.0.4](https://github.com/OAI/OpenAPI-Specification/blob/3.0.4/schemas/v3.0/schema.yaml). Схема применена ко всему документу. Лицензия OAI находится рядом.
- python shared/proposals/negotiation-2.0.0/check.py — проверки принятого OpenAPI 2.0.0, экономических, миграционных и HTTP-примеров.
- python tools/check_pydantic_vectors.py — небольшие декодеры Pydantic 2 для проверки критичных форматов, в том числе числа при Decimal. Это статические примеры контракта, не модели будущего приложения.
- Web smoke: скопировать contract-smoke.ts в отдельный каталог. Запустить openapi-typescript со входом shared/contracts/1.0.0/openapi.yaml для прежнего probe и выходом candidate-schema.generated.ts рядом с probe. Затем tsc --strict --noEmit --target es2022 --module esnext --moduleResolution bundler contract-smoke.ts. Использованы локальные openapi-typescript 7.13.0 и TypeScript 5.9.3.
- Проверки не используют сеть, рабочую БД, Redis или SDK и не заменяют проверки реального API.
