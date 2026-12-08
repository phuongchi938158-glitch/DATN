# Issue 05 · Benchmark bốn baseline

**Chuẩn bị xong, chờ profile Issue 04.** SHA runner dùng để chuẩn bị và kiểm thử là
`e040aabd81ca7e5e2294c4f723a50a0f8c31f6c2`. SHA này chứa merge
`e037f7323747a1f0c1d0b269209918e4064a6222` của [PR #1](https://github.com/phuongchi938158-glitch/DATN/pull/1).
Runner, policy và schema được tái sử dụng từ SHA này. SHA dùng cho benchmark
sẽ được chốt và kiểm tra lại sau bàn giao. [Giao diện policy và schema báo cáo](06-experiments.md)

## Ma trận và cấu hình

Mỗi hàng là một suite. Một lượt lặp của suite chứa đủ bốn trial, mỗi baseline
chạy một lần với cùng cấu hình của hàng. Các đường dẫn dưới đây dùng để nhận
diện pilot. YAML chính thức, cấu hình hiệu lực sau hiệu chuẩn và số lượt lặp
của cả bốn suite đều **chờ Issue 04**.

| Suite | YAML pilot | Lịch tải pilot | Rate/burst đầu pilot (kbit/s, kbit) | Policy trong mỗi lượt lặp |
|---|---|---|---|---|
| S1 compute | `scenarios/s1_compute.yaml` | 6 × 5 s ở 24 RPS, 75.000 vòng PBKDF2, payload bổ sung 0 byte | 0 / 0 | fixed, compute, network, joint |
| S2 network | `scenarios/s2_network.yaml` | 6 × 5 s ở 24 RPS, 0 vòng PBKDF2, payload 64 KiB | 4000 / 400 | fixed, compute, network, joint |
| S3 combined | `scenarios/s3_combined.yaml` | 6 × 5 s ở 24 RPS, 75.000 vòng PBKDF2, payload 64 KiB | 4000 / 400 | fixed, compute, network, joint |
| S4 dynamic | `scenarios/s4_dynamic.yaml` | 3 / 6 / 3 cửa sổ 5 s ở 6 / 24 / 6 RPS, 75.000 vòng PBKDF2, payload bổ sung 0 byte | 0 / 0 | fixed, compute, network, joint |

- Pilot dùng SLO latency 500 ms, 1 replica đầu, rate nới tối đa 20.000 kbit/s và
  cooldown 5 s. Manifest MEC hiện đặt limit 500m CPU và 128Mi memory mỗi
  container. Xác nhận limit hiệu lực trên Deployment và Pod Ready của lab sau
  bàn giao vì runner đọc limit từ Pod và chỉ cấu hình số replica cùng rate/burst.
- Khoá theo suite lịch pha, RPS, workload, kích thước payload, SLO, ngưỡng tỷ lệ
  vi phạm, replica đầu, rate/burst đầu, rate nới, limit CPU/memory, cửa sổ,
  cooldown, timeout, drain, in-flight và ngưỡng scheduler late. Lưu cấu hình
  hiệu lực trong `suite.json`, thông số trial trong `trial.json.parameters` và
  manifest/readback tài nguyên trong hồ sơ lần chạy. Trial runner lấy ngưỡng
  tỷ lệ vi phạm từ `--allowed-violation-ratio`. Defaults dùng
  `sla.sustained_windows=2` và `control.max_replicas=3`. Khoá và ghi cả hai.
- Chốt trước khi lấy số liệu chính thức số lượt lặp chung cho bốn policy
  của từng profile. Dùng số trial hợp lệ, độ phân tán pilot của tỷ lệ vi phạm
  và goodput, cùng thời lượng thực tế gồm cấu hình, cooldown, tải, drain và
  restore. Ghi mục tiêu độ chính xác, cách tính số lượt và ngân sách thời gian.
  Nếu pilot ít lượt để ước lượng phương sai, ghi rõ độ bất định trước khi chọn
  số lượt. Thời lượng 30/30/30/60 s ở bảng chỉ tính lịch phát tải.

## CLI và tái hiện thứ tự

`--policy all` lấy thứ tự gốc `fixed, compute, network, joint`. Mỗi lượt lặp
xáo một bản sao mới của danh sách bằng cùng bộ sinh `random.Random(seed)` của
suite. `--repeats N` nhận số nguyên 1–120, tạo tối đa `4 × N` trial và dừng
ở trial đầu tiên có `status` khác `complete`. Mỗi lần gọi CLI bắt đầu lại
chuỗi seed. Ghi seed tường minh, SHA và phiên bản Python. Dùng
`suite.json.policy_order` làm danh sách đã lên lịch và `summary.csv` để xem
các trial đã ghi kết quả. `001-joint` là thư mục của `joint` ở lượt lặp 1.

Từ thư mục `mec-sdn-research`, lệnh sau xem trước hai lượt đầu với seed 6 mà
không gọi lab. Thay seed và số lượt bằng giá trị đã chốt để tái hiện lịch.

```bash
PYTHONPATH=src python3 - 6 2 <<'PY'
import random
import sys
from mec_orchestrator.controller import POLICIES

seed, repeats = map(int, sys.argv[1:])
generator = random.Random(seed)
for repetition in range(1, repeats + 1):
    policies = list(POLICIES)
    generator.shuffle(policies)
    print(repetition, *policies)
PY
```

Seed 6 cho lượt 1 `joint network compute fixed` và lượt 2
`compute network joint fixed`. Đã đối chiếu qua `run_suite` với trial giả
lập, đủ tám hàng ở lượt thành công. Khi giả lập restore lỗi ở trial thứ
hai, CLI trả mã 1 và chỉ ghi hai hàng.

## Checklist lúc bàn giao và lúc chạy

**Trước mỗi suite**

1. Nhận đủ hồ sơ Issue 04 ở cuối runbook và kiểm tra lab đã về snapshot
   nền. Xác nhận không có suite hoặc thao tác điều khiển lab khác đang chạy.
2. Chốt và lưu SHA benchmark, YAML của cả bốn profile, ngưỡng vi phạm, seed,
   số lượt lặp, quy tắc loại trial và phiên bản Python. Chạy lại test offline
   và `validate-config` trên mục tiêu chính thức. Lưu SHA, hash YAML, cấu hình
   liên quan và phiên bản/image ID thực tế của worker, MEC và lab. Ghi lại mọi
   cấu hình lab hiệu lực bên ngoài Git.
3. Dùng kubeconfig riêng và công cụ lab theo [hướng dẫn runner](06-experiments.md).
   Lưu snapshot MEC/OVS trước suite qua `python3 -m mec_orchestrator.cli inspect`.
   Kiểm tra Deployment ổn định, replica Ready và endpoint Ready khớp snapshot
   nền, và ghi limit từ Deployment lẫn Pod. Dùng
   `python3 -m infrastructure.ovs.n6 inspect --edge kind` để ghi đường N6 và
   đối chiếu rate/burst với trạng thái bàn giao. Lưu readback `tc` ingress nếu
   cần xác nhận policer thực tế trên cổng response.
4. Sau bàn giao, chạy `python3 -m mec_orchestrator.experiments.cli smoke --output <thư-mục-mới>`
   để xác nhận UE đi qua PDU TUN, gọi MEC thành công, có mẫu telemetry và
   snapshot trước/sau khớp. Kiểm tra `status=complete` và `before == after`
   trong `001-fixed/trial.json` của smoke. Chỉ thực hiện suite khi tiền kiểm đạt.

**Lệnh dành cho lần chạy chính thức sau bàn giao**

Chạy một lần với từng bộ tham số đã chốt cho S1, S2, S3 và S4. Gán
`OFFICIAL_PROFILE`, `SLA_VIOLATION_TARGET`, `BENCHMARK_REPEATS` và
`BENCHMARK_SEED` theo hồ sơ. `BENCHMARK_RECORD` là thư mục hồ sơ mới cho
một suite, với thư mục cha đã tồn tại. Dùng Bash từ `mec-sdn-research`.

```bash
set -euo pipefail
: "${KUBECONFIG:?Cần kubeconfig riêng của lab}"
: "${OFFICIAL_PROFILE:?Cần YAML đã bàn giao}"
: "${SLA_VIOLATION_TARGET:?Cần chốt ngưỡng vi phạm}"
: "${BENCHMARK_REPEATS:?Cần chốt số lượt từ pilot}"
: "${BENCHMARK_SEED:?Cần chốt seed}"
: "${BENCHMARK_RECORD:?Cần thư mục hồ sơ mới}"
export KUBECONFIG PATH="$PWD/third_party/bin:$PATH" PYTHONPATH="$PWD/src"

mkdir -- "$BENCHMARK_RECORD"
git rev-parse HEAD > "$BENCHMARK_RECORD/sha.txt"
python3 --version > "$BENCHMARK_RECORD/python.txt"
sha256sum -- "$OFFICIAL_PROFILE" config/defaults.yaml config/topology.yaml config/versions.yaml \
  > "$BENCHMARK_RECORD/config.sha256"
cp -- "$OFFICIAL_PROFILE" "$BENCHMARK_RECORD/profile.yaml"
python3 -m mec_orchestrator.experiments.cli validate-config "$OFFICIAL_PROFILE"
python3 -m mec_orchestrator.cli inspect > "$BENCHMARK_RECORD/before.json"

benchmark_status=0
python3 -m mec_orchestrator.experiments.cli run \
  --scenario "$OFFICIAL_PROFILE" --policy all \
  --allowed-violation-ratio "$SLA_VIOLATION_TARGET" \
  --repeats "$BENCHMARK_REPEATS" --seed "$BENCHMARK_SEED" \
  --output "$BENCHMARK_RECORD/suite" --execute \
  2>&1 | tee "$BENCHMARK_RECORD/run.log" || benchmark_status=$?
printf '%s\n' "$benchmark_status" > "$BENCHMARK_RECORD/exit-status.txt"
python3 -m mec_orchestrator.cli inspect > "$BENCHMARK_RECORD/after.json" \
  2> "$BENCHMARK_RECORD/after.stderr"
diff -u "$BENCHMARK_RECORD/before.json" "$BENCHMARK_RECORD/after.json"
test "$benchmark_status" -eq 0
```

**Sau mỗi trial và suite**

- Runner chụp `before`, cấu hình `initial`, chờ cooldown rồi tiền kiểm UE
  lần nữa trước khi chạy. Sau trial nó chờ drain, khôi phục về `before`,
  xác minh snapshot và chờ cooldown. Đối chiếu `initial` với YAML cho từng
  trial, cùng bằng chứng limits trên các Pod ở trạng thái đầu. `before` là
  snapshot nền nhận từ lab, có thể khác `initial` của profile.
- Đối chiếu từng `trial.json` với `summary.csv` và
  `suite.json.policy_order`. Trial hợp lệ cần `status=complete`,
  `restored=true`, `after_restore == before` và `before` khớp snapshot nền
  đã duyệt. Sau suite xác minh snapshot ngoài runner và kiểm tra UE truy cập
  được MEC trước suite kế tiếp.
- Khi restore lỗi, snapshot lệch hoặc không đọc được trạng thái sau chạy,
  dừng tại điểm đó. Giữ mã thoát, `run.log`, `trial.json.error`,
  `trial.json.restore_error`, cùng kết quả inspect MEC và N6, `tc`, trạng thái
  Pod và đường UE nếu đọc được. Ghi rõ trial cuối cùng và trạng thái lab cho
  người xử lý. Chỉ chạy tiếp khi snapshot nền và đường UE đã được xác nhận.
  Lần chạy lại dùng thư mục mới và ghi liên hệ với lần dừng.

## Quy tắc phân tích và mẫu báo cáo

### Tính hợp lệ

Chốt các quy tắc này trước khi mở kết quả chính thức. Ghi tất cả trial đã có
log theo thứ tự thực thi với cờ hợp lệ và lý do loại. Loại khỏi so sánh chính
trial lỗi, restore thiếu hoặc không khớp, sai cấu hình/snapshot, hoặc thiếu
hay không khớp cửa sổ và số bản ghi chào tải. Giữ cả stdout/stderr và artifact
thô của trial bị loại. Trial có timeout, SLA xấu, không đổi actuator hoặc
không phục hồi vẫn được tính nếu có đủ bằng chứng và qua các kiểm tra trên.
`initial_profile_supported` là chỉ dấu chẩn đoán, ghi kèm bằng chứng pre-action;
với profile dynamic trường này có thể là `null`.

Với telemetry từng phần, báo `telemetry_samples`, `telemetry_errors`, số lỗi
theo nguồn và phần thời gian có bằng chứng. `resource_coverage_seconds` hiện
cộng các khoảng giữa mẫu nằm trọn trong lịch tải, kể cả khi một lần đọc Pod
lỗi. Đối chiếu `telemetry.jsonl` trước khi dùng replica-seconds. Khi cần,
chỉ tính khoảng có mẫu đầu ghi đủ Pod và Ready, ghi coverage đã lọc và cách
lọc. Nếu không xác định được mẫu đủ Pod, ghi `null` cho replica-seconds
tương ứng. Giữ trial trong phân tích SLA nếu dữ liệu UE và restore vẫn hợp lệ.
Quy tắc này xử lý dữ liệu thiếu ở bước đọc báo cáo, với schema runner hiện tại.

### Các cột cần điền cho từng trial

Với từng S1–S4, lập một bảng theo `repetition`, `policy`, thứ tự thực thi
và đường dẫn thư mục `NNN-policy`. Tách các phần bằng cùng khoá trial.

| Phần | Trường báo cáo và cách đọc |
|---|---|
| Chất lượng dịch vụ | `offered`, `violations`, `violation_ratio`, `goodput_rps` từ summary. Goodput là HTTP 200 hợp lệ mỗi giây tải, kể cả HTTP 200 trễ SLO. Tính p95 toàn trial theo nearest rank trên `latency_ms` của HTTP 200 hợp lệ trong `load.jsonl`. Ghi thêm `worst_window_p95_ms` nếu dùng p95 cửa sổ tệ nhất. Đếm lỗi theo `error` ở từng request, gồm `timeout`, `http_status`, `connection`, `invalid_response`, `scheduler_late` và `inflight_limit`. Ghi timeout như một nhóm con của tổng lỗi. |
| Phục hồi | `sla_violation_episodes`, `sla_unrecovered_episodes`, `sla_longest_recovery_seconds` từ summary. Dùng `sla_episodes` trong trial để ghi pha, các index cửa sổ và thời lượng từng đợt. `duration_seconds` đo từ đầu cửa sổ vi phạm tới cuối chuỗi đạt SLA liên tiếp cùng pha. `recovery_seconds` đo từ lần thay đổi đầu tiên đã hội tụ tới cuối chuỗi xác nhận trong pha action, xét cửa sổ bắt đầu sau hoặc đúng mốc hội tụ. Trial `fixed` có thể phục hồi với `actions.json=[]` và `recovery_seconds=null`. |
| Tài nguyên và quyết định | `ready_replica_seconds_sampled` kèm coverage (giây và % lịch tải), số quyết định (`len(actions.json)`), số yêu cầu thay đổi (`actions_attempted`), số thay đổi đã hội tụ (`actions_changed`), lý do `plan.action.reason` và actuator đích. Timeline N6 bắt đầu ở `initial.policing`. Với mỗi đổi rate ghi `started`, rate/burst đích, `observed.policing` và `converged` nếu có, rồi `after_restore.policing`. `converged` là mốc xác nhận snapshot chung của controller. Thời gian giữ rate nới trong lịch tải lấy giao các khoảng đã xác nhận với `[start_cửa_sổ_đầu, end_cửa_sổ_cuối]` nếu log đủ mốc để suy ra. Ghi khoảng bảo thủ và nguồn nếu chỉ suy được cận. Ghi `null` nếu thiếu mốc cần thiết. Bộ đếm drop/byte cung cấp bằng chứng datapath, còn rate thực tế và thời điểm restore cần readback riêng nếu muốn đo chính xác. |
| Tính hợp lệ | `status`, `restored`, kết quả so snapshot, `error`, `restore_error`, số mẫu/lỗi theo nguồn, coverage và cờ loại cùng lý do. Ghi `null` cho chỉ số thiếu bằng chứng và nêu trường nào thiếu. |

Với **mỗi profile và policy**, báo số trial hợp lệ / đã chạy, trung vị,
IQR và min–max của tỷ lệ vi phạm, goodput, p95 và chỉ số tài nguyên có dữ
liệu. Ghi quy ước phân vị trước khi tổng hợp và dùng cùng quy ước. Với
`n < 2`, ghi độ phân tán `null`. Với recovery, kèm số đợt chưa phục hồi,
số đợt hoặc trial có thời lượng đo được và độ phân tán trên các thời lượng
có dữ liệu. Ghi mẫu số cho từng thống kê. Báo mọi trial hợp lệ trong
bảng mô tả. So sánh ghép trong các lượt lặp đủ bốn trial hợp lệ, kèm số lượt
đủ và lý do thiếu. Với S4 trình bày thêm theo pha tải đã định danh để thấy
tác động ở pha cao và khi tải trở lại thấp.

**Nhận xét về joint.** Trong mỗi profile, ghi trial/pha/cửa sổ mà `joint`
yêu cầu actuator còn lại so với `compute` hoặc `network`. So `plan.action`
với `status` và `observed` để xác nhận actuator thực sự đổi. Nếu chỉ một
đích có giá trị, ghi rõ actuator nào và lý do giữ actuator còn lại. Trên
từng lượt lặp hợp lệ, tính chênh lệch vi phạm
`100 × (baseline.violation_ratio − joint.violation_ratio)` theo điểm phần
trăm và chênh lệch goodput `joint.goodput_rps − baseline.goodput_rps` theo
RPS, cho cả `fixed`, `compute` và `network`. Báo dấu, độ lớn và độ phân
tán, liên hệ với mốc actuator, pha tải và chi phí tài nguyên. Với lượt thiếu
bằng chứng, ghi `null` và lý do. Các chênh lệch là kết quả quan sát được ở
profile và cấu hình đã ghi.

### Mẫu điền từ fixture Issue 03

Nguồn là [fixture sla-recovery](../tests/fixtures/sla-recovery) và
[test dựng request từ fixture](../tests/test_experiments.py). Đây là
dữ liệu giả lập cho một trial `fixed`. Test tạo 20 HTTP 200 hợp lệ mỗi
cửa sổ 5 giây với latency 20 ms, hoặc 501 ms cho request vượt SLO 500 ms.
Fixture kiểm tra đường dò `summary.csv` → `001-fixed/trial.json` →
`windows.csv` và `actions.json`.

| Trial | Dịch vụ | Phục hồi | Tài nguyên và quyết định | Tính hợp lệ |
|---|---|---|---|---|
| Fixture / 1 / fixed | 220 offered, 9/220 vi phạm (4,09%), 4 RPS, p95 HTTP 20 ms, p95 cửa sổ tệ nhất 501 ms, 0 lỗi và 0 timeout | 3 đợt, 1 chưa phục hồi. Peak 25 s (index 0→4) và 15 s (5→7), low chưa phục hồi (bắt đầu 8), cool 0 đợt. Dài nhất 25 s, `recovery_seconds=null`. | 0 quyết định, 0 thay đổi, lý do `null`, replica-seconds/coverage/timeline N6/thời gian giữ rate đều `null` | `status=complete` từ test, restore lab thực và telemetry `null`. Dữ liệu minh hoạ ngoài tập benchmark. |

Mẫu có một lượt nên IQR và độ phân tán theo lượt là `null` và không có
chênh lệch `joint` (ba cặp đều `null`). Với số liệu chính thức, lặp cùng
bảng cho từng profile và dùng các lượt ghép như quy tắc ở trên.

## Kiểm chứng offline tại SHA chuẩn bị

Chạy từ `mec-sdn-research`.

- `PYTHONPATH=src:services/mec/src python3 -m unittest discover -s tests -v`
  → **35/35 đạt**, gồm fixture tự phục hồi của `fixed` và kiểm tra log quyết định.
- `PYTHONPATH=src python3 -m mec_orchestrator.experiments.cli validate-config scenarios/*.yaml`
  → **4/4 pilot hợp lệ**, lần lượt 6/6/6/12 cửa sổ và 30/30/30/60 giây tải.
- `PYTHONPATH=src python3 -m mec_orchestrator.experiments.cli run --help` và
  `smoke --help` đã đối chiếu tên cờ. Thứ tự seed và dừng suite đã kiểm tra
  với trial giả lập. Hai khối Bash qua `bash -n`. Đã tính lại các chỉ số
  bảng mẫu từ fixture. Benchmark chính thức và tiền kiểm live chờ bàn giao.

## Đầu vào đang chờ Issue 04

| Cần nhận | Đối chiếu trước benchmark |
|---|---|
| SHA, đường dẫn YAML chính thức và cấu hình hiệu lực cho S1–S4 | Cập nhật ma trận, kiểm tra PR #1 còn trong SHA dùng chạy, chạy lại test và validator. Khoá load/SLO/ngưỡng/replica/rate-burst/giới hạn tài nguyên/cooldown theo từng suite. |
| Bằng chứng bottleneck và lịch pha | Đối chiếu CPU throttling, OVS policing, đường UE và tải pilot theo mục tiêu từng profile. Giữ log pre-action và bằng chứng riêng cho các pha S4. |
| Thời lượng trial thực tế và độ biến thiên qua các lượt pilot | Chốt số lượt lặp cho mỗi suite theo độ chính xác và ngân sách, ghi seed và thời gian dự kiến. |
| Snapshot lab sau restore, limit thực tế, bằng chứng UE và N6 | So với snapshot nền; thực hiện checklist tiền kiểm trước khi phát tải chính thức. |
