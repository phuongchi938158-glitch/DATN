#!/bin/sh
set -eu

# Runs only in the UPF container network namespace.
if ! ip link show dev "$UE_TUN" >/dev/null 2>&1; then
    ip tuntap add dev "$UE_TUN" mode tun
fi
ip address replace "$UE_GATEWAY_CIDR" dev "$UE_TUN"
ip link set "$UE_TUN" up
exec /usr/local/bin/open5gs-upfd -c /etc/mec-core/upf.yaml
