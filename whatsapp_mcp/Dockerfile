FROM ghcr.io/refaelsommer/ha-whatsapp-mcp-gateway:0.0.8@sha256:184b2357d483d41b2c0bf721aea62d2db86f20565e946b200bd95697b06ca999 AS tunnel
FROM ghcr.io/refaelsommer/ha-whatsapp-mcp-refael:0.1.41@sha256:a02e79e72440d6169918f8363ed671e33fa89f1dc3a6fa2908162874f1cf400e
COPY --from=tunnel /usr/local/bin/tunnel-client /usr/local/bin/tunnel-client
RUN /usr/local/bin/tunnel-client run --help >/dev/null
WORKDIR /app/single
COPY accounts.py workers.py worker_entry.py dashboard.py cloud_catalog.py cloud_listener.py scoped_endpoint.py session_restore.py policy_restore.py tunnel.py run.py ./
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ENTRYPOINT ["python3", "/app/single/run.py"]
