#!/usr/bin/env bash
set -e

CONFIG_PATH=/data/options.json

# Читаем параметры из конфигурации аддона HA
export WG_HOST=$(jq -r '.wg_host' $CONFIG_PATH)
export PASSWORD_HASH=$(jq -r '.password_hash // empty' $CONFIG_PATH)
export WG_DEFAULT_DNS=$(jq -r '.wg_default_dns' $CONFIG_PATH)
export WG_DEFAULT_ADDRESS=$(jq -r '.wg_default_address' $CONFIG_PATH)
export PORT=51821
export WG_PORT=51820
export WG_PATH=/config/awg-data/
export EXPERIMENTAL_AWG=true

# Обходим блокировку sysctl в HAOS (в самой HAOS ip_forward уже включен на хосте)
if [ -f /usr/bin/awg-quick ]; then
    sed -i 's/sysctl -q net.ipv4.conf.all.src_valid_mark=1/sysctl -q net.ipv4.conf.all.src_valid_mark=1 || true/g' /usr/bin/awg-quick
    sed -i 's/sysctl -q net.ipv4.ip_forward=1/sysctl -q net.ipv4.ip_forward=1 || true/g' /usr/bin/awg-quick
fi

# Создаем директорию хранения конфигов в постоянной папке /config (addon_config)
mkdir -p /config/awg-data
mkdir -p /etc/amnezia
rm -rf /etc/amnezia/amneziawg
ln -s /config/awg-data /etc/amnezia/amneziawg

echo "Запуск AmneziaWG Easy для хоста: ${WG_HOST}"

cd /app
if [ -f "/app/server.js" ]; then
    exec /usr/bin/dumb-init node /app/server.js
elif [ -f "/app/server/index.mjs" ]; then
    exec /usr/bin/dumb-init node /app/server/index.mjs
else
    echo "Ошибка: точка входа не найдена"
    ls -la /app
    exit 1
fi
