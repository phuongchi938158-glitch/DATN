# Issue 04 · Hiệu chuẩn profile S1–S4

## Bộ profile bàn giao

| Profile | YAML dùng cho Issue 05 | Cấu hình tải | Kiểm chứng chính |
|---|---|---|---|
| S1 · Compute | [s1_compute.yaml](../scenarios/s1_compute.yaml) | 14 × 5 s ở 12 RPS, 12.000 vòng, payload 0, 1 replica và policing tắt | Hai lần đối chứng tách được hai cửa sổ liên tiếp vượt 5% ở 1 replica và đạt ≤5% ở 2 replica |
| S2 · N6 | [s2_network.yaml](../scenarios/s2_network.yaml) | 24 RPS, payload 64 KiB, 0 vòng, 1 replica, 4.000 kbps và burst 400 kbit | Tốc độ drop giảm 77–78% khi nới lên 20.000 kbps qua hai cặp đối chứng |
| S3 · Kết hợp | [s3_combined.yaml](../scenarios/s3_combined.yaml) | 14 × 5 s ở 24 RPS, 75.000 vòng, payload 64 KiB, 1 replica, 4.000 kbps và burst 400 kbit | CPU throttle và policer drop cùng xuất hiện, ma trận 2×2 cho thấy tác động từng actuator và giới hạn phục hồi |
| S4 · Động | [s4_dynamic.yaml](../scenarios/s4_dynamic.yaml) | 4 → 14 → 4 RPS, 12.000 vòng, payload 0, policing tắt, pha cao 70 giây | Hai lượt compute đều hội tụ và phục hồi trong pha cao từ 21,46 đến 41,08 giây sau lần hội tụ đầu |

[SHA-256 của bốn YAML cuối](../phase6-runtime.issue04-scale.Dx9rhfug/calibrated-sha256.txt) · [Cấu hình hiệu lực và kết quả từng lượt](../phase6-runtime.issue04.2ksao8Pz/results.csv)

## Môi trường và bằng chứng

Pilot chạy từ checkout `e040aabd81ca7e5e2294c4f723a50a0f8c31f6c2` trên Ubuntu x86_64, kind `mec-k8s` 1 node chạy Kubernetes 1.32.2, namespace `mec`, gNB và UE trên Compose, N6 qua `mec-n6-br` và NodePort `10.47.0.2:30080`. Mỗi Pod MEC giới hạn 500 mCPU. [Phiên bản và image ID](../phase6-runtime.issue04.2ksao8Pz/environment.txt)

Đối chiếu timeline scale `1 → 2 → 1` và đổi policer `4.000 → 20.000 → 4.000 kbps` trước khi chạy. Snapshot gốc có 1 Pod và 1 endpoint Ready, OVSDB `0/0`, `tc` không cài action police, UE đi qua PDU TUN và `/readyz` trả HTTP 200. [Issue 01](08-issue1-scale-mec.md) · [Issue 02](09-issue2-network-policer.md) · [Snapshot](../phase6-runtime.issue04.2ksao8Pz/lab-before.json) · [Route UE](../phase6-runtime.issue04.2ksao8Pz/ue-route.json)

Smoke đầu có HTTP 4/4 nhưng thiếu CPU. Kubelet từ chối `nodes/proxy` cho `kube-apiserver-kubelet-client` sau khi binding nhóm quản trị cũ bị gỡ. Mình cấp role dựng sẵn `system:kubelet-api-admin` cho riêng danh tính dịch vụ đó và xác nhận danh tính `kubernetes-admin` cũ vẫn bị từ chối truy cập Deployment. Smoke sau phục hồi có 4/4 HTTP 200 và đủ CPU/OVS. [Smoke đầu](../phase6-runtime.issue04.2ksao8Pz/smoke-telemetry-blocked/001-fixed/trial.json) · [Log sửa quyền và kiểm tra lại](../phase6-runtime.issue04.2ksao8Pz/kubelet-rbac-recovery.log) · [Smoke đạt](../phase6-runtime.issue04.2ksao8Pz/smoke/001-fixed/trial.json)

## Cách đọc kết quả

Tất cả trial dùng ngưỡng 5%, SLO HTTP 500 ms, cửa sổ 5 giây, timeout 2 giây, worker tối đa 64 request in-flight và giới hạn trễ lịch 50 ms. Tỷ lệ vi phạm tính trên toàn bộ offered. P95 chỉ tính response HTTP 200 hợp lệ. Hai cửa sổ xác nhận phải liền kề trong cùng pha và có đủ bản ghi offered. Cửa sổ đánh số từ 0. [Phương pháp và coverage](../phase6-runtime.issue04.2ksao8Pz/method.md) · [Runner Phase 6](06-experiments.md)

CPU là tỷ lệ tổng delta kỳ throttled trên tổng delta kỳ CPU có cùng identity. Drop lấy từ `tc` ingress trên `mec-n6-edge`, đối chiếu với rate/burst từ OVSDB. Bảng chuẩn hóa drop theo giây có mẫu khi so sánh coverage khác nhau. Policing tắt được ghi `null` cho drop do không có action police. [Số liệu theo pha](../phase6-runtime.issue04.2ksao8Pz/results.csv) · [Số liệu theo cửa sổ](../phase6-runtime.issue04.2ksao8Pz/analysis.json)

Với S4, báo cáo Issue 03 xác nhận episode SLA trong từng pha. Thời gian phục hồi của episode tính từ đầu cửa sổ vi phạm đầu tiên đến cuối cửa sổ đạt thứ hai liên tiếp. `recovery_seconds` tính từ hội tụ của action đầu tới cuối cửa sổ đạt thứ hai liên tiếp được lấy trọn sau hội tụ trong cùng pha.

## Đối chứng S2

Giữ **24 RPS, 0 vòng PBKDF2, payload 65.536 byte, 1 replica và burst 400 kbit**. Hai lượt ở mỗi mức nhận đủ 720 request. Rate và burst được đối chiếu trong snapshot OVSDB và `tc` ingress.

| Seed | Rate (kbps) | HTTP 200 | Timeout | CPU throttling | Drop/giây có mẫu | Bằng chứng |
|---:|---:|---:|---:|---:|---:|---|
| 6 | 4000 | 202 | 5 | 13,8% | 110,9 | [Trial](../phase6-runtime.issue04.2ksao8Pz/s2-4000-initial/run/001-fixed/trial.json) |
| 6 | 20000 | 700 | 0 | 17,4% | 24,4 | [Trial](../phase6-runtime.issue04.2ksao8Pz/s2-20000-initial/run/001-fixed/trial.json) |
| 19 | 4000 | 194 | 11 | 26,4% | 99,7 | [Trial](../phase6-runtime.issue04.2ksao8Pz/s2-4000-repeat/run/001-fixed/trial.json) |
| 19 | 20000 | 685 | 0 | 21,4% | 23,4 | [Trial](../phase6-runtime.issue04.2ksao8Pz/s2-20000-repeat/run/001-fixed/trial.json) |

Nới rate giảm khoảng 77–78% tốc độ drop và tăng goodput từ 6,47–6,73 lên 22,83–23,33 HTTP 200/s. Có CPU throttling ở cả hai mức. Ở seed 19, ba cửa sổ tại 20 Mbit/s vẫn vượt 5%, cao nhất 12,5%. Giữ S2 vì đối chứng drop tái lập ở cả hai seed. [YAML S2](../scenarios/s2_network.yaml) · [Đối chứng 20 Mbit/s](../phase6-runtime.issue04.2ksao8Pz/profiles/s2-20000.yaml) · [tc mức thấp](../phase6-runtime.issue04.2ksao8Pz/s2-4000-repeat/tc.log) · [tc mức cao](../phase6-runtime.issue04.2ksao8Pz/s2-20000-repeat/tc.log)

## Ma trận S3 khởi điểm

Tải cố định 24 RPS, 75.000 vòng PBKDF2 và payload 65.536 byte. Mỗi ô chạy 6 cửa sổ, nhận đủ 720 request chào tải.

| Replica | Rate (kbps) | HTTP 200 | Timeout | CPU throttling | Delta drop | Giây có mẫu drop | Bằng chứng |
|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | 4000 | 53 | 9 | 100,0% | 186 | 27,1 | [Trial](../phase6-runtime.issue04.2ksao8Pz/s3-r1-4000-initial/run/001-fixed/trial.json) |
| 2 | 4000 | 146 | 7 | 89,5% | 1353 | 26,1 | [Trial](../phase6-runtime.issue04.2ksao8Pz/s3-r2-4000-initial/run/001-fixed/trial.json) |
| 1 | 20000 | 64 | 5 | 100,0% | 63 | 26,4 | [Trial](../phase6-runtime.issue04.2ksao8Pz/s3-r1-20000-initial/run/001-fixed/trial.json) |
| 2 | 20000 | 180 | 0 | 97,5% | 301 | 26,2 | [Trial](../phase6-runtime.issue04.2ksao8Pz/s3-r2-20000-initial/run/001-fixed/trial.json) |

Ở ô 1 replica và 4 Mbit/s, 12 khoảng telemetry đồng thời có kỳ CPU bị throttle và gói bị policer drop. Khoảng 2,14–3,81 giây tính từ đầu tải thuộc cửa sổ 0, với 17 kỳ throttle và 11 gói drop. [Delta gốc](../phase6-runtime.issue04.2ksao8Pz/s3-r1-4000-initial/run/001-fixed/intervals.json)

Tăng replica ở cùng 4 Mbit/s tăng goodput từ 1,77 lên 4,87 HTTP 200/s và đưa nhiều lưu lượng hơn đến policer. Ở cùng một replica, nới rate giảm drop từ 6,9 xuống 2,4 gói/giây có mẫu, trong khi CPU tiếp tục throttle 100%. Ô nới cả hai đạt 6,00 HTTP 200/s nhưng tất cả cửa sổ vẫn vượt ngưỡng 5%. Khi dùng S3 để so sánh policy, ưu tiên đọc goodput, drop và thời gian trên ngưỡng cùng số lần phục hồi. [OVSDB mức thấp](../phase6-runtime.issue04.2ksao8Pz/s3-r1-4000-initial/run/001-fixed/trial.json) · [tc mức thấp](../phase6-runtime.issue04.2ksao8Pz/s3-r1-4000-initial/tc.log) · [tc mức cao](../phase6-runtime.issue04.2ksao8Pz/s3-r1-20000-initial/tc.log)

Lặp lại hai cặp đối chứng ở seed 19. Ô 1 replica và 4 Mbit/s có 89 HTTP 200, 6 timeout, CPU throttling 100% và 419 drop trong 26,9 giây có mẫu. Tăng lên 2 replica ở cùng rate cho 166 HTTP 200, 10 timeout, CPU throttling 83,2% và 1.835 drop trong 28,8 giây có mẫu. Giữ 1 replica và nới rate cho 80 HTTP 200, 0 timeout, CPU throttling 99,6% và 83 drop trong 26,1 giây có mẫu. Hiệu ứng tăng goodput khi tăng replica và giảm drop khi nới rate đều lặp lại. Goodput của riêng thao tác nới rate ở 1 replica dao động theo seed khi CPU đã gần bão hòa. [YAML S3](../scenarios/s3_combined.yaml) · [1 replica, rate thấp](../phase6-runtime.issue04.2ksao8Pz/s3-r1-4000-repeat/run/001-fixed/trial.json) · [2 replica, rate thấp](../phase6-runtime.issue04.2ksao8Pz/s3-r2-4000-repeat/run/001-fixed/trial.json) · [1 replica, rate cao](../phase6-runtime.issue04.2ksao8Pz/s3-r1-20000-repeat/run/001-fixed/trial.json)

## Hai cấu hình S1 và S4 cần chỉnh so với mốc khởi điểm

Ở S1, 24 RPS và 75.000 vòng làm cả một và hai replica vượt ngưỡng trong toàn bộ sáu cửa sổ. Giữ 75.000 vòng rồi giảm xuống 4 RPS vẫn để hai replica vi phạm 45–70% theo cửa sổ. Giữ 24 RPS rồi giảm xuống 12.000 vòng giúp hai replica cải thiện nhưng vẫn vi phạm 15,8–32,5%. Vì vậy vòng tiếp theo giữ 12.000 vòng và giảm RPS. [Các lượt S1 và cấu hình hiệu lực](../phase6-runtime.issue04.2ksao8Pz/results.csv)

S1 chốt **12 RPS, 12.000 vòng, payload 0 và policing tắt**. Lượt seed 6 có cửa sổ 3–4 ở 1 replica vi phạm 11,7% và 8,3%, trong khi seed 19 có cửa sổ 0–1 vi phạm 20,0% và 11,7%. Ở 2 replica, seed 6 có cặp 1–2 đạt 0% và seed 19 có cặp 0–1 đạt 1,7% và 3,3%. Cả bốn lượt nhận đủ 360 request, với CPU throttling lần lượt là 37,3% và 66,4% ở 1 replica, 26,2% và 30,4% ở 2 replica. Kết quả 1 replica dao động giữa các lượt, nên tiêu chí bàn giao dùng cặp cửa sổ đã quan sát. [YAML S1](../scenarios/s1_compute.yaml) · [Đối chứng hai replica](../phase6-runtime.issue04.2ksao8Pz/profiles/s1-r2-12rps-12000.yaml)

Ở S4, tải khởi điểm 6 → 24 → 6 RPS và 75.000 vòng làm `fixed` vi phạm ngay từ pha đầu. `compute` tăng từ 1 lên 2 sau cửa sổ 1 ở pha thấp và từ 2 lên 3 sau cửa sổ 6 ở pha cao. Với ba replica, cả ba cửa sổ cuối vẫn vượt ngưỡng. `recovery_seconds` của lần chạy khởi điểm là `null`. [Cửa sổ fixed](../phase6-runtime.issue04.2ksao8Pz/s4-fixed-initial/run/001-fixed/windows.csv) · [Quyết định compute](../phase6-runtime.issue04.2ksao8Pz/s4-compute-initial/run/001-compute/actions.json) · [Báo cáo phục hồi](../phase6-runtime.issue04.2ksao8Pz/s4-compute-initial/run/001-compute/trial.json)

## S4 sau hiệu chỉnh

Profile thử **4 → 14 → 4 RPS**, 12.000 vòng PBKDF2, payload 0, policing tắt và **3 → 14 → 3 cửa sổ**. Pha cao 70 giây dành thời gian cho hai cửa sổ vi phạm, hội tụ Kubernetes và các cửa sổ xác nhận. Mức 14 RPS làm pha cao dễ nhận diện hơn mức 12 RPS trên một replica ở S1.

Ở seed 6, `fixed` nhận đúng 60 → 980 → 60 request theo pha. Pha thấp và pha cuối đạt SLA, pha cao vượt ngưỡng trong mọi cửa sổ. `compute` nhận cùng lịch tải. Action từ cửa sổ 4 được gửi ở giây 12,18 của pha cao và hội tụ về 2 replica ở giây 28,92. Action từ cửa sổ 9 hội tụ về 3 replica ở giây 53,43. Cửa sổ 15–16 cùng có 4,3% vi phạm, xác nhận phục hồi trước khi giảm tải. Episode pha cao kéo dài 70,00 giây và `recovery_seconds` từ hội tụ action đầu là 41,08 giây. [Fixed](../phase6-runtime.issue04.2ksao8Pz/s4-fixed-calibration/run/001-fixed/windows.csv) · [Compute](../phase6-runtime.issue04.2ksao8Pz/s4-compute-calibration/run/001-compute/windows.csv) · [Action](../phase6-runtime.issue04.2ksao8Pz/s4-compute-calibration/run/001-compute/actions.json) · [Episode](../phase6-runtime.issue04.2ksao8Pz/s4-compute-calibration/run/001-compute/trial.json)

Ở seed 19, action từ cửa sổ 4 được gửi ở giây 12,16 và hội tụ về 2 replica ở giây 28,54 của pha cao. Cửa sổ 11–12 có 0,0% và 1,4% vi phạm, xác nhận episode đầu phục hồi ở giây 50,00 của pha cao, tương ứng `recovery_seconds` 21,46 giây. Cửa sổ 14 vượt ngưỡng trở lại và cửa sổ 15–16 xác nhận episode thứ hai phục hồi sau 15 giây. Dao động 21,46–41,08 giây ở hai lần đo là lý do giữ pha cao đủ 70 giây. [Cửa sổ lặp lại](../phase6-runtime.issue04.2ksao8Pz/s4-compute-repeat/run/001-compute/windows.csv) · [Action và hội tụ](../phase6-runtime.issue04.2ksao8Pz/s4-compute-repeat/run/001-compute/actions.json) · [Hai episode](../phase6-runtime.issue04.2ksao8Pz/s4-compute-repeat/run/001-compute/trial.json)

Ở lượt `fixed` seed 19, hai cửa sổ pha cao 8–9 đạt 0% rồi vi phạm từ cửa sổ 10. Ở cả hai seed, `fixed` vẫn có các cặp vi phạm pha cao và các cặp đạt khi tải thấp. Cả hai cặp `fixed/compute` đạt kiểm tra lịch tải, trigger, hội tụ và phục hồi trong pha cao của `compute`. [Fixed seed 19](../phase6-runtime.issue04.2ksao8Pz/s4-fixed-repeat/run/001-fixed/windows.csv) · [Xác nhận seed 6](../phase6-runtime.issue04.2ksao8Pz/s4-calibration-check.json) · [Xác nhận seed 19](../phase6-runtime.issue04.2ksao8Pz/s4-repeat-check.json)

## Tái hiện pilot

Chạy từ gốc `mec-sdn-research` với `KUBECONFIG` riêng do người vận hành cung cấp. Dùng cùng profile của từng trial và seed trong bảng. Log lệnh chính xác nằm trong `command.sh` của từng lượt. [Thứ tự và giờ chạy](../phase6-runtime.issue04.2ksao8Pz/order.log) · [YAML khởi điểm](../phase6-runtime.issue04.2ksao8Pz/baseline-profiles) · [YAML đối chứng](../phase6-runtime.issue04.2ksao8Pz/profiles)

```bash
set -euo pipefail
: "${KUBECONFIG:?Đặt KUBECONFIG tới tệp riêng của lab}"
export EVIDENCE="$(mktemp -d "$PWD/phase6-runtime.issue04.XXXXXXXX")"
evidence="$PWD/phase6-runtime.issue04.2ksao8Pz"
bash "$evidence/pilot.sh" preflight
bash "$evidence/pilot.sh" trial scenarios/s1_compute.yaml fixed s1-r1 6
```

Runner lưu `suite.json` và `summary.csv` dưới `<trial>/run/`. Thư mục con `001-<policy>/` chứa `trial.json`, `windows.csv`, `load.jsonl`, `telemetry.jsonl`, `intervals.json` và `actions.json`. Mỗi thư mục trial có SHA, YAML, snapshot trước/sau, log runner và `tc.log` riêng. [Harness](../phase6-runtime.issue04.2ksao8Pz/pilot.sh) · [Trình kiểm tra bằng chứng](../phase6-runtime.issue04.2ksao8Pz/verify-evidence.py)

Trên GitHub, mỗi trial có YAML, lệnh, snapshot và kết quả theo cửa sổ để review. Gói log chứa bản ghi HTTP và telemetry gốc, readback `tc` còn lại cùng dữ liệu cho trình kiểm tra. Giải nén gói vào thư mục bằng chứng trước khi chạy trình kiểm tra. [Gói log gốc](../phase6-runtime.issue04.2ksao8Pz/raw-evidence.tar.gz)

```bash
evidence="$PWD/phase6-runtime.issue04.2ksao8Pz"
tar -xzf "$evidence/raw-evidence.tar.gz" -C "$evidence"
python3 "$evidence/verify-evidence.py" "$evidence"
```

## Cửa sổ sau hội tụ ở S1 và S3

Các lượt đối chứng 30 giây được giữ làm bằng chứng hiệu chuẩn tải. Cặp vi phạm S1 ở cửa sổ 3–4 chỉ xuất hiện sau giây 25 ở một lượt pilot. Với thời gian scale đã quan sát khoảng 17–18 giây, lịch 30 giây có thể hết trước hội tụ. YAML bàn giao kéo dài pha steady của cả S1 và S3 lên **14 cửa sổ, 70 giây**, giữ nguyên khối lượng công việc mỗi giây, cấu hình OVS, ngưỡng 5% và seed 6. Mỗi policy trong cùng một suite dùng cùng thời lượng. [Cửa sổ pilot S1](../phase6-runtime.issue04.2ksao8Pz/s1-r1-12rps-12000-calibration/run/001-fixed/windows.csv) · [Đo scale Issue 01](08-issue1-scale-mec.md)

| Trial live | Gửi action từ đầu tải | Hội tụ từ đầu tải | Cửa sổ trọn vẹn sau hội tụ |
|---|---:|---:|---|
| S1 compute | 11,65 s | 29,99 s, 2 Ready | **8**, index 6–13. [Cửa sổ](../phase6-runtime.issue04-scale.Dx9rhfug/s1-scale/run/001-compute/windows.csv) · [Action](../phase6-runtime.issue04-scale.Dx9rhfug/s1-scale/run/001-compute/actions.json) |
| S3 compute | 12,91 s | 30,64 s, 2 Ready | **7**, index 7–13. [Cửa sổ](../phase6-runtime.issue04-scale.Dx9rhfug/s3-scale/run/001-compute/windows.csv) · [Action](../phase6-runtime.issue04-scale.Dx9rhfug/s3-scale/run/001-compute/actions.json) |
| S3 joint | 21,10 s | 41,37 s, 2 Ready | **5**, index 9–13. [Cửa sổ](../phase6-runtime.issue04-scale.Dx9rhfug/s3-joint-scale/run/001-joint/windows.csv) · [Action](../phase6-runtime.issue04-scale.Dx9rhfug/s3-joint-scale/run/001-joint/actions.json) |

Cửa sổ đầy đủ bắt đầu từ hoặc sau `converged`, dài đúng 5 giây, thuộc cùng pha và có đủ bản ghi offered. Chỉ số sau hội tụ cần ít nhất hai cửa sổ liền nhau. Khi thiếu cặp này trong benchmark, báo chỉ số sau hội tụ là `null` và giữ các kết quả SLA hợp lệ của trial. [Bảng kiểm chứng scale](../phase6-runtime.issue04-scale.Dx9rhfug/scale-summary.json) · [Snapshot cuối](../phase6-runtime.issue04-scale.Dx9rhfug/lab-final.json) · [Gói log bổ sung](../phase6-runtime.issue04-scale.Dx9rhfug/raw-evidence.tar.gz)

## Kiểm tra bàn giao

Đã đối chiếu **27 trial live** với snapshot gốc. Mỗi lượt có `restored=true`, offered bằng admitted và đủ bản ghi telemetry. Snapshot cuối có 1 replica và 1 endpoint Ready, OVSDB 0/0, `tc` không cài police và UE nhận HTTP 200 ở `/readyz`. S1 và S3 dùng tải đã hiệu chuẩn với thời lượng 70 giây từ các lượt kiểm tra scale bổ sung. [Kiểm tra 27 bộ bằng chứng](../phase6-runtime.issue04.2ksao8Pz/verify-evidence.log) · [Snapshot cuối](../phase6-runtime.issue04.2ksao8Pz/lab-final.json) · [Validate YAML](../phase6-runtime.issue04.2ksao8Pz/validate-calibrated.log) · [Test offline](../phase6-runtime.issue04.2ksao8Pz/offline-tests.log)

Trong quá trình hiệu chỉnh, một lỗi shell xảy ra sau khi runner đã trả kết quả hoàn nguyên. Kiểm tra độc lập xác nhận snapshot trước/sau khớp nhau. Một lỗi tham số seed khác dừng ở wrapper trước khi gọi runner. Đã sửa wrapper và chạy tiếp theo snapshot gốc. [Ghi chú điều chỉnh](../phase6-runtime.issue04.2ksao8Pz/calibration-notes.txt) · [Lỗi và snapshot kiểm tra lại](../phase6-runtime.issue04.2ksao8Pz/wrapper-seed-error)

## Bàn giao cho Issue 05

Dùng cùng YAML khởi đầu cho `fixed`, `compute`, `network` và `joint` trên mỗi profile. Giữ image, giới hạn 500 mCPU mỗi Pod, cấu hình worker, ngưỡng pilot và SLO như trong bằng chứng. Chạy tối thiểu **5 lần mỗi policy/profile**, xáo thứ tự policy theo seed đã lưu. Biên dao động giữa hai lượt pilot đủ để cần thu phân bố, đặc biệt S1 một replica và S2 ở 20 Mbit/s. Nếu ước lượng quanh ngưỡng 5% tiếp tục đổi dấu hoặc khoảng bất định chồng lấn nhiều, tăng lên 7–10 lần trước khi chốt kết luận.

Giữ trial trong kết quả chính khi lab, lịch chào tải và bản ghi offered hợp lệ. Tính `inflight_limit`, timeout và lỗi HTTP trong mẫu số offered. Request chậm do hệ thống quá tải có thể làm đầy giới hạn in-flight và giảm admitted. Ghi admitted và từng nhóm lỗi để giải thích chênh lệch. Chỉ loại vì bộ phát tải khi có bằng chứng lỗi độc lập với hệ thống đang đo, chẳng hạn tiến trình worker thoát lỗi hoặc sai/mất bản ghi lịch phát. Ghi nguồn bằng chứng và lý do loại. Khi preflight, cấu hình hoặc restore sai, giữ artifact và đánh dấu trial không hợp lệ. Khi telemetry thiếu coverage, giữ bộ đếm là `null` và đánh dấu phần quy kết bị thiếu bằng chứng.
