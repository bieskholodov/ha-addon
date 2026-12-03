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

    cat > /etc/nginx/ingress-fix.js << 'EOFJS'
(() => {
  const mBase = window.location.pathname.match(/^(\/api\/hassio_ingress\/[^\/]+)/);
  const pfx = mBase ? mBase[1] : '';
  if (!pfx) return;

  const origClick = HTMLAnchorElement.prototype.click;
  const downloadFile = (url, name) => {
    const idxApi = url.indexOf('/api/');
    const idxCnf = url.indexOf('/cnf/');
    const path = idxApi !== -1 ? url.slice(idxApi) : (idxCnf !== -1 ? url.slice(idxCnf) : url);
    const fullUrl = path.startsWith(pfx) ? path : pfx + path;

    fetch(location.origin + fullUrl, { credentials: 'include' })
      .then(r => r.blob().then(b => ({ b, d: r.headers.get('content-disposition') || '' })))
      .then(({ b, d }) => {
        const m = d.match(/filename="?([^";]+)"?/i);
        const objUrl = URL.createObjectURL(b);
        const a = document.createElement('a');
        a.href = objUrl;
        a.download = name || (m ? m[1] : 'wg.conf');
        origClick.call(a);
        setTimeout(() => URL.revokeObjectURL(objUrl), 1000);
      });
  };

  HTMLAnchorElement.prototype.click = function () {
    if (this.href && (this.href.includes('/configuration') || this.href.includes('/cnf/')) && !this.href.startsWith('blob:')) {
      downloadFile(this.href, this.download);
      return;
    }
    return origClick.apply(this, arguments);
  };

  document.addEventListener('click', e => {
    const a = e.target.closest('a');
    if (a && a.href && (a.href.includes('/configuration') || a.href.includes('/cnf/')) && !a.href.startsWith('blob:')) {
      e.preventDefault();
      downloadFile(a.href, a.download);
    }
  }, true);

  const fixImg = (el) => {
    const src = el.getAttribute('src');
    if (src && src.startsWith('/api/') && !src.startsWith(pfx)) {
      el.setAttribute('src', pfx + src);
    }
  };

  const observer = new MutationObserver(mutations => {
    for (const m of mutations) {
      if (m.type === 'attributes' && m.target.tagName === 'IMG') {
        fixImg(m.target);
      }
      for (const node of m.addedNodes) {
        if (node.tagName === 'IMG') {
          fixImg(node);
        } else if (node.querySelectorAll) {
          node.querySelectorAll('img').forEach(fixImg);
        }
      }
    }
  });

  observer.observe(document.documentElement, {
    childList: true,
    subtree: true,
    attributes: true,
    attributeFilter: ['src']
  });
})();
EOFJS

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

    server {
        listen 8099 default_server;

        location = /ingress-fix.js {
            alias /etc/nginx/ingress-fix.js;
            default_type application/javascript;
        }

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

            sub_filter_types text/html;
            sub_filter_once  on;
            sub_filter '</head>' '<script src="${INGRESS_ENTRY}/ingress-fix.js"></script></head>';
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
