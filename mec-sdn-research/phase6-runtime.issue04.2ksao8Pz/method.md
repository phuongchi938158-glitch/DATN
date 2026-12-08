# Phương pháp pilot Issue 04

- Ngưỡng pilot 5% trên toàn bộ request chào tải. SLO 500 ms là thời gian gửi HTTP/nhận toàn bộ response nhìn từ worker trong namespace UE. Timeout 2 giây, tối đa 64 in-flight, ngưỡng trễ lịch 50 ms. p95 chỉ dùng HTTP 200 hợp lệ theo nearest rank.
- Đánh số cửa sổ từ 0 như runner. Một cặp dùng để đạt tiêu chí SLA phải có hai cửa sổ liền nhau cùng pha, đủ offered và admitted. HTTP 503, timeout và HTTP 200 quá SLO vẫn được tính là vi phạm.
- Tỷ lệ CPU throttled bằng tổng delta nr_throttled chia tổng delta nr_periods. Chỉ dùng khoảng lấy mẫu nằm trọn trong pha, với delta của cùng Pod UID và container ID. Delta policer lấy từ action ingress tc trên cổng mec-n6-edge. Chuẩn hóa theo giây có mẫu khi so sánh mức drop với coverage khác nhau. Khi rate 0, tc không cài police và delta drop là null.
- Các profile đối chứng 20.000 kbps đặt high_rate_kbps thành 20.001 chỉ để đáp ứng điều kiện của loader. Policy fixed giữ nguyên rate đầu trial.
- Snapshot ngoài runner trước và sau mỗi trial kiểm tra trạng thái MEC, OVSDB, sự hiện diện của tc policer và HTTP /readyz. Snapshot runner ghi trạng thái đã thiết lập và trạng thái sau restore. Các lượt có restore hoặc preflight lỗi dừng batch trước lượt kế tiếp.
