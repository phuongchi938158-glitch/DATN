# Phase 0 · Kiểm kê môi trường

Khảo sát ngày 2026-12-08. Workspace có cấu hình kind/Kubernetes, mã MEC, bốn
baseline policy và các giao diện adapter. Phase 1 bổ sung Docker Compose và
cấu hình Open5GS trong [runbook Core](../infrastructure/open5gs/README.md).

| Hạng mục | Quan sát trong phiên |
|---|---|
| Hệ điều hành | Ubuntu 24.04.3 LTS, Linux 7.0.0-44-generic, x86_64, cgroup v2 |
| Tài nguyên | 12 CPU logic, 7.46 GiB RAM, 53 GiB đĩa trống; RAM khả dụng khoảng 1.35 GiB tại thời điểm đo |
| Công cụ | Docker CLI 29.1.3, Compose v5.1.0, OVS CLI 3.3.9; chưa thấy kind hoặc kubectl trên PATH |
| Docker daemon | Socket trả lỗi quyền. Chưa kiểm kê network Docker |
| Kernel và mạng | Phiên sandbox không thấy /dev/net/tun và không được mở netlink socket. Route và thiết bị TUN trên máy đích cần xác nhận tại terminal của người vận hành |

## Kiểm tra trên máy đích

```bash
uname -smr
cat /etc/os-release
stat -fc %T /sys/fs/cgroup
nproc
free -h
df -h .
docker version
docker compose version
docker network ls
docker network ls -q | xargs -r docker network inspect --format '{{.Name}} {{range .IPAM.Config}}{{.Subnet}} {{end}}'
ip -brief address
ip -4 route show table all
test -c /dev/net/tun
python3 -c 'import yaml; print(yaml.__version__)'
```

Đối chiếu subnet trong `config/topology.yaml` với route host, mạng Docker, VPN
và dải dùng cho Kubernetes. Giai đoạn Core cần Docker Engine, Compose v2 trở
lên, Linux có TUN, CPU x86-64 hỗ trợ AVX cho image MongoDB và Python 3 với
PyYAML (gói Ubuntu `python3-yaml`). Compiler và thư viện C được cài trong image
khi build. OVS, kind, kubectl và binary UE/gNB thuộc các bước sau.
