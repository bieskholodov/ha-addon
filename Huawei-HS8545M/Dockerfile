FROM ghcr.io/home-assistant/base:latest
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY app.py /app/app.py
COPY custom_components/huawei_wap_tracker /app/custom_components/huawei_wap_tracker
RUN python3 -m py_compile /app/app.py && python3 -m json.tool /app/custom_components/huawei_wap_tracker/manifest.json >/dev/null
EXPOSE 8097
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 CMD wget -q -O /dev/null http://127.0.0.1:8097/health || exit 1
CMD ["python3", "-u", "/app/app.py"]
