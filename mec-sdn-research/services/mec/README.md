# MEC benchmark

Chạy từ gốc dự án với Python 3.10 trở lên.

```bash
PYTHONPATH=services/mec/src python3 -m mec_service.app
curl --fail http://127.0.0.1:8080/healthz
curl --fail http://127.0.0.1:8080/readyz
curl --fail 'http://127.0.0.1:8080/work?iterations=75000'
curl --fail 'http://127.0.0.1:8080/work?iterations=0&payload_bytes=32768' -o /tmp/mec-response.json
```

`GET /work` trả JSON với `request_id`, `pod_id`, `service_ms` và `payload`.
Service time đo riêng thời gian chạy workload. Client đo latency theo tuyến
và namespace phát request. Payload chỉ độ dài phần đệm trong JSON, tổng HTTP
response dài hơn. S1 dùng nhiều vòng PBKDF2, S2 có thể dùng 0 vòng với payload
lớn. Hiệu chỉnh tải trên máy lab trước khi dùng các giá trị benchmark.

Tham số vượt giới hạn trả HTTP 400. Khi hết slot workload, server trả HTTP 503.
Liveness và readiness dùng handler nhẹ, không chiếm slot workload. Workload
đã nhận có thể hoàn thành trong Pod sau khi client ngắt kết nối. Giới hạn slot
áp dụng cho benchmark; HTTP server này dành cho mạng lab.

Các biến cấu hình nằm trong ConfigMap Kubernetes. Image dùng base Python
được khai báo trong config phiên bản, với tag cục bộ cho lần build thử.
