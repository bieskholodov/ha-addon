ARG BUILD_FROM=ghcr.io/w0rng/amnezia-wg-easy:latest
FROM ${BUILD_FROM}

RUN apk add --no-cache jq iptables ip6tables iptables-legacy bash curl iproute2 && \
    for cmd in iptables iptables-save iptables-restore ip6tables ip6tables-save ip6tables-restore; do \
        ln -sf /sbin/xtables-nft-multi "/sbin/${cmd}"; \
        ln -sf /sbin/xtables-nft-multi "/usr/sbin/${cmd}"; \
    done

COPY run.sh /run.sh
RUN chmod a+x /run.sh

WORKDIR /app
CMD [ "/run.sh" ]
