#!/usr/bin/env bash
set -e

# 1. КРИТИЧНО ДЛЯ HAOS: переключаем iptables на nftables
NFT_BIN=$(command -v iptables-nft || ls /usr/sbin/iptables-nft /sbin/iptables-nft 2>/dev/null | head -n 1)
NFT6_BIN=$(command -v ip6tables-nft || ls /usr/sbin/ip6tables-nft /sbin/ip6tables-nft 2>/dev/null | head -n 1)

if [ -n "$NFT_BIN" ]; then
    ln -sf "$NFT_BIN" "$(command -v iptables)"
    echo "[INFO] Switched iptables to iptables-nft"
fi
if [ -n "$NFT6_BIN" ]; then
    ln -sf "$NFT6_BIN" "$(command -v ip6tables)"
fi

CONFIG_PATH="/data/options.json"
PERSISTENT_DIR="/config"
WG_DIR="/etc/wireguard"

mkdir -p "${PERSISTENT_DIR}"

# Читаем параметры из options.json
WG_HOST=$(jq -r '.wg_host // empty' "${CONFIG_PATH}")
PASSWORD=$(jq -r '.password // empty' "${CONFIG_PATH}")
WG_PORT=$(jq -r '.wg_port // 51820' "${CONFIG_PATH}")
UI_LANG=$(jq -r '.lang // "ru"' "${CONFIG_PATH}")
WG_DEFAULT_DNS=$(jq -r '.wg_default_dns // "1.1.1.1"' "${CONFIG_PATH}")
WG_DEFAULT_ADDRESS=$(jq -r '.wg_default_address // "10.8.0.x"' "${CONFIG_PATH}")
WG_ALLOWED_IPS=$(jq -r '.wg_allowed_ips // "0.0.0.0/0"' "${CONFIG_PATH}")
RESET_DATA=$(jq -r '.reset_data // false' "${CONFIG_PATH}")

if [ -z "${WG_HOST}" ]; then
    echo "[WARN] wg_host is empty! Please set your external IP or DDNS domain in add-on configuration."
fi

# Сброс данных при необходимости
if [ "${RESET_DATA}" = "true" ]; then
    echo "[INFO] Resetting AmneziaWG configuration data..."
    rm -rf "${PERSISTENT_DIR:?}"/*
fi

# Связываем /etc/wireguard с постоянным хранилищем /config
rm -rf "${WG_DIR}"
ln -sfn "${PERSISTENT_DIR}" "${WG_DIR}"

# Автоопределение сетевого интерфейса
IFACE=$(ip -4 route show default | awk '{print $5}' | head -n1)
[ -z "${IFACE}" ] && IFACE="eth0"
echo "[INFO] Container default interface: ${IFACE}"

# Включаем форвардинг IPv4
sysctl -w net.ipv4.ip_forward=1 2>/dev/null || true
sysctl -w net.ipv4.conf.all.src_valid_mark=1 2>/dev/null || true

# Переменные окружения для amnezia-wg-easy
export LANG="${UI_LANG}"
export WG_HOST="${WG_HOST}"
export PASSWORD="${PASSWORD}"
export WG_PORT="${WG_PORT}"
export PORT="51821"
export WG_DEVICE="${IFACE}"
export WG_DEFAULT_ADDRESS="${WG_DEFAULT_ADDRESS}"
export WG_DEFAULT_DNS="${WG_DEFAULT_DNS}"
export WG_ALLOWED_IPS="${WG_ALLOWED_IPS}"
export WG_PERSISTENT_KEEPALIVE="25"

# Правила NAT (используем -I вместо -A для FORWARD, чтобы обойти запрещающие правила Docker/HAOS)
export WG_POST_UP="iptables -I FORWARD 1 -i %i -j ACCEPT; iptables -I FORWARD 1 -o %i -j ACCEPT; iptables -t nat -A POSTROUTING -o ${IFACE} -j MASQUERADE"
export WG_POST_DOWN="iptables -D FORWARD -i %i -j ACCEPT; iptables -D FORWARD -o %i -j ACCEPT; iptables -t nat -D POSTROUTING -o ${IFACE} -j MASQUERADE"

# Обновляем PostUp/PostDown в существующем конфиге wg0.conf
if [ -f "${WG_DIR}/wg0.conf" ]; then
    sed -i '/^PostUp =/d' "${WG_DIR}/wg0.conf"
    sed -i '/^PostDown =/d' "${WG_DIR}/wg0.conf"
    sed -i "/^\[Interface\]/a PostUp = ${WG_POST_UP}\nPostDown = ${WG_POST_DOWN}" "${WG_DIR}/wg0.conf"
fi

echo "[INFO] Starting AmneziaWG Easy (Host: ${WG_HOST}, Port: ${WG_PORT}, Interface: ${IFACE})..."
cd /app
exec /usr/bin/dumb-init node server.js
