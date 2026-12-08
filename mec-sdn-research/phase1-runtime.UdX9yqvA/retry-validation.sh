(
set -Eeuo pipefail
cd "$HOME/DATN/mec-sdn-research"
base="$PWD/infrastructure/open5gs"
evidence="$(mktemp -d "$PWD/phase1-runtime.XXXXXXXX")"

core() {
  docker compose --project-name mec-core --env-file "$base/generated/core.env" \
    -f "$base/compose.yaml" -f "$base/compose.snap.yaml" "$@"
}
trap 'rc=$?; trap - ERR; printf "Dừng tại dòng %s, mã thoát %s. Log: %s\n" "$LINENO" "$rc" "$evidence" >&2; if [[ ${phase_started:-0} == 1 ]]; then core ps --all >"$evidence/phase1-ps.txt" 2>&1 || true; core logs --no-color --timestamps --tail 200 >"$evidence/phase1-core.log" 2>&1 || true; fi; exit "$rc"' ERR

printf 'Log: %s\n' "$evidence"
python3 "$base/render.py"
python3 "$base/render.py" --check
snap list docker
snap connections docker | tee "$evidence/phase1-docker-snap.txt"
test "$(uname -m)" = x86_64
grep -m1 -ow avx /proc/cpuinfo
test -c /dev/net/tun
ls -l /dev/net/tun
python3 -c 'import socket; s = socket.socket(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_SCTP); s.close(); print("SCTP socket OK")'
docker info --format 'server={{.ServerVersion}} arch={{.Architecture}} root={{.DockerRootDir}} security={{json .SecurityOptions}}'
core version
core config --format json >"$evidence/compose.json"

ip -j -4 route show table all >"$evidence/routes.json"
network_ids="$(docker network ls -q)"
docker network inspect $network_ids >"$evidence/docker-networks.json"
python3 - "$evidence" <<'PYTHON'
import ipaddress
import json
from pathlib import Path
import sys
import yaml

folder = Path(sys.argv[1])
core = yaml.safe_load(Path("config/topology.yaml").read_text())["core"]
bridge = ipaddress.IPv4Network(core["bridge_subnet"])
ue = ipaddress.IPv4Network(core["ue_subnet"])
model = json.loads((folder / "compose.json").read_text())
network = model["networks"]["core"]
assert model["name"] == "mec-core"
assert network["ipam"]["config"][0]["subnet"] == str(bridge)
assert network["ipam"]["config"][0]["gateway"] == core["bridge_gateway"]
assert model["volumes"]["mongodb"]["name"] == "mec-core_mongodb"
for name, address in core["addresses"].items():
    assert model["services"][name]["networks"]["core"]["ipv4_address"] == address, name
    assert not model["services"][name].get("security_opt"), name

def conflict(cidr, source):
    assigned = ipaddress.ip_network(cidr, strict=False)
    if assigned.version == 4 and any(assigned.overlaps(pool) for pool in (bridge, ue)):
        raise SystemExit(f"Subnet overlap: {assigned} ({source})")

own_device = None
for item in json.loads((folder / "docker-networks.json").read_text()):
    entries = item["IPAM"]["Config"] or []
    labels = item.get("Labels") or {}
    if item["Name"] == network["name"]:
        if not (
            item["Driver"] == "bridge" and item["Internal"]
            and labels.get("com.docker.compose.project") == "mec-core"
            and labels.get("com.docker.compose.network") == "core"
            and len(entries) == 1 and entries[0].get("Subnet") == str(bridge)
            and entries[0].get("Gateway") == core["bridge_gateway"]
        ):
            raise SystemExit(f"Existing network {item['Name']} differs from the Compose project")
        own_device = item["Options"].get("com.docker.network.bridge.name", "br-" + item["Id"][:12])
        continue
    for entry in entries:
        if entry.get("Subnet"):
            conflict(entry["Subnet"], f"Docker network {item['Name']}")
for route in json.loads((folder / "routes.json").read_text()):
    dst = route.get("dst", "default")
    if dst not in ("default", "0.0.0.0/0"):
        if own_device and route.get("dev") == own_device and ipaddress.IPv4Network(dst, strict=False).subnet_of(bridge):
            continue
        conflict(dst, f"host route via {route.get('dev', '?')}")
print(f"Subnet preflight OK: core={bridge}, UE={ue}")
PYTHON

core --progress plain build nrf 2>&1 | tee "$evidence/phase1-build.log"
core pull mongo
image="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["services"]["nrf"]["image"])' "$evidence/compose.json")"
docker image inspect "$image" --format 'id={{.Id}} arch={{.Architecture}} revision={{index .Config.Labels "org.opencontainers.image.revision"}}' |
  tee "$evidence/phase1-image.txt"

phase_started=1
core up -d --no-build --wait --wait-timeout 150 mongo
subscriber="$base/subscriber.local.json"
if [[ ! -e "$subscriber" ]]; then
  install -m 600 "$base/subscriber.example.json" "$subscriber"
  python3 - "$subscriber" <<'SUBSCRIBER_PY'
import json
from pathlib import Path
import secrets
import sys
path = Path(sys.argv[1])
settings = json.loads(path.read_text())
settings.update(key=secrets.token_hex(16), opc=secrets.token_hex(16))
path.write_text(json.dumps(settings, indent=2) + "\n")
SUBSCRIBER_PY
fi
python3 "$base/provision.py" --docker-snap "$subscriber" 2>&1 | tee "$evidence/phase1-provision.log"

core exec -T mongo mongosh --quiet mongodb://127.0.0.1/open5gs --eval '
  const ping = db.runCommand({ping: 1}).ok;
  const rows = db.subscribers.find({}, {_id: 1, "slice.sst": 1, "slice.sd": 1, "slice.session.name": 1, "slice.session.type": 1}).sort({_id: 1}).toArray();
  print(EJSON.stringify({ok: ping, count: rows.length, subscribers: rows}));
  if (ping !== 1 || rows.length === 0) quit(1);
' | tee "$evidence/phase1-subscribers-before.json"

core up -d --no-build --wait --wait-timeout 150
core ps --all | tee "$evidence/phase1-ps.txt"
docker volume inspect mec-core_mongodb --format 'name={{.Name}} driver={{.Driver}}' |
  tee "$evidence/phase1-volume.txt"

source "$base/generated/core.env"
socket_check() {
  local nf="$1" expected="$2"
  shift 2
  core exec -T "$nf" ss -H "$@" | tee -a "$evidence/phase1-sockets.txt" | grep -F "$expected"
}
socket_check amf "$IP_AMF:38412" -l -n -A sctp
socket_check scp "$IP_SCP:7777" -ltn
socket_check smf "$IP_SMF:8805" -lun
socket_check upf "$IP_UPF:8805" -lun
socket_check upf "$IP_UPF:2152" -lun
core exec -T upf ip -4 address show dev "$UE_TUN" | tee -a "$evidence/phase1-sockets.txt" | grep -F "$UE_GATEWAY_CIDR"
core exec -T upf test -c /dev/net/tun
test "$(core exec -T upf cat /proc/sys/net/ipv4/ip_forward)" = 1

# Cho các NF thời gian đăng ký và quan sát PFCP sau khi container đã chạy.
sleep 30
nrf_url="http://$IP_NRF:7777/nnrf-nfm/v1/nf-instances"
nrf_get() {
  core exec -T amf curl --http2-prior-knowledge --fail --silent --show-error --max-time 5 "$1" </dev/null
}
nrf_get "$nrf_url" | tee "$evidence/phase1-nrf-instances.json"
python3 -c 'import json,sys; from urllib.parse import urlsplit; data=json.load(open(sys.argv[1])); print("\n".join(urlsplit(i["href"]).path.rstrip("/").rsplit("/",1)[-1] for i in data["_links"]["item"]))' "$evidence/phase1-nrf-instances.json" |
while IFS= read -r instance; do
  [[ -n "$instance" ]] || continue
  nrf_get "$nrf_url/$instance" | python3 -c 'import json,sys; p=json.load(sys.stdin); print(p["nfType"], p["nfStatus"], p.get("ipv4Addresses", []))'
done | tee "$evidence/phase1-nrf-profiles.txt"
for nf in AMF SMF AUSF UDM UDR NSSF PCF BSF; do
  grep -E "^$nf REGISTERED " "$evidence/phase1-nrf-profiles.txt"
done

core logs --no-color --timestamps --tail 200 >"$evidence/phase1-core.log"
grep -E '(smf|upf).*PFCP (associated|de-associated)' "$evidence/phase1-core.log" >"$evidence/phase1-pfcp.txt"
for pair in "smf $IP_UPF" "upf $IP_SMF"; do
  read -r nf peer <<<"$pair"
  grep -F -e "$peer" "$evidence/phase1-pfcp.txt" | grep -F "$nf-" |
    tail -1 | grep -F 'PFCP associated'
done
printf 'Đã lưu bằng chứng tại %s. Core vẫn đang chạy.\n' "$evidence"
)
