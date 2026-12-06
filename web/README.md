# Дром Профит · Web

Сравнение автомобилей по продукту 1.2 и OpenAPI 2.0.0. Универсальный виджет адаптируется к узкому экрану. Основной экран доступен по `/`. UI Kit доступен по `/ui-kit` в режиме разработки.

## Запуск

Команды выполняются из `web/`. Поддерживаются Node.js `^20.19.0`, `^22.13.0` и `>=24`.

```powershell
npm ci
npm run dev
```

По умолчанию Vite запускается в режиме MSW с пустым сравнением. Введите одну из шести синтетических ссылок — от `https://auto.drom.ru/demo/990000001.html` до `https://auto.drom.ru/demo/990000006.html`. Импорт проверяет ссылку в Mock API. Для демонстрации ошибок используйте номера 990000901–990000906 в том же формате.

| Номер | Ответ Mock API |
| --- | --- |
| 990000901 | Цена отсутствует |
| 990000902 | Источник ограничил число запросов |
| 990000903 | Источник отказал в доступе |
| 990000904 | Источник временно недоступен |
| 990000905 | Данные источника некорректны |
| 990000906 | Источник вернул другое объявление |

## Подготовленные сценарии

| Команда | Сценарий | Что откроется |
| --- | --- | --- |
| `npm run dev:demo` | `seeded` | Пять автомобилей. Toyota Camry заполнена для проверки всех виджетов |
| `npm run dev:showcase` | `showcase` | Шесть автомобилей. Nissan X-Trail содержит длинные характеристики и заметку |
| `npm run dev:empty` | `empty` | Пустое сравнение для новой сессии этого сценария |
| `npm run dev:negative` | `negative` | Согласованный пример с итогом −50 000 ₽ |
| `npm run dev:economy` | `economy` | Примеры A/B, нулевая скидка, неполные расходы, отрицательный итог и неположительная цель |

Команды работают в Windows и запускают MSW на origin страницы. Откройте адрес из вывода Vite. Для параллельного запуска добавьте, например, `-- --port 5183`. Сценарий `list-error` доступен через `VITE_MOCK_SCENARIO` при обычном запуске в mock-режиме.

Данные сохраняются при перезагрузке отдельно для каждого сценария и origin. Чтобы заново открыть эталон, используйте отдельный профиль браузера или очистите одну mock-сессию. Для второго способа откройте нужный локальный стенд и выполните в консоли браузера следующий код. Укажите его сценарий в первой строке.

```js
const scenario = 'seeded'
const key = 'drom-profit.session.mock.2.0.mock.' + scenario + '.' + encodeURIComponent(location.origin)
const token = localStorage.getItem(key)
if (token && /^mock-[a-f\d-]+$/.test(token)) {
  localStorage.removeItem('drom-profit.mock.2.0.' + scenario + '.' + token)
  localStorage.removeItem(key)
  location.reload()
}
```

Этот сброс затрагивает ключ выбранного сценария и соответствующий mock-агрегат на открытом origin. Реальные сессии используют отдельный ключ.

## Подключение Core

```powershell
$env:VITE_API_MODE = 'real'
$env:VITE_API_BASE_URL = 'http://127.0.0.1:8000'
npm run dev
```

Core должен разрешать точный origin Vite по CORS. Режим real отправляет операции к Core и восстанавливает сохранённую анонимную сессию для этого адреса. При ответе 401 пользователь сам выбирает «Начать новую сессию». Для продакшен-сборки установите переменные перед `npm run build`. Требования W7 описаны в [отчёте реализации](docs/MVP_NEXT_WEB.md).

## Проверки

```powershell
npm run api:generate
npm run typecheck
npm run lint
npm run test
npm run build
```

## Демонстрационные фотографии

В заполненных MSW-сценариях используются локальные фотографии моделей. Исходные данные первого импорта загружаются из синтетических общих fixtures.

| Файл | Автор | Лицензия | Источник |
| --- | --- | --- | --- |
| `camry-xv50-silver.jpg`        | VistaSunset            | [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/)   | [Toyota Camry XV50](https://commons.wikimedia.org/wiki/File:2015_Toyota_Camry_Atara_S_Silver_Pearl.jpg)                               |
| `accord-ix.jpg`                | MooFridge              | [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/)   | [Honda Accord IX](https://commons.wikimedia.org/wiki/File:2016-2017_Honda_Accord_V6_Touring.jpg)                                      |
| `mazda6-gj.jpg`                | Tokumeigakarinoaoshima | [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/)   | [Mazda Atenza GJ, японская версия Mazda 6](<https://commons.wikimedia.org/wiki/File:Mazda_ATENZA_SEDAN_20S_PROACTIVE_(GJ)_front.JPG>) |
| `kia-optima-jf-2018.jpg` | Throwawayacc222 | [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) | [Kia Optima JF 2018](https://commons.wikimedia.org/wiki/File:2018_Kia_Optima_S_front.jpg) |
| `x-trail-t32.jpg`              | Tokumeigakarinoaoshima | [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/)   | [Nissan X-Trail T32](<https://commons.wikimedia.org/wiki/File:Silver_Nissan_X-TRAIL_20X_(T32)_front.JPG>)                             |
| `rav4-xa40.jpg`                | RL GNZLZ               | [CC BY-SA 2.0](https://creativecommons.org/licenses/by-sa/2.0/) | [Toyota RAV4 XA40](https://commons.wikimedia.org/wiki/File:Toyota_Rav4_2016.jpg)                                                      |
| `camry-xv50-white.jpg` | Throwawayacc222 | [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) | [Camry XV50 спереди](https://commons.wikimedia.org/wiki/File:2016_Toyota_Camry_Exclusive_white_front.jpg) |
| `camry-xv50-engine.jpg` | VistaSunset | [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) | [Моторный отсек Camry Atara S](https://commons.wikimedia.org/wiki/File:2AR-FE_2015_Toyota_Camry_Atara_S.jpg) |
| `accord-ix-side.jpg` | Dennis G. Jarvis | [CC BY-SA 2.0](https://creativecommons.org/licenses/by-sa/2.0/) | [Accord Touring сбоку](https://commons.wikimedia.org/wiki/File:2016_Honda_Accord_Touring.jpg) |
| `mazda6-gj-rear.jpg` | Tokumeigakarinoaoshima | [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) | [Mazda Atenza GJ сзади](https://commons.wikimedia.org/wiki/File:Mazda_ATENZA_SEDAN_20S_PROACTIVE%28GJ%29_rear.JPG) |
| `mazda6-gj-white.jpg` | Tokumeigakarinoaoshima | [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) | [Белая Mazda Atenza GJ спереди](https://commons.wikimedia.org/wiki/File:Mazda_ATENZA_SEDAN_25S_L_Package_%28GJ%29_front.JPG) |
| `x-trail-t32-rear.jpg` | Tokumeigakarinoaoshima | [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) | [X-Trail T32 сзади](https://commons.wikimedia.org/wiki/File:The_rearview_of_Nissan_X-TRAIL_20X_%28T32%29.JPG) |
| `x-trail-t32-interior.jpg` | TTTNIS | [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) | [Салон X-Trail T32](https://commons.wikimedia.org/wiki/File:Nissan_X-Trail_20X_X-Tremer_X_Emergency_Brake_Package_interior.jpg) |
| `rav4-xa40-rear.jpg` | MercurySable99 | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) | [RAV4 XLE сзади](https://commons.wikimedia.org/wiki/File:2016_Toyota_RAV4_XLE%2C_rear_left.jpg) |
| `rav4-xa40-interior.jpg` | Kickaffe (Mario von Berg) | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) | [Салон RAV4 Hybrid XA40](https://commons.wikimedia.org/wiki/File:2016_Toyota_RAV4_Hybrid_2.5_VVT-i_Innenraum_Cockpit_Interieur.jpg) |

## Экономика 2.0

В real-режиме Web применяет полный CarDetail из Backend. Скидка из несохранённого поля показывается предварительно. Для проверок формы и особых состояний mock-режим вычисляет ответы по векторам 2.0.0. При revision_conflict и replay_invalidated Web перечитывает сравнение и сохраняет черновик, пока автомобиль доступен в сессии. Новый ключ возникает только при новом явном действии.

Для совместной локальной приёмки подключайте Web к отдельному Backend 2.0.0 в режиме `demo` и задавайте точный origin Vite в `DROM_CORS_ORIGINS`, включая схему, адрес и порт. Получить пустую таблицу можно в новом профиле браузера. Для mock-проверок готовый набор открывается через npm run dev:economy. Используйте синтетические ссылки вида https://auto.drom.ru/demo/990000001.html через форму импорта. [Инструкция Backend](../backend/README.md) · [Контрольные векторы](../shared/proposals/negotiation-2.0.0/vectors.json)

При настройке production CSP согласованный список фото должен совпадать с Backend DROM_LISTINGS_PHOTO_HOSTS. При допуске всех трёх фотохостов добавьте в существующий img-src точные origins https://s12.auto.drom.ru, https://s31.auto.drom.ru и https://s.auto.drom.ru. Backend использует последний только для резервного og:image. Локальные синтетические фотографии берутся из public/demo/vehicles.
