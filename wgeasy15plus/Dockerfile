FROM ghcr.io/wg-easy/wg-easy:15.5.0

RUN if command -v apt-get >/dev/null 2>&1; then \
        apt-get update && apt-get install -y --no-install-recommends nginx jq iptables && rm -rf /var/lib/apt/lists/*; \
    else \
        apk add --no-cache nginx jq iptables; \
    fi \
    && if command -v update-alternatives >/dev/null 2>&1; then \
        update-alternatives --set iptables /usr/sbin/iptables-nft || true; \
        update-alternatives --set ip6tables /usr/sbin/ip6tables-nft || true; \
    fi

COPY run.sh /run.sh
RUN chmod a+x /run.sh

CMD ["/run.sh"]


