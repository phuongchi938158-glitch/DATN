# Issue 05 · Benchmark bốn baseline

Lượt benchmark chính thức đã hoàn tất ngày 09/12/2026. [Kết quả và log](11-issue05-benchmark-results.md)

Bộ profile chạy chuẩn lấy từ [PR #4](https://github.com/phuongchi938158-glitch/DATN/pull/4), commit
`35b3350f69cb266870c4c5a04c5acda59e98dbb3`. Kiểm tra SHA-256 bằng manifest tại commit đó
trước khi phát tải. Checkout benchmark phải chứa đúng nội dung YAML đã bàn giao. [Manifest SHA-256](https://github.com/phuongchi938158-glitch/DATN/blob/35b3350f69cb266870c4c5a04c5acda59e98dbb3/mec-sdn-research/phase6-runtime.issue04-scale.Dx9rhfug/calibrated-sha256.txt)

## Ma trận và cấu hình

Mỗi suite có **5 lượt lặp**, mỗi lượt chạy đủ `fixed`, `compute`, `network`
và `joint` trên cùng YAML. Chốt seed **6** và ngưỡng tỷ lệ vi phạm **0,05**
cho cả bốn suite. Tổng cộng 20 trial mỗi suite, 80 trial theo kế hoạch.

| Suite | YAML | Lịch tải | Rate/burst đầu (kbit/s, kbit) |
|---|---|---|---|
| S1 compute | `scenarios/s1_compute.yaml` | 14 × 5 s ở 12 RPS, 12.000 vòng PBKDF2, payload bổ sung 0 byte | 0 / 0 |
| S2 network | `scenarios/s2_network.yaml` | 6 × 5 s ở 24 RPS, 0 vòng PBKDF2, payload 64 KiB | 4000 / 400 |
| S3 combined | `scenarios/s3_combined.yaml` | 14 × 5 s ở 24 RPS, 75.000 vòng PBKDF2, payload 64 KiB | 4000 / 400 |
| S4 dynamic | `scenarios/s4_dynamic.yaml` | 3 / 14 / 3 cửa sổ 5 s ở 4 / 14 / 4 RPS, 12.000 vòng PBKDF2, payload bổ sung 0 byte | 0 / 0 |

- SLO HTTP 500 ms, 1 replica đầu, rate nới 20.000 kbit/s, cooldown 5 s.
  Manifest MEC đặt limit 500m CPU và 128Mi memory mỗi container. Xác nhận
  limit hiệu lực trên Deployment và Pod Ready trước suite.
- Giữ cùng lịch pha, RPS, workload, payload, SLO, ngưỡng vi phạm, replica,
  rate/burst, limit CPU/memory, cửa sổ, cooldown, timeout, drain, in-flight
  và ngưỡng scheduler late giữa các policy trong từng suite. Runner dùng
  `sla.sustained_windows=2` và `control.max_replicas=3`. Ghi thông số hiệu lực
  trong `suite.json` và `trial.json.parameters`.
- Năm lượt mỗi policy là lịch cố định, chọn theo độ dao động của pilot
  giữa hai seed để mô tả trung vị, IQR và min–max. Pilot có ít lượt nên
  các thống kê sẽ kèm số mẫu hợp lệ. Ngân sách phát tải là 90 phút,
  cộng thời gian tiền kiểm, hội tụ, cooldown, drain và restore.
- Khi diễn giải scale ở S1/S3, đếm các cửa sổ đủ 5 giây bắt đầu từ hoặc sau
  mốc hội tụ trong cùng pha. Cần hai cửa sổ liền nhau để đọc tác động sau
  hội tụ. Những trial thiếu cặp đó vẫn được tính cho SLA nếu lịch chào tải
  và log hợp lệ. Ghi `null` cho phép đo sau hội tụ thiếu bằng chứng.
  [Bằng chứng kiểm tra cửa sổ sau scale](https://github.com/phuongchi938158-glitch/DATN/blob/35b3350f69cb266870c4c5a04c5acda59e98dbb3/mec-sdn-research/phase6-runtime.issue04-scale.Dx9rhfug/scale-summary.json)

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
2. Xác minh và lưu SHA benchmark, hash YAML, ngưỡng vi phạm, seed,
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

Chạy một lần cho mỗi S1–S4. Gán `OFFICIAL_PROFILE` đúng đường dẫn
trong ma trận. `BENCHMARK_RECORD` là thư mục hồ sơ mới cho
một suite, với thư mục cha đã tồn tại. Dùng Bash từ `mec-sdn-research`.

```bash
set -euo pipefail
: "${KUBECONFIG:?Cần kubeconfig riêng của lab}"
: "${OFFICIAL_PROFILE:?Cần YAML đã bàn giao}"
PROFILE_SET_SHA=35b3350f69cb266870c4c5a04c5acda59e98dbb3
SLA_VIOLATION_TARGET=0.05
BENCHMARK_REPEATS=5
BENCHMARK_SEED=6
: "${BENCHMARK_RECORD:?Cần thư mục hồ sơ mới}"
export KUBECONFIG PATH="$PWD/third_party/bin:$PATH" PYTHONPATH="$PWD/src"

git cat-file -e "$PROFILE_SET_SHA^{commit}" || git fetch origin refs/pull/4/head
case "$OFFICIAL_PROFILE" in
  scenarios/s1_compute.yaml|scenarios/s2_network.yaml|scenarios/s3_combined.yaml|scenarios/s4_dynamic.yaml) ;;
  *) printf 'Profile ngoài ma trận Issue 05\n' >&2; exit 1 ;;
esac
git show "$PROFILE_SET_SHA:mec-sdn-research/phase6-runtime.issue04-scale.Dx9rhfug/calibrated-sha256.txt" | sha256sum -c -
mkdir -- "$BENCHMARK_RECORD"
printf '%s\n' "$PROFILE_SET_SHA" > "$BENCHMARK_RECORD/profile-set-sha.txt"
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
thô của trial bị loại. Giữ trial có timeout, SLA xấu, admitted thấp hoặc chưa phục hồi nếu
lịch chào tải, log và restore hợp lệ. Đếm `inflight_limit` trong các vi phạm
trên toàn bộ offered vì request chậm do MEC hoặc N6 quá tải có thể làm đầy các slot in-flight của worker.
Chỉ loại vì bộ phát tải khi có bằng chứng lỗi độc lập, ví dụ worker thoát lỗi
hoặc sai/mất bản ghi lịch phát. Ghi bằng chứng và lý do loại cho từng trial.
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
| Chất lượng dịch vụ | `offered`, `violations`, `violation_ratio`, `goodput_rps` từ summary và `admitted` từ `windows.csv`. Goodput là HTTP 200 hợp lệ mỗi giây tải, kể cả HTTP 200 trễ SLO. Tính p95 toàn trial theo nearest rank trên `latency_ms` của HTTP 200 hợp lệ trong `load.jsonl`. Ghi thêm `worst_window_p95_ms` nếu dùng p95 cửa sổ tệ nhất. Đếm lỗi theo `error` ở từng request, gồm `timeout`, `http_status`, `connection`, `invalid_response`, `scheduler_late` và `inflight_limit`. Ghi timeout như một nhóm con của tổng lỗi. |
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

## Kiểm chứng offline với bộ profile đã chốt

Chạy từ `mec-sdn-research`.

- `PYTHONPATH=src:services/mec/src python3 -m unittest discover -s tests -v`
  → **35/35 đạt**, gồm fixture tự phục hồi của `fixed` và kiểm tra log quyết định.
- `PYTHONPATH=src python3 -m mec_orchestrator.experiments.cli validate-config scenarios/*.yaml`
  → **4/4 profile hợp lệ**, lần lượt 14/6/14/20 cửa sổ.
- `PYTHONPATH=src python3 -m mec_orchestrator.experiments.cli run --help` và
  `smoke --help` đã đối chiếu tên cờ. Thứ tự seed và dừng suite đã kiểm tra
  với trial giả lập. Hai khối Bash qua `bash -n`. Đã tính lại các chỉ số
  bảng mẫu từ fixture. Tiền kiểm live chạy trước từng suite theo checklist.

## Hồ sơ bàn giao Issue 04

Đọc [báo cáo hiệu chuẩn](https://github.com/phuongchi938158-glitch/DATN/blob/35b3350f69cb266870c4c5a04c5acda59e98dbb3/mec-sdn-research/docs/10-issue04-calibration.md) để đối chiếu
bottleneck, các pha S4, độ dao động, giới hạn tài nguyên và snapshot sau restore.
Bảng ma trận ở trên là cấu hình benchmark đã chốt.
