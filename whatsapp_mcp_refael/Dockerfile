# Pinned upstream source, with a bounded download-only cap increase.
FROM golang:1.27.3-alpine3.23@sha256:7fd63dd7c37f5ddaef15bd8fd3f3e4f90f0d50cd9cae255c7cf73887a494d8df AS upstream
ARG APP_VERSION=0.1.26
WORKDIR /src
RUN apk add --no-cache ca-certificates curl patch
RUN curl -fsSL https://codeload.github.com/StephanMeijer/whatsapp-mcp/tar.gz/cae6b92eb3d750957beebf4b7d7f64c8033f9097 -o /tmp/source.tar.gz \
 && echo '689a192da5fa4e60dbc0123922178a8368ff727b1ebc2bdce64c467da8617413  /tmp/source.tar.gz' | sha256sum -c - \
 && tar -xzf /tmp/source.tar.gz --strip-components=1 \
 && rm /tmp/source.tar.gz
# Keep normal MCP responses bounded and stream large downloads separately.
COPY media-stream.patch /tmp/media-stream.patch
COPY activity-events.patch /tmp/activity-events.patch
COPY edit-events.patch /tmp/edit-events.patch
COPY invocation-events.patch /tmp/invocation-events.patch
COPY chat-aliases.patch /tmp/chat-aliases.patch
COPY typing.patch /tmp/typing.patch
COPY media-limit-fix.patch /tmp/media-limit-fix.patch
COPY reply-context.patch /tmp/reply-context.patch
COPY large-media-send.patch /tmp/large-media-send.patch
COPY cloud-read-identity.patch /tmp/cloud-read-identity.patch
COPY cloud-write-preflight.patch /tmp/cloud-write-preflight.patch
RUN patch -p1 < /tmp/media-stream.patch \
 && patch -p1 < /tmp/activity-events.patch \
 && patch -p1 < /tmp/edit-events.patch \
 && patch -p1 < /tmp/invocation-events.patch \
 && patch -p1 < /tmp/chat-aliases.patch \
 && patch -p1 < /tmp/typing.patch \
 && patch -p1 < /tmp/media-limit-fix.patch \
 && patch -p1 < /tmp/reply-context.patch \
 && patch -p1 < /tmp/large-media-send.patch \
 && patch -p1 < /tmp/cloud-read-identity.patch \
 && patch -p1 < /tmp/cloud-write-preflight.patch \
 && rm /tmp/cloud-write-preflight.patch /tmp/cloud-read-identity.patch /tmp/large-media-send.patch /tmp/reply-context.patch /tmp/media-limit-fix.patch /tmp/typing.patch /tmp/chat-aliases.patch /tmp/media-stream.patch /tmp/activity-events.patch /tmp/edit-events.patch /tmp/invocation-events.patch \
 && gofmt -w internal/wa/changes.go internal/wa/events.go internal/wa/media.go cmd/whatsapp-mcp/main.go \
 && CGO_ENABLED=0 go test ./internal/wa ./internal/store ./internal/chatalias ./internal/mcpserver ./cmd/whatsapp-mcp \
 && CGO_ENABLED=0 go build -trimpath -buildvcs=false -ldflags "-s -w -X main.version=0.6.1-ha-${APP_VERSION}" -o /whatsapp-mcp ./cmd/whatsapp-mcp
FROM python:3.13-alpine
COPY --from=upstream /whatsapp-mcp /usr/local/bin/whatsapp-mcp
RUN apk add --no-cache ca-certificates su-exec openssl nginx
COPY run.py /run.py
COPY slack_signal.py /slack_signal.py
ENTRYPOINT ["python3", "/run.py"]
