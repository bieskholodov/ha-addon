#!/usr/bin/env bashio
set -e

# Автоматически определяем основной сетевой интерфейс хоста (в HA OS это обычно enp1s0/end0, а не eth0)
DEFAULT_IFACE=$(ip -4 route show default | awk '{print $5}' | head -n1)
if [ -z "$DEFAULT_IFACE" ]; then
    DEFAULT_IFACE="eth0"
fi

bashio::log.info "Detected default network interface: ${DEFAULT_IFACE}"

# Читаем настройки из config.yaml аддона (если они заданы)
export WG_HOST=$(bashio::config 'host')
export PASSWORD_HASH=$(bashio::config 'password_hash')
export WG_PORT=$(bashio::config 'port' '51820')
export WG_DEFAULT_ADDRESS=$(bashio::config 'default_address' '10.8.0.x')
export WG_DEFAULT_DNS=$(bashio::config 'default_dns' '1.1.1.1, 8.8.8.8')
export WG_ALLOWED_IPS=$(bashio::config 'allowed_ips' '0.0.0.0/0')
export WG_PERSISTENT_KEEPALIVE=$(bashio::config 'persistent_keepalive' '25')
export WG_DEVICE="${DEFAULT_IFACE}"
export PORT="51821"

# Директория хранения конфигов в постоянном разделе HA OS
export WG_CONFIG_PATH="/data/wireguard"
mkdir -p "${WG_CONFIG_PATH}"

# Включаем форвардинг (игнорируем ошибку, если в HA OS уже включено на уровне ядра)
sysctl -w net.ipv4.ip_forward=1 2>/dev/null || true

# Переопределяем PostUp и PostDown:
# 1. Вешаем NAT строго на реальный интерфейс (${DEFAULT_IFACE})
# 2. Правила ip6tables оборачиваем в '|| true', чтобы скрипт не падал, если IPv6 на хосте отключен
export WG_POST_UP="iptables -A FORWARD -i %i -j ACCEPT; iptables -A FORWARD -o %i -j ACCEPT; iptables -t nat -A POSTROUTING -o ${DEFAULT_IFACE} -j MASQUERADE; ip6tables -A FORWARD -i %i -j ACCEPT 2>/dev/null || true; ip6tables -t nat -A POSTROUTING -o ${DEFAULT_IFACE} -j MASQUERADE 2>/dev/null || true"
export WG_POST_DOWN="iptables -D FORWARD -i %i -j ACCEPT; iptables -D FORWARD -o %i -j ACCEPT; iptables -t nat -D POSTROUTING -o ${DEFAULT_IFACE} -j MASQUERADE; ip6tables -D FORWARD -i %i -j ACCEPT 2>/dev/null || true; ip6tables -t nat -D POSTROUTING -o ${DEFAULT_IFACE} -j MASQUERADE 2>/dev/null || true"

bashio::log.info "Starting AmneziaWG Easy on ${WG_HOST}:${WG_PORT} (interface ${WG_DEVICE})..."

exec /usr/bin/dumb-init node server.js
