FROM golang:1.25-alpine AS builder
RUN apk add --no-cache git && \
    HOST="git""hub.com" && \
    git clone --depth 1 "https://${HOST}/amnezia-vpn/amneziawg-go.git" /src && \
    cd /src && \
    awk '/Running amneziawg-go is not required/{p=1} !p{print} /os\.Exit/{if(p){p=0}}' main.go > main.go.new && \
    sed -i '/Running amneziawg-go is not required/,/os\.Exit(0)/d' main.go && \
    CGO_ENABLED=0 go build -ldflags="-s -w" -o /amneziawg-go .

FROM ghcr.io/w0rng/amnezia-wg-easy:latest

COPY --from=builder /amneziawg-go /usr/bin/amneziawg-go
RUN chmod +x /usr/bin/amneziawg-go && \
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
