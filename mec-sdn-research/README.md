# 5G MEC + SDN + Kubernetes

Khung dự án cho testbed UERANSIM → Open5GS → UPF/N6 → OVS → kind → MEC.
Xem [kiến trúc và sơ đồ mạng](docs/01-network-topology.md).

| Thư mục | Trách nhiệm |
|---|---|
| `config/` | Topology, mặc định, phiên bản tham chiếu |
| `infrastructure/` | Biên triển khai riêng cho Core, RAN, OVS, kind và Kubernetes |
| `services/mec/` | Ứng dụng và container benchmark MEC |
| `src/mec_orchestrator/` | Policy thuần, hợp đồng adapter, telemetry và điều phối trial |
| `scenarios/` | Định nghĩa S1–S4 và tiêu chí xác minh bottleneck |
| `tests/` | Kiểm thử offline |

Chạy kiểm thử offline với Python 3.10 trở lên từ thư mục này.

```bash
PYTHONPATH=src:services/mec/src python3 -m unittest discover -s tests -v
```

Các README thành phần ghi rõ đầu vào cần điền trước khi triển khai. Tệp đánh dấu
`REPLACE_ME` cần giá trị theo máy lab. Các policy đã có logic baseline.
MEC có ứng dụng benchmark và [manifest triển khai trên kind](infrastructure/kubernetes/README.md).
Orchestrator có [runbook Phase 5](docs/05-orchestrator.md). Core Open5GS có [runbook Phase 1](infrastructure/open5gs/README.md). UERANSIM có [runbook Phase 2](infrastructure/ueransim/README.md). N6 qua OVS có [runbook Phase 3](infrastructure/ovs/README.md). Runner, telemetry và báo cáo có [runbook Phase 6](docs/06-experiments.md).
