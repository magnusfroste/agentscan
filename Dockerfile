# AgentScan: people scan receipts and invoices in, agents read them over MCP. Everything lives in /data.
FROM python:3.13-alpine
RUN apk add --no-cache poppler-utils su-exec \
 && addgroup -S -g 10001 scan && adduser -S -D -H -u 10001 -G scan scan
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/data PORT=8000
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir --only-binary=:all: -r requirements.txt
COPY server.py store.py reader.py page.py entrypoint.sh ./
RUN mkdir -p /data && chown scan:scan /data
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD wget -qO- http://127.0.0.1:8000/health || exit 1
# The entrypoint starts as root only to give /data to the user "scan", then runs the service as it.
ENTRYPOINT ["/app/entrypoint.sh"]
CMD ["python", "-u", "/app/server.py"]
