# Rà soát độc lập SAP bài 1 và Foot v1 trước Cổng B (Tuần 14)

- **Ngày rà soát:** 2026-12-19
- **Người rà soát:** Linh
- **Tài liệu được rà soát (nhánh `origin/dev/huy`, cập nhật 2026-12-17):**
  - `docs/protocol/sap_paper1_v0.md` (commit `5a0a533`, `5b17ad0`, `5bdf8e5`)
  - `docs/protocol/device_ppg_foot_definition_v1.md` (commit `5bdf8e5`)
- **Mục tiêu:** Chốt các điểm còn mơ hồ về mặt kỹ thuật trước hạn duyệt `foot v1` (**25/12/2026**) và khóa Cổng B / đăng ký OSF (**27/12/2026**). Không đọc giá trị huyết áp hay dạng sóng ngoài nhóm phát triển.

---

## 1. Đánh giá tổng quan

Bản cập nhật ngày 17/12 đã điền đủ mục 13 cho phần khóa trước Cổng B:

- Cơ chế che nhãn hai pha mở nhãn (`paper1-unmask-counts-v1` và `paper1-decision-level-v1`), khóa `HEAD == code_commit`, cây sạch, và nguyên tắc tách quy trình chỉnh khỏi giá trị khóa là chặt chẽ và triển khai được.
- Bảng tham số P1–P12 và thứ tự 6 cấu hình C0–C5 (chỉ chỉnh P3 và P5) rõ ràng, tránh tối ưu theo huyết áp hay ΔPAT.
- Định nghĩa mục 3 của `device_ppg_foot_definition_v1.md` (thứ tự trạng thái, mức B tại điểm bắt đầu sườn đã nối, luật nối 10 ms / 2 %) khớp với bản cài `fiducials.feet_after_r`.

Dưới đây là **7 điểm kỹ thuật** đề xuất làm rõ trước khi khóa Cổng B.

---

## 2. Danh sách 7 điểm rà soát chi tiết

### 2.1. P11 (`Hướng PPG`) và nguyên tắc mô hình PPG-only độc lập với ECG (SAP mục 5)

- **Quan sát:** Nhánh chính của P11 (nếu ≥ 90 % bản ghi rõ hướng trên phần chỉnh cùng dấu `s` thì khóa một dấu chung cho cả bộ) giữ nguyên tính độc lập giữa nhánh PPG-only và ECG trên tập chấm. Tuy nhiên, nhánh dự phòng ghi *"không thì áp `s` từng bản ghi, bản ghi không rõ hướng không tính PAT và đặc trưng PPG"*, trong khi dấu `s` từng bản ghi lại tính từ nhịp trung vị PPG **căn theo đỉnh R của ECG**.
- **Hệ quả:** Nếu rơi vào nhánh dự phòng, đặc trưng PPG của từng bản ghi sẽ phụ thuộc ECG; bản ghi mất/hỏng ECG cũng mất đặc trưng PPG, mâu thuẫn với quy tắc *"Đặc trưng PPG không phụ thuộc ECG"* ngay bên dưới và ảnh hưởng mẫu số độ phủ của endpoint 9.
- **Đề xuất:** Ghi rõ nhánh dự phòng dùng quy tắc chỉ dựa trên PPG (ví dụ so độ dốc dương/âm lớn nhất trên chính PPG đã lọc, không căn theo R) hoặc nêu rõ nếu `< 90 %` thì không dùng quy tắc căn theo R cho nhánh PPG-only (chỉ chặn PAT và ghi vào bảng sai lệch).

### 2.2. P8 (`2k = 20` nhịp) lấn át P9 (`N_min = 10` nhịp) đối với PAT (SAP mục 5)

- **Quan sát:** P9 cố định `N_min = 10` nhịp hợp lệ (sau khoảng và MAD). Tuy nhiên P8 quy định bản ghi có ít hơn `2k = 20` nhịp hợp lệ thì không xét được bước nhảy và **không tính PAT**.
- **Hệ quả:** Đối với PAT, ngưỡng tối thiểu thực tế luôn là `max(N_min, 2k) = 20`, còn `N_min = 10` chỉ còn tác dụng cho từng đặc trưng PPG. Ngoài ra, chưa ghi rõ P8 áp cho riêng Aurora-BP (do hai chip ADC) hay cho cả CAS-BP.
- **Đề xuất:** Ghi rõ ngưỡng tối thiểu thực tế của PAT là 20 nhịp khi áp P8, và xác nhận phạm vi áp dụng của P8 đối với CAS-BP.

### 2.3. Đoạn đệm lọc cho P1/P2 trên cửa sổ P10 `[50; 110) s` và tham số `edge_s` (SAP mục 5 & Foot v1 mục 3)

- **Quan sát:** `device_ppg_foot_definition_v1.md` mục 3 nhấn mạnh lọc zero-phase trên tối đa 5 s trước cửa sổ rồi cắt (không dùng mẫu sau cuối cửa sổ) để tránh lệch chân sóng tới 1,2 ms ở mép và tránh lọc tràn sang đoạn bơm cuff; đồng thời `fiducials.feet_after_r` dùng `config.edge_s` để gắn nhãn `edge` ở đầu cửa sổ. Trong bảng P1–P12 của SAP bài 1 chưa ghi rõ lọc P1/P2 chạy trên `[45; 110) s` hay `[50; 110) s` và giá trị `edge_s` dùng cho bài 1 (ví dụ `0,1 s`).
- **Đề xuất:** Khóa rõ trong bảng P1–P12: lọc trên `[45; 110) s` rồi cắt về `[50; 110) s` (không lấy mẫu sau `110 s`, nếu thiếu đoạn trước 50 s thì đệm tới đầu file) và ghi tường minh `edge_s`.

### 2.4. P12 (`Cột t` trong `[1,98; 2,02] ms`, *"không làm tròn"*) và sai số `float64` (SAP mục 5)

- **Quan sát:** P12 chưa nêu rõ đơn vị của cột `t` trong file sóng Aurora-BP (giây hay mili-giây). Nếu cột `t` ở đơn vị giây và đọc bằng `float64`, hiệu hai số cách nhau đúng `0,00202 s` có thể lớn hơn `0,00202` do biểu diễn nhị phân (ví dụ `100.00202 - 100.00000 = 0.002020000000000005 > 0.00202`).
- **Đề xuất:** Ghi rõ đơn vị cột `t` và cho phép dung sai số học `1e-9 s` (tương tự `BOUNDARY_TOL_MS = 1e-6 ms` đã dùng ở `pat_validity.py` và `fiducials.feet_after_r`).

### 2.5. Miền rút `t_start ∈ [50; 100) s` của mẫu đánh dấu 10 nhịp (SAP mục 5)

- **Quan sát:** Mẫu đánh dấu lấy từ `t_start` đều trong `[50; 100) s` tới R thứ 10 hoặc tới `110 s`. Ở người có nhịp tim nghỉ 50–55 nhịp/phút (RR ≈ 1,1–1,2 s), nếu `t_start` gần `100 s` thì đoạn `[t_start; 110) s` chỉ chứa 8–9 nhịp R, trong khi tiêu chí R ghi *"≥ 8 trong 10 nhịp cùng sóng"*.
- **Đề xuất:** Rút `t_start` trong `[50; 95) s` (hoặc ghi quy tắc `≥ 80 %` số nhịp đánh dấu khi đoạn bị cắt tại `110 s` có dưới 10 nhịp).

### 2.6. Chốt bộ tên khóa JSON của hai file mở nhãn (SAP mục 2)

- **Quan sát:** Mục 2 đã mô tả đầy đủ nội dung của `paper1-unmask-counts-v1` và `paper1-decision-level-v1`, nhưng chưa liệt kê bộ tên khóa JSON cụ thể và chưa nêu rõ kiểm sai lầm loại I của Aurora-BP chỉ đọc khối `oscillometric` từ file đếm (trong khi file đếm chứa cả hai giao thức).
- **Đề xuất:** Khóa bộ tên khóa khớp với bản cài đã đẩy trên `develop` (`software/data_io/paper1_guard.py`, `software/data_io/aurora_bp.py`):
  - `paper1-unmask-counts-v1`: `schema_version`, `dataset`, `gate_c_manifest_sha256`, `git_commit`, `protocols` (`{protocol: [{pid, outer_fold, scored_rows_by_day}]}`).
  - `paper1-decision-level-v1`: `schema_version`, `dataset`, `counts_file_sha256`, `gate_c_manifest_sha256`, `git_commit`, `status` (`nominal` | `alpha_prime` | `descriptive_only`), `alpha_one_sided`, `holm_levels`.

### 2.7. Tách trạng thái duyệt `device_ppg_foot_definition_v1.md` giữa Bài 1 và Bài 2

- **Quan sát:** Phần đầu `device_ppg_foot_definition_v1.md` hiện vẫn ghi toàn bộ tài liệu là *"bản nháp, chưa khóa"* (chờ loạt ghi dây velcro trên thiết bị Bài 2), trong khi Bài 1 cần duyệt trước 25/12 để làm điều kiện Cổng B.
- **Đề xuất:** Bổ sung dòng trạng thái tách rõ: mục 3 (định nghĩa sườn lên, điểm A, mức B, thứ tự trạng thái, luật nối 10 ms / 2 %) và lưới P5 được **duyệt để khóa cho Bài 1 ở Cổng B**; các ngưỡng mặc định riêng cho dữ liệu cổ tay thiết bị Bài 2 vẫn giữ trạng thái nháp cho tới khi xong loạt ghi có kiểm soát.

---

## 3. Kết luận rà soát của Linh

- **Bộ đọc Aurora-BP có che nhãn (điều kiện Cổng B):** đã cài xong, kiểm thử 13 test (gồm giá trị cấm tổng hợp, dòng hỏng, ngoại lệ sạch, chặn mã ngoài nhóm phát triển ở cả 3 giai đoạn, đọc thẳng ZIP, kiểm kê SHA-256, bản kê Cổng B/C) và đẩy lên `develop` (commit `76f6039`).
- **Duyệt `foot v1` và SAP bài 1 cho Cổng B:** đồng ý nguyên tắc với bản cập nhật ngày 17/12; sau khi Huy xử lý/phản hồi 7 điểm kỹ thuật ở mục 2, Linh xác nhận duyệt trước hạn **25/12/2026**.
