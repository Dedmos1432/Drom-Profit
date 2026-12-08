# Drom Profit — D7.2. Production DNS и HTTPS

Приёмка 7 декабря 2026 года на VPS RuWeb, Debian 13.8. Публичный сертификат Let’s Encrypt выпущен. HTTPS проверен на временном Nginx и остановлен по завершении. На хосте остаются сертификат, firewall, Certbot с таймером, deploy hook и каталог ACME. Приложение, PostgreSQL и Redis не развёртывались. Миграций, запросов к Дрому и повторной перезагрузки не было. [Исходное состояние D7.1](production-vps-preparation-d71.md)

## DNS

| Проверка | Результат |
| --- | --- |
| Делегирование зоны `.ru` | `ns1.spaceweb.ru`, `ns2.spaceweb.ru`, `ns3.spaceweb.pro`, `ns4.spaceweb.pro` |
| Авторитетные DNS | Все четыре NS ответили авторитетно с serial SOA `2026120714` |
| Разрешение снаружи | Cloudflare `1.1.1.1`, Google `8.8.8.8` и Windows разрешили оба имени в `78.137.110.48` |
| Записи | A для `drom-profit.ru.` и `www.drom-profit.ru.`, TTL 600 на авторитетных NS. AAAA и CAA для обоих имён отсутствуют. CAA у `ru.` отсутствует |

Проверка выполнена через `dig +norecurse @a.dns.ripn.net drom-profit.ru NS`, запросы `SOA`, `NS`, `A`, `AAAA` и `CAA` к авторитетным и публичным резолверам и `Resolve-DnsName` с Windows. Канонический origin — `https://drom-profit.ru`. Имя `www` используется для перенаправления.

## Firewall

Сохранена таблица `inet drom_host` и её загрузка службой `drom-firewall.service`. Для публичного IPv4 добавлены только TCP `80/443` в `input`. В `forward` разрешены два новых потока с `eth0` в `drom-edge0` с DNAT и адресом назначения `10.224.41.2`. Исходный публичный адрес и порт проверяются по conntrack. Соответствия портов — `80 → 8080` и `443 → 8443`. Остальные входящие Docker-пробросы блокирует прежнее правило отбрасывания транзита. PostgreSQL, Redis, FastAPI и Docker API снаружи недоступны.

Владелец подтвердил доступность VNC. Перед `systemctl reload drom-firewall` сохранён исходный файл в `/srv/drom/ops/firewall-d71.nft`, проверен `nft -c -f` и запланирован откат через `systemd-run --on-active=4m`. Таймер отменён после независимого SSH-входа `dromops` с sudo. Временный Nginx подтвердил обе ветки DNAT по счётчикам nftables. После удаления стенда внешний TCP отвечает только на `22`, порты `80/443` разрешены firewall и свободны.

## Сертификат и HTTPS

`certbot 4.0.0` установлен из Debian trixie, пакеты `certbot` и `python3-certbot` версии `4.0.0-2+deb13u1`. Для единственного рабочего выпуска использован `certbot certonly --standalone --preferred-challenges http-01` с `--cert-name drom-profit.ru`, обоими `-d`, `--key-type rsa --rsa-key-size 2048 --preferred-chain 'ISRG Root X1'` и контактом владельца. Контакт аккаунта в репозиторий не добавлен. [Пакет Debian](https://packages.debian.org/trixie/certbot) · [HTTP-01](https://letsencrypt.org/docs/challenge-types/)

| Параметр | Результат |
| --- | --- |
| SAN | `drom-profit.ru`, `www.drom-profit.ru` |
| Эмитент и цепочка | Let’s Encrypt `YR2` → `Root YR` → `ISRG Root X1`. `openssl verify -show_chain -verify_hostname` подтвердил оба имени |
| Действует | С 2026-12-07 09:22:38 UTC до **2027-03-07 09:22:37 UTC** |
| HTTPS с Windows и VPS | `200` на основном origin. Проверка сертификатов включена, системное доверие прошло. TLS 1.2 и 1.3 приняты по отдельности |
| Редиректы | HTTP для обоих имён и HTTPS для `www` вернули `308` на основной HTTPS с сохранением пути и query |
| Host и SNI | Неизвестный Host вернул `421` по HTTP и HTTPS. Неизвестный SNI отклонён Windows и OpenSSL, отсутствие SNI отклонено OpenSSL. TLS alert `unrecognized_name (112)` |
| Webroot | Для обоих имён тестовый файл вернулся на HTTP `/.well-known/acme-challenge/`. Несуществующий файл вернул `404`. После проверки файл удалён |
| Изоляция | Временный Nginx вернул `404` на `/api/cars`. Из внешних проверенных портов во время стенда доступны только 22, 80 и 443. После `docker compose down` контейнеры и тома отсутствуют |
| Android | Цепочка завершается на системном `ISRG Root X1`, которому доверяют Android 7.1.1 и новее. Текущий `minSdk=26`. Проверку самого APK провести с R2 на D8 |
| HSTS | На стенде заголовок отсутствует. В production включить после проверки HTTPS и webroot-продления, без `preload` |

Стенд `drom-d72-probe` использовал закреплённый `nginx:1.28-alpine` из [Dockerfile Web](../deploy/Dockerfile.web). Только нейтральная страница, ACME и редиректы. Контейнер и сеть удалены. Неизменённый [production-шаблон Nginx](../deploy/nginx.conf) отдельно прошёл `nginx -t` с этим образом, реальным bind mount `/etc/drom-tls` и параметрами 80/443 в изолированном контейнере без сети. Синтаксическая проверка подтверждает совместимость mount и ключа. Для будущего production edge требуются обработчик ACME и HTTPS-vhost `www`. [Доверие Let’s Encrypt](https://letsencrypt.org/docs/certificate-compatibility/)

## Автоматическое продление

- Сейчас сохранён `authenticator = standalone`. `certbot.timer` включён и активен. Пакетный таймер использует 00:00 и 12:00 по времени VPS, случайную задержку до 12 часов и `Persistent=true`. Служба запускает `certbot -q renew --no-random-sleep-on-renew`. Её контрольный запуск завершился с `Result=success` и `ExecMainStatus=0`.
- `certbot renew --cert-name drom-profit.ru --dry-run --no-random-sleep-on-renew` прошёл в standalone при свободном 80. До D8 таймер сможет продлевать сертификат в этом режиме, пока DNS ведёт на VPS и порт 80 свободен. Установка HTTPS-соединений на 443 возобновится после запуска Nginx.
- `certbot renew --cert-name drom-profit.ru --dry-run --no-random-sleep-on-renew --webroot -w /srv/drom/ops/acme-webroot --run-deploy-hooks` прошёл через временный Nginx для обоих имён. Certbot использовал staging для ACME и действующий рабочий сертификат в deploy hook. Настройки lineage после dry-run остались в standalone.
- У production Nginx webroot ещё не принят. После запуска утверждённого edge проверьте HTTP-выдачу для обоих имён, затем выполните `certbot reconfigure --cert-name drom-profit.ru --webroot -w /srv/drom/ops/acme-webroot` и повторите `certbot renew --cert-name drom-profit.ru --dry-run --run-deploy-hooks`. Проверьте `authenticator = webroot`, вывод hook и публичную цепочку. При неуспешном переходе восстановите конфигурацию edge и оставьте 80 свободным для standalone до следующего согласованного окна. [Certbot renewal](https://eff-certbot.readthedocs.io/en/stable/using.html#renewing-certificates)

## Deploy hook и восстановление

Исходный lineage — `/etc/letsencrypt/live/drom-profit.ru`. На VPS установлен `/etc/letsencrypt/renewal-hooks/deploy/50-drom-tls`, `root:root 0750`. Целевой каталог `/srv/drom/ops/tls` имеет `root:root 0700`, файловая цепочка — `0644`, приватный ключ — `0600`. Nginx получает весь каталог через read-only bind в `/etc/drom-tls`. Ключ читает root-мастер. Подтверждено, что рабочий процесс запущен как `nginx` и отдельно прочитать ключ не может.

1. Hook обрабатывает только этот lineage и берёт `/srv/drom/ops/release.lock`. Проверяет срок, системное доверие и имена обоих доменов, полноту цепочки и совпадение открытого ключа сертификата с приватным ключом. Файлы новой пары записываются с закрытыми правами в `tls/pairs/`.
2. `fullchain.pem` и `privkey.pem` ссылаются через `current`, который меняется одним атомарным переименованием. При активном Nginx hook проверяет read-only mount и ограничен одним контейнером `nginx` утверждённого проекта `drom-production` или тестового `drom-d72-probe`. Выполняет `nginx -t`, `nginx -s reload` и проверяет цепочку и отпечаток с SNI на `10.224.41.2:8443`. При свободном 80 и отсутствии контейнера hook только обновляет пару. Последняя прежняя рабочая пара сохраняется через `previous`.
3. При ошибке hook возвращает `current` на прежнюю пару и повторяет проверку и reload. Это проверено ошибочной директивой только в конфигурации временного Nginx. `nginx -t` отказал, ссылка `current` восстановилась, старые workers продолжили отдавать HTTPS. После восстановления тестовой конфигурации проверка и HTTP 200 прошли.
4. Для диагностики проверьте `journalctl -u certbot.service`, `/var/log/letsencrypt/letsencrypt.log` и `readlink /srv/drom/ops/tls/{current,previous}`. При ручном восстановлении под `release.lock` проверьте срок и цепочку `previous/fullchain.pem`, создайте временную ссылку на эту пару в том же каталоге и замените `current` через `mv -Tf`. Проверьте `nginx -t`, выполните reload и проверьте публичный fingerprint. Резервную пару и действующий lineage храните до проверки снаружи.
5. Если доступ потерян после изменения firewall, через VNC проверьте частную копию D7.1 командой `nft -c -f /srv/drom/ops/firewall-d71.nft`. Восстановите её как `/etc/nftables.d/drom-host.nft`, сделайте `systemctl reload drom-firewall` и проверьте новый SSH-сеанс. После такого отката порт 80 снова закрыт. Восстановите правило D7.2 перед следующей попыткой HTTP-01.

## Ресурсы и следующие этапы

| Показатель | До | После удаления стенда |
| --- | ---: | ---: |
| MemAvailable | 626 МиБ | 579 МиБ |
| Использование swap | 268 КиБ из 1 ГиБ | 268 КиБ из 1 ГиБ |
| Свободно на ext4 | 15 208 МиБ | 15 190 МиБ |
| Системный журнал | 16 МиБ | 16 МиБ |
| Docker disk usage | 3 образа, 893,8 МБ, 0 контейнеров и томов | те же значения |

Набор работающих служб до и после совпал. `certbot.timer` — дополнительный таймер для одноразовой службы, отдельного фонового демона нет. Тариф сохранён. Полную нагрузочную приёмку D6 не повторяли.

- **D7.3.** Проверить внешнее хранилище, доставку зашифрованной копии и восстановление, а также доступ к резервной конфигурации TLS при потере VPS. [Процедура D5](production-backup-recovery.md)
- **D8.** Дождаться общей приёмки R4 и готовности R2. Установить утверждённые образы. В единственном production Nginx добавить read-only bind `/srv/drom/ops/acme-webroot → /var/www/acme`, HTTP route для challenge до редиректа и HTTPS redirect-vhost `www`. Сохранить production-ограничения API и внутренние сети. Подключить Nginx к edge с bridge `drom-edge0`, подсетью `10.224.41.0/28` и адресом `10.224.41.2`, заменить loopback-публикации на публичный IPv4 `80:8080` и `443:8443`, задать `DROM_PROD_HTTP_PORT=80` и `DROM_PROD_HTTPS_PORT=443`. После публичного smoke переключить lineage на webroot, подтвердить продление и включить HSTS. Провести закрытую приёмку APK до публичного запуска. Live остаётся закрытым до отдельного согласования IP и Redis authority. [Развёртывание](production-deployment.md) · [TLS](production-security.md) · [Redis](redis-operations.md)

Пример edge-overlay для D8 сверен с базовым Compose командой `docker compose config` на синтетических тегах и IP. Перед применением задайте `DROM_PROD_PUBLIC_IPV4`, оставив порт контейнера `8080/8443`. Базовый профиль проекта хранит свои закрытые loopback-привязки. Кандидат overlay сохраняет существующую внутреннюю сеть `app` и TLS-mount.

~~~yaml
services:
  nginx:
    ports: !override
      - "${DROM_PROD_PUBLIC_IPV4}:80:8080"
      - "${DROM_PROD_PUBLIC_IPV4}:443:8443"
    volumes:
      - type: bind
        source: /srv/drom/ops/acme-webroot
        target: /var/www/acme
        read_only: true
        bind:
          create_host_path: false
    networks:
      edge:
        ipv4_address: 10.224.41.2
networks:
  edge:
    driver: bridge
    driver_opts:
      com.docker.network.bridge.name: drom-edge0
    ipam:
      config:
        - subnet: 10.224.41.0/28
~~~
