#!/usr/bin/env bash
set -euo pipefail

operation=$1
owner=mec-n6-phase3
within() { nsenter --target "$1" --net "${@:2}"; }
ovs() { ovs-vsctl --timeout=5 "$@"; }
flows() { ovs-ofctl --timeout=8 -O "$PROTOCOL" "$@"; }
owned() {
  [[ "$(ovs --if-exists get Bridge "$BRIDGE" external_ids:owner | tr -d '"')" == "$owner" ]]
}
edge_owned() {
  owned || { echo "OVS bridge ownership check failed: $BRIDGE" >&2; return 1; }
  [[ "$(ovs port-to-br "$EDGE_PORT")" == "$BRIDGE" ]] ||
    { echo "OVS edge port is outside $BRIDGE" >&2; return 1; }
}
read_policing() {
  ovs get Interface "$EDGE_PORT" ingress_policing_rate ingress_policing_burst
}
clean() {
  if ovs br-exists "$BRIDGE"; then
    owned || { echo "Refusing to remove unowned OVS bridge $BRIDGE" >&2; return 1; }
    local ports
    ports="$(ovs list-ports "$BRIDGE")"
    while IFS= read -r port; do
      if [[ -n "$port" && "$port" != "$UPF_PORT" && "$port" != "$EDGE_PORT" ]]; then
        echo "Refusing to remove bridge with unexpected port $port" >&2
        return 1
      fi
    done <<<"$ports"
    ovs del-br "$BRIDGE"
  fi
  for port in "$UPF_PORT" "$EDGE_PORT"; do
    if ip link show dev "$port" >/dev/null 2>&1; then
      if ! ip -d link show dev "$port" | grep -F "alias $owner" >/dev/null; then
        echo "Refusing to remove unowned interface $port" >&2
        return 1
      fi
      ip link del dev "$port"
    fi
  done
}
pair() {
  local host=$1 peer=$2 pid=$3 cidr=$4 number=$5
  ip link add "$host" type veth peer name "$peer"
  ip link set dev "$host" alias "$owner"
  ip link set dev "$peer" netns "$pid"
  ip link set dev "$host" up
  within "$pid" ip address add "$cidr" dev "$peer"
  within "$pid" ip link set dev "$peer" up
  ovs add-port "$BRIDGE" "$host" -- set Interface "$host" ofport_request="$number"
  [[ "$(ovs get Interface "$host" ofport)" == "$number" ]]
}

case "$operation" in
  apply)
    if ovs br-exists "$BRIDGE"; then
      echo "Bridge $BRIDGE already exists; inspect it or clean up this lab first" >&2
      exit 1
    fi
    for port in "$BRIDGE" "$UPF_PORT" "$EDGE_PORT" "$UPF_PEER" "$EDGE_PEER"; do
      if ip link show "$port" >/dev/null 2>&1; then
        echo "Host interface $port already exists" >&2
        exit 1
      fi
    done
    within "$UPF_PID" true
    within "$EDGE_PID" true
    for target in "$UPF_PID:$UPF_PEER" "$EDGE_PID:$EDGE_PEER"; do
      if within "${target%:*}" ip link show "${target#*:}" >/dev/null 2>&1; then
        echo "Endpoint interface ${target#*:} already exists" >&2
        exit 1
      fi
    done
    [[ "$(within "$UPF_PID" cat /proc/sys/net/ipv4/ip_forward)" == 1 ]]
    trap 'rc=$?; trap - ERR; clean || true; exit "$rc"' ERR
    ovs add-br "$BRIDGE" -- set Bridge "$BRIDGE" protocols="$PROTOCOL" fail_mode=secure external_ids:owner="$owner"
    pair "$UPF_PORT" "$UPF_PEER" "$UPF_PID" "$UPF_CIDR" "$UPF_OFPORT"
    pair "$EDGE_PORT" "$EDGE_PEER" "$EDGE_PID" "$EDGE_CIDR" "$EDGE_OFPORT"
    within "$EDGE_PID" ip route add "$UE_SUBNET" via "$UPF_ADDRESS" dev "$EDGE_PEER"
    if [[ "$ALLOW_ARP" == 1 ]]; then
      flows add-flow "$BRIDGE" "cookie=0x30,priority=200,arp,in_port=$UPF_OFPORT,actions=output:$EDGE_OFPORT"
      flows add-flow "$BRIDGE" "cookie=0x31,priority=200,arp,in_port=$EDGE_OFPORT,actions=output:$UPF_OFPORT"
    fi
    if [[ "$ALLOW_ICMP" == 1 ]]; then
      flows add-flow "$BRIDGE" "cookie=0x32,priority=200,icmp,in_port=$UPF_OFPORT,nw_src=$UE_SUBNET,nw_dst=$EDGE_ADDRESS,actions=output:$EDGE_OFPORT"
      flows add-flow "$BRIDGE" "cookie=0x33,priority=200,icmp,in_port=$EDGE_OFPORT,nw_src=$EDGE_ADDRESS,nw_dst=$UE_SUBNET,actions=output:$UPF_OFPORT"
    fi
    flows add-flow "$BRIDGE" "cookie=0x34,priority=200,tcp,in_port=$UPF_OFPORT,nw_src=$UE_SUBNET,nw_dst=$EDGE_ADDRESS,tp_dst=$PROBE_PORT,actions=output:$EDGE_OFPORT"
    flows add-flow "$BRIDGE" "cookie=0x35,priority=200,tcp,in_port=$EDGE_OFPORT,nw_src=$EDGE_ADDRESS,nw_dst=$UE_SUBNET,tp_src=$PROBE_PORT,actions=output:$UPF_OFPORT"
    trap - ERR
    ;;
  cleanup) clean ;;
  flows)
    owned
    flows dump-flows "$BRIDGE"
    ;;
  inspect)
    owned
    flows show "$BRIDGE"
    flows dump-ports "$BRIDGE"
    within "$UPF_PID" ip -br address show dev "$UPF_PEER"
    within "$EDGE_PID" ip -br address show dev "$EDGE_PEER"
    within "$EDGE_PID" ip route show "$UE_SUBNET"
    ;;
  block)
    owned
    flows add-flow "$BRIDGE" "cookie=0x36,priority=300,hard_timeout=30,tcp,in_port=$UPF_OFPORT,nw_src=$UE_SUBNET,nw_dst=$EDGE_ADDRESS,tp_dst=$PROBE_PORT,actions=drop"
    ;;
  unblock)
    owned
    flows del-flows "$BRIDGE" "cookie=0x36/-1"
    ;;
  police)
    edge_owned
    ovs set Interface "$EDGE_PORT" ingress_policing_rate="$RATE" ingress_policing_burst="$BURST"
    [[ "$(ovs get Interface "$EDGE_PORT" ingress_policing_rate)" == "$RATE" ]]
    [[ "$(ovs get Interface "$EDGE_PORT" ingress_policing_burst)" == "$BURST" ]]
    read_policing
    tc -s filter show dev "$EDGE_PORT" ingress
    ;;
  police-read)
    edge_owned
    read_policing
    ;;
  police-set|police-dry-run)
    edge_owned
    interface="$(ovs get Interface "$EDGE_PORT" _uuid)"
    flags=()
    if [[ "$operation" == police-dry-run ]]; then
      flags+=(--dry-run --no-wait)
    fi
    ovs "${flags[@]}" wait-until Bridge "$BRIDGE" external_ids:owner="$owner" \
      -- wait-until Interface "$interface" ingress_policing_rate="$EXPECTED_RATE" ingress_policing_burst="$EXPECTED_BURST" \
      -- set Interface "$interface" ingress_policing_rate="$RATE" ingress_policing_burst="$BURST"
    ;;
  *) echo "Unknown N6 operation: $operation" >&2; exit 2 ;;
esac
