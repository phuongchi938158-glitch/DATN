#!/usr/bin/env bash
set -Eeuo pipefail

evidence="$(cd "$(dirname "$0")" && pwd)"
cd "$(dirname "$evidence")"
ran() {
  docker compose --project-name mec-ran --env-file infrastructure/ueransim/generated/ran.env \
    -f infrastructure/ueransim/compose.yaml "$@"
}
core() {
  docker compose --project-name mec-core --env-file infrastructure/open5gs/generated/core.env \
    -f infrastructure/open5gs/compose.yaml -f infrastructure/open5gs/compose.snap.yaml "$@"
}
started="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
save_logs() {
  ran ps --all >"$evidence/phase2-ps.txt" 2>&1
  ran logs --no-color --timestamps gnb >"$evidence/phase2-gnb.log" 2>&1
  ran logs --no-color --timestamps ue >"$evidence/phase2-ue.log" 2>&1
  core logs --since "$started" --no-color --timestamps amf smf upf >"$evidence/phase2-core.log" 2>&1
}
trap 'result=$?; trap - ERR; save_logs || true; printf "Validation failed (exit %s). Evidence: %s\n" "$result" "$evidence" >&2; exit "$result"' ERR

wait_for_log() {
  local service="$1" marker="$2"
  for ((attempt=1; attempt<=20; attempt++)); do
    ran logs --no-color --timestamps "$service" >"$evidence/phase2-$service.log"
    if grep -F "$marker" "$evidence/phase2-$service.log"; then
      return 0
    fi
    if [[ -z "$(ran ps -q --status running "$service")" ]]; then
      break
    fi
    sleep 2
  done
  printf 'Expected %s in %s log\n' "$marker" "$service" >&2
  return 1
}
ran up -d --no-build --force-recreate gnb
wait_for_log gnb 'NG Setup procedure is successful'
ran up -d --no-build --force-recreate ue
wait_for_log ue 'TUN interface['
grep -F 'Registration accept received' "$evidence/phase2-ue.log"
grep -F 'PDU Session Establishment Accept received' "$evidence/phase2-ue.log"
tun="$(sed -n 's/.*TUN interface\[\([^,]*\),.*/\1/p' "$evidence/phase2-ue.log" | tail -1)"
ran exec -T ue ip -j -4 address show dev "$tun" | tee "$evidence/phase2-ue-tun.json"
gateway="$(python3 - "$evidence/phase2-ue-tun.json" <<'PY'
from ipaddress import IPv4Address, IPv4Network
import json
import sys
import yaml
with open("config/topology.yaml") as config:
    topology = yaml.safe_load(config)["core"]
with open(sys.argv[1]) as addresses:
    tun, = json.load(addresses)
address, = tun["addr_info"]
pool = IPv4Network(topology["ue_subnet"])
assert IPv4Address(address["local"]) in pool and address["prefixlen"] == pool.prefixlen
assert "UP" in tun["flags"]
print(topology["ue_gateway"])
PY
)"
ran exec -T ue ip -4 route get "$gateway" | tee "$evidence/phase2-ue-route.txt" | grep -F "dev $tun"
ran exec -T ue ping -I "$tun" -c 3 -W 2 "$gateway" | tee "$evidence/phase2-ping.txt"
save_logs
