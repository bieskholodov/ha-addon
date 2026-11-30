ARG BUILD_FROM=ghcr.io/w0rng/amnezia-wg-easy:latest
FROM ${BUILD_FROM}

RUN apk add --no-cache jq iptables ip6tables && \
    if [ -f /sbin/iptables-nft ]; then \
        ln -sf /sbin/iptables-nft /sbin/iptables; \
        ln -sf /sbin/ip6tables-nft /sbin/ip6tables; \
    fi

COPY run.sh /run.sh
RUN chmod a+x /run.sh

CMD [ "/run.sh" ]
