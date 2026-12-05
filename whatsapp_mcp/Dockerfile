FROM ghcr.io/refaelsommer/ha-whatsapp-mcp-refael:0.1.41@sha256:a02e79e72440d6169918f8363ed671e33fa89f1dc3a6fa2908162874f1cf400e
WORKDIR /app/single
COPY accounts.py workers.py dashboard.py cloud_catalog.py cloud_listener.py scoped_endpoint.py run.py ./
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ENTRYPOINT ["python3", "/app/single/run.py"]
