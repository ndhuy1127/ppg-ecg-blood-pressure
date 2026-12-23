# Scripts

Các script hỗ trợ chạy thử và kiểm tra môi trường. Các lệnh bên dưới dùng thư
mục gốc repository; demo còn hỗ trợ chạy trực tiếp từ thư mục làm việc khác.

## Mỗi file làm gì và dùng dữ liệu nào

| File | Mục đích | Đầu vào / dữ liệu trong code | Đầu ra |
| --- | --- | --- | --- |
| [demo_week_03_baselines.py](demo_week_03_baselines.py) | Chạy thử B0/B1 và metrics cùng nhau | Tự sinh train, calibration, evaluation; các mảng BP `(3, 2)`, ID và thời điểm giả lập; seed `20261003` | JSON `SYNTHETIC` in ra Terminal |
| [check_environment.py](check_environment.py) | Kiểm tra import thư viện, phép tính NumPy, Python đúng `requires-python` và mọi pin trong `requirements.txt` | Mảng tự tạo `[1.0, 2.0, 3.0]`; `pyproject.toml`, `requirements.txt`; không nhận dataset | Phiên bản Python/thư viện; liệt kê từng chỗ lệch; exit 0 chỉ khi khớp hết, exit 1 nếu lệch |
| [run_b0_pulsedb_csv.py](run_b0_pulsedb_csv.py) | Fit B0 trên train, đánh giá val từ manifest CSV | Các cột trong bảng bàn giao Tuần 3; kiểm tra metadata mọi split, dùng nhãn train/val | Metrics tổng hợp và JSON truy vết trong `runs/`; không dùng nhãn test hoặc chạy B1 |
| [build_pulsedb_split.py](build_pulsedb_split.py) | Tạo split có inventory đối chiếu từ reader repo | Một file raw và config/checksum/pool đã chốt; giữ mọi dòng reader, hoặc mọi dòng của N người khi config có `subject_subsample` (đọc từng phần bằng `h5py`) | Inventory, manifest, config và report trong thư mục mới; không ghi đè bàn giao cũ |
| [compare_pulsedb_readers.py](compare_pulsedb_readers.py) | Kiểm reader `h5py` trả đúng các dòng như reader `mat73` | Một file `.mat` PulseDB vừa RAM (cả hai reader đọc trọn file) | JSON in ra Terminal: số dòng, số sai khác theo trường, `pass`; không in ID, nhãn hay tín hiệu; exit 1 nếu có sai khác |
| [run_b3_pulsedb.py](run_b3_pulsedb.py) | Fit B0/B3 XGBoost trên train, đánh giá val | Raw `.mat`, thư mục split v2 và config `configs/models/b3_pulsedb_v0.json` hoặc `_v1.json` (QC nhãn, trọng số theo người, đọc `h5py` từng phần); không chấm test | Report, bảng baseline, dự đoán val và model trong thư mục mới của `runs/` |
| [run_b3_multiseed.py](run_b3_multiseed.py) | Chạy B3 với ≥ 3 seed XGBoost trên cùng split, config chỉ khác `b3.seed`; kiểm tính tất định ([hướng dẫn](../docs/protocol/experiment_tracking.md)) | Raw `.mat`, thư mục split v2, config B3 (mặc định `_v1.json`), `--seeds` | `runs/b3_multiseed/<thời điểm>/`: một lần chạy B3 cho mỗi seed, `seed_spread.csv`, `multiseed_table.md`, `report.json` (`DETERMINISTIC`/`DIFFERS`); không ghi đè |
| [collect_runs.py](collect_runs.py) | Gom mọi `report.json` của runner trong `runs/` thành một bảng sinh tự động; liệt kê lần chạy bị bỏ qua và lý do | `runs/<experiment>/` (mặc định `b3_pulsedb`, `b2_pulsedb`, `b3_multiseed`) | `runs/registry/<thời điểm>/`: `runs.csv`, `runs.md`, `report.json`; không ghi đè |
| [run_b2_pulsedb.py](run_b2_pulsedb.py) | B2 (nhân khẩu học + HR) cùng B0/B3 trên val, hai bảng định trước ([định nghĩa](../docs/protocol/b2_pulsedb_definition.md)); chỉ chạy khi config ở `APPROVED_NOT_TEST_EVALUATED`, config, định nghĩa và mã đã commit nguyên trạng, split đúng hash ghim (split B3 v1) | Raw `.mat`, thư mục split v2, `configs/models/b2_pulsedb_v1.json` (v0 giữ làm lịch sử) | `runs/b2_pulsedb/<thời điểm>/`: bảng, `hr_mask.csv`, dự đoán (có ID, ngoài Git), `report.json`; không ghi đè |
| [demo_week04.py](demo_week04.py) | Kiểm tra mốc R/foot, PAT, đặc trưng/SQI `features-sqi-v1` và bootstrap trên fixture giải tích | Config `configs/data/week04_features_sqi.json`; fixture SYNTHETIC tự tạo | JSON, CSV fixture và SVG, mặc định trong `runs/demo_week04/`; từ chối ghi đè (từ 2026-10-25) |
| [demo_device_foot_cases.py](demo_device_foot_cases.py) | Hình bốn trường hợp khó của chân sóng PPG thiết bị (bình thường, gờ, đáy phẳng, sóng sau cao hơn): quy tắc bản nháp `device-foot-v1` so với code hiện tại (2026-11-25) | Bốn nhịp SYNTHETIC dựng trong script | SVG, mặc định `runs/demo_device_foot/`; từ chối ghi đè. Bản đã dùng ở `reports/figures/device_foot_v1_cases.svg` |
| [run_b5_pulsedb.py](run_b5_pulsedb.py) | B5 (ResNet-18 1D, ECG + PPG) cùng B0/B3 ([định nghĩa](../docs/protocol/b5_pulsedb_definition.md)); `--mode inner` chỉ học trên 90 % người train; `--mode val` (mặc định) cần config ở `APPROVED_NOT_TEST_EVALUATED`, config, định nghĩa và mã đã commit nguyên trạng; cần PyTorch (`requirements-dl.txt`) | Raw `.mat` (`--raw`), thư mục split v2 (`--split-dir`), `configs/models/b5_pulsedb_v0.json`, `--device auto\|cpu\|cuda` | `runs/b5_pulsedb_inner/<UTC>/` (inner) hoặc `runs/b5_pulsedb/<UTC>/` (val): bảng, đường học, report; không ghi đè |
| [run_rq2a_pulsedb.py](run_rq2a_pulsedb.py) | RQ2a: chia theo cửa sổ (A) so với chia theo người (B) trên train ∪ val, cùng B3 v1 ([định nghĩa](../docs/protocol/rq2a_pulsedb_definition.md)); chỉ chạy khi config ở `APPROVED_NOT_RUN`, config, định nghĩa và mã đã commit nguyên trạng, split đúng hash ghim; test chỉ được kiểm hash/rò rỉ, không đặc trưng hóa hay chấm | Raw `.mat` (`--raw`), thư mục split v2 (`--split-dir`), `configs/models/rq2a_pulsedb_v0.json` | `runs/rq2a_pulsedb/<UTC>/`: `rq2a_table.md`, `report.json`; không ghi đè |
| [simulate_rq1_sensitivity.py](simulate_rq1_sensitivity.py) | Mô phỏng độ nhạy RQ1 cho SAP v1 (chỉ giả định, không có dữ liệu người; [SAP v1](../docs/protocol/sap_v1.md) mục 9) | `configs/analysis/rq1_sensitivity_v2.json` (v1 vẫn chạy, chỉ CI percentile), `--config`; `--config configs/analysis/rq1_sensitivity_v3.json` cho v3 (nhiễu cuff, M6, đo lặp cuff; mục 9, kết quả 11) | `runs/rq1_sensitivity/<UTC>/`: `results.json`, `ci_check.json` (v3: các dòng kiểm quyết định), `summary.md`, `report.json`; không ghi đè |
| [week05_fiducials.py](week05_fiducials.py) | Tuần 5: bản ghi SYNTHETIC có đáp án, xuất bộ đoạn train PulseDB theo `review_plan`, hình và công cụ đánh dấu tay (có `--resume`), chạy mọi phương pháp mốc, so với đánh dấu tay, độ lặp lại và ngưỡng chấp nhận | Config `configs/data/week05_fiducials.json`; SYNTHETIC tự tạo hoặc raw + split v2 (chỉ train; không bao giờ test) | Lệnh `synth`/`export`/`plot`/`annotate`/`detect`/`compare`/`repeat`/`gate`; mỗi lệnh ghi provenance và từ chối ghi đè |
| [simulate_rq1_holm_loso.py](simulate_rq1_holm_loso.py) | Mô phỏng Holm chung SBP–DBP và Ridge trong LOSO, kèm baseline theo pha, cho SAP v1 (chỉ giả định) | `configs/analysis/rq1_holm_loso_v1.json` (dùng target và mô hình của `rq1_sensitivity_v2.json`) | `runs/rq1_holm_loso/<UTC>/`: `results.json`, `summary.md`, `report.json`; không ghi đè |
| [simulate_packets.py](simulate_packets.py) | Sinh/replay packet giả lập và kiểm tra lỗi | Config/seed SYNTHETIC: v2 (6 case hoặc JSON giả lập) hoặc v3: `configs/hardware/packet_simulation_v3.json` (V0.1, 13 case) hoặc `packet_simulation_v3_v02.json` (V0.2, thêm 6 case IMU, version, thông tin thiết bị, mốc `SAMP`) | v2: packet, timeline/gap và report; v3: `stream.bin` theo layout V0.1 hoặc V0.2, metadata phiên và report. Output mới; không phải đồng bộ phần cứng |
| [device_command.py](device_command.py) | Xếp một lệnh cho thiết bị khi `packet_logger.py record --commands` đang chạy (Packet Schema V0.2 mục 13): `ping`, `set-ppg-led`, `mark --event cuff_end\|operator` (`MARK_EVENT`, packet sự kiện `0xC1` mã 2/4, mốc là lúc thiết bị nhận lệnh) | Thư mục bản ghi (`--recording`), mã LED 0 … 127 (`0x7F`, trần của nghiên cứu; mã lớn hơn bị từ chối, trừ cờ `--allow-over-firmware-limit`, chỉ cho bring-up không người để kiểm firmware tự từ chối) | Một dòng JSON thêm vào `command_inbox.jsonl`; vòng `record` gửi, gửi lại và ghi xác nhận `0xD3` vào `commands_sent.jsonl` |
| [live_viewer.html](live_viewer.html) | Xem trực tiếp ECG, PPG ba màu, IMU từ cổng USB packet của thiết bị V1 bằng Web Serial (Chrome/Edge), giải mã Packet Schema V0.2 ngay trong trang; DC PPG (% thang), tốc độ theo đồng hồ thiết bị, gói mất, cờ `STATUS`; gửi `SET_PPG_LED` (mã 0 … 0x7F) và hiện xác nhận `0xD3`; phát lại một `raw.bin` đã ghi. Chỉ để xem: không ghi file, không thay `packet_logger.py`; mỗi lúc cổng chỉ mở được ở một chương trình | Cổng serial chọn trong trình duyệt, hoặc file `raw.bin` | Hình và số trên trang; nhật ký trong trang |
| [packet_logger.py](packet_logger.py) | Logger phía máy tính (`packet-logger-v3`): `record` một nguồn byte, `replay` một raw; kiểm mã LED đã khóa (`ppg_led_lock`) so với `0xD2` | File byte (`--source-file`), cổng serial (`--port`, `--duration-s`, `--baud`; pyserial 3.5) hoặc `raw.bin`, metadata phiên (`packet-session-metadata-v1`; v0 vẫn đọc được, trừ `record` của `DEVICE`), `configs/hardware/packet_logger.json`; dữ liệu người cần `--subject-id SUB###` và `--session-id S###` bằng metadata | Raw bất biến, `t_rx` riêng, decode/issue/gap, session manifest có hash. Dữ liệu người chỉ ở `data/raw/<subject_id>/<session_id>/<recording>/` (từ chối `runs/`); bring-up và SYNTHETIC ở `runs/packet_logger/`; output `replay` không bao giờ vào `data/raw/` |
| [check_ecg_anchor_residual.py](check_ecg_anchor_residual.py) | Kiểm tiêu chí A10: phần dư mốc từng packet ECG so với đường thẳng khớp trên 10 s trước đó, ngưỡng 0,5 ms (`ecg-anchor-residual-v1`, [kế hoạch đo đồng bộ](../hardware/test_reports/sync_10min_test_plan.md) mục 11) | Thư mục bản ghi `packet-logger-v3` có manifest (`--recording`) | Một file JSON mới ngoài `data/raw/` (`--output`): số packet đã chấm, chưa chấm (10 s đầu mỗi chuỗi), không chấm, bị gắn cờ, phần dư lớn nhất và p99, `passed`, provenance; không ghi đè |
| [wrist_adc_test.py](wrist_adc_test.py) | Thử dải ADC của MAX30101 trên cổ tay ([báo cáo bring-up](../hardware/test_reports/2026-11-20_v1_bringup.md) mục 12.9; quy tắc viết trước khi thử): `review` rồi `score` | Mỗi dải một bản ghi của thành viên nhóm, mốc điều kiện bằng `operator`; không đọc huyết áp | Hình và bảng điểm trong thư mục `--out` |
| [ambient_light_test.py](ambient_light_test.py) | Nhiễu đèn phòng trên PPG cổ tay, không người (báo cáo bring-up mục 12.20): ba điều kiện hộp tối, đèn bật, đèn tắt | Một bản ghi có ba mốc `operator` | Phổ và kết luận từng khe trong thư mục `--out` |
| [analyze_sync.py](analyze_sync.py) | Phân tích phép đo đồng bộ ở chế độ mốc FIFO (`sync-analysis-v2`, [kế hoạch đo đồng bộ](../hardware/test_reports/sync_10min_test_plan.md) mục 5, 9, 11): `run` tính L từng kênh, offset ECG–PPG, A1–A4, A6, A7, A9–A11 của một lượt theo quy tắc cạnh đã chốt, trên mô hình thời gian của cả loạt (`--timebase-model line` hoặc `segmented-60s`, mục 9); `a5` gộp 10 lượt cùng một mô hình | `run`: thư mục bản ghi có manifest, metadata để `latency_l_us` rỗng, ECG không có bit 8; `a5`: 10 file JSON của `run` | `run`: `<base>.json` và `<base>_events.csv` mới ngoài `data/raw/`; `a5`: `<base>.json`; không ghi đè |
| [analyze_la_sync.py](analyze_la_sync.py) | Phân tích một lượt đo đồng bộ có mốc quang (`la-sync-v2`, [kế hoạch đo đồng bộ](../hardware/test_reports/sync_10min_test_plan.md) mục 11.9): ánh xạ đồng hồ, xung D1, khung so với mẫu của từng lần rút FIFO, L từng khe PPG, L_ECG, offset theo sự kiện, A4 | Thư mục bản ghi có manifest (`--recording`), VCD của logic analyzer (`--vcd`; D0 = GPIO6, D1 = đầu thu quang) | Một file JSON mới (`--output`); không ghi đè |
| [select_ecg_timebase.py](select_ecg_timebase.py) | Chọn trục thời gian ECG trên lượt chọn (kế hoạch đo đồng bộ mục 9, sửa đổi 2026-12-06): thử theo thứ tự cố định, lấy ứng viên đầu tiên đạt A3; chỉ nhìn mốc FIFO của ECG | Một bản ghi khởi động nguội (`--recording`) | Một file JSON mới (`--output`); không ghi đè |
| [session_app.py](session_app.py) | Ứng dụng buổi đo (`session-app-v2`, [đặc tả](../docs/protocol/session_app_spec_v0.md)): chuẩn bị, chỉnh LED, đồ thị trực tiếp, lượt cuff, nhập nhãn, quy tắc đo lại và an toàn, sau buổi, sửa nhật ký có dấu vết | Không tham số (nhấp đúp [Ung_dung_buoi_do.cmd](Ung_dung_buoi_do.cmd)): màn hình khởi động chọn chế độ, cổng COM tự dò. Hoặc `--demo` (thiết bị SYNTHETIC) hay `--port COM5 --metadata <metadata bring-up>`; `configs/session_app/session_app_v2.json`. Chế độ người tham gia còn khóa tới khi config có đủ L của ECG, L của PPG xanh và mã bo đã đo | Demo và bring-up: thư mục mới trong `runs/session_app/`. Người tham gia: `data/raw/SUB###/S00n/` với `session_journal.jsonl`, `cuff_log.csv` (v2), `visit.json`, bản ghi của logger, sản phẩm sau buổi; không ghi đè |
| [finalize_session.py](finalize_session.py) | Các bước sau buổi khi không mở ứng dụng: `verify`, `lock`, `ingest`, `backup`, `status`; và khi có sự cố hay gõ nhầm ([đặc tả](../docs/protocol/session_app_spec_v0.md) mục 10.3): `interrupted` (bản ghi bị ngắt), `rebuild` (dựng lại nhật ký cuff từ nhật ký buổi), `correct` (sửa có dấu vết, cần mã của hai người) | `--visit data/raw/SUB###/S00n` | File mới trong thư mục buổi, đầu ra ingest trong `data/interim/`; không ghi đè |
| [sync_load_schedule.py](sync_load_schedule.py) | Lịch tải cho tiêu chí A11 (`sync-load-schedule-v1`, [kế hoạch đo đồng bộ](../hardware/test_reports/sync_10min_test_plan.md) mục 11.7): 12 khối 2 phút xen kẽ tải thường và tải cao; mark `cuff_end` ở mỗi ranh giới; trong khối tải cao gửi `ping` mỗi 1 s, mark `operator` mỗi 5 s và chạy một tiến trình chiếm một lõi CPU; không gửi lệnh trong 2 s trước và 0,5 s sau mốc. Chỉ thử trên bàn: từ chối bản ghi trong `data/raw/` | Thư mục của `packet_logger.py record --commands` đang chạy (`--recording`) | Một file JSONL mới ngoài `data/raw/` (`--log`): thông số, giờ PC đơn điệu và UTC của mỗi hành động, kết quả; không ghi đè |
| [device_session.py](device_session.py) | Ingest một bản ghi `packet-logger-v3` và tính đặc trưng, PAT, cờ SQI theo lần cuff (`device-session-v2`, `device-features-v6`; [pipeline](../docs/protocol/device_session_pipeline.md)) | Thư mục bản ghi có manifest, `cuff_log.csv`, `configs/data/device_session_v2.json` | Thư mục mới ngoài `data/raw/`: `session_summary.json`, `timebase.csv`, `events.csv`, `cuffs.json`, `window_samples.csv`, `cuff_features.csv`/`.json`, `provenance.json`; không ghi đè |
| [build_session_index.py](build_session_index.py) | Lập chỉ mục buổi (`session-index-v2`) ngoài ứng dụng, cho buổi SYNTHETIC hay bring-up: kiểm mỗi lần cuff của nhật ký nằm trong đúng một đầu ra ingest. Chỉ mục của buổi người tham gia do bước ingest của ứng dụng hay của `finalize_session.py` viết | `cuff_log.csv` đã khóa, các thư mục đầu ra của `device_session.py` cho buổi đó | Một file JSON mới; không ghi đè |
| [run_rq1_analysis.py](run_rq1_analysis.py) | Phân tích RQ1 theo SAP v1 từ bảng đặc trưng theo lần cuff (LOSO, CI, Holm, baseline theo pha) | Một hay nhiều `cuff_features.csv`, `configs/analysis/rq1_analysis_v2.json` (mặc định từ 2026-12-10, biên độ dạng log; v1 giữ để đối chiếu); dữ liệu thật cần config `LOCKED`, SAP, config và code (cả bước tính đặc trưng) đã commit, chưa đổi, và `provenance.json` của từng bảng khớp code đang khóa; `--session-indexes` của mọi buổi (chỉ mục mới nhất, đặt trong thư mục buổi), `--planned-visits` (sổ lịch đo dự kiến, từ 2026-12-23), `--adjudication` (bảng xét duyệt phiên) và file khóa hash của bảng đã commit (`--adjudication-lock`, mặc định `configs/data/session_adjudication_lock.json`); không trộn bảng thật với SYNTHETIC | `report.json`, `summary.md`, `cuff_predictions.csv` (có mã người, để ngoài Git) và ba hình PNG, PDF (từ 2026-12-23) trong thư mục mới; không ghi đè |
| [rq1_trial_run.py](rq1_trial_run.py) | Chạy thử RQ1 có che nhãn trong lúc thu dữ liệu ([SAP v1](../docs/protocol/sap_v1.md) mục 12, từ 2026-12-23): SBP, DBP bị thay bằng số giả ngay khi đọc; liệt kê phép kiểm nào sẽ làm lần chạy thật dừng, số người, buổi, lần cuff, tỷ lệ tính được đặc trưng PPG và PAT, tỷ lệ đỉnh R có chân sóng, mất gói, cờ; không in sai số mô hình | Cùng tham số với `run_rq1_analysis.py`; thiếu tham số nào thì ghi vào danh sách rồi chạy tiếp | `trial_report.json`, `trial_summary.md` (có mã người, để ngoài Git) trong thư mục mới; không ghi đè |
| [inventory_aurora_bp.py](inventory_aurora_bp.py) | Kiểm kê SHA-256/MD5 có che nhãn cho thư mục Aurora-BP (bài 1, SAP mục 2), tùy chọn kiểm toàn vẹn tổng hợp các file sóng thẳng trong zip | Thư mục Aurora-BP (ngoài Git, ổ đã mã hóa), tùy chọn `--expected-sha256`, `--check-integrity <protocol> --dev-list <file>` | JSON tổng hợp ra Terminal hoặc file `--output` mới (không ghi đè); không chứa giá trị huyết áp hay dạng sóng |
| [paper1_size_check.py](paper1_size_check.py) | Kiểm sai lầm loại I của bài 1 ([SAP bài 1](../docs/protocol/sap_paper1_v0.md) mục 2, 7), các lệnh theo thứ tự dùng: `dry-run` (số đếm của lần chạy thử), `source-pool` (đặc trưng của nhóm phát triển), `gate-c` (báo cáo đăng ở Cổng C), `decision` (file mức quyết định, sau pha đếm); `timing` đo thời gian trên tín hiệu tổng hợp | Hai lệnh đầu đọc tín hiệu Aurora-BP bằng bộ đọc che nhãn, cần bản kê Cổng B và cấu hình tín hiệu cùng SHA-256; hai lệnh sau chỉ đọc các file đã lập | Mỗi lệnh một file JSON mới ngoài repo, in SHA-256; không ghi đè. `source-pool` có giá trị của từng người: để cùng dữ liệu |
| [paper1_tuning_tool.py](paper1_tuning_tool.py) | Quy trình chỉnh của bài 1 ([SAP bài 1](../docs/protocol/sap_paper1_v0.md) mục 5), các lệnh theo thứ tự dùng cho phần chỉnh rồi phần giữ lại: `mark` (mẫu và trang đánh dấu cho hai người), `review` (trang xem lại chung), `reference` (khóa R chuẩn); cuối cùng `select` (chọn cấu hình, kiểm một lần trên phần giữ lại). `synthetic-demo --output-dir <thư mục mới>` chạy trọn các bước đó trên tín hiệu tổng hợp | `mark`, `review`, `select` đọc tín hiệu nhóm phát triển Aurora-BP bằng bộ đọc che nhãn, cần bản kê Cổng B cùng SHA-256 và file danh sách hai phần; `select` cần thêm SHA-256 của hai file R chuẩn. `reference` chỉ đọc nhãn đánh dấu, `synthetic-demo` không đọc bộ dữ liệu nào | Mọi file của một lần chạy nằm trong một thư mục ngoài repo (`--folder`), cùng dữ liệu: trang HTML mở bằng trình duyệt, file mẫu, nhãn, R chuẩn, `signal_config.json`, `tuning_log.json`; không ghi đè |

Hướng dẫn logger: [decoder, kiểm tra mục 12, đầu ra và câu hỏi mở](../docs/protocol/packet_logger.md).
Hướng dẫn runner CSV: [chạy B0 trên PulseDB](../docs/protocol/run_b0_pulsedb_csv.md).
Hướng dẫn split mới: [inventory, config, hash và giới hạn](../docs/protocol/run_pulsedb_split.md).
Hướng dẫn B0/B3: [đặc trưng, model, đầu ra và giới hạn](../docs/protocol/run_b3_pulsedb.md).
Hướng dẫn mô phỏng: [schema riêng, expected results và giới hạn](../docs/protocol/packet_simulation.md).
Hướng dẫn demo Tuần 4: [đặc trưng, SQI và bootstrap](../docs/protocol/week04_features_sqi_bootstrap.md).
Hướng dẫn Tuần 5: [mốc thứ hai, PAT hợp lệ, so với đánh dấu tay](../docs/protocol/week05_fiducials_pat_validity.md).
Runner CSV có đầu vào riêng; các mô tả dữ liệu tự tạo bên dưới chỉ áp dụng demo.
Có thể mở `run_b0_pulsedb_csv.py` và bấm **Run Python File in Terminal**:
không truyền đối số thì script dùng `configs/data/b0_pulsedb_validation.json`
với CSV cục bộ đã bàn giao và kiểm tra hash trước khi chạy. CSV khác cần truyền
đường dẫn và đơn vị rõ ràng; xem hướng dẫn runner ở trên.

Demo không cần file dữ liệu đầu vào hoặc đối số CLI. Nó không đọc PulseDB,
không chứa nhãn/người tham gia thật và không ghi kết quả ra file. Các ID
`SYN_*` và thời điểm là số do code tạo, không thay metadata dự án. B0 dùng
train riêng; B1 dùng calibration của người đánh giá trước evaluation trong
ví dụ. Các hằng số và mảng chỉ tồn tại trong bộ nhớ của lần chạy.

## Chạy demo bằng nút VSCode

1. Mở `scripts/demo_week_03_baselines.py`.
2. Chọn interpreter `.venv` của repo nếu chưa chọn môi trường có dependency.
3. Bấm **Run Python File in Terminal** ở góc phải editor.
4. Xem JSON ở Terminal phía dưới. Không cần chạy các module lần lượt hoặc mở
   `launch.json`.

Demo tự thêm đường dẫn repo khi chạy trực tiếp để import package `software`.
Trong Windows, interpreter đã dùng là `.venv\Scripts\python.exe`; workspace
cũng đã kiểm tra chạy được demo với `.venv\bin\python.exe`.

Nếu dùng terminal từ Git root:

```powershell
.\.venv\Scripts\python.exe scripts/demo_week_03_baselines.py
# Cách chạy theo module cũng được hỗ trợ:
.\.venv\Scripts\python.exe -m scripts.demo_week_03_baselines
.\.venv\Scripts\python.exe scripts/check_environment.py
```

## Đọc kết quả demo

JSON có `source_type`, `purpose`, `seed`, `python`, `numpy`, `columns`, `unit`,
`error`, `sd_ddof`, `sd_if_n_lt_2` và hai mục `B0`, `B1`. Mỗi mục baseline có:

| Trường | Nội dung |
| --- | --- |
| `sample_weighted` | MAE/bias/SD riêng SBP/DBP tính từ tất cả mẫu, kèm `n` |
| `by_subject` | Các metrics riêng từng người; SD là `null` khi người chỉ có một mẫu |
| `subject_balanced` | MAE/bias trung bình đều theo người, kèm `n_subjects` |

Script hiện in metrics, không in các mảng train/calibration/evaluation hoặc
từng dự đoán. Xem [README models](../software/models/README.md) và
[README evaluation](../software/evaluation/README.md) để gọi API lấy những
kết quả đó. Seed giúp tái lập trong cùng môi trường; các số giả lập chỉ kiểm
chứng code/công thức, không chứng minh hiệu năng dự đoán BP trên dữ liệu thật.

Chi tiết phương pháp và giới hạn:
[quy ước Tuần 3](../docs/protocol/week_03_baselines_metrics.md).
