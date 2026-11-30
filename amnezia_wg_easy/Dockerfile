ARG BUILD_FROM=ghcr.io/w0rng/amnezia-wg-easy:latest
FROM ${BUILD_FROM}

RUN apk add --no-cache jq iptables ip6tables bash curl && \
    ln -sf /sbin/xtables-nft-multi /sbin/iptables && \
    ln -sf /sbin/xtables-nft-multi /sbin/iptables-save && \
    ln -sf /sbin/xtables-nft-multi /sbin/iptables-restore && \
    ln -sf /sbin/xtables-nft-multi /sbin/ip6tables && \
    ln -sf /sbin/xtables-nft-multi /sbin/ip6tables-save && \
    ln -sf /sbin/xtables-nft-multi /sbin/ip6tables-restore

COPY run.sh /run.sh
RUN chmod a+x /run.sh

CMD [ "/run.sh" ]

