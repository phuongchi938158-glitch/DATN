# Phase 5 · Orchestrator và bốn baseline policy

**Kiểm chứng Phase 5 · 2026-12-08.** Cả bốn policy đã chạy dry-run trên
lab. Kubernetes chấp nhận đề xuất 2 replica từ `compute` và `joint`.
OVSDB chấp nhận giao dịch thử và cả hai API từ chối precondition cũ.
Snapshot cuối vẫn là 1 replica Ready và policing 0. Rollback được
kiểm tra bằng test adapter giả lập. Bằng chứng ở `phase5-runtime.FNCKG1jc/`.

Orchestrator chạy từng quyết định qua CLI Python. Kubernetes adapter dùng
`kubectl` với context và namespace của lab, đọc Deployment, ReplicaSet,
Pod và EndpointSlice. Một trạng thái hội tụ cần đúng generation, số
replica Ready/available/updated, endpoint Ready thuộc Pod hiện tại và
không còn Pod đang kết thúc. OVS adapter dùng helper Phase 3 để đọc
`ingress_policing_rate` và `ingress_policing_burst` trên cổng phản hồi của
bridge N6 đã gắn nhãn sở hữu.

| Policy | Hành vi khi tỷ lệ vi phạm vượt ngưỡng |
|---|---|
| `fixed` | Giữ replica và policing hiện tại. |
| `compute` | Tăng một replica nếu còn dưới trần. |
| `network` | Nới rate khi policing đang bật và rate thấp hơn mục tiêu. |
| `joint` | Kết hợp hai quyết định trên cùng snapshot. |

Các policy giữ nguyên khi tỷ lệ vi phạm nằm trong ngưỡng. Rate 0 biểu thị
policing tắt. Khi nới rate, adapter giữ giá trị burst của snapshot.
Ngưỡng và rate mục tiêu lấy từ tham số CLI hoặc `config/defaults.yaml`.
Tỷ lệ vi phạm trong các ví dụ là đầu vào giả lập để kiểm tra đường điều
khiển. Telemetry, benchmark và runner thí nghiệm thuộc Phase 6.
`proposed.py` dành cho thuật toán nghiên cứu sau này.

## Đọc trạng thái và dry-run

Từ gốc dự án, đặt PATH chứa kubectl và trỏ KUBECONFIG tới kubeconfig
riêng của cluster Phase 4. Cần image helper OVS đã build từ phiên bản hiện
tại của `infrastructure/ovs`.

```bash
export PATH="$PWD/third_party/bin:$PATH"
export KUBECONFIG=/path/to/lab/kubeconfig
export PYTHONPATH="$PWD/src"
base_image="$(python3 -c 'import yaml; print(yaml.safe_load(open("config/versions.yaml"))["images"]["ubuntu"])')"
docker build --build-arg "BASE_IMAGE=$base_image" -t mec-n6-tools:ubuntu24.04 infrastructure/ovs

python3 -m mec_orchestrator.cli inspect
python3 -m mec_orchestrator.cli plan --policy joint \
  --violation-ratio 0.4 --allowed-violation-ratio 0.05 --high-rate-kbps 10000
python3 -m mec_orchestrator.cli validate --policy joint \
  --violation-ratio 0.4 --allowed-violation-ratio 0.05 --high-rate-kbps 10000
python3 -m mec_orchestrator.cli check-ovs --rate 10000 --burst 1000
```

`plan` chỉ đọc trạng thái và xuất quyết định. `validate` kiểm tra trạng thái
vẫn khớp snapshot, gửi Kubernetes server-side dry run hoặc OVSDB dry run
cho các hành động được đề xuất, rồi đọc lại. `check-ovs` thử một giao dịch
policing cụ thể, kể cả khi policy hiện tại bỏ qua policing vì rate bằng 0.

## Áp dụng khi được phép thay đổi lab

```bash
python3 -m mec_orchestrator.cli apply --policy compute \
  --violation-ratio 0.4 --allowed-violation-ratio 0.05 --high-rate-kbps 10000 \
  --restore-after
```

Lệnh trên chỉ dành cho lần chạy có quyền thay đổi MEC. Controller kiểm
tra trạng thái ban đầu, dùng precondition số replica của Kubernetes, và
so khớp cả rate lẫn burst trong giao dịch OVSDB. Nó đợi MEC hội tụ và đọc
lại OVS. `--restore-after` khôi phục các giá trị đã tác động sau khi xác
nhận thành công. Khi có lỗi giữa chừng, controller thử hoàn nguyên các
bước đã gửi và báo lỗi nếu phát hiện giá trị ngoài kế hoạch. Chạy mỗi lần
một tiến trình điều khiển lab. Kubernetes và OVSDB là hai API riêng rẽ;
hoàn nguyên là thao tác bù trừ theo snapshot.

Nếu thất bại, chạy `inspect`, đối chiếu JSON với trạng thái Kubernetes
và policing thực tế trước khi thử lại. `kubectl` xác thực bằng kubeconfig
của lab. Helper OVSDB dùng socket local và bỏ toàn bộ Linux capability
của container; chính sách truy cập socket trên host vẫn áp dụng.

Tham chiếu [kubectl scale](https://kubernetes.io/docs/reference/kubectl/generated/kubectl_scale/)
và [giao dịch ovs-vsctl](https://www.openvswitch.org/support/dist-docs/ovs-vsctl.8.html).
