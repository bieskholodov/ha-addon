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
export PASSWORD_HASH=$(jq -r '.password_hash // empty' $CONFIG_PATH)
export WG_DEFAULT_DNS=$(jq -r '.wg_default_dns' $CONFIG_PATH)
export WG_DEFAULT_ADDRESS=$(jq -r '.wg_default_address' $CONFIG_PATH)
RESET_DATA=$(jq -r '.reset_data // false' $CONFIG_PATH)

export PORT=51821
export WG_PORT=51820
export LANG=ru
export UI_TRAFFIC_STATS=true
export UI_CHART_TYPE=1

# Обходим блокировку sysctl в HAOS
for bin in /usr/bin/awg-quick /usr/bin/wg-quick; do
    if [ -f "$bin" ]; then
        sed -i 's/sysctl -q net.ipv4.conf.all.src_valid_mark=1/sysctl -q net.ipv4.conf.all.src_valid_mark=1 || true/g' "$bin"
        sed -i 's/sysctl -q net.ipv4.ip_forward=1/sysctl -q net.ipv4.ip_forward=1 || true/g' "$bin"
    fi
done

mkdir -p /config/awg-data

# Если включен сброс данных — очищаем папку awg-data
if [ "$RESET_DATA" = "true" ]; then
    echo "ВНИМАНИЕ: Выполняется очистка старой базы данных в /config/awg-data..."
    rm -rf /config/awg-data/*
fi

rm -rf /etc/wireguard
ln -s /config/awg-data /etc/wireguard

echo "Запуск AmneziaWG Easy v1.0.6 (RU + QR + nftables) для хоста: ${WG_HOST}"

cd /app
if [ -f "/app/server.js" ]; then
    exec /usr/bin/dumb-init node /app/server.js
elif [ -f "/app/server/index.mjs" ]; then
    exec /usr/bin/dumb-init node /app/server/index.mjs
else
    ls -la /app
    exit 1
fi
