#!/bin/sh
set -e

NFT_BIN=$(command -v xtables-nft-multi || echo "/sbin/xtables-nft-multi")
for cmd in iptables iptables-save iptables-restore ip6tables ip6tables-save ip6tables-restore; do
    ln -sf "$NFT_BIN" "/sbin/${cmd}"
    ln -sf "$NFT_BIN" "/usr/sbin/${cmd}"
done

CONFIG_PATH=/data/options.json

USERNAME=$(jq -r '.username // "admin"' "$CONFIG_PATH")
[ -z "$USERNAME" ] && USERNAME="admin"

WG_HOST=$(jq -r '.wg_host // empty' "$CONFIG_PATH")
PASSWORD=$(jq -r '.password // empty' "$CONFIG_PATH")
WG_PORT=$(jq -r '.wg_port // 51820' "$CONFIG_PATH")
WG_DEFAULT_DNS=$(jq -r '.wg_default_dns // "1.1.1.1"' "$CONFIG_PATH")
WG_DEFAULT_ADDRESS=$(jq -r '.wg_default_address // "10.8.0.x"' "$CONFIG_PATH")
WG_DEFAULT_IPV6_ADDRESS=$(jq -r '.wg_default_ipv6_address // "fdcc:ad94:bacf:61a4::cafe:0/112"' "$CONFIG_PATH")
WG_ALLOWED_IPS=$(jq -r '.wg_allowed_ips // "0.0.0.0/0, ::/0"' "$CONFIG_PATH")
RESET_DATA=$(jq -r '.reset_data // false' "$CONFIG_PATH")

if [ -z "$WG_HOST" ]; then
    echo "[ERROR] Параметр wg_host не задан в настройках аддона!"
    exit 1
fi

DEFAULT_IFACE=$(ip route show default 2>/dev/null | awk '/default/ {print $5; exit}')
[ -z "$DEFAULT_IFACE" ] && DEFAULT_IFACE="eth0"
echo "[INFO] Используется сетевой интерфейс: $DEFAULT_IFACE"

# IPv6 forwarding must be enabled in the network namespace where wg0 lives.
# In Home Assistant bridge-mode add-ons /proc/sys can be read-only; in that
# case setting sysctls here cannot work. The add-on must use host networking
# (configured in config.yaml) so it shares the host's already-enabled forwarding.
if command -v sysctl >/dev/null 2>&1; then
    sysctl -w net.ipv4.ip_forward=1 >/dev/null 2>&1 || \
        echo "[WARN] Не удалось включить IPv4 forwarding."
    sysctl -w net.ipv6.conf.all.disable_ipv6=0 >/dev/null 2>&1 || true
    sysctl -w net.ipv6.conf.default.disable_ipv6=0 >/dev/null 2>&1 || true
    sysctl -w net.ipv6.conf.all.forwarding=1 >/dev/null 2>&1 || true
    sysctl -w net.ipv6.conf.default.forwarding=1 >/dev/null 2>&1 || true

    IPV6_FORWARDING=$(sysctl -n net.ipv6.conf.all.forwarding 2>/dev/null || echo 0)
    IPV6_DEFAULT_FORWARDING=$(sysctl -n net.ipv6.conf.default.forwarding 2>/dev/null || echo 0)
    if [ "$IPV6_FORWARDING" = "1" ] && [ "$IPV6_DEFAULT_FORWARDING" = "1" ]; then
        echo "[INFO] IPv6 forwarding подтверждён: all=1, default=1."
    else
        echo "[ERROR] IPv6 forwarding недоступен (all=$IPV6_FORWARDING, default=$IPV6_DEFAULT_FORWARDING)."
        echo "[ERROR] В bridge-режиме Home Assistant запись в /proc/sys может быть запрещена."
        echo "[ERROR] Включите host_network: true в конфигурации аддона и убедитесь, что IPv6 forwarding включён на хосте."
        echo "[WARN] IPv6-трафик клиентов через VPN в текущем сетевом режиме работать не будет."
    fi
else
    echo "[ERROR] sysctl не найден; невозможно проверить IPv6 forwarding."
fi

rm -rf /var/run/amneziawg/* /var/run/wireguard/*
ip link del dev wg0 2>/dev/null || true

WG_DIR="/etc/wireguard"
mkdir -p "$WG_DIR"

RESET_MARKER="$WG_DIR/.reset_data_applied"
if [ "$RESET_DATA" = "true" ]; then
    if [ ! -f "$RESET_MARKER" ]; then
        echo "[WARN] Однократный сброс конфигураций и базы данных..."
        find "$WG_DIR" -mindepth 1 -maxdepth 1 ! -name '.reset_data_applied' -exec rm -rf -- {} +
        touch "$RESET_MARKER"
    else
        echo "[INFO] Сброс уже выполнен; повторное удаление данных пропущено."
    fi
else
    rm -f "$RESET_MARKER"
fi

if [ -f "$WG_DIR/wg0.conf" ]; then
    sed -i "s/-o enp2s0/-o ${DEFAULT_IFACE}/g; s/-o eth0/-o ${DEFAULT_IFACE}/g" "$WG_DIR/wg0.conf"
fi

ethtool -K "$DEFAULT_IFACE" tx off rx off >/dev/null 2>&1 || true

case "$WG_DEFAULT_ADDRESS" in
    *".x")
        WG_SUBNET="$(printf '%s\n' "$WG_DEFAULT_ADDRESS" | sed 's/\.x$/.0\/24/')"
        ;;
    */*)
        WG_SUBNET="$WG_DEFAULT_ADDRESS"
        ;;
    *)
        echo "[ERROR] wg_default_address должен быть формата 10.8.0.x или CIDR, например 10.8.0.0/24."
        exit 1
        ;;
esac

if ! printf '%s\n' "$WG_SUBNET" | awk -F'[/ .]' '
    NF == 5 && $1 ~ /^[0-9]+$/ && $2 ~ /^[0-9]+$/ &&
    $3 ~ /^[0-9]+$/ && $4 ~ /^[0-9]+$/ && $5 ~ /^[0-9]+$/ &&
    $1 <= 255 && $2 <= 255 && $3 <= 255 && $4 <= 255 && $5 <= 32 { valid=1 }
    END { exit !valid }
'; then
    echo "[ERROR] Некорректная IPv4-подсеть wg_default_address: $WG_DEFAULT_ADDRESS"
    exit 1
fi

iptables -C FORWARD -i wg0 -j ACCEPT 2>/dev/null || iptables -I FORWARD 1 -i wg0 -j ACCEPT
iptables -C FORWARD -o wg0 -j ACCEPT 2>/dev/null || iptables -I FORWARD 1 -o wg0 -j ACCEPT
iptables -t nat -C POSTROUTING -s "$WG_SUBNET" -o "$DEFAULT_IFACE" -j MASQUERADE 2>/dev/null || \
iptables -t nat -A POSTROUTING -s "$WG_SUBNET" -o "$DEFAULT_IFACE" -j MASQUERADE

mkdir -p /run/nginx /etc/nginx/http.d

INGRESS_ENTRY=""
if [ -n "${SUPERVISOR_TOKEN}" ]; then
    INGRESS_ENTRY=$(wget -qO- \
        --header="Authorization: Bearer ${SUPERVISOR_TOKEN}" \
        http://supervisor/addons/self/info 2>/dev/null | \
        jq --raw-output '.data.ingress_entry // empty')
fi

if [ -n "${INGRESS_ENTRY}" ]; then
    export NUXT_APP_BASE_URL="${INGRESS_ENTRY}/"

    cat > /etc/nginx/nginx.conf << EOF
worker_processes auto;
error_log /dev/stderr warn;
pid /var/run/nginx.pid;

events { worker_connections 1024; }

http {
    include      /etc/nginx/mime.types;
    default_type application/octet-stream;
    sendfile     on;
    keepalive_timeout 65;

    map \$http_upgrade \$connection_upgrade {
        default upgrade;
        ''      close;
    }

    # Прокси для Home Assistant Ingress
    server {
        listen 51823 default_server;

        location / {
            rewrite ^(.*)\$ ${INGRESS_ENTRY}\$1 break;
            proxy_pass         http://127.0.0.1:51822;
            proxy_http_version 1.1;
            proxy_buffering    off;
            proxy_set_header   Upgrade           \$http_upgrade;
            proxy_set_header   Connection        \$connection_upgrade;
            proxy_set_header   Host              localhost:51822;
            proxy_set_header   X-Real-IP         \$remote_addr;
            proxy_set_header   X-Forwarded-For   \$proxy_add_x_forwarded_for;
            proxy_set_header   X-Forwarded-Proto https;
            proxy_cookie_path  / "/; Secure; SameSite=None";
            proxy_read_timeout  3600;
            proxy_send_timeout  3600;
        }
    }

    server {
        listen 51821 default_server;

        location / {
            rewrite ^(.*)\$ ${INGRESS_ENTRY}\$1 break;
            proxy_pass         http://127.0.0.1:51822;
            proxy_http_version 1.1;
            proxy_buffering    off;
            proxy_set_header   Upgrade           \$http_upgrade;
            proxy_set_header   Connection        \$connection_upgrade;
            proxy_set_header   Host              localhost:51822;
            proxy_set_header   X-Real-IP         \$remote_addr;
            proxy_set_header   X-Forwarded-For   \$proxy_add_x_forwarded_for;
            proxy_set_header   X-Forwarded-Proto \$scheme;
            proxy_read_timeout  3600;
            proxy_send_timeout  3600;
            proxy_set_header   Accept-Encoding   "";
            sub_filter         '${INGRESS_ENTRY}/' '/';
            sub_filter_types   application/javascript text/javascript application/json text/css;
            sub_filter_once    off;
            proxy_redirect     ${INGRESS_ENTRY}/ /;
        }
    }
}
EOF
else
    cat > /etc/nginx/nginx.conf << 'EOF'
worker_processes auto;
error_log /dev/stderr warn;
pid /var/run/nginx.pid;

events { worker_connections 1024; }

http {
    include      /etc/nginx/mime.types;
    default_type application/octet-stream;
    sendfile     on;
    keepalive_timeout 65;

    map $http_upgrade $connection_upgrade {
        default upgrade;
        ''      close;
    }

    server {
        listen 51823 default_server;
        location / {
            proxy_pass         http://127.0.0.1:51822;
            proxy_http_version 1.1;
            proxy_buffering    off;
            proxy_set_header   Upgrade           $http_upgrade;
            proxy_set_header   Connection        $connection_upgrade;
            proxy_set_header   Host              localhost:51822;
            proxy_set_header   X-Real-IP         $remote_addr;
            proxy_set_header   X-Forwarded-For   $proxy_add_x_forwarded_for;
            proxy_set_header   X-Forwarded-Proto $scheme;
            proxy_read_timeout  3600;
            proxy_send_timeout  3600;
        }
    }

    server {
        listen 51821 default_server;
        location / {
            proxy_pass         http://127.0.0.1:51822;
            proxy_http_version 1.1;
            proxy_buffering    off;
            proxy_set_header   Upgrade           $http_upgrade;
            proxy_set_header   Connection        $connection_upgrade;
            proxy_set_header   Host              localhost:51822;
            proxy_set_header   X-Real-IP         $remote_addr;
            proxy_set_header   X-Forwarded-For   $proxy_add_x_forwarded_for;
            proxy_set_header   X-Forwarded-Proto $scheme;
            proxy_read_timeout  3600;
            proxy_send_timeout  3600;
        }
    }
}
EOF
fi

export PORT="51822"
export HOST="0.0.0.0"
export INSECURE="true"
export WG_PATH="$WG_DIR"
export WG_DEVICE="$DEFAULT_IFACE"
export EXPERIMENTAL_AWG="true"
export OVERRIDE_AUTO_AWG="awg"
export UI_SHOW_UPDATE="false"
export WG_QUICK_USERSPACE_IMPLEMENTATION="amneziawg-go"
export DISABLE_IPV6="false"

if [ -f "$WG_DIR/wg-easy.db" ]; then
    echo "[INFO] Найдена существующая база wg-easy.db; параметры первоначальной настройки (включая wg_host) повторно не применяются."
    echo "[INFO] Чтобы изменить адрес, используемый клиентскими конфигурациями, проверьте Admin → Settings в веб-интерфейсе."
fi

if [ ! -f "$WG_DIR/wg-easy.db" ] && [ -n "$PASSWORD" ]; then
    export INIT_ENABLED="true"
    export INIT_USERNAME="$USERNAME"
    export INIT_PASSWORD="$PASSWORD"
    export INIT_HOST="$WG_HOST"
    export INIT_PORT="$WG_PORT"
    export INIT_DNS="$WG_DEFAULT_DNS"
    export INIT_IPV4_CIDR="$WG_SUBNET"
    # wg-easy requires IPv4 and IPv6 CIDRs together during unattended setup.
    export INIT_IPV6_CIDR="$WG_DEFAULT_IPV6_ADDRESS"
    export INIT_ALLOWED_IPS="$WG_ALLOWED_IPS"
fi
unset PASSWORD

if nginx -t; then
    nginx
else
    echo "[WARN] Ошибка конфигурации Nginx"
fi

cd /app
if [ -f /app/server/index.mjs ]; then
    exec node /app/server/index.mjs
else
    exec node server.js
fi
