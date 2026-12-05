FROM ghcr.io/refaelsommer/ha-whatsapp-mcp-refael:0.1.41
WORKDIR /app/single
COPY accounts.py workers.py dashboard.py run.py ./
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ENTRYPOINT ["python3", "/app/single/run.py"]
