# Phase 4 · MEC trên kind qua N6

**Phase 4 runtime PASS · 2026-12-08.** UE nhận HTTP 200 từ `/healthz`,
`/readyz` và `/work` qua N6. Pod trả đúng payload, xuất hiện trong
EndpointSlice Ready và ghi nhận nguồn `10.46.0.3` trong log. Rule drop
đối chứng trên OVS làm HTTP timeout và đếm sáu gói; gỡ rule thì HTTP
hoạt động lại. Bằng chứng nằm tại `phase4-runtime.bStsy9na/`.

Cluster dành cho testbed là `mec-k8s`, Kubernetes v1.32.2 với một
control-plane node. MEC chạy một replica với CPU limit 500m và bộ nhớ
128 MiB. Service `mec` dùng NodePort 30080 và
`externalTrafficPolicy: Local` để giữ IP nguồn UE khi chuyển tới Pod trên
node duy nhất. Địa chỉ N6 của node là `10.47.0.2/30`; veth và route về UE
được tạo bằng công cụ OVS đã kiểm chứng ở Phase 3.

## Chuẩn bị công cụ và cluster

Cần Docker Engine, kind v0.27.0, kubectl v1.32.2, cùng Core và RAN đang chạy.
Nếu chưa có client trên PATH, tải bản Linux amd64 vào `third_party/bin` và
đối chiếu SHA-256 trong `config/versions.yaml`. Xem
[kind v0.27.0](https://github.com/kubernetes-sigs/kind/releases/tag/v0.27.0)
và [hướng dẫn cài kubectl](https://kubernetes.io/docs/tasks/tools/install-kubectl-linux/).

Chạy từ gốc dự án. Lưu kubeconfig có thông tin xác thực trong thư mục riêng ngoài repo và lưu log vào thư mục bằng chứng.

```bash
set -euo pipefail
export PATH="$PWD/third_party/bin:$PATH"
evidence="$(mktemp -d "$PWD/phase4-runtime.XXXXXXXX")"
private="$(mktemp -d "${XDG_RUNTIME_DIR:-/tmp}/mec-kubeconfig.XXXXXXXX")"
umask 077
export KUBECONFIG="$private/kubeconfig"
kind create cluster --name mec-k8s --config infrastructure/kind/cluster.yaml --kubeconfig "$KUBECONFIG" --wait 180s
kubectl --context kind-mec-k8s wait --for=condition=Ready node --all --timeout=120s
```

Nếu `mec-k8s` đã tồn tại, đặt `KUBECONFIG` tới tệp riêng do người vận hành cung cấp và xác nhận node Ready. Các lệnh kubectl dùng context `kind-mec-k8s`.

Nếu API qua cổng loopback bị TLS handshake timeout và host Linux có thể
truy cập IP Docker của node, dùng API trực tiếp của node trong kubeconfig
riêng của lab. Lệnh vẫn xác thực chứng thư TLS bằng CA của kind.

```bash
node_ip="$(docker inspect mec-k8s-control-plane --format '{{(index .NetworkSettings.Networks "kind").IPAddress}}')"
kubectl config set-cluster kind-mec-k8s --server="https://$node_ip:6443"
kubectl --context kind-mec-k8s --request-timeout=15s get --raw /readyz
```

## Triển khai MEC

```bash
docker build -t mec-benchmark:local services/mec
kind load docker-image mec-benchmark:local --name mec-k8s
kubectl --context kind-mec-k8s kustomize infrastructure/kubernetes/overlays/local
kubectl --context kind-mec-k8s apply -k infrastructure/kubernetes/overlays/local
kubectl --context kind-mec-k8s -n mec rollout status deployment/mec --timeout=180s
kubectl --context kind-mec-k8s -n mec get deployment,pods,svc,endpointslices -o wide
```

Xác nhận một replica Ready, NodePort 30080 và một endpoint Ready. Khi build
phiên bản MEC mới, dùng tag riêng trong overlay để truy vết image. Khi sửa
biến ConfigMap, tạo lại Pod để đọc giá trị mới.

## Nối N6 và kiểm thử từ UE

Sau khi MEC có endpoint Ready, thay đầu dò Phase 3 bằng node kind.
Công cụ kiểm tra nhãn cluster và vai trò của container node trước khi
thêm veth. Container trợ giúp gắn hoặc kiểm tra veth nhận thêm `SYS_PTRACE`
để mở namespace của node kind chạy ở chế độ privileged. Đường đi cần
thấy là UE TUN → gNB → UPF → OVS → NodePort → Pod.

```bash
python3 -u infrastructure/ovs/n6.py cleanup
python3 -u infrastructure/ovs/n6.py apply --edge kind
python3 -u infrastructure/ovs/n6.py verify --edge kind | tee "$evidence/phase4-ue-mec.log"
kubectl --context kind-mec-k8s -n mec logs deployment/mec --tail=200 >"$evidence/phase4-pod.log"
```

`verify` kiểm tra `/healthz`, `/readyz` và `/work` từ namespace UE. Response
workload phải có request ID, payload đúng và Pod ID thuộc EndpointSlice
Ready. Counter TCP của OVS phải tăng ở cả hai chiều. Rule drop tạm phải
làm request timeout, và HTTP phải phục hồi sau khi gỡ rule. Đối chiếu
IP nguồn UE với dòng `GET /work` trong log Pod.

Nếu Pod chưa Ready, kiểm tra `kubectl --context kind-mec-k8s -n mec
describe deployment mec`, trạng thái Pod và log. Nếu Ready nhưng UE
không tới được, dùng `n6.py inspect --edge kind` đối chiếu veth,
route về subnet UE và flow OVS. Trong node, xác nhận kết nối NodePort
trong namespace node và chính sách kube-proxy.

Để dọn riêng MEC, tháo N6 trước rồi xóa manifest khỏi đúng context.
Nếu cần dùng lại đường test Phase 3, chạy `n6.py apply --edge probe`.

```bash
python3 -u infrastructure/ovs/n6.py cleanup
kubectl --context kind-mec-k8s delete -k infrastructure/kubernetes/overlays/local
```
