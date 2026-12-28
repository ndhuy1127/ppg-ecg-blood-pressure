# Rà soát độc lập SAP bài 1 và Foot v1 trước Cổng B (Tuần 14)

- **Ngày rà soát:** 2026-12-19
- **Người rà soát:** Linh
- **Tài liệu được rà soát (nhánh `origin/dev/huy`, cập nhật 2026-12-17):**
  - `docs/protocol/sap_paper1_v0.md` (commit `0a1f1ea`, `0c72e08`, `b2cc85f`)
  - `docs/protocol/device_ppg_foot_definition_v1.md` (commit `b2cc85f`)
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

## 3. Đối chiếu phản hồi 20/12 (commit `6243342`), bảng kiểm Cổng B và xác nhận duyệt (2026-12-21)

### 3.1. Đối chiếu 7 điểm rà soát trên `origin/develop` (`6243342`, cập nhật 2026-12-20)

| Điểm | Nội dung rà soát 19/12 | Kết quả kiểm tra trên bản 20/12 (`6243342`) | Trạng thái |
| --- | --- | --- | --- |
| 2.1 | P11 bước dự phòng căn theo R làm PPG-only phụ thuộc ECG | Đã chốt trong [SAP bài 1](../protocol/sap_paper1_v0.md) mục 5: quyết theo bộ một lần với C0 (cần ≥ 10 bản ghi rõ hướng, ≥ 90 % đồng thuận); bước dự phòng chỉ dùng PPG (phân vị 99 và 1 của đạo hàm sai phân trung tâm PPG, không dùng R). Đã cài trong `paper1_aurora.py` | **Đạt** |
| 2.2 | P8 (`2k = 20`) lấn át P9 (`N_min = 10`) và phạm vi CAS-BP | Đã ghi rõ ngưỡng tối thiểu thực tế của PAT là `max(N_min; 2k) = 20`, báo tách hai nhóm `< N_min` và `N_min..19`, và chốt P8 áp cho cả CAS-BP với cùng `k = 10, s = 20 ms` | **Đạt** |
| 2.3 | Đoạn đệm lọc P1/P2 và `edge_s` | Đã khóa P1/P2 lọc zero-phase trên `[45; 110) s` (từ đầu file nếu thiếu 5 s) rồi cắt về `[50; 110) s`, không dùng mẫu từ `110 s`; bổ sung P13 `edge_s = 0,1 s` | **Đạt** |
| 2.4 | Đơn vị cột `t` và dung sai `float64` của P12 | Đã ghi rõ `t` tính bằng giây, dung sai tuyệt đối `10⁻⁹ s` ở hai đầu `[1,98; 2,02] ms`, kiểm trên cả file; lỗi trục `t` loại cả PAT và đặc trưng PPG | **Đạt** |
| 2.5 | Miền rút `t_start` và trường hợp bị cắt `m < 10` | Đã sửa miền rút sang `[50; 95) s`; quy tắc ghép một–một trong `15 ms`; khi `1 ≤ m < 10` cần `≥ ⌈0,8 m⌉` nhịp khớp; `m = 0` tính không đúng hướng và báo riêng | **Đạt** |
| 2.6 | Bộ tên khóa JSON của hai file mở nhãn | Đã khóa bộ tên khóa đầy đủ cho `paper1-unmask-counts-v1` (một file gộp hai giao thức Aurora-BP, `outer_fold` bắt buộc) và `paper1-decision-level-v1` (chuỗi thập phân, 192 `size_runs`, tính lại `cp_upper` và trạng thái) trong SAP mục 2 | **Đạt** |
| 2.7 | Tách trạng thái duyệt `foot v1` giữa Bài 1 và Bài 2 | Đã thêm ghi chú tách độc lập ở đầu [device_ppg_foot_definition_v1.md](../protocol/device_ppg_foot_definition_v1.md) và SAP mục 5: Bài 1 duyệt riêng mục 3 + lưới P5 trước Cổng B; Bài 2 giữ bản nháp | **Đạt** |

### 3.2. Bảng kiểm Cổng B của người thứ hai (Linh, ngày 2026-12-21)

- **Tiêu chí chấp nhận kỹ thuật (SAP mục 5):** đã khóa đủ 3 tiêu chí định lượng (≥ 95 % bản ghi đúng hướng R, trung vị sai số tuyệt đối ≤ 4 ms; ≥ 95 % nhịp đồng thuận `ok` có điểm dốc nhất trong khoảng sườn đồng thuận; độ phủ ≥ 80 % nhịp đồng thuận nhận `ok`) và mục 4 báo cáo mô tả (cận xấu nhất, tỷ lệ đồng thuận, số người đủ hai lần khám ≥ `N_min`, bootstrap cụm 10 000 lần với `seed_tune = 20261213`).
- **Cách rút mẫu nhịp & hai người đánh dấu (SAP mục 5):** `t_start ∈ [50; 95) s` khóa trước khi chạy bộ tìm, không lọc theo chất lượng; hai người độc lập (Huy, Linh) mù trước đầu ra thuật toán/PAT/BP; đồng thuận khi chồng lấp ≥ 50 % khoảng ngắn hơn (khoảng đồng thuận là phần giao). Đã cài công cụ và bộ test dữ liệu tổng hợp tại `software/evaluation/paper1_tuning.py`, `scripts/paper1_tuning_tool.py`, `tests/test_paper1_tuning.py`.
- **Mẫu số độ phủ & lưới thống kê (SAP mục 4.3, 6, 7):** mẫu số endpoint 9 độc lập ECG; lưới Ridge, 5-fold ngoài (`seed_outer = 20261209`), 3 bộ seed kiểm sai lầm loại I (`20261214`, `20261215`, `20261216`), và lưới 6 mức `α′` (`0.0225` tới `0.01`) đã ghi tường minh.
- **Kiểm `verify_gate_b_manifest` trên bản kê thử:** đã kiểm tự động qua `tests/test_aurora_bp_reader.py` (kiểm băm byte không chuẩn hóa LF cho bản kê ngoài Git, kiểm `sap_commit`, chặn sửa file hay lệch hash; từ 2026-12-24 bước kiểm commit không tắt được).
- **Đối chiếu `configs/analysis/paper1_analysis_v1.json` với SAP:** **chờ commit của Huy** (hạn T5 24/12); Linh sẽ bổ sung dòng xác nhận đối chiếu từng khóa của file config ngay khi có trên `develop`, trước hạn 25/12.

### 3.3. Kết luận rà soát và xác nhận duyệt của Linh

- **Duyệt `foot v1` cho Bài 1 (mục 3 và lưới P5):** **Linh xác nhận đồng ý duyệt** cho Cổng B Bài 1 (ngày 2026-12-21), phạm vi độc lập với trạng thái nháp của Bài 2.
- **Duyệt SAP bài 1 (bản chốt 2026-12-20, commit `6243342`):** **Linh xác nhận đồng ý** toàn bộ 7 điểm đã xử lý và các mục 2, 3, 5, 7 của SAP; chỉ còn bước đối chiếu cuối với `configs/analysis/paper1_analysis_v1.json` ngay khi Huy đẩy file trước 24/12.
- **Bộ đọc Aurora-BP, xử lý tín hiệu và công cụ chỉnh Tuần 15–16:** đã sửa xong toàn bộ nhận xét review ngày 20/12 (cả phần Trước Cổng B và Trước Cổng C) cùng công cụ đánh dấu 2 người + nhật ký cấu hình C0–C5 trên dữ liệu tổng hợp, kiểm xanh `ruff`, `pytest -q`, `check_environment.py`, `pip check` trên nhánh `dev/ngoclinh` (đưa vào `develop` qua PR).

---

## 4. Danh sách việc của bộ đọc Aurora-BP trước Cổng C (29/01/2027)

Tổng hợp các hạng mục theo review ngày 20/12 và SAP mục 2 (chốt 2026-12-20) để đưa vào báo cáo Tuần 14:

| Hạng mục (SAP mục 2 & review 20/12) | Trạng thái hiện tại (21/12) | Tuần hoàn thiện / kiểm tích hợp |
| --- | --- | --- |
| `is_valid_cuff` bỏ điều kiện `DBP > 0`, chỉ giữ hữu hạn & `SBP > DBP` | Đã cài và có test (`aurora_bp.py`) | Đóng ở Tuần 14 (PR `dev/ngoclinh`) |
| Băm bản kê Cổng B/C trên byte (không chuẩn hóa LF), `expected_manifest_sha256` bắt buộc, `repo_root`/Python/thư viện tự lấy nội bộ | Đã cài và có test (`paper1_guard.py`) | Đóng ở Tuần 14 (PR `dev/ngoclinh`) |
| Kiểm `paper1-release-v1` (điều kiện chờ CAS-BP `≥ 2027-02-21` giờ VN hoặc `gate_c_passed`) trước cả pha đếm lẫn pha phân tích | Đã cài và có test (`paper1_guard.py`, `aurora_bp.py`) | Đóng ở Tuần 14 (PR `dev/ngoclinh`) |
| `run_aurora_unblinded_count`: chạy trọn đường xử lý (cuff + tín hiệu + đặc trưng), xuất 1 file đếm gộp 2 giao thức (`outer_fold` từ `paper1_models.outer_folds`) + file nhật ký mở nhãn, không xuất số cuff hỏng | Đã cài và có test (`aurora_bp.py`). Sửa 2026-12-24: từ sau Cổng B chỉ nhận danh sách cả nhóm phát triển, không nhận nửa chỉnh hay nửa giữ lại; file đếm đã có thì dừng trước khi mở nhãn | Đóng code Tuần 14; kiểm tích hợp toàn đường ống với file khóa thật ở **Tuần 17–18** |
| `verify_decision_level`: kiểm `git_commit`, `counts_file_sha256` bắt buộc, lưới `α′` dạng chuỗi thập phân, tự tính lại `cp_upper`, `criteria`, `alpha_prime_search`, `status`/`reason_code` và mức từ 192 `size_runs` | Đã cài và có test (`paper1_guard.py`). Sửa 2026-12-24: so cả `criteria` và `alpha_prime_search` ghi trong file; dừng trước bước kiểm cỡ thì các phần chưa chạy phải là `null` | Đóng code Tuần 14; kiểm tích hợp với script mô phỏng sai lầm loại I của Huy ở **Tuần 17–18** |
| Ghi nhật ký mở nhãn (`append_unblind_log`: mỗi lần một dòng JSON, chỉ ghi thêm) | Đã cài và có test (`paper1_guard.py`, `aurora_bp.py`). Sửa 2026-12-24: bắt buộc ở cả pha đếm lẫn pha phân tích, ghi xong trước khi đọc nhãn | Đóng code Tuần 14; xác minh đầu ra thật ở **Tuần 18–19** |
| Khóa hash file cấu hình tín hiệu đã chọn (`signal_config_sha256`) trong bản kê Cổng C | Đã hỗ trợ kiểm hash trong `verify_gate_c_manifest` và xuất file ở `paper1_tuning.py`. Sửa 2026-12-24: pha mở nhãn chạy đúng cấu hình và hướng PPG của file này, người gọi không truyền được giá trị khác; bản kê không có file cấu hình thì từ chối | Chạy chỉnh 2 người trên phần chỉnh + kiểm 1 lần trên phần giữ lại ở **Tuần 15–16**; đăng OSF **trước lần chạy thử Tuần 17** |
| Kiểm đối khớp bảng hàng chấm pha phân tích với `paper1-unmask-counts-v1` (dừng & ghi bảng sai lệch nếu khác) + chạy thử toàn bộ Cổng C trên nhãn tổng hợp | Lối chạy thử cố định từ vựng (`run_gate_c_dry_run`) đã có; cần nối với script phân tích chính của Bài 1 | **Tuần 17–18** (trước khóa Cổng C **29/01/2027**) |

---

## 5. Đối chiếu nhận xét ngày 20/12 với code và test (2026-12-24)

Hai việc "Review lại bộ đọc Aurora-BP" và "Review lại xử lý tín hiệu" của
[kế hoạch Tuần 14](../plans/WEEK_14.md). Code đối chiếu là bản trên `develop` (`e5d50f7`, sau PR #30 và
#33); trên GitHub hai PR này không có nhận xét nào, nên kết quả ghi ở đây. Nội dung từng test dưới đây đã
được đọc để kiểm nó thử đúng hành vi, và các test đạt khi chạy lại trên `dev/huy` ngày 2026-12-24.
**Huy xác nhận:** [ngày].

### 5.1. Bộ đọc (`tests/test_aurora_bp_reader.py`, `tests/test_paper1_guard.py`)

| Điểm phải đóng trước Cổng B | Test | Kết quả |
| --- | --- | --- |
| Giai đoạn đặt một lần lúc tạo, không đổi được; danh sách nhóm phát triển chỉ nhận theo SHA-256 đăng ký, kể cả khi người gọi đưa danh sách khác kèm hash khớp chính nó | `test_registered_dev_list_only_and_immutable_stage` | Đạt |
| Không tách cột cấm thành giá trị trong bộ nhớ | `test_split_checked_row_only_extracts_allowlisted_columns`, `test_pre_gate_b_never_reads_or_leaks_forbidden_values` | Đạt |
| Đầu ra chạy thử, cờ và thông báo lỗi không mang giá trị | `test_dry_run_reports_counts_by_fixed_words_only`, `test_dry_run_keeps_only_the_type_of_an_error_in_the_analysis`, `test_malformed_rows_never_leak_forbidden_values_in_exceptions`, `test_malformed_waveform_in_zip_never_leaks_pressure_or_signal_values` | Đạt |
| `features.tsv` thiếu dòng tiêu đề thì từ chối, không hiện dòng đó | `test_features_tsv_missing_header_is_rejected` | Đạt |
| Kiểm toàn vẹn người ngoài nhóm phát triển chỉ kiểm cấu trúc, không đổi tín hiệu ra số | `test_non_dev_integrity_check_is_structural_only_and_never_parses_signals` | Đạt |
| Bản kê ngoài Git băm trên đúng các byte | `test_gate_b_manifest_is_hashed_on_its_bytes` | Đạt |
| Có test ở cả ba giai đoạn với mã ngoài nhóm phát triển và giá trị cấm tự đặt | Trước Cổng B: `test_stage1_pre_gate_b_blocks_non_dev_waveforms_and_duration`, `test_half_of_the_development_group_opens_nothing_but_its_own_signals`. Pha đếm: `test_count_phase_writes_only_people_folds_and_row_numbers`. Pha phân tích: `test_analysis_phase_opens_labels_of_the_scored_people_only` | Đạt |

### 5.2. Xử lý tín hiệu (`tests/test_paper1_aurora_features.py`)

| Điểm | Test | Kết quả |
| --- | --- | --- |
| P11 quyết theo bộ một lần với C0, ít nhất 10 bản ghi rõ hướng, bước dự phòng chỉ dùng PPG | `test_p11_dataset_decision_with_c0_min_10_and_ppg_only_fallback` | Đạt |
| Mốc R: khoảng trơ 400 ms còn giữ sau khi tinh chỉnh; cắt mép `edge_s` | `test_ecg_r_peaks_enforces_post_refinement_refractory_and_edge_trim`, `test_the_refractory_time_holds_again_after_the_r_are_refined`, `test_beats_exactly_the_refractory_time_apart_are_all_kept` | Đạt |
| P8: dung sai số học, ít nhất 20 nhịp | `test_p8_tolerance_and_split_below_20_groups` | Đạt |
| P6: xét lại trạng thái ở cả hai khoảng, trên mọi nhịp | `test_p6_sensitivity_counts_status_changes_on_all_beats_including_out_of_range` | Đạt |
| Nhịp tim PPG từ trung vị khoảng chân sóng, không lọc khoảng | `test_ppg_hr_has_no_interval_filter_and_width_starts_at_foot` | Đạt |

### 5.3. Kết luận

Không còn điểm nào của nhận xét ngày 20/12 mở trước Cổng B. Mọi test chạy trên dữ liệu tổng hợp; hành vi trên
tín hiệu thật chỉ kiểm được ở quy trình chỉnh Tuần 15–16.

### 5.4. Thay đổi sau bản người thứ hai đã đọc (`6243342`, 20/12)

- **Foot v1 cho bài 1:** Huy duyệt ngày 2026-12-24 (Linh đồng ý ngày 2026-12-21, mục 3.3), ghi ở SAP mục 5.
  Mục 3 của foot v1 và lưới P5 không đổi từ bản Linh đã đọc.
- **SAP sửa ngày 22–24/12, Linh đọc trước hết 25/12:** mục 2, 3.3, 4.3, 4.4 (mới), 5, 6, 7, 8, 10, 11, 12; danh
  sách chi tiết ở phần đầu [SAP bài 1](../protocol/sap_paper1_v0.md). Trong đó P8 (mục 5) có thêm từ ngày 24/12
  một lần xét bước nhảy PAT trước MAD: bước nằm lệch về một đầu cửa sổ trước đây bị sót, đổi lại một đoạn dài
  lệch rồi trở về cũng có thể làm mất PAT.
- **Kênh không đổi (SAP mục 5, đoạn P1, P2; sửa 27/12):** ECG hay PPG không đổi trong cả đoạn lọc thì đầu ra
  bằng 0. Trước đó sai số làm tròn của bộ lọc bị đọc thành nhịp: PPG phẳng vẫn có đủ bốn đặc trưng ở phần
  lớn các mức đã thử, nên lý do loại bị đếm sai và CI lúc đạt lúc hỏng với cùng một code. Sửa ở
  `filter_window_zero_phase`; test `test_a_constant_channel_gives_no_beats_whatever_its_level` và
  `test_a_small_signal_on_a_large_offset_is_not_taken_for_a_constant`.
- **Kênh có mẫu trống (SAP mục 5, đoạn P1, P2; ghi rõ 27/12):** không lọc, không nội suy, coi như thiếu kênh đó
  trong cả cửa sổ. Code đã làm như vậy từ trước (test `test_a_gap_in_one_signal_leaves_the_other`); SAP trước
  đây chưa ghi.
- **Config phân tích:** đối chiếu từng giá trị của
  [paper1_analysis_v1.json](../../configs/analysis/paper1_analysis_v1.json) với SAP. Test
  `tests/test_paper1_analysis_config.py` đặt mỗi giá trị cạnh đúng câu của SAP và so với hằng số trong code.

**Linh xác nhận SAP:** 2026-12-27, chốt cùng Huy (Huy ghi lại). Xác nhận này có trước khi sửa hướng ECG ở mục
5.5. Hai đoạn về kênh không đổi và kênh có mẫu trống ở trên: đồng ý 2026-12-28 (Huy ghi lại).

**Linh đối chiếu config:** 2026-12-28 (Huy ghi lại).

### 5.5. Hướng ECG (P4) sửa sau khi chốt nội dung, 27/12

Huy quyết định sửa trước khi khóa và để Linh xem lại. SAP về trạng thái "chưa khóa" từ tối 27/12 tới khi Linh
xác nhận ngày 28/12 (cuối mục này). Ngoài các chỗ dưới đây, nội dung SAP không đổi.

| Chỗ trong SAP mục 5 | Trước | Sau |
| --- | --- | --- |
| "Hướng ECG theo bản ghi", P4 | Sóng nhỏ cao hơn 60 % sóng lớn, hay hai sóng bằng nhau: "không rõ hướng", không có PAT | Hướng theo sóng đến trước, khi ít nhất 80 % số nhịp có cùng thứ tự (`q_pol` 0,8); không đủ 80 % thì vẫn "không rõ hướng". Sóng nhỏ từ 60 % trở xuống: không đổi, theo sóng lớn |
| "Đánh dấu" | Chưa ghi đánh sóng nào khi QRS không có dạng thường gặp | So đỉnh cao nhất phía trên đường nền với đáy sâu nhất phía dưới: đánh sóng lớn hơn, lên hay xuống đều được; hai sóng gần bằng nhau thì sóng đến trước; cả bản ghi đánh cùng một sóng. Câu này cũng hiện trên trang đánh dấu. Mục 1 dẫn tới quy ước này |
| Tiêu chí, điểm 4 và phần báo số | Báo số bản ghi "không rõ hướng" | Báo thêm số bản ghi có hướng xuống, số bản ghi có hướng theo thứ tự sóng, và trong mẫu đánh dấu bao nhiêu bản ghi của mỗi loại đúng hướng |
| "Hướng ECG theo bản ghi" và điểm 4 (chỉ ghi rõ, code không đổi) | "Lấy nhịp trung vị rồi trừ mức nền"; "đúng hướng ở cả hai lần khám" | Trừ mức nền của từng nhịp rồi mới lấy trung vị; ít hơn 10 nhịp có đủ đoạn nền thì không có mốc R; "ít nhất một bản ghi đúng hướng ở mỗi lần khám" |

**Vì sao sửa.** QRS dạng RS có R và S cao gần bằng nhau. Quy tắc cũ bỏ mọi bản ghi như vậy. Tiêu chí 1 cần ít
nhất 95 % bản ghi đúng hướng; với 14 người giữ lại, chỉ một người bị ở cả hai lần khám là trượt, và RQ-A của
Aurora-BP chỉ còn được báo mô tả. Tỷ lệ bản ghi đúng hướng theo quy tắc mới không thể thấp hơn theo quy tắc cũ, vì
các bản ghi nó thêm vào trước đây đều tính là không đúng hướng. Phần sai số R ≤ 4 ms của tiêu chí thì chưa biết trước
được, vì các bản ghi thêm vào cũng được tính sai số.

**Đã thử trên gì** (không dùng Aurora-BP, không đọc huyết áp):

| Dữ liệu | Kết quả |
| --- | --- |
| ECG của VitalDB trong PulseDB, đạo trình II, nối tối đa 6 đoạn 10 s của mỗi người | 12/116 người có tỷ số > 0,6; 11 người nay có hướng, đều là hướng lên. Không ai đang có hướng mà bị đổi hướng. Tách đôi dữ liệu của 73 người đủ nhịp: hai nửa có hướng và giống nhau ở 65 người theo quy tắc cũ, 72 theo quy tắc mới; không ai khác hướng giữa hai nửa |
| Nhiễu mô phỏng không có QRS, 1.500 cửa sổ 60 s | 930 cửa sổ có tỷ số > 0,6; không cửa sổ nào được gán hướng theo thứ tự. Nếu bỏ điều kiện 80 % thì cả 930 được gán |
| Bản ghi thử của nhóm, đạo trình I, cửa sổ 60 s | `2026-12-08_body_trial` (R và S đều khoảng 0,6 mV): cả 4 cửa sổ trước đây "không rõ hướng", nay hướng lên, 100 % số nhịp có R trước, mốc ở đúng sóng dương |

**Còn chưa biết hay chưa giải quyết:**

- tỷ lệ QRS dạng RS với điện cực của Aurora-BP; chỉ biết khi mở tín hiệu nhóm phát triển ở Tuần 15–16;
- Q sâu trước R cho cùng thứ tự với RS lật ngược, nên mốc ở bản ghi đó là Q;
- S sâu ở lần khám này và Q sâu ở lần kia đều là "hướng xuống", nên cặp đó không bị bỏ dù hai mốc khác sóng;
- mốc ở S hay Q thì khoảng từ sóng đó tới R phải không đổi giữa hai lần khám; khoảng này đổi 20 ms thì ΔPAT lệch
  20 ms mà tiêu chí 1 vẫn đạt. Có thể xảy ra ở mọi bản ghi hướng xuống, cả theo quy tắc cũ;
- hai người đánh dấu theo cùng quy ước với code, nên tiêu chí 1 cho biết code có tìm đúng sóng mốc hay không,
  không cho biết sóng đó là R theo điện tâm đồ.

Code: `detect_ecg_polarity_and_r_peaks` (`paper1-aurora-features-v5`); config: `ecg_polarity_order_min_share`;
test: `test_like_waves_take_the_direction_of_the_first`, `test_the_order_counts_when_four_beats_in_five_have_it`,
`test_noise_gets_no_direction_from_the_order`, `test_delta_pat_keeps_one_wave_when_the_larger_one_changes`.

**Huy duyệt điều kiện 80 % số nhịp và cách đánh dấu R:** 2026-12-28.

**Linh xem lại P4 và cách đánh dấu R:** đồng ý 2026-12-28 (Huy ghi lại).
