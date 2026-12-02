if [ -n "${INGRESS_ENTRY}" ]; then
    if [ -f /app/server/index.mjs ]; then
        export NUXT_APP_BASE_URL="${INGRESS_ENTRY}/"
        SUB_FILTER_RULES=""
    else
        SUB_FILTER_RULES="
            sub_filter         'href=\"/' 'href=\"${INGRESS_ENTRY}/';
            sub_filter         'src=\"/'  'src=\"${INGRESS_ENTRY}/';
            sub_filter         'action=\"/' 'action=\"${INGRESS_ENTRY}/';
            sub_filter         '\"/api/' '\"${INGRESS_ENTRY}/api/';
            sub_filter         '\`/api/' '\`${INGRESS_ENTRY}/api/';
            sub_filter_types   application/javascript text/javascript;
            sub_filter_once    off;
        "
    fi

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

        # Прямой перехват запросов к API (включая qrcode.svg)
        location /api/ {
            proxy_pass         http://127.0.0;
            proxy_http_version 1.1;
            proxy_set_header   Host              \$http_host;
            proxy_set_header   X-Real-IP         \$remote_addr;
            proxy_set_header   X-Forwarded-For   \$proxy_add_x_forwarded_for;
            proxy_set_header   X-Forwarded-Proto \$scheme;
        }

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

            ${SUB_FILTER_RULES}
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
