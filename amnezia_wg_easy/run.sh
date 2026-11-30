#!/usr/bin/env bash
set -e

CONFIG_PATH=/data/options.json

# Переключаем iptables на nftables-бэкенд для совместимости с ядром HAOS
if [ -f /sbin/iptables-nft ]; then
    ln -sf /sbin/iptables-nft /sbin/iptables
    ln -sf /sbin/ip6tables-nft /sbin/ip6tables
fi

# Читаем параметры из конфигурации аддона HA
export WG_HOST=$(jq -r '.wg_host' $CONFIG_PATH)
RAW_PASS=$(jq -r '.password_hash // empty' $CONFIG_PATH)
export WG_DEFAULT_DNS=$(jq -r '.wg_default_dns' $CONFIG_PATH)
export WG_DEFAULT_ADDRESS=$(jq -r '.wg_default_address' $CONFIG_PATH)
RESET_DATA=$(jq -r '.reset_data // false' $CONFIG_PATH)

# Корректная передача пароля (если пусто — вход без пароля)
if [ -n "$RAW_PASS" ]; then
    if [[ "$RAW_PASS" == \$2* ]]; then
        export PASSWORD_HASH="$RAW_PASS"
    else
        export PASSWORD="$RAW_PASS"
        export PASSWORD_HASH=$(cd /app && node -e "console.log(require('bcryptjs').hashSync(process.argv[1], 12))" "$RAW_PASS" 2>/dev/null || echo "")
    fi
else
    unset PASSWORD
    unset PASSWORD_HASH
fi

export PORT=51821
export WG_PORT=51820
export LANG=ru
export UI_TRAFFIC_STATS=true
export UI_CHART_TYPE=1

# Параметры обфускации AmneziaWG (AWG)
export JC=4
export JMIN=40
export JMAX=70
export S1=86
export S2=112
export H1=123456789
export H2=987654321
export H3=456789123
export H4=321654987

# Обходим блокировку sysctl в HAOS
for bin in /usr/bin/awg-quick /usr/bin/wg-quick; do
    if [ -f "$bin" ]; then
        sed -i 's/sysctl -q net.ipv4.conf.all.src_valid_mark=1/sysctl -q net.ipv4.conf.all.src_valid_mark=1 || true/g' "$bin"
        sed -i 's/sysctl -q net.ipv4.ip_forward=1/sysctl -q net.ipv4.ip_forward=1 || true/g' "$bin"
    fi
done

mkdir -p /config/awg-data

if [ "$RESET_DATA" = "true" ]; then
    echo "ВНИМАНИЕ: Выполняется очистка старой базы данных в /config/awg-data..."
    rm -rf /config/awg-data/*
fi

rm -rf /etc/wireguard
ln -s /config/awg-data /etc/wireguard

echo "Запуск AmneziaWG Easy v1.0.8 для хоста: ${WG_HOST}"

cd /app
if [ -f "/app/server.js" ]; then
    exec /usr/bin/dumb-init node /app/server.js
elif [ -f "/app/server/index.mjs" ]; then
    exec /usr/bin/dumb-init node /app/server/index.mjs
else
    ls -la /app
    exit 1
fi
