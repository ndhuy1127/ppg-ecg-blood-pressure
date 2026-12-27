# Protocol nghiên cứu

Lưu protocol và lịch sử phiên bản. Protocol cần xác định quy trình đo, biến đầu
ra, mốc ECG/PPG, PAT, SQI, tiêu chí loại dữ liệu và kế hoạch phân tích.

## Protocol và định nghĩa phương pháp

- [Khung protocol nghiên cứu thực nghiệm v0.3](protocol_outline_v0.2.md): bản
  hiện hành (2026-10-29; tên file giữ `v0.2`). Phân bổ tay/điện cực theo V1-module,
  kiểm tra xung đột, nghiệm pháp tạo ΔBP (M0–M2; M3, M4 bỏ ngày 2026-10-29),
  endpoint RQ1, trục thời gian M2, LOSO
  lồng và tiêu chí pilot. Mục 5.1–5.2 đã xác nhận về phần cứng ngày 2026-10-23; các
  mục của RQ1 chốt 2026-11-12 trong [SAP v1](sap_v1.md), nghiệm pháp chưa được hội đồng đạo đức duyệt.
- [Khung protocol nghiên cứu thực nghiệm v0.1](protocol_outline_v0.1.md): bản
  lịch sử; thiết kế đo lặp nhiều phiên, quy trình đo đối chứng bằng cuff, ghép
  cửa sổ tín hiệu và kế hoạch phân tích thống kê.
- [Định nghĩa mẫu, nhãn và thuật ngữ (Tuần 2)](week_02_sample_label_glossary.md):
  PAT/PTT/PEP/PWA, đơn vị quan sát, cửa sổ ứng viên và metadata tối thiểu.
- [Baseline B0/B1 và chỉ số đánh giá (Tuần 3)](week_03_baselines_metrics.md):
  công thức B0/B1, MAE/bias/SD và đặc tả các chỉ số mở rộng.
- [Đặc trưng, SQI và bootstrap theo người (Tuần 4)](week04_features_sqi_bootstrap.md):
  giao diện trích đặc trưng, mốc R/foot/PAT và CI bootstrap.
- [Mốc R/foot thứ hai, PAT hợp lệ và so với đánh dấu tay (Tuần 5)](week05_fiducials_pat_validity.md):
  phương pháp ứng viên, quy tắc PAT/outlier, công cụ đánh dấu tay và kết quả
  SYNTHETIC; mẫu CSV ở [templates/](templates/manual_fiducials_template.csv). Đánh dấu
  tay PulseDB dừng ngày 2026-11-16, không có B4 PulseDB (mục 9.7).

## Hướng dẫn chạy

- [Chạy B0 trên CSV PulseDB](run_b0_pulsedb_csv.md)
- [Tạo inventory và split PulseDB](run_pulsedb_split.md)
- [Chạy B0/B3 trên PulseDB split v2](run_b3_pulsedb.md)
- [Định nghĩa B2 trên PulseDB](b2_pulsedb_definition.md): nhân khẩu học cộng HR,
  hai bảng so sánh định trước; v0 duyệt 2026-11-07, dừng đúng chốt kiểm trước khi fit
  (không có số); v1 (nhân khẩu học theo từng đoạn) duyệt 2026-11-07
- [Định nghĩa B5 trên PulseDB](b5_pulsedb_definition.md): ResNet-18 1D của bài PulseDB
  (ECG + PPG), chọn epoch bằng 10 % người train; đề xuất 2026-11-07, duyệt nguyên trạng 2026-11-11
  bằng commit riêng trước khi chạy val; kết quả trên val ở mục 10
- [Định nghĩa RQ2a trên PulseDB](rq2a_pulsedb_definition.md): chia ngẫu nhiên theo cửa sổ (A) so với chia
  theo người (B), cùng tập đánh giá, B3 v1 nguyên trạng, split ghim, chỉ train ∪ val; đề xuất 2026-11-13, duyệt
  nguyên trạng 2026-11-14 bằng commit riêng trước khi chạy; kết quả ở mục 10
- [SAP v1 cho RQ1](sap_v1.md): estimand, endpoint, đa kiểm định, δ, mô phỏng độ nhạy, dữ liệu
  thiếu, baseline không dùng tín hiệu; đề xuất 2026-11-07, mọi mục chốt 2026-11-12, khóa bằng
  commit trước pilot
- [SAP bài 1 (Aurora-BP, CAS-BP)](sap_paper1_v0.md): ΔPAT sau một lần hiệu chuẩn trên dữ liệu
  công khai, hai bộ phân tích riêng; nội dung chốt 2026-12-27, trừ hướng ECG (P4) chờ xem lại; dự
  kiến khóa ở Cổng B 2026-12-28, trước khi mở biến huyết áp; sửa sau khóa là file riêng (mục 12)
- [Đặc tả SQI v1](sqi_specification_v1.md): cờ chất lượng của một lần đo cuff, vai trò trong
  phân tích; đề xuất 2026-11-07, cấu trúc chốt 2026-11-12, ngưỡng khóa trên bản ghi G2
- [Pipeline dữ liệu thiết bị](device_session_pipeline.md): ingest bản ghi logger, mốc và PAT ở
  ECG 512 / PPG 200 sps, phân tích RQ1 theo SAP v1 bằng một lệnh; đề xuất 2026-11-13, sửa sau
  khi thảo luận và duyệt 2026-11-14, mới chạy trên SYNTHETIC
- [Chân sóng PPG cho dữ liệu thiết bị](device_ppg_foot_definition_v1.md) (`device-foot-v1`):
  hướng tín hiệu PPG chốt 2026-11-25; định nghĩa chân sóng, quy tắc trường hợp khó và cách thẩm
  định là bản nháp, khóa sau khi thử trên cổ tay
- [Theo dõi thí nghiệm và kiểm tính tất định nhiều seed](experiment_tracking.md):
  quy ước tên thí nghiệm/artifact, bảng tổng hợp sinh từ `report.json`, B3 nhiều seed
  (2026-11-07)
- [Đăng ký trước cách chấm test split và CalFree](pulsedb_test_scoring_preregistration.md):
  chấm mọi model đã khóa đúng một lần (chốt 2026-10-29); chưa có script, chưa chấm
- [Sinh và replay packet giả lập](packet_simulation.md): `synthetic-packet-v2`
  (JSON) và `synthetic-packet-v3` (luồng byte theo Packet Schema V0.1)
- [Logger packet phía máy tính](packet_logger.md): decoder `SYNC`/CRC16, kiểm tra
  mục 12 theo kênh, raw bất biến, session manifest; đọc cổng serial trực tiếp
  bằng `pyserial` (`--port`, `--duration-s`)
