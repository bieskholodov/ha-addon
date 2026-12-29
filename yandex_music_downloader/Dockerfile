ARG BUILD_FROM=ghcr.io/home-assistant/amd64-base:latest
FROM $BUILD_FROM

RUN apk add --no-cache \
    python3 \
    py3-pip \
    curl \
    jq \
    ffmpeg

RUN DOMAIN="github.com" && \
    REPO="llistochek/yandex-music-downloader" && \
    curl -fL "https://${DOMAIN}/${REPO}/archive/refs/heads/main.zip" -o /tmp/ymd.zip && \
    pip3 install --no-cache-dir --break-system-packages flask gunicorn mutagen "yandex-music==3.3.1" /tmp/ymd.zip && \
    rm -f /tmp/ymd.zip

COPY patch_ymd.py /patch_ymd.py
RUN python3 /patch_ymd.py

COPY gunicorn.conf.py /gunicorn.conf.py
COPY run.sh /
COPY app.py /
COPY templates /templates
RUN chmod a+x /run.sh

CMD [ "/run.sh" ]
