# Phase 3 · N6 qua Open vSwitch

**Phase 3 runtime PASS · 2026-12-08.** HTTP từ UE qua N6 trả 200 và counter TCP
tăng ở cả hai chiều. Rule drop đối chứng đếm bốn gói và làm request timeout.
HTTP hoạt động lại sau khi gỡ rule. Policer 10 Mbit/s xuất hiện trong Linux
`tc` và đã được trả về 0. Log nằm tại `phase3-runtime.nlqcmt1k/`.

Phase 3 nối UPF với một đầu dò HTTP tạm qua bridge OVS `mec-n6-br`.
Đầu dò đứng ở phía sẽ kết nối node MEC trong Phase 4. Nó dùng Docker
`--network none`, chỉ nhận kết nối qua cặp veth N6 và nghe TCP 30080 trong
namespace riêng.

```text
UE uesimtun0 -> gNB -> UPF ogstun -> mecn6u0 (10.47.0.1/30)
  -> mec-n6-upf [OF port 1] -> mec-n6-br -> mec-n6-edge [OF port 2]
  -> mecn6e0 (10.47.0.2/30) -> HTTP /n6
```

UE cài route riêng `10.47.0.2/32` qua TUN. Đầu dò có route chiều về
`10.46.0.0/16 via 10.47.0.1`. Phản hồi HTTP báo địa chỉ nguồn client để
xác minh UE giữ IP PDU qua N6. Bridge dùng OpenFlow 1.3 và fail mode
`secure`. Các rule chỉ cho phép ARP giữa hai port, ICMP trong tuple N6
và TCP đúng endpoint/port theo hai chiều. Địa chỉ và bridge lấy từ
`config/topology.yaml`, cặp veth và cổng OpenFlow lấy từ `desired-state.yaml`.

## Chuẩn bị

Cần Phase 1 và Phase 2 đang chạy, Docker Engine và Open vSwitch
(`ovsdb-server`, `ovs-vswitchd`, kernel datapath) hoạt động trên host.
Với Ubuntu, gói hệ thống là `openvswitch-switch`. Kiểm tra tránh trùng
subnet N6 với route host và Docker network. Tên bridge và port dành riêng
cho project này. Công cụ từ chối đụng bridge chưa có nhãn sở hữu của lab.

Container quản trị chạy theo từng lệnh, chia sẻ host PID/net namespace,
dùng `NET_ADMIN` cho veth/route và `SYS_ADMIN` cho `setns`. Nó mount
thư mục socket OVS read-only và dùng profile AppArmor unconfined để vào
namespace. Đầu dò chạy riêng, bỏ tất cả capability. Không cần mount
Docker socket vào container.

## Build, chạy và xác minh

Chạy từ gốc dự án:

```bash
set -euo pipefail
evidence="$(mktemp -d "$PWD/phase3-runtime.XXXXXXXX")"
base_image="$(python3 -c 'import yaml; print(yaml.safe_load(open("config/versions.yaml"))["images"]["ubuntu"])')"
docker build --progress=plain --build-arg "BASE_IMAGE=$base_image" \
  -t mec-n6-tools:ubuntu24.04 infrastructure/ovs 2>&1 | tee "$evidence/phase3-build.log"
python3 -u infrastructure/ovs/n6.py apply 2>&1 | tee "$evidence/phase3-apply.log"
python3 -u infrastructure/ovs/n6.py inspect | tee "$evidence/phase3-inspect.log"
python3 -u infrastructure/ovs/n6.py verify | tee "$evidence/phase3-verify.log"
```

`verify` đọc route trong UE, gửi HTTP và xác nhận nguồn khớp địa chỉ PDU.
Hai bộ đếm OpenFlow TCP phải tăng. Sau đó công cụ thêm một rule drop tạm
cho đúng luồng UE → probe. HTTP phải timeout và bộ đếm rule tăng. Rule
có timeout 30 giây và được gỡ trong bước cleanup của kiểm thử. HTTP phải
thành công trở lại sau khi gỡ. Kiểm tra thực hiện trên probe N6; triển khai
Kubernetes Service và kiểm chứng UE → MEC thuộc Phase 4.

## Policing chiều phản hồi

`mec-n6-edge` là cổng ingress đối với gói tin trở về từ phía endpoint.
Rate dùng kbps và burst dùng kbit. Kiểm tra dưới đây áp cấu hình rồi khôi
phục mặc định rate và burst bằng 0. Lệnh in giá trị OVSDB và luật Linux
traffic control để đối chiếu. Phép kiểm chỉ xác nhận cấu hình policer ở
datapath. Benchmark throughput và SLA thuộc phase thí nghiệm.

```bash
(
  set -e
  trap 'python3 -u infrastructure/ovs/n6.py police --rate 0 --burst 0' EXIT
  python3 -u infrastructure/ovs/n6.py police --rate 10000 --burst 1000
) 2>&1 | tee "$evidence/phase3-policing.log"
```

## Dọn và chạy lại

```bash
python3 -u infrastructure/ovs/n6.py cleanup
python3 -u infrastructure/ovs/n6.py apply
python3 -u infrastructure/ovs/n6.py verify
```

Cleanup xóa bridge/cặp veth do Phase 3 tạo, route riêng đến probe trong UE
và container probe. Core, RAN và dữ liệu subscriber được giữ. Khi restart
UPF hoặc UE độc lập, chạy cleanup rồi apply để gắn lại veth/route vào
namespace mới.

Tham chiếu [cấu hình ingress policing của OVS](https://docs.openvswitch.org/en/latest/howto/qos/)
và [lệnh truy vấn counter OpenFlow](https://www.openvswitch.org/support/dist-docs/ovs-ofctl.8.html).
