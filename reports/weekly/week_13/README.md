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

- Chưa có commit hay bản ghi mới trong tuần (thư mục `runs/` không có bản ghi sau 11/12). Lượt diễn
  tập 08/12 chưa có phần xác nhận ở bring-up mục 12.21.

### Linh

- Chưa có commit trong tuần (`dev/ngoclinh` dừng ở 19/11). Bộ đọc Aurora-BP có che nhãn chưa có.

### Huy

- **SAP bài 1, mục 5 và 7** (5bdf8e5, viết 2026-12-13): bảng tham số P1–P12 của quy trình chỉnh
  (chỉ P3 mốc R và P5 ngưỡng chân sóng chỉnh được), sáu cấu hình theo thứ tự, tiêu chí chấp nhận,
  cách lấy mẫu nhịp và đánh dấu; cửa sổ Aurora-BP [50; 110) s theo đầu file; giá trị đăng ký của mô
  phỏng sai lầm loại I (seed, bộ sinh, γ theo cấu trúc nhãn, lưới c và k, quy tắc kẹp biên).
- **Foot v1 cho bài 1** (5bdf8e5): đủ mục để duyệt. Danh sách phần chỉnh/phần giữ lại tạo và hash
  2026-12-17 (5b17ad0): dao động kế 14/14 người, nghe tim 17/17 người; đầu vào khớp SHA-256 của nhóm
  phát triển.
- **Lần cuff đo lại** (5b17ad0, 2026-12-17): không có nhóm hàng trùng (`pid`, `phase`,
  `measurement`) ở cả hai giao thức (27 633 và 11 597 hàng); không loại hàng nào, nêu là giới hạn.
- **Module dùng chung** (5bdf8e5): `paper1_models` (chia fold, Ridge, mô hình chỉ ΔPAT, học chéo
  lồng, chặn nạp hai bộ trong một lần chạy), 15 test.
- **SAP mục 2, 3.2, 5, 7, 8, 13** (5a0a533, 2026-12-17): định dạng file đếm và file mức quyết định
  của hai pha mở nhãn; cách kiểm lần cuff đo lại; sửa các câu cũ của mục 5 cho khớp P3–P11; tập
  nguồn của người mô phỏng xét chỉ theo tín hiệu, cấu trúc ở n thật lấy từ file đếm; bộ seed xác
  nhận luôn chạy ở n thật để họ lặp lại tính trên giá trị đã lưu; thiết kế khả năng phát hiện theo
  tỷ lệ giữ cặp (kết quả ở Cổng C); tách yêu cầu bộ đọc trước Cổng B và trước Cổng C.
- Mô tả định dạng CAS-BP cần có (3db3f44, 2026-12-13).

## 4. Danh mục sản phẩm đầu ra và đường dẫn

| STT | Sản phẩm | Người làm | Đường dẫn |
| --- | --- | --- | --- |
| 1 | SAP bài 1: quy trình chỉnh, tham số P1–P12, mô phỏng sai lầm loại I, hai file mở nhãn, khả năng phát hiện | Huy | [sap_paper1_v0.md](../../../docs/protocol/sap_paper1_v0.md) mục 2, 3.2, 5, 7, 8, 13 |
| 2 | Mô hình bài 1 | Huy | [paper1_models.py](../../../software/evaluation/paper1_models.py), [test_paper1_models.py](../../../tests/test_paper1_models.py) |
| 3 | Kế hoạch bài 1: độ nhạy khả năng phát hiện, lịch xem tỷ lệ PAT, lần cuff đo lại | Huy | [PAPER1_PUBLIC_DATA_16W.md](../../../docs/plans/PAPER1_PUBLIC_DATA_16W.md) mục 7.4 |
| 4 | Báo cáo Tuần 13 | Huy | [week_13](README.md) |

## 5. Tóm tắt các nội dung chuyên môn chính

### 5.1. Việc nào phải xong trước Cổng B (chốt 2026-12-17)

Cổng B khóa *quy trình* chỉnh, không khóa giá trị. Các phép đo trên dạng sóng của nhóm phát triển
(độ dài file và đổi tư thế theo P10, hướng PPG theo P11, tỷ lệ bản ghi dưới 2k nhịp, đối chiếu R với
đánh dấu tay) thuộc quy trình chỉnh trên phần chỉnh, làm sau Cổng B và trước lần chạy thử đầu tiên
trên người được chấm. Trước Cổng B:

1. ~~tạo và hash danh sách phần chỉnh/phần giữ lại (seed_tune = 20261213)~~ xong 2026-12-17;
2. ~~đếm hàng trùng (`pid`, `phase`, `measurement`) để tìm lần cuff đo lại~~ xong 2026-12-17, không
   có hàng trùng;
3. mã bộ đọc chặn người được chấm, có test (SAP mục 5, quy trình chỉnh điều 1): còn;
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

Chạy ngày 2026-12-17 trên `5bdf8e5` (các commit sau chỉ sửa tài liệu):

- `ruff check .`: sạch.
- `pytest -q`: 1.623 đạt, 254 bỏ qua.
- `scripts/check_environment.py` và `pip check` đạt.

## 7. Mốc đóng Tuần 13 và việc chuyển sang Tuần 14

Đánh giá ngày 2026-12-17 theo mục "Mốc đóng tuần" của [kế hoạch Tuần 13](../../../docs/plans/WEEK_13.md).

| Mốc | Trạng thái | Người xử lý | Chuyển sang |
| --- | --- | --- | --- |
| SAP bài 1 mục 13 điền đủ hoặc ghi rõ phần còn lại | **Đạt**. Còn ngoài phần của Huy: bộ đọc chặn người được chấm; CAS-BP chờ thư trả lời | Huy | Tuần 14: rà soát SAP cùng Linh |
| Foot v1 đủ mục để duyệt | **Đạt** (danh sách phần chỉnh/phần giữ lại có SHA-256) | Huy | Duyệt trước 25/12 |
| Bộ đọc Aurora-BP có che nhãn và test | **Chưa**; là điều kiện của Cổng B | Linh | Tuần 14, trước 25/12 |
| Ghi lặp có kiểm soát khi đeo dây | **Chưa** | Đức Anh, Huy | Tuần 14 |
| Tên model máy đo huyết áp | **Chưa** (từ Tuần 12) | Đức Anh, Huy | Tuần 14 |
| Báo cáo Tuần 13 | **Đạt** | Huy | — |
