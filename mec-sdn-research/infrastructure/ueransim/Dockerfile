ARG BASE_IMAGE
FROM ${BASE_IMAGE} AS build

ARG UERANSIM_COMMIT
ARG UERANSIM_ARCHIVE_SHA256

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential ca-certificates cmake curl libsctp-dev ninja-build \
    && rm -rf /var/lib/apt/lists/*

RUN set -eu; \
    curl -fsSL --retry 3 "https://codeload.github.com/aligungr/UERANSIM/tar.gz/${UERANSIM_COMMIT}" -o /tmp/ueransim.tar.gz; \
    echo "${UERANSIM_ARCHIVE_SHA256}  /tmp/ueransim.tar.gz" | sha256sum -c -; \
    mkdir /src; \
    tar -xzf /tmp/ueransim.tar.gz --strip-components=1 -C /src; \
    cmake -S /src -B /build -G Ninja -DCMAKE_BUILD_TYPE=Release; \
    cmake --build /build --parallel 2 --target nr-gnb nr-ue nr-cli

FROM ${BASE_IMAGE}
ARG UERANSIM_COMMIT

RUN apt-get update && apt-get install -y --no-install-recommends \
    iproute2 iputils-ping libcap2-bin libsctp1 \
    && rm -rf /var/lib/apt/lists/*

# Use Linux ICMP datagram sockets without granting CAP_NET_RAW to the UE.
RUN if [ -n "$(getcap /usr/bin/ping)" ]; then setcap -r /usr/bin/ping; fi

COPY --from=build /build/nr-gnb /build/nr-ue /build/nr-cli /usr/local/bin/
COPY --from=build /src/LICENSE /usr/local/share/doc/ueransim/LICENSE
LABEL org.opencontainers.image.source="https://github.com/aligungr/UERANSIM"
LABEL org.opencontainers.image.revision="${UERANSIM_COMMIT}"
WORKDIR /tmp
