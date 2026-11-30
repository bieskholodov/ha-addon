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

# Включаем форвардинг пакетов внутри контейнера
sysctl -w net.ipv4.ip_forward=1 || true
sysctl -w net.ipv4.conf.all.src_valid_mark=1 || true

# Переносим директорию хранения конфигов в постоянную папку /config (addon_config)
mkdir -p /config/awg-data
mkdir -p /etc/amnezia
rm -rf /etc/amnezia/amneziawg
ln -s /config/awg-data /etc/amnezia/amneziawg

echo "Запуск AmneziaWG Easy для хоста: ${WG_HOST}"

# Запускаем оригинальный entrypoint образа
exec /usr/bin/dumb-init node server.js
