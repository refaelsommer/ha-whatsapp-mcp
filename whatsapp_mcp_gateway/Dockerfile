FROM python:3.13-slim-bookworm
ARG TARGETARCH
ARG BUILD_ARCH
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl unzip && rm -rf /var/lib/apt/lists/*
RUN set -eu; arch="${TARGETARCH:-${BUILD_ARCH}}"; \
    case "$arch" in arm64|aarch64) arch=arm64; checksum=cc2a577822ff9496ceca7e4e1d414f6e217f4a3bbd3e2e0a10773b5656f21661;; \
    amd64) checksum=6705617905a007c3985e97833d809d451777ad6288d64d5fcbc08295db644f60;; *) exit 1;; esac; \
    curl -fsSL "https://github.com/openai/tunnel-client/releases/download/v0.0.22/tunnel-client-v0.0.22-linux-${arch}.zip" -o /tmp/tunnel.zip; \
    echo "$checksum  /tmp/tunnel.zip" | sha256sum -c -; \
    unzip -q /tmp/tunnel.zip -d /tmp/tunnel; \
    find /tmp/tunnel -type f -name tunnel-client -exec install -m 0755 '{}' /usr/local/bin/tunnel-client \;; \
    test -x /usr/local/bin/tunnel-client; rm -rf /tmp/tunnel /tmp/tunnel.zip
WORKDIR /app
COPY pilot.py run.py synthetic.py read_policy.py read_config.py upstream.py send_ledger.py write_policy.py write_worker.py write_config.py file_send.py dashboard.py /app/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ENTRYPOINT ["python3", "/app/run.py"]
