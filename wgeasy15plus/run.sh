#!/bin/sh
set -e

NFT_BIN=$(command -v iptables-nft || ls /usr/sbin/iptables-nft /sbin/iptables-nft 2>/dev/null | head -n 1)
NFT6_BIN=$(command -v ip6tables-nft || ls /usr/sbin/ip6tables-nft /sbin/ip6tables-nft 2>/dev/null | head -n 1)

if [ -n "$NFT_BIN" ]; then
    ln -sf "$NFT_BIN" "$(command -v iptables)"
fi
if [ -n "$NFT6_BIN" ]; then
    ln -sf "$NFT6_BIN" "$(command -v ip6tables)"
fi

if [ -f /data/options.json ]; then
    export INSECURE=$(jq -r '.INSECURE // true' /data/options.json)
    export INIT_ENABLED=$(jq -r '.INIT_ENABLED // true' /data/options.json)
    export INIT_USERNAME=$(jq -r '.INIT_USERNAME // "admin"' /data/options.json)
    export INIT_PASSWORD=$(jq -r '.INIT_PASSWORD // "ChangeMe123!"' /data/options.json)
    export INIT_HOST=$(jq -r '.INIT_HOST // "bies.dyndns.idknet.com"' /data/options.json)
    export INIT_PORT=$(jq -r '.INIT_PORT // 51820' /data/options.json)
fi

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
    echo "No ingress entry found, running in direct mode"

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

export PORT=51822
nginx
exec node /app/server/index.mjs
