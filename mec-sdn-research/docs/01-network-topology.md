# Kiến trúc testbed 5G MEC + SDN + Kubernetes

Phase 1 triển khai Open5GS và MongoDB. Phase 2 chạy gNB và UE mô phỏng bằng
UERANSIM trên bridge nội bộ của Core. Xem [runbook Phase 2](../infrastructure/ueransim/README.md).
Phase 3 thêm bridge OVS N6 và đầu dò tạm. Phase 4 thay đầu dò bằng node kind `mec-k8s` và chuyển TCP 30080 tới MEC Pod.

```mermaid
flowchart LR
    UE["UERANSIM UE"] <-->|"Radio mô phỏng"| GNB["UERANSIM gNB"]
    GNB -.->|"N2 · NGAP / SCTP"| AMF["Open5GS AMF"]
    AMF -.->|"SBI"| SCP["SCP / NRF"]
    SCP -.-> AUTH["AUSF / UDM / UDR"]
    AUTH -.-> MONGO["MongoDB"]
    SCP -.-> SMF["Open5GS SMF"]
    SMF -.->|"N4 · PFCP"| UPF["Open5GS UPF"]
    GNB <-->|"N3 · GTP-U"| UPF
    UPF <-->|"N6"| OVS["Open vSwitch"]
    OVS <--> SVC["kind · MEC NodePort"]
    SVC <--> POD["MEC Pod"]
```

| Thành phần | Cấu hình |
|---|---|
| Core bridge riêng | `172.30.45.0/24`, gateway `172.30.45.1`; không publish cổng trong Compose |
| MongoDB | `172.30.45.2:27017/TCP`, volume `mongodb` |
| NRF / SCP | `172.30.45.10` và `172.30.45.11`, SBI TCP 7777 |
| AMF | `172.30.45.12`, NGAP SCTP 38412 |
| SMF / UPF | `172.30.45.13` / `172.30.45.14`, PFCP UDP 8805, UPF N3 UDP 2152 |
| AUSF / UDM / UDR / NSSF / PCF / BSF | `172.30.45.15–20`, SBI TCP 7777 |
| RAN dự kiến | GNB `172.30.45.30`, UE `172.30.45.31` trên core bridge |
| PDU session | Pool `10.46.0.0/16`, UPF `ogstun` tại `10.46.0.1/16`; PLMN 999/70, TAC 1, slice SST 1 / SD 000001, DNN internet |
| N6 → MEC | Bridge `mec-n6-br`, UPF `10.47.0.1/30`, node kind `10.47.0.2/30` và route về UE qua UPF. NodePort TCP 30080 chuyển request tới Pod MEC cục bộ. |

Các giá trị trong bảng là plan mặc định. Chỉnh tại `config/topology.yaml` và
render lại Compose env cùng YAML NF. Mạng nội bộ của Core cần dành riêng cho
lab. Xem [runbook Phase 1](../infrastructure/open5gs/README.md).

## Điều khiển và đo lường

[Orchestrator Phase 5](05-orchestrator.md) đọc snapshot Kubernetes/OVSDB,
tính quyết định từ một tỷ lệ vi phạm được cấp và kiểm tra hội tụ sau thay đổi.
[Runner Phase 6](06-experiments.md) tạo tải open-loop từ UE, đo các cửa sổ
và cấp tỷ lệ vi phạm đo được cho policy.

```mermaid
flowchart LR
    SC["Scenario S1–S4"] --> RUN["Experiment runner"]
    RUN --> LOAD["UE load generator"]
    LOAD --> MEC["MEC"]
    LOAD --> OBS["Telemetry"]
    OVS["OVS"] --> OBS
    K8S["Kubernetes API"] --> OBS
    OBS --> P["Baseline policy"]
    P --> REC["Reconciler"]
    REC --> OVS
    REC --> K8S
    RUN --> OUT["JSONL / CSV"]
```

Mỗi trial cần snapshot, drain, restore, cooldown, preflight, tải nền, quyết
định, chuyển trạng thái, quan sát phục hồi và kiểm tra restore. S1 lấy 24 RPS,
75.000 vòng PBKDF2, ngưỡng 500 ms và một Pod 500m CPU làm cấu hình mốc. S2 cần
bằng chứng bộ đếm OVS và CPU khỏe. S3 cần kiểm chứng cả hai bottleneck và bốn
can thiệp đối chứng. S4 đo theo chuỗi tải và ghi chi phí tài nguyên theo thời gian.
