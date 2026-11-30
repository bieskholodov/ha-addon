ARG BUILD_FROM=rylorin/amnezia-wg-easy:latest
FROM ${BUILD_FROM}

# Устанавливаем jq для чтения настроек из /data/options.json
RUN apk add --no-cache jq || (apt-get update && apt-get install -y jq && rm -rf /var/lib/apt/lists/*)

COPY run.sh /run.sh
RUN chmod a+x /run.sh

CMD [ "/run.sh" ]
