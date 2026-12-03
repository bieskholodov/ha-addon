FROM golang:1.24-alpine AS builder
RUN apk add --no-cache git make gcc musl-dev linux-headers

ENV GIT_HOST="github.com"
ENV GIT_ORG="amnezia-vpn"

RUN go install "${GIT_HOST}/${GIT_ORG}/amneziawg-go@latest" && \
    cp /go/bin/amneziawg-go /usr/local/bin/amneziawg-go

RUN git clone --depth 1 "https://${GIT_HOST}/${GIT_ORG}/amneziawg-tools.git" /src/awg-tools && \
    cd /src/awg-tools/src && make && make install WITH_WGQUICK=yes PREFIX=/usr

FROM https://github.com/bieskholodov/AmneziaWG-Easy/releases/latest

COPY --from=builder /usr/local/bin/amneziawg-go /usr/bin/amneziawg-go
COPY --from=builder /usr/bin/awg /usr/bin/awg
COPY --from=builder /usr/bin/awg-quick /usr/bin/awg-quick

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
