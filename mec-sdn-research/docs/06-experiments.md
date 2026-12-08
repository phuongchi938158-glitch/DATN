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

| Profile | Tải khởi điểm trước hiệu chuẩn |
|---|---|
| S1 compute | 24 RPS, 75.000 vòng PBKDF2, SLO 500 ms, 1 Pod 500m, policing tắt. |
| S2 network | 24 RPS, payload 64 KiB, 0 vòng PBKDF2, policing chiều phản hồi 4 Mbit/s. |
| S3 combined | 24 RPS, 75.000 vòng PBKDF2, payload 64 KiB và policing chiều phản hồi 4 Mbit/s. |
| S4 dynamic | 6 → 24 → 6 RPS, cùng workload 75.000 vòng PBKDF2. |

Các giá trị S2/S3/S4 là điểm bắt đầu hiệu chỉnh. S1 giữ cấu hình workload đã
ghi trong tài liệu dự án. Bằng chứng bottleneck được xác định từ telemetry
của từng lần chạy trên host này.

Xem bộ thông số bàn giao và các đối chứng đã chạy trước khi dùng YAML hiện tại cho benchmark. [Hiệu chuẩn Issue 04](10-issue04-calibration.md)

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

## Giao diện policy

`Controller.plan` gọi `decide(observation, config)`. Ba trường của
`Observation` có hai nguồn dữ liệu là cửa sổ UE vừa tổng hợp và snapshot
MEC/OVS chụp tại thời điểm lập kế hoạch.

| Trường | Nguồn, đơn vị và ý nghĩa | Baseline đọc trường |
|---|---|---|
| `violation_ratio` | Tỷ lệ trong khoảng 0–1 của riêng cửa sổ kích hoạt quyết định. Tử số gồm request lỗi hoặc vượt giới hạn latency, mẫu số là toàn bộ request được chào tải theo lịch của cửa sổ. | `compute`, `network`, `joint` |
| `replicas` | Số replica mong muốn trong Deployment MEC tại lúc lập kế hoạch, đơn vị replica. | `compute`, `joint` |
| `rate_kbps` | Rate policing hiện tại đọc từ OVS trước khi quyết định, đơn vị kbit/s. Giá trị 0 biểu thị policing tắt. | `network`, `joint` |

`fixed` luôn trả về giữ nguyên. `compute` so sánh
`allowed_violation_ratio` và `max_replicas` để tăng một replica.
`network` dùng cùng ngưỡng vi phạm và chỉ nâng rate đang bật lên
`high_rate_kbps` nếu rate hiện tại thấp hơn mức đó. `joint` kết hợp hai
quyết định trên cùng `Observation`. CPU throttling và OVS drops dùng
để chẩn đoán profile qua telemetry, ngoài đầu vào của cả bốn baseline.

Runner đọc các cửa sổ theo thứ tự worker UE phát kết quả. Trong trial
live, runner xét gọi policy khi đủ `sla.sustained_windows` cửa sổ trên
ngưỡng trong cùng pha (mặc định 2). Cửa sổ đạt ngưỡng hoặc chuyển pha
đặt lại bộ đếm. Policy nhận tỷ lệ của cửa sổ đang xét, còn các cửa sổ
trước đó góp vào bộ đếm. Smoke chỉ đọc và không gọi policy.

Runner giữ cửa sổ trong báo cáo nhưng bỏ qua cơ hội ra quyết định khi
lịch tải đã hết hoặc lúc đọc đã qua `end + window_timeout + 2` giây.
S1–S3 có tối đa một quyết định mỗi trial, kể cả quyết định giữ nguyên.
S4 có thể quyết định lại khi đã đủ cooldown tính từ lúc kết thúc quyết
định trước và `start` của cửa sổ đang xét không sớm hơn mốc đó. Bộ đếm
được cập nhật trước các kiểm tra thời gian và cooldown, rồi đặt lại
sau khi hoàn tất quyết định. Nếu index hoặc pha lệch lịch, số bản ghi
request khác số dự kiến, hoặc worker kết thúc khi còn thiếu cửa sổ,
trial báo lỗi và giữ những cửa sổ đã thu hợp lệ. Mỗi request lỗi đã có
bản ghi vẫn được tính vào tỷ lệ vi phạm.

`Action` luôn có `reason`. Hai trường `replicas` và `rate_kbps` là
đích tuyệt đối. Cả hai `null` là giữ nguyên, một trường có giá trị là
đổi tài nguyên tương ứng, và cả hai có giá trị là đổi cả replica lẫn
rate. `Controller.plan` kiểm tra miền tỷ lệ và cấu hình giới hạn.
Policy áp ngưỡng, trần replica và điều kiện nới rate. Khi áp dụng,
`Controller.apply` kiểm tra Deployment ổn định và snapshot còn khớp
kế hoạch. Adapter Kubernetes kiểm tra ít nhất một replica và yêu cầu
số replica hiện tại khớp. Adapter OVS dùng rate/burst hợp lệ và đối
chiếu cấu hình trước khi ghi, với burst giữ theo snapshot. Controller
chờ Deployment và số endpoint Ready khớp đích rồi đọc lại rate/burst
OVS để xác nhận hội tụ. Controller thử rollback khi gặp lỗi áp dụng
hoặc xác nhận. Runner ghi kết quả khôi phục baseline của cả trial riêng
trong `trial.json`.

### Lần theo một quyết định

Trong `actions.json`, `window` khớp với `index` trong `windows.csv`.
`phase`, `window_start` và `window_end` xác định cùng cửa sổ.
`plan.policy`, `plan.observation` và `plan.before` ghi policy, đầu vào
và snapshot trước thay đổi. Đọc `plan.action.replicas`,
`plan.action.rate_kbps` và `plan.action.reason` để xem quyết định và
lý do. Ngưỡng và giới hạn hiệu lực nằm ở `trial.json.settings`.

Ví dụ, nếu `window=1` có `violation_ratio=0.20` và
`plan.observation.replicas=1`, `compute` có thể ghi
`plan.action.replicas=2`, `plan.action.rate_kbps=null` và lý do
`Increase replicas`. `started` là mốc ghi quyết định trước khi thực
thi. `changed=true` biểu thị có yêu cầu thay đổi. `status` là `held`
khi giữ nguyên, `pending` lúc bắt đầu thực thi, `converged` khi đã
xác nhận hoặc `failed` nếu thực thi lỗi. Bản ghi hội tụ có snapshot
`observed` và mốc `converged`. Bản ghi lỗi có `error`. Lỗi lúc lập kế
hoạch, trước khi policy trả về quyết định, được ghi trong `trial.json.error`.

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

### Hai phép đo thời gian phục hồi SLA

- `recovery_seconds` giữ phép đo từ mốc `converged` của thay đổi đầu
  tiên đã hội tụ tới cuối chuỗi đủ `sustained_windows` cửa sổ đạt ngưỡng
  trong pha của action. Phép đo chỉ xét cửa sổ có `start >= converged`.
  Giá trị là `null` nếu chưa đủ chuỗi trong pha hoặc không có thay đổi
  nào hội tụ.
- `sla_episodes` trong `trial.json` đo từ `start` của cửa sổ UE hợp lệ
  đầu tiên có `violation_ratio > allowed_violation_ratio` đến `end` của
  cửa sổ xác nhận. Chuỗi xác nhận gồm hai cửa sổ hợp lệ đạt ngưỡng
  (`<= allowed_violation_ratio`), hoặc số cửa sổ ở
  `trial.json.sustained_windows` mà runner dùng. Các cửa sổ phải cùng
  pha, có index liền nhau và mốc cuối cửa sổ trước trùng mốc đầu cửa
  sổ sau. Một cửa sổ vi phạm, tỷ lệ thiếu/không hợp lệ hoặc khoảng
  trống làm chuỗi xác nhận bắt đầu lại. Đợt đang mở giữ mốc đầu cho
  đến khi xác nhận phục hồi, đổi pha hoặc hết trial. Phép đo chỉ dùng
  các hàng UE của `windows.csv` và áp dụng cả khi `actions.json` là `[]`.

Nếu đợt vi phạm bắt đầu ở giây 0, action hội tụ ở giây 6 và hai cửa
sổ dùng chung để xác nhận đạt SLA kết thúc ở giây 20, đợt có
`duration_seconds=20` và `recovery_seconds=14`.

Từ một hàng `summary.csv`, dùng `repetition` (đệm đủ ba chữ số) và
`policy` để mở thư mục như `001-fixed/`. Ba cột mới là
`sla_violation_episodes`, `sla_unrecovered_episodes` và
`sla_longest_recovery_seconds`. Cột cuối lấy thời lượng lớn nhất
trong các đợt đã phục hồi và để trống khi không có đợt nào phục hồi.
Trong `trial.json.sla_episodes`, dùng `phase`, `start_window` và
`recovery_window` để dò `index` trong `windows.csv`. Một đợt có
`status=unrecovered` khi hết pha hoặc hết trial mà chưa xác nhận phục
hồi. Khi đó `recovery_window`, `recovered_at` và `duration_seconds`
đều là `null`. `sla_violation_episodes_by_phase` ghi số đợt theo pha
đã quan sát, kể cả 0 nếu pha có cửa sổ nhưng không vi phạm.

Fixture [sla-recovery](../tests/fixtures/sla-recovery) giữ các cột và
trường cần đối chiếu của một trial `fixed` với ngưỡng 0,05. Pha `peak`
có hai đợt phục hồi trong 25 giây (cửa sổ 0 đến 4, chuỗi đạt SLA là
3–4) và 15 giây (cửa sổ 5 đến 7, chuỗi 6–7). Pha `low` có một đợt
chưa phục hồi vì chỉ có một cửa sổ đạt trước khi chuyển sang `cool`.
`cool` có 0 đợt. Vì vậy hàng `summary.csv` ghi 3 đợt, 1 chưa phục
hồi, đợt phục hồi dài nhất 25 giây và ô `recovery_seconds` trống.

Đồng hồ đơn điệu được dùng xuyên worker và host Linux. Thời gian hoàn
thành request đo từ namespace UE. Các lần chạy đòi hỏi host đủ tài nguyên
vì worker, Core, OVS và Kubernetes chia sẻ máy. Khi bộ đếm rơi mẫu hoặc
scheduler late tăng, xem log thô trước khi dùng số liệu để so sánh.
