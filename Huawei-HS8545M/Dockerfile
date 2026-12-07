ARG BUILD_FROM=ghcr.io/home-assistant/amd64-base-python:3.12-alpine3.20
FROM ${BUILD_FROM}
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PORT=8097
WORKDIR /app
COPY app.py http_discovery.py /app/
RUN python3 -m py_compile /app/app.py /app/http_discovery.py
EXPOSE 8097
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 CMD wget -q -O /dev/null http://127.0.0.1:8097/health || exit 1
CMD ["python3", "-u", "/app/app.py"]
