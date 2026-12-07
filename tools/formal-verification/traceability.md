# R3. Трассировка формальных правил

Для каждой строки результат относится к запросу `/violation` с моделью реализации. У каждой строки запрос `/premises` дал `SAT`. В `I16` проверяется гипотеза о форме отображения, а `I14` относится к зафиксированному Android. Ссылки указывают на строки кандидата R1.

## I

Один раздел и один представитель категории или записи. `I01`–`I12` проверяют агрегат и решение об операции. `I13`–`I14` проверяют известную категорию. Для `I15` взята одна несвязанная ручная позиция.

| ID | Правило | Источник требования | Файл и строка | Проверка | Результат | Ограничение |
| --- | --- | --- | --- | --- | --- | --- |
| I01 | Подтверждённое действие применяет запрошенный статус | [Продукт:638](../../docs/product-specification.md#L638), [Техспецификация:56](../../docs/technical-specification.md#L56) | [domain.py:361](../../backend/app/domain.py#L361), [store.py:277](../../backend/app/store.py#L277) | I01/violation | UNSAT | I |
| I02 | Негативный статус требует категорию или дочернюю запись | [Продукт:642](../../docs/product-specification.md#L642), [OpenAPI:4504](../../shared/openapi.yaml#L4504) | [domain.py:250](../../backend/app/domain.py#L250), [domain.py:385](../../backend/app/domain.py#L385) | I02/violation | UNSAT | I |
| I03 | Положительный статус создаёт ровно одно преимущество для источника | [Продукт:646](../../docs/product-specification.md#L646), [Продукт:660](../../docs/product-specification.md#L660) | [domain.py:221](../../backend/app/domain.py#L221) | I03/violation | UNSAT | I |
| I04 | Технедостаток создаёт связанный расход | [Продукт:662](../../docs/product-specification.md#L662) | [domain.py:212](../../backend/app/domain.py#L212) | I04/violation | UNSAT | I |
| I05 | Удаление последнего ДТП или недостатка сбрасывает статус | [Продукт:650](../../docs/product-specification.md#L650) | [domain.py:297](../../backend/app/domain.py#L297) | I05/violation | UNSAT | I |
| I06 | Отмена сохраняет начальное состояние | [Продукт:652](../../docs/product-specification.md#L652) | [store.py:298](../../backend/app/store.py#L298), [confirmation-losses.ts:62](../../web/src/widgets/car-records/confirmation-losses.ts#L62), [NextOperationDialog.kt:45](../../android/app/src/main/java/ru/dedmos/dromprofit/presentation/screens/next/NextOperationDialog.kt#L45) | I06/violation | UNSAT | I |
| I07 | Старая revision блокирует изменение | [Техспецификация:62](../../docs/technical-specification.md#L62) | [store.py:296](../../backend/app/store.py#L296) | I07/violation | UNSAT | I |
| I08 | Старый токен блокирует подтверждение | [Техспецификация:63](../../docs/technical-specification.md#L63) | [store.py:250](../../backend/app/store.py#L250), [store.py:301](../../backend/app/store.py#L301) | I08/violation | UNSAT | I |
| I09 | Разрушительная операция строит один план до записи | [Продукт:654](../../docs/product-specification.md#L654), [Продукт:673](../../docs/product-specification.md#L673), [Техспецификация:63](../../docs/technical-specification.md#L63) | [domain.py:309](../../backend/app/domain.py#L309), [store.py:299](../../backend/app/store.py#L299) | I09/violation | UNSAT | I |
| I10 | План содержит удаляемые категории и дочерние записи | [Продукт:654](../../docs/product-specification.md#L654) | [domain.py:327](../../backend/app/domain.py#L327) | I10/violation | UNSAT | I |
| I11 | План содержит связанный расход, в том числе исключённую оценку 0 | [Продукт:676](../../docs/product-specification.md#L676) | [domain.py:317](../../backend/app/domain.py#L317) | I11/violation | UNSAT | I |
| I12 | План содержит удаляемое автоматическое преимущество | [Продукт:677](../../docs/product-specification.md#L677) | [domain.py:317](../../backend/app/domain.py#L317) | I12/violation | UNSAT | I |
| I13 | Web локализует все известные категории, включая pledge | [Продукт:332](../../docs/product-specification.md#L332), [Продукт:349](../../docs/product-specification.md#L349) | [domain.py:348](../../backend/app/domain.py#L348), [confirmation-losses.ts:34](../../web/src/widgets/car-records/confirmation-losses.ts#L34) | I13/violation | UNSAT | I |
| I14 | Android локализует категории в диалоге потерь | [Продукт:332](../../docs/product-specification.md#L332), [Продукт:349](../../docs/product-specification.md#L349), [Продукт:654](../../docs/product-specification.md#L654) | [domain.py:348](../../backend/app/domain.py#L348), [NextOperationDialog.kt:120](../../android/app/src/main/java/ru/dedmos/dromprofit/presentation/screens/next/NextOperationDialog.kt#L120) | I14/violation | SAT, R3-01 | I |
| I15 | Обычная смена статуса сохраняет несвязанный ручной расход | [Продукт:658](../../docs/product-specification.md#L658), [Продукт:675](../../docs/product-specification.md#L675) | [domain.py:183](../../backend/app/domain.py#L183), [domain.py:385](../../backend/app/domain.py#L385) | I15/violation | UNSAT | I |
| I16 | Гипотеза. Потеря комментария явно обозначена отдельным элементом плана | [Продукт:654](../../docs/product-specification.md#L654), [Техспецификация:63](../../docs/technical-specification.md#L63), [OpenAPI:4307](../../shared/openapi.yaml#L4307) | [domain.py:327](../../backend/app/domain.py#L327), [confirmation-losses.ts:34](../../web/src/widgets/car-records/confirmation-losses.ts#L34), [NextOperationDialog.kt:120](../../android/app/src/main/java/ru/dedmos/dromprofit/presentation/screens/next/NextOperationDialog.kt#L120) | I16/violation | SAT, R3-02 | I |

## E

Суммы E и B в полном диапазоне API. Для исключений и null взяты две позиции. Разряды и типы проверяются отдельно. Функции клиентов моделируются только по результату оценки цели.

| ID | Правило | Источник требования | Файл и строка | Проверка | Результат | Ограничение |
| --- | --- | --- | --- | --- | --- | --- |
| E01 | S ∈ [1, P] при наличии | [Техспецификация:87](../../docs/technical-specification.md#L87) | [domain.py:375](../../backend/app/domain.py#L375) | E01/violation | UNSAT | E |
| E02 | При отсутствии S и D сохраняется null, при равенстве D = 0 | [Продукт:510](../../docs/product-specification.md#L510), [Техспецификация:88](../../docs/technical-specification.md#L88) | [domain.py:162](../../backend/app/domain.py#L162), [domain.py:229](../../backend/app/domain.py#L229) | E02/violation | UNSAT | E |
| E03 | Итог равен Q + E − B, скидка применяется один раз | [Техспецификация:89](../../docs/technical-specification.md#L89), [Продукт:535](../../docs/product-specification.md#L535) | [domain.py:160](../../backend/app/domain.py#L160) | E03/violation | UNSAT | E |
| E04 | Без расходов и преимуществ итог равен Q | [Техспецификация:94](../../docs/technical-specification.md#L94) | [domain.py:160](../../backend/app/domain.py#L160) | E04/violation | UNSAT | E |
| E05 | Включённый расход увеличивает итог на разницу | [Техспецификация:90](../../docs/technical-specification.md#L90), [Техспецификация:94](../../docs/technical-specification.md#L94) | [domain.py:165](../../backend/app/domain.py#L165) | E05/violation | UNSAT | E |
| E06 | Включённое преимущество уменьшает итог на разницу | [Техспецификация:91](../../docs/technical-specification.md#L91), [Техспецификация:94](../../docs/technical-specification.md#L94) | [domain.py:166](../../backend/app/domain.py#L166) | E06/violation | UNSAT | E |
| E07 | Исключённый расход не входит в итог | [Продукт:434](../../docs/product-specification.md#L434), [Техспецификация:101](../../docs/technical-specification.md#L101) | [domain.py:164](../../backend/app/domain.py#L164) | E07/violation | UNSAT | E |
| E08 | При исключении сохраняется оценка | [Продукт:434](../../docs/product-specification.md#L434) | [domain.py:275](../../backend/app/domain.py#L275) | E08/violation | UNSAT | E |
| E09 | Ноль считается известной оценкой, null включённого расхода влияет на U | [Техспецификация:92](../../docs/technical-specification.md#L92), [Техспецификация:101](../../docs/technical-specification.md#L101) | [domain.py:171](../../backend/app/domain.py#L171) | E09/violation | UNSAT | E |
| E10 | Рыночная оценка не влияет на формулы | [Техспецификация:101](../../docs/technical-specification.md#L101) | [domain.py:160](../../backend/app/domain.py#L160), [domain.py:229](../../backend/app/domain.py#L229) | E10/violation | UNSAT | E |
| E11 | G = C − P | [Техспецификация:94](../../docs/technical-specification.md#L94), [Техспецификация:96](../../docs/technical-specification.md#L96) | [domain.py:169](../../backend/app/domain.py#L169) | E11/violation | UNSAT | E |
| E12 | При T ≤ 0 клиент сообщает об отсутствии положительной цели | [Техспецификация:103](../../docs/technical-specification.md#L103), [Продукт:552](../../docs/product-specification.md#L552) | [economy.ts:12](../../web/src/entities/comparison/economy.ts#L12), [NegotiationPrices.kt:22](../../android/app/src/main/java/ru/dedmos/dromprofit/presentation/screens/next/records/NegotiationPrices.kt#L22) | E12/violation | UNSAT | E |
| E13 | A, C, T, G укладываются в границы, включая отрицательные суммы | [Техспецификация:93](../../docs/technical-specification.md#L93), [OpenAPI:4097](../../shared/openapi.yaml#L4097) | [domain.py:160](../../backend/app/domain.py#L160) | E13/violation | UNSAT | E |
| E14 | Затраты на приобретение A = Q + E | [Техспецификация:93](../../docs/technical-specification.md#L93) | [domain.py:168](../../backend/app/domain.py#L168) | E14/violation | UNSAT | E |
| E15 | Целевая цена T = P − E + B | [Техспецификация:95](../../docs/technical-specification.md#L95) | [domain.py:169](../../backend/app/domain.py#L169) | E15/violation | UNSAT | E |
| E16 | При положительной цели направление зависит от знака G | [Техспецификация:103](../../docs/technical-specification.md#L103), [Продукт:552](../../docs/product-specification.md#L552) | [economy.ts:12](../../web/src/entities/comparison/economy.ts#L12), [NegotiationPrices.kt:22](../../android/app/src/main/java/ru/dedmos/dromprofit/presentation/screens/next/records/NegotiationPrices.kt#L22) | E16/violation | UNSAT | E |

## L

Один исходный ключ дефекта, детали или проверки. Повторное включение источника рассматривается как переход из состояния без позиции.

| ID | Правило | Источник требования | Файл и строка | Проверка | Результат | Ограничение |
| --- | --- | --- | --- | --- | --- | --- |
| L01 | На один активный источник приходится ровно одна производная позиция | [Продукт:660](../../docs/product-specification.md#L660), [Продукт:662](../../docs/product-specification.md#L662) | [domain.py:183](../../backend/app/domain.py#L183), [domain.py:212](../../backend/app/domain.py#L212) | L01/violation | UNSAT | L |
| L02 | Удаление источника удаляет расход или преимущество | [Продукт:660](../../docs/product-specification.md#L660), [Продукт:662](../../docs/product-specification.md#L662) | [domain.py:183](../../backend/app/domain.py#L183) | L02/violation | UNSAT | L |
| L03 | Редактирование синхронизирует название и сохраняет ID, сумму и учёт | [Продукт:662](../../docs/product-specification.md#L662), [Продукт:684](../../docs/product-specification.md#L684) | [domain.py:183](../../backend/app/domain.py#L183) | L03/violation | UNSAT | L |
| L04 | Новый источник создаёт включённую позицию без оценки | [Продукт:684](../../docs/product-specification.md#L684) | [domain.py:183](../../backend/app/domain.py#L183) | L04/violation | UNSAT | L |
| L05 | Ручные позиции не зависят от источников | [Продукт:424](../../docs/product-specification.md#L424), [Продукт:483](../../docs/product-specification.md#L483) | [domain.py:185](../../backend/app/domain.py#L185) | L05/violation | UNSAT | L |

## R

Один ранее успешно завершившийся запрос и одна последующая команда. Семантика TTL, открытых транзакций и tombstone проверяется отдельными тестами.

| ID | Правило | Источник требования | Файл и строка | Проверка | Результат | Ограничение |
| --- | --- | --- | --- | --- | --- | --- |
| R01 | Повтор неизменной команды после успеха возвращает replay даже при старой revision | [Техспецификация:61](../../docs/technical-specification.md#L61), [Техспецификация:115](../../docs/technical-specification.md#L115) | [store.py:184](../../backend/app/store.py#L184), [store.py:277](../../backend/app/store.py#L277) | R01/violation | UNSAT | R |
| R02 | Другой fingerprint с тем же ключом возвращает конфликт | [Техспецификация:61](../../docs/technical-specification.md#L61) | [store.py:179](../../backend/app/store.py#L179) | R02/violation | UNSAT | R |
| R03 | Replay выбирается по сессии, владение проверяется отдельно | [Техспецификация:61](../../docs/technical-specification.md#L61) | [store.py:162](../../backend/app/store.py#L162), [store.py:191](../../backend/app/store.py#L191) | R03/violation | UNSAT | R |
| R04 | Запись с устаревшей revision получает 409 | [Техспецификация:62](../../docs/technical-specification.md#L62) | [store.py:295](../../backend/app/store.py#L295) | R04/violation | UNSAT | R |
| R05 | Новый запрос с прежним планом после изменения карточки требует нового плана | [Техспецификация:63](../../docs/technical-specification.md#L63) | [store.py:250](../../backend/app/store.py#L250), [store.py:299](../../backend/app/store.py#L299) | R05/violation | UNSAT | R |

## S

Чистая модель решения маршрутизатора и разрешения передачи. Состояния DNS, Redis и cooldown абстрактны. Публичный `source=drom` совместим с обоими видами снимка.

| ID | Правило | Источник требования | Файл и строка | Проверка | Результат | Ограничение |
| --- | --- | --- | --- | --- | --- | --- |
| S01 | Зарегистрированный Demo идёт только в локальный провайдер | [Showcase:3](../../docs/DEMO_SHOWCASE.md#L3), [Защита:123](../../docs/production-security.md#L123) | [import_modes.py:40](../../backend/app/services/import_modes.py#L40), [import_modes.py:66](../../backend/app/services/import_modes.py#L66) | S01/violation | UNSAT | S |
| S02 | Неизвестный Demo не передаётся Live | [Showcase:3](../../docs/DEMO_SHOWCASE.md#L3), [Showcase:15](../../docs/DEMO_SHOWCASE.md#L15) | [import_modes.py:45](../../backend/app/services/import_modes.py#L45) | S02/violation | UNSAT | S |
| S03 | Demo не запускает внешний транспорт | [Showcase:3](../../docs/DEMO_SHOWCASE.md#L3) | [import_modes.py:58](../../backend/app/services/import_modes.py#L58), [import_modes.py:66](../../backend/app/services/import_modes.py#L66) | S03/violation | UNSAT | S |
| S04 | Live не принимает Demo | [Showcase:3](../../docs/DEMO_SHOWCASE.md#L3) | [import_modes.py:52](../../backend/app/services/import_modes.py#L52) | S04/violation | UNSAT | S |
| S05 | Showcase сохраняет фактическое происхождение в URL и снимке | [Showcase:3](../../docs/DEMO_SHOWCASE.md#L3), [Showcase:15](../../docs/DEMO_SHOWCASE.md#L15) | [import_modes.py:66](../../backend/app/services/import_modes.py#L66), [store.py:329](../../backend/app/store.py#L329) | S05/violation | UNSAT | S |
| S06 | Недоступный Redis блокирует внешний транспорт | [Redis:18](../../docs/redis-operations.md#L18), [Защита:123](../../docs/production-security.md#L123) | [egress.py:119](../../backend/app/services/egress.py#L119), [egress.py:207](../../backend/app/services/egress.py#L207) | S06/violation | UNSAT | S |
| S07 | Недоступный Redis не блокирует локальную фикстуру | [Showcase:3](../../docs/DEMO_SHOWCASE.md#L3), [Showcase:86](../../docs/DEMO_SHOWCASE.md#L86) | [import_modes.py:66](../../backend/app/services/import_modes.py#L66) | S07/violation | UNSAT | S |
| S08 | Локальная фикстура не изменяет cooldown | [Showcase:86](../../docs/DEMO_SHOWCASE.md#L86), [Redis:18](../../docs/redis-operations.md#L18) | [import_modes.py:66](../../backend/app/services/import_modes.py#L66) | S08/violation | UNSAT | S |
| S09 | Отказ импорта не удаляет сохранённые карточки | [Showcase:86](../../docs/DEMO_SHOWCASE.md#L86), [Техспецификация:43](../../docs/technical-specification.md#L43) | [store.py:329](../../backend/app/store.py#L329) | S09/violation | UNSAT | S |
| S10 | Зарезервированный ID не используется для Live | [Showcase:15](../../docs/DEMO_SHOWCASE.md#L15) | [import_modes.py:60](../../backend/app/services/import_modes.py#L60) | S10/violation | UNSAT | S |
| S11 | Алиас и каноническая ссылка имеют одинаковую identity | [Showcase:15](../../docs/DEMO_SHOWCASE.md#L15) | [import_modes.py:45](../../backend/app/services/import_modes.py#L45), [store.py:321](../../backend/app/store.py#L321) | S11/violation | UNSAT | S |
| S12 | Активный cooldown препятствует внешнему запросу | [Redis:18](../../docs/redis-operations.md#L18) | [egress.py:119](../../backend/app/services/egress.py#L119), [egress.py:207](../../backend/app/services/egress.py#L207) | S12/violation | UNSAT | S |
| S13 | Недопустимый адрес блокируется до транспорта | [Защита:123](../../docs/production-security.md#L123), [Showcase:86](../../docs/DEMO_SHOWCASE.md#L86) | [import_modes.py:66](../../backend/app/services/import_modes.py#L66), [egress.py:207](../../backend/app/services/egress.py#L207) | S13/violation | UNSAT | S |
