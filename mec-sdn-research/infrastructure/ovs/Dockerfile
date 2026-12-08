ARG BASE_IMAGE
FROM ${BASE_IMAGE}

RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    iproute2 openvswitch-switch python3 util-linux \
    && rm -rf /var/lib/apt/lists/*

COPY probe.py /usr/local/share/mec-n6/probe.py
COPY link.sh /usr/local/share/mec-n6/link.sh
