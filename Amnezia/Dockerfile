FROM ghcr.io/spcfox/amnezia-wg-easy:latest

RUN apk add --no-cache jq iptables ip6tables bash curl iproute2 nginx ethtool && \
    NFT_BIN=$(command -v xtables-nft-multi || echo "/sbin/xtables-nft-multi") && \
    for cmd in iptables iptables-save iptables-restore ip6tables ip6tables-save ip6tables-restore; do \
        ln -sf "$NFT_BIN" "/sbin/${cmd}"; \
        ln -sf "$NFT_BIN" "/usr/sbin/${cmd}"; \
    done

COPY run.sh /run.sh
RUN sed -i 's/\r$//' /run.sh && chmod a+x /run.sh

ENTRYPOINT []
CMD [ "/bin/sh", "/run.sh" ]
