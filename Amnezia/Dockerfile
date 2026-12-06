FROM ghcr.io/bieskholodov/amneziawg-easy@sha256:c6bce6521b89f4fc29dbe86aa06f5046a6fcd71852dd19e5eaf33e5c9724310d

RUN apk add --no-cache jq iptables ip6tables bash curl iproute2 nginx ethtool && \
    mkdir -p /run/nginx && \
    NFT_BIN=$(command -v xtables-nft-multi || echo "/sbin/xtables-nft-multi") && \
    for cmd in iptables iptables-save iptables-restore ip6tables ip6tables-save ip6tables-restore; do \
        ln -sf "$NFT_BIN" "/sbin/${cmd}"; \
        ln -sf "$NFT_BIN" "/usr/sbin/${cmd}"; \
    done

COPY run.sh /run.sh
RUN sed -i 's/\r$//' /run.sh && chmod a+x /run.sh

HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
    CMD curl -fsS http://127.0.0.1:51823/ >/dev/null || exit 1

ENTRYPOINT []
CMD [ "/bin/sh", "/run.sh" ]
