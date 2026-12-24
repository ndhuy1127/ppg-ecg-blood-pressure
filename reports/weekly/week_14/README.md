# Báo cáo tiến độ Tuần 14

## 1. Tóm tắt công việc của tuần (mục tiêu)

Theo [kế hoạch Tuần 14](../../../docs/plans/WEEK_14.md) (21/12–27/12/2026):

1. Bài 1: duyệt SAP và foot v1 (hạn 25/12), khóa SAP ở Cổng B (26/12), đăng ký OSF công khai (27/12).
2. Đưa bộ đọc Aurora-BP có che nhãn vào `develop` và config phân tích bài 1 vào Git.
3. Bài 2: chọn máy đo huyết áp; ghi độ lặp lại khi tháo và đeo lại thiết bị cổ tay.

Báo cáo tính tới 24/12, trước ngày khóa. Kết quả khóa và đăng ký ghi thêm ngày 27/12. Tuần này không đo huyết
áp và không mở nhãn.

## 2. Thành viên phụ trách và phân công công việc

| Thành viên | Công việc Tuần 14 |
| --- | --- |
| Đức Anh | Bảng so sánh máy đo huyết áp; ghi độ lặp lại khi tháo và đeo lại ở cùng vạch dây; đưa phần bring-up 12.21, 12.22 vào `develop` |
| Linh | Sửa bộ đọc và xử lý tín hiệu Aurora-BP, đưa vào `develop`; kiểm của người thứ hai trước Cổng B; công cụ chỉnh cho hai người đánh dấu; danh sách việc trước Cổng C |
| Huy | Review lại phần của Linh; SAP, config và code phân tích bài 1; bản nháp đăng ký OSF và Cổng B; CAS-BP; chọn máy đo huyết áp; kiểm số liệu mục 12.22; báo cáo Tuần 14 |

## 3. Tóm tắt công việc đã hoàn thành của từng người

### Đức Anh

- **Bảng so sánh ba model máy đo huyết áp** (057ff71, 2026-12-23): kết quả thẩm định đã công bố, vòng bít,
  giá, nơi mua hoặc mượn.
- **Ghi độ lặp lại khi tháo và đeo lại ở cùng vạch dây** (ghi 2026-12-24; 94388c6,
  [PR #34](https://github.com/ndhuy1127/ppg-ecg-blood-pressure/pull/34) chưa merge; bring-up mục 12.23): làm đủ
  các bước đã định (chỉnh LED sáu vòng rồi khóa, log pin mỗi 30 giây, qua mốc 10 phút, tám mốc), không có
  khoảng hở. ECG phẳng suốt lượt nên **không có số PAT**; phải ghi lại (mục 5.3).
- Bring-up mục 12.21, 12.22 và script tính lại vào `develop` ngày 2026-12-24 (PR #30, `f292557`).

### Linh

- **Sửa bộ đọc Aurora-BP, cổng khóa và xử lý tín hiệu theo nhận xét ngày 20/12** (26ddbbf, 2026-12-21); vào
  `develop` ngày 2026-12-24 (PR #33, `6096c03`).
- **Công cụ chỉnh cho hai người đánh dấu** (ad56333, 2026-12-21): rút mẫu nhịp theo seed, nhật ký cấu hình đã
  thử, test trên dữ liệu tổng hợp.
- **Kiểm của người thứ hai trước Cổng B** (2026-12-21,
  [biên bản](../../../docs/meetings/week_14_review_sap_paper1_va_foot_v1.md) mục 3): bảy điểm đã nêu đều được xử
  lý; đồng ý duyệt foot v1 cho bài 1 và SAP bản 20/12.
- **Danh sách việc của bộ đọc trước Cổng C** (biên bản mục 4; tóm tắt ở mục 5.4).

### Huy

- **Review lại bộ đọc và xử lý tín hiệu Aurora-BP** (2026-12-24, biên bản mục 5): bảy điểm của bộ đọc và năm
  điểm của xử lý tín hiệu đều có test đúng hành vi; không còn điểm nào mở trước Cổng B.
- **SAP bài 1** (1e9fd21, 5f16437, b46d7cf, 7e715c8, 0480fdc, 56a2e75; 2026-12-23 → 2026-12-24): điều kiện và
  thứ tự mở nhãn, tiêu chí kỹ thuật của quy trình chỉnh, mô phỏng sai lầm loại I, cách cài cho Aurora-BP, cách
  báo các endpoint phụ, trường hợp CAS-BP cấp quyền trước ngày khóa.
- **Config phân tích bài 1** (ec198ac, 2026-12-23): từng giá trị có test so với code và SAP.
- **Quy trình chỉnh và trang đánh dấu** (0934449, 22126ac, 2026-12-23): hai người đánh dấu độc lập, xem lại
  chung, khóa đỉnh R chuẩn; phần giữ lại chỉ mở một lần.
- **Mô phỏng sai lầm loại I và code phân tích Aurora-BP** (188b4fe, 15c50ab, e5e77dc; 2026-12-23 →
  2026-12-24): mới chạy trên dữ liệu tổng hợp.
- **Công cụ Cổng B** (c5c538b, 2026-12-24): kiểm SAP đã đủ điều kiện khóa, lập bản kê có SHA-256, kiểm lại bản
  kê.
- **Bản nháp đăng ký OSF** (9aa000c, 2026-12-24): nội dung mọi ô, file phải có trước khi nộp, trình tự ngày khóa.
- **CAS-BP** (1defd61, 9aa000c; 2026-12-24): khung bộ đọc che nhãn viết theo mô tả công khai, có test; thư nhắc
  đã soạn, chưa gửi.
- **Chọn máy đo huyết áp** (e1643d4, 2026-12-24): Microlife BP B3 AFIB (mục 5.2).
- **Bài 2** (f5fd017, fdcdeb9, 5a8be7c, 79bb725, 45cce8a, 5ebffae, fb4ba87; 2026-12-23 → 2026-12-24): ứng dụng
  buổi đo bản 2 (lệnh an toàn một chiều, đo hai tay, sửa nhật ký có dấu vết); kiểm hướng ECG và cờ cử động khi
  nhập dữ liệu; các endpoint còn thiếu, hình và lần chạy thử che nhãn của RQ1.

## 4. Danh mục sản phẩm đầu ra và đường dẫn

| STT | Sản phẩm | Người làm | Đường dẫn |
| --- | --- | --- | --- |
| 1 | Bảng so sánh và lựa chọn máy đo huyết áp | Đức Anh, Huy | [week_14_chon_may_do_huyet_ap.md](../../../docs/meetings/week_14_chon_may_do_huyet_ap.md) |
| 2 | Ghi độ lặp lại ở cùng vạch dây | Đức Anh | Bring-up mục 12.23, [PR #34](https://github.com/ndhuy1127/ppg-ecg-blood-pressure/pull/34) (chưa merge) |
| 3 | Bộ đọc Aurora-BP, cổng khóa, xử lý tín hiệu và test | Linh, Huy | [aurora_bp.py](../../../software/data_io/aurora_bp.py), [paper1_guard.py](../../../software/data_io/paper1_guard.py), [paper1_aurora.py](../../../software/feature_extraction/paper1_aurora.py) |
| 4 | Công cụ chỉnh cho hai người đánh dấu | Linh, Huy | [paper1_tuning_tool.py](../../../scripts/paper1_tuning_tool.py), [paper1_tuning.py](../../../software/evaluation/paper1_tuning.py) |
| 5 | Biên bản rà soát và đối chiếu trước Cổng B | Linh, Huy | [week_14_review_sap_paper1_va_foot_v1.md](../../../docs/meetings/week_14_review_sap_paper1_va_foot_v1.md) |
| 6 | SAP bài 1, bản 24/12 | Huy | [sap_paper1_v0.md](../../../docs/protocol/sap_paper1_v0.md) |
| 7 | Config phân tích bài 1 | Huy | [paper1_analysis_v1.json](../../../configs/analysis/paper1_analysis_v1.json) |
| 8 | Mô phỏng sai lầm loại I và code phân tích Aurora-BP | Huy | [paper1_size_check.py](../../../scripts/paper1_size_check.py), [paper1_analysis.py](../../../scripts/paper1_analysis.py) |
| 9 | Công cụ Cổng B | Huy | [paper1_gate_b.py](../../../scripts/paper1_gate_b.py) |
| 10 | Bản nháp đăng ký OSF | Huy | [osf_registration_v0.md](../../../docs/paper1/osf_registration_v0.md) |
| 11 | Khung bộ đọc CAS-BP và thư nhắc | Huy | [cas_bp.py](../../../software/data_io/cas_bp.py), [cas_bp_access_request.md](../../../docs/literature/cas_bp_access_request.md) mục 8 |
| 12 | Ứng dụng buổi đo bản 2 | Huy | [đặc tả](../../../docs/protocol/session_app_spec_v0.md), [config](../../../configs/session_app/session_app_v2.json) |
| 13 | Báo cáo Tuần 14 | Huy | [week_14](README.md) |

## 5. Tóm tắt các nội dung chuyên môn chính

### 5.1. Cổng B: còn gì trước khi khóa

Lệnh kiểm của Cổng B báo còn đúng hai điểm: dòng trạng thái của SAP chưa ghi "khóa", và chưa có ngày duyệt foot
v1 cho bài 1. Trình tự còn lại:

1. 25/12: đối chiếu config với SAP và đọc các mục SAP sửa ngày 22–24/12 (người thứ hai); ghi ngày duyệt.
2. 26/12: đổi dòng trạng thái, đưa SAP và config vào `develop` qua PR, lập bản kê từ commit trên `develop`, nộp
   đăng ký OSF; các quản trị viên của dự án OSF duyệt ngay trong ngày.
3. 27/12: kiểm bản đăng ký đã công khai; ghi đường dẫn và SHA-256 vào kế hoạch bài 1 và báo cáo này.

### 5.2. Chọn máy đo huyết áp

Chọn **Microlife BP B3 AFIB (`BP3KT1-3N`)**. Nhiễu quan trọng nhất với ΔBP là dao động giữa các lần đo trên
cùng một người. Các bài thẩm định không công bố số này, nên tách gần đúng từ hai tiêu chí SD của ISO 81060-2:

| Model | Dao động từng lần đo (SBP; DBP), mmHg | Vòng bít đã thẩm định |
| --- | --- | --- |
| Omron HEM-7156 | 6,3; 5,5 | 22–42 cm |
| Omron HEM-7361T | 4,2; 2,4 | 17–36 cm; bản bán ở VN kèm loại 22–42 cm |
| Microlife BP B3 AFIB | 4,8; 2,6 | 22–42 cm, đúng loại kèm máy |

HEM-7361T và Microlife chênh nhau ít hơn độ bất định của phép tách, nên vòng bít quyết định. Phải tắt chế độ tự
đo lặp (SmartMAM). Người có bắp tay dưới 22 cm không đo được bằng máy này.

### 5.3. Vì sao lượt ghi 24/12 không có PAT

ECG phẳng suốt 14 phút: sau lọc, độ lệch chuẩn chỉ 0,012–0,017 mV, so với 0,257 mV ở lượt 17/12. Tín hiệu vẫn
dưới ngưỡng báo tuột điện cực (35 mV) nên thiết bị không báo, còn bộ tìm đỉnh R bắt nhầm nhiễu. Nguyên nhân nghi
ngờ là điện cực LA, RA tiếp xúc kém hoặc đầu cáp lỏng. Từ lượt sau phải nhìn thấy đỉnh QRS trên ECG đã lọc rồi
mới bấm mốc đầu.

### 5.4. Việc của bộ đọc Aurora-BP trước Cổng C (29/01/2027)

| Việc | Tuần |
| --- | --- |
| Chỉnh trên phần chỉnh với hai người đánh dấu, kiểm một lần trên phần giữ lại, đăng OSF hash của cấu hình đã chọn | 15–16, trước lần chạy thử Tuần 17 |
| Chạy trọn pha đếm với file khóa thật; nối file mức quyết định với script mô phỏng | 17–18 |
| Nối lần chạy thử với script phân tích và kiểm khớp số hàng chấm | 17–18 |
| Xác minh nhật ký mở nhãn trên đầu ra thật | 18–19 |

Phần đã cài và có test ghi ở biên bản mục 4.

## 6. Kết quả kiểm tra kỹ thuật

Chạy ngày 2026-12-24 trên `9aa000c`, có trình biên dịch C cho test firmware:

- `ruff check .`: sạch.
- `pytest -q`: 2.891 đạt, 1 bỏ qua, 0 hỏng. Một nhóm 323 test chạy lại trên `e1643d4` (chỉ khác hai file tài
  liệu), vì ở lần đầu có file bị sửa giữa lúc chạy làm hỏng một test đọc trạng thái Git.
- `scripts/check_environment.py` và `pip check` đạt.

Các commit mới trên `dev/huy` chưa đẩy lên GitHub nên CI chưa chạy trên chúng.

## 7. Mốc đóng Tuần 14 và việc chuyển sang Tuần 15

Đánh giá ngày 2026-12-24 theo mục "Mốc đóng tuần" của [kế hoạch Tuần 14](../../../docs/plans/WEEK_14.md); cập
nhật lại ngày 27/12.

| Mốc | Trạng thái | Người xử lý | Việc tiếp theo |
| --- | --- | --- | --- |
| Bộ đọc Aurora-BP có che nhãn trên `develop` | **Đạt** (PR #33, 2026-12-24) | Linh, Huy | — |
| Config phân tích bài 1 có commit | **Đạt một phần**: có trên `dev/huy`, chưa vào `develop` | Huy | Vào `develop` cùng SAP, trước khi khóa |
| Duyệt SAP và foot v1 cho bài 1 | **Đạt một phần**: Linh đồng ý với bản 20/12; còn phần sửa 22–24/12 và config | Linh, Huy | Hạn 25/12 |
| Commit khóa, bản kê Cổng B, đăng ký OSF công khai | **Chưa tới ngày**; công cụ và bản nháp đã sẵn | Huy | 26–27/12 |
| Công cụ đánh dấu chạy trên dữ liệu tổng hợp | **Đạt** | Linh, Huy | Dùng ở Tuần 15–16 |
| Tên model máy đo huyết áp | **Đạt**: Microlife BP B3 AFIB | Huy, Đức Anh | Tuần 15: mua hoặc mượn, kiểm vận hành |
| Độ lặp lại PAT khi tháo và đeo lại | **Chưa đạt**: ECG phẳng | Đức Anh | Tuần 15: ghi lại |
| Kiểm số liệu mục 12.22 từ dữ liệu thô | **Chưa làm**: bản ghi thô chỉ có trên máy đã ghi; phần 12.22 đã vào `develop` khi chưa có bước kiểm này | Huy, Đức Anh | Tuần 15: chép gói bản ghi, tính lại |
| Thư nhắc CAS-BP | **Chưa gửi**, đã soạn | Huy | Gửi từ email cơ quan của thầy |
| Báo cáo Tuần 14 | **Đạt**, còn phần khóa và đăng ký | Huy | 27/12 |
