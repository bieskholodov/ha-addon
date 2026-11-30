#!/usr/bin/env bash
set -e

CONFIG_PATH="/data/options.json"
PERSISTENT_DIR="/config"
WG_DIR="/etc/wireguard"

mkdir -p "${PERSISTENT_DIR}"

# Читаем параметры из options.json
WG_HOST=$(jq -r '.wg_host // empty' "${CONFIG_PATH}")
PASSWORD=$(jq -r '.password // empty' "${CONFIG_PATH}")
WG_DEFAULT_DNS=$(jq -r '.wg_default_dns // "1.1.1.1"' "${CONFIG_PATH}")
WG_DEFAULT_ADDRESS=$(jq -r '.wg_default_address // "10.8.0.x"' "${CONFIG_PATH}")
WG_ALLOWED_IPS=$(jq -r '.wg_allowed_ips // "0.0.0.0/0"' "${CONFIG_PATH}")
RESET_DATA=$(jq -r '.reset_data // false' "${CONFIG_PATH}")

# Сброс данных при необходимости
if [ "${RESET_DATA}" = "true" ]; then
    echo "[INFO] Resetting AmneziaWG configuration data..."
    rm -rf "${PERSISTENT_DIR:?}"/*
fi

# Связываем /etc/wireguard с постоянным хранилищем /config, чтобы wg0.json создавался без ошибок и сохранялся при перезагрузках
rm -rf "${WG_DIR}"
ln -sfn "${PERSISTENT_DIR}" "${WG_DIR}"

# Автоопределение интерфейса внутри контейнера (при host_network: false это eth0)
IFACE=$(ip -4 route show default | awk '{print $5}' | head -n1)
[ -z "${IFACE}" ] && IFACE="eth0"
echo "[INFO] Container default interface: ${IFACE}"

# Включаем форвардинг IPv4 внутри контейнера
sysctl -w net.ipv4.ip_forward=1 2>/dev/null || true

# Экспортируем переменные для amnezia-wg-easy:14
export WG_HOST="${WG_HOST}"
export PASSWORD="${PASSWORD}"
export WG_PORT="51820"
export PORT="51821"
export WG_DEVICE="${IFACE}"
export WG_DEFAULT_ADDRESS="${WG_DEFAULT_ADDRESS}"
export WG_DEFAULT_DNS="${WG_DEFAULT_DNS}"
export WG_ALLOWED_IPS="${WG_ALLOWED_IPS}"
export WG_PERSISTENT_KEEPALIVE="25"

# Настраиваем чистый IPv4 NAT без падения на ip6tables
export WG_POST_UP="iptables -A FORWARD -i %i -j ACCEPT; iptables -A FORWARD -o %i -j ACCEPT; iptables -t nat -A POSTROUTING -o ${IFACE} -j MASQUERADE"
export WG_POST_DOWN="iptables -D FORWARD -i %i -j ACCEPT; iptables -D FORWARD -o %i -j ACCEPT; iptables -t nat -D POSTROUTING -o ${IFACE} -j MASQUERADE"

# Если wg0.conf уже существует, очищаем его от старых зависших правил ip6tables
if [ -f "${WG_DIR}/wg0.conf" ]; then
    sed -i 's/; ip6tables[^"]*//g' "${WG_DIR}/wg0.conf"
fi

echo "[INFO] Starting AmneziaWG Easy (Host: ${WG_HOST}, AllowedIPs: ${WG_ALLOWED_IPS})..."
exec /usr/bin/dumb-init node server.js
