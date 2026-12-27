ARG PYTHON_IMAGE=python:3.12-slim-trixie@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76
FROM ${PYTHON_IMAGE}
WORKDIR /app
RUN mkdir -m 0700 /data && chown 10001:10001 /data
COPY musicflow ./musicflow
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=6s --start-period=15s CMD ["python", "-c", "import os, urllib.request; urllib.request.build_opener(urllib.request.ProxyHandler({})).open('http://'+os.environ['MUSICFLOW_HOST']+':'+os.environ['MUSICFLOW_PORT']+'/api/info',timeout=4).close()"]
CMD ["python", "-m", "musicflow.server"]
