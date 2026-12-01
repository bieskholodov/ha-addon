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
WG_DEFAULT_DNS=$(jq -r '.wg_default_dns // "1.1.1.1, 2606:4700:4700::1111"' "$CONFIG_PATH")
WG_DEFAULT_ADDRESS=$(jq -r '.wg_default_address // "10.8.0.x"' "$CONFIG_PATH")
WG_DEFAULT_ADDRESS_V6=$(jq -r '.wg_default_address_v6 // "fd58:baa6:dead::x"' "$CONFIG_PATH")
WG_ALLOWED_IPS=$(jq -r '.wg_allowed_ips // "0.0.0.0/0, ::/0"' "$CONFIG_PATH")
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

# Включаем пересылку пакетов IPv4 и IPv6 в ядре
sysctl -w net.ipv4.ip_forward=1 >/dev/null 2>&1 || true
sysctl -w net.ipv6.conf.all.forwarding=1 >/dev/null 2>&1 || true
sysctl -w net.ipv6.conf.default.forwarding=1 >/dev/null 2>&1 || true

# Вычисляем подсети и префиксы IPv4 / IPv6
WG_SUBNET=$(echo "$WG_DEFAULT_ADDRESS" | sed 's/\.x$/\.0\/24/')
WG_V6_PREFIX=$(echo "$WG_DEFAULT_ADDRESS_V6" | sed 's/::x$//')
WG_SUBNET_V6="${WG_V6_PREFIX}::/64"
WG_SERVER_V6="${WG_V6_PREFIX}::1/64"

# Правила IPv4
iptables -C FORWARD -i wg0 -j ACCEPT 2>/dev/null || iptables -I FORWARD 1 -i wg0 -j ACCEPT
iptables -C FORWARD -o wg0 -j ACCEPT 2>/dev/null || iptables -I FORWARD 1 -o wg0 -j ACCEPT
iptables -t nat -C POSTROUTING -s "$WG_SUBNET" -o eth0 -j MASQUERADE 2>/dev/null || \
iptables -t nat -A POSTROUTING -s "$WG_SUBNET" -o eth0 -j MASQUERADE

# Правила IPv6 (NAT66 + FORWARD)
ip6tables -C FORWARD -i wg0 -j ACCEPT 2>/dev/null || ip6tables -I FORWARD 1 -i wg0 -j ACCEPT
ip6tables -C FORWARD -o wg0 -j ACCEPT 2>/dev/null || ip6tables -I FORWARD 1 -o wg0 -j ACCEPT
ip6tables -t nat -C POSTROUTING -s "$WG_SUBNET_V6" -o eth0 -j MASQUERADE 2>/dev/null || \
ip6tables -t nat -A POSTROUTING -s "$WG_SUBNET_V6" -o eth0 -j MASQUERADE

# Фоновый синхронизатор IPv6 для интерфейса wg0 и всех пиров
sync_ipv6() {
    WG_TOOL=$(command -v awg || command -v wg || echo "wg")
    while true; do
        if ip link show wg0 >/dev/null 2>&1; then
            # Назначаем IPv6 адрес на серверный интерфейс wg0, если его еще нет
            if ! ip -6 addr show dev wg0 | grep -q "${WG_V6_PREFIX}::1"; then
                ip -6 addr add "$WG_SERVER_V6" dev wg0 2>/dev/null || true
            fi

            # Повторно проверяем правила ip6tables после инициализации wg0
            ip6tables -C FORWARD -i wg0 -j ACCEPT 2>/dev/null || ip6tables -I FORWARD 1 -i wg0 -j ACCEPT
            ip6tables -C FORWARD -o wg0 -j ACCEPT 2>/dev/null || ip6tables -I FORWARD 1 -o wg0 -j ACCEPT
            ip6tables -t nat -C POSTROUTING -s "$WG_SUBNET_V6" -o eth0 -j MASQUERADE 2>/dev/null || \
            ip6tables -t nat -A POSTROUTING -s "$WG_SUBNET_V6" -o eth0 -j MASQUERADE

            # Синхронизируем AllowedIPs для каждого пира в wg0.conf и в ядре
            if [ -f /etc/wireguard/wg0.conf ]; then
                # Добавляем IPv6 в секцию [Interface] конфига, если отсутствует
                if grep -q "^Address = 10\." /etc/wireguard/wg0.conf && ! grep -q "${WG_V6_PREFIX}::1" /etc/wireguard/wg0.conf; then
                    sed -i "s|^Address = \(.*\)|Address = \1, ${WG_SERVER_V6}|" /etc/wireguard/wg0.conf
                fi

                # Проходим по всем пирам в wg0.conf и добавляем им парный IPv6 (10.8.0.X -> fd58:baa6:dead::X/128)
                awk -v prefix="$WG_V6_PREFIX" '
                    /^\[Peer\]/ { in_peer=1 }
                    in_peer && /^AllowedIPs = / && $0 !~ prefix {
                        if (match($0, /[0-9]+\.[0-9]+\.[0-9]+\.([0-9]+)\/32/, m)) {
                            $0 = $0 ", " prefix "::" m[1] "/128"
                        }
                    }
                    { print }
                ' /etc/wireguard/wg0.conf > /etc/wireguard/wg0.conf.tmp && \
                mv /etc/wireguard/wg0.conf.tmp /etc/wireguard/wg0.conf

                # Применяем обновленные AllowedIPs к живому интерфейсу wg0 без перезапуска туннеля
                CURRENT_PUB=""
                while IFS= read -r line; do
                    case "$line" in
                        PublicKey\ =\ *)
                            CURRENT_PUB="${line#PublicKey = }"
                            ;;
                        AllowedIPs\ =\ *)
                            ALLOWED="${line#AllowedIPs = }"
                            ALLOWED_CLEAN=$(echo "$ALLOWED" | tr -d ' ')
                            if [ -n "$CURRENT_PUB" ] && [ -n "$ALLOWED_CLEAN" ]; then
                                "$WG_TOOL" set wg0 peer "$CURRENT_PUB" allowed-ips "$ALLOWED_CLEAN" 2>/dev/null || true
                            fi
                            ;;
                    esac
                done < /etc/wireguard/wg0.conf
            fi
        fi
        sleep 5
    done
}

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

