# AgentScan: people scan receipts and invoices in, agents read them over MCP. Everything lives in /data.
# Debian, not Alpine: the built-in reader runs on ONNX Runtime, which has no wheels for musl.
FROM python:3.13-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd -g 10001 scan && useradd -u 10001 -g scan -M -d /tmp -s /usr/sbin/nologin scan
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/data PORT=8000 HOME=/tmp
WORKDIR /app
COPY requirements.txt ./
# The OCR models come inside the rapidocr wheel: nothing is fetched when the service runs.
RUN pip install --no-cache-dir --only-binary=:all: -r requirements.txt
COPY server.py store.py reader.py ocr.py fields.py page.py entrypoint.sh ./
RUN mkdir -p /data && chown scan:scan /data
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/health', timeout=4)" || exit 1
# The entrypoint starts as root only to give /data to the user "scan", then runs the service as it.
ENTRYPOINT ["/app/entrypoint.sh"]
CMD ["python", "-u", "/app/server.py"]
