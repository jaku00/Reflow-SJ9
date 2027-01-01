ARG PYTHON_IMAGE=python:3.12-alpine3.25@sha256:3ed2b2d6f92e4b4fce1ae0ea0e6759f05799626387ec288962e947565ab7d3dc
FROM ${PYTHON_IMAGE}
WORKDIR /app
# Security updates newer than the base image. Exact pins fail the build once Alpine
# replaces a revision. Then refresh the base digest and drop or update these pins.
RUN apk add --no-cache \
    apk-tools=3.0.15-r0 libapk=3.0.15-r0 \
    busybox=1.38.0-r13 busybox-binsh=1.38.0-r13 ssl_client=1.38.0-r13 \
    krb5-libs=1.22.5-r0
# Favorites use an INI file. Delete Python's SQLite binding, then recompute the base
# image's runtime dependency package with its own linkage scan so that apk itself
# removes sqlite-libs as unneeded. tests/image_inventory.py checks the result.
RUN set -eu; \
    rm -r /usr/local/lib/python3.12/sqlite3; \
    rm /usr/local/lib/python3.12/lib-dynload/_sqlite3.*.so; \
    find /usr/local -type f -executable -not -name '*tkinter*' \
        -exec scanelf --needed --nobanner --format '%n#p' '{}' ';' \
        | tr ',' '\n' | sort -u \
        | awk 'system("[ -e /usr/local/lib/" $1 " ]") == 0 { next } { print "so:" $1 }' \
        | xargs -rt apk add --no-network --virtual .python-rundeps; \
    if apk info -e sqlite-libs; then exit 1; fi
# Pinned CPython 3.12 AMD64 wheels for Cast DeviceAuth. No runtime installer.
COPY cast-requirements.txt /tmp/cast-requirements.txt
RUN python -m pip install --no-cache-dir --require-hashes --only-binary=:all: -r /tmp/cast-requirements.txt \
    && python -c "from cryptography import x509; from cryptography.hazmat.primitives.asymmetric import rsa"
RUN python -m pip uninstall --yes --root-user-action=ignore pip \
    && rm -rf /usr/local/lib/python3.12/ensurepip \
    && mkdir -m 0700 /data && chown 10001:10001 /data
COPY musicflow ./musicflow
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=6s --start-period=15s CMD ["python", "-c", "import os, urllib.request; urllib.request.build_opener(urllib.request.ProxyHandler({})).open('http://'+os.environ['MUSICFLOW_HOST']+':'+os.environ['MUSICFLOW_PORT']+'/api/info',timeout=4).close()"]
CMD ["python", "-m", "musicflow.server"]
