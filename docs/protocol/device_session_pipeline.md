# Pipeline dữ liệu thiết bị: ingest, mốc và PAT, phân tích RQ1

> **Trạng thái: đề xuất ngày 2026-11-13; sửa sau khi thảo luận và duyệt 2026-11-14; sửa
> 2026-11-15 (chốt 2026-12-10): mục 2, 3.3, 3.4, 4.1–4.3, 5; sửa 2026-12-10 (`device-features-v5`,
> chốt cùng ngày): mục 3.4, 5; sửa 2026-12-23 (`device-features-v6`, chốt cùng ngày): mục 1, 3.4, 4.1,
> 4.3; sửa 2026-12-27 (`device-features-v7` và `v8`, chốt cùng ngày): mục 3.4.** Kết quả ở mục 3.3 và 4.2 là của dữ liệu SYNTHETIC: chỉ kiểm chứng code, không nói gì về thiết bị
> hay BP. Phần thời gian mẫu đã chạy trên bản ghi bring-up; cả đường từ bản ghi có lần cuff tới bảng RQ1
> chưa chạy trên dữ liệu thiết bị.

Ba bước, mỗi bước dùng đầu ra của bước trước:

| Bước | Code | Config | Đầu ra |
| --- | --- | --- | --- |
| Ingest phiên | `software/device/session_ingest.py` | `configs/data/device_session_v2.json` (`window`, `timebase_model`; từ 2026-11-27) | Thời gian mẫu, sự kiện, cửa sổ cuff, tóm tắt phiên ([quy ước dữ liệu](../data_convention.md) mục 4) |
| Mốc, PAT, cờ SQI | `software/device/features.py`; cử động: `software/device/motion.py` (từ 2026-12-23) | cùng config (`signal`, `pat_validity`, `sqi_hardware`, `ecg_orientation`, `motion_sqi`, `latency_setup`, `checked_time_span`) | `cuff_features.csv`, `cuff_features.json` |
| Phân tích RQ1 | `software/evaluation/rq1_analysis.py` | `configs/analysis/rq1_analysis_v2.json` (biên độ dạng log, chốt 2026-12-10; `rq1_analysis_v1.json` giữ để đối chiếu) | `report.json`, `summary.md`, `cuff_predictions.csv`, ba hình (PNG, PDF; từ 2026-12-23) |
| Dữ liệu thử | `software/device/synthetic_session.py` | tham số trong `SessionSpec` | Luồng byte V0.2 có dạng sóng, metadata, đáp án |

## 1. Lệnh

```powershell
# Một bản ghi + nhật ký cuff -> cửa sổ, đặc trưng theo lần cuff
.\.venv\Scripts\python.exe scripts\device_session.py --recording <thư mục bản ghi> --cuff-log <cuff_log.csv> --output <thư mục mới>
# Mọi bảng đặc trưng -> RQ1 (G5 chỉ còn lệnh này)
.\.venv\Scripts\python.exe scripts\run_rq1_analysis.py --features <a>\cuff_features.csv <b>\cuff_features.csv --session-indexes <buổi a>\session_index.json <buổi b>\session_index.json --adjudication <session_adjudication.csv> --planned-visits <planned_visits.csv> --output <thư mục mới>
# Chạy thử có che nhãn trong lúc thu: cùng tham số, thiếu tham số nào thì được liệt kê
.\.venv\Scripts\python.exe scripts\rq1_trial_run.py --features <a>\cuff_features.csv <b>\cuff_features.csv --session-indexes <buổi a>\session_index.json <buổi b>\session_index.json --planned-visits <planned_visits.csv> --output <thư mục mới>
```

`--session-indexes` nhận chỉ mục **mới nhất** của từng thư mục buổi, đặt trong chính thư mục buổi
(`data/raw/SUB###/S00n/session_index*.json`): lần chạy đọc cả `cuff_log.csv` và nhật ký buổi cạnh nó để
biết chỉ mục còn đúng hay đã cũ (thêm 2026-12-23).

Thêm 2026-11-27 (SAP mục 2, chốt cùng ngày):

- **`cuff-log-v2`.** `device_session.py` đọc cả v1 và v2 (`cuff_log_version` theo dòng tiêu đề),
  nhưng từ chối v1 với dữ liệu người (`subject_id` dạng `SUB###`), vì thiếu liên kết đo lại thì một
  lượt đo lại thành một vị trí riêng. `read_cuff_log` kiểm liên kết trên cả nhật ký, mọi bản ghi:
  chỉ M0, lượt được đo lại phải ở dòng trước, không phải `device_error`, `no_result` chỉ khi lượt
  trước không ra số, mỗi lượt bị đo lại tối đa một lần, tối đa 2 lượt đo lại mỗi buổi, `t0` của
  lượt đo lại sau `t0` của lượt nó đo lại khi cùng bản ghi và phiên MCU, không quá số lượt gốc của
  lịch (M0 hai, M1 một, M2 một), không có dòng thiếu hay thừa cột. Điều kiện
  "cử động ghi trước `t0`" nằm trong nhật ký buổi của ứng dụng buổi đo, ingest không thấy. Bảng
  đặc trưng có thêm `repeat_of_event_id`, `repeat_reason`; provenance ghi `cuff_log_version`.
- **Bảng xét duyệt phiên** (`session-adjudication-v1`, CSV, cột `subject_id, recording,
  raw_session_id, adjudicated_session_id, visit_date_local, disposition, reason, evidence,
  reviewer_1, reviewer_2, decided_date`). Bắt buộc với dữ liệu không phải SYNTHETIC; kiểm sau cổng
  provenance. SHA-256 của bảng ghi lúc khóa bảng (trước khi phát hành kết quả) vào
  `configs/data/session_adjudication_lock.json` (`session-adjudication-lock-v1`: `version`,
  `sha256`, `locked_date`; không chứa mã người), file này phải được commit và chưa đổi với dữ liệu
  thật; hash khác thì dừng. Mỗi (`subject_id`, `raw_session_id`, `recording`) một dòng (sửa 2026-12-23:
  hai buổi của một người dùng chung tên bản ghi `cal1`, `meas1`, nên trước đó dòng buổi 2 bị coi là
  trùng); mã người, mã buổi gốc, bản ghi
  và bằng chứng không được trống; hai người xét khác nhau; ngày `YYYY-MM-DD`; `visit_date_local`
  phải bằng ngày tại nơi đo (UTC+07:00) của lúc bắt đầu bản ghi. Người có `pilot` ở bất kỳ dòng nào,
  kể cả dòng bị bỏ, vẫn là pilot. Một lượt chạy không được trộn bảng thật với bảng SYNTHETIC. `keep` giữ
  phiên, `remap` đổi sang phiên còn lại, `extra_visit` và `quarantine` bỏ bản ghi khỏi mọi phân
  tích RQ1; ba loại sau cần lý do. Dòng thật không có trong bảng, hay có `raw_session_id` khác mã
  phiên trong bảng đặc trưng, thì dừng. Bảng đặc trưng không bị sửa. Report ghi
  `session_adjudication` (số dòng theo loại, bản ghi theo loại, mục không có dòng nào, SHA-256).

Thêm 2026-12-23 (chốt cùng ngày):

- **Chỉ mục buổi `session-index-v2`** và các điều kiện dừng: [quy ước dữ liệu](../data_convention.md)
  mục 4.6. Bảng được ghép theo người, buổi, bản ghi, phiên MCU và SHA-256, vì mọi bảng rỗng có cùng hash.
- **Bản ghi bị ngắt** (không có manifest): `run_interrupted` ghi một bảng chỉ có nhãn, mang cờ
  `recording:interrupted` và `ppg:led_not_locked`. Tín hiệu không được đọc.
- **Sổ lịch đo dự kiến** (`--planned-visits`, bắt buộc với dữ liệu thật): quy ước dữ liệu mục 4.7. Report
  ghi `counts.planned`: buổi và lần cuff dự kiến, đã bấm, có nhãn, theo phiên và pha.
- **Chạy thử có che nhãn** (`rq1_trial_run.py`, [SAP v1](sap_v1.md) mục 12), dùng chung `load_inputs` và
  `analyze_and_write` với lần chạy thật:
  - SBP và DBP bị thay bằng số giả (seed cố định) ngay sau khi đọc CSV. Của một số đo chỉ giữ lại việc nó
    có hay không. Trạng thái cuff, `safety_stop` và lý do lỡ buổi vẫn như trong nhật ký.
  - Phép kiểm nào hỏng thì ghi lại rồi chạy tiếp; phép kiểm cần kết quả của phép đã hỏng thì bỏ qua. Buổi
    chưa diễn ra (`outcome` trống) được chấp nhận.
  - Toàn bộ phân tích, bảng và hình chạy trong thư mục tạm rồi xóa. Chỉ báo số fold và mô hình không khớp
    được.
  - Ra hai file: `trial_report.json` và `trial_summary.md`. Có mã người, nên để ngoài Git.
  - Test `tests/test_rq1_trial_run.py`: đổi hết số huyết áp thật thì hai file không đổi một ký tự nào,
    trừ giờ tạo.

Dữ liệu người: output của `device_session.py` ghi vào
`data/interim/<subject_id>/<session_id>/<recording>/`. Script từ chối ghi vào `data/raw/` và từ
chối ghi đè. Với dữ liệu không phải SYNTHETIC, `run_rq1_analysis.py` từ chối chạy khi `status`
của config chưa là `LOCKED`, hoặc khi chính file config đã truyền, `sap_v1.md` hay một file code
trong `LOCKED` (phân tích, CI, mô phỏng, provenance, ingest, đặc trưng) chưa được Git theo dõi hay
khác HEAD (SAP mục 12; sửa 2026-11-13, duyệt 2026-11-14). Report ghi `approval_committed`.

Thêm và duyệt 2026-11-14: `LOCKED` gồm cả toàn bộ code của bước tính đặc trưng
(`device_session.py` và mọi module nó import, danh sách `CODE`; test so danh sách với đồ thị
import) và config đặc trưng `device_session.CONFIG`. Từ 2026-11-27 config này là
`configs/data/device_session_v2.json`, trước đó là v1. Mỗi `cuff_features.csv` phải có
`provenance.json` do `device_session.py` ghi cạnh nó. Với dữ liệu thật: provenance phải ghi
workspace sạch, có commit, hash code và config bằng hash của các file đang khóa. Với mọi bảng có
provenance: `source_type` của dòng phải khớp provenance, nên bảng thiết bị bị gắn nhầm SYNTHETIC
sẽ bị từ chối. Report ghi `feature_provenance`.

Sửa 2026-11-14 sau khi thảo luận (duyệt 2026-11-14): `provenance.json` ghi hash của
`cuff_features.csv` và `cuff_features.json` (`outputs_sha256`); runner từ chối bảng không
khớp hash này, nên không thể đặt bảng khác hay bảng đã sửa cạnh một provenance. Với dữ liệu
thật, `git_commit` phải là commit có thật của repo và chứa đúng code và config đã ghi trong
provenance. Danh sách khóa có thêm các `__init__.py` của package cha (Python chạy chúng khi
import). Endpoint 5 và 7 báo thêm `confirmatory: false`, số người còn được đánh giá, cờ dưới
15 người, và tách số lần cuff có cờ thành số bỏ khỏi tập học và số bỏ khỏi tập đánh giá.

Sửa 2026-11-14 sau khi thảo luận lần hai (duyệt 2026-11-14):

- "Chưa đổi so với HEAD" giờ so cả nội dung: file được băm như Git lưu (cùng bộ lọc dòng) rồi so
  với blob của HEAD. Trước đó chỉ dùng `git diff`, nên file đánh dấu `assume-unchanged` hay
  `skip-worktree` có thể khác HEAD mà không bị thấy. Hàm `committed_unchanged` dùng chung với
  runner B2, B5.
- **Phạm vi của cổng.** Cổng chặn việc chạy nhầm dữ liệu thật trên code hay config chưa commit,
  khi chạy bằng hai script. Nó không chặn người cố ý lách: gọi thẳng `analyze()` hay
  `device_session.run()` trong Python không qua cổng; hash trong `provenance.json` chỉ chứng minh
  bảng khớp với file provenance đặt cạnh nó, không chứng minh commit đã ghi là commit thật sự đã
  tạo ra bảng, vì provenance là file sửa được. Kết quả RQ1 chỉ được báo từ `report.json` do
  `run_rq1_analysis.py` ghi, trên bảng do `device_session.py` tạo từ bản ghi gốc còn đúng SHA-256.

## 2. Ingest (việc F)

- Kiểm bản ghi theo manifest của logger. Thiếu manifest, lệch SHA-256, lệch số packet hay số mẫu
  thì dừng. Không sửa, không nội suy.
- Thời gian mẫu theo Packet Schema V0.1 mục 5.3: hồi quy mốc theo chỉ số mẫu cho từng chuỗi, trừ
  độ trễ hiệu dụng L của metadata, cộng offset khe PPG theo `LED_PW` của `0xD2`. Hồi quy cho luôn
  tốc độ thực của từng kênh.
- Cửa sổ theo protocol 6.2 và 6.4: lưu `[t0 − 60 s, t0)`; phân tích 10/20/30/60 s; đoạn bơm
  `[t0, cuff_end]`; với M1/M2 kiểm cửa sổ có nằm sau mốc pha (mã 4) không.
- Khoảng cách khe PPG theo `LED_PW` lấy từ `software/device/max30101.py` (datasheet MAX30101
  Table 11); trước 2026-11-15 ingest lấy hằng số này từ module SYNTHETIC, nên test ingest và bộ
  tạo dùng chung một giá trị và không bắt được giá trị sai. A4 kiểm giá trị này trên bàn.
- Tiêu chí A3 trên mọi bản ghi (thêm 2026-11-15, chốt 2026-12-10): trung vị phần dư của hồi quy mốc theo
  khối 10 s, lớn nhất theo trị tuyệt đối, ghi ở cột `residual_block_max_us` của `timebase.csv`;
  vượt 0,2 ms thì có cờ phiên `<kênh>:chain<k>:timebase_residual_above_a3`. Khối cuối ngắn hơn
  5 s gộp vào khối trước, để vài mốc cuối không mang riêng jitter của chúng; chuỗi dưới 3 mốc
  không đánh giá được (ô trống). Chỉ báo, không đổi thời gian mẫu; khi đó một đường thẳng cho
  cả chuỗi không còn đủ (kế hoạch đo đồng bộ mục 9).
- Test (`tests/test_device_ingest.py`, luồng qua `packet_logger.record`): số packet, tốc độ thực
  (−40 và +2 500 ppm đặt trước, sai ≤ 5 ppm), packet mất chèn cố ý (ECG 2, PPG khe 1 một packet,
  8 mẫu), thời gian mẫu so với thời gian thật (≤ 60 µs), metadata hay output bị sửa thì báo lỗi,
  nhật ký cuff trỏ sai sự kiện thì báo lỗi.

## 3. Mốc và PAT ở tần số thiết bị (việc G)

### 3.1. Ghép hai trục thời gian

ECG và PPG giữ thời gian mẫu riêng trên cùng đồng hồ MCU. `fiducials.Channel` nhận thẳng các thời
gian này (`timestamps`), nên mốc R và chân sóng ra trên cùng đồng hồ và PAT = chân sóng − R.
Không resample, không dịch kênh. Một kênh thiếu L thì PAT không được tính
(`pat:upstream_delay_unknown`), như `features-sqi-v2`.

### 3.2. Sai số lượng tử hóa dự kiến

- Đỉnh R chọn trên mẫu: sai tới nửa chu kỳ ECG, 0,98 ms ở 512 sps.
- Chân sóng chọn trên mẫu (`valley_min`): tới nửa chu kỳ PPG, 2,5 ms ở 200 sps. Chân sóng
  `tangent` của `features-sqi-v1` nằm giữa hai mẫu.
- Tổng do lấy mẫu: tới 0,98 + 2,5 ≈ 3,5 ms trong trường hợp xấu nhất, chưa kể jitter mốc và sai
  số của L. Với `tangent` trên sườn lên tuyến tính, chỉ còn phần của R.

### 3.3. Kết quả test (`tests/test_device_features.py`, SYNTHETIC)

- Bộ tạo đặt PAT hằng (200 ms), PAT trôi (170 → 260 ms), PAT nhảy bậc (150 → 210 ms) kèm lệch
  clock (PPG +3 000 ppm, ECG −60 ppm). Sai số PAT của mọi cặp ≤ 0,98 ms + 0,15 ms (phần hồi quy
  mốc), ở cả ba màu.
- Nhịp lỡ (một xung PPG bị bỏ): R đó có trạng thái `no_foot`, cửa sổ có cờ `pat:unmatched_beats`.
- Đoạn nhiễu nặng trong cửa sổ: có cờ `ppg:shape_inconsistent` hoặc `pat:unmatched_beats`;
  cửa sổ sạch không có cờ.
- Mất một packet PPG trong cửa sổ: cờ `stream:gap`, kênh đó có `ppg:time_gap` và không có PAT;
  hai khe còn lại không bị ảnh hưởng.
- Test PulseDB cũ không đổi (`week04.py` chỉ nhận thêm giá trị split `device`).
- Thêm 2026-11-15:
  - các test thời gian ở trên chạy với `filter_mode = none` để tách riêng phép ghép trục;
  - trôi nền (ECG khoảng 3 lần đỉnh R, PPG khoảng 4 lần biên độ xung, đỉnh–đỉnh): không lọc thì
    chỉ tìm được 8/34 đỉnh R; với bộ lọc của config tìm đủ 34, sai số PAT lớn nhất 2,7 ms,
    trung bình +1,2 ms do bộ lọc làm tròn góc của sườn lên tuyến tính (mục 3.4);
  - PPG dừng ngay sau đầu cửa sổ (còn 0,32 s): kênh đó có cờ `pat:no_foot_span`, không có PAT,
    buổi vẫn chạy tiếp; trước đó lỗi này làm dừng cả buổi;
  - `led_lock_status` đủ các trường hợp (mục 4.3 ý 19), và cờ `ppg:led_not_locked` tới được bảng
    theo lần cuff.

### 3.4. Ghi chú và giới hạn

- **Quy tắc thời gian ECG (thêm 2026-11-21, `device-features-v2`;
  [kế hoạch đo đồng bộ](../../hardware/test_reports/sync_10min_test_plan.md) mục 11.4).**
  `device_session.py` chạy A10 (`software/device/ecg_anchor_residual.py`) trên mọi packet của
  bản ghi và gắn trạng thái cho từng packet ECG (`annotate_ecg_timing`). Cửa sổ có packet ECG bị
  A10 gắn cờ hay chưa chấm được (10 s đầu mỗi chuỗi), hoặc mang STATUS bit 3, có cờ
  `ecg:timing_unverified` hay `ecg:afe_error` và **không tính PAT**; đặc trưng PPG và ECG khác
  vẫn tính, nên lần cuff đó đi theo đúng đường "mất ECG" của SAP. `hardware_flags` từ chối packet
  ECG chưa gắn trạng thái, để không bỏ sót quy tắc. Trạng thái A10 gán theo từng dòng packet,
  nên bản sao (`duplicate`) không lấy trạng thái của packet gốc; packet của cửa sổ lọc theo cả
  phiên thiết bị lẫn phiên bản schema. Test: `tests/test_device_features.py` (cửa sổ trong 10 s
  đầu, bước 1,953 ms, bit 3, packet chưa gắn trạng thái), `tests/test_device_ingest.py` (bước
  1,953 ms sinh trước khi mã hóa, qua logger và `device_session.py`: cuff chứa bước mất PAT,
  cuff sạch giữ PAT, cả hai giữ đặc trưng PPG và ECG), `tests/test_ecg_anchor_residual.py`.

- **Hướng tín hiệu PPG (chốt 2026-11-25).** Số đếm MAX30101 giảm khi máu tăng ở thì tâm thu, nên
  `device_session_v1.json` đặt `ppg_polarity = −1`; bộ sinh SYNTHETIC (`synthetic-device-session-v2`)
  sinh số đếm giảm theo mạch, ánh sáng kích thích đồng bộ vẫn làm số đếm tăng. Định nghĩa chân sóng
  cho dữ liệu thiết bị: [device_ppg_foot_definition_v1.md](device_ppg_foot_definition_v1.md) (bản
  nháp). Test: `tests/test_device_features.py` (hướng số đếm của bộ sinh, ánh sáng kích thích, lật
  sai thì PAT lệch).

- **PAT neo theo R (`device-features-v4`, 2026-11-25; sửa ở v5, mục ngay dưới; bản nháp chưa
  khóa).** Chân sóng dùng cho PAT
  lấy từ `fiducials.feet_after_r` (`rise-after-r-v1`): sườn lên đầu tiên sau R đủ 30 % biên độ cục bộ,
  tiếp tuyến tại bước dốc nhất cắt mức đầu sườn; mỗi R một trạng thái (`ok`, `out_of_range`,
  `no_rise`, `ambiguous`, `edge`) lưu trong `pat_validity` (`r_status`, `foot_status`,
  `foot_per_r_s`); PAT của nhịp `ok` qua quy tắc khoảng và MAD. Đặc trưng chỉ dùng PPG vẫn từ
  `features-sqi-v2`; cờ ghép nhịp cũ ở `legacy_pat_flags`. Config: khối `pat_foot` (bắt buộc).
  Định nghĩa và giới hạn: [device_ppg_foot_definition_v1.md](device_ppg_foot_definition_v1.md).
  Test: `tests/test_feet_after_r.py`, `tests/test_device_features.py`.

- **`device-features-v5` (sửa 2026-12-10, chốt 2026-12-10; trước G2).** Năm thay đổi, mỗi thay đổi có
  test trong `tests/test_device_features.py` hoặc `tests/test_feet_after_r.py`:
  1. **Mẫu ECG phục hồi nhanh.** Firmware bật fast recovery tự động (`firmware/drivers/max30001.c`).
     Mẫu ETAG `001`/`011` giữ bước thời gian nhưng không giữ điện áp: `ecg_values` thay điện áp bằng
     nội suy tuyến tính theo thời gian giữa hai mẫu hợp lệ gần nhất, trước khi lọc và tìm R, nên bit
     điện áp của hai tag này không bao giờ vào bộ tìm R. Có mẫu như vậy trong đoạn ECG mà bộ lọc thực
     dùng (cửa sổ và phần đệm sau khoảng hở cuối cùng, mục 4) thì gắn `ecg:fast_recovery`
     (`hardware_quality.ecg_fast_recovery_samples` ghi số mẫu);
     cờ này **chặn PAT** như `ecg:lead_off`, đặc trưng PPG vẫn tính. Thường thì mẫu kịch biên ngay
     trước lúc fast recovery bật đã làm `ecg:lead_off` gắn cờ; cờ mới là lớp phòng thủ khi các mẫu
     đó không có trong bản ghi.
  2. **Mép cửa sổ.** `stream:gap` cũng gắn khi mẫu đầu của một kênh muộn hơn đầu cửa sổ, hay mẫu cuối
     sớm hơn t0, quá `gap_factor` chu kỳ mẫu (1,5; cùng dung sai với khoảng hở của
     `fiducials.prepare`). Trước v5 chỉ xét lỗ giữa mẫu đầu và mẫu cuối, nên mất 20 s đầu cửa sổ
     không bị gắn cờ.
  3. **Trần và sàn ADC của PPG.** Mỗi mẫu so với trần của trạng thái MAX30101 hiệu lực tại thời điểm
     của nó (trạng thái cuối tại hay trước mẫu), thay vì trạng thái cuối của cả phiên. Mẫu bằng 0
     (hết ánh sáng, hoặc triệt ánh sáng nền trừ hết) cũng tính là bão hòa, kể cả khi không biết trần;
     `hardware_quality.<màu>_ceiling_unknown_fraction` ghi tỉ lệ mẫu chưa biết trần (với các mẫu đó
     tỉ lệ bão hòa chỉ đếm sàn).
  4. **Lọc có đệm.** Mỗi kênh được lật hướng và lọc zero-phase một lần trên các mẫu liền mạch của
     [đầu cửa sổ − 5 s, t0) (`FILTER_PAD_S`), rồi mới cắt về cửa sổ; **không dùng mẫu nào sau t0**.
     Mỗi kênh quyết định riêng: kênh không đệm được (khoảng hở trong cửa sổ hay ngay trước nó) thì lọc
     trên chính cửa sổ như trước v5, các kênh khác giữ phần đệm, nên đặc trưng PPG không phụ thuộc
     trạng thái của ECG. Cửa sổ có mẫu thô không qua kiểm của `fiducials.prepare` (thiếu, phẳng, không
     hữu hạn, thời gian) vẫn bị gắn cờ như trước. Kênh có mẫu thô qua kiểm nhưng quá ngắn để lọc thì
     vào thô, mang cờ `<kênh>:too_short_for_filter` và không cho mốc nào; các kênh khác giữ cách chuẩn
     bị của mình (sửa 2026-12-10; trước đó cả cặp ECG–màu PPG về cách xử lý trước v5, nên đặc trưng
     PPG còn phụ thuộc ECG trong trường hợp này). Không lọc (`filter_mode` là "none") thì không đệm,
     vì đệm không đổi mẫu nào. `filter_pad_s` ghi số giây đệm của từng kênh (`None` khi không đệm).
     Lý do đệm: kiểm SYNTHETIC ngày 2026-12-10 (200 sps, băng 0,5–8 Hz bậc 2): lọc trên cửa sổ đã cắt làm chân
     sóng lệch tới 1,2 ms ở nhịp cách mép dưới 0,5 s, 0,16 ms ở 1–2 s, dưới 0,02 ms từ 2 s trở đi.
     Đệm 5 s bỏ được phần lệch ở đầu cửa sổ mà ít lấy sự kiện xa trước cửa sổ; mép t0 vẫn còn phần
     lệch đó vì không dùng mẫu sau t0. Cuff đo tay phải, PPG ở tay trái (protocol K1), nên phần đệm
     không có đoạn cuff ép mạch của PPG. Đánh giá bộ lọc trên bản ghi G2 vẫn là việc còn lại của
     [SAP v1](sap_v1.md).
  5. **Chân sóng.** Theo [device_ppg_foot_definition_v1.md](device_ppg_foot_definition_v1.md) mục 3
     (sửa cùng ngày): luật nối đoạn tính theo 10 ms, và sườn chỉ đạt 30 % thang ở hay sau R kế tiếp
     thì nhịp là `ambiguous`.

- **`device-features-v6` (chốt 2026-12-23; trước G2).** Test ở `tests/test_device_features.py`,
  `tests/test_device_ingest.py`, `tests/test_device_motion.py`:
  1. **Hướng ECG.** Dán nhầm dây LA và RA làm đạo trình I lộn ngược; bộ tìm đỉnh khi đó lấy S hay Q làm R,
     mốc lệch khoảng 30 ms và ngoài hướng sóng ra không để lại dấu vết nào. `ecg_orientation` xét nhịp
     trung vị của mỗi cửa sổ theo quy tắc P4 của SAP bài 1 (viết riêng, để sửa bài 1 không làm đổi bảng
     thiết bị; test so hai bản). Kết quả là `upright`, `inverted` (cờ `ecg:inverted`) hoặc `unclear` (cờ
     `ecg:orientation_unclear`); hai trạng thái sau **không tính PAT**. HR, RMSSD và đặc trưng PPG vẫn
     tính. R và S cao gần bằng nhau thì từ v8 xét theo thứ tự hai sóng (dưới đây). Không tự lật tín hiệu:
     khi dây đã đúng mà QRS vẫn hướng xuống thì đỉnh dương lớn nhất chưa chắc là R. Cửa sổ độ nhạy ngắn hơn
     30 s lấy hướng của cửa sổ chính, vì 10 s có thể không đủ 10 nhịp (quy tắc cho lúc viết: hiện code chỉ
     tính đặc trưng ở cửa sổ chính, chưa tính ở cửa sổ độ nhạy).
     Hệ quả đã biết: người có trục điện tim lệch phải nhiều mất PAT ở mọi lần cuff và được đếm trong
     báo cáo. Kiểm trên bản ghi G2 của thành viên nhóm, dây đúng và dây đổi chỗ
     ([SQI v1](sqi_specification_v1.md) mục 6).
  2. **Điều kiện của L.** So với khối `latency_setup` của config, ở hai mức:
     - *cả bản ghi* (`latency_setup_problems`): bo, bản dựng firmware, mô hình trục thời gian và chính giá
       trị L, nên hai buổi không thể dùng hai giá trị L khác nhau;
     - *từng cửa sổ* (`window_setup_problems`): thanh ghi hai AFE theo trạng thái `0xD2` có hiệu lực trong
       cửa sổ, mốc thời gian đọc từ FIFO (mốc `SAMP` có L riêng, chưa đo), và hồi quy theo đoạn còn hợp lệ
       (hỏng thì trục lùi về một đường thẳng, không phải mô hình lúc đo L). Trạng thái chip bắt đầu sau
       cửa sổ không xác nhận được gì cho cửa sổ đó.

     Khác một điểm thì cờ `pat:latency_setup_differs`, không có PAT, và cửa sổ được cắt trên trục **chưa
     trừ L** (`without_latency`). L ghi sai 100 ms mà vẫn trừ thì cửa sổ lấy cả mẫu sau `t0`, tức lúc cuff
     đang bơm. Đặc trưng PPG của cửa sổ đó vẫn tính.
     PAT còn cần `clock_id` trong metadata; thiếu thì cờ `pat:clock_unverified` và PAT để trống.
  3. **Cử động từ IMU** (`motion.py`): mỗi cửa sổ chính có đúng một trạng thái, `motion`,
     `no_motion_detected` hoặc `not_evaluable`. Quy tắc bias gyro, khoảng 30 s nghỉ và cách ghép sáu trục ở
     [SQI v1](sqi_specification_v1.md) mục 3.2. Cờ `motion` và `motion:not_evaluable` không dừng phép tính
     nào; metadata thiếu tốc độ danh định của IMU thì chỉ mất cờ cử động, ECG và PPG vẫn chạy tiếp.
  4. **`time:outside_checked_span`**: cửa sổ của bản ghi thiết bị không nằm trọn trong [602,04; 4 202,04) s
     của đồng hồ MCU. Chỉ dùng cho endpoint 15 của SAP.
  5. **Độ rộng 50 %** cần ít nhất 3 nhịp đo được độ rộng (`ppg:too_few_half_height_pulses`), như các đặc
     trưng PPG khác cần 3 chân sóng. Trước đó trung vị của một nhịp cũng được nhận.
  6. **Đổi độ rộng xung LED giữa phiên** không làm mất tên màu của khe nữa, nên đặc trưng PPG của cả phiên
     vẫn còn. Chỉ khoảng cách khe của đỏ và hồng ngoại là không biết (`slot_offset_unknown`); PAT ở các cửa
     sổ sau lúc đổi bị chặn theo ý 2.

- **`device-features-v7` (chốt 2026-12-27; trước G2): ECG không thấy QRS.** Quy tắc tuột điện cực (ngay
  dưới) chỉ bắt được khi tín hiệu kịch biên. Lượt ghi 2026-12-24 có ECG phẳng suốt 14 phút mà không bật
  cờ nào ([bring-up](../../hardware/test_reports/2026-11-20_v1_bringup.md) mục 12.23), còn bộ tìm đỉnh lấy
  nhiễu làm đỉnh R: với ECG tổng hợp chỉ có nhiễu, bản v6 vẫn cho PAT ở 15–28 % cửa sổ.
  - *Phép đo* (`ecg_amplitude_mv`, khối `ecg_amplitude` của config): chặn 50 Hz (Q 3, xuôi rồi ngược),
    bỏ 1 s ở mỗi đầu cửa sổ vì ở đó bộ lọc còn dao động, rồi lấy nhịp trung vị như `ecg_orientation`; số
    đo là độ lệch lớn nhất của nhịp đó khỏi mức nền, lên hay xuống. Nhiễu ngẫu nhiên ít có dạng chung
    quanh các đỉnh của nó, nên nhịp trung vị của nó nhỏ kể cả khi từng đỉnh thì lớn. Bộ chặn 50 Hz rộng
    (Q 3) vì khi điện lưới lệch 0,2 Hz, bộ hẹp (Q 10) còn để lọt đủ nhiễu để làm một QRS 0,3 mV trông như
    0,14 mV (tín hiệu tổng hợp).
  - *Hệ quả*: dưới 0,15 mV thì cờ `ecg:low_amplitude` và ECG của cửa sổ coi như không có: không đỉnh R,
    không PAT, HR, RMSSD, không xét hướng. Đặc trưng PPG không đổi. Dưới 5 nhịp thì số đo để trống và
    hướng tính là không rõ (`ecg:orientation_unclear`), nên cũng không có PAT.
  - *Căn cứ của 0,15 mV* (bản nháp; bản ghi bring-up của nhóm, không có huyết áp): mọi cửa sổ có các nhịp
    đều và giống nhau nằm trên ngưỡng (17 cửa sổ 30 s, nhỏ nhất 0,36 mV; 83 cửa sổ 10 s, nhỏ nhất
    0,23 mV); cả năm cửa sổ 30 s của hai bản ghi không thấy QRS (`2026-11-24_ecg_person_direct`,
    `2026-12-02_ecg_normal_2`) nằm dưới (0,03–0,13 mV). Thu nhỏ 15 cửa sổ có QRS rõ rồi cộng nhiễu trắng tới
    0,1 mV: QRS cao từ 0,30 mV không bị gắn cờ lần nào; 0,25 mV bị gắn tới 23 % số cửa sổ, 0,20 mV tới 85 %.
  - *Giới hạn*: cử động hay nhiễu cơ mạnh vẫn có thể lọt qua; người có QRS dưới 0,15 mV ở đạo trình này
    không có PAT; lượt ghi 2026-12-24 chưa chạy lại bằng phép đo này. Khóa ngưỡng theo
    [SQI v1](sqi_specification_v1.md) mục 6.

- **`device-features-v8` (chốt 2026-12-27; trước G2): hướng ECG khi R và S cao gần bằng nhau.** Từ v6, sóng nhỏ
  cao hơn 60 % sóng lớn thì hướng là `unclear`, nên người có QRS dạng RS mất PAT ở mọi lần cuff dù ECG rõ.
  Bản ghi bring-up `2026-12-08_body_trial` là một ví dụ: R +0,6 mV, S −0,6 mV, cả 8 cửa sổ 30 s đều `unclear`.
  - *Quy tắc mới* (`ecg_orientation`, như P4 của [SAP bài 1](sap_paper1_v0.md) sửa cùng ngày): tỷ số từ 0,6
    trở xuống thì như cũ, theo sóng lớn hơn. Trên 0,6 thì theo sóng đến trước, khi ít nhất 80 % số nhịp có
    cùng thứ tự (`order_min_share`): R trước S là `upright`, dạng lật ngược là `inverted`. Không đủ 80 % thì
    `unclear`.
  - *Vì sao cần 80 %*: nhiễu không có QRS cũng cho hai phía gần bằng nhau, nhưng thứ tự khác nhau giữa các
    nhịp. Trên 1.500 cửa sổ nhiễu mô phỏng 30 s, 905 cửa sổ có tỷ số trên 0,6 và 3 cửa sổ được gán hướng theo
    thứ tự; bỏ điều kiện này thì cả 905 được gán.
  - *Trên bản ghi bring-up* (đạo trình I, không có huyết áp): cả 8 cửa sổ của `2026-12-08_body_trial` và cả 3
    cửa sổ của `2026-12-02_ecg_wristboard_4` nay là `upright`, 100 % số nhịp có R trước. Các bản ghi nhiễu hay
    có cử động vẫn có cửa sổ `unclear`.
  - *Giới hạn*: Q sâu gần bằng R đứng sau nó cho cùng thứ tự với RS lật ngược, nên người có dạng QRS này bị
    gắn `ecg:inverted` dù dây đúng; trước đây là `unclear`, cả hai đều không có PAT. Người có S sâu hơn hẳn R
    vẫn bị gắn `ecg:inverted`.
  - `hardware_quality.ecg_orientation_order_share` ghi tỷ lệ nhịp có cùng thứ tự; để trống khi hướng theo sóng
    lớn hơn.

- **Tuột điện cực ECG từ tín hiệu (chốt 2026-11-24, cài từ `device-features-v3`, giữ ở v4 tới v8;
  [bring-up](../../hardware/test_reports/2026-11-20_v1_bringup.md) mục 9.10).** STATUS bit 2 không
  còn là cờ: trên breakout v2 cờ lead-off của chip bật cả khi tiếp xúc tốt. `ecg_lead_off` gắn
  `ecg:lead_off` khi một mẫu ECG trong `[đầu cửa sổ − 30 s, t0)` có \|mã\| ≥ 35 / 50 × 2^17
  (35 mV trên thang ±50 mV), nên 30 s sau mẫu kịch biên cuối cùng (điện cực vừa gắn lại) cũng bị
  gắn cờ; cửa sổ đó **không tính PAT**, đặc trưng PPG vẫn tính (như quy tắc thời gian ECG ở trên).
  Chỉ mẫu hợp lệ (ETAG `000`, `010`) được xét; từ phục hồi nhanh (`001`, `011`) không mang điện áp
  hợp lệ (bản ghi người 2026-11-24 không có từ nào như vậy, kể cả lúc kịch biên). Từ
  `device-features-v5` các từ này còn bị loại khỏi tín hiệu ECG và chặn PAT (mục ngay dưới).
  `hardware_quality.ecg_max_abs_mv` ghi \|ECG\| lớn nhất của chính cửa sổ (có thể dưới mức trong
  lúc giữ 30 s); `ecg_lead_off_lookback_s` ghi số giây ECG có trong 30 s trước cửa sổ (thiếu khi có
  khoảng trống hay gần đầu bản ghi: tuột điện cực trước đó không thấy được). Mức mV giả định gain
  20 V/V: `check_ecg_gain` từ chối bản ghi có trạng thái chip với `ECG_GAIN` khác `00` ở bất kỳ lúc
  nào của phiên, và bản ghi DEVICE không có trạng thái chip đã cấu hình kèm `CNFG_ECG`. Ba giá trị ở
  `sqi_hardware` của `configs/data/device_session_v1.json` (giữ nguyên ở `device_session_v2.json`,
  config hiện hành từ 2026-11-27); `load_config` từ chối config thiếu
  chúng. Bộ sinh SYNTHETIC có đỉnh R 30 000 mã (khoảng 11 mV), không theo thang vật lý; test trôi
  đường nền đặt mức về hết thang. **Giới hạn:** quy tắc chỉ bắt tuột làm kịch biên như đã thấy; tiếp
  xúc trở kháng cao mà không kịch biên thì chỉ có `ecg:low_amplitude` (từ v7, ở trên) khi ECG còn rất
  nhỏ; một cú cử động rất mạnh có thể
  bị gắn cờ dù điện cực vẫn dính. Tiêu chí thêm chỉ xét sau khi có dữ liệu G2. Test:
  `tests/test_device_features.py` (mức ngay trên và dưới ngưỡng, hai cực, biên của khoảng giữ và
  cửa sổ, khoảng trống trước cửa sổ, từ phục hồi nhanh, bit 2 một mình, gain, config thiếu khóa).

- Sườn lên tuyến tính làm chân sóng `tangent` trùng mốc đặt. Khi có nhiễu, độ dốc lớn nhất bị
  nhiễu đẩy lên nên chân sóng `tangent` lệch muộn có hệ thống: ở nhiễu 0,2 % biên độ, lệch tới
  khoảng 10 ms trên dữ liệu giả (thử 2026-11-13). Đây là tính chất của phương pháp, không phải
  của việc ghép trục; việc chọn phương pháp chân sóng thuộc [Tuần 5](week05_fiducials_pat_validity.md).
- Mất một packet trong cửa sổ làm cả kênh của cửa sổ đó không có mốc (`time_gap`), như
  `features-sqi-v1`. Chưa tách đoạn liên tục.
- Cờ cử động tính từ `device-features-v6` (2026-12-23, ý 3 ở trên); ngưỡng của `motion-sqi-v0` vẫn là bản
  nháp, và độ trễ của IMU chưa đo.
- Ngưỡng SQI vẫn là đề xuất của [SQI v1](sqi_specification_v1.md), khóa trên G2.
- L của PPG chưa có giá trị thiết kế; PAT tuyệt đối có thể lệch cố định
  ([kế hoạch đo đồng bộ](../../hardware/test_reports/sync_10min_test_plan.md) mục 9–10).
- **Bộ lọc (đổi 2026-11-15, chốt 2026-12-10):** `filter_mode = zero_phase`, ECG 0,5–40 Hz, PPG
  0,5–8 Hz, Butterworth bậc 2 chạy xuôi rồi ngược trong từng cửa sổ (mặc định của
  `features-sqi-v1`). Trước đó config để `none`, trong khi bộ lọc thông cao số của MAX30001 đã
  tắt vì lọc 0,5 Hz được định làm offline
  ([đề xuất bo](../../configs/hardware/custom_board_proposal.md), 2026-10-25). Ngưỡng
  prominence bằng 0,2 lần biên độ đỉnh–đỉnh của cả cửa sổ, nên khi không lọc, trôi nền che phần
  lớn nhịp (mục 3.3). Đây là giá trị cho pilot, khóa trên pilot theo độ chính xác mốc, không theo
  sai số RQ1. Giới hạn đã biết, nêu khi thảo luận:
  - đệm mặc định của bộ lọc chỉ 15 mẫu (75 ms PPG, 29 ms ECG) và `edge_s` 0,1 s không chứng minh
    bộ lọc 0,5 Hz đã ổn định ở mép; ngưỡng prominence tính trên cả cửa sổ trước khi bỏ mép, nên
    quá độ ở mép có thể che nhịp bên trong. Sửa 2026-12-10 (`device-features-v5`, ý 4 ở trên):
    mép đầu cửa sổ nay có 5 s tín hiệu liền mạch phía trước; mép `t0` vẫn còn, vì không được dùng
    mẫu sau `t0`;
  - bộ lọc đổi hình thái: trên xung giả, thời gian lên tăng từ 103 lên 126 ms; độ lệch có thể đổi
    theo HR (trên xung giả, biên độ chênh 0,3 % giữa 70 và 90 nhịp/phút);
  - trước khi khóa: đo trên bản ghi G2 độ phủ nhịp, PAT, ΔPAT, biên độ, thời gian lên, độ rộng
    khi có và không có lọc; lọc trên đoạn dài hơn trước cửa sổ, không lọc qua khoảng trống hay
    đoạn bơm sau `t0` đã cài ở v5; ranh giới cấu hình (đổi mã LED hay `LED_PW` trong 5 s đệm) chưa
    được tách.

## 4. Phân tích RQ1 (việc H)

### 4.1. Ánh xạ với SAP v1

| SAP | Code |
| --- | --- |
| Mục 2: lần cuff hợp lệ, người đạt chuẩn, tập phân tích chính | `prepare`: `status = valid`; lần cuff có cờ `ppg:led_not_locked` ra khỏi hiệu chuẩn, phiên đạt, tập chính, tập học và endpoint 3, vào lại endpoint 6 (sửa 2026-11-15, chốt 2026-12-10; mục 4.3 ý 19); phiên đạt khi ≥ 2 lần cuff tính được PPG và PAT; người đạt chuẩn khi phiên 1 **và phiên 2** đều đạt (lý do loại `session1_not_passing`, `session2_not_passing`; sửa 2026-11-27: code trước đó nhận một phiên ≥ 2 bất kỳ, nên phiên 3 đạt cứu được phiên 2 trượt, trái SAP mục 2 sửa 2026-11-21); dòng có `session_id` khác đúng chữ S001, S002 thì dừng, thông báo kèm người, lần cuff và bản ghi (`_session_index`, tra chính xác vì `int()` đọc cả chữ số không phải ASCII; thêm 2026-11-27, chốt cùng ngày; protocol mục 3 không có phiên 3; áp sau bảng xét duyệt phiên); một lần cuff có `led_readjusted` ở phiên ≥ 2 thì **cả phiên** không đạt, ra khỏi tập chính và tập học; một dòng có `pilot` thì loại người đó. Ba cột 0/1 đọc qua một hàm `flag01`; dòng không phải SYNTHETIC thiếu cột thì dừng |
| Mục 2 (chốt 2026-11-27): một nhãn mỗi vị trí | `select_labels` trước mọi bước khác: vị trí là lượt gốc cùng chuỗi lượt đo lại của nó (kiểm lại liên kết như ingest, vì bảng SYNTHETIC vào thẳng); nhãn là lượt `valid` đầu tiên theo chuỗi, không xét tín hiệu. `valid` chỉ đúng ở lượt được chọn, `raw_valid` giữ kết quả cuff thật. Dòng không phải SYNTHETIC thiếu hai cột đo lại thì dừng. `counts.repeats`: lượt đo lại theo lý do, lượt hợp lệ không được chọn, vị trí thiếu nhãn theo pha |
| Mục 2 (chốt 2026-11-27): phiên 2 cách phiên 1 từ 7 tới 28 ngày | `session_windows`: hiệu ngày lịch tại nơi đo (`site_utc_offset` = +07:00 trong config) giữa lần bắt đầu sớm nhất của hai phiên, tính cả hai đầu (`session2_window_days`); ngoài khoảng thì `session2_outside_window`. `counts.session_windows` ghi số ngày từng người |
| Mục 3 endpoint 12–14 (chốt 2026-11-27) | Chạy lại toàn bộ qua `_rerun`: 12 bỏ mọi lượt đo lại; 13 `selection="motion_repeat"` (lượt gốc hợp lệ bị đo lại vì cử động thì lấy lượt đo lại hợp lệ đầu tiên); 14 `window_check=False`. Mỗi endpoint báo số người đạt chuẩn, lý do loại, số lần cuff chính thay đổi, số vị trí đổi lượt được chọn so với phân tích chính và người có vị trí đổi (`slots_changed`, `subjects_with_changed_slots`), vị trí thiếu nhãn theo pha. Endpoint 14 báo mọi sai lệch khoảng cách (`timing_deviations`, số ngày) tách khỏi người thật sự được đưa lại (`readmitted`, sớm, muộn); người bị loại vì lý do khác, như pilot, không được đưa lại. `skipped_by_phase` tách `not_valid` (không có kết quả cuff) và `valid_not_chosen` |
| Còn mở (ghi 2026-11-27) | Thiếu hẳn một bảng đặc trưng (một bản ghi, hay một phiên MCU chưa ingest) thì phân tích không thấy: thiếu bảng của lượt đo lại thì lượt gốc trông như đủ, endpoint 13 mất lượt thay. Đã cài 2026-11-27 ([đặc tả ứng dụng buổi đo](session_app_spec_v0.md) mục 10.1, điểm 12–13): `scripts/build_session_index.py` lập `session_index.json` mỗi buổi và dừng khi một lần cuff của nhật ký không nằm trong đúng một đầu ra ingest; `run_rq1_analysis.py --session-indexes` (bắt buộc với dữ liệu thật, kiểm trên mã phiên gốc, trước bảng xét duyệt) dừng khi bảng đặc trưng thiếu, thừa hay lặp một `event_id`, hay thuộc buổi không có index; SHA-256 của bảng xét duyệt lấy từ file khóa đã commit |
| Mục 2 (chốt 2026-12-23): một bộ mã LED cho cả hai buổi | `check_led_codes` đọc `led_locks` của chỉ mục sau xét duyệt mã phiên (`measured_visits`): buổi 1 có hơn một bộ mã hay mã không rõ, hay buổi 2 khác buổi 1 mà không có `led_readjusted`, thì dừng và nêu mã người |
| Mục 10 (chốt 2026-12-23): buổi và lần cuff không diễn ra | `check_planned_visits` so sổ lịch đo với các buổi đã đo và gắn số vị trí đã bấm (`slots_pressed` của chỉ mục); `_planned` đếm theo phiên và pha (`counts.planned`) |
| Mục 2, 3 (chốt 2026-12-23): mô tả người tham gia, endpoint 16 | `_participants`: khoảng giá trị và số đếm cho mọi người trừ pilot, và cho người đạt chuẩn. Endpoint 16 chạy lại toàn bộ sau khi bỏ người có `interarm_diff`; người chưa biết thì giữ và đếm |
| Mục 3 endpoint 15 (chốt 2026-12-10, cài 2026-12-23) | `_filtered` với cờ `time:outside_checked_span`; người có cửa sổ hiệu chuẩn mang cờ bị bỏ cả người |
| Mục 3 endpoint 5 (thêm 2026-12-23) | Chạy hai lần: `5_sqi_filtered` theo tập loại của config; `5_sqi_filtered_motion_known` bỏ thêm `motion:not_evaluable`. Mỗi endpoint kiểu lọc báo tứ phân vị \|ΔBP\| của lần cuff bị bỏ và được giữ |
| Mục 2, 9: ≥ 15 người đạt chuẩn | Dưới 15 vẫn chạy, report có `below_min_eligible` và `warnings` |
| Mục 4: BP₀, đặc trưng nền, Δ | Trung bình M0 hợp lệ phiên 1; trung vị đặc trưng trên các lần M0 đó. Config v2 (chốt 2026-12-10): biên độ vào mô hình là `ppg_log_amplitude` = ln `ppg_amplitude` (`derive`, thiếu khi biên độ ≤ 0), nên Δ là log tỉ số với nền; đặc trưng dẫn xuất và cột gốc ghi ở `DERIVED` |
| Mục 4: Ridge α = 1, không hệ số chặn, chia SD, trọng số 1 / số lần cuff | `loso_ridge`, cùng phép tính với `rq1_holm_loso.loso_ridge` |
| Mục 4: baseline theo pha, độ lệch hằng số, biến thể trung vị | `phase_mean`; số lượt có pha rỗng theo pha (`phase_baseline_empty_phase_folds`), lần cuff mỗi pha không vào tập chính và số phiên ≥ 2 thiếu pha (`counts.skipped_by_phase`) |
| Mục 3 endpoint 10: biến chỉ pha | `phase_columns` (M1, M2, phiên ≥ 2) |
| Mục 5: bootstrap theo người, 10 000 lượt, khoảng bao | `draw_counts`, `mean_intervals.interval(..., "t_envelope")`; cùng lượt rút cho d, d⁰, dᴾ |
| Mục 5: độ nhạy theo kiểu CI | `ci_sensitivity`: làm lại kết luận chính (d, d⁰, Holm) với percentile, BCa, bootstrap-t, Student t; `changed` liệt kê kiểu CI làm kết luận đổi |
| Mục 6: Holm phương án A | `main_decision` (dùng `rq1_holm_loso.holm`) |
| Mục 7: đọc theo δ | `reading`: bảy nhóm của SAP mục 7 (sửa 2026-12-10, dùng chung `rq1_sensitivity.reading`); `main_conclusion.within_delta` cho biết CI có nằm trong ±δ (hợp ba nhóm trong ±δ, nghĩa của nhóm "tương đương" trước 2026-12-10); δ null thì `delta_not_set` |
| Mục 11: bảng mô hình | `_model_table`: MAE theo người; `me_subject_balanced` (trung bình đều theo người của ME từng người, 2026-12-10); `me` và `sd` gộp theo lần cuff; cho toàn bộ và từng pha |
| Mục 10: dữ liệu thiếu, lượt dừng | Không điền; lần cuff mất PAT vẫn vào endpoint 3; lượt dừng giữ ở phân tích chính, bỏ ở endpoint 7 (hiệu chuẩn giữ như phân tích chính; báo số lần cuff bỏ và số lần cuff chính mất); tỷ lệ mất ECG theo người (`ecg_loss_share`) |
| Mục 3 endpoint 11 | Trung bình hiệu và CI 95 % theo cách tính chính |
| Mục 3 endpoint 8, RQ2b (cài 2026-12-23) | `_same_vs_other_session`: đọc cùng lần chạy LOSO với kết quả chính (`_fold_predictions` với `predicted` = tập chính cùng cuff M1, M2 phiên 1). Mỗi người và mỗi tập: MAE từng nghiệm pháp, rồi trung bình đều trên các nghiệm pháp có ở cả hai tập (`by_maneuver`); e = khác phiên − cùng phiên; CI 95 % như d cho e và cho MAE của từng tập. Kèm từng nghiệm pháp (`phase_M1`, `phase_M2`), người có cả M1 và M2 ở hai tập (`both_maneuvers`), bản gộp cuff (`pooled_cuffs`), số lần cuff từng tập và người không có nghiệm pháp chung |
| Mục 11: Bland–Altman cho đo lặp (cài 2026-12-23) | `software/evaluation/repeated_agreement.py`, gọi từ `_bland_altman` trên tập chính cho PPG-only và PPG + PAT, cùng lượt rút người với mục 5; kèm giới hạn của Zou |
| Mục 11: hình (cài 2026-12-23) | `software/evaluation/rq1_figures.py`: `d_by_subject`, `delta_bp_by_phase`, `bland_altman`; vẽ sau khi `report.json` đã ghi. Dữ liệu SYNTHETIC thì mỗi hình có dòng ghi rõ |

### 4.2. Kết quả test (`tests/test_rq1_analysis.py`, SYNTHETIC)

- Khớp `rq1_holm_loso` trên cùng dữ liệu: d, d⁰, dᴾ theo người và endpoint 10 lệch ≤ 10⁻⁹ mmHg.
- PAT giúp rõ cả hai đầu ra: kết luận chính đạt ở 97,5 % cho SBP và DBP, dᴾ dưới 0.
- PAT không thêm gì: không đầu ra nào được tuyên bố, CI của d chạm 0.
- Chỉ SBP có hiệu ứng: SBP được tuyên bố ở 97,5 %, DBP xét ở 95 % và không được tuyên bố.
- Thiếu lần cuff: người chỉ còn phiên 1 và người có phiên 1 không đạt bị loại kèm lý do; lần cuff
  mất PAT ra khỏi phép so chính nhưng vẫn vào endpoint 3; lần cuff không có số không được điền.
- Người bị giữ lại không vào phần học của lượt đó (Ridge, chia SD, baseline theo pha); đổi nhãn
  của người đó không đổi dự đoán cho người đó.
- Thêm 2026-11-13, mỗi test hỏng nếu bỏ đúng điều nó kiểm:
  - Holm: d dưới 0 mà d⁰ không thì không tuyên bố; cả hai đầu ra chỉ đạt ở 95 % thì không tuyên
    bố gì; một đầu ra đạt 97,5 % thì đầu ra kia xét ở 95 %;
  - một lần cuff có `led_readjusted` loại cả phiên khỏi tập chính và tập học;
  - một dòng `pilot = 1` loại người đó; dòng không SYNTHETIC thiếu `pilot`, `led_readjusted` hay
    `safety_stop` thì dừng;
  - endpoint 7 báo đúng số lần cuff bị bỏ; `safety_stop` viết `"true"` cũng được nhận;
  - số lần cuff khác nhau giữa người: hệ số Ridge (trọng số 1/số lần cuff) và baseline theo pha
    (trung bình theo người trước) khớp phép tính tay;
  - CI chính bằng đúng `interval(..., "t_envelope")` trên cùng lượt rút;
  - đếm lượt có pha rỗng; tỷ lệ mất ECG chỉ đếm lần cuff không có HR từ ECG;
  - cổng dữ liệu thật: config chưa `LOCKED`, config chép ra ngoài repo, một file code đổi đều
    bị từ chối.
- Thêm 2026-11-14, sau khi thảo luận lần hai:
  - số phiên ngược thời gian (hai phiên đổi giờ, hai phiên cùng giờ, một bản ghi muộn xếp vào phiên 1) thì dừng; dòng thật thiếu
    `session_start_utc`, giờ không có múi giờ hay không đúng ISO 8601 thì dừng;
  - `led_readjusted = 1` ở phiên 1 thì dừng;
  - ablation thiếu HRV ở hai lần cuff: hiệu với PPG-only chỉ tính trên các lần cuff còn lại, khớp
    phép tính tay;
  - đếm riêng không có ECG, ECG không dùng được, không có PAT, theo người và theo pha; số lần cuff
    hiệu chuẩn của BP₀ và của từng đặc trưng;
  - cửa sổ không có ECG vẫn ra đúng đặc trưng PPG như khi có ECG, PAT trống, có cờ `ecg:absent`
    (`tests/test_device_features.py`);
  - file đánh dấu `assume-unchanged` rồi sửa thì `committed_unchanged` báo đã đổi (repo Git tạm).
- Thêm 2026-11-15:
  - chỉ SYN_00 còn lần cuff M1: ở lượt giữ SYN_00 lại, cột chỉ M1 của mô hình endpoint 10 bằng 0
    trên mọi lần cuff học, nên mô hình đó không học được. Phân tích vẫn chạy, kết luận chính
    giống hệt lần chạy bỏ hai mô hình endpoint 10, endpoint 10 ghi `not_computed`; trước đó cả
    phân tích dừng;
  - mô hình của phép so chính không học được thì vẫn dừng;
  - cờ `ppg:led_not_locked`: lần cuff mang cờ ra khỏi tập chính và tập học; phiên 1 hiệu chuẩn
    bằng lần M0 còn lại; người không còn lần M0 nào thì bị loại
    (`session1_m0_led_not_locked`); endpoint 6 đưa chúng trở lại; report đếm theo người và pha.
- Thêm 2026-12-23:
  - endpoint 8: e của zero-change khớp phép tính tay từ bảng gốc; e của hai mô hình khớp khi học lại
    từng lượt bằng `loso_ridge`; phân tích chính giống hệt khi không tính endpoint này; thiếu M2 ở một
    phiên thì chỉ so M1, không có nghiệm pháp chung thì không tính;
  - LoA cho đo lặp (`tests/test_repeated_agreement.py`): khớp ví dụ đã công bố của Bland–Altman 2007 và
    của Zou; CI bootstrap khớp cách làm từng lượt, người rút hai lần là hai người; phương sai giữa
    người âm thì lấy 0;
  - độ lệch của Bland–Altman bằng ME theo người, độ lệch gộp cuff bằng ME gộp cuff của bảng chính;
  - hình có đủ mọi lần cuff của tập chính; đường kẻ đúng số trong `report.json`.

### 4.3. Chỗ SAP chưa đủ rõ để code (đã tự chọn; sửa sau khi thảo luận và duyệt 2026-11-14)

1. **Lần cuff dùng để học.** SAP mục 4: "mọi lần cuff có nhãn của người huấn luyện". Code học trên
   các lần cuff hợp lệ tính được cả PPG và PAT, của người đạt chuẩn, mọi phiên, trừ phiên ≥ 2 có
   `led_readjusted`. Hai mô hình của phép so chính học trên cùng tập lần cuff. PAT-only và
   ablation học trên các lần cuff có đủ đặc trưng của mô hình đó, trong số các lần cuff học
   được của phép so chính (tập con, không phải mọi lần cuff tính được đặc trưng của mô hình đó).
   Lần cuff M0 phiên 1 vào tập học như SAP mục 4 viết; trung bình ΔBP của chúng bằng 0 theo cách
   tính BP₀, từng lần cuff thì không nhất thiết.
2. **Người huấn luyện.** Chỉ người đạt chuẩn. Người chỉ có phiên 1 không vào phần học.
3. **Đặc trưng nền.** Trung vị trên các lần M0 phiên 1 có nhãn hợp lệ, như BP₀; khớp
   [protocol v0.3](protocol_outline_v0.2.md) mục 3 và SAP mục 4 (lời đã làm rõ 2026-11-14). Mỗi
   đặc trưng chỉ lấy các lần cuff có đặc trưng đó, nên số lần cuff của BP₀ và của từng đặc trưng
   có thể khác nhau; report báo các số này theo người (`counts.calibration_counts`).
4. **HRV của ablation.** SAP không nêu chỉ số; code dùng RMSSD của khoảng RR trong cửa sổ.
   Chỉ cần 3 đỉnh R (2 khoảng RR), không loại nhịp ngoại tâm thu hay nhịp sai. Đây là một ước
   lượng thô cho endpoint mô tả, không phải đo HRV đã kiểm chứng; báo đúng như vậy.
5. **PAT của lần cuff.** Trung vị PAT hợp lệ của `pat-validity-v1` (`pat_ms`); cách ghép của
   `features-sqi-v2` giữ ở cột riêng. Duyệt cách làm hiện tại; phương pháp và cửa sổ vẫn khóa
   trên pilot (SAP mục 4), không chỉnh theo sai số mô hình.
6. **Màu PPG.** Xanh (khe 1, gốc thời gian của các khe); cả ba màu đều được tính. Màu này dùng
   cho **mọi** đặc trưng của bảng (hình thái PPG, HR từ PPG và PAT), không riêng PAT. Chọn cố
   định trước để không chọn kênh theo kết quả; việc là gốc thời gian không chứng minh màu xanh
   có tín hiệu tốt nhất.
7. **Thứ tự phiên.** Số của `session_id` (`S001` là phiên 1), **có kiểm theo thời gian** (sửa
   2026-11-14): bảng đặc trưng có cột `session_start_utc` (giờ PC lúc bắt đầu ghi, từ manifest
   của logger); với mỗi người, mọi bản ghi của một phiên phải bắt đầu sau mọi bản ghi của các
   phiên số nhỏ hơn (giờ muộn nhất của phiên k trước giờ sớm nhất của phiên sau), nếu không thì
   dừng; một bản ghi muộn bị xếp nhầm vào phiên 1 cũng bị bắt. Đánh số nhầm sẽ làm BP₀ lấy từ một buổi sau, hỏng cả d và d⁰. Dòng không
   phải SYNTHETIC thiếu cột này thì dừng.
8. **Seed bootstrap.** 20261113; ghi lại trong commit khóa SAP, trước lần chạy xác nhận.
9. **Endpoint 5 (lọc SQI) và 7 (bỏ lượt dừng).** Sửa và duyệt 2026-11-14: giữ BP₀, đặc trưng
   nền và tư cách đạt chuẩn của phân tích chính; chỉ bỏ lần cuff có cờ khỏi tập học và tập đánh
   giá rồi học lại ([SAP v1](sap_v1.md) mục 3, cách tính endpoint 5 và 7). Report ghi
   `calibration: main_analysis`, người không còn lần cuff đánh giá và số lần cuff còn lại theo
   người.
10. **Endpoint 1, 2, 4, 11.** Báo trung bình hiệu và CI 95 % (1, 2, 11) hoặc MAE và hiệu trung
    bình (4); không áp Holm cho endpoint phụ (không xác nhận). **So trên cùng các lần cuff**
    (sửa 2026-11-14): hiệu của PAT-only, ablation với PPG-only, và của endpoint 10, chỉ tính trên
    các lần cuff mà cả hai mô hình đều có dự đoán (`paired_subject_mae`). Trước đó lần cuff thiếu
    HRV bị bỏ khỏi ablation nhưng vẫn ở PPG-only, trộn hiệu ứng mô hình với hiệu ứng tập cuff.
    Report ghi `paired_cuffs`, `main_set_cuffs`, `paired_subjects`. MAE riêng của từng mô hình
    vẫn tính trên các lần cuff của mô hình đó.
11. ~~**Chưa làm:** endpoint 8 (RQ2b), Bland–Altman, hình.~~ **Xong 2026-12-23** (ba dòng cuối của
    bảng mục 4.1). Phương pháp LoA cho đo lặp đã chọn trước khi có dữ liệu (SAP mục 11, 2026-11-15,
    chốt 2026-12-10).

Thêm 2026-11-13 (liệt kê để chốt, chưa sửa theo):

12. **Endpoint 5 và 7 đổi BP₀.** Đã xử lý và duyệt 2026-11-14 theo mục 9: hiệu chuẩn giữ như
    phân tích chính; SAP mục 3 có thêm quy tắc này.
13. **"Mất ECG".** `ecg_loss_share` giữ như cũ: lần cuff hợp lệ ở phiên ≥ 2 không có HR từ ECG.
    Sửa 2026-11-14: report tách ba trường hợp theo người và theo pha (`counts.ecg_pat_by_subject`,
    `counts.ecg_pat_by_phase`): `ecg_absent` (cửa sổ không có mẫu ECG nào, cờ `ecg:absent`),
    `ecg_unusable` (có ECG nhưng không ra HR), `pat_failed` (có HR từ ECG nhưng không có PAT hợp
    lệ). Cửa sổ không có ECG vẫn được tính đặc trưng PPG, nên vào được endpoint 3 (SAP mục 10);
    trước đó code dừng trước khi tính PPG.
    Thêm 2026-11-27 (chốt 2026-12-10): các số trên chỉ tính người đạt chuẩn, nên
    người mất ECG ở mọi lần cuff phiên 2 (vì thế phiên 2 trượt) biến mất khỏi chúng. Khối
    `counts.session2_all_subjects` đếm cùng bốn trường hợp trên **mọi người có dòng phiên 2, trừ
    pilot**, đạt chuẩn hay không: theo người (`rows`, `valid_cuffs`, `ecg_lost`, `ecg_loss_share`
    với mẫu số là lần cuff hợp lệ, `led_readjusted`, `eligible`, `excluded_reason`) và theo pha.
    Chỉ để mô tả: không vào mô hình, phép so sánh hay xét đạt chuẩn.
14. **"Số lần cuff mỗi pha bị bỏ qua"** (SAP mục 4). Bảng đặc trưng không có lịch đo dự kiến, nên
    code báo các dòng mỗi pha không vào tập chính (không hợp lệ, không tính được, phiên chỉnh LED)
    và số phiên ≥ 2 không có lần cuff chính nào của pha đó. Lần đo không được bấm thì không có
    dòng, nên không đếm được trực tiếp. **Giới hạn đã biết, duyệt kèm điều kiện:** cả một phiên
    không ghi thì cũng không có dòng nào. Trước pilot cần một sổ lịch đo dự kiến (người, phiên,
    pha, số lần cuff định đo) để đối chiếu, vì việc bỏ lần đo có thể phụ thuộc BP; đã thêm vào
    việc còn lại của [SAP](sap_v1.md) mục 13. **Xong 2026-12-23:** `--planned-visits`, mục 1.
15. **`led_readjusted` ở phiên 1.** SAP chỉ nói phiên sau. Sửa 2026-11-14: cờ này ở phiên 1 là
    lỗi nhật ký (phiên 1 là lần đặt mã LED đầu tiên, protocol 6.1), nên phân tích dừng và nêu
    người, phiên; trước đó code bỏ qua cờ mà không báo.
16. **Độ nhạy theo kiểu CI** (SAP mục 5). Code so kết luận chính đã tuyên bố hay không; cách đọc
    theo δ và việc vượt baseline theo pha không được so. `robust` chỉ nói về việc tuyên bố.
17. **Mức CI của endpoint 11.** 95 %, như dᴾ; SAP chỉ nói "cùng cách tính".

Thêm 2026-11-15 (chốt 2026-12-10):

18. **Mô hình phụ không học được ở một lượt.** Vòng ngoài chỉ chạy một lần, nên một mô hình
    ngoài phép so chính (PAT-only, ablation, hai mô hình endpoint 10) không được làm dừng kết
    quả chính. Lượt đó không có dự đoán của mô hình phụ; report ghi lượt và lý do
    (`main.model_fit_failures`, `fit_failures` ở từng mô hình); MAE của mỗi mô hình có kèm
    `n_subjects`, số người đứng sau MAE đó. Endpoint 10 cần dự đoán ghép cặp
    cho mọi người đạt chuẩn, thiếu thì ghi `not_computed` thay vì báo trên một tập con; endpoint 3
    lỗi cũng chỉ ghi `not_computed`. Mô hình của phép so chính không học được thì vẫn dừng.
19. **Cờ khóa LED.** Trước đó `ppg:led_not_locked` chỉ bật khi mã khóa có hiệu lực sau đầu
    cửa sổ. `led_lock_status` của mỗi cửa sổ nay là một trong: `locked`; `not_checked` (không có
    mã khóa và không có `subject_id`: bring-up, SYNTHETIC); `no_lock_metadata`; `not_applied`;
    `applied_after_window_start`; `state_unverified` (không tìm được trạng thái nơi mã khóa có
    hiệu lực theo `seq` và `generation`, hay trạng thái đang chạy không phải chip đã cấu hình);
    `codes_differ`. Mọi trạng thái trừ `locked` và `not_checked` bật cờ. Phân tích bỏ đúng lần
    cuff mang cờ ([SAP v1](sap_v1.md) mục 2, sửa 2026-11-15). Giới hạn đã biết: thời điểm của
    một trạng thái là mốc của packet `0xD2` đầu tiên báo nó, nên một thay đổi ngay trước mép
    cửa sổ mà packet báo tới sau mép thì không thấy; khoảng hở bằng độ trễ firmware gửi `0xD2`
    sau khi cấu hình chip.
20. ~~**Còn mở: mã khóa giữa các phiên.** Mỗi bản ghi chỉ được so với mã trong metadata của chính
    nó, nên metadata ghi sai mã ở một phiên sau vẫn qua. Cần kiểm mã khóa giống nhau giữa các
    phiên của cùng một người trước pilot (SAP mục 13).~~ **Xong 2026-12-23:** kiểm qua chỉ mục buổi (bảng
    mục 4.1).

## 5. Tự chốt trong việc này (duyệt 2026-11-14; các dòng sau có ngày riêng)

| Chỗ | Giá trị | Lý do |
| --- | --- | --- |
| Định dạng output ingest | [quy ước dữ liệu](../data_convention.md) mục 4; thêm cột `session_start_utc` và cờ `ecg:absent` (2026-11-14) | Giao diện cho mốc/PAT và RQ1 |
| Định dạng `cuff_log.csv` | Mục 4.4 của quy ước | Trước đó chưa chốt; cần để nối nhãn với `t0` |
| Cửa sổ chính 30 s | `window.primary_pre_s` | Đề xuất của SQI v1 mục 2; duyệt làm giá trị cho pilot, khóa trên pilot |
| Màu PPG cho mọi đặc trưng của bảng | xanh | Khe 1 là gốc thời gian; không phụ thuộc Δ(`LED_PW`); xem mục 4.3 ý 6 |
| Tham số mốc | mặc định `features-sqi-v1` | Không chỉnh theo dữ liệu nào; chạy đúng trên SYNTHETIC chưa chứng minh hợp với tín hiệu thiết bị, khóa trên pilot |
| Tham số PAT hợp lệ | như `week05_fiducials.json` | Đã duyệt 2026-10-25; là quy tắc kỹ thuật, chưa kiểm chứng sinh lý |
| Phần học, nền, HRV, seed | Mục 4.3 | SAP chưa nói rõ |
| `led_readjusted`, `pilot` điền ở nhật ký cuff (2026-11-13) | [quy ước dữ liệu](../data_convention.md) mục 4.4 | Metadata logger viết trước khi biết buổi có chỉnh LED |
| Bộ lọc tín hiệu thiết bị (2026-11-15, chốt 2026-12-10) | `zero_phase`, ECG 0,5–40 Hz, PPG 0,5–8 Hz, bậc 2 | Bộ lọc thông cao số của MAX30001 đã tắt vì lọc 0,5 Hz làm offline; không lọc thì trôi nền che nhịp; khóa trên pilot (mục 3.4) |
| Đệm lọc trước cửa sổ (chốt 2026-12-10) | 5 s liền mạch (`FILTER_PAD_S`), không dùng mẫu sau `t0` | Kiểm SYNTHETIC: lệch chân sóng do mép cắt dưới 0,02 ms khi nhịp cách mép từ 2 s; 5 s lấy ít sự kiện xa trước cửa sổ hơn trọn 60 s đã lưu (mục 3.4) |
| Cờ khóa LED và cách loại (2026-11-15, chốt 2026-12-10) | Mục 4.3 ý 19; [SAP v1](sap_v1.md) mục 2 | Biên độ PPG đổi theo dòng LED; nền M0 chưa khóa làm lệch mọi Δ |
| Ngưỡng cờ A3 trên mọi bản ghi (2026-11-15, chốt 2026-12-10) | 0,2 ms trên trung vị khối 10 s | Đúng tiêu chí A3 của kế hoạch đo đồng bộ; chỉ báo |
| Trạng thái khóa của config RQ1 (2026-11-13) | `status = LOCKED`, đặt trong commit khóa SAP; trước đó là `APPROVED_NOT_LOCKED` | Cổng dữ liệu thật cần một giá trị cố định; cổng so nội dung với HEAD và chỉ chặn chạy nhầm (mục 1) |
