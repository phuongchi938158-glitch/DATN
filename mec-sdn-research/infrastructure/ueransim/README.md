# Phase 2 · UERANSIM trên 5GC của lab

**Phase 2 runtime PASS · 2026-12-08.** gNB hoàn tất NG Setup với AMF. UE
đăng ký, thiết lập PDU session và nhận `10.46.0.3/16` trên `uesimtun0`.
Ba gói ICMP qua TUN tới UPF `10.46.0.1` đều nhận phản hồi. Log của lần chạy
được lưu tại `phase2-runtime.2NRbm7L6/`.

UERANSIM v3.2.7 được build từ commit và SHA-256 trong `config/versions.yaml`.
Hai container thuộc project `mec-ran` và nối vào bridge nội bộ
`mec-core-n2-n3` đã được Phase 1 tạo. gNB dùng địa chỉ
`172.30.45.30` cho N2, N3 và radio mô phỏng. UE dùng
`172.30.45.31` trên bridge cho radio mô phỏng; IP PDU được cấp riêng từ
`10.46.0.0/16` cho TUN trong namespace UE.

gNB chạy non-root, bỏ mọi Linux capability. UE được cấp thiết bị TUN và
`NET_ADMIN` để tạo interface trong container. `--no-routing-config` tắt
cài policy routing của UERANSIM. Route kết nối trực tiếp do địa chỉ TUN tạo
được dùng cho smoke test tới UE gateway.

## Render, build và khởi động

Từ gốc dự án, xác nhận Core đang chạy, Docker hoạt động và `/dev/net/tun` có
trên host. Subscriber trong MongoDB phải khớp
`infrastructure/open5gs/subscriber.local.json`. Renderer lấy PLMN, TAC, DNN,
S-NSSAI, địa chỉ và UE pool từ `config/topology.yaml`. YAML UE chứa khóa,
nằm trong thư mục sinh tự động có quyền `0700` và được bỏ qua bởi Git.
Compose chỉ mount riêng tệp YAML để tiến trình UE đọc được khi đã bỏ
capability vượt quyền truy cập tệp. Tránh in YAML UE khi lấy log.

```bash
set -euo pipefail
ran() {
  docker compose --project-name mec-ran --env-file infrastructure/ueransim/generated/ran.env \
    -f infrastructure/ueransim/compose.yaml "$@"
}
core() {
  docker compose --project-name mec-core --env-file infrastructure/open5gs/generated/core.env \
    -f infrastructure/open5gs/compose.yaml -f infrastructure/open5gs/compose.snap.yaml "$@"
}
evidence="$(mktemp -d "$PWD/phase2-runtime.XXXXXXXX")"
test -c /dev/net/tun
docker network inspect mec-core-n2-n3 --format '{{json .IPAM.Config}}'
core ps --all
python3 infrastructure/ueransim/render.py
ran config --quiet
ran --progress plain build gnb 2>&1 | tee "$evidence/phase2-build.log"
ran up -d --no-build gnb
```

Nếu tài khoản cần `sudo` để truy cập Docker, dùng `sudo docker` trong hai
hàm shell và lệnh kiểm tra bridge. Renderer vẫn chạy bằng tài khoản thường.

## Xác minh tuần tự

Chờ gNB in `NG Setup procedure is successful` rồi khởi động UE.
`Registration accept received` xác nhận đăng ký. `PDU Session Establishment
Accept received` và dòng `TUN interface` xác nhận PDU IPv4 và cấu hình TUN.

```bash
ran logs --no-color --timestamps gnb | tee "$evidence/phase2-gnb.log"
grep -F 'NG Setup procedure is successful' "$evidence/phase2-gnb.log"
ran up -d --no-build ue
ran logs --no-color --tail 60 ue
```

Đọc lại log UE sau vài giây nếu PDU session còn đang thiết lập. Khi thấy dòng
thành công, dùng tên TUN hiển thị trong log (thông thường `uesimtun0`).
Gửi ba gói ICMP tới địa chỉ gateway UE qua TUN trong namespace UE.

```bash
ran logs --no-color --timestamps ue | tee "$evidence/phase2-ue.log"
grep -F 'Registration accept received' "$evidence/phase2-ue.log"
grep -F 'PDU Session Establishment Accept received' "$evidence/phase2-ue.log"
grep -F 'TUN interface[' "$evidence/phase2-ue.log"
ran exec -T ue ip -4 address show dev uesimtun0 | tee "$evidence/phase2-ue-tun.txt"
ran exec -T ue ip -4 route get 10.46.0.1 | tee "$evidence/phase2-ue-route.txt"
ran exec -T ue ping -I uesimtun0 -c 3 -W 2 10.46.0.1 | tee "$evidence/phase2-ping.txt"
core logs --no-color --timestamps --tail 150 amf smf upf > "$evidence/phase2-core.log"
```

Đối chiếu IP gán cho UE với pool trong topology và xác nhận route tới gateway
đi qua TUN. Ping thành công là bằng chứng đường dữ liệu hai chiều từ UE tới
UPF qua gNB trong lab. Kiểm tra traversal N6 qua OVS và đường tới MEC thuộc
các phase sau.

Nếu gNB chưa nhận NG Setup, đối chiếu AMF SCTP 38412 và PLMN/TAC trong log
AMF. Nếu UE bị từ chối đăng ký hoặc session, đối chiếu subscriber, DNN và
S-NSSAI; kiểm tra các dòng REJECT của UE và log AMF/SMF. Nếu PDU được nhận
nhưng TUN chưa lên, kiểm tra lỗi TUN, device và capability trong Compose.

Để áp dụng cấu hình RAN đã render lại, tạo lại hai container:

```bash
ran up -d --no-build --force-recreate gnb
# Sau khi gNB hoàn tất NG Setup:
ran up -d --no-build --force-recreate ue
```

Dọn riêng Phase 2 bằng `ran down`. Bridge ngoài thuộc Core, MongoDB volume
và subscriber được giữ.

Tham chiếu [UERANSIM Installation](https://github.com/aligungr/UERANSIM/wiki/Installation)
và [UERANSIM Configuration](https://github.com/aligungr/UERANSIM/wiki/Configuration).
