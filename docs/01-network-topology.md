# Kiến trúc testbed 5G MEC + SDN + Kubernetes

Thiết kế theo template `CODEX_REBUILD_5G_MEC_SDN_K8S.md`, tập trung vào topology, giao diện giữa các thành phần và tiêu chí kiểm chứng. Hiện trạng bên dưới được đối chiếu với mã trong `/home/pchi/doan.zip`. Các đường dẫn bắt đầu bằng `doan/` trỏ tới tệp trong bản lưu. Các đường dẫn đích mô tả cấu trúc dự kiến khi triển khai.

## Mặt phẳng dữ liệu và tín hiệu 5G

```mermaid
flowchart LR
    subgraph RAN["UERANSIM · truy nhập vô tuyến mô phỏng"]
        UE["UE · uesimtun0"]
        GNB["gNB"]
        UE <-->|"Radio mô phỏng"| GNB
    end
    subgraph CORE["Open5GS · 5GC"]
        AMF["AMF"]
        SMF["SMF"]
        UPF["UPF · N3 / N6"]
        AMF -.->|"N11 · quản lý phiên"| SMF
        SMF -.->|"N4 · PFCP"| UPF
    end
    GNB -.->|"N2 · NGAP / SCTP"| AMF
    GNB <-->|"N3 · GTP-U"| UPF
    subgraph HOST["Host · Open vSwitch"]
        OVS["mec-lab-br · OpenFlow 13"]
    end
    subgraph KIND["kind · một node"]
        SVC["NodePort TCP 30080"]
        POD["MEC Pod · /healthz · /readyz · /work"]
        SVC <--> POD
    end
    UPF <-->|"N6 · mec-n60 ↔ mec-n61"| OVS
    OVS <-->|"mec-k80 ↔ mec-k81"| SVC
```

UE đăng ký qua gNB và AMF. SMF quản lý PDU session và lập trạng thái chuyển tiếp ở UPF qua N4. Sau khi có địa chỉ PDU, client trong network namespace UE gửi HTTP qua tunnel UE. UPF giải đóng gói GTP-U, chuyển gói ra N6 qua OVS. NodePort chuyển tiếp tới MEC Pod. Chiều về đi qua OVS, UPF và tunnel UE.

| Điểm nối | Cấu hình lịch sử trong mã | Điều kiện kiểm chứng khi dựng lại |
|---|---|---|
| UE → MEC | Route host đích qua `uesimtun0`, probe chạy trong namespace UE | Xác nhận PDU session, địa chỉ UE, route tới đích và phản hồi chứa request ID, Pod ID |
| UPF → OVS | Veth `mec-n60` trong namespace container UPF và `mec-n61` ở host, OVS ofport 1 | Xác nhận forwarding, ARP, port map và gói TCP cùng luồng qua N6 |
| OVS → kind | Veth `mec-k80` ở host, ofport 2, và `mec-k81` trong namespace node kind | Xác nhận NodePort và EndpointSlice; đối chiếu bộ đếm OpenFlow ở cả hai chiều |
| kind → UPF | Link lịch sử `10.243.0.0/30`, UPF `.1`, node `.2`. Node có route về subnet UE qua UPF. UPF có ngoại lệ NAT cho luồng UE → MEC | Kiểm tra trùng subnet, route chiều về và chính sách NAT trước khi dùng địa chỉ lịch sử |
| Giới hạn mạng | Policing ingress tại cổng OVS phía node `mec-k80`, tác động tải phản hồi từ node vào OVS | Xác minh chiều lưu lượng, mức cap, burst, throughput và bộ đếm phù hợp để nhận diện gói rơi |

Nguồn topology gồm `doan/lab/lab.sh`, `doan/lab/full/full.sh`, `doan/lab/kind.yaml` và `doan/lab/mec.yaml`. Flow dữ liệu lịch sử khớp TCP theo subnet UE, địa chỉ MEC và NodePort 30080, với hai flow ARP cho link. Các tên, địa chỉ và ofport trong bảng là thông số tham chiếu của dự án cũ. Mặt phẳng SDN của thiết kế dùng flow OVS tĩnh và thay đổi policing, với Python orchestrator quản lý ý định điều khiển.

## Mặt phẳng điều khiển và đo lường

```mermaid
flowchart LR
    Scenario["Scenario + repeat seed"] --> Runner["Experiment runner"]
    Runner --> Load["Open-loop load generator"]
    Load --> Service["MEC qua tuyến đã xác minh"]
    Load --> Collector["Telemetry collector"]
    Service --> Collector
    K8s["Kubernetes API"] --> Collector
    OVS["OVS counters / policing"] --> Collector
    Collector --> Obs["Observation"]
    Obs --> Policy["Policy thuần"]
    Policy --> Action["Action"]
    Action --> Reconciler["Reconciler"]
    Runner --> Reconciler
    Reconciler --> K8s
    Reconciler --> OVS
    Runner --> Report["JSONL / CSV / báo cáo"]
    Collector --> Report
    Reconciler --> Report
```

- `Observation` mang timestamp đơn điệu, offered/admitted/completed/rejected/timed-out, p50/p95/p99 của phản hồi thành công, tỷ lệ vi phạm SLA trên offered requests, replica mong muốn và sẵn sàng, delta `cpu.stat` theo Pod, áp lực host, bộ đếm OVS, cap đang áp dụng và lịch sử hành động. Nhãn nguồn tải phân biệt namespace UE và host để xác định phạm vi phép đo.
- `Policy.decide(observation, config) -> Action` chỉ sinh ý định. `Action` chứa replica, rate theo kbps, burst theo kbit, hướng policing và lý do. `None` giữ nguyên, `0` tắt rate policing. Reconciler kiểm tra phạm vi tài nguyên thuộc lab, ghi thời điểm quyết định, gửi lệnh, hội tụ và readback. Kubernetes Scale và OVS dùng adapter riêng.
- Baseline theo `doan/lab/full/orchestrator.py`, hàm `decision`. Khi tỷ lệ vi phạm vượt ngưỡng, `fixed` giữ nguyên, `compute` thêm một replica tối đa ba, `network` nâng cap nếu cap hiện tại dương và thấp hơn mức đích, `joint` kết hợp hai nhánh. Trạng thái sẵn sàng, cooldown và các chốt thực thi thuộc runner/reconciler. `proposed` là vị trí mở rộng.
- Runner thực hiện `SNAPSHOT → DRAIN → RESTORE → COOLDOWN → PREFLIGHT → BEFORE_ACTION → DECIDE → APPLY → TRANSITION → FEEDBACK → RESTORE → VERIFY → REPORT`. Preflight kiểm tra baseline tải thấp, replica/EndpointSlice, Pod đang kết thúc, cap và tải tồn dư. Lỗi trước khi bắt đầu được ghi `INVALID`. Lỗi sau khi bắt đầu là kết quả trial. Lỗi restore chặn trial kế tiếp.
- Định nghĩa đề xuất cho recovery là thời gian từ quyết định trong trạng thái vi phạm đến cuối cửa sổ đạt SLA thứ hai liên tiếp sau khi actuator hội tụ. Kịch bản ghi độ dài cửa sổ và tiêu chí SLA; báo cáo giữ riêng độ trễ hội tụ và ghi rõ trường hợp hết thời gian theo dõi. JSONL lưu mẫu thô và provenance, CSV tổng hợp theo trial độc lập.

## Ánh xạ mã cũ sang thiết kế mới

| Thành phần cũ | Vị trí đích theo template | Trách nhiệm |
|---|---|---|
| `lab/full/compose.yaml`, `full.sh` | `infrastructure/open5gs/{compose.yaml,configs/}` | Khai báo 5GC, DB, UPF N3/N6 và cấu hình subscriber nội bộ |
| `lab/full/{gnb,ue}.yaml` | `infrastructure/ueransim/{gnb,ue}.yaml` | Khai báo radio mô phỏng, N2/N3 và tham số phiên trùng với Core |
| `lab/lab.sh`, `lab/full/full.sh` | `infrastructure/ovs/desired-state.yaml`, `adapters/ovs.py` | Mô tả cặp veth, flow, hướng policing và snapshot/apply/verify/restore |
| `lab/kind.yaml`, `lab/mec.yaml`, `lab/server.py` | `infrastructure/kind/`, `infrastructure/kubernetes/`, `services/mec/` | Một node, Kustomize, NodePort và dịch vụ benchmark với readiness riêng |
| `lab/full/orchestrator.py` | `src/mec_orchestrator/{schemas,controller,state_machine}.py`, `policies/`, `adapters/` | Tách quyết định thuần, thực thi có readback và vòng đời trial |
| `lab/probe.py`, `lab/full/{compare,report}.py` | `telemetry/`, `experiments/`, `scenarios/`, `results/` | Tách tải open-loop, kiểm định trial, lưu mẫu và xuất kết quả |

Cột thành phần cũ dùng đường dẫn tương đối trong `doan/`. Các thư mục con Python ở cột vị trí đích thuộc `src/mec_orchestrator/`.

## Ma trận cấu hình và phiên bản

| Tệp thiết kế | Tham số cần khai báo |
|---|---|
| `config/local.example.env` | `REPLACE_ME` cho địa chỉ bind N2/N3, subnet UE, tên bridge/veth, địa chỉ N6 và kube-context đích. Subscriber secrets lấy từ cấu hình cục bộ ngoài Git. |
| `config/topology.yaml` | Ánh xạ namespace, interface, route, port và chiều policing. Đối chiếu subnet UE/N6 với Docker, Pod CIDR, Service CIDR và route host. |
| `config/defaults.yaml` và `scenarios/*.yaml` | YAML mặc định → cấu hình kịch bản → tùy chọn CLI rõ ràng. Giá trị theo máy lấy từ cấu hình local. Chụp cấu hình hiệu lực đã lọc secrets khi lưu trial. |
| `config/versions.yaml` | Pin lịch sử của kind node là `kindest/node:v1.32.2@sha256:f226345927d7e348497136874b6d207e0b32cc52154ad8323129352923a3142f`. Script cũ ghim revision `docker_open5gs` là `da68435950ae1a761e5d812aace5b6281b855da2` và build hai image cục bộ. MEC cũ dùng tag `python:3.12.12-alpine`. Digest của image build cục bộ, phiên bản công cụ trên máy đích và tương thích của bộ dựng mới cần xác minh. |

## Kiểm chứng theo thứ tự

1. Kiểm kê Docker/Compose, kind, kubectl, OVS, CPU/RAM, cgroups, namespace, route, subnet và firewall hiện hành. Kiểm tra template Core/RAN có PLMN, TAC, DNN và S-NSSAI đồng nhất.
2. Xác nhận AMF nhận đăng ký và UE có PDU session trước khi dùng HTTP làm tín hiệu. Xác nhận namespace chạy tải và route tới MEC.
3. Xác nhận Deployment, Pod và EndpointSlice sẵn sàng. Gửi request từ UE, đối chiếu request ID với log MEC và so sánh delta counter OVS hai chiều. Kiểm tra source UE và return route trong namespace node.
4. Kiểm tra adapter đọc đúng tài nguyên rồi mới thử từng thay đổi có hoàn nguyên. Với OVS, đọc lại rate/burst và đối chiếu hiệu ứng trên đúng cổng. Với Kubernetes, đợi replica cập nhật, Ready, available và EndpointSlice hội tụ.
5. S1 giữ cap tắt, hiệu chỉnh tải CPU và kiểm tra throttling. S2 giữ CPU khỏe, dùng payload đủ lớn để kiểm tra cap trên tuyến đã đo. S3 kiểm tra hai cơ chế và thực hiện bốn can thiệp đối chứng. S4 dùng chuỗi tải theo thời gian, theo dõi thời gian vượt SLA cùng replica-seconds, CPU/memory cấp phát, cap và số lần đổi hành động.

Template mô tả batch S1 lịch sử dùng 24 RPS, 75.000 vòng PBKDF2, ngưỡng 500 ms, Pod ban đầu 500m CPU / 128 MiB và cap bằng 0. Kết quả 4/4 cho cả `compute` và `joint` thuộc mô tả của template, chưa có JSONL của batch này trong bản lưu đã kiểm tra. Hai policy sinh cùng hành động hữu hiệu khi cap bằng 0. README của bản lưu mô tả một batch nghẽn mạng riêng. Thiết kế này mới được đối chiếu offline với mã nguồn và cấu hình lịch sử. Topology, hiệu ứng hành động và SLA trên máy đích cần bằng chứng runtime.
