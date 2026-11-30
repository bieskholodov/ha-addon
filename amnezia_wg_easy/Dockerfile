ARG BUILD_FROM=ghcr.io/w0rng/amnezia-wg-easy:latest
FROM ${BUILD_FROM}

RUN apk add --no-cache jq iptables ip6tables bash curl

COPY run.sh /run.sh
RUN chmod a+x /run.sh

CMD [ "/run.sh" ]

