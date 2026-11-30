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

# Включаем форвардинг пакетов напрямую через /proc (если доступно)
echo 1 > /proc/sys/net/ipv4/ip_forward 2>/dev/null || true
echo 1 > /proc/sys/net/ipv4/conf/all/src_valid_mark 2>/dev/null || true

# Создаем директорию хранения конфигов в постоянной папке /config (addon_config)
mkdir -p /config/awg-data
mkdir -p /etc/amnezia
rm -rf /etc/amnezia/amneziawg
ln -s /config/awg-data /etc/amnezia/amneziawg

echo "Запуск AmneziaWG Easy для хоста: ${WG_HOST}"

# Ищем и запускаем установленный пакет amnezia-wg-easy
if command -v amnezia-wg-easy >/dev/null 2>&1; then
    exec /usr/bin/dumb-init amnezia-wg-easy
else
    SERVER_JS=$(find / -name "server.js" 2>/dev/null | grep "amnezia-wg-easy" | head -n 1)
    if [ -n "$SERVER_JS" ]; then
        exec /usr/bin/dumb-init node "$SERVER_JS"
    else
        echo "Ошибка: исполняемый файл amnezia-wg-easy не найден. Проверьте структуру образа."
        exit 1
    fi
fi
