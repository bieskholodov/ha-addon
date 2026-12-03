#!/bin/sh
set -e

# ==========================================
# 1. Настройка ссылок на xtables-nft-multi
# ==========================================
NFT_BIN=$(command -v xtables-nft-multi || echo "/sbin/xtables-nft-multi")
for cmd in iptables iptables-save iptables-restore ip6tables ip6tables-save ip6tables-restore; do
    ln -sf "$NFT_BIN" "/sbin/${cmd}"
    ln -sf "$NFT_BIN" "/usr/sbin/${cmd}"
done

# ==========================================
# 2. Чтение конфигурации аддона
# ==========================================
CONFIG_PATH=/data/options.json

WG_HOST=$(jq -r '.wg_host // empty' "$CONFIG_PATH")
PASSWORD=$(jq -r '.password // empty' "$CONFIG_PATH")
WG_PORT=$(jq -r '.wg_port // 51820' "$CONFIG_PATH")
WG_DEFAULT_DNS=$(jq -r '.wg_default_dns // "1.1.1.1"' "$CONFIG_PATH")
WG_DEFAULT_ADDRESS=$(jq -r '.wg_default_address // "10.8.0.x"' "$CONFIG_PATH")
WG_ALLOWED_IPS=$(jq -r '.wg_allowed_ips // "0.0.0.0/0"' "$CONFIG_PATH")
RESET_DATA=$(jq -r '.reset_data // false' "$CONFIG_PATH")

if [ -z "$WG_HOST" ]; then
    echo "[ERROR] Параметр wg_host не задан в настройках аддона!"
    exit 1
fi

# ==========================================
# 3. Определение сети и подготовка директорий
# ==========================================
DEFAULT_IFACE=$(ip route show default 2>/dev/null | awk '/default/ {print $5; exit}')
[ -z "$DEFAULT_IFACE" ] && DEFAULT_IFACE="eth0"
echo "[INFO] Используется сетевой интерфейс: $DEFAULT_IFACE"

rm -rf /var/run/amneziawg/* /var/run/wireguard/*
ip link del dev wg0 2>/dev/null || true

WG_DIR="/etc/wireguard"
mkdir -p "$WG_DIR"

if [ "$RESET_DATA" = "true" ]; then
    echo "[WARN] Выполняется сброс старых конфигураций и базы данных..."
    rm -rf "${WG_DIR:?}"/*
fi

if [ -f "$WG_DIR/wg0.conf" ]; then
    sed -i "s/-o enp2s0/-o ${DEFAULT_IFACE}/g; s/-o eth0/-o ${DEFAULT_IFACE}/g" "$WG_DIR/wg0.conf"
fi

# Отключение аппаратного offload для стабильной работы туннеля
ethtool -K "$DEFAULT_IFACE" tx off rx off >/dev/null 2>&1 || true

# ==========================================
# 4. Настройка правил фаервола (NAT / Forward)
# ==========================================
WG_SUBNET=$(echo "$WG_DEFAULT_ADDRESS" | sed 's/\.x$/\.0\/24/')

iptables -C FORWARD -i wg0 -j ACCEPT 2>/dev/null || iptables -I FORWARD 1 -i wg0 -j ACCEPT
iptables -C FORWARD -o wg0 -j ACCEPT 2>/dev/null || iptables -I FORWARD 1 -o wg0 -j ACCEPT
iptables -t nat -C POSTROUTING -s "$WG_SUBNET" -o "$DEFAULT_IFACE" -j MASQUERADE 2>/dev/null || \
    iptables -t nat -A POSTROUTING -s "$WG_SUBNET" -o "$DEFAULT_IFACE" -j MASQUERADE

# ==========================================
# 5. Генерация конфигурации Nginx (Ingress + порт 51821)
# ==========================================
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

    # Скрипт перехвата скачивания файлов и исправления путей QR-кодов (<img>) внутри Ingress
    INGRESS_FIX_JS="<script>(()=>{const pfx=\"${INGRESS_ENTRY}\";const c=HTMLAnchorElement.prototype.click;const dl=(u,n)=>{const p=u.includes(\"/api/\")?u.slice(u.indexOf(\"/api/\")):(u.includes(\"/cnf/\")?u.slice(u.indexOf(\"/cnf/\")):u);fetch(location.origin+pfx+p,{credentials:\"include\"}).then(r=>r.blob().then(b=>({b,d:r.headers.get(\"content-disposition\")||\"\"}))).then(({b,d})=>{const m=d.match(/filename=\"?([^\";]+)\"?/i),o=URL.createObjectURL(b),a=document.createElement(\"a\");a.href=o;a.download=n||(m?m[1]:\"wg.conf\");c.call(a);setTimeout(()=>URL.revokeObjectURL(o),1000);});};HTMLAnchorElement.prototype.click=function(){if(this.href&&(this.href.includes(\"/configuration\")||this.href.includes(\"/cnf/\"))&&!this.href.startsWith(\"blob:\")){dl(this.href,this.download);return;}return c.apply(this,arguments);};document.addEventListener(\"click\",e=>{const a=e.target.closest(\"a\");if(a&&a.href&&(a.href.includes(\"/configuration\")||a.href.includes(\"/cnf/\"))&&!a.href.startsWith(\"blob:\")){e.preventDefault();dl(a.href,a.download);}},true);const fixImg=(el)=>{const s=el.getAttribute(\"src\");if(s&&s.startsWith(\"/api/\")){el.src=pfx+s;}};new MutationObserver(ms=>ms.forEach(m=>{if(m.type===\"attributes\"&&m.target.tagName===\"IMG\")fixImg(m.target);m.addedNodes.forEach(n=>{if(n.tagName===\"IMG\")fixImg(n);else if(n.querySelectorAll)n.querySelectorAll(\"img\").forEach(fixImg);});})).observe(document.documentElement,{childList:true,subtree:true,attributes:true,attributeFilter:[\"src\"]});})();</script>"

    cat > /etc/nginx/nginx.conf << EOF
worker_processes auto;
error_log /dev/stderr warn;
pid /var/run/nginx.pid;

events {
    worker_connections 1024;
}

http {
    include           /etc/nginx/mime.types;
    default_type      application/octet-stream;
    sendfile          on;
    keepalive_timeout 65;

    map \$http_upgrade \$connection_upgrade {
        default upgrade;
        ''      close;
    }

    # Прокси для Home Assistant Ingress
    server {
        listen 8099 default_server;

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
            proxy_set_header   Accept-Encoding   "";
            proxy_cookie_path  / /;
            proxy_read_timeout 3600;
            proxy_send_timeout 3600;

            sub_filter_types text/html;
            sub_filter_once  on;
            sub_filter '</head>' '${INGRESS_FIX_JS}</head>';
        }
    }

    # Прямой доступ по порту 51821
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
            proxy_set_header   Accept-Encoding   "";
            proxy_read_timeout 3600;
            proxy_send_timeout 3600;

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

events {
    worker_connections 1024;
}

http {
    include           /etc/nginx/mime.types;
    default_type      application/octet-stream;
    sendfile          on;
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
            proxy_set_header   Host              localhost:51822;
            proxy_set_header   X-Real-IP         $remote_addr;
            proxy_set_header   X-Forwarded-For   $proxy_add_x_forwarded_for;
            proxy_set_header   X-Forwarded-Proto $scheme;
            proxy_read_timeout 3600;
            proxy_send_timeout 3600;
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
            proxy_read_timeout 3600;
            proxy_send_timeout 3600;
        }
    }
}
EOF
fi

# ==========================================
# 6. Переменные окружения и запуск панели
# ==========================================
export PORT="51822"
export HOST="0.0.0.0"
export INSECURE="true"
export WG_PATH="$WG_DIR"
export WG_DEVICE="$DEFAULT_IFACE"
export EXPERIMENTAL_AWG="true"
export OVERRIDE_AUTO_AWG="awg"
export UI_SHOW_UPDATE="false"

if [ ! -f "$WG_DIR/wg-easy.db" ] && [ -n "$PASSWORD" ]; then
    export INIT_ENABLED="true"
    export INIT_USERNAME="admin"
    export INIT_PASSWORD="$PASSWORD"
    export INIT_HOST="$WG_HOST"
    export INIT_PORT="$WG_PORT"
    export INIT_DNS="$WG_DEFAULT_DNS"
    export INIT_IPV4_CIDR="$WG_SUBNET"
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
