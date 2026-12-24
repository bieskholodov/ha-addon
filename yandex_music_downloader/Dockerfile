ARG BUILD_FROM
FROM $BUILD_FROM

RUN apk add --no-cache \
    python3 \
    py3-pip \
    jq \
    ffmpeg \
    git

RUN pip3 install --no-cache-dir --break-system-packages \
    git+https://github.com/llistochek/yandex-music-downloader/archive/main.zip

COPY run.sh /
COPY sync.py /
RUN chmod a+x /run.sh /sync.py

CMD [ "/run.sh" ]

