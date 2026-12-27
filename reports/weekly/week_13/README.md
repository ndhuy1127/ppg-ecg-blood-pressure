# Báo cáo tiến độ Tuần 13

## 1. Tóm tắt công việc của tuần (mục tiêu)

Theo [kế hoạch Tuần 13](../../../docs/plans/WEEK_13.md) (14/12–20/12/2026), chuẩn bị Cổng B của bài 1
(duyệt muộn nhất 25/12, khóa 27/12):

1. Điền các mục "điền trước Cổng B" của SAP bài 1 (mục 13) trên nhóm phát triển.
2. Foot v1 đủ mục để duyệt.
3. Bộ đọc Aurora-BP có che nhãn và module dùng chung.
4. Ghi cổ tay khi đeo dây velcro và chọn máy đo huyết áp cho bài 2.

Không đo huyết áp, không mở nhãn. Chỉ đọc tài liệu và cấu trúc file của Aurora-BP.

## 2. Thành viên phụ trách và phân công công việc

| Thành viên | Công việc Tuần 13 |
| --- | --- |
| Đức Anh | Xác nhận lượt diễn tập 08/12 (dây velcro, mốc giờ, nhiễu ở 165–340 s); ghi lặp có kiểm soát trên cổ tay khi đeo dây velcro (cùng Huy); máy đo huyết áp (cùng Huy) |
| Linh | Bộ đọc Aurora-BP có che nhãn và test; rà soát SAP bài 1 (Tuần 14) |
| Huy | SAP bài 1 mục 13; foot v1; module dùng chung; mô tả định dạng CAS-BP; báo cáo Tuần 13 |

## 3. Tóm tắt công việc đã hoàn thành của từng người

### Đức Anh

- **Xác nhận lượt diễn tập 08/12** (ac8b04f, 2026-12-20; báo cáo bring-up mục 12.21): lượt đó có đeo
  dây velcro; các mốc 15:32–15:37 khớp lúc thao tác thật nhưng lấy theo đồng hồ kịch bản; nhiễu
  165–340 s do cử động tay và chỉnh dây đeo, điện cực khi thử mã LED 127.
- **Ghi lặp có kiểm soát trên cổ tay khi đeo dây velcro** (ghi 2026-12-17; f1c5799, ac8b04f; mục
  12.22): 11 phút 37 giây, sáu mốc bấm đúng lúc thao tác, không có khoảng hở sau mốc 1; có bảng kết
  quả theo từng mốc và script tái lập kèm test. Lượt này chưa dùng cho foot v1: không có cửa sổ đeo
  chuẩn sạch, siết luôn đứng trước nới, LED chỉnh một bước và chưa ghi `ppg_led_lock`, không có log
  pin. Phần ghi bổ sung chuyển sang Tuần 14.
- Máy đo huyết áp: chưa chốt model.

### Linh

- **Bộ đọc Aurora-BP có che nhãn** (76f6039, 2026-12-19): đọc thẳng từ zip; cấu trúc người → lần khám
  → lần đo; kiểm kê có SHA-256; chặn người ngoài nhóm phát triển trước Cổng B; test chỉ dùng dữ liệu
  tổng hợp. Sửa tiếp ở Tuần 14, ngày 21/12 và 24/12 (26ddbbf, ad2ab02).
- **Xử lý tín hiệu và đặc trưng Aurora-BP theo P1–P12** (57f1350, 2026-12-19), có test.
- **Rà soát độc lập SAP bài 1 và foot v1** (40c64c9, 2026-12-19): nêu 7 điểm, ghi ở
  [biên bản](../../../docs/meetings/week_14_review_sap_paper1_va_foot_v1.md); xử lý xong 2026-12-20.

### Huy

- **SAP bài 1, mục 5 và 7** (b2cc85f, viết 2026-12-13): bảng tham số P1–P12 của quy trình chỉnh
  (chỉ P3 mốc R và P5 ngưỡng chân sóng chỉnh được), sáu cấu hình theo thứ tự, tiêu chí chấp nhận,
  cách lấy mẫu nhịp và đánh dấu; cửa sổ Aurora-BP [50; 110) s theo đầu file; giá trị đăng ký của mô
  phỏng sai lầm loại I (seed, bộ sinh, γ theo cấu trúc nhãn, lưới c và k, quy tắc kẹp biên).
- **Foot v1 cho bài 1** (b2cc85f): đủ mục để duyệt. Danh sách phần chỉnh/phần giữ lại tạo và hash
  2026-12-17 (0c72e08): dao động kế 14/14 người, nghe tim 17/17 người; đầu vào khớp SHA-256 của nhóm
  phát triển.
- **Lần cuff đo lại** (0c72e08, 2026-12-17): không có nhóm hàng trùng (`pid`, `phase`,
  `measurement`) ở cả hai giao thức (27 633 và 11 597 hàng); không loại hàng nào, nêu là giới hạn.
- **Module dùng chung** (b2cc85f): `paper1_models` (chia fold, Ridge, mô hình chỉ ΔPAT, học chéo
  lồng, chặn nạp hai bộ trong một lần chạy), 15 test.
- **SAP mục 2, 3.2, 5, 7, 8, 13** (0a1f1ea, 2026-12-17): định dạng file đếm và file mức quyết định
  của hai pha mở nhãn; cách kiểm lần cuff đo lại; sửa các câu cũ của mục 5 cho khớp P3–P11; tập
  nguồn của người mô phỏng xét chỉ theo tín hiệu, cấu trúc ở n thật lấy từ file đếm; bộ seed xác
  nhận luôn chạy ở n thật để họ lặp lại tính trên giá trị đã lưu; thiết kế khả năng phát hiện theo
  tỷ lệ giữ cặp (kết quả ở Cổng C); tách yêu cầu bộ đọc trước Cổng B và trước Cổng C.
- Mô tả định dạng CAS-BP cần có (7be43b6, 2026-12-13).

## 4. Danh mục sản phẩm đầu ra và đường dẫn

| STT | Sản phẩm | Người làm | Đường dẫn |
| --- | --- | --- | --- |
| 1 | SAP bài 1: quy trình chỉnh, tham số P1–P12, mô phỏng sai lầm loại I, hai file mở nhãn, khả năng phát hiện | Huy | [sap_paper1_v0.md](../../../docs/protocol/sap_paper1_v0.md) mục 2, 3.2, 5, 7, 8, 13 |
| 2 | Mô hình bài 1 | Huy | [paper1_models.py](../../../software/evaluation/paper1_models.py), [test_paper1_models.py](../../../tests/test_paper1_models.py) |
| 3 | Kế hoạch bài 1: độ nhạy khả năng phát hiện, lịch xem tỷ lệ PAT, lần cuff đo lại | Huy | [PAPER1_PUBLIC_DATA_16W.md](../../../docs/plans/PAPER1_PUBLIC_DATA_16W.md) mục 7.4 |
| 4 | Bộ đọc Aurora-BP có che nhãn và test | Linh | [aurora_bp.py](../../../software/data_io/aurora_bp.py), [paper1_guard.py](../../../software/data_io/paper1_guard.py), [test_aurora_bp_reader.py](../../../tests/test_aurora_bp_reader.py) |
| 5 | Xử lý tín hiệu và đặc trưng Aurora-BP | Linh | [paper1_aurora.py](../../../software/feature_extraction/paper1_aurora.py), [test_paper1_aurora_features.py](../../../tests/test_paper1_aurora_features.py) |
| 6 | Biên bản rà soát SAP bài 1 và foot v1 | Linh | [week_14_review_sap_paper1_va_foot_v1.md](../../../docs/meetings/week_14_review_sap_paper1_va_foot_v1.md) |
| 7 | Xác nhận lượt diễn tập 08/12; ghi lặp có kiểm soát trên cổ tay | Đức Anh | [báo cáo bring-up](../../../hardware/test_reports/2026-11-20_v1_bringup.md) mục 12.21, 12.22 |
| 8 | Script tính bảng ghi lặp trên cổ tay và test | Đức Anh | [wrist_repeatability_test.py](../../../scripts/wrist_repeatability_test.py), [test_wrist_repeatability_test.py](../../../tests/test_wrist_repeatability_test.py) |
| 9 | Báo cáo Tuần 13 | Huy | [week_13](README.md) |

## 5. Tóm tắt các nội dung chuyên môn chính

### 5.1. Việc nào phải xong trước Cổng B (chốt 2026-12-17)

Cổng B khóa *quy trình* chỉnh, không khóa giá trị. Các phép đo trên dạng sóng của nhóm phát triển
(độ dài file và đổi tư thế theo P10, hướng PPG theo P11, tỷ lệ bản ghi dưới 2k nhịp, đối chiếu R với
đánh dấu tay) thuộc quy trình chỉnh trên phần chỉnh, làm sau Cổng B và trước lần chạy thử đầu tiên
trên người được chấm. Trước Cổng B:

1. ~~tạo và hash danh sách phần chỉnh/phần giữ lại (seed_tune = 20261213)~~ xong 2026-12-17;
2. ~~đếm hàng trùng (`pid`, `phase`, `measurement`) để tìm lần cuff đo lại~~ xong 2026-12-17, không
   có hàng trùng;
3. ~~mã bộ đọc chặn người được chấm, có test (SAP mục 5, quy trình chỉnh điều 1)~~ xong 2026-12-19,
   sửa tới 2026-12-24;
4. bản kê Cổng B lúc khóa: còn.

### 5.2. Hai file của lần mở nhãn (SAP mục 2)

- *File đếm*: mọi mã ngoài nhóm phát triển, fold ngoài, số hàng chấm dùng được từng ngày; không có
  cờ mốc, nhãn hay lý do mất. Là dữ liệu mức bản ghi, chỉ SHA-256 lên OSF.
- *File mức quyết định*: kết quả kiểm sai lầm loại I ở n thật và mức quyết định; đăng nguyên file lên
  OSF, lưu ngoài cây code đã khóa. Lệch hash hay nội dung thì pha phân tích dừng toàn bộ.

### 5.3. Khả năng phát hiện theo tỷ lệ giữ cặp

Thiết kế khóa ở Cổng B, chạy và đăng ở Cổng C cùng kiểm sai lầm loại I. Mẫu số chính là 501 người có
cặp theo cấu trúc file (phân tích chính không lọc theo `optical_quality`), 224 là kịch bản phụ; lưới
tỷ lệ giữ 0,5–0,9; báo lực tại θ = −δ và −2δ.

## 6. Kết quả kiểm tra kỹ thuật

Chạy ngày 2026-12-17 trên `b2cc85f` (các commit sau chỉ sửa tài liệu):

- `ruff check .`: sạch.
- `pytest -q`: 1.623 đạt, 254 bỏ qua.
- `scripts/check_environment.py` và `pip check` đạt.

Chạy lại ngày 2026-12-24 trên `6096c03` (`develop`, đã có phần của Đức Anh và Linh):

- `ruff check .`: sạch.
- `pytest -q`: 1.667 đạt, 254 bỏ qua vì chưa đặt trình biên dịch C; 19 file test firmware chạy riêng
  với trình biên dịch: 277 đạt.
- `scripts/check_environment.py` và `pip check` đạt.

## 7. Mốc đóng Tuần 13 và việc chuyển sang Tuần 14

Đánh giá ngày 2026-12-17, cập nhật 2026-12-24 phần của Đức Anh và Linh, theo mục "Mốc đóng tuần" của
[kế hoạch Tuần 13](../../../docs/plans/WEEK_13.md).

| Mốc | Trạng thái | Người xử lý | Chuyển sang |
| --- | --- | --- | --- |
| SAP bài 1 mục 13 điền đủ hoặc ghi rõ phần còn lại | **Đạt**. Ngoài phần của Huy: bộ đọc chặn người được chấm xong 2026-12-19; CAS-BP chờ thư trả lời | Huy | Linh rà soát xong 2026-12-19, 7 điểm xử lý xong 2026-12-20; duyệt trước 25/12 |
| Foot v1 đủ mục để duyệt | **Đạt** (danh sách phần chỉnh/phần giữ lại có SHA-256) | Huy | Duyệt trước 25/12 |
| Bộ đọc Aurora-BP có che nhãn và test | **Đạt** (76f6039, 2026-12-19; bản sửa vào `develop` 2026-12-24) | Linh | — |
| Ghi lặp có kiểm soát khi đeo dây | **Đạt một phần**: đã ghi 2026-12-17 (bring-up mục 12.22), chưa đủ điều kiện để dùng cho foot v1 | Đức Anh, Huy | Tuần 14: ghi bổ sung |
| Tên model máy đo huyết áp | **Chưa** (từ Tuần 12) | Đức Anh, Huy | Tuần 14 |
| Báo cáo Tuần 13 | **Đạt** | Huy | — |
