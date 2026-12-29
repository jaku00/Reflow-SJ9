# Optional AirPlay bridge. Not part of the radio gateway and never published by CI.
ARG ALPINE_IMAGE=alpine:3.25.1@sha256:deacde40308b959536d03736c06b3d40e090189155a25fe244ec5c606cf9dc2e
FROM ${ALPINE_IMAGE} AS build
# Exact pins fail the build once Alpine replaces a revision. Then review and refresh them.
RUN apk add --no-cache \
    binutils=2.45.1-r1 cmake=4.3.4-r0 flac-dev=1.5.0-r0 fortify-headers=3.0.2-r0 \
    gcc=15.2.0-r9 git=2.56.1-r0 jansson-dev=2.15.1-r0 linux-headers=7.2.1-r0 \
    make=4.4.1-r4 musl-dev=1.2.6-r7 openssl-dev=3.5.10-r0 patch=2.8.1-r0
WORKDIR /build
COPY sources.lock ./
COPY build ./build
RUN sh build/fetch.sh sources.lock sources
COPY patches ./patches
COPY src ./policy
RUN sh build/patch.sh patches sources && sh build/build.sh sources policy out
RUN mkdir licenses && for name in $(ls sources); do \
      for file in sources/"$name"/LICENSE* sources/"$name"/COPYING*; do \
        if [ -f "$file" ]; then cp "$file" "licenses/$name.txt"; fi; done; done

FROM ${ALPINE_IMAGE}
RUN apk add --no-cache \
      apk-tools=3.0.15-r0 libapk=3.0.15-r0 busybox=1.38.0-r13 busybox-binsh=1.38.0-r13 \
      ssl_client=1.38.0-r13 flac-libs=1.5.0-r0 jansson=2.15.1-r0 libcrypto3=3.5.10-r0 \
      libogg=1.3.6-r0 libssl3=3.5.10-r0
COPY --from=build /build/out/airupnp /build/out/aircast /usr/local/bin/
COPY --from=build /build/licenses /usr/local/share/licenses/airconnect
COPY sources.lock /usr/local/share/licenses/airconnect/
COPY patches /usr/local/share/licenses/airconnect/patches
COPY --chmod=0555 entrypoint.sh /usr/local/bin/airconnect-entrypoint
USER 10001:10001
WORKDIR /
STOPSIGNAL SIGTERM
ENTRYPOINT ["/usr/local/bin/airconnect-entrypoint"]
