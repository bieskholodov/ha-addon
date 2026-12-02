#!/bin/sh
set -e

NFT_BIN=$(command -v xtables-nft-multi || echo "/sbin/xtables-nft-multi")
for cmd in iptables iptables-save iptables-restore ip6tables ip6tables-save ip6tables-restore; do
    ln -sf "$NFT_BIN" "/sbin/${cmd}"
    ln -sf "$NFT_BIN" "/usr/sbin/${cmd}"
done

CONFIG_PATH=/data/options.json

WG_HOST=$(jq -r '.wg_host // empty' "$CONFIG_PATH")
PASSWORD=$(jq -r '.password // empty' "$CONFIG_PATH")
WG_PORT=$(jq -r '.wg_port // 51820' "$CONFIG_PATH")
LANG_UI=$(jq -r '.lang // "ru"' "$CONFIG_PATH")
WG_DEFAULT_DNS=$(jq -r '.wg_default_dns // "1.1.1.1"' "$CONFIG_PATH")
WG_DEFAULT_ADDRESS=$(jq -r '.wg_default_address // "10.8.0.x"' "$CONFIG_PATH")
WG_ALLOWED_IPS=$(jq -r '.wg_allowed_ips // "0.0.0.0/0"' "$CONFIG_PATH")
RESET_DATA=$(jq -r '.reset_data // false' "$CONFIG_PATH")

if [ -z "$WG_HOST" ]; then
    echo "[ERROR] Параметр wg_host не задан в настройках аддона!"
    exit 1
fi

if [ "$RESET_DATA" = "true" ]; then
    rm -rf /etc/wireguard/wg0.conf /etc/wireguard/wg0.json /etc/wireguard/wg-easy.db
fi

if [ -f /etc/wireguard/wg0.conf ]; then
    sed -i 's/-o enp2s0/-o eth0/g' /etc/wireguard/wg0.conf
fi

ethtool -K eth0 tx off rx off >/dev/null 2>&1 || true

# Вычисляем подсеть из wg_default_address (например, 10.8.0.x -> 10.8.0.0/24)
WG_SUBNET=$(echo "$WG_DEFAULT_ADDRESS" | sed 's/\.x$/\.0\/24/')

iptables -C FORWARD -i wg0 -j ACCEPT 2>/dev/null || iptables -I FORWARD 1 -i wg0 -j ACCEPT
iptables -C FORWARD -o wg0 -j ACCEPT 2>/dev/null || iptables -I FORWARD 1 -o wg0 -j ACCEPT
iptables -t nat -C POSTROUTING -s "$WG_SUBNET" -o eth0 -j MASQUERADE 2>/dev/null || \
iptables -t nat -A POSTROUTING -s "$WG_SUBNET" -o eth0 -j MASQUERADE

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
user nginx;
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

    server {
        listen 8099 default_server;
        location / {
            proxy_pass         http://127.0.0.1:51822;
            proxy_http_version 1.1;
            proxy_buffering    off;
            proxy_set_header   Upgrade           \$http_upgrade;
            proxy_set_header   Connection        \$connection_upgrade;
            proxy_set_header   Host              \$http_host;
            proxy_set_header   X-Real-IP         \$remote_addr;
            proxy_set_header   X-Forwarded-For   \$proxy_add_x_forwarded_for;
            proxy_set_header   X-Forwarded-Proto \$scheme;
            proxy_set_header   X-Ingress-Path    ${INGRESS_ENTRY};
            proxy_set_header   Accept-Encoding   "";

            proxy_hide_header  Content-Security-Policy;
            proxy_hide_header  X-Frame-Options;

            sub_filter         'href="/' 'href="${INGRESS_ENTRY}/';
            sub_filter         'src="/'  'src="${INGRESS_ENTRY}/';
            sub_filter         'action="/' 'action="${INGRESS_ENTRY}/';
            sub_filter         '"/api/' '"${INGRESS_ENTRY}/api/';
            sub_filter         '\`/api/' '\`${INGRESS_ENTRY}/api/';
            sub_filter         './api/' '${INGRESS_ENTRY}/api/';
            sub_filter         '/api/' '${INGRESS_ENTRY}/api/';
            sub_filter_types   *;
            sub_filter_once    off;
            proxy_redirect     / ${INGRESS_ENTRY}/;
        }
    }

    server {
        listen 51821 default_server;
        location / {
            proxy_pass         http://127.0.0.1:51822;
            proxy_http_version 1.1;
            proxy_buffering    off;
            proxy_set_header   Upgrade           \$http_upgrade;
            proxy_set_header   Connection        \$connection_upgrade;
            proxy_set_header   Host              \$host;
            proxy_set_header   X-Real-IP         \$remote_addr;
            proxy_set_header   X-Forwarded-For   \$proxy_add_x_forwarded_for;
            proxy_set_header   X-Forwarded-Proto \$scheme;
        }
    }
}
EOF
else
    cat > /etc/nginx/nginx.conf << 'EOF'
user nginx;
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
        listen 8099 default_server;
        location / {
            proxy_pass         http://127.0.0.1:51822;
            proxy_http_version 1.1;
            proxy_buffering    off;
            proxy_set_header   Upgrade           $http_upgrade;
            proxy_set_header   Connection        $connection_upgrade;
            proxy_set_header   Host              $host;
            proxy_set_header   X-Real-IP         $remote_addr;
            proxy_set_header   X-Forwarded-For   $proxy_add_x_forwarded_for;
            proxy_set_header   X-Forwarded-Proto $scheme;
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
            proxy_set_header   Host              $host;
            proxy_set_header   X-Real-IP         $remote_addr;
            proxy_set_header   X-Forwarded-For   $proxy_add_x_forwarded_for;
            proxy_set_header   X-Forwarded-Proto $scheme;
        }
    }
}
EOF
fi

# Преобразуем 10.8.0.x -> 10.8.0.0/24 для v15
WG_CIDR=$(echo "$WG_DEFAULT_ADDRESS" | sed 's/\.x$/\.0\/24/')

export PORT="51822"
export EXPERIMENTAL_AWG="true"
export OVERRIDE_AUTO_AWG="awg"
export INSECURE="true"

# Настройки первичной инициализации (применяются при чистой БД или RESET_DATA=true)
export INIT_ENABLED="true"
export INIT_USERNAME="admin"
export INIT_PASSWORD="${PASSWORD:-admin}"
export INIT_HOST="$WG_HOST"
export INIT_PORT="$WG_PORT"
export INIT_DNS="$WG_DEFAULT_DNS"
export INIT_IPV4_CIDR="$WG_CIDR"
export INIT_ALLOWED_IPS="$WG_ALLOWED_IPS"

if [ -n "$PASSWORD" ]; then
    # Если пароль уже в формате bcrypt ($2a$, $2b$, $2y$), используем как есть, иначе хешируем через node
    case "$PASSWORD" in
        \$2[aby]\$*)
            export PASSWORD_HASH="$PASSWORD"
            ;;
        *)
            export PASSWORD_HASH=$(node -e 'const bcrypt = require("bcryptjs"); console.log(bcrypt.hashSync(process.argv[1], 10));' "$PASSWORD")
            ;;
    esac
    unset PASSWORD

    export INIT_ENABLED="true"
    export INIT_USERNAME="admin"
    export INIT_PASSWORD="$PASSWORD"
    export INIT_HOST="$WG_HOST"
    export INSECURE="true"
fi


nginx
cd /app
if [ -f /app/server/index.mjs ]; then
    exec node /app/server/index.mjs
else
    exec node server.js
fi
