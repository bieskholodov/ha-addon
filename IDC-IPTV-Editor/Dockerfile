ARG BUILD_FROM=python:3.12-alpine
FROM ${BUILD_FROM}

ENV PORT=8098 \
    DATA_DIR=/data \
    IDC_STANDALONE=0 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY app.py /app/app.py
COPY logo.png /app/logo.png
COPY docker-entrypoint.sh /app/docker-entrypoint.sh
RUN chmod 755 /app/docker-entrypoint.sh \
    && mkdir -p /data/www/idc_logos \
    && python3 -m py_compile /app/app.py

EXPOSE 8098
VOLUME ["/data"]
ENTRYPOINT ["/app/docker-entrypoint.sh"]
CMD ["python3", "-u", "/app/app.py"]
