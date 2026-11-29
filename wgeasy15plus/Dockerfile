FROM ghcr.io/wg-easy/wg-easy:15.5.0

RUN apk add --no-cache nginx jq iptables-nft \
    && ln -sf /sbin/iptables-nft /sbin/iptables \
    && ln -sf /sbin/iptables-nft-save /sbin/iptables-save \
    && ln -sf /sbin/iptables-nft-restore /sbin/iptables-restore \
    && ln -sf /sbin/ip6tables-nft /sbin/ip6tables \
    && ln -sf /sbin/ip6tables-nft-save /sbin/ip6tables-save \
    && ln -sf /sbin/ip6tables-nft-restore /sbin/ip6tables-restore

COPY run.sh /run.sh
RUN chmod a+x /run.sh

CMD ["/run.sh"]
