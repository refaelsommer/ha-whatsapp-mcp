# Pinned upstream source, with a bounded download-only cap increase.
FROM golang:1.27.3-alpine3.23@sha256:7fd63dd7c37f5ddaef15bd8fd3f3e4f90f0d50cd9cae255c7cf73887a494d8df AS upstream
WORKDIR /src
RUN apk add --no-cache ca-certificates curl
RUN curl -fsSL https://codeload.github.com/StephanMeijer/whatsapp-mcp/tar.gz/cae6b92eb3d750957beebf4b7d7f64c8033f9097 -o /tmp/source.tar.gz \
 && echo '689a192da5fa4e60dbc0123922178a8368ff727b1ebc2bdce64c467da8617413  /tmp/source.tar.gz' | sha256sum -c - \
 && tar -xzf /tmp/source.tar.gz --strip-components=1 \
 && rm /tmp/source.tar.gz
# Preserve the original 16 MiB send limit; only raise downloads to 64 MiB.
RUN grep -q '^const MaxMediaBytes = 16 << 20$' internal/wa/media.go \
 && sed -i 's/MaxMediaBytes/MaxDownloadMediaBytes/g; s/^const MaxDownloadMediaBytes = 16 << 20$/const MaxMediaBytes = 16 << 20\nconst MaxDownloadMediaBytes = 64 << 20/' internal/wa/media.go \
 && grep -q '^const MaxDownloadMediaBytes = 64 << 20$' internal/wa/media.go \
 && CGO_ENABLED=0 go build -trimpath -buildvcs=false -ldflags '-s -w -X main.version=0.6.1-ha-media64' -o /whatsapp-mcp ./cmd/whatsapp-mcp
FROM python:3.13-alpine
COPY --from=upstream /whatsapp-mcp /usr/local/bin/whatsapp-mcp
RUN apk add --no-cache ca-certificates su-exec openssl nginx
COPY run.py /run.py
ENTRYPOINT ["python3", "/run.py"]
