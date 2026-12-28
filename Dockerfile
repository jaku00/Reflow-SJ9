ARG PYTHON_IMAGE=python:3.12-alpine3.25@sha256:3ed2b2d6f92e4b4fce1ae0ea0e6759f05799626387ec288962e947565ab7d3dc
FROM ${PYTHON_IMAGE}
WORKDIR /app
# Security updates newer than the base image. Exact pins fail the build once Alpine
# replaces a revision. Then refresh the base digest and drop or update these pins.
RUN apk add --no-cache \
    apk-tools=3.0.15-r0 libapk=3.0.15-r0 \
    busybox=1.38.0-r13 busybox-binsh=1.38.0-r13 ssl_client=1.38.0-r13 \
    krb5-libs=1.22.5-r0 \
    sqlite-libs=3.54.1-r1
# The gateway has no PyPI dependencies, so the runtime needs no package installer.
RUN python -m pip uninstall --yes --root-user-action=ignore pip \
    && rm -rf /usr/local/lib/python3.12/ensurepip \
    && mkdir -m 0700 /data && chown 10001:10001 /data
COPY musicflow ./musicflow
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=6s --start-period=15s CMD ["python", "-c", "import os, urllib.request; urllib.request.build_opener(urllib.request.ProxyHandler({})).open('http://'+os.environ['MUSICFLOW_HOST']+':'+os.environ['MUSICFLOW_PORT']+'/api/info',timeout=4).close()"]
CMD ["python", "-m", "musicflow.server"]
