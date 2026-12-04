FROM ghcr.io/bieskholodov/amneziawg-easy@sha256:fb5461274ae58d820ce431df275ee961cee87f6aadf6987a2d30569f1b9027be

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
    CMD curl -fsS http://127.0.0.1:8099/ >/dev/null || exit 1

ENTRYPOINT []
CMD [ "/bin/sh", "/run.sh" ]
