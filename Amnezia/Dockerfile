FROM golang:1.25-alpine AS builder
RUN HOST="git""hub.com" && \
    CGO_ENABLED=0 GOBIN=/ go install -ldflags="-s -w" "${HOST}/amnezia-vpn/amneziawg-go@latest"

FROM ghcr.io/w0rng/amnezia-wg-easy:latest

COPY --from=builder /amneziawg-go /usr/bin/amneziawg-go-bin
RUN chmod +x /usr/bin/amneziawg-go-bin && \
    printf '#!/bin/sh\nexport WG_I_PREFER_BUGGY_USERSPACE_TO_POLISHED_KMOD=1\nexec /usr/bin/amneziawg-go-bin "$@"\n' > /usr/bin/amneziawg-go && \
    chmod +x /usr/bin/amneziawg-go && \
    ln -sf /usr/bin/amneziawg-go /usr/bin/wireguard-go && \
    ln -sf /usr/bin/amneziawg-go /usr/local/bin/amneziawg-go && \
    ln -sf /usr/bin/amneziawg-go /usr/local/bin/wireguard-go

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
