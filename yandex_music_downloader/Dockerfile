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
    pip3 install --no-cache-dir --break-system-packages /tmp/ymd.zip && \
    rm -f /tmp/ymd.zip

COPY run.sh /
COPY sync.py /
RUN chmod a+x /run.sh /sync.py

CMD [ "/run.sh" ]
