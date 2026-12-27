# Báo cáo tiến độ Tuần 14

## 1. Tóm tắt công việc của tuần (mục tiêu)

Theo [kế hoạch Tuần 14](../../../docs/plans/WEEK_14.md) (21/12–27/12/2026):

1. Bài 1: duyệt SAP và foot v1 (hạn 25/12), khóa SAP ở Cổng B (26/12), đăng ký OSF công khai (27/12).
2. Đưa bộ đọc Aurora-BP có che nhãn vào `develop` và config phân tích bài 1 vào Git.
3. Bài 2: chọn máy đo huyết áp; ghi độ lặp lại khi tháo và đeo lại thiết bị cổ tay.

Báo cáo tính tới 27/12. Nội dung SAP bài 1 đã chốt, trừ quy tắc hướng ECG sửa tối 27/12 và chờ Linh xem lại; dự
kiến khóa ngày 28/12, trễ một ngày. Commit khóa trên `develop` và đăng ký OSF **chưa có** (mục 5.1). Tuần này không
đo huyết áp và không mở nhãn.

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
  [PR #34](https://github.com/ndhuy1127/ppg-ecg-blood-pressure/pull/34), cũng nằm trong
  [PR #35](https://github.com/ndhuy1127/ppg-ecg-blood-pressure/pull/35), chưa merge; bring-up mục 12.23): làm đủ
  các bước đã định (chỉnh LED sáu vòng rồi khóa, log pin mỗi 30 giây, qua mốc 10 phút, tám mốc), không có
  khoảng hở. ECG phẳng suốt lượt nên **không có số PAT**; phải ghi lại (mục 5.4).
- Bring-up mục 12.21, 12.22 và script tính lại vào `develop` ngày 2026-12-24 (PR #30, `57c21e5`).

### Linh

- **Sửa bộ đọc Aurora-BP, cổng khóa và xử lý tín hiệu theo nhận xét ngày 20/12** (ef8ca2c, 2026-12-21); vào
  `develop` ngày 2026-12-24 (PR #33, `e5d50f7`).
- **Công cụ chỉnh cho hai người đánh dấu** (887b1c1, 2026-12-21): rút mẫu nhịp theo seed, nhật ký cấu hình đã
  thử, test trên dữ liệu tổng hợp.
- **Kiểm của người thứ hai trước Cổng B** (2026-12-21,
  [biên bản](../../../docs/meetings/week_14_review_sap_paper1_va_foot_v1.md) mục 3): bảy điểm đã nêu đều được xử
  lý; đồng ý duyệt foot v1 cho bài 1 và SAP bản 20/12. Ngày 27/12 chốt SAP cùng Huy (biên bản mục 5.4); còn xem
  lại hướng ECG sửa sau đó (biên bản mục 5.5).
- **Danh sách việc của bộ đọc trước Cổng C** (biên bản mục 4; tóm tắt ở mục 5.5).

### Huy

- **Review lại bộ đọc và xử lý tín hiệu Aurora-BP** (2026-12-24, biên bản mục 5): bảy điểm của bộ đọc và năm
  điểm của xử lý tín hiệu đều có test đúng hành vi; không còn điểm nào mở trước Cổng B.
- **SAP bài 1** (a3b94a5, fef2a58, 2b183f5, 9a79f53, e9bb668, 180b65d; 2026-12-23 → 2026-12-24): điều kiện và
  thứ tự mở nhãn, tiêu chí kỹ thuật của quy trình chỉnh, mô phỏng sai lầm loại I, cách cài cho Aurora-BP, cách
  báo các endpoint phụ, trường hợp CAS-BP cấp quyền trước ngày khóa. Nội dung chốt ngày 2026-12-27, trừ hướng ECG.
- **Hướng ECG khi R và S cao gần bằng nhau, cả hai bài** (78daff5, 2026-12-27): lấy theo sóng đến trước thay vì bỏ bản
  ghi; ghi rõ sóng nào được đánh dấu là R (mục 5.6). Chờ Linh xem lại trước khi khóa SAP bài 1.
- **Duyệt foot v1 cho bài 1** (a50226a, 2026-12-24), ghi ở SAP mục 5.
- **Phép kiểm bước nhảy PAT (P8)** (0d3e565, 2026-12-24): xét thêm một lần trước bước lọc nhịp lệch (mục 5.2).
- **Kênh ECG hay PPG phẳng ở bài 1** (32710ac, 2026-12-27): đầu ra bộ lọc bằng 0, không còn sinh nhịp từ sai số
  làm tròn; SAP mục 5 ghi rõ thêm cách xử lý kênh có mẫu trống.
- **Kiểm lại mục 12.23 và công cụ đi kèm** (d55401c, 08a18ff; 2026-12-27): script phân tích không tính PAT khi ECG
  không có QRS, không dùng đoạn PPG bị hở mẫu; trang xem trực tiếp báo khi không thấy QRS; sửa số liệu và nhận xét
  của mục 12.23 (mục 5.4).
- **Config phân tích bài 1** (4771221, 2026-12-23): từng giá trị có test so với code và SAP.
- **Quy trình chỉnh và trang đánh dấu** (5420a6e, e29104d, 2026-12-23): hai người đánh dấu độc lập, xem lại
  chung, khóa đỉnh R chuẩn; phần giữ lại chỉ mở một lần.
- **Mô phỏng sai lầm loại I và code phân tích Aurora-BP** (651db18, 3f82f42, 9c5f56d; 2026-12-23 →
  2026-12-24): mới chạy trên dữ liệu tổng hợp.
- **Công cụ Cổng B** (ed563ab, 2026-12-24): kiểm SAP đã đủ điều kiện khóa, lập bản kê có SHA-256, kiểm lại bản
  kê.
- **Bản nháp đăng ký OSF** (529bb46, 2026-12-24): nội dung mọi ô, file phải có trước khi nộp, trình tự ngày khóa.
- **CAS-BP** (b7f1f23, 529bb46; 2026-12-24): khung bộ đọc che nhãn viết theo mô tả công khai, có test; thư nhắc
  đã soạn, chưa gửi.
- **Máy đo huyết áp** (11f3e57, b940b6a; 2026-12-24): so ba model theo dao động giữa các lần đo và vòng bít đã
  thẩm định; đề xuất Microlife BP B3 AFIB, **chưa chốt** (mục 5.3).
- **Bài 2** (0ccf896, bca3395, cd643b1, 180c8d9, a9ad818, 277bab0, 7a535ea; 2026-12-23 → 2026-12-24): ứng dụng
  buổi đo bản 2 (lệnh an toàn một chiều, đo hai tay, sửa nhật ký có dấu vết); kiểm hướng ECG và cờ cử động khi
  nhập dữ liệu; các endpoint còn thiếu, hình và lần chạy thử che nhãn của RQ1.
- **Bài 2, ECG không thấy QRS** (7b3eaf6, 128fb4a; 2026-12-27): phân tích không tính PAT ở cửa sổ đó và ứng
  dụng buổi đo báo đỏ theo cùng quy tắc (mục 5.4); ghi vào SAP v1 mục 10 và đặc tả SQI v1.

## 4. Danh mục sản phẩm đầu ra và đường dẫn

| STT | Sản phẩm | Người làm | Đường dẫn |
| --- | --- | --- | --- |
| 1 | Bảng so sánh và đề xuất máy đo huyết áp | Đức Anh, Huy | [week_14_chon_may_do_huyet_ap.md](../../../docs/meetings/week_14_chon_may_do_huyet_ap.md) |
| 2 | Ghi độ lặp lại ở cùng vạch dây, script phân tích, trang xem trực tiếp | Đức Anh, Huy | [bring-up](../../../hardware/test_reports/2026-11-20_v1_bringup.md) mục 12.23, [wrist_repeatability_test.py](../../../scripts/wrist_repeatability_test.py), [live_viewer.html](../../../scripts/live_viewer.html) |
| 3 | Bộ đọc Aurora-BP, cổng khóa, xử lý tín hiệu và test | Linh, Huy | [aurora_bp.py](../../../software/data_io/aurora_bp.py), [paper1_guard.py](../../../software/data_io/paper1_guard.py), [paper1_aurora.py](../../../software/feature_extraction/paper1_aurora.py) |
| 4 | Công cụ chỉnh cho hai người đánh dấu | Linh, Huy | [paper1_tuning_tool.py](../../../scripts/paper1_tuning_tool.py), [paper1_tuning.py](../../../software/evaluation/paper1_tuning.py) |
| 5 | Biên bản rà soát và đối chiếu trước Cổng B | Linh, Huy | [week_14_review_sap_paper1_va_foot_v1.md](../../../docs/meetings/week_14_review_sap_paper1_va_foot_v1.md) |
| 6 | SAP bài 1, bản 27/12 | Huy | [sap_paper1_v0.md](../../../docs/protocol/sap_paper1_v0.md) |
| 7 | Config phân tích bài 1 | Huy | [paper1_analysis_v1.json](../../../configs/analysis/paper1_analysis_v1.json) |
| 8 | Mô phỏng sai lầm loại I và code phân tích Aurora-BP | Huy | [paper1_size_check.py](../../../scripts/paper1_size_check.py), [paper1_analysis.py](../../../scripts/paper1_analysis.py) |
| 9 | Công cụ Cổng B | Huy | [paper1_gate_b.py](../../../scripts/paper1_gate_b.py) |
| 10 | Bản nháp đăng ký OSF | Huy | [osf_registration_v0.md](../../../docs/paper1/osf_registration_v0.md) |
| 11 | Khung bộ đọc CAS-BP và thư nhắc | Huy | [cas_bp.py](../../../software/data_io/cas_bp.py), [cas_bp_access_request.md](../../../docs/literature/cas_bp_access_request.md) mục 8 |
| 12 | Ứng dụng buổi đo bản 2 | Huy | [đặc tả](../../../docs/protocol/session_app_spec_v0.md), [config](../../../configs/session_app/session_app_v2.json) |
| 13 | Quy tắc ECG không thấy QRS và hướng ECG của bài 2 | Huy | [SAP v1](../../../docs/protocol/sap_v1.md) mục 10, [SQI v1](../../../docs/protocol/sqi_specification_v1.md) mục 3.3, [features.py](../../../software/device/features.py) |
| 14 | Báo cáo Tuần 14 | Huy | [week_14](README.md) |

## 5. Tóm tắt các nội dung chuyên môn chính

### 5.1. Cổng B: còn gì trước khi đạt

Foot v1 cho bài 1 duyệt ngày 24/12, SAP chốt ngày 27/12 (biên bản mục 5.4) trừ hướng ECG, sửa tối cùng ngày (mục
5.6). SAP đang ghi "chưa khóa", và đó là điểm duy nhất lệnh kiểm của Cổng B còn báo. Cổng B chỉ đạt khi bản đăng ký
OSF đã công khai; quy trình chỉnh ở Tuần 15–16 bắt đầu sau đó. Trình tự còn lại:

1. Linh xem lại hướng ECG và cách đánh dấu R, đối chiếu config với SAP; ghi hai ngày vào biên bản mục 5.4, 5.5.
2. Đổi dòng trạng thái của SAP thành "khóa, nội dung chốt 2026-12-28".
3. Đưa SAP và config vào `develop` bằng PR #35 khi CI đạt; hash trên `develop` sau merge là commit khóa.
4. Lập bản kê từ commit đó, nộp đăng ký OSF; các quản trị viên của dự án OSF duyệt ngay trong ngày.
5. Kiểm bản đăng ký đã công khai; ghi đường dẫn và SHA-256 vào kế hoạch bài 1 và báo cáo này.

### 5.2. Bước nhảy PAT (P8)

P8 loại bản ghi mà PAT nhảy sang mức khác giữa chừng, ví dụ khi hai chip ADC của thiết bị lệch nhau. Trước đây P8
chỉ xét sau bước lọc nhịp lệch (MAD). Bước lọc này bỏ mất phía ít nhịp hơn của bước nhảy, nên bước nhảy không còn
thấy được và PAT lấy theo phía nhiều nhịp. Từ 24/12 xét thêm một lần trước MAD, chỉ tính khi PAT đổi mức và giữ
mức mới. Tỷ lệ bị loại trên tín hiệu tổng hợp:

| Trường hợp | Trước | Nay |
| --- | --- | --- |
| Tín hiệu sạch, bước 60 ms ở 60, 70 hay 95 s | 0 % | 100 % |
| Nhiễu vừa, bước 60 ms ở 60 / 70 / 95 s | 66,5 / 100 / 69 % | 99,5 / 100 / 100 % |
| Không có bước, nhiễu từ không tới nặng | 0 / 0 / 11,5 / 40 % | 0 / 0 / 11,5 / 41 % |
| Đoạn 8, 12, 20 nhịp lệch 60 ms rồi trở về | 0 % | 26, 41, 75 % |

Ba dòng đầu: 200 bản ghi mỗi ô, qua cả đường xử lý. Dòng cuối: 1.000 dãy PAT mỗi dạng, và là cái giá của lần xét
thêm. Chưa biết dạng này có nhiều trong tín hiệu thật không, nên số bản ghi mất vì P8 được báo riêng.

### 5.3. Máy đo huyết áp: đề xuất, chưa chốt

Đề xuất **Microlife BP B3 AFIB (`BP3KT1-3N`)**. Nhiễu quan trọng nhất với ΔBP là dao động giữa các lần đo trên
cùng một người. Các bài thẩm định không công bố số này, nên tách gần đúng từ hai tiêu chí SD của ISO 81060-2:

| Model | Dao động từng lần đo (SBP; DBP), mmHg | Vòng bít đã thẩm định |
| --- | --- | --- |
| Omron HEM-7156 | 6,3; 5,5 | 22–42 cm |
| Omron HEM-7361T | 4,2; 2,4 | 17–36 cm; bản bán ở VN kèm loại 22–42 cm |
| Microlife BP B3 AFIB | 4,8; 2,6 | 22–42 cm, đúng loại kèm máy |

HEM-7361T và Microlife chênh nhau ít hơn độ bất định của phép tách, nên vòng bít quyết định. Phải tắt chế độ tự
đo lặp (SmartMAM). Người có bắp tay dưới 22 cm không đo được bằng máy này.

### 5.4. Vì sao lượt ghi 24/12 không có PAT

ECG phẳng suốt 14 phút: sau lọc, độ lệch chuẩn chỉ 0,012–0,017 mV, so với 0,257 mV ở lượt 17/12. Tín hiệu vẫn
dưới ngưỡng báo tuột điện cực (35 mV) nên thiết bị không báo, còn bộ tìm đỉnh R bắt nhầm nhiễu. Nguyên nhân nghi
ngờ là điện cực LA, RA tiếp xúc kém hoặc đầu cáp lỏng.

Script phân tích lúc đó vẫn cho ra số PAT (IQR 126–187 ms), vì tính từ các đỉnh R bắt nhầm. Từ 27/12 script không
tính PAT khi phân vị 99 của |ECG| đã lọc dưới 0,3 mV (lượt 17/12: 1,1 mV; lượt 24/12: 0,04–0,08 mV), và trang xem
trực tiếp báo đỏ ở cùng mức này. Từ lượt sau phải nhìn thấy đỉnh QRS và số này đạt rồi mới bắt đầu ghi.

Buổi đo của bài 2 có thể gặp đúng lỗi này, nên từ 27/12 phần phân tích thiết bị và ứng dụng buổi đo cũng kiểm. Hai
nơi dùng chung một số đo khác, chịu được nhiễu lưới mạnh: độ cao của nhịp trung vị sau khi chặn 50 Hz. Dưới 0,15 mV
thì cửa sổ 30 s tính là mất ECG (không có PAT, HR và RMSSD từ ECG; đặc trưng PPG giữ nguyên), còn ứng dụng báo đỏ
trên 10 s gần nhất nhưng không chặn thao tác. Trên bản ghi bring-up của nhóm, mọi cửa sổ thấy rõ QRS đều trên ngưỡng
(30 s: từ 0,36 mV; 10 s: từ 0,23 mV). Ngưỡng là bản nháp, khóa trên bản ghi thành viên nhóm trước buổi pilot đầu tiên;
cử động hay nhiễu cơ mạnh vẫn có thể lọt qua. Dòng báo đỏ mới thử bằng tín hiệu tổng hợp, chưa thử với bo mạch.

### 5.5. Việc của bộ đọc Aurora-BP trước Cổng C (29/01/2027)

| Việc | Tuần |
| --- | --- |
| Chỉnh trên phần chỉnh với hai người đánh dấu, kiểm một lần trên phần giữ lại, đăng OSF hash của cấu hình đã chọn | 15–16, trước lần chạy thử Tuần 17 |
| Chạy trọn pha đếm với file khóa thật; nối file mức quyết định với script mô phỏng | 17–18 |
| Nối lần chạy thử với script phân tích và kiểm khớp số hàng chấm | 17–18 |
| Xác minh nhật ký mở nhãn trên đầu ra thật | 18–19 |

Phần đã cài và có test ghi ở biên bản mục 4.

### 5.6. Hướng ECG khi R và S cao gần bằng nhau

PAT tính từ đỉnh R, nên phải biết QRS hướng lên hay xuống. Quy tắc trước lấy theo sóng cao hơn; khi R và S cao gần
bằng nhau (sóng nhỏ trên 60 % sóng lớn) thì tính là không rõ hướng và bỏ PAT. Người có QRS dạng này vì vậy mất PAT ở
mọi lần đo. Ở bài 1, chỉ một trong 14 người của phần giữ lại bị ở cả hai lần khám là trượt tiêu chí kỹ thuật, và kết
quả chính trên Aurora-BP chỉ còn được báo mô tả.

Từ 27/12, hai sóng gần bằng nhau thì lấy theo sóng đến trước, vì R luôn trước S; ít nhất 80 % số nhịp phải có cùng thứ
tự. Kết quả khi chạy code của bài 1 (không dùng Aurora-BP hay huyết áp):

| Dữ liệu | Quy tắc trước | Quy tắc mới |
| --- | --- | --- |
| ECG công khai VitalDB, 116 người: số người có hướng | 103 | 114 |
| Tách đôi dữ liệu của 73 người: hai nửa có hướng và giống nhau | 65 | 72 |
| Bản ghi `2026-12-08_body_trial` của nhóm (R và S đều khoảng 0,6 mV): số cửa sổ 60 s có hướng | 0/4 | 4/4 |
| Nhiễu mô phỏng, 930 cửa sổ có hai phía gần bằng nhau: số cửa sổ bị gán hướng | 0 | 0 |

Không ai đang có hướng mà bị đổi hướng. Tỷ lệ người có QRS dạng này với điện cực của Aurora-BP chưa biết. Quy tắc
không phân biệt được R trước S với một Q sâu trước R khi ECG lật ngược; các giới hạn ghi ở biên bản mục 5.5.

## 6. Kết quả kiểm tra kỹ thuật

Chạy ngày 2026-12-27 trên `78daff5` (Windows, có trình biên dịch C cho test firmware):

- `ruff check .`: sạch.
- `pytest`, cả 89 file: 2.962 đạt, 1 bỏ qua (tạo symlink cần quyền trên Windows), 0 hỏng.
- `scripts/check_environment.py` và `pip check` đạt.

CI trên Linux của [PR #35](https://github.com/ndhuy1127/ppg-ecg-blood-pressure/pull/35) đạt ở `965493e` (2026-12-27),
trước khi sửa hướng ECG. Sau khi sửa, CI ở `2c416e6` hỏng một test mới,
`test_beats_that_cancel_out_give_no_direction`: các nhịp trong tín hiệu thử không triệt tiêu đúng bằng 0, nên kết quả
tùy cách làm tròn của máy. Ngày 28/12 dựng lại tín hiệu thử; code tính hướng không đổi. Chỉ merge vào `develop` khi CI
của commit cuối đạt.

## 7. Mốc đóng Tuần 14 và việc chuyển sang Tuần 15

Đánh giá ngày 2026-12-24, cập nhật ngày 2026-12-27, theo mục "Mốc đóng tuần" của
[kế hoạch Tuần 14](../../../docs/plans/WEEK_14.md).

| Mốc | Trạng thái | Người xử lý | Việc tiếp theo |
| --- | --- | --- | --- |
| Bộ đọc Aurora-BP có che nhãn trên `develop` | **Đạt** (PR #33, 2026-12-24) | Linh, Huy | — |
| Config phân tích bài 1 có commit | **Đạt** trên `dev/huy`; PR #35 đã mở, chưa merge | Huy | Merge trước khi khóa |
| Duyệt SAP và foot v1 cho bài 1 | **Đạt một phần**: foot v1 duyệt 24/12, SAP chốt 27/12; hướng ECG sửa sau đó chưa được xem lại, ngày đối chiếu config chưa ghi | Linh | Xem lại hướng ECG, ghi hai ngày vào biên bản |
| Commit khóa, bản kê Cổng B, đăng ký OSF công khai | **Chưa đạt**; công cụ và bản nháp đăng ký đã sẵn, dự kiến khóa 28/12 | Huy | Sau khi Linh xem lại: ghi "khóa", merge PR #35, lập bản kê, nộp OSF; quy trình chỉnh bắt đầu sau khi đăng ký công khai |
| Công cụ đánh dấu chạy trên dữ liệu tổng hợp | **Đạt** | Linh, Huy | Dùng ở Tuần 15–16 |
| Tên model máy đo huyết áp | **Chưa chốt**; đề xuất Microlife BP B3 AFIB | Huy, Đức Anh | Chốt, rồi mua hoặc mượn và kiểm vận hành ở Tuần 15 |
| Độ lặp lại PAT khi tháo và đeo lại | **Chưa đạt**: ECG phẳng | Đức Anh | Tuần 15: ghi lại |
| Kiểm số liệu mục 12.22 từ dữ liệu thô | **Chưa làm**: bản ghi thô chỉ có trên máy đã ghi; phần 12.22 đã vào `develop` khi chưa có bước kiểm này | Huy, Đức Anh | Tuần 15: chép gói bản ghi, tính lại |
| Thư nhắc CAS-BP | **Chưa gửi**, đã soạn (tính tới 24/12) | Huy | Gửi từ email cơ quan của thầy |
| Báo cáo Tuần 14 | **Đạt**, tính tới 27/12 | Huy | — |
