ARG BUILD_FROM
FROM $BUILD_FROM

RUN apk add --no-cache \
    python3 \
    py3-pip \
    jq \
    ffmpeg

COPY yandex-music-downloader-main.zip /tmp/
RUN pip3 install --no-cache-dir --break-system-packages /tmp/yandex-music-downloader-main.zip && \
    rm -f /tmp/yandex-music-downloader-main.zip

COPY run.sh /
COPY sync.py /
RUN chmod a+x /run.sh /sync.py

CMD [ "/run.sh" ]

