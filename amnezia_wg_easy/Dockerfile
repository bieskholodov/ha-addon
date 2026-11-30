ARG BUILD_FROM=ghcr.io/imbtqd/amnezia-wg-easy:latest
FROM ${BUILD_FROM}

RUN apk add --no-cache jq

COPY run.sh /run.sh
RUN chmod a+x /run.sh

ENTRYPOINT ["/run.sh"]
