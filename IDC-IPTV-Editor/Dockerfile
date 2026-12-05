ARG BUILD_FROM=ghcr.io/home-assistant/amd64-base-python:3.12-alpine3.20
FROM ${BUILD_FROM}

WORKDIR /app
COPY app.py /app/app.py
COPY logo.png /app/logo.png
RUN mkdir -p /data /share
EXPOSE 8099
CMD ["python3", "-u", "/app/app.py"]
