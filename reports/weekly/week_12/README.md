# Báo cáo tiến độ Tuần 12

## 1. Tóm tắt công việc của tuần (mục tiêu)

Theo [kế hoạch Tuần 12](../../../docs/plans/WEEK_12.md) (07/12–13/12/2026):

1. Hoàn tất G2 trên bàn (mục tiêu 13/12, hạn cuối 27/12).
2. Gửi đơn CAS-BP trước 11/12; Cổng A của Aurora-BP ngày 11/12.
3. Khung SAP bài 1 trước 13/12.
4. Cách điện bo cổ tay, phần còn lại của BU mục 8, model máy đo huyết áp.

Phép đo đồng bộ làm trên bàn, không người. Có một lượt ghi thử trên cổ tay một thành viên nhóm
(08/12). Không đo huyết áp.

## 2. Thành viên phụ trách và phân công công việc

| Thành viên | Công việc Tuần 12 |
| --- | --- |
| Đức Anh | Lượt chọn trục ECG, loạt xác nhận ngày 2, chạy lại A6, lượt A11; cách điện bo cổ tay; BU mục 8 còn lại; máy đo huyết áp |
| Linh | Review bản nháp đơn CAS-BP; review script đếm cặp Aurora-BP (Cổng A) |
| Huy | Đơn CAS-BP; tải, kiểm kê, đếm cặp và mã hóa Aurora-BP; khung SAP bài 1; phân tích đo đồng bộ; đọc toàn văn và tách câu hỏi nghiên cứu bài 1; kế hoạch bài 1; báo cáo Tuần 12 |

## 3. Tóm tắt công việc đã hoàn thành của từng người

### Đức Anh

- **Lượt chọn trục ECG** (22c75e4, 2026-12-07; báo cáo bring-up mục 12.14): khởi động nguội, chạy
  pin; trục theo đoạn 300 s cho A3 18 µs, đường thẳng 221 µs. Chọn `segmented-300s`, ghi vào config
  và mặc định của script phân tích.
- **Loạt xác nhận ngày UTC thứ hai** (5ce84f3, 2026-12-07; mục 12.16): năm lượt đạt, offset
  30,098–30,194 ms. Năm lần thử không dùng được (mất sự kiện đầu, logic analyzer ngừng hoặc mất mẫu)
  ghi rõ trong bảng bản ghi.
- **Chạy lại A6** (5a12437, 1d2c1ec; mục 12.15, 12.18): lần một ngày 07/12 "không đánh giá được"
  (khởi động không nguội, xung IR trên D1 yếu dần). Lần hai ngày 08/12 đạt: ba khối 30,158 / 30,144 /
  30,164 ms, khoảng biến thiên 20,5 µs.
- **Lượt A11 chạy pin** (bbc0b14, 2026-12-08; mục 12.19): đạt, chênh tải cao − tải thường −67 µs.
- **Cách điện bo cổ tay** (691b184, đóng 2026-12-08): đủ, theo lần chạy 5 ngày 03/12 (C1, C3, C4 hợp lệ
  ngay lần đầu ở 8 192 và 16 384 nA sau khi dán thêm băng dày; mục 12.9).
- **Phép thử nhiễu đèn trên PPG** (d5a2331, 2026-12-11; mục 12.20): BU mục 8 bước 10, quy tắc ghi
  trước bản ghi; đạt ở cả ba khe. BU mục 8 đóng.
- **Ghi thử trên người với bản nghiên cứu** (2026-12-08; ghi vào báo cáo bring-up mục 12.21 ngày
  2026-12-13): ECG và ba khe PPG đủ, chân sóng xanh 93–100 %; giữ bo bằng tay, chưa đeo dây velcro.
- Máy đo huyết áp: chưa có model.

### Linh

- **Review script đếm cặp Aurora-BP** (`gate_a_count.py`): đối chiếu với SAP bài 1 mục 3.2, không có
  lỗi cần sửa; số đếm giữ nguyên. Cổng A đạt, ghi 2026-12-13.
- Không có commit trong tuần. Kho mã không có nhận xét review bản nháp đơn CAS-BP (đơn đã gửi 07/12).

### Huy

- **Đơn CAS-BP đã gửi 2026-12-07** (297790b): thầy đứng PI, gửi từ email cơ quan; địa chỉ SIAT bị
  khóa nên gửi lại tới địa chỉ UESTC. Chờ trả lời.
- **Thầy nhận trách nhiệm DUA Aurora-BP** (b36f912, ghi nhận 2026-12-08).
- **Aurora-BP: tải, kiểm kê, đếm cặp, tiêu chí Cổng A** (d2044a2, 2026-12-08): md5 cả 8 file khớp
  Zenodo, SHA-256 ghi lại; chỉ đọc cột không phải huyết áp; rút nhóm phát triển; số cặp và dự báo
  công sức 108 giờ (mục 5.3). Cổng A chỉ cần Linh review script đếm (765eb30, sửa 2026-12-10).
- **Mã hóa bản Aurora-BP** (a2531b3, 2026-12-10): ổ chứa VeraCrypt `D:\datasets\aurora_bp.hc`,
  SHA-256 17/17 file khớp; bản chưa mã hóa xóa cùng ngày.
- **Khung SAP bài 1** (9a0d737, 2026-12-08), sửa 2026-12-10 (0712384): kiểm sai lầm loại I ở n thật,
  hai pha mở nhãn, họ lặp lại, hướng ECG, tiêu chí mốc R.
- **Sửa theo đối chiếu ba bên 2026-12-09** (0712384, 2026-12-10): `mean_intervals` (bootstrap-t không
  xác định trả NaN), `rq1_sensitivity`, `rq1_analysis` config v2 (biên độ dạng log), `device-features-v5`
  (lọc có đếm, chặn PAT khi PPG lỗi); LA ở cẳng tay trái ghi đồng bộ vào SAP v1, protocol, câu hỏi
  nghiên cứu.
- **Phân tích đo đồng bộ và chốt G2 trên bàn** (3767a6e, cf82f6a, a2531b3; 2026-12-08/10): phân tích lại
  ngày 1 bằng trục 300 s, A5 đạt trên 10 lượt (163,5 µs); bản nghiên cứu `d4da796` vào danh sách
  `builds`; G2 trên bàn đạt (chốt 2026-12-10).
- **Chốt việc phần cứng còn lại** (45a427a, 2026-12-10): BU mục 8 chỉ giữ bước 10; bỏ A8 và ánh xạ
  SAMP (chỉ cần cho PAT tuyệt đối); bỏ BU mục 7; bổ sung issue ProtoCentral; DHPF tắt cho dữ liệu nghiên
  cứu.
- **Đọc toàn văn và tách câu hỏi nghiên cứu bài 1** (f5c34b7, dcbb884; 2026-12-11): bảng so thiết kế
  với N6, S4, N19, N43, N44; tra IEEE Xplore bốn truy vấn; kiểm phụ lục N44 và bản mở N20.
- **Lý do bố trí điện cực theo hướng thiết bị đeo tay** (b2539e5, 2026-12-12; protocol mục 5.2).
- **Kế hoạch bài 1 rút còn 12 tuần, ngày cắt CAS-BP 20/02/2027** (4b503f1, 2026-12-13).

## 4. Danh mục sản phẩm đầu ra và đường dẫn

| STT | Sản phẩm | Người làm | Đường dẫn |
| --- | --- | --- | --- |
| 1 | Trục ECG theo đoạn 300 s; loạt ngày 2; A5; A6 lần hai; A11 | Đức Anh, Huy | [2026-11-20_v1_bringup.md](../../../hardware/test_reports/2026-11-20_v1_bringup.md) mục 12.14–12.19, [sync_10min_test_plan.md](../../../hardware/test_reports/sync_10min_test_plan.md), [device_session_v2.json](../../../configs/data/device_session_v2.json) |
| 2 | G2 trên bàn đạt; firmware nghiên cứu vào `builds` | Huy | [sync_10min_test_plan.md](../../../hardware/test_reports/sync_10min_test_plan.md) mục 11.2, [research_firmware.json](../../../configs/hardware/research_firmware.json) |
| 3 | Cách điện bo cổ tay; nhiễu đèn trên PPG; ghi thử trên người | Đức Anh | [2026-11-20_v1_bringup.md](../../../hardware/test_reports/2026-11-20_v1_bringup.md) mục 12.9, 12.20, 12.21; [ambient_light_test.py](../../../scripts/ambient_light_test.py), [test_ambient_light_test.py](../../../tests/test_ambient_light_test.py) |
| 4 | Đơn CAS-BP đã gửi | Huy | [cas_bp_access_request.md](../../../docs/literature/cas_bp_access_request.md) |
| 5 | Aurora-BP: kiểm kê, số cặp, Cổng A, mã hóa | Huy | [PAPER1_PUBLIC_DATA_16W.md](../../../docs/plans/PAPER1_PUBLIC_DATA_16W.md) mục 7.1, 7.4; [aurora_bp_access_and_variables.md](../../../docs/literature/aurora_bp_access_and_variables.md) |
| 6 | Khung SAP bài 1 | Huy | [sap_paper1_v0.md](../../../docs/protocol/sap_paper1_v0.md) |
| 7 | Sửa theo đối chiếu ba bên | Huy | [mean_intervals.py](../../../software/evaluation/mean_intervals.py), [rq1_analysis.py](../../../software/evaluation/rq1_analysis.py), [rq1_analysis_v2.json](../../../configs/analysis/rq1_analysis_v2.json) |
| 8 | Câu hỏi nghiên cứu bài 1, bảng so thiết kế | Huy | [research_questions_paper1.md](../../../docs/research_questions_paper1.md) |
| 9 | Lý do bố trí điện cực | Huy | [protocol_outline_v0.2.md](../../../docs/protocol/protocol_outline_v0.2.md) mục 5.2 |
| 10 | Kế hoạch bài 1, 12 tuần | Huy | [PAPER1_PUBLIC_DATA_16W.md](../../../docs/plans/PAPER1_PUBLIC_DATA_16W.md) mục 3, 5, 5.1, 7.5 |
| 11 | Báo cáo Tuần 12, kế hoạch Tuần 13 | Huy | [week_12](README.md), [WEEK_13.md](../../../docs/plans/WEEK_13.md) |

## 5. Tóm tắt các nội dung chuyên môn chính

### 5.1. G2 trên bàn đạt (chốt 2026-12-10)

| Lượt | Kết quả |
| --- | --- |
| Chọn trục ECG, ≥ 2 400 s, khởi động nguội (12.14) | Chọn trục theo đoạn 300 s: A3 18 µs; đường thẳng 221 µs |
| Ngày UTC thứ hai, năm lượt 10 phút (12.16) | Cả năm đạt; offset 30,098–30,194 ms |
| Phân tích lại ngày 1 bằng trục 300 s, A5 trên 10 lượt (12.17) | A5 đạt, 163,5 µs |
| Chạy lại A6 lần hai, 72 phút chạy pin (12.18) | Đạt: ba khối 30,158 / 30,144 / 30,164 ms, khoảng biến thiên 20,5 µs |
| A11 chạy pin (12.19) | Đạt: chênh tải cao − tải thường −67 µs |

A1–A6, A9, A10, A11 cùng đạt; A8 không đánh giá được. Phép đo chỉ cho thời điểm phát sáng tại D1, nên
kết quả chỉ dùng cho ΔPAT giữa các phiên; PAT tuyệt đối chưa kiểm chứng. Thời gian từ lúc cắm USB tới
sự kiện mã 3 đầu tiên 2,29 s. Bản nghiên cứu `d4da796` vào danh sách `builds` của ứng dụng buổi đo.

### 5.2. Phần cứng còn lại (chốt 2026-12-10, 2026-12-11)

- BU mục 8 chỉ giữ bước 10 (nhiễu đèn). Phép thử 11/12, quy tắc ghi trước: đỉnh gập 99,65 Hz chỉ có khi
  đèn bật, nổi 5–7 dB; không đỉnh nào trong 0,5–8 Hz vượt ngưỡng 10 dB. Nền nhiễu dưới đèn (RMS khoảng
  1,1 mã) nhỏ hơn biên độ mạch xanh ở cổ tay nhiều lần. BU mục 8 đóng.
- DHPF của MAX30001 tắt cho dữ liệu nghiên cứu: đường xử lý lọc 0,5–40 Hz không lệch pha, giữ bản thô
  và lệch DC cho quy tắc tuột điện cực.

### 5.3. Ghi thử trên người và diễn tập chỉnh LED (2026-12-08)

- Bản nghiên cứu `d4da796`, 300 s, chạy pin, bo giữ bằng tay (chưa đeo dây velcro): gói liền mạch sau
  1,3 s đầu; R 72–77 lần/phút, không khoảng R–R bất thường; chân sóng xanh 93–100 % số R; PAT thô
  174–183 ms (còn chứa offset đồng bộ khoảng 30 ms, ghi ở phút 3–8 nên không dùng làm số liệu).
- DC xanh 0,5 % ở mã LED mặc định. Hai lượt diễn tập bước chỉnh LED cùng chiều: sau sáu vòng, mã
  38/76/76 cho DC xanh 0,74 %, đỏ 16,8 %, IR 28,6 %; mã 127 cho xanh 2,4 %. Đúng như protocol 6.1 đã
  ghi: ở 16 384 nA màu xanh không đạt 30 % dưới trần trên cổ tay đã thử, `outside_dc_range` của màu
  xanh chỉ để mô tả; đỏ và IR là mục tiêu phụ.
- Lượt diễn tập thứ hai (dây velcro theo metadata) phân tích 2026-12-13 theo các mốc siết chặt, nới
  lỏng, tháo và đeo lại: đoạn mang nhãn siết lần 2 có biên độ mạch xanh 3,4 mã so với 24,4 mã ở đoạn
  nới, chân sóng `ok` 56–67 % so với 100 %; đoạn đeo lại 100 %, hiệu PAT thô với đoạn nới +0,45 ms.
  Chỉ là quan sát: mốc là giờ chẵn theo kịch bản, không bấm lúc thao tác; một người, một lần đeo lại
  (bring-up mục 12.21).

### 5.4. Bài 1 trên dữ liệu công khai

- Aurora-BP: 1 221 mã (673 nghe tim, 548 dao động kế). Giao thức dao động kế, tay trên đùi: 501 người
  có cặp theo cấu trúc file, **224 người** qua `optical_quality` ≥ 0,65 (ngưỡng đủ cặp ≥ 200, chốt
  08/12; là quyết định khả thi đặt sau khi thấy số đếm). Không gộp hai giao thức; dự báo công sức 108
  giờ người.
- Bảng so thiết kế bài 1 với N6, S4, N19, N43, N44 xong 11/12; tra IEEE Xplore bốn truy vấn, trong
  tiêu đề và abstract đã xem chưa thấy mô tả phép so của RQ-A.
- **Kế hoạch bài 1 rút còn 12 tuần (chốt 2026-12-13):** bản thảo đủ cuối Tuần 24 (07/03/2027), nộp mục
  tiêu Tuần 25, muộn nhất 09/04. Mở nhãn trước Tết (Tuần 19) nếu CAS-BP về trước khoảng 03/01. Không
  mở nhãn Aurora-BP khi CAS-BP còn đang làm; ngày cắt CAS-BP 20/02/2027, quá ngày đó bài 1 chỉ dùng
  Aurora-BP.

### 5.5. Bố trí điện cực theo hướng thiết bị đeo tay (2026-12-12)

Bố trí hiện tại mô phỏng vòng đeo có điện cực khô: đạo trình I giữa hai tay, PPG cùng vị trí. Năm chỗ
còn khác ghi ở protocol mục 5.2 (vị trí LA, số điện cực, lực chạm ngón tay, gel và khô, đo liên tục
và chạm tay). Dữ liệu nghiên cứu vẫn chỉ thu bằng bố trí ở bảng 5.2.

## 6. Kết quả kiểm tra kỹ thuật

### 6.1. Kiểm tra toàn repo

Chạy ngày 2026-12-13 trên commit cuối Tuần 12 (`4b503f1`; cây làm việc chỉ khác ở tài liệu):

- `ruff check .`: sạch.
- `pytest -q`: 1.596 đạt, 254 bỏ qua (không đặt trình dịch C, nên các test firmware không chạy trong
  lần này).
- `scripts/check_environment.py` và `pip check` đạt.

### 6.2. Bring-up và đo đồng bộ

| Hạng mục | Kết quả |
| --- | --- |
| G2 trên bàn | **Đạt** (chốt 2026-12-10): A1–A6, A9, A10, A11 đạt; A8 không đánh giá được |
| Firmware | `d4da796` vào `builds` của ứng dụng buổi đo |
| Cách điện bo cổ tay | **Đủ** (đóng 2026-12-08) |
| Nhiễu đèn trên PPG | **Đạt** ở cả ba khe (2026-12-11) |
| Ghi thử trên người | ECG và ba khe PPG đủ; chưa đeo dây velcro; diễn tập chỉnh LED chạy đúng protocol 6.1 |

## 7. Mốc đóng Tuần 12 và việc chuyển sang Tuần 13

Đánh giá ngày 2026-12-13 theo mục "Mốc đóng tuần" của
[kế hoạch Tuần 12](../../../docs/plans/WEEK_12.md).

| Mốc | Trạng thái | Người xử lý | Chuyển sang |
| --- | --- | --- | --- |
| G2 trên bàn đạt | **Đạt** (chốt 2026-12-10) | Đức Anh, Huy | — |
| Đơn CAS-BP đã gửi | **Đạt** (07/12); chờ trả lời | Huy | Theo dõi; ngày cắt 20/02/2027 |
| Cổng A đã quyết | **Đạt** (tiêu chí chốt 08/12; Linh review script đếm, ghi 2026-12-13): 224 người ở dòng xác nhận, ngưỡng 200 | Linh, Huy | — |
| Bo cổ tay cách điện, ECG ổn | **Đạt** (đóng 08/12) | Đức Anh | — |
| Tên model máy đo huyết áp | **Chưa** | Đức Anh, Huy | Tuần 13 |
| Khung SAP bài 1 | **Đạt** (08/12, sửa 10/12) | Huy | Tuần 13–14: mục 13, khóa ở Cổng B |
| Đọc toàn văn, tách câu hỏi nghiên cứu (nếu còn thời gian) | **Đạt** (11/12) | Huy | — |
| Review bản nháp đơn CAS-BP | Đơn đã gửi 07/12; kho mã không có nhận xét review | Linh | Không chuyển |

Phát sinh trong tuần, chuyển sang Tuần 13: ghi lặp có kiểm soát khi đeo dây velcro, bấm mốc đúng lúc
thao tác (mục 5.3).
