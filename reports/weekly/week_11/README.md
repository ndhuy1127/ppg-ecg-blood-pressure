# Báo cáo tiến độ Tuần 11

## 1. Tóm tắt công việc của tuần (mục tiêu)

Theo [kế hoạch Tuần 11](../../../docs/plans/WEEK_11.md) (30/11–06/12/2026):

1. G2 trên bàn: cách điện bo cổ tay, chọn dải ADC, đóng băng firmware, đồng bộ 10 phút có kích thích,
   chạy liên tục 120 phút.
2. Quyết C2 và M6 (hạn 04/12).
3. Khởi động bài 1 trên dữ liệu công khai: báo thầy hướng hai bài, bản nháp đơn CAS-BP, đọc DUA gốc
   Aurora-BP.

Có các lần thử dải ADC trên cổ tay một thành viên nhóm; phép đo đồng bộ làm trên bàn, không người.
Không đo huyết áp.

## 2. Thành viên phụ trách và phân công công việc

| Thành viên | Công việc Tuần 11 |
| --- | --- |
| Đức Anh | Cách điện bo cổ tay; mạch chia áp kích thích; đo đồng bộ; BU mục 8 còn lại; máy đo huyết áp |
| Linh | Đọc DUA Aurora-BP; review bản nháp đơn CAS-BP |
| Huy | Dải ADC lần 4–5, đóng băng firmware; quyết C2 và M6; phân tích mốc quang `la-sync`; email báo thầy; đơn CAS-BP; tra y văn và kế hoạch bài 1; ứng dụng buổi đo; báo cáo Tuần 10 |

## 3. Tóm tắt công việc đã hoàn thành của từng người

### Đức Anh

- **Cách điện bo cổ tay** (báo cáo bring-up mục 12.9): mặt áp da dán băng dính cách điện, chừa cửa sổ
  cảm biến; ECG tốt suốt 60 s ở lần đầu, nhưng vẫn hỏng khi đổi độ chặt dây. Ngày 02/12: ECG khi chạy
  pin, không đeo bo thì rõ QRS; đeo bo với LA ở cổ tay thì mất QRS; **LA dời lên mặt lòng cẳng tay
  trái** (cách nếp cổ tay 8–10 cm) thì 7/8 đoạn 15 s tốt. Chưa làm phần nghiệm thu: hai lớp băng,
  đo bằng đồng hồ giữa mối hàn và mặt ngoài lớp phủ, ECG ở cả ba vạch dây.
- **Mạch chia áp và kích thích ECG** (2bd0760, 2026-12-04): 1 MΩ / 1,33 kΩ, nối qua gel điện cực;
  lượt kiểm sớm đạt A1–A3, A10 (không tính vào loạt).
- **Đo đồng bộ có mốc quang** (774a242, 7145d3c, b9be710, 1c86463, 2026-12-05/06; báo cáo bring-up
  mục 12.10–12.13): lượt thăm dò đạt; chạy thử bộ ghi 120 phút có tải đạt; loạt xác nhận ngày 1: năm
  lượt 10 phút đạt; lượt A6 chạy pin 72 phút "không đánh giá được" (mục 5.2).

### Linh

- Không có commit trong tuần. Phần đọc DUA gốc Aurora-BP làm ngày 06/12 (dưới mục Huy).

### Huy

- **Dải ADC trên cổ tay, lần 4–5, chốt tạm 16 384 nA** (d4da796, 2026-12-03): cờ build
  `BOARD_PPG_ADC_RGE`, script `wrist_adc_test.py` chấm theo tiêu chí ghi trước; protocol 6.1 ghi
  `SPO2_ADC_RGE` = 3 cho pilot. Lần chạy 5 có sai lệch so với quy trình (mục 5.1).
- **Đóng băng firmware nghiên cứu** (1a9f1d9, 2026-12-03): bản nghiên cứu và bản đo đồng bộ build sạch
  từ `d4da796`; build không lặp lại được (ESP-IDF nhúng ngày giờ) nên chỉ nạp đúng file đã lưu.
- **Chốt C2 và M6** (8487c26, 2026-12-03; SAP v1 mục 13 điểm 18–19): không thêm lần bơm cuff,
  σ_rep lấy từ cặp M0 của pilot; M6 theo phương án (b), chưa đưa vào kế hoạch nộp lần đầu vì chưa có
  thiết bị đo lực, quy trình và lần thử trên bàn. Rủi ro báo thầy: P(kết luận chính) khoảng 0,19 (SBP)
  và 0,10 (DBP) khi không có M6.
- **Phép đo đồng bộ chuyển sang mốc quang** (2bd0760, 2026-12-04): phép thử trước 1 phút của PPG không
  đạt vì ALC của MAX30101 trừ hết ánh sáng LED ngoài; duyệt kế hoạch đo đồng bộ mục 11.9 (ghi thời điểm
  phát sáng của LED trên bo bằng 3DU và logic analyzer).
- **Phân tích mốc quang `la-sync`** (60bf516, de4f7e5, 774a242, 7145d3c, 83fee22, 2026-12-05/06):
  ghép đồng hồ D0 với sự kiện mã 3, khung quang D1, gán khung theo từng lần rút FIFO, offset theo sự
  kiện, A4, A11; v2 đổi đồng hồ bằng đường gấp khúc 300 s. Chốt độ trễ mốc FIFO (Packet Schema V0.2
  mục 7).
- **Sửa đổi 2026-12-06: trục thời gian ECG theo đoạn** (47ce577): đường thẳng không dùng được khi khởi
  động nguội; ứng viên `segmented-300s` rồi `segmented-60s-cut`, chọn trên một lượt riêng bằng
  `scripts/select_ecg_timebase.py`. Sửa đổi làm **sau khi** đã thấy năm lượt ngày 1 và lượt A6; ghi
  công khai trong kế hoạch đo đồng bộ mục 9.
- **Ứng dụng buổi đo `session-app-v1`** (a7786a6, 2026-12-03): chuẩn bị, chỉnh LED theo protocol 6.1,
  nhật ký lượt, sau buổi (kiểm manifest, ingest, sao lưu có biên nhận), nhập buổi.
- **Tra y văn lần 3 và kế hoạch bài 1** (079ba4d, 2026-12-01): định vị lại câu hỏi nghiên cứu (RQ2b hạ
  thành phân tích mô tả); kế hoạch 16 tuần cho bài 1 trên Aurora-BP và CAS-BP.
- **Bản nháp đơn CAS-BP và đề cương** (d54404c, 2026-12-02): chốt thủ tục dữ liệu và thiết kế phân tích
  bài 1 (kế hoạch bài 1 mục 7). Sửa số trang theo mẫu đơn PDF (06/12, chưa commit). Chờ thầy duyệt, chưa
  gửi.
- **Đọc toàn văn DUA gốc Aurora-BP** (2026-12-06): 2 trang, không có khối chữ ký, chấp nhận bằng việc
  tải hoặc dùng; cấm kết hợp với nguồn khác (ii.b); điều khoản đạo đức chỉ "where necessary"; không có
  điều riêng về dữ liệu dẫn xuất ([ghi chép Aurora-BP](../../../docs/literature/aurora_bp_access_and_variables.md)
  mục 2).
- **Kế hoạch Tuần 11, báo cáo Tuần 10, kế hoạch Tuần 12** (5ec2f7b, 2026-12-01; 2026-12-06).

## 4. Danh mục sản phẩm đầu ra và đường dẫn

| STT | Sản phẩm | Người làm | Đường dẫn |
| --- | --- | --- | --- |
| 1 | Dải ADC cổ tay, chốt tạm 16 384 nA; đóng băng firmware | Huy | [2026-11-20_v1_bringup.md](../../../hardware/test_reports/2026-11-20_v1_bringup.md) mục 12.9, [wrist_adc_test.py](../../../scripts/wrist_adc_test.py), [research_firmware.json](../../../configs/hardware/research_firmware.json) |
| 2 | Cách điện bo cổ tay, ECG khi chạy pin, vị trí LA | Đức Anh | [2026-11-20_v1_bringup.md](../../../hardware/test_reports/2026-11-20_v1_bringup.md) mục 12.9 |
| 3 | Đo đồng bộ: kích thích, thăm dò, chạy thử 120 phút, loạt ngày 1, lượt A6 | Đức Anh | [2026-11-20_v1_bringup.md](../../../hardware/test_reports/2026-11-20_v1_bringup.md) mục 12.10–12.13 |
| 4 | Mốc quang (mục 11.9), sửa đổi trục ECG 2026-12-06 | Huy | [sync_10min_test_plan.md](../../../hardware/test_reports/sync_10min_test_plan.md) mục 9, 11.9 |
| 5 | Phân tích `la-sync`, chọn trục ECG | Huy | [la_sync.py](../../../software/device/la_sync.py), [analyze_la_sync.py](../../../scripts/analyze_la_sync.py), [select_ecg_timebase.py](../../../scripts/select_ecg_timebase.py), [test_la_sync.py](../../../tests/test_la_sync.py), [test_ecg_segmented_timebase.py](../../../tests/test_ecg_segmented_timebase.py) |
| 6 | C2 và M6 | Huy | [sap_v1.md](../../../docs/protocol/sap_v1.md) mục 13 điểm 18–19 |
| 7 | Ứng dụng buổi đo `session-app-v1` | Huy | [session_app_spec_v0.md](../../../docs/protocol/session_app_spec_v0.md), [session_app.py](../../../scripts/session_app.py) |
| 8 | Tra y văn lần 3, câu hỏi nghiên cứu, kế hoạch bài 1 | Huy | [literature_update_2026-10-29.md](../../../docs/literature/literature_update_2026-10-29.md), [research_questions_v0.1.md](../../../docs/research_questions_v0.1.md), [PAPER1_PUBLIC_DATA_16W.md](../../../docs/plans/PAPER1_PUBLIC_DATA_16W.md) |
| 9 | Bản nháp đơn CAS-BP, đề cương | Huy | [cas_bp_access_request.md](../../../docs/literature/cas_bp_access_request.md) |
| 10 | Điều khoản DUA Aurora-BP theo văn bản gốc | Huy | [aurora_bp_access_and_variables.md](../../../docs/literature/aurora_bp_access_and_variables.md) mục 2, 7 |
| 11 | Báo cáo Tuần 10, kế hoạch Tuần 11, 12 | Huy | [week_10](../week_10/README.md), [WEEK_11.md](../../../docs/plans/WEEK_11.md), [WEEK_12.md](../../../docs/plans/WEEK_12.md) |

## 5. Tóm tắt các nội dung chuyên môn chính

### 5.1. Dải ADC ở cổ tay

Chốt tạm 2026-12-03 `SPO2_ADC_RGE` = 3 (16 384 nA) cho pilot, cũng là mặc định của firmware. Lần chạy 5
lệch quy trình ghi trước ở nhiều điểm: LA dời lên cẳng tay, bỏ nghỉ 10 phút, 4 096 nA đo tối 02/12 còn
phần còn lại sáng 03/12, hai người chấm tự động thay cho một người. C1 lặp đạt với đúng mã LED ban đầu
nhưng C1 ban đầu lỗi kỹ thuật, nên **độ ổn định chưa đánh giá được**. Kiểm lại trên nhiều cổ tay ở
pilot; ca không đạt vẫn tính vào mẫu số.

### 5.2. Đo đồng bộ ECG–PPG (G2 trên bàn)

| Lượt | Kết quả |
| --- | --- |
| Thăm dò, khởi động nguội (mục 12.10) | A1, A2, A3, A10 đạt; offset 30,16 ms (chẩn đoán, chưa chấm A4) |
| Chạy thử bộ ghi 120 phút có tải (mục 12.11) | Tiêu chí của lượt chạy thử đạt; A11 "không đánh giá được" vì A9 trượt ở khối tải cao |
| Loạt xác nhận ngày 1, năm lượt 10 phút (mục 12.12) | Cả năm đạt A1–A4, A9, A10, gán khung (0 bất định, 0 lệch); năm offset trong 30,053–30,212 ms |
| A6 chạy pin 72 phút (mục 12.13) | **"Không đánh giá được":** A3 của ECG 469 µs > 200 µs (tốc độ ECG đổi khoảng 0,85 ppm trong 30 phút đầu khi khởi động nguội) và 1 xung rung D1 |

Hệ quả: trục ECG đường thẳng (chốt 2026-11-26) không dùng được cho buổi đo thật vốn khởi động nguội và
dài tới 120 phút. Sửa đổi 2026-12-06 chuyển ECG sang trục theo đoạn, chọn giữa 300 s và 60 s trên một
lượt riêng ≥ 2 400 s, rồi áp một cặp mô hình cho cả loạt. Năm lượt ngày 1 phân tích lại bằng cặp được
chọn là bằng chứng hồi cứu; báo kèm kết quả theo cặp cũ. Phép đo chỉ cho thời điểm phát sáng tại D1,
nên PAT tuyệt đối vẫn chưa kiểm chứng; kết luận chỉ dùng cho ΔPAT giữa các phiên.

### 5.3. Bài 1 trên dữ liệu công khai

- Hai bài: bài 1 trên Aurora-BP và CAS-BP, bài 2 trên thiết bị của nhóm; hai nghiên cứu không trộn dữ
  liệu.
- DUA Aurora-BP cấm kết hợp với nguồn dữ liệu khác, cấm dùng để xây phần mềm chẩn đoán; chỉ PI và người
  dưới sự giám sát trực tiếp được dùng. Văn bản không có khối chữ ký: tải là chấp nhận. Vì vậy chưa tải
  trước khi thầy đồng ý chịu trách nhiệm.
- Đơn CAS-BP cần thầy đứng tên PI, ký và gửi từ email cơ quan trước 11/12.

## 6. Kết quả kiểm tra kỹ thuật

### 6.1. Kiểm tra toàn repo

Chạy ngày 2026-12-06 trên commit cuối Tuần 11 (`47ce577`; cây làm việc chỉ khác ở tài liệu):

- `ruff check .`: **1 lỗi** F841 ở `software/device/la_sync.py` dòng 811 (biến `analysed` gán mà không
  dùng). Đã sửa ngày 2026-12-06 (bỏ dòng thừa); sau khi sửa `ruff check .` sạch, `tests/test_la_sync.py`,
  `tests/test_ecg_segmented_timebase.py`, `tests/test_sync_analysis.py` 86 đạt.
- `pytest -q`: 1.537 đạt, 254 bỏ qua (không đặt trình dịch C). Chạy lại riêng `tests/test_firmware_*.py`
  với `CC` là `ziglang cc`: 277 đạt.
- `scripts/check_environment.py` và `pip check` đạt.

### 6.2. Bring-up và đo đồng bộ

| Hạng mục | Kết quả |
| --- | --- |
| Dải ADC cổ tay | Chốt tạm 16 384 nA; độ ổn định chưa đánh giá |
| Firmware đóng băng | `d4da796`: bản nghiên cứu ELF `f206d7fa…`, bản đo đồng bộ `8a5d9633…` |
| ECG đeo bo cổ tay | LA ở cẳng tay: 7/8 đoạn 15 s tốt; chưa kiểm ba vạch dây |
| Đo đồng bộ | Ngày 1: 5/5 lượt đạt; A6: "không đánh giá được"; còn ngày 2, A5, A6, A11 |

## 7. Mốc đóng Tuần 11 và việc chuyển sang Tuần 12

Đánh giá ngày 2026-12-06 theo mục "Mốc đóng tuần" của
[kế hoạch Tuần 11](../../../docs/plans/WEEK_11.md).

| Mốc | Trạng thái | Người xử lý | Chuyển sang |
| --- | --- | --- | --- |
| Bo cổ tay cách điện, ECG ổn khi đeo | **Chưa đạt:** một lớp băng; LA dời lên cẳng tay; chưa đo bằng đồng hồ, chưa kiểm ba vạch dây | Đức Anh, Huy | Tuần 12 |
| Dải ADC đã chọn, firmware đóng băng | **Đạt** (chốt tạm 16 384 nA; `d4da796`) | Huy | Pilot: kiểm lại trên nhiều cổ tay |
| G2 đạt hoặc có ngày lùi ghi rõ | **Chưa đạt; lùi** (chốt 2026-12-06): mục tiêu mới 13/12, hạn cuối giữ 27/12 | Đức Anh, Huy | Tuần 12 |
| C2 và M6 đã quyết | **Đạt** (03/12) | Huy | — |
| Email báo thầy, bản nháp đơn CAS-BP | **Bản nháp đơn có** (chờ thầy duyệt, chưa gửi). Email báo thầy: kho mã chưa có bằng chứng đã gửi hay thầy đã trả lời | Huy | Tuần 12: thầy ký, gửi trước 11/12 |
| Ghi chú DUA Aurora-BP | **Đạt** (đọc văn bản gốc 06/12) | Huy | Tuần 12: Cổng A 11/12 |
| BU mục 8 còn lại | **Chưa:** thông mạch cáp, dòng 5 V (chưa có USB tester), sườn SCL/SCK, `PPG_RDY` ba khe, che sáng | Đức Anh | Tuần 12 |
| Máy đo huyết áp | **Chưa** ghi model | Đức Anh, Huy | Tuần 12 |
| Đọc toàn văn CAS-BP, N44, N46 | **Chưa** (việc "nếu còn thời gian") | Huy | Tuần 12 |

**Lùi G2 (chốt 2026-12-06).** Việc còn lại đều là các lượt đo trên bàn đã có quy trình, firmware và
công cụ phân tích: lượt chọn trục ECG, năm lượt ngày 2 (ngày UTC khác ngày 1), A5, chạy lại A6 chạy
pin, lượt A11 chạy pin. Mục tiêu mới **13/12** (cuối Tuần 12); hạn cuối giữ **27/12**. G2 đạt trước
13/12 thì Cổng B của bài 1 (khóa SAP 27/12) giữ nguyên; G2 trượt qua 13/12 thì áp quy tắc của kế
hoạch bài 1: SAP được lùi tới 03/01, các cổng sau giữ nguyên.
