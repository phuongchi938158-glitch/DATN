# Issue 1 · Kiểm chứng scale MEC dưới tải từ UE

**Kết quả: PASS.** Orchestrator đã scale thật **1 → 2 → 1**. Cả hai Pod phục vụ HTTP ở mốc giữa, và 128/128 request được ghi nhận đều thành công.

- **Nguồn:** nhánh `main`, commit `644688dcb9be90deb6261309d384e1ceaf36f9dd`. Profile `mec-core` + `mec-ran` + N6 OVS `mec-n6-br` + kind `mec-k8s` một node, Kubernetes 1.32.2, namespace `mec`.
- **Tải:** 2 RPS open-loop, 0 vòng PBKDF2, payload 32 byte, timeout 2 giây. Worker chạy chung network namespace với UE. N6 NodePort `10.47.0.2:30080` đi qua `uesimtun0`, IP nguồn UE `10.46.0.4`. [Route](../phase5-runtime.issue1.I8BiiQCT/ue-route.json) · [HTTP preflight](../phase5-runtime.issue1.I8BiiQCT/ue-before.http)
- **Kích hoạt:** policy `compute`, tỷ lệ vi phạm giả lập `0.4` vượt ngưỡng `0.05`, nhằm kích hoạt actuator. Harness gọi đúng `Controller.plan` và `Controller.apply(..., restore_after=True)` dùng bởi CLI Phase 5. Harness giữ mốc hai replica khoảng 5 giây trước khi gửi scale-down để lấy mẫu HTTP. Tỷ lệ đầu vào là tham số thử điều khiển; kết quả HTTP bên dưới là đo trên lab.

## Timeline và snapshot

| Giờ ICT ngày 09/12/2026 | Sự kiện | Desired / Ready / Endpoint Ready | OVS rate / burst |
|---|---|---|---|
| 01:17:49.748 | Preflight qua PDU TUN đạt | 1 / 1 / 1 | 0 kbps / 0 kbit |
| 01:17:57.588 | Gửi scale 1 → 2, API phản hồi lúc 01:17:57.770 | Mục tiêu 2 | 0 / 0 như snapshot |
| 01:18:14.495 | Controller quan sát hai Pod và hai endpoint Ready | 2 / 2 / 2 | 0 / 0 ở readback sau hội tụ |
| 01:18:20.794 | Restore gửi scale 2 → 1, API phản hồi lúc 01:18:21.059 | Mục tiêu 1 | 0 / 0 |
| 01:18:55.053 | Hội tụ về một Pod, một endpoint và không còn Pod terminating | 1 / 1 / 1 | 0 / 0 ở readback sau restore |
| 01:19:00.090 | Đọc lại snapshot sau kiểm tra HTTP | 1 / 1 / 1 | 0 / 0, khớp đầu vào |

Thời gian từ gửi lệnh tới khi controller quan sát hội tụ là **16,907 giây** khi scale-up và **34,258 giây** khi hoàn nguyên. [Timeline JSONL](../phase5-runtime.issue1.I8BiiQCT/timeline.jsonl) · [Watch Pod](../phase5-runtime.issue1.I8BiiQCT/pod-watch.log) · [Watch EndpointSlice](../phase5-runtime.issue1.I8BiiQCT/endpoints-watch.log) · [EndpointSlice trước](../phase5-runtime.issue1.I8BiiQCT/before-endpointslices.json) · [EndpointSlice sau](../phase5-runtime.issue1.I8BiiQCT/final-endpointslices.json)

## HTTP qua các giai đoạn

| Giai đoạn theo thời điểm bắt đầu request | HTTP 200 | Lỗi khác | Timeout | Pod phục vụ, theo hậu tố |
|---|---:|---:|---:|---|
| Trước gửi scale-up | 10 | 0 | 0 | `mm29s` 10 |
| Từ gửi scale-up đến lúc quan sát 2 Ready | 33 | 0 | 0 | `mm29s` 31, `2c858` 2 |
| Hai replica Ready đến trước gửi restore | 13 | 0 | 0 | `mm29s` 2, `2c858` 11 |
| Từ gửi restore đến lúc quan sát 1 Ready | 68 | 0 | 0 | `mm29s` 68 |
| Sau restore | 4 | 0 | 0 | `mm29s` 4 |
| **Tổng** | **128** | **0** | **0** | `mm29s` 115, `2c858` 13 |

Các Pod có tiền tố `mec-54fd6d7cff-`. Bảng tính từ các cửa sổ worker đã ghi trọn vẹn. Request sớm tới Pod mới được phân nhóm theo lúc controller quan sát hội tụ. Kiểm tra riêng `/readyz` sau restore cũng trả HTTP 200. [CSV từng request](../phase5-runtime.issue1.I8BiiQCT/requests.csv) · [HTTP cuối](../phase5-runtime.issue1.I8BiiQCT/ue-after.http)

## Lệnh và sự cố

Chạy từ gốc dự án với `KUBECONFIG` trỏ tới tệp riêng ngoài repo do người vận hành cung cấp, có context `kind-mec-k8s`.

```bash
export PATH="$PWD/third_party/bin:$PATH"
: "${KUBECONFIG:?Đặt KUBECONFIG tới một tệp kubeconfig riêng của lab}"
test -f "$KUBECONFIG" && test -r "$KUBECONFIG" || exit 1
export KUBECONFIG="$(realpath -- "$KUBECONFIG")"
export PYTHONPATH="$PWD:$PWD/src"
e="$PWD/phase5-runtime.issue1.I8BiiQCT"
python3 -u "$e/run.py" "$e"
```

Lệnh trên ghi vào thư mục được truyền làm đối số. Khi tái hiện, truyền một thư mục mới do `mktemp -d "$PWD/phase5-runtime.issue1.XXXXXXXX"` tạo để giữ lượt chạy gốc. Script và bằng chứng hiện có trong workspace, chưa được commit. [Harness](../phase5-runtime.issue1.I8BiiQCT/run.py)

Lần đầu bị chặn ở preflight: HTTP UE timeout và gNB báo PDU session không tồn tại dù TUN còn. Chưa có lệnh scale ở lần đó. Mình chỉ khởi động lại gNB/UE của lab, xác nhận NG Setup và PDU mới, cài lại route N6 trong UE, rồi chạy lại. Core, Deployment và OVS khớp snapshot khi bắt đầu lượt nghiệm thu. [Preflight thất bại](../phase5-runtime.issue1.QzPKIxVO/run.log) · [Log gNB](../phase5-runtime.issue1.QzPKIxVO/gnb-preflight.log) · [Khôi phục RAN](../phase5-runtime.issue1.I8BiiQCT/ran-recovery.log)

- [x] Có đủ ba mốc 1 → 2 → 1, với hai Pod và hai endpoint Ready ở mốc giữa.
- [x] Có request từ UE trước, trong và sau thao tác, cùng số thành công, lỗi, timeout và Pod phục vụ.
- [x] Sau restore, Deployment và EndpointSlice về 1 Ready, OVS khớp 0/0, UE gọi MEC thành công.
- [x] Đã lưu SHA, profile, lệnh, timeline và bằng chứng. Lượt nghiệm thu đạt; lần tiền kiểm bị chặn đã được ghi riêng.
