# Issue 2 · Policy network và hoàn nguyên policer N6

**PASS.** Trên đường MEC → UE, OVSDB và bộ lọc ingress Linux xác nhận **4.000 → 20.000 → 4.000 kbps**, giữ burst **400 kbit**. Deployment giữ một replica Ready và một EndpointSlice endpoint Ready ở các snapshot. Watch Deployment giữ generation 3, desired 1 và Ready 1. Sau khi dọn, snapshot MEC và OVS khớp snapshot gốc, `tc` không còn action police và UE gọi `/readyz` thành công.

- Nhánh `main`, SHA `3e1ed48033e3815421ef846127359444f9feda6e`. Lượt chạy dùng source trích từ commit bằng `git archive`. [Thông tin source](../phase6-runtime.issue2.xsA2ejqN/source.txt)
- Ubuntu Linux x86_64, `tc` iproute2 6.1.0. Profile `mec-core` + `mec-ran` + OVS `mec-n6-br` + kind `mec-k8s`, namespace `mec`, NodePort `10.47.0.2:30080`. Worker chạy trong network namespace của UE, qua PDU TUN. Trên chiều phản hồi, OpenFlow cookie `0x35` nhận TCP từ cổng 2 `mec-n6-edge` và chuyển sang cổng 1 về UPF. Đo policer tại ingress của cổng 2. [OpenFlow và interface](../phase6-runtime.issue2.xsA2ejqN/n6-inspect.log) · [Route từ UE](../phase6-runtime.issue2.xsA2ejqN/ue-route.json) · [HTTP tiền kiểm](../phase6-runtime.issue2.xsA2ejqN/ue-before.http)

## Timeline và readback ngày 09/12/2026 (ICT)

| Giờ | Sự kiện | OVSDB rate/burst (kbps/kbit) | `tc` ingress | MEC desired / Ready / endpoint Ready |
|---|---|---:|---|---|
| 01:25:36.794 | Snapshot gốc sau preflight | 0 / 0 | Không có action police | 1 / 1 / 1 |
| 01:25:40.086 | Snapshot đầu phép thử S2 | 4000 / 400 | `4Mbit / 50Kb` | 1 / 1 / 1 |
| 01:25:50.896 | Gửi apply, OVSDB ack lúc 01:25:51.736 | Mục tiêu 20000 / 400 | | |
| 01:25:53.813 | Xác nhận mức đích | 20000 / 400 | `20Mbit / 50Kb` | 1 / 1 / 1 |
| 01:26:03.256 | Gửi restore, OVSDB ack lúc 01:26:03.977 | Mục tiêu 4000 / 400 | | |
| 01:26:05.808 | Xác nhận mức sau restore | 4000 / 400 | `4Mbit / 50Kb` | 1 / 1 / 1 |
| 01:26:17.744 | Xác nhận sau dọn | 0 / 0 | Không có action police | 1 / 1 / 1 |

`50Kb` là cách `tc` hiển thị burst tương ứng 50.000 byte, tức 400 kbit. Harness gọi `Controller.plan("network", 0.4, PolicyConfig(0.05, 20000))` và `Controller.apply(..., restore_after=True)` như đường Phase 5, giữ mức đích thêm 8 giây để lấy số đo. Tỷ lệ 0,4 là đầu vào giả lập để kích hoạt actuator. `TrialState.restore()` dọn mức S2 sau khi worker kết thúc. [Timeline và snapshot](../phase6-runtime.issue2.xsA2ejqN/timeline.jsonl) · [Deployment watch](../phase6-runtime.issue2.xsA2ejqN/deployment-watch.log) · [tc mức đầu](../phase6-runtime.issue2.xsA2ejqN/ready_low.tc.txt) · [tc mức đích](../phase6-runtime.issue2.xsA2ejqN/ready_target.tc.txt) · [tc sau restore](../phase6-runtime.issue2.xsA2ejqN/ready_low_again.tc.txt) · [tc sau dọn](../phase6-runtime.issue2.xsA2ejqN/cleanup_tc.tc.json) · [HTTP sau dọn](../phase6-runtime.issue2.xsA2ejqN/ue-after.http)

## Kết quả HTTP và drop dưới tải

Giữ nguyên tải S2 trong 30 giây, 24 request/giây, payload ứng dụng 65.536 byte, 0 vòng PBKDF2, timeout 2 giây. Mọi HTTP 200 hợp lệ đều do `mec-54fd6d7cff-mm29s` phục vụ.

| Giai đoạn | Giây | Chào tải | HTTP 200 | HTTP 503 | Timeout | Throughput phản hồi (Mbit/s) | Delta drop |
|---|---:|---:|---:|---:|---:|---:|---:|
| 4 Mbit/s trước apply | 7,45 | 179 | 52 | 124 | 3 | 3,68 | 891 |
| Chuyển sang mức đích | 4,31 | 104 | 65 | 39 | 0 | 7,94 | `null` |
| 20 Mbit/s đã xác nhận | 8,02 | 192 | 192 | 0 | 0 | 12,62 | 140 |
| Đang restore | 3,97 | 96 | 66 | 28 | 2 | 8,75 | `null` |
| 4 Mbit/s sau restore | 6,25 | 149 | 37 | 111 | 1 | 3,12 | 730 |
| **Tổng** | **30,00** | **720** | **412** | **302** | **6** | | |

Throughput dùng tổng byte HTTP nhận đủ của response 200, gồm header và body, nhân 8 rồi chia cho thời lượng giai đoạn và 10⁶. Giai đoạn phân theo giờ chào tải và mốc lấy mẫu `tc`, nên có request hoàn tất qua ranh giới. Delta lấy từ `tc -j -s filter show dev mec-n6-edge ingress`, trường `stats.drops` của cùng action trong một giai đoạn ổn định. Các mẫu lần lượt là 0→891, 28→168 và 255→985. Mẫu cuối lấy sau khi worker trả hết kết quả, nên số drop có thể gồm các gói trong thời gian hoàn tất request cuối. Hai giai đoạn chuyển mức ghi `null` vì action police bị thay thế và thiếu bộ đếm liên tục qua lần thay. [HTTP từng request](../phase6-runtime.issue2.xsA2ejqN/requests.csv) · [Tổng hợp HTTP](../phase6-runtime.issue2.xsA2ejqN/http-summary.json) · [Log ứng dụng](../phase6-runtime.issue2.xsA2ejqN/mec-http.log)

Trong lượt này, nới policer đi cùng throughput HTTP tăng và ít drop hơn trong khoảng đo, dù mức 20 Mbit/s vẫn ghi nhận drop. HTTP 503 phản ánh giới hạn xử lý đồng thời của endpoint `/work`. Một drop ở `tc` là một gói bị loại và không quy đổi trực tiếp thành một request lỗi.

## Lệnh tái hiện

Chạy từ gốc `mec-sdn-research` khi lab Phase 5/6 đang hoạt động. Đặt `KUBECONFIG` tới một tệp riêng do người vận hành cung cấp, lưu ngoài repo, với context `kind-mec-k8s`. Lệnh tạo thư mục bằng chứng mới và dừng nếu pipeline lỗi. [Runbook Phase 5](https://github.com/phuongchi938158-glitch/DATN/blob/644688dcb9be90deb6261309d384e1ceaf36f9dd/mec-sdn-research/docs/05-orchestrator.md) · [Profile Phase 6](https://github.com/phuongchi938158-glitch/DATN/blob/644688dcb9be90deb6261309d384e1ceaf36f9dd/mec-sdn-research/docs/06-experiments.md)

```bash
set -euo pipefail
: "${KUBECONFIG:?Đặt KUBECONFIG tới một tệp kubeconfig riêng của lab}"
test -f "$KUBECONFIG" && test -r "$KUBECONFIG" || exit 1
export KUBECONFIG="$(realpath -- "$KUBECONFIG")"
root="$PWD"
rev=3e1ed48033e3815421ef846127359444f9feda6e
harness="$root/phase6-runtime.issue2.xsA2ejqN/run.py"
e="$(mktemp -d "$root/phase6-runtime.issue2.XXXXXXXX")"
src="$(mktemp -d /tmp/mec-issue2-source.XXXXXXXX)"
git archive "$rev" config infrastructure/ovs src scenarios | tar -x -C "$src"
export PATH="$root/third_party/bin:$PATH"
cd "$src"
export PYTHONPATH="$PWD:$PWD/src"
python3 -m mec_orchestrator.cli inspect | tee "$e/phase5-inspect.json"
python3 -u "$harness" "$e" 2>&1 | tee "$e/run.log"
python3 -m infrastructure.ovs.n6 inspect --edge kind > "$e/n6-inspect.log" 2>&1
```

Lượt đầu dừng ở readback mức 4.000 kbps vì `tc` JSON trên máy này thiếu rate/burst. Đầu ra văn bản có đủ hai giá trị, còn JSON có bộ đếm drop. Lượt đó chưa phát tải và đã dọn về snapshot gốc. Harness lượt nghiệm thu dùng cả hai dạng đầu ra. [Log lượt đầu](../phase6-runtime.issue2.LW2Ih4ia/run.log) · [Harness nghiệm thu](../phase6-runtime.issue2.xsA2ejqN/run.py)

- [x] Ba mốc rate thấp → đích → thấp và burst được xác nhận qua OVSDB và `tc`.
- [x] Có số liệu HTTP và datapath trước, trong, sau thao tác.
- [x] MEC giữ một replica, lab trở về snapshot gốc và UE truy cập được MEC.
- [x] Có SHA, profile, lệnh, timeline, snapshot, readback và link log. Lượt nghiệm thu đạt đủ tiêu chí.
