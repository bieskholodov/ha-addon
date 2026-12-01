#!/usr/bin/env bash
set -e

CONFIG_PATH="/data/options.json"
WG_DATA_DIR="/config/amnezia-wg-easy"

mkdir -p "${WG_DATA_DIR}"

WG_HOST=$(jq -r '.wg_host // empty' "${CONFIG_PATH}")
PASSWORD=$(jq -r '.password // empty' "${CONFIG_PATH}")
WG_PORT=$(jq -r '.wg_port // 51820' "${CONFIG_PATH}")
LANG_UI=$(jq -r '.lang // "ru"' "${CONFIG_PATH}")
WG_DEFAULT_DNS=$(jq -r '.wg_default_dns // "1.1.1.1"' "${CONFIG_PATH}")
WG_DEFAULT_ADDRESS=$(jq -r '.wg_default_address // "10.8.0.x"' "${CONFIG_PATH}")
WG_ALLOWED_IPS=$(jq -r '.wg_allowed_ips // "0.0.0.0/0"' "${CONFIG_PATH}")
RESET_DATA=$(jq -r '.reset_data // false' "${CONFIG_PATH}")

if [ -z "${WG_HOST}" ]; then
  echo "[ОШИБКА] Не задан параметр 'wg_host' (внешний IP или домен). Укажите его в настройках аддона!"
  exit 1
fi

if [ -z "${PASSWORD}" ]; then
  echo "[ОШИБКА] Не задан параметр 'password' (пароль веб-интерфейса). Укажите его в настройках аддона!"
  exit 1
fi

if [ "${RESET_DATA}" = "true" ]; then
  echo "[ВНИМАНИЕ] Активирован параметр reset_data! Удаление старых конфигураций и ключей в ${WG_DATA_DIR}..."
  rm -rf "${WG_DATA_DIR:?}"/*
  echo "[ИНФО] Данные очищены. Не забудьте отключить 'reset_data' в настройках аддона."
fi

# Включаем IPv4 форвардинг для маршрутизации трафика клиентов
sysctl -w net.ipv4.ip_forward=1 >/dev/null 2>&1 || true
sysctl -w net.ipv4.conf.all.src_valid_mark=1 >/dev/null 2>&1 || true

# Связываем /etc/wireguard с постоянным хранилищем аддона
if [ -d "/etc/wireguard" ] && [ ! -L "/etc/wireguard" ]; then
  rm -rf /etc/wireguard
fi
ln -sfn "${WG_DATA_DIR}" /etc/wireguard

export WG_HOST="${WG_HOST}"
export PASSWORD="${PASSWORD}"
export WG_PORT="${WG_PORT}"
export PORT="51821"
export LANG="${LANG_UI}"
export WG_DEFAULT_DNS="${WG_DEFAULT_DNS}"
export WG_DEFAULT_ADDRESS="${WG_DEFAULT_ADDRESS}"
export WG_ALLOWED_IPS="${WG_ALLOWED_IPS}"

echo "[ИНФО] Запуск AmneziaWG Easy (Хост: ${WG_HOST}, Порт UDP: ${WG_PORT}, Веб-интерфейс: 51821)..."

if [ -f "/usr/bin/dumb-init" ]; then
  exec /usr/bin/dumb-init node /app/server.js
else
  exec node /app/server.js
fi
