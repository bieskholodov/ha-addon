#!/usr/bin/with-contenv bashio

CONFIG_PATH=/data/options.json

export YMD_TOKEN=$(jq --raw-output '.token // empty' "$CONFIG_PATH")
export YMD_SAVE_DIR=$(jq --raw-output '.save_dir // "/media/YandexLiked"' "$CONFIG_PATH")

bashio::log.info "Запуск веб-интерфейса Yandex Music Downloader на порту 8099..."
exec gunicorn --config /gunicorn.conf.py app:app

