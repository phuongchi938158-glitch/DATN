# Phase 6 · Runner, telemetry và báo cáo

**Kiểm chứng runner · 2026-12-08.** Smoke từ UE hoàn thành 4/4 request,
thu 6 mẫu telemetry và giữ nguyên snapshot MEC/OVS. Đã kiểm tra cấu hình
S1–S4 và chạy 28 test offline. Bằng chứng nằm tại
`phase6-runtime.vkXMM8SS/smoke-final/`.

Runner phát HTTP qua cùng network namespace với UE. Route tới
`10.47.0.2:30080` phải đi qua PDU TUN, và preflight đòi hỏi Deployment
MEC đã hội tụ cùng `/readyz` trả 200 từ UE. Worker mở kết nối theo lịch
open-loop, giới hạn số request đang bay và ghi cả request bị từ chối ở
client. Thu thập dữ liệu và áp policy diễn ra đồng thời với lịch phát tải.

| Profile | Tải pilot |
|---|---|
| S1 compute | 24 RPS, 75.000 vòng PBKDF2, SLO 500 ms, 1 Pod 500m, policing tắt. |
| S2 network | 24 RPS, payload 64 KiB, 0 vòng PBKDF2, policing chiều phản hồi 4 Mbit/s. |
| S3 combined | 24 RPS, 75.000 vòng PBKDF2, payload 64 KiB và policing chiều phản hồi 4 Mbit/s. |
| S4 dynamic | 6 → 24 → 6 RPS, cùng workload 75.000 vòng PBKDF2. |

Các giá trị S2/S3/S4 là điểm bắt đầu hiệu chỉnh. S1 giữ cấu hình workload đã
ghi trong tài liệu dự án. Bằng chứng bottleneck được xác định từ telemetry
của từng lần chạy trên host này.

## Kiểm tra cấu hình và smoke test

Chạy từ gốc dự án. Dùng kubeconfig riêng của `mec-k8s`, Docker image
`mec-benchmark:local` đã build ở Phase 4, cùng helper OVS Phase 5.
Cần `tc` trên host và Pod MEC dùng cgroup v2.

```bash
export PATH="$PWD/third_party/bin:$PATH"
export KUBECONFIG=/path/to/lab/kubeconfig
export PYTHONPATH="$PWD/src"
python3 -m mec_orchestrator.experiments.cli validate-config scenarios/*.yaml
python3 -m mec_orchestrator.experiments.cli smoke
```

Smoke gửi bốn request nhẹ từ UE, kiểm tra tất cả thành công, có dữ liệu
CPU và OVS, rồi đối chiếu snapshot trước/sau. Worker và telemetry lưu log
ở thư mục `phase6-runtime.*` của từng lần chạy.

## Chạy benchmark khi đã chuẩn bị lab

```bash
python3 -m mec_orchestrator.experiments.cli run \
  --scenario scenarios/s1_compute.yaml --policy all \
  --allowed-violation-ratio 0.05 --repeats 1 --seed 6 --execute
```

Thay đường dẫn bằng profile S2, S3 hoặc S4 để chạy các pilot tương ứng.
`--policy all` chạy bốn baseline tuần tự theo thứ tự xáo trộn có seed.
Mỗi trial chụp snapshot, đưa lab về baseline của profile và đợi cooldown.
Sau khi worker kết thúc, runner cho các request đã nhận thời gian drain,
khôi phục số replica và rate/burst ban đầu rồi kiểm tra hội tụ. Một
trạng thái bên ngoài các giá trị mà trial đã dự kiến sẽ làm rollback báo
lỗi. Runner dừng cả suite ở trial lỗi. Theo dõi cờ `restored` trong
`trial.json` trước khi chạy tiếp.

Policy nhận tỷ lệ vi phạm đo từ cửa sổ tải. S1/S2/S3 ra một quyết định
sau hai cửa sổ vi phạm liên tiếp theo cấu hình mặc định. S4 có thể tiếp tục
ra quyết định sau cooldown trong từng pha. Các baseline hiện có giữ
nguyên hành vi scale-up và nới policing. Các cửa sổ đã cũ hoặc hết lịch
phát tải được giữ trong báo cáo để phân tích và bỏ qua khi ra quyết định.

## Đọc báo cáo

- `suite.json` chứa topology, phiên bản, cấu hình hiệu lực và thứ tự policy.
  `summary.csv` có một hàng cho mỗi trial, gồm goodput, tỷ lệ vi phạm,
  thời gian trên ngưỡng và P95 tệ nhất trong các cửa sổ.
- `load.jsonl` lưu từng lần phát dự kiến với thời điểm và kết quả. Tỷ lệ
  vi phạm có mẫu số là **toàn bộ request được chào tải**. Timeout, lỗi HTTP,
  lỗi kết nối, trễ lịch và request vượt giới hạn in-flight đều tính là vi phạm.
  P50/P95/P99 trong `windows.csv` chỉ tính HTTP 200 hợp lệ theo nearest rank.
- `telemetry.jsonl` lưu `cpu.stat` theo Pod UID và container ID, counter
  cổng OVS và drop từ `tc`. `intervals.json` ghi delta giữa hai mẫu liên
  tiếp và bỏ qua counter reset hoặc đổi identity. Báo cáo có coverage
  cho replica-seconds và CPU/memory limit-seconds; những ước lượng này
  áp dụng cho khoảng có mẫu và Pod Ready.
- `trial.json` ghi trạng thái preflight, rollback và bằng chứng ban đầu.
  Runner dùng tỷ lệ kỳ bị throttle từ 5% làm dấu hiệu CPU và drop tăng
  làm dấu hiệu policing. `null` nghĩa là thiếu dữ liệu để kết luận hoặc
  profile không có điều kiện kiểm định đó. Đây là dấu hiệu hiệu chỉnh,
  chưa tự xác lập nguyên nhân.
- `actions.json` lưu thời điểm thay đổi và hội tụ. Recovery được tính
  từ khi thao tác hội tụ đến cuối chuỗi hai cửa sổ đạt ngưỡng trong cùng
  pha. Cửa sổ giao nhau với thời gian hội tụ bị bỏ qua. Recovery là
  `null` khi chưa quan sát đủ cửa sổ hoặc khi policy giữ nguyên.

Đồng hồ đơn điệu được dùng xuyên worker và host Linux. Thời gian hoàn
thành request đo từ namespace UE. Các lần chạy đòi hỏi host đủ tài nguyên
vì worker, Core, OVS và Kubernetes chia sẻ máy. Khi bộ đếm rơi mẫu hoặc
scheduler late tăng, xem log thô trước khi dùng số liệu để so sánh.
