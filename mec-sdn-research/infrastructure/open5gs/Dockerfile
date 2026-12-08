ARG BASE_IMAGE
FROM ${BASE_IMAGE}

ARG OPEN5GS_COMMIT
ARG OPEN5GS_ARCHIVE_SHA256
ARG FREEDIAMETER_REV
ARG LIBTINS_REV
ARG PROMETHEUS_CLIENT_C_REV
ARG USRSCTP_REV

RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    bison build-essential ca-certificates cmake curl flex git iproute2 libbson-dev \
    libcurl4-gnutls-dev libgcrypt20-dev libgnutls28-dev libidn-dev libmicrohttpd-dev \
    libmongoc-dev libnghttp2-dev libsctp-dev libssl-dev libtalloc-dev libtins-dev \
    libyaml-dev meson netbase ninja-build pkg-config python3-setuptools python3-wheel \
    && rm -rf /var/lib/apt/lists/*

RUN set -eux; \
    curl -fL --retry 3 "https://codeload.github.com/open5gs/open5gs/tar.gz/${OPEN5GS_COMMIT}" -o /tmp/source.tar.gz; \
    echo "${OPEN5GS_ARCHIVE_SHA256}  /tmp/source.tar.gz" | sha256sum -c -; \
    mkdir /tmp/open5gs; \
    tar -xzf /tmp/source.tar.gz --strip-components=1 -C /tmp/open5gs; \
    cd /tmp/open5gs; \
    sed -i "s/^revision = .*/revision = ${FREEDIAMETER_REV}/" subprojects/freeDiameter.wrap; \
    sed -i "s/^revision = .*/revision = ${LIBTINS_REV}/" subprojects/libtins.wrap; \
    sed -i "s/^revision = .*/revision = ${PROMETHEUS_CLIENT_C_REV}/" subprojects/prometheus-client-c.wrap; \
    sed -i "s/^revision = .*/revision = ${USRSCTP_REV}/" subprojects/usrsctp.wrap; \
    meson setup build --prefix=/usr/local --libdir=lib --buildtype=release; \
    ninja -C build -j2; \
    ninja -C build install; \
    install -D -m 0644 LICENSE /usr/local/share/doc/open5gs/LICENSE; \
    ldconfig; \
    for nf in nrf scp amf smf upf ausf udm udr nssf pcf bsf; do \
        "/usr/local/bin/open5gs-${nf}d" -v; \
    done; \
    curl --version | grep -w HTTP2; \
    cd /; \
    rm -rf /tmp/open5gs /tmp/source.tar.gz

LABEL org.opencontainers.image.source="https://github.com/open5gs/open5gs"
LABEL org.opencontainers.image.revision="${OPEN5GS_COMMIT}"
COPY --chmod=755 upf-entrypoint.sh /usr/local/bin/mec-upf
