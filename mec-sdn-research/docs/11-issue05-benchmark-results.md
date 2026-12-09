# Issue 05 · Kết quả benchmark bốn baseline

**Hoàn tất 80/80 trial hợp lệ**, từ 03:22 đến 05:26 ICT ngày 09/12/2026.
Tổng cộng 86.800 request được chào tải, 40 quyết định và 30 thao tác
thay đổi đã hội tụ. Có 41 đợt vi phạm, trong đó 40 đợt chưa phục hồi.
Không ghi nhận lỗi telemetry. Coverage lấy mẫu replica là 93,25–98,04%.
Mỗi trial báo `restored=true` và snapshot sau restore khớp snapshot nền.
Kiểm tra độc lập cuối mỗi suite xác nhận 1 replica và 1 endpoint Ready,
policing 0/0, `tc` không có action police và UE smoke đạt 4/4 HTTP 200.
[Bảng kết quả](../phase6-runtime.issue05.5ODnX5gq/summary-tables.md) ·
[Snapshot cuối](../phase6-runtime.issue05.5ODnX5gq/lab-final.json)

Benchmark dùng runner SHA `346664e5537d2d21fb24fb975a8f7731585253f8`.
Bốn YAML khớp checksum bàn giao tại SHA
`35b3350f69cb266870c4c5a04c5acda59e98dbb3`. Cả bốn suite dùng seed 6,
ngưỡng vi phạm 0,05, SLO HTTP 500 ms và 5 lượt lặp đủ bốn policy.
Giới hạn MEC xác nhận từ lab là 500m CPU và 128Mi memory mỗi Pod.
CLI chạy tuần tự trên testbed và dùng cùng cấu hình hiệu lực trong mỗi
suite. [Runbook và ma trận](10-issue05-baseline-benchmark.md) ·
[Bàn giao S1–S4](10-issue04-calibration.md)

## Phương pháp đọc

- P95 toàn trial dùng nearest rank trên các response HTTP 200 hợp lệ.
  Goodput là số response đó mỗi giây phát tải. Vi phạm SLA gồm request
  lỗi, request bị từ chối ở phía phát tải và HTTP 200 trễ SLO. Tỷ lệ dùng
  toàn bộ offered làm mẫu số. `errors_total` đếm record có `error`,
  trong đó `errors_timeout` là một nhóm con.
- `sla-episodes.csv` ghi thời gian từ đầu đợt vi phạm đến cuối chuỗi
  xác nhận SLA. `recovery_seconds` trong `trials.csv` ghi thời gian
  từ lần thay đổi đầu tiên hội tụ đến xác nhận trong cùng pha. Ô CSV
  trống biểu thị `null`. Đợt chưa phục hồi vẫn nằm trong mẫu số đếm đợt.
- Thống kê trung vị, min–max và IQR dùng các giá trị có bằng chứng.
  Phân vị Q1/Q3 nội suy tuyến tính bao gồm hai biên. Mỗi thống kê có
  `n`. Với `n<2`, IQR để trống. Chênh lệch ghép tính giữa `joint` và
  từng baseline trong cùng lượt lặp đủ bốn trial hợp lệ. Cải thiện SLA
  tính theo điểm phần trăm, với dấu dương biểu thị tỷ lệ vi phạm của
  `joint` thấp hơn. Dấu dương goodput biểu thị `joint` xử lý thêm
  HTTP 200 mỗi giây.
- Replica-seconds dùng số replica Ready ở đầu các khoảng có telemetry
  Pod và không ghi lỗi đọc Pod, với coverage tính trên tổng thời gian
  phát tải. Giữ giới hạn của phép lấy mẫu khi so replica-seconds.
  Mốc `converged` của controller xác nhận trạng thái chung. Thời gian
  giữ rate nới trong bảng là cận dưới từ hội tụ đến cuối tải khi
  snapshot và action cho phép suy ra. Rate thực tế có thể bắt đầu đổi
  sớm hơn. Restore diễn ra sau khi worker kết thúc và được xác nhận
  bằng snapshot cuối. Các cửa sổ đủ sau hội tụ cùng pha được đếm tới
  action kế tiếp. Chỉ tính chỉ số sau hội tụ khi có ít nhất hai cửa sổ
  liền nhau.

## Nhận xét theo profile

**S1 compute.** Cả 20 trial hợp lệ. Tỷ lệ throttle ban đầu nằm trong
khoảng 0–0,15%, thấp hơn dấu hiệu 5% của runner ở mọi trial. Cả bốn
policy đều có trung vị 0% vi phạm và 12 HTTP 200/s. `001-network`
có một đợt ngắn và tự phục hồi sau 15 s ở cửa sổ 8. Không có action
hội tụ trong S1. Kết quả chính thức phản ánh cùng một replica và tải
đã bàn giao, với ít áp lực CPU hơn quan sát trong pilot. Chênh lệch
đơn lẻ giữa `joint` và `network` xuất hiện khi cả hai không đổi actuator.

**S2 network.** Trong 5/5 lượt, `joint` đổi 1→2 replica và
4000→20000 kbit/s ở cửa sổ steady 1. So với `compute`, actuator thêm
là nới rate, đi cùng trung vị ghép **+23,47 điểm % cải thiện SLA** và
**+10,67 RPS**. So với `network`, actuator thêm là scale, đi cùng
**+0,28 điểm %** và **+0,20 RPS**. Hai khoảng min–max đều đi qua 0.
Trung vị replica-seconds có mẫu là 42,08 ở `joint` và 28,00 ở
`network`, với coverage gần 94% ở cả hai. Cả bốn policy có 0/5 đợt
được xác nhận phục hồi. Goodput tăng ở các policy nới rate trong khi
HTTP 200 vẫn có p95 toàn trial lớn hơn 500 ms.

**S3 combined.** `joint` đổi cả hai actuator ở cửa sổ steady 1 trong
5/5 lượt, hội tụ khoảng giây 14,85–18,20 và còn 10–11 cửa sổ đầy đủ.
So với `compute`, thêm nới rate đi cùng **+51,25 điểm %** SLA và
**+15,07 RPS** theo trung vị ghép. So với `network`, thêm scale đi
cùng **+5,24 điểm %** SLA và **−0,04 RPS**. Các chênh lệch so với
`network` đổi dấu giữa các lượt. Trung vị replica-seconds có mẫu
tăng từ 68,01 lên 122,05. Tất cả đợt vi phạm vẫn chưa phục hồi khi
hết tải. Tỷ lệ throttle ban đầu trong S3 dao động 0–23,76% với trung
vị khoảng 1,00%, dưới mức CPU đã thấy trong pilot, trong khi cả 20
trial đều có policer drops ở đoạn baseline. Điều này giới hạn mức
quy kết chênh lệch cho bottleneck kết hợp trong lần benchmark này.

**S4 dynamic.** Cả 20 trial đều có 0 vi phạm ở từng pha. Goodput theo
pha là 4 → 14 → 4 RPS, và cả bốn policy đạt 11 RPS trên toàn trial.
CPU throttle baseline đo được là 0 ở tất cả trial. Không có đợt vi phạm
hay action nên hai phép đo thời lượng phục hồi đều `null`. `joint`
có chênh lệch ghép 0 điểm % và 0 RPS so với cả ba baseline. Lịch tải
đã được xác nhận, nhưng điều kiện kích hoạt scale như trong pilot
không tái hiện trong lần benchmark này.

## Kiểm chứng

Từ `mec-sdn-research`, `PYTHONPATH=src:services/mec/src python3 -m unittest discover -s tests -v`
qua 35/35 test. `PYTHONPATH=src python3 -m mec_orchestrator.experiments.cli validate-config scenarios/*.yaml`
xác nhận cả bốn profile hợp lệ. Đối chiếu checksum YAML, đủ 20 block
ghép, image worker nhất quán và tái tạo bảng từ gói raw đều đạt.

## Tệp kết quả và tái tạo

Mỗi dòng có cột `directory` để mở thư mục trial trong gói log. Các mốc
đồng hồ đơn điệu dùng đơn vị giây. `order.log` lưu giờ ICT của từng suite.

- [Từng trial](../phase6-runtime.issue05.5ODnX5gq/tables/trials.csv) ·
  [Từng pha tải](../phase6-runtime.issue05.5ODnX5gq/tables/phases.csv) ·
  [Độ phân tán từng policy](../phase6-runtime.issue05.5ODnX5gq/tables/trial-dispersion.csv) ·
  [Độ phân tán theo pha](../phase6-runtime.issue05.5ODnX5gq/tables/phase-dispersion.csv)
- [Từng đợt SLA](../phase6-runtime.issue05.5ODnX5gq/tables/sla-episodes.csv) ·
  [Độ phân tán thời lượng SLA](../phase6-runtime.issue05.5ODnX5gq/tables/recovery-dispersion.csv) ·
  [Quyết định và timeline N6](../phase6-runtime.issue05.5ODnX5gq/tables/decisions.csv)
- [Chênh lệch từng lượt ghép](../phase6-runtime.issue05.5ODnX5gq/tables/joint-pairs.csv) ·
  [Độ phân tán chênh lệch](../phase6-runtime.issue05.5ODnX5gq/tables/joint-dispersion.csv)
- [Thứ tự chạy](../phase6-runtime.issue05.5ODnX5gq/order.log) ·
  [Test offline](../phase6-runtime.issue05.5ODnX5gq/offline-tests.log) ·
  [Kiểm tra YAML](../phase6-runtime.issue05.5ODnX5gq/validate.log) ·
  [Log gốc](../phase6-runtime.issue05.5ODnX5gq/raw-evidence.tar.gz)

Từ `mec-sdn-research`, chạy các lệnh sau để tính lại bảng offline.

```bash
issue05_evidence="$PWD/phase6-runtime.issue05.5ODnX5gq"
issue05_unpack="$(mktemp -d)"
tar -xzf "$issue05_evidence/raw-evidence.tar.gz" -C "$issue05_unpack"
PYTHONPATH=src python3 "$issue05_evidence/analyze-benchmark.py" \
  "$issue05_unpack" "$issue05_unpack/tables"
diff -ru "$issue05_evidence/tables" "$issue05_unpack/tables"
```
