#!/usr/bin/with-contenv bashio

CONFIG_PATH=/data/options.json

export YMD_TOKEN=$(jq --raw-output '.token // empty' "$CONFIG_PATH")
export YMD_SAVE_DIR=$(jq --raw-output '.save_dir // "/media/YandexLiked"' "$CONFIG_PATH")
export YMD_QUALITY=$(jq --raw-output '.quality // 2' "$CONFIG_PATH")
export YMD_EMBED_COVER=$(jq --raw-output '.embed_cover // true' "$CONFIG_PATH")
export YMD_SKIP_EXISTING=$(jq --raw-output '.skip_existing // true' "$CONFIG_PATH")
export YMD_PATH_PATTERN=$(jq --raw-output '.path_pattern // "#album-artist/#album/#number - #title"' "$CONFIG_PATH")
export YMD_LYRICS_FORMAT=$(jq --raw-output '.lyrics_format // "none"' "$CONFIG_PATH")

bashio::log.info "Запуск синхронизации избранных треков Яндекс Музыки..."
python3 /sync.py
bashio::log.info "Работа дополнения завершена."
