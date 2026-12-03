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

# Автоопределение активного сетевого интерфейса (eth0, enp2s0, end0 и т.д.)
DEFAULT_IFACE=$(ip route show default 2>/dev/null | awk '/default/ {print $5; exit}')
[ -z "$DEFAULT_IFACE" ] && DEFAULT_IFACE="eth0"
echo "[INFO] Используется сетевой интерфейс: $DEFAULT_IFACE"

WG_DIR="/etc/wireguard"
if [ -d "/etc/amnezia/amneziawg" ]; then
    WG_DIR="/etc/amnezia/amneziawg"
fi
mkdir -p "$WG_DIR"

if [ "$RESET_DATA" = "true" ]; then
    echo "[WARN] Выполняется сброс старых конфигураций..."
    rm -rf /etc/wireguard/wg0.conf /etc/wireguard/wg0.json /etc/wireguard/wg-easy.db
    rm -rf /etc/amnezia/amneziawg/wg0.conf /etc/amnezia/amneziawg/wg0.json /etc/amnezia/amneziawg/wg-easy.db
fi

if [ -f "$WG_DIR/wg0.conf" ]; then
    sed -i "s/-o enp2s0/-o ${DEFAULT_IFACE}/g; s/-o eth0/-o ${DEFAULT_IFACE}/g" "$WG_DIR/wg0.conf"
fi

ethtool -K "$DEFAULT_IFACE" tx off rx off >/dev/null 2>&1 || true

WG_SUBNET=$(echo "$WG_DEFAULT_ADDRESS" | sed 's/\.x$/\.0\/24/')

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

    server {
        listen 8099 default_server;
        location / {
            proxy_pass         http://127.0.0.1:51821;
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
        listen 8099 default_server;
        location / {
            proxy_pass         http://127.0.0.1:51821;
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

export WG_PATH="$WG_DIR"
export WG_HOST="$WG_HOST"
export WG_PORT="$WG_PORT"
export PORT="51821"
export INSECURE="true"
export LANG="$LANG_UI"
export LANGUAGE="$LANG_UI"
export WG_DEFAULT_DNS="$WG_DEFAULT_DNS"
export WG_DEFAULT_ADDRESS="$WG_DEFAULT_ADDRESS"
export WG_ALLOWED_IPS="$WG_ALLOWED_IPS"
export WG_DEFAULT_DEVICE="$DEFAULT_IFACE"
export WG_DEVICE="$DEFAULT_IFACE"
export UI_SHOW_UPDATE="false"
export WG_PERSISTENT_KEEPALIVE="25"  
export USE_GRAVATAR=true
export DICEBEAR_TYPE=bottts
export UI_TRAFFIC_STATS=true
export UI_CHART_TYPE=1
export WG_ENABLE_EXPIRES_TIME=true
export WG_MTU="1280"

# Параметры обфускации AmneziaWG 2.0 (S1-S4, диапазоны H1-H4, имитация I1)
export JC="4"
export JMIN="40"
export JMAX="70"
export S1="42"
export S2="115"
export S3="24"
export S4="12"
export H1="100000000-200000000"
export H2="200000001-300000000"
export H3="300000001-400000000"
export H4="400000001-500000000"
export I1="<b 0xc000000001><r 16>"

# Хеширование пароля (без ошибок экранирования в sh)
if [ -n "$PASSWORD" ]; then
    export PASSWORD_HASH=$(node -e '
        const bcrypt = require("bcryptjs");
        const pwd = process.argv[1];
        if (/^\$2[aby]\$/.test(pwd)) {
            process.stdout.write(pwd);
        } else {
            process.stdout.write(bcrypt.hashSync(pwd, 10));
        }
    ' "$PASSWORD")
    unset PASSWORD
fi

if nginx -t; then
    nginx
else
    echo "[WARN] Ошибка конфигурации Nginx, веб-интерфейс будет доступен только напрямую по порту 51821"
fi

cd /app
if [ -f /app/server/index.mjs ]; then
    exec node /app/server/index.mjs
else
    exec node server.js
fi
