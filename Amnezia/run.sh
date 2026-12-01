#!/usr/bin/env bash
set -e

CONFIG_PATH=/data/options.json

WG_HOST=$(jq -r '.wg_host // empty' "$CONFIG_PATH")
PASSWORD=$(jq -r '.password // empty' "$CONFIG_PATH")
WG_PORT=$(jq -r '.wg_port // 51820' "$CONFIG_PATH")
LANG_UI=$(jq -r '.lang // "ru"' "$CONFIG_PATH")
WG_DEFAULT_DNS=$(jq -r '.wg_default_dns // "1.1.1.1"' "$CONFIG_PATH")
WG_DEFAULT_ADDRESS=$(jq -r '.wg_default_address // "10.8.0.x"' "$CONFIG_PATH")
WG_ALLOWED_IPS=$(jq -r '.wg_allowed_ips // "0.0.0.0/0"' "$CONFIG_PATH")
RESET_DATA=$(jq -r '.reset_data // false' "$CONFIG_PATH")

if [ -z "$WG_HOST" ]; then
    echo "[ERROR] Параметр wg_host не задан в настройках аддона!"
    exit 1
fi

# Переключаем iptables на nftables (для ядра HAOS 6.18+)
NFT_BIN=$(command -v xtables-nft-multi || echo "/sbin/xtables-nft-multi")
for cmd in iptables iptables-save iptables-restore ip6tables ip6tables-save ip6tables-restore; do
    ln -sf "$NFT_BIN" "/sbin/${cmd}"
    ln -sf "$NFT_BIN" "/usr/sbin/${cmd}"
done
echo "[INFO] Switched iptables to iptables-nft"

# Определяем реальный сетевой интерфейс хоста (например, enp2s0)
DEFAULT_IFACE=$(ip route show default | awk '/default/ {print $5; exit}')
echo "[INFO] Container default interface: ${DEFAULT_IFACE}"

# Сброс данных при необходимости
if [ "$RESET_DATA" = "true" ]; then
    echo "[WARN] Сброс конфигурации WireGuard..."
    rm -rf /etc/wireguard/wg0.conf /etc/wireguard/wg0.json
fi

# Если в существующем wg0.conf прописан старый интерфейс eth0, меняем на актуальный
if [ -f /etc/wireguard/wg0.conf ] && [ -n "$DEFAULT_IFACE" ]; then
    sed -i "s/-o eth0/-o ${DEFAULT_IFACE}/g" /etc/wireguard/wg0.conf
fi

# КРИТИЧЕСКИ ВАЖНО для работы IPv4 в HAOS: включаем форвардинг и src_valid_mark
sysctl -w net.ipv4.ip_forward=1 || true
sysctl -w net.ipv4.conf.all.src_valid_mark=1 || true

# Вставляем правила FORWARD выше запрещающих правил Docker
iptables -C FORWARD -i wg0 -j ACCEPT 2>/dev/null || iptables -I FORWARD 1 -i wg0 -j ACCEPT
iptables -C FORWARD -o wg0 -j ACCEPT 2>/dev/null || iptables -I FORWARD 1 -o wg0 -j ACCEPT

# Экспортируем переменные для amnezia-wg-easy
export WG_HOST="$WG_HOST"
export WG_PORT="$WG_PORT"
export PORT="51821"
export LANG="$LANG_UI"
export WG_DEFAULT_DNS="$WG_DEFAULT_DNS"
export WG_DEFAULT_ADDRESS="$WG_DEFAULT_ADDRESS"
export WG_ALLOWED_IPS="$WG_ALLOWED_IPS"
export WG_DEVICE="$DEFAULT_IFACE"

if [ -n "$PASSWORD" ]; then
    export PASSWORD="$PASSWORD"
fi

echo "[INFO] Starting AmneziaWG Easy (Host: ${WG_HOST}, Interface: ${DEFAULT_IFACE}, AllowedIPs: ${WG_ALLOWED_IPS})..."

cd /app
exec node server.js
