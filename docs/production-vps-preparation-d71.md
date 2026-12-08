# Drom Profit — D7.1. Подготовка production VPS

Приёмка 7 декабря 2026 года. Проверка Compose выполнена на `91f6d0cbe1f16ba3273705fb3360bbd36a3094e1`, функциональный кандидат `3fe201bf4fa746571109b00e2bb86196043a02be`. OpenAPI 2.1.0 и Alembic `0006_product_analytics` относятся к кандидату. На VPS подготовлен хост с Docker и тремя образами по digest. На сервере ноль контейнеров и томов. Выпуск, production-секреты, DNS, TLS и допуск Live остаются для следующих этапов.

## Приёмка

| Проверка | Результат |
| --- | --- |
| ОС | Debian 13.8 amd64, новое ядро `6.12.118+deb13-amd64` фактически загружено после одной согласованной перезагрузки. План Debian включал 129 обновлений и одно новое ядро. После завершения `dpkg --audit` пуст, симуляция APT показывает 0 ожидающих обновлений. |
| SSH | Отпечаток ED25519 независимо сверен через VNC RuWeb. Проверены независимые подключения по публичному ключу `dromops` и `sudo -n id -u`. Новые root-сессии отвергаются. Парольный и keyboard-interactive вход отключены. |
| Сеть | На хосте слушает TCP 22. Внешняя IPv4-проверка подтвердила 22 и закрытые 80/443, 2375/2376, 5432, 6379, 8000, 8080/8081, 8443 и 9090. Глобального IPv6-адреса на VPS нет. |
| Docker | Engine/CLI 29.10.1, Compose v5.8.1 и containerd 2.4.2 соответствуют D6. Драйверы `systemd / cgroup v2`, `overlayfs` и `local`. Docker и containerd стартовали автоматически. API доступен только на локальном Unix-сокете. |
| Docker smoke | Nginx из закреплённого базового образа отдал 200 на loopback. С Windows проброс на тестовом порту 18080 был недоступен. Три пакета дошли до Docker DNAT, и три пакета отбросила цепочка `inet drom_host forward`. Временный контейнер и сеть удалены. |
| Compose | `docker compose config` прошёл для кандидата и отдельно для overlay с фиктивным именем внешней сети. Базовый профиль содержит только loopback-порты Nginx, внутренние сети приложения и закрытый режим demo. Overlay распознаёт `gw_priority`. Образы Nginx, PostgreSQL и Redis скачаны для linux/amd64. |
| RAM и swap | 1 vCPU, 967 МиБ RAM. Доступно 731 МиБ до работ, 669 МиБ после перезагрузки и 624 МиБ в итоговом замере после загрузки образов. `/swapfile` 1 ГиБ подключился из `/etc/fstab`, итоговое использование 268 КиБ. `vm.swappiness=60`. |
| Диск и журналы | ext4, из примерно 20 ГиБ сначала свободно 17 ГиБ, в конце 15 208 МиБ при 21% использования файловой системы. Системный журнал занял 16 МиБ. Docker показал три образа суммарно 893,8 МБ и пустой кеш сборки. |
| Время и службы | `NTPSynchronized=yes`, `Europe/Moscow`, `systemctl is-system-running` → `running`, 0 упавших служб. В журнале загрузки генератор SSH сообщил об отсутствии AF_VSOCK CID. Обычный SSH на TCP 22 работает. |
| Границы этапа | Подготовка ограничена хостом и проверкой инфраструктуры. Тест использовал закреплённый Nginx и Docker Hub. Запросов к Дрому и подключения к Redis authority не было. |

D6 подтвердил стартовый тариф для одного активного участника demo-пилота. Повторите ресурсную приёмку с утверждённым релизом на этом VPS. [D6](production-load-acceptance-d6.md) · [R4-Analytics](product-analytics.md)

## Доступ с Windows и восстановление

Подставьте фактический IPv4 в `$VpsIPv4` и локальный путь к ключу в `$VpsKey`. Сначала сверьте ED25519 отпечаток команды `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` в VNC с сохранённым отпечатком Windows. При расхождении отложите подключение до выяснения причины.

~~~powershell
ssh-keygen.exe -F $VpsIPv4 | ssh-keygen.exe -lf -
Get-Service ssh-agent
ssh-add.exe -l
ssh.exe -o StrictHostKeyChecking=yes -o HostKeyAlgorithms=ssh-ed25519 -o IdentitiesOnly=yes -i $VpsKey "dromops@$VpsIPv4"
~~~

Если Agent остановлен, в PowerShell с повышенными правами выполните `Set-Service ssh-agent -StartupType Manual` и `Start-Service ssh-agent`. В обычной сессии выполните `ssh-add.exe $VpsKey` и введите парольную фразу в запросе OpenSSH. В новом SSH-сеансе проверьте `id` и `sudo -n id -u`. `dromops` имеет согласованный `NOPASSWD: ALL` и состоит только в собственной группе. Владение его SSH-ключом даёт возможность получить полный root через sudo. Домашний каталог имеет права `0750`, `.ssh` — `0700`, `authorized_keys` — `0600`.

Если SSH недоступен, войдите через VNC RuWeb с консольным доступом администратора и проверьте `ip -br addr`, `ip route`, `sshd -t`, `sshd -T`, `systemctl status ssh drom-firewall` и `nft list table inet drom_host`.

- При ошибке SSH восстановите владельца и права `/home/dromops/.ssh/authorized_keys`. Сверьте его отпечаток через `ssh-keygen -lf`. При необходимости временно замените `PermitRootLogin no` на `PermitRootLogin prohibit-password` в `/etc/ssh/sshd_config.d/00-drom-ops.conf`. Проверьте `sshd -t`, затем выполните `systemctl reload ssh`. Восстановите `PermitRootLogin no` после повторной проверки `dromops`. Парольную аутентификацию держите выключенной.
- При ошибке firewall в VNC проверьте `nft -c -f /etc/nftables.d/drom-host.nft`. В крайнем случае остановите `docker.socket` и `docker.service` и временно снимите только собственную таблицу командой `nft destroy table inet drom_host`. Исправьте файл и выполните `systemctl reload drom-firewall` или `systemctl start drom-firewall` для неактивной службы. Проверьте SSH и внешние порты перед запуском Docker.
- При ошибке загрузки выберите прежнее ядро в расширенных параметрах GRUB из VNC. Если меню недоступно, используйте режим восстановления провайдера и проверьте разметку и загрузочный диск перед восстановлением GRUB. Копии исходной загрузочной области и таблицы разделов хранятся на VPS в частном каталоге root.

## Воспроизведение настройки

1. Снимите `hostnamectl`, `uname`, `lscpu`, `free`, `df`, `swapon`, `findmnt --fstab -t swap`, `ip -br addr`, `ip -4 route`, `ip -6 route`, `getent ahostsv4`, `ss -lntup`, `nft list ruleset`, `sshd -T`, `systemctl --failed`, `systemctl list-timers --all`, список cron и `journalctl --disk-usage`. Проверьте APT sources, настройки автоматического обновления, `timedatectl` и `stat -fc %T /sys/fs/cgroup`.
2. Выполните `apt-get update` и проверьте `apt-get -s -V dist-upgrade`. После проверки плана примените `apt-get -y --no-remove -o Dpkg::Options::=--force-confold dist-upgrade` из официальных Debian `trixie`, `trixie-updates` и `trixie-security`. На этом VPS пакет GRUB ссылался на отсутствующий `/dev/vda`. Перед исправлением подтвердили BIOS, корень `/dev/sda1`, DOS-разметку, безопасную границу первого раздела и `grub-probe --target=disk /boot/grub` → `/dev/sda`. Сохранили первый МиБ диска и вывод `sfdisk --dump`, обновили `grub-pc/install_devices` через `debconf-set-selections`, выполнили `dpkg --configure -a` и сверили таблицу разделов. Перед перезагрузкой проверили `apt-get check`, `dpkg --audit`, `grub-script-check /boot/grub/grub.cfg`, наличие ядра и initrd. Журнал обновления хранится в `/var/log/drom-d71-debian-upgrade.log` с правами `0600`.
3. Создайте `dromops` через `useradd --create-home --user-group --shell /bin/bash dromops`. Установите только проверенный публичный ключ. Согласованное правило в `/etc/sudoers.d/90-dromops` с правами `0440` — `dromops ALL=(ALL:ALL) NOPASSWD: ALL`. Выполните `visudo -c` и независимо проверьте SSH и sudo до правки sshd.
4. Создайте `/etc/ssh/sshd_config.d/00-drom-ops.conf` с `PubkeyAuthentication yes`, `PasswordAuthentication no`, `KbdInteractiveAuthentication no` и `PermitRootLogin no`. До правки запланируйте временный откат через `systemd-run --on-active=4m`, который убирает новый drop-in, проверяет `sshd -t` и перезагружает конфигурацию. Перед `systemctl reload ssh` проверьте `sshd -t` и `sshd -T -C` для обоих пользователей. Держите исходную сессию открытой. Отменяйте таймер после новой успешной сессии `dromops` с sudo и отказа новой сессии root.
5. Собственную таблицу firewall применяйте через `/etc/nftables.d/drom-host.nft`. `nft -c -f` проверяет синтаксис. До первого применения запланируйте `systemd-run --on-active=4m /usr/sbin/nft destroy table inet drom_host`. После внешней проверки включите автозапуск `systemctl enable --now drom-firewall.service` и остановите таймер. `drom-firewall.service` загружает файл через `nft -f` и выполняет атомарный reload своей таблицы. Служба запускается после локальных файловых систем и загрузки модулей, перед `network-pre.target` и Docker. `/etc/systemd/system/docker.service.d/10-drom-firewall.conf` задаёт `Requires=` и `After=` для неё. На этом VPS `ifupdown` уже поднимал `eth0`, а `systemd-networkd-wait-online` ждал неуправляемый интерфейс. Отключили только лишний wait-online unit и сняли его failed-статус. После перезагрузки проверили маршрут, доступ и службы.
6. Добавьте подписанный APT-источник Docker `trixie/stable amd64` в `/etc/apt/sources.list.d/docker.sources` с `Signed-By: /etc/apt/keyrings/docker.asc`. Ключ получен с `https://download.docker.com/linux/debian/gpg`. Команды установки приведены ниже. На VPS сборка образов отложена до этапа доставки готовых артефактов. Журнал установки — `/var/log/drom-d71-docker-install.log` с правами `0600`. [Docker для Debian](https://docs.docker.com/engine/install/debian/)
7. Перезагружайте VPS после согласования окна, проверки VNC, нового входа `dromops` с sudo, firewall и GRUB. После загрузки выполните `uname -r`, `swapon --show`, `systemctl is-enabled` и `systemctl is-active` для `ssh`, `drom-firewall`, `docker` и `containerd`, `nft list table inet drom_host`, `systemctl --failed`, `timedatectl`, `free -m` и `df -BM /`. Повторите внешнюю проверку портов.
8. Запустите `docker compose config --quiet` для production Compose с временными фиктивными путями и тегами. Для проверки overlay добавьте второй `-f` и фиктивное имя внешней сети. Используйте `docker pull --platform linux/amd64` с digest из Compose и Dockerfile. Для smoke поднимите только временный Nginx с loopback-портом и контролируемым тестовым пробросом под действующим firewall. Проверьте HTTP с VPS, недоступность проброса снаружи и счётчики `iptables -t nat -nvxL DOCKER` и `nft list chain inet drom_host forward`. Удалите только тестовый контейнер и его сеть. Проверьте `docker ps -a`, `docker volume ls` и `docker system df`.

Собственная таблица принимает новые SSH-подключения с публичного интерфейса и блокирует входящий транзит через него, включая пробросы Docker после DNAT. [Docker и фильтрация портов](https://docs.docker.com/engine/network/packet-filtering-firewalls/)

~~~nft
destroy table inet drom_host
table inet drom_host {
  chain input {
    type filter hook input priority -10; policy drop;
    iifname "lo" accept
    ct state invalid drop
    ct state established,related accept
    ip protocol icmp accept
    meta l4proto ipv6-icmp accept
    iifname "eth0" tcp dport 22 ct state new counter accept
    counter drop
  }
  chain forward {
    type filter hook forward priority -10; policy accept;
    iifname "eth0" ct state established,related accept
    iifname "eth0" counter drop
  }
}
~~~

В `/etc/docker/daemon.json` заданы `"firewall-backend": "iptables"` и `"log-driver": "local"` с `"max-size": "10m"`, `"max-file": "3"`. В `/etc/systemd/journald.conf.d/60-drom-vps.conf` заданы `Storage=persistent`, `SystemMaxUse=200M`, `SystemKeepFree=2G` и `RuntimeMaxUse=32M`. Применены `systemctl restart systemd-journald` и `journalctl --flush`, без ручной очистки журналов. [Docker local logging](https://docs.docker.com/engine/logging/drivers/local/)

~~~sh
apt-cache madison docker-ce docker-ce-cli containerd.io docker-compose-plugin
apt-get -s --no-install-recommends --no-remove install \
  'docker-ce=5:29.10.1-1~debian.13~trixie' 'docker-ce-cli=5:29.10.1-1~debian.13~trixie' \
  'containerd.io=2.4.2-4~debian.13~trixie' 'docker-compose-plugin=5.8.1-1~debian.13~trixie'
apt-get -y --no-install-recommends --no-remove install \
  'docker-ce=5:29.10.1-1~debian.13~trixie' 'docker-ce-cli=5:29.10.1-1~debian.13~trixie' \
  'containerd.io=2.4.2-4~debian.13~trixie' 'docker-compose-plugin=5.8.1-1~debian.13~trixie'
dockerd --validate --config-file=/etc/docker/daemon.json
docker version
docker compose version
docker info
~~~

APT дополнительно установил `iptables`, `libip4tc2` и `libip6tc2` версии `1.8.11-2`, `libnetfilter-conntrack3 1.1.0-1` и `libnfnetlink0 1.0.2-3`. После обновления основные системные пакеты — `openssh-server 1:10.0p1-7+deb13u4`, `sudo 1.9.16p2-3+deb13u5`, `systemd 257.13-1~deb13u1`, `openssl 3.5.10-1~deb13u1` и `grub-pc 2.12-9+deb13u4`. Старые ядра сохранены для восстановления.

Таймеры `apt-daily` и `apt-daily-upgrade` активны, пакет `unattended-upgrades 2.12` установлен, периодическое применение обновлений явно не включено. Для пилота подходит ежедневная проверка и автоматическое применение только из `Debian-Security` с `Unattended-Upgrade::Automatic-Reboot "false";`, уведомлением оператора и согласованной ручной перезагрузкой. Сначала проверьте эффективные Origins-Pattern и `unattended-upgrade --dry-run`. В D7.1 сохранена исходная политика APT. [Обновления Debian](https://www.debian.org/security/)

## Каталоги и эксплуатация

`/srv/drom` и `/srv/drom/releases` имеют `root:root 0755`. `/srv/drom/ops` и подкаталоги `secrets`, `tls`, `diagnostics`, `backups` и `logs` имеют `root:root 0700`. Будущий `/srv/drom/current` указывает на принятый релиз. Файл `compose.env`, `release.lock` и метаданные выпуска относятся к `/srv/drom/ops`. Сейчас каталоги пустые. Для запуска применяются проверенные настройки D4/D6 — пул PostgreSQL 3+1, 128 МБ `shared_buffers`, один Uvicorn, один Nginx worker, Redis `maxmemory 64mb` и лимит 192 МиБ, ротация контейнерных логов. Отдельных сервисов мониторинга или аналитики не добавлено. [Развёртывание](production-deployment.md) · [Ресурсы D4](production-resources-d4.md) · [Redis](redis-operations.md)

Перед выпуском подтвердите внешний каталог резервного копирования, проверку получателя и восстановление из перенесённой копии. Для копий D5 требуется `age`. Ключ расшифрования хранится у оператора. Приёмку внешнего монтажа проведите с `--mount-point` до установки расписания резервирования. Для технического мониторинга используйте существующий `diagnostics.py` с тем же каталогом ops и его `diagnostics`. [Резервное копирование D5](production-backup-recovery.md) · [Мониторинг](production-monitoring.md)

## DNS на SpaceWeb

После регистрации и подтверждения владения откройте «Мои домены» → `drom-profit.ru` → «DNS». Проверьте, где делегирована зона. В авторитетной зоне создайте или обновите одну A-запись корня `drom-profit.ru.` (имя `@`, если редактор использует относительные имена) на публичный IPv4 VPS. Сохраните остальные записи зоны. AAAA добавляйте после проверки публичного IPv6, маршрута и firewall. Сверьте результат на авторитетных NS и независимом рекурсивном резолвере, например `Resolve-DnsName drom-profit.ru -Type A -Server 1.1.1.1`. Начните ACME после того, как публичный DNS показывает ожидаемый адрес. [Редактирование DNS-зоны SpaceWeb](https://help.sweb.ru/redaktirovanie-dns-zony_63.html)

## D7.2

1. После подтверждения DNS выделите окно для портов 80/443. В существующей таблице firewall разрешите только требуемые порты и проверьте их снаружи. Если вход перенаправляется в контейнер, отдельно проверьте DNAT и допуск в `forward` только до утверждённого Nginx edge. Внутренние порты остаются закрыты.
2. Первый ACME HTTP-01 возможен через Certbot standalone на свободном 80. Для продления используйте webroot по `/.well-known/acme-challenge/` и существующий read-only mount `/etc/drom-tls`. Проверьте SAN, цепочку, HTTP-редирект, `nginx -t`, обработку обновлённой пары и `certbot renew --dry-run`. Включите HSTS после публичной проверки HTTPS и продления. [Процедура TLS](production-security.md)
3. Подтвердите резервирование и готовность согласованного релиза до D8. Для Live нужен отдельный допуск IP VPS, согласованная сеть и Redis authority с проверкой на каждый HTTP hop. До согласования действует базовый Compose в режиме demo и без egress-overlay. [Redis operations](redis-operations.md)
