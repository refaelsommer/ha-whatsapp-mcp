FROM ghcr.io/stephanmeijer/whatsapp-mcp:0.6.1 AS upstream
FROM python:3.13-alpine
COPY --from=upstream /whatsapp-mcp /usr/local/bin/whatsapp-mcp
RUN apk add --no-cache ca-certificates su-exec openssl nginx
COPY run.py /run.py
ENTRYPOINT ["python3", "/run.py"]
