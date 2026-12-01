ARG BUILD_FROM
FROM ${BUILD_FROM}

RUN apk add --no-cache jq bash

COPY run.sh /run.sh
RUN chmod a+x /run.sh

ENTRYPOINT []
CMD ["/run.sh"]
