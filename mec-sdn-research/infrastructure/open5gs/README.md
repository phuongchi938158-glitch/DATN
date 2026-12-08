# Phase 1 · Open5GS 5GC SA

Compose build Open5GS v2.7.6 từ mã upstream đã ghim commit và SHA-256 tarball.
Các NF dùng một image và nạp YAML riêng. SCP chuyển SBI tới NRF và các NF;
AMF nhận NGAP, SMF và UPF thiết lập PFCP, AUSF/UDM/UDR xử lý xác thực và
subscriber, NSSF xử lý slice, PCF/BSF hỗ trợ policy và binding. MongoDB giữ
subscriber trên volume `mec-core_mongodb`. Pin nguồn và image ở
[`config/versions.yaml`](../../config/versions.yaml).

**Phase 1 runtime PASS · 2026-12-08.** Trên Ubuntu x86-64 với Docker Snap
29.10.0 và Compose 5.1.0, 12 container đã chạy, 8 NF bắt buộc có profile
`REGISTERED`, AMF lắng nghe SCTP 38412 và SMF/UPF xác nhận PFCP ở cả hai đầu.
Snapshot subscriber khớp trước và sau `down`/khởi động lại MongoDB (`diff`
thoát 0). Bằng chứng gốc được lưu cục bộ tại `phase1-runtime.MWcwDk3O/`.

## Điều kiện chạy

Dùng Linux x86-64 có AVX, Docker Engine và Compose, Python 3 với PyYAML,
thiết bị `/dev/net/tun` và hỗ trợ SCTP cho AMF. Docker build cần truy cập
Ubuntu package repositories, Docker Hub và GitHub. Container UPF dùng
`NET_ADMIN`, thiết bị TUN và IPv4 forwarding trong namespace riêng. Compose
tạo một bridge `mec-core-n2-n3` cho lab, giữ MongoDB trong bridge và không
publish cổng ra host. MongoDB chạy không có tài khoản quản trị trong profile
lab này; chỉ gắn container lab tin cậy vào bridge.

Xem [kiểm kê và lệnh xác minh host](../../docs/00-phase0-audit.md). Kiểm tra
subnet `172.30.45.0/24` và `10.46.0.0/16` trên máy đích trước khi tạo bridge.

## Chạy validation trên Ubuntu với Docker Snap

Chạy nguyên khối dưới đây trong Bash. Chỉ các lệnh Docker chạy qua `sudo`.
Compose luôn nhận project `mec-core`, env đã render và lớp cấu hình Snap.
Canonical ghi nhận hạn chế AppArmor khi chỉ định `no-new-privileges` trong
Docker Snap, nên lớp Snap bỏ riêng tùy chọn đó. UID, capability, TUN, bố trí
NF và subnet vẫn lấy từ cấu hình chính. Xem [ghi chú Docker Snap](https://github.com/canonical/docker-snap#usage).

Lần đầu, chương trình sẽ mở trình soạn thảo để bạn điền `key` và `opc` của
SIM lab, mỗi khóa 32 ký tự hex. Tệp có sẵn được giữ nguyên. Nếu cần chỉnh
lại tệp sau khi provisioning báo lỗi, mở `infrastructure/open5gs/subscriber.local.json`
bằng trình soạn thảo trước khi chạy lại. Log lưu ở một thư mục mới cho mỗi lần.

```bash
(
set -Eeuo pipefail
cd "$HOME/DATN/mec-sdn-research"
base="$PWD/infrastructure/open5gs"
evidence="$(mktemp -d "$PWD/phase1-runtime.XXXXXXXX")"

core() {
  sudo docker compose --project-name mec-core --env-file "$base/generated/core.env" \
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
sudo docker info --format 'server={{.ServerVersion}} arch={{.Architecture}} root={{.DockerRootDir}} security={{json .SecurityOptions}}'
core version
core config --format json >"$evidence/compose.json"

ip -j -4 route show table all >"$evidence/routes.json"
network_ids="$(sudo docker network ls -q)"
sudo docker network inspect $network_ids >"$evidence/docker-networks.json"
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
sudo docker image inspect "$image" --format 'id={{.Id}} arch={{.Architecture}} revision={{index .Config.Labels "org.opencontainers.image.revision"}}' |
  tee "$evidence/phase1-image.txt"

phase_started=1
core up -d --no-build --wait --wait-timeout 150 mongo
subscriber="$base/subscriber.local.json"
if [[ ! -e "$subscriber" ]]; then
  install -m 600 "$base/subscriber.example.json" "$subscriber"
  "${EDITOR:-nano}" "$subscriber"
fi
python3 "$base/provision.py" --docker-snap --sudo "$subscriber" 2>&1 | tee "$evidence/phase1-provision.log"

core exec -T mongo mongosh --quiet mongodb://127.0.0.1/open5gs --eval '
  const ping = db.runCommand({ping: 1}).ok;
  const rows = db.subscribers.find({}, {_id: 1, "slice.sst": 1, "slice.sd": 1, "slice.session.name": 1, "slice.session.type": 1}).sort({_id: 1}).toArray();
  print(EJSON.stringify({ok: ping, count: rows.length, subscribers: rows}));
  if (ping !== 1 || rows.length === 0) quit(1);
' | tee "$evidence/phase1-subscribers-before.json"

core up -d --no-build --wait --wait-timeout 150
core ps --all | tee "$evidence/phase1-ps.txt"
sudo docker volume inspect mec-core_mongodb --format 'name={{.Name}} driver={{.Driver}}' |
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
```

Nếu lệnh Snap báo lỗi quyền truy cập, đối chiếu `snap connections docker`,
vị trí checkout trong thư mục home và lỗi AppArmor trên máy. Nếu preflight
báo subnet trùng, đối chiếu mạng đã ghi trong log và chỉnh `config/topology.yaml`
trước khi render lại. Nếu lỗi SCTP hoặc TUN, kiểm tra kernel với quản trị viên.
Chuỗi lệnh tự dừng và giữ container/log đã tạo để phục vụ chẩn đoán.

Nếu AMF hoặc SMF thoát khi khởi động, kiểm tra `phase1-core.log` và chạy lại
renderer để cập nhật YAML mount. Open5GS v2.7.6 yêu cầu `amf.time.t3512.value`
và ít nhất một địa chỉ `smf.dns`. DNS trong YAML là tham số SMF cấp cho UE.
Kiểm tra Phase 1 không cần kết nối tới địa chỉ DNS đó.

Gửi `phase1-build.log`, `phase1-core.log`, `phase1-nrf-profiles.txt`,
`phase1-ps.txt`, `phase1-sockets.txt`, `phase1-pfcp.txt` và kết quả subscriber
đã lọc. Giữ khóa SIM trên máy lab.

## Dừng và kiểm tra persistence

Khối chính để Core tiếp tục chạy để kiểm tra log. Để dừng stack, chạy từ gốc
dự án. Lệnh giữ network, container, named volume và cấu hình.

```bash
sudo docker compose --project-name mec-core --env-file infrastructure/open5gs/generated/core.env \
  -f infrastructure/open5gs/compose.yaml -f infrastructure/open5gs/compose.snap.yaml stop
```

Khi cần kiểm tra persistence, dùng cùng các tùy chọn Compose để chạy `down`
không kèm tùy chọn xóa volume, kiểm tra `mec-core_mongodb` bằng `sudo docker
volume inspect`, rồi `up -d --no-build --wait --wait-timeout 150 mongo`.
Chạy lại đúng truy vấn MongoDB ở trên và so sánh hai snapshot bằng `diff -u`
trước khi chạy lại provisioning. Mã thoát 0 xác nhận ID bản ghi, số lượng
và cấu hình slice/DNN được giữ. Gửi kết quả diff cùng các log. Chính sách
phase gate yêu cầu các bằng chứng runtime trước khi đánh dấu Phase 1 PASS.
