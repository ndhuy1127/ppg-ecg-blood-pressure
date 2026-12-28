# Phần mềm

Các module được tách theo trách nhiệm:

- **data_io/**: đọc, kiểm tra schema và ghi dữ liệu được phép.
- **preprocessing/**: làm sạch và chuẩn hóa tín hiệu.
- **signal_processing/**: xử lý ECG/PPG và đánh giá chất lượng tín hiệu.
- **feature_extraction/**: trích đặc trưng, gồm đặc trưng PAT theo định nghĩa.
- **models/**: huấn luyện và suy luận mô hình.
- **evaluation/**: chỉ số và quy trình đánh giá.
- **deployment/**: giao diện triển khai sau khi mô hình được thẩm định.

## Code đã có và nên đọc file nào

Đã có reader/validator PulseDB, split theo người có inventory, baseline B0/B1/B3,
mốc ECG/PPG và đặc trưng/SQI sơ bộ, bootstrap theo người, metrics BP, mô phỏng
packet và decoder/kiểm tra packet cho logger. Các phần này được kiểm thử bằng dữ liệu giả lập; sự tồn tại của code không
chứng minh dataset/split đã được nghiệm thu. `preprocessing/` và `deployment/` chỉ
chứa `__init__.py`.

| File / thư mục | Làm gì | Dữ liệu đi qua |
| --- | --- | --- |
| [_bp_validation.py](_bp_validation.py) | Kiểm tra shape, kiểu số, giá trị hữu hạn và mã người dùng chung | Mảng BP `(n, 2)` hoặc danh sách ID được caller cung cấp |
| [_provenance.py](_provenance.py) | SHA-256 của file text tracked (code, config JSON) sau khi đổi CRLF thành LF | Byte file → hash không phụ thuộc checkout Windows/Linux |
| [pulsedb/reader.py](pulsedb/reader.py), [pulsedb/validator.py](pulsedb/validator.py) | Đọc file Subset PulseDB `.mat`; gắn cờ NaN/Inf, nhãn bất thường, waveform trùng (không xóa dòng) | File `.mat` → `PulseSegment`; segment → bảng cờ |
| [data_io/split_manifest.py](data_io/split_manifest.py) | Inventory, split theo người `pulsedb-split-v2`, kiểm tra bảo toàn/leakage, CSV chuẩn | Segment → inventory → manifest train/val/test |
| [signal_processing/fiducials.py](signal_processing/fiducials.py) | Chuẩn bị kênh, R-peak, PPG foot tiếp tuyến, ghép PAT; phương pháp ứng viên Tuần 5 (`derivative_energy`, `d2_max`, `valley_min`) chọn qua `SignalConfig`, mặc định giữ v1 | Vector ECG/PPG + fs/clock/timestamp → mốc và PAT |
| [signal_processing/pat_validity.py](signal_processing/pat_validity.py) | PAT hợp lệ Tuần 5: ghép R–foot trong khoảng R–R, gắn nhãn `out_of_range`/`outlier` (MAD), không xóa nhịp | Thời điểm R và foot → trạng thái từng nhịp; không đọc BP |
| [evaluation/fiducial_agreement.py](evaluation/fiducial_agreement.py) | So mốc tự động với đánh dấu tay: ghép một–một tối ưu, TP/FP/FN, bias/MAE/SD; chỉ nhận bản ghi train/val, mốc tay trên dữ liệu thật chỉ ở train; từ chối đáp án SYNTHETIC nếu không có cờ | Bảng đánh dấu tay + bảng detections → summary và per_record |
| [feature_extraction/week04.py](feature_extraction/week04.py) | Đặc trưng và cờ SQI theo cửa sổ `features-sqi-v1` | Cửa sổ ECG/PPG có metadata → đặc trưng, quality, flags |
| [feature_extraction/motion_sqi.py](feature_extraction/motion_sqi.py) | Cờ chuyển động mạnh từ IMU `motion-sqi-v0` (ngưỡng nháp, chưa khóa) | Gia tốc (g) và gyro (°/s) (n, 3), cửa sổ, bias gyro → `motion` / `no_motion_detected` / `not_evaluable` |
| [models/constant_baselines.py](models/constant_baselines.py) | Tính dự đoán hằng số B0/B1 | Nhãn train hoặc calibration → cặp dự đoán `[SBP, DBP]` |
| [models/xgboost_baseline.py](models/xgboost_baseline.py) | B3: XGBoost riêng SBP/DBP | Đặc trưng + nhãn train → model; đặc trưng val → `[SBP, DBP]` |
| [pulsedb/features.py](pulsedb/features.py), [pulsedb/pipeline.py](pulsedb/pipeline.py) | 12 đặc trưng ECG/PPG đơn giản; fit B0/B3 trên train, đánh giá val | Đoạn PulseDB + manifest/inventory split v2 → dự đoán và metrics |
| [evaluation/bp_metrics.py](evaluation/bp_metrics.py) | Tính MAE/bias/SD và tổng hợp theo người | Nhãn tham chiếu + dự đoán + ID người → kết quả đánh giá |
| [evaluation/run_registry.py](evaluation/run_registry.py) | Đọc `report.json` của runner B2/B3 thành dòng truy vết được (commit, hash config/raw/split, seed, metrics + CI); so độ lệch giữa các seed | `report.json` đã đọc thành dict → dòng bảng, `seed_spread` |
| [evaluation/subject_bootstrap.py](evaluation/subject_bootstrap.py) | CI bootstrap percentile lấy mẫu theo người; với hiệu MAE theo người còn có BCa, bootstrap-t, Student t và khoảng bao (tùy chọn); đánh giá bảng dự đoán theo manifest | Dự đoán + manifest/inventory → metrics và CI |
| [evaluation/mean_intervals.py](evaluation/mean_intervals.py) | Công thức CI của trung bình theo người, dùng chung cho phân tích và mô phỏng độ nhạy RQ1 | Giá trị theo người + ma trận lượt rút → cận CI |
| [evaluation/rq1_holm_loso.py](evaluation/rq1_holm_loso.py) | Mô phỏng chỉ dùng giả định cho SAP v1: SBP và DBP chung một nghiên cứu rồi áp Holm (mục 6); Ridge học thật trong LOSO để kiểm sự phụ thuộc giữa các d_s (mục 5), kèm hai baseline không dùng tín hiệu (trung bình theo pha, độ lệch hằng số; mục 4) | Config giả định → tỷ lệ kết luận sau Holm; tỷ lệ CI trượt, tỷ số SE; MAE và tỷ lệ vượt các baseline |
| [data_io/packet_simulation.py](data_io/packet_simulation.py) | Sinh/replay packet ECG/PPG SYNTHETIC `synthetic-packet-v2` với 6 case lỗi | Config/seed → packet → timeline, gap, offset |
| [data_io/packet_wire.py](data_io/packet_wire.py) | Codec byte Packet Schema V0.1: CRC-16/CCITT-FALSE, đóng gói, decoder dò `SYNC` theo luồng | Byte (từng đoạn bất kỳ) → packet đã kiểm CRC/header + log lỗi, byte bị bỏ |
| [data_io/packet_receiver.py](data_io/packet_receiver.py) | Kiểm tra mục 12 của schema V0.1/V0.2 theo từng phiên/kênh (`packet-logger-v3`), metadata phiên `packet-session-metadata-v1` | Packet theo thứ tự đến → issue, gap, bảng packet/mẫu có `chain_id` |
| [data_io/command_wire.py](data_io/command_wire.py), [data_io/command_desk.py](data_io/command_desk.py) | Khung lệnh PC → thiết bị (V0.2 mục 13) và hàng lệnh trong lúc `record`: một lệnh chờ một lúc, gửi lại cùng `CMD_SEQ`, ghi nhật ký | Dòng JSON trong `command_inbox.jsonl` → byte gửi cổng serial; packet `0xD3` → nhật ký |
| [pulsedb/features_b2.py](pulsedb/features_b2.py), [pulsedb/pipeline_b2.py](pulsedb/pipeline_b2.py) | B2: năm đặc trưng nhân khẩu học và HR ước lượng từ đỉnh ECG (chưa nghiệm thu); hai bảng `full` và `hr_available`, fit trên train, chỉ chấm val | Segment PulseDB (không đọc ABP, nhãn, ID) → đặc trưng; manifest + inventory → dự đoán và metrics |
| [pulsedb/h5_reader.py](pulsedb/h5_reader.py) | Đọc từng phần file Subset PulseDB (HDF5) bằng `h5py`: chỉ cột ID hay chỉ các dòng cần, theo khối; cùng giá trị như `reader.py` | File `.mat` v7.3 → `PulseSegment` của các dòng yêu cầu |
| [pulsedb/visualizer.py](pulsedb/visualizer.py) | Vẽ đoạn tín hiệu PulseDB để xem bằng mắt (notebook) | `PulseSegment` → hình matplotlib |
| [evaluation/fiducial_gate.py](evaluation/fiducial_gate.py) | Cổng nghiệm thu mốc R/foot đăng ký trước (Tuần 5): nhóm chọn, nhóm xác nhận chỉ chấm phương pháp thắng; độ lặp lại của người đánh dấu | Bảng so khớp mốc tự động/tay → pass/fail theo ngưỡng trong config |
| [data_io/packet_simulation_v3.py](data_io/packet_simulation_v3.py) | Sinh luồng byte SYNTHETIC `synthetic-packet-v3` đúng layout V0.1, 13 case lỗi | Config/seed → `stream.bin` + metadata phiên |
| [device/session_index.py](device/session_index.py) | `session-index-v1`: kiểm mỗi lần cuff của nhật ký nằm trong đúng một đầu ra ingest; phân tích RQ1 từ chối bảng đặc trưng thiếu, thừa hay lặp lần cuff | Nhật ký cuff + provenance và bảng đặc trưng → index; dòng RQ1 + index → kiểm |
| [session_app/live.py](session_app/live.py), [session_app/fake_device.py](session_app/fake_device.py) | Đọc luồng packet đang lớn cho màn hình Ghi (đệm 10 s mỗi kênh, sự kiện `0xC1`, đổi `SESSION_ID`, gói mất, mã LED từ `0xD2`); thiết bị SYNTHETIC của chế độ demo trả packet sự kiện cho các mốc | Byte → đệm hiển thị và sự kiện; thời gian → byte SYNTHETIC |
| [session_app/visit.py](session_app/visit.py) | Phần lõi của ứng dụng buổi đo (`session-app-v0`): lượt cuff (một lượt mở mỗi lúc), đếm lần bơm và trần, quy tắc đo lại, ghép sự kiện thiết bị vào lượt, kiểm nhãn, quy tắc an toàn, nhắc giờ, nhật ký buổi, sinh `cuff-log-v2` | Thao tác người vận hành + sự kiện `0xC1` (có thời điểm PC) → nhật ký buổi, dòng nhật ký cuff, danh sách ngoại lệ |
| [data_io/paper1_guard.py](data_io/paper1_guard.py) | Cổng quản trị dữ liệu bài 1 (SAP bài 1 mục 2, 7, 12): chặn nạp hai nguồn trong cùng tiến trình, trạng thái truy cập ba giai đoạn, kiểm bản kê khóa Cổng B/C cùng các bản sửa và config có hiệu lực, file cấu hình tín hiệu, bản ghi cho phép mở nhãn (ba trạng thái của CAS-BP), Git `HEAD` sạch, khóa môi trường; tính lại mức quyết định từ số lượt bác bỏ; nhật ký mở nhãn chỉ nối thêm | Bản kê khóa, repo Git, môi trường Python → trạng thái xác minh và dòng nhật ký |
| [data_io/aurora_bp.py](data_io/aurora_bp.py) | Bộ đọc Aurora-BP có che nhãn (SAP bài 1 mục 2, 3.1–3.2): phân tích theo danh sách cột cho phép (không đọc huyết áp, `pressure_quality`, `pressure`, nội dung `features.tsv`; `participants.tsv` và huyết áp chỉ sau khi mở nhãn), chặn dạng sóng và `duration` theo mã nhóm phát triển, đọc thẳng từ zip, cây người → lần khám → lần đo, kiểm kê SHA-256 và kiểm toàn vẹn tổng hợp; một cách chọn mốc và hàng chấm dùng chung cho lần chạy thử (nhãn tổng hợp), pha đếm và pha phân tích; pha phân tích đếm lại và chỉ giao nhãn khi khớp file đếm | Thư mục Aurora-BP (ngoài Git) + danh sách nhóm phát triển + các file khóa → kiểm kê SHA-256, `ProtocolCatalog`, `WaveformData` (nhóm phát triển), số đếm của lần chạy thử, file đếm, đầu vào của pha phân tích |
| [data_io/cas_bp.py](data_io/cas_bp.py) | Khung bộ đọc CAS-BP có che nhãn (SAP bài 1 mục 2, 3.1, 3.3), viết theo mô tả công khai khi chưa có dữ liệu: cây thư mục, tên cột và số dòng của `desc.csv` (không đọc giá trị, một SHA-256 chung cho mọi file), tín hiệu chỉ của nhóm phát triển có danh sách đã đăng ký; không đọc `ppw.csv`. Chưa có pha mở nhãn và chưa cắt cửa sổ | Thư mục CAS-BP → cấu trúc, bảng kiểm kê, `SessionSignals` |
| [feature_extraction/paper1_aurora.py](feature_extraction/paper1_aurora.py) | Xử lý tín hiệu và trích đặc trưng Aurora-BP theo SAP bài 1 (P1–P13, lưới C0–C5, đọc và ghi file cấu hình tín hiệu, lọc có đệm trước cửa sổ, hướng ECG/PPG, chân sóng `foot v1`, bước nhảy PAT xét trước và sau MAD, 4 đặc trưng PPG chính độc lập ECG + 4 đặc trưng mở rộng endpoint 14, tính Δ theo mốc hiệu chuẩn) | Mảng sóng `(t, ekg, optical, accel_x/y/z)` không kèm huyết áp → `WindowFeatureResult`, `DeltaFeatureResult` |
| [evaluation/paper1_models.py](evaluation/paper1_models.py), [evaluation/paper1_inference.py](evaluation/paper1_inference.py) | Fold theo người, Ridge, mô hình chỉ ΔPAT, dự đoán ngoài fold; MAE theo người, khoảng tin cậy và giá trị p của bài 1 (SAP bài 1 mục 3.1, 4.1, 6, 7) | Mảng của **một** bộ dữ liệu → dự đoán ngoài fold, d_s, CI |
| [evaluation/paper1_simulation.py](evaluation/paper1_simulation.py), [evaluation/paper1_boundary.py](evaluation/paper1_boundary.py), [evaluation/paper1_size_runs.py](evaluation/paper1_size_runs.py) | Kiểm sai lầm loại I và bảng khả năng phát hiện của bài 1 (SAP bài 1 mục 7): huyết áp mô phỏng trên đặc trưng của nhóm phát triển, tìm biên, chạy đúng code của phân tích; tập nguồn, báo cáo Cổng C và file mức quyết định | Bộ đọc ở giai đoạn Cổng B–C hay file tập nguồn, số đếm, config có hiệu lực → ba file của Cổng C, file mức quyết định |
| [evaluation/paper1_rows.py](evaluation/paper1_rows.py), [evaluation/paper1_analysis.py](evaluation/paper1_analysis.py), [evaluation/paper1_flow.py](evaluation/paper1_flow.py) | Phân tích bài 1 trên Aurora-BP (SAP bài 1 mục 4, 8–10): nhãn ΔBP và hàng chấm của phân tích chính và từng endpoint; mô hình, CI, quyết định; mất mẫu, mô tả người, kiểm tín hiệu, σ_rep | Đầu vào của pha phân tích hay người SYNTHETIC, config có hiệu lực, mức quyết định → số tổng hợp, không có mã người |
| [evaluation/paper1_analysis_runs.py](evaluation/paper1_analysis_runs.py), [evaluation/paper1_report.py](evaluation/paper1_report.py), [evaluation/paper1_trial.py](evaluation/paper1_trial.py) | Lần chạy pha phân tích (dừng trước khi học mô hình nếu đếm lại không khớp, nhật ký, provenance, bảng sai lệch, dò mã người trước khi ghi), 15 bảng và hai hình; người SYNTHETIC cho lần chạy thử | Bộ đọc ở pha phân tích hay seed → `report.json`, `tables.md`, hình; dự đoán từng hàng ở file riêng |
| [evaluation/paper1_config.py](evaluation/paper1_config.py) | So từng giá trị của `configs/analysis/paper1_analysis_v1.json` với hằng số code đang dùng; bộ đọc Aurora-BP gọi từ Cổng B trở đi và dừng khi khác | Config phân tích → không trả gì, hoặc lỗi nêu mọi giá trị khác |
| [evaluation/paper1_tuning.py](evaluation/paper1_tuning.py) | Quy trình chỉnh trên nhóm phát triển (SAP bài 1 mục 5): mẫu đánh dấu, file nhãn của hai người, xem lại chung, R chuẩn, tiêu chí kỹ thuật, chọn cấu hình một lần | Tín hiệu nhóm phát triển + nhãn hai người → file R chuẩn, file cấu hình tín hiệu, nhật ký chỉnh |
| [evaluation/paper1_marking_page.py](evaluation/paper1_marking_page.py) | Hai trang HTML chạy không cần mạng: mỗi người đánh dấu R và sườn PPG; hai người xem lại chung trên ECG | Tín hiệu đã lọc + mẫu đánh dấu → một file HTML (chứa dạng sóng: để cùng dữ liệu, ngoài Git) |

Chi tiết đầu vào/đầu ra nằm trong [README models](models/README.md) và
[README evaluation](evaluation/README.md).

## Cách chạy để xem kết quả

Mở [demo_week_03_baselines.py](../scripts/demo_week_03_baselines.py) trong
VSCode, chọn interpreter `.venv` của repo rồi bấm **Run Python File in
Terminal**. Demo tự gọi validation, B0/B1 và metrics; không cần chạy lần lượt
những file trong `software/`. Kết quả JSON hiện ở Terminal.

Các module `software/` chứa hàm/lớp được import và gọi với dữ liệu. Chúng không
có chương trình tạo ví dụ hoặc in kết quả khi chạy riêng. Xem
[README scripts](../scripts/README.md) cho cách chạy và
[README tests](../tests/README.md) cho cách kiểm tra.

## Dữ liệu được chứa và lưu ở đâu

Code B0/B1/metrics không chứa dataset thật và không tự đọc hoặc ghi file dữ
liệu. Các mảng được truyền vào và xử lý trong bộ nhớ; B0/B1 lưu các hằng số đã
fit trong đối tượng Python. Demo/test tự tạo số và ID giả lập.

Quy ước chung: cột **[SBP, DBP]**, đơn vị **mmHg**, ID người là chuỗi giả danh.
Một dòng phải là đơn vị quan sát đã được thống nhất; nhiều cửa sổ cùng lần đo
cuff không tạo nhiều nhãn độc lập. `_bp_validation.py` kiểm tra tính hợp lệ
kỹ thuật, không xác minh nguồn nhãn, split, chronology hoặc ngưỡng BP sinh lý.
Nó trả mảng hợp lệ hoặc báo `ValueError`; không tự bỏ dòng hay điền dữ liệu
thiếu. Hàm `finite_result()` còn báo lỗi khi phép tính tạo giá trị không hữu hạn.

Định nghĩa khoa học, trường hợp lỗi và các quyết định còn mở được giữ
trong [quy ước B0/B1 và metrics](../docs/protocol/week_03_baselines_metrics.md).
Kết quả giả lập chỉ kiểm chứng code/công thức, chưa chứng minh hiệu năng dự án.
