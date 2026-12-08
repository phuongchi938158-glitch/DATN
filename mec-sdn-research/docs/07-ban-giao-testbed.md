# Bàn giao testbed 5G MEC SDN và Kubernetes

## 1. Mục tiêu và mốc bàn giao

Testbed dùng UE và gNB mô phỏng để kiểm tra đường 5G SA tới MEC, thay đổi tài nguyên xử lý và giới hạn mạng có kiểm soát, rồi so sánh bốn policy trên cùng workload. Tuyến UE → MEC đã được chứng minh bằng HTTP và counter OpenFlow hai chiều. Runner đã qua smoke test trên tuyến này. So sánh S1–S4 là mốc thí nghiệm tiếp theo.

| Thông tin | Giá trị |
|---|---|
| Nhánh và SHA nguồn bàn giao | `main` · `85c5f7ff656972fc90bce695fe11885947a786c0` |
| Phạm vi SHA | Commit đầu tiên, tạo ngày 09/12/2026 lúc 00:38 ICT. Log Phase 1–6 dưới đây ghi lượt chạy ngày 08/12/2026, trước commit này. Các lượt đó có profile và phiên bản thành phần, SHA repo tại lúc chạy chưa có. |
| Môi trường chạy gần nhất | Ubuntu 24.04.3 LTS, Linux `7.0.0-44-generic` x86-64, 12 CPU logic, khoảng 7,46 GiB RAM, cgroup v2. Docker Snap Engine 29.10.0, Compose 5.1.0, OVS 3.3.9, kind 0.27.0 và Kubernetes/kubectl 1.32.2. |
| Profile đã chạy | `mec-core` với một UPF, `mec-ran` với một gNB/UE, bridge `mec-n6-br`, kind `mec-k8s` một node và Deployment MEC một replica, limit 500m CPU / 128 MiB. |
| Kiểm tra chỉ đọc ngày 09/12/2026 | Deployment báo 1 desired/Ready/available/updated, 1 endpoint Ready, 0 Pod terminating. OVS đọc về 0 kbps và burst 0 kbit. |

[Kiểm kê Phase 0](00-phase0-audit.md) · [Phiên bản đã ghim](../config/versions.yaml) · [Topology](../config/topology.yaml)

| Phase | Mục tiêu | Đầu ra | Trạng thái | Bằng chứng |
|---|---|---|---|---|
| 0 | Kiểm kê máy và rủi ro nền | Kiểm tra OS, cgroup, Docker, TUN, SCTP, AVX và subnet | Đã kiểm kê. Phát hiện pool `10.45.0.0/16` đã có route host, lab dùng `10.46.0.0/16`. | [Audit](00-phase0-audit.md), [log truy cập và preflight](../phase1-runtime.UdX9yqvA/phase1-access.log) |
| 1 | Dựng 5GC | Open5GS 2.7.6, MongoDB 7.0.28, provisioning | Runtime PASS. NRF/AMF/SMF/UPF hoạt động. Subscriber tồn tại qua lần down/up MongoDB. | [NRF](../phase1-runtime.MWcwDk3O/phase1-nrf-profiles.txt), [PFCP](../phase1-runtime.MWcwDk3O/phase1-pfcp.txt), [persistence](../phase1-runtime.MWcwDk3O/phase1-persistence.log) |
| 2 | Đưa UE lên mạng | Image UERANSIM 3.2.7, cấu hình gNB/UE và PDU TUN | Runtime PASS. NG Setup, đăng ký và PDU IPv4; ping UPF nhận 3/3. | [gNB](../phase2-runtime.2NRbm7L6/phase2-gnb.log), [UE](../phase2-runtime.2NRbm7L6/phase2-ue.log), [ping](../phase2-runtime.2NRbm7L6/phase2-ping.txt) |
| 3 | Chứng minh N6 qua OVS | Cặp veth, route, OpenFlow, đầu dò HTTP và policing | Runtime PASS trên đầu dò. Counter hai chiều, đối chứng drop, policer trong `tc`, dọn và dựng lại. | [Traversal](../phase3-runtime.nlqcmt1k/phase3-reverified.log), [policing](../phase3-runtime.nlqcmt1k/phase3-policing.log), [cleanup](../phase3-runtime.nlqcmt1k/phase3-cleanup.log) |
| 4 | Phục vụ MEC trong kind | Deployment, probes, Service NodePort và N6 tới node | Runtime PASS từ UE tới Pod. Đầu dò Phase 3 được thay bằng node kind. | [Kubernetes](../phase4-runtime.bStsy9na/phase4-kube-final.log), [UE–MEC](../phase4-runtime.bStsy9na/phase4-ue-mec.log), [IP nguồn](../phase4-runtime.bStsy9na/phase4-source-ip.log) |
| 5 | Điều khiển replica và policing | Orchestrator, bốn policy và hoàn nguyên | PASS dry-run trên API thật. Nhánh apply/rollback được kiểm thử với adapter giả lập. | [Kubernetes dry-run](../phase5-runtime.FNCKG1jc/phase5-joint.json), [OVSDB dry-run](../phase5-runtime.FNCKG1jc/phase5-ovs-dry-run.json), [offline](../phase5-runtime.FNCKG1jc/phase5-offline.log) |
| 6 | Phát tải, đo và báo cáo | Profile S1–S4, runner open-loop, JSONL/CSV | Smoke PASS 4/4, 6 mẫu telemetry, 28 test offline. Benchmark đầy đủ và các lần `--execute` chưa chạy. | [Smoke](../phase6-runtime.vkXMM8SS/smoke-final/001-fixed/trial.json), [CSV](../phase6-runtime.vkXMM8SS/smoke-final/summary.csv), [offline](../phase6-runtime.vkXMM8SS/offline.log) |

## 2. Kiến trúc đang triển khai

```mermaid
flowchart LR
  subgraph RAN["Docker mec-ran"]
    UE["UE · PDU IPv4 10.46.0.3 · uesimtun0"]
    GNB["gNB · 172.30.45.30"]
    UE <-->|"Radio mô phỏng UERANSIM"| GNB
  end
  subgraph CORE["Docker mec-core · bridge 172.30.45.0/24"]
    AMF["AMF · 172.30.45.12"]
    SMF["SMF · 172.30.45.13"]
    NF["SCP / NRF · AUSF / UDM / UDR · NSSF / PCF / BSF · MongoDB"]
    UPF["UPF · 172.30.45.14 · ogstun 10.46.0.1"]
    AMF -.->|"SBI · quản lý session"| SMF
    AMF -.->|"SBI · xác thực / thuê bao"| NF
    SMF -.->|"N4 · PFCP UDP 8805"| UPF
  end
  GNB -.->|"N2 · NGAP SCTP 38412, mang NAS N1"| AMF
  GNB <-->|"N3 · GTP-U UDP 2152"| UPF
  UPF <-->|"N6 · mecn6u0 10.47.0.1/30"| OVS["Host OVS · mec-n6-br · OpenFlow 1.3"]
  subgraph K8S["kind mec-k8s · 1 node"]
    NODE["Node · mecn6e0 10.47.0.2/30"]
    SVC["mec Service · NodePort TCP 30080"]
    POD["MEC Pod · HTTP 8080"]
    NODE <--> SVC <--> POD
  end
  OVS <-->|"OF port 1 ↔ 2"| NODE
  CTRL["Python orchestrator trên host"] -.->|"OVSDB · policing"| OVS
  CTRL -.->|"Kubernetes API · replica"| POD
```

**Đăng ký và PDU.** gNB thực hiện NG Setup với AMF qua N2. UE gửi NAS Registration Request tới AMF qua gNB. AMF sử dụng các NF xác thực và hồ sơ thuê bao để hoàn tất đăng ký. Khi UE yêu cầu PDU session, AMF chuyển quản lý session sang SMF qua SBI. SMF chọn UPF cố định trong cấu hình và thiết lập session tại UPF qua N4. UE nhận PDU Session Establishment Accept và IP trong pool `10.46.0.0/16`; lượt kiểm tra dùng `10.46.0.3`. PLMN là 999/70, TAC 1, S-NSSAI SST 1/SD 000001, DNN `internet`.

**Request và phản hồi.** UE có route `10.47.0.2/32` qua `uesimtun0`. gNB chuyển gói qua N3 tới UPF. UPF giải bao GTP-U và chuyển gói IP ra veth N6 `mecn6u0`. Trên host, OVS chuyển gói từ cổng `mec-n6-upf` sang `mec-n6-edge`. Node kind nhận gói ở `mecn6e0`, rồi Service NodePort 30080 chuyển tới cổng 8080 của MEC Pod, giữ IP nguồn UE theo `externalTrafficPolicy: Local`. Phản hồi quay về node qua đường Service, theo route `10.46.0.0/16 via 10.47.0.1` qua cùng bridge và UPF, sau đó qua N3, gNB và TUN của UE.

**Biên cluster.** Kubernetes chứa MEC Deployment, ConfigMap, Service, EndpointSlice và các thành phần hệ thống kind. Core, MongoDB, gNB và UE chạy bằng Docker bên ngoài cluster. OVS chạy trên host. Container phát tải tạm chia sẻ network namespace của UE. Đầu dò HTTP ngoài cluster là profile Phase 3. Profile Phase 4/6 dùng node kind làm đầu N6 phía dịch vụ.

[Open5GS renderer](../infrastructure/open5gs/render.py) · [UERANSIM](../infrastructure/ueransim/README.md) · [Luật N6](../infrastructure/ovs/link.sh) · [Service MEC](../infrastructure/kubernetes/base/service.yaml)

## 3. Khả năng điều khiển hiện có

| Thao tác | Ai quyết định và điều khiển ở đâu | API hoặc script | Hiệu lực và mức tự động hóa |
|---|---|---|---|
| Chọn đầu nối N6 và cài route/flow | Người vận hành chọn `--edge probe` hoặc `--edge kind`. Script gắn veth vào namespace UPF và đầu đích, đặt route UE/chiều về, lập flow trên bridge. | `infrastructure/ovs/n6.py apply`, `cleanup`; `link.sh` gọi `ip`, `ovs-vsctl`, `ovs-ofctl`. | Lệnh thủ công khởi tạo cấu hình tự động. Phase 3 chạy đầu dò, Phase 4 chuyển sang node kind. Đối chứng drop chỉ làm gián đoạn luồng thử trên cùng đường. |
| Đổi tuyến SDN khi đang chạy | Người vận hành có thể đổi đầu nối N6 bằng teardown/apply. Orchestrator dùng một đường N6 đã cấu hình. | Hai port OpenFlow 1.3, một bridge. | Hai lần gắn đầu nối có bằng chứng runtime. Chọn đường thay thế theo telemetry, multipath và chuyển tuyến không gián đoạn chưa được triển khai. |
| Nới policing chiều phản hồi | `network` đề xuất tăng rate nếu SLA vi phạm và policer hiện bật dưới mức đích. `joint` kết hợp quyết định mạng và compute. Burst giữ giá trị snapshot. | `OvsDbAdapter` và OVSDB transaction có precondition trên rate/burst. Lệnh `n6.py police` dành cho kiểm tra thủ công. | Runtime đã áp thủ công 10 Mbit/s, thấy rule trong `tc` và trả về 0. Giao dịch orchestrator đã qua dry-run OVSDB; policy-driven apply chưa có log runtime. |
| Scale MEC | `compute` tăng một replica khi tỷ lệ vi phạm vượt ngưỡng và chưa tới trần. `joint` dùng cùng logic. `fixed` giữ cấu hình. | `KubectlAdapter` gọi `kubectl scale deployment/mec --current-replicas`. Controller đọc Deployment, Pod và EndpointSlice; `apply --restore-after` hoàn nguyên. Runner Phase 6 có đường gọi policy từ telemetry. | Dry-run Kubernetes xác nhận đề xuất 1 → 2 và từ chối precondition cũ. Apply/rollback đã qua test giả lập. Runtime đã quan sát 1 replica Ready; chưa có bằng chứng scale MEC thật và hội tụ ở 2 replica. |
| Scale hoặc chọn UPF | SMF dùng một UPF đã khai báo. Người vận hành cấu hình endpoint khi render Core. | `smf.pfcp.client.upf` trong YAML do renderer sinh, endpoint `172.30.45.14:8805`. | PFCP association hai đầu và PDU qua UPF này đã PASS. Tự động chọn/scale UPF chưa triển khai. Chưa kiểm chứng PDU session đang hoạt động sẽ giữ IP, chuyển anchoring, gián đoạn hay phải thiết lập lại khi thay UPF. |

Orchestrator Phase 5 chạy theo từng lời gọi. Runner Phase 6 thực thi policy theo cửa sổ khi bật `--execute`. Hai API điều khiển có hoàn nguyên bù trừ, do đó các lần chạy policy nên dùng một tiến trình điều khiển lab. [Runbook Phase 5](05-orchestrator.md) · [Runner Phase 6](06-experiments.md)

## 4. Telemetry và workload

Runner khởi chạy một worker Python ngắn hạn trên image `mec-benchmark:local` với `--network container:<UE>`. Worker phát HTTP open-loop theo lịch đơn điệu, có giới hạn in-flight và timeout 2 giây. Đường thử là `/work?iterations=…&payload_bytes=…`; PBKDF2 tạo tải CPU và payload tạo nhu cầu băng thông chiều về. Smoke phát 2 RPS trong 2 giây. Profile pilot S1–S4 dùng cửa sổ 5 giây; S1 có 24 RPS, 75.000 vòng và ngưỡng 500 ms.

| Metric | Công cụ và điểm đo | Đơn vị, cửa sổ và quy tắc | Nơi lưu |
|---|---|---|---|
| Offered, admitted, succeeded, lỗi | Worker ở namespace UE | Số request từng cửa sổ. Offered gồm mọi tick theo lịch, admitted là tick khởi tạo request, succeeded là HTTP 200 hợp lệ. Trễ lịch, đầy in-flight, timeout, lỗi kết nối, HTTP và response sai được phân loại. | `load.jsonl`, `windows.csv` |
| HTTP latency P50/P95/P99 | Đồng hồ monotonic của worker UE | ms từ trước khi mở TCP đến khi đọc xong HTTP response. Percentile của HTTP 200 hợp lệ là mẫu có hạng `ceil(N × p)` theo thứ tự tăng dần. Đo HTTP request latency trọn lượt, gồm xử lý MEC và đường về. | `load.jsonl`, `windows.csv`; `summary.csv` có P95 tệ nhất trong các cửa sổ |
| MEC service time | `monotonic_ns()` trong MEC Pod | `service_ms = (t_sau_workload − t_trước_workload) / 10⁶` theo request. Worker benchmark hiện tổng hợp latency ở UE. | JSON response `/work`, [kiểm thử Phase 4](../phase4-runtime.bStsy9na/phase4-ue-mec.log) |
| RTT ICMP và jitter | `ping -I uesimtun0` từ UE đến IP UPF | RTT ICMP theo gói, ms, ở smoke Phase 2. Dòng `mdev` là độ phân tán RTT của ping. Runner chưa tính jitter HTTP và chưa đo one-way delay. | [Log ping Phase 2](../phase2-runtime.2NRbm7L6/phase2-ping.txt) |
| SLA violation | Tổng hợp từ worker UE | `(offered − succeeded + số HTTP 200 hợp lệ có latency > SLO) / offered` theo cửa sổ; cả trial cộng tử và mẫu trước khi chia. Lỗi và không được admitted tính là vi phạm. | `windows.csv`, `trial.json`, `summary.csv` |
| Goodput và response bandwidth | Worker UE đọc HTTP | `succeeded / giây`, và `8 × tổng byte response thành công / giây / 10⁶` theo cửa sổ. Giá trị HTTP gồm header và body. | `windows.csv`, `summary.csv` |
| CPU và throttling | `kubectl exec` đọc `/sys/fs/cgroup/cpu.stat` trong mỗi MEC container | Pilot lấy mẫu khoảng 2 giây, smoke khoảng 0,75 giây. Delta chỉ khi cùng Pod UID và container ID, bỏ reset. Baseline ratio = `ΣΔnr_throttled / ΣΔnr_periods`; thời gian CPU theo µs. | `telemetry.jsonl`, `intervals.json`, `trial.json` |
| N6/OVS và policing | Counter OpenFlow khi kiểm thử path; `/sys/class/net/<edge>/statistics` và `tc -j -s` khi chạy trial | Flow theo gói/byte; telemetry theo delta hai mẫu cùng ifindex. Ghi riêng drop policer khi có counter, `null` khi thiếu. `baseline_return_port_rx_mbps` lấy delta RX phía phản hồi theo thời gian lấy mẫu. | Log traversal Phase 3/4; `telemetry.jsonl`, `intervals.json`, `trial.json` |
| Tài nguyên và recovery | Pod Ready, container limits và timeline controller | Ước lượng replica-seconds, millicore-seconds, MiB-seconds trên khoảng có mẫu. Recovery lấy từ hội tụ của hành động đầu tiên tới cuối chuỗi cửa sổ đạt ngưỡng trong cùng pha, mặc định hai, và chỉ tính cửa sổ bắt đầu sau hội tụ. `null` nếu chưa quan sát đủ hoặc policy giữ nguyên. | `intervals.json`, `actions.json`, `trial.json`, `summary.csv` |

Smoke 4/4 có 0 vi phạm và P95 cửa sổ khoảng 22,19 ms trên bốn mẫu tải nhẹ. Giá trị này mô tả lần smoke, tải S1 ở 24 RPS chưa có số đo mới. [CSV smoke](../phase6-runtime.vkXMM8SS/smoke-final/summary.csv) · [Quy tắc trong mã](../src/mec_orchestrator/experiments/report.py)

## 5. Runbook tái hiện

Chạy từ gốc `mec-sdn-research/` trên Ubuntu x86-64 có AVX, SCTP, TUN, Docker/Compose, OVS đang chạy, Python với PyYAML và các client đã ghim. Dùng Docker có quyền truy cập daemon, repo nằm dưới home nếu dùng Snap. Kiểm tra route/bridge không trùng subnet N6, Core và UE. Giữ khóa SIM và kubeconfig riêng. Dùng một kubeconfig của `mec-k8s` và giữ đủ RAM trước khi khởi tạo kind.

| Bước | Lệnh và điểm chuyển bước | Khi lỗi |
|---|---|---|
| 1. 5GC | Chạy khối preflight/build trong runbook Core. Render Open5GS, build image, đưa MongoDB lên, provision subscriber, đưa Core lên. Chuyển bước khi MongoDB/NRF healthy, AMF lắng nghe SCTP và SMF/UPF ghi `PFCP associated`. | `core ps --all`, `core logs --no-color --timestamps --tail 200`; kiểm tra TUN, SCTP, subnet, NF profile và provisioning. [Runbook Core](../infrastructure/open5gs/README.md) |
| 2. RAN | `python3 infrastructure/ueransim/render.py`, `ran config --quiet`, `ran build gnb`, `ran up -d --no-build gnb`. Sau NG Setup, chạy `ran up -d --no-build ue`. Chuyển bước khi UE nhận Registration/PDU Accept và ping UPF qua TUN. | `ran logs gnb`, `ran logs ue`, `core logs amf smf upf`. Các hàm `ran`/`core` và env file lấy từ runbook. [Runbook RAN](../infrastructure/ueransim/README.md) |
| 3. N6 và đầu dò | Build helper theo runbook OVS, `python3 -u infrastructure/ovs/n6.py apply` và `python3 -u infrastructure/ovs/n6.py verify`. Chuyển bước khi HTTP 200, counter hai chiều tăng và đối chứng drop có hiệu lực. | `n6.py inspect`, `docker logs mec-n6-probe`, so route, veth và flow. [Runbook OVS](../infrastructure/ovs/README.md) |
| 4. kind và MEC | `kind create cluster --name mec-k8s --config infrastructure/kind/cluster.yaml --wait 180s`. Build `mec-benchmark:local`, `kind load docker-image mec-benchmark:local --name mec-k8s`, rồi `kubectl --context kind-mec-k8s apply -k infrastructure/kubernetes/overlays/local`. Chuyển bước khi rollout thành công và có 1 endpoint Ready. | `kubectl --context kind-mec-k8s -n mec describe deployment mec`, `kubectl --context kind-mec-k8s -n mec logs deployment/mec`. Runbook có cách dùng API node với TLS khi loopback timeout. [Runbook Kubernetes](../infrastructure/kubernetes/README.md) |
| 5. UE → MEC | Thay đầu dò bằng node kind và chạy khối minh họa bên dưới. Chuyển bước khi health, readiness, workload trả 200, Pod ID thuộc EndpointSlice Ready và sau đối chứng drop HTTP phục hồi. | `n6.py inspect --edge kind`, kiểm tra route ngược `10.46.0.0/16`, log Pod và log đường UE. |
| 6. Điều khiển và telemetry | `PYTHONPATH=src python3 -m mec_orchestrator.cli inspect`, sau đó `PYTHONPATH=src python3 -m mec_orchestrator.experiments.cli smoke`. Chuyển sang benchmark khi smoke hoàn thành, có telemetry và snapshot trước/sau khớp. | Xem `trial.json`, `load.stderr.log`, `telemetry.jsonl`. Khi benchmark báo rollback lỗi, đối chiếu lại replica và policing trước trial tiếp theo. [Orchestrator](05-orchestrator.md) · [Thí nghiệm](06-experiments.md) |

Kịch bản minh họa là kiểm chứng Phase 4 ở profile `mec-k8s`. Chạy khối từ lúc probe Phase 3 đang gắn và MEC đã Ready. Nếu N6 đã nối node kind, dùng hai lệnh cuối để lấy lại bằng chứng.

```bash
set -euo pipefail
export PATH="$PWD/third_party/bin:$PATH"
export KUBECONFIG=/path/to/lab/kubeconfig
evidence="$(mktemp -d "$PWD/phase4-runtime.XXXXXXXX")"
kubectl --context kind-mec-k8s -n mec rollout status deployment/mec --timeout=180s
python3 -u infrastructure/ovs/n6.py cleanup
python3 -u infrastructure/ovs/n6.py apply --edge kind
python3 -u infrastructure/ovs/n6.py verify --edge kind | tee "$evidence/phase4-ue-mec.log"
kubectl --context kind-mec-k8s -n mec logs deployment/mec --tail=200 >"$evidence/phase4-pod.log"
```

Giữ log phiên bản, cấu hình, stdout của kiểm chứng, log Pod và các tệp `suite.json`, `summary.csv`, `trial.json`, `windows.csv`, `load.jsonl`, `telemetry.jsonl` và `actions.json` khi chạy trial. Chia sẻ log đã lọc thông tin xác thực. Dọn theo thứ tự N6 `n6.py cleanup`, manifest MEC bằng `kubectl --context kind-mec-k8s delete -k infrastructure/kubernetes/overlays/local`, RAN bằng `ran down`, Core bằng `core down` để giữ MongoDB volume. Chỉ dùng `kind delete cluster --name mec-k8s` khi cần xóa cluster riêng của testbed.

## 6. Bằng chứng kiểm thử

Các đường dẫn log bên dưới tính tương đối từ tài liệu trong repo. Log Phase 1–6 vẫn có tại workspace nhưng thư mục `phase*-runtime.*` bị Git ignore, nên clone chỉ có source sẽ cần bản sao bằng chứng riêng. Bản ghi không gán SHA bàn giao cho các lượt chạy cũ. Tên profile trong bảng là provenance có thể đối chiếu từ log.

| Kịch bản | Commit/profile | Lệnh chạy | Kỳ vọng | Quan sát thực tế | Log hoặc kết quả |
|---|---|---|---|---|---|
| Tĩnh · cấu hình S1–S4 | Profile pilot Phase 6 | `PYTHONPATH=src python3 -m mec_orchestrator.experiments.cli validate-config scenarios/*.yaml` | Bốn YAML hợp lệ | S1/S2/S3 mỗi profile 6 cửa sổ, S4 có 12 | [scenarios.log](../phase6-runtime.vkXMM8SS/scenarios.log) |
| Offline · đơn vị và mô phỏng | Source Phase 6 trước commit đầu tiên | `PYTHONPATH=src:services/mec/src python3 -m unittest discover -s tests -q` | Kiểm tra policy, HTTP, metric, counter reset, lỗi và rollback | 28 test đạt; hoàn nguyên được kiểm bằng adapter giả lập | [offline.log](../phase6-runtime.vkXMM8SS/offline.log) |
| Runtime · UE attach và PDU | UERANSIM 3.2.7 và Open5GS 2.7.6 | `ran up -d --no-build gnb`, `ran up -d --no-build ue`, `ran exec -T ue ping -I uesimtun0 -c 3 -W 2 10.46.0.1` | NG Setup, Registration/PDU Accept, ping UPF | UE có `10.46.0.3/16`; 3/3 phản hồi ICMP | [UE](../phase2-runtime.2NRbm7L6/phase2-ue.log), [ping](../phase2-runtime.2NRbm7L6/phase2-ping.txt) |
| Runtime · N6 tới đầu dò và policing | `--edge probe`, bridge `mec-n6-br` | `python3 -u infrastructure/ovs/n6.py verify`; `n6.py police --rate 10000 --burst 1000` theo runbook | HTTP 200 qua OVS, drop rule chặn được request, tc thấy policer | HTTP 200 trước và sau drop; 4 gói bị chặn; `tc` ghi 10 Mbit/s, đọc lại rate/burst bằng 0 sau khi hoàn nguyên | [Traversal](../phase3-runtime.nlqcmt1k/phase3-reverified.log), [policing](../phase3-runtime.nlqcmt1k/phase3-policing.log) |
| Runtime end-to-end · đổi đầu nối N6 và UE → MEC | `--edge kind`, `mec-k8s`, K8s 1.32.2 | `n6.py cleanup`, `n6.py apply --edge kind`, `n6.py verify --edge kind` | Endpoint Ready, UE nhận HTTP 200, counter hai chiều tăng | Health/readiness/work đều 200. Pod ID khớp EndpointSlice. Pod thấy nguồn `10.46.0.3`. Rule drop đếm 6, timeout rồi phục hồi. Đổi từ đầu dò sang node thực, chưa có test multipath. | [Kubernetes](../phase4-runtime.bStsy9na/phase4-kube-final.log), [HTTP và flow](../phase4-runtime.bStsy9na/phase4-ue-mec.log), [IP nguồn](../phase4-runtime.bStsy9na/phase4-source-ip.log) |
| API thật · dry-run scale và policing | `joint`, input vi phạm 0,4, policer ban đầu 0 | `python3 -m mec_orchestrator.cli validate --policy joint --violation-ratio 0.4 --allowed-violation-ratio 0.05 --high-rate-kbps 10000`; `cli check-ovs --rate 10000 --burst 1000` | Chấp nhận ý định scale 1 → 2 và giao dịch policing thử, snapshot giữ nguyên | Dry-run thành công, precondition sai bị từ chối. Cuối lượt vẫn 1 replica Ready và rate/burst 0/0. | [Joint](../phase5-runtime.FNCKG1jc/phase5-joint.json), [OVS](../phase5-runtime.FNCKG1jc/phase5-ovs-dry-run.json), [precondition](../phase5-runtime.FNCKG1jc/phase5-stale-preconditions.log) |
| Runtime end-to-end · smoke có telemetry | `smoke/fixed`, 2 RPS × 2 giây | `PYTHONPATH=src python3 -m mec_orchestrator.experiments.cli smoke` | 4 request thành công, có cgroup/OVS samples, snapshot trước/sau khớp | 4/4 thành công, 6 mẫu telemetry, 0 lỗi collector, không có thao tác actuator | [Trial](../phase6-runtime.vkXMM8SS/smoke-final/001-fixed/trial.json), [raw telemetry](../phase6-runtime.vkXMM8SS/smoke-final/001-fixed/telemetry.jsonl) |

## 7. Khoảng trống và việc có thể giao

| Việc cho agent và mục tiêu | File liên quan | Phụ thuộc | Đầu ra và tiêu chí nghiệm thu |
|---|---|---|---|
| Tạo gói bằng chứng tái dùng sau clone | `.gitignore`, các `phase*-runtime.*`, runbook từng phase | Chính sách lưu trữ của nhóm và kiểm tra bí mật | Gói log đã lọc kèm manifest SHA-256, commit/profile và giờ chạy. Clone mới mở được log từ manifest; không chứa kubeconfig, key hay OPc. |
| Xác nhận scale và rollback bằng runtime | `src/mec_orchestrator/controller.py`, `adapters/k8s.py`, `docs/05-orchestrator.md` | Quyền thay đổi lab, EndpointSlice ổn định và đủ RAM | Lượt 1 → 2 → 1 replica, ghi timestamp hội tụ, cả hai Pod Ready và thuộc EndpointSlice ở mốc 2. UE tiếp tục gửi HTTP. Có snapshot chứng minh sau rollback khớp đầu vào. |
| Hiệu chỉnh S1–S4 và chạy lặp | `scenarios/*.yaml`, `experiments/runner.py`, `telemetry/collector.py` | Cho phép `--execute`, máy ổn định, log host/cgroup/counter và thiết kế so sánh đã chốt | Pilot đo throttle và drop, sửa profile nếu thiếu bằng chứng. Các lượt lặp lưu seed, mẫu lỗi, coverage và trạng thái restore. Báo cáo goodput, tỷ lệ vi phạm, recovery và phân tán giữa các trial, không chỉ số trung bình. |
| Ổn định môi trường demo | `infrastructure/kubernetes/README.md`, `docs/00-phase0-audit.md` | Máy hoặc khung giờ lab đủ RAM, kiểm tra Docker và đường API TLS | Một lần dựng và chạy UE → MEC có log áp lực host. Không có tiến trình người dùng bị oomd dừng, không có Pod restart do áp lực tài nguyên, API còn truy cập được trong cửa sổ kiểm tra. Phase 4 từng ghi nhận API timeout và oomd dừng Chrome. |
| Thử đổi tuyến SDN giữa hai đường | `infrastructure/ovs/desired-state.yaml`, `link.sh`, adapter OVS, runner | Hai đường có thể phân biệt, policy chuyển đường được duyệt | Thử chuyển đường có timestamp, counter/trace cho từng đường, đo gián đoạn và request thất bại trong lúc chuyển. Có fallback và bằng chứng khôi phục trên tuyến gốc. |
| Nghiên cứu chọn UPF hoặc thay UPF | `infrastructure/open5gs/render.py`, `config/topology.yaml`, runbook RAN | UPF thứ hai, topology N3/N4/N6 riêng và tài liệu thiết kế anchoring | Có ma trận phiên mới và phiên đang hoạt động. Ghi UPF thực sự mang N3/N6, IP UE, mất gói và thời gian phục hồi. Phân biệt chọn UPF cho session mới với xử lý session đang chạy. |
| Mở rộng chỉ số độ trễ nếu cần | `experiments/worker.py`, `experiments/report.py` | Định nghĩa jitter của PM; đồng bộ đồng hồ nếu cần one-way delay | Metric có điểm đo, đơn vị, sai số và test với mẫu biết trước. Báo cáo tách HTTP latency, ICMP RTT và phép đo một chiều. |

**Câu hỏi PM cần chốt**

1. Mốc nghiên cứu ưu tiên chứng minh hiệu quả điều khiển replica và policing, hay cần đổi tuyến thật? Nếu cần đổi tuyến, thu counter/trace hai đường cùng số request gián đoạn để chọn tiêu chí chấp nhận.
2. Với UPF, demo chỉ cần chọn UPF cho session mới hay phải duy trì phiên đang hoạt động? Để chốt, cần log NAS/PFCP, UE IP trước/sau và luồng đang chạy có đánh dấu thời điểm chuyển.
3. Sai số SLA, ngưỡng vi phạm và số lần lặp cần ở mức nào? Dùng pilot để đo biến thiên giữa trial, mức scheduler late và coverage, rồi chốt số lặp và tiêu chí loại trial trước khi chạy so sánh chính thức.
