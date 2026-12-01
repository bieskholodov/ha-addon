# Этап 1: Сборка актуального amneziawg-go с поддержкой Linux Kernel 6.18+
FROM golang:1.23-alpine AS builder

RUN apk add --no-cache git make
RUN REPO="amnezia-vpn/amneziawg-go" && \
    git clone --depth 1 "https://github.com{REPO}.git" /src && \
    cd /src && \
    CGO_ENABLED=0 go build -ldflags="-s -w" -o /amneziawg-go .

# Этап 2: Финальный образ аддона
FROM ghcr.io/w0rng/amnezia-wg-easy:latest

# Подменяем устаревший 2-летний amneziawg-go на свежесобранный
COPY --from=builder /amneziawg-go /usr/bin/amneziawg-go
RUN chmod +x /usr/bin/amneziawg-go

RUN apk add --no-cache jq iptables ip6tables bash curl iproute2 nginx && \
    NFT_BIN=$(command -v xtables-nft-multi || echo "/sbin/xtables-nft-multi") && \
    for cmd in iptables iptables-save iptables-restore ip6tables ip6tables-save ip6tables-restore; do \
        ln -sf "$NFT_BIN" "/sbin/${cmd}"; \
        ln -sf "$NFT_BIN" "/usr/sbin/${cmd}"; \
    done

COPY run.sh /run.sh
RUN chmod a+x /run.sh

ENTRYPOINT []
CMD [ "/run.sh" ]
