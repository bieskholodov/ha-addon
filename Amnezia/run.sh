#!/bin/sh
set -e

NFT_BIN=$(command -v xtables-nft-multi || echo "/sbin/xtables-nft-multi")
for cmd in iptables iptables-save iptables-restore ip6tables ip6tables-save ip6tables-restore; do
    ln -sf "$NFT_BIN" "/sbin/${cmd}"
    ln -sf "$NFT_BIN" "/usr/sbin/${cmd}"
done
echo "[INFO] Switched iptables to iptables-nft"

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
    echo "[WARN] Сброс конфигурации WireGuard..."
    rm -rf /etc/wireguard/wg0.conf /etc/wireguard/wg0.json
fi

# Если в старом конфиге от режима host_network остался интерфейс enp2s0, возвращаем eth0
if [ -f /etc/wireguard/wg0.conf ]; then
    sed -i 's/-o enp2s0/-o eth0/g' /etc/wireguard/wg0.conf
fi

# Применяем сетевые параметры ядра (с защитой от Read-Only /proc/sys)
sysctl -w net.ipv4.ip_forward=1 2>/dev/null || echo 1 > /proc/sys/net/ipv4/ip_forward 2>/dev/null || true
sysctl -w net.ipv4.conf.all.src_valid_mark=1 2>/dev/null || echo 1 > /proc/sys/net/ipv4/conf/all/src_valid_mark 2>/dev/null || true
sysctl -w net.ipv4.conf.all.rp_filter=0 2>/dev/null || echo 0 > /proc/sys/net/ipv4/conf/all/rp_filter 2>/dev/null || true
sysctl -w net.ipv4.conf.default.rp_filter=0 2>/dev/null || echo 0 > /proc/sys/net/ipv4/conf/default/rp_filter 2>/dev/null || true
sysctl -w net.ipv4.conf.eth0.rp_filter=0 2>/dev/null || echo 0 > /proc/sys/net/ipv4/conf/eth0/rp_filter 2>/dev/null || true

# Гарантируем наличие правил FORWARD и NAT (MASQUERADE) на eth0
iptables -C FORWARD -i wg0 -j ACCEPT 2>/dev/null || iptables -I FORWARD 1 -i wg0 -j ACCEPT
iptables -C FORWARD -o wg0 -j ACCEPT 2>/dev/null || iptables -I FORWARD 1 -o wg0 -j ACCEPT
iptables -t nat -C POSTROUTING -s 10.8.0.0/24 -o eth0 -j MASQUERADE 2>/dev/null || \
iptables -t nat -A POSTROUTING -s 10.8.0.0/24 -o eth0 -j MASQUERADE

# Фоновый процесс: как только появится интерфейс wg0, снимаем с него rp_filter и проверяем маршруты
(
    for i in $(seq 1 30); do
        if ip link show wg0 >/dev/null 2>&1; then
            sysctl -w net.ipv4.conf.wg0.rp_filter=0 2>/dev/null || echo 0 > /proc/sys/net/ipv4/conf/wg0/rp_filter 2>/dev/null || true
            # Если src_valid_mark не удалось включить из-за Read-Only /proc/sys, убираем fwmark из правил ip rule
            if [ "$(cat /proc/sys/net/ipv4/conf/all/src_valid_mark 2>/dev/null)" != "1" ]; then
                echo "[WARN] src_valid_mark is 0 (Read-Only /proc/sys). Adjusting routing rules for wg0..."
                ip route add 10.8.0.0/24 dev wg0 2>/dev/null || true
            fi
            break
        fi
        sleep 1
    done
) &

# Настройка Nginx для Ingress (порт 8099) и прямого доступа (порт 51821)
mkdir -p /run/nginx /etc/nginx/http.d

INGRESS_ENTRY=""
if [ -n "${SUPERVISOR_TOKEN}" ]; then
    INGRESS_ENTRY=$(wget -qO- \
        --header="Authorization: Bearer ${SUPERVISOR_TOKEN}" \
        http://supervisor/addons/self/info 2>/dev/null | \
        jq --raw-output '.data.ingress_entry // empty')
fi

if [ -n "${INGRESS_ENTRY}" ]; then
    echo "[INFO] Configuring Nginx with Ingress entry: ${INGRESS_ENTRY}"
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
            proxy_pass         http://127.0.0;
            proxy_http_version 1.1;
            proxy_buffering    off;
            proxy_set_header   Upgrade           \$http_upgrade;
            proxy_set_header   Connection        \$connection_upgrade;
            proxy_set_header   Host              localhost:51822;
            proxy_set_header   X-Real-IP         \$remote_addr;
            proxy_set_header   X-Forwarded-For   \$proxy_add_x_forwarded_for;
            proxy_set_header   X-Forwarded-Proto https;
            proxy_set_header   Accept-Encoding   "";
            sub_filter         'href="/' 'href="${INGRESS_ENTRY}/';
            sub_filter         'src="/'  'src="${INGRESS_ENTRY}/';
            sub_filter         'action="/' 'action="${INGRESS_ENTRY}/';
            sub_filter         '/api/' '${INGRESS_ENTRY}/api/';
            sub_filter_types   text/html application/javascript text/javascript text/css;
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
    echo "[INFO] No ingress entry found, running Nginx in direct mode"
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

    server {
        listen 8099 default_server;
        location / {
            proxy_pass http://127.0.0.1:51822;
            proxy_set_header Host $host;
        }
    }

    server {
        listen 51821 default_server;
        location / {
            proxy_pass http://127.0.0.1:51822;
            proxy_set_header Host $host;
        }
    }
}
EOF
fi

export WG_HOST="$WG_HOST"
export WG_PORT="$WG_PORT"
export PORT="51822"
export LANG="$LANG_UI"
export WG_DEFAULT_DNS="$WG_DEFAULT_DNS"
export WG_DEFAULT_ADDRESS="$WG_DEFAULT_ADDRESS"
export WG_ALLOWED_IPS="$WG_ALLOWED_IPS"
export WG_DEFAULT_DEVICE="eth0"
export WG_DEVICE="eth0"

if [ -n "$PASSWORD" ]; then
    export PASSWORD="$PASSWORD"
fi

echo "[INFO] Starting AmneziaWG Easy (Host: ${WG_HOST}, Port: ${WG_PORT}, AllowedIPs: ${WG_ALLOWED_IPS})..."

nginx
cd /app
exec node server.js
