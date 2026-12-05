FROM ghcr.io/refaelsommer/ha-whatsapp-mcp-gateway:0.0.8@sha256:184b2357d483d41b2c0bf721aea62d2db86f20565e946b200bd95697b06ca999 AS tunnel
FROM ghcr.io/refaelsommer/ha-whatsapp-mcp-refael:0.1.42@sha256:e99da297b16febc027bfd063ce47db4b2b32fdd2dbe2c0ccbab86e7da01c97c8
COPY --from=tunnel /usr/local/bin/tunnel-client /usr/local/bin/tunnel-client
RUN /usr/local/bin/tunnel-client run --help >/dev/null
WORKDIR /app/single
RUN cp /cloud_provision.py ./cloud_provision.py
COPY icon.png accounts.py workers.py worker_entry.py worker_policy.py worker_http.py dashboard.py cloud_catalog.py cloud_listener.py scoped_endpoint.py session_restore.py policy_restore.py tunnel.py run.py ./
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ENTRYPOINT ["python3", "/app/single/run.py"]
