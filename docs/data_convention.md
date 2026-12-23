# Quy ước dữ liệu và ước lượng dung lượng

Quy ước dữ liệu chính thức (thư mục, ID, tên file, đơn vị, tần số lấy mẫu, truy
xuất nguồn gốc) là [quy_uoc_du_lieu.md](quy_uoc_du_lieu.md). File này chỉ giữ
quy tắc đặt tên ngắn gọn và ước lượng dung lượng lưu trữ; nếu hai file mâu
thuẫn, `quy_uoc_du_lieu.md` được ưu tiên.

## 1. Quy tắc đặt tên

- Phần không phải ID dùng chữ thường và snake_case (ví dụ `ecg_raw_2026.csv`).
- File dữ liệu **dẫn xuất** (`data/interim/`, `data/processed/`) theo mẫu
  `<subject_id>_<session_id>_<event_id>_<data_type>.<ext>` như định nghĩa trong
  `quy_uoc_du_lieu.md`. Phần ID giữ đúng định dạng ở đó (ví dụ
  `SUB001_S001_E01_window.parquet`).
- Raw thiết bị không theo mẫu trên (chốt 2026-10-29, `quy_uoc_du_lieu.md` mục 1–2):
  mỗi lần ghi là một thư mục `data/raw/<subject_id>/<session_id>/<recording>/` chứa
  một `raw.bin`. Sửa 2026-11-10: bản trước lấy `SUB001_S001_E01_raw.csv` làm ví dụ.

## 2. Tần số lấy mẫu (trạng thái)

| Nguồn | ECG | PPG | Trạng thái |
| --- | --- | --- | --- |
| PulseDB Subset (công khai) | 125 Hz | 125 Hz | Suy ra từ shape: 1250 mẫu mỗi đoạn 10 giây; khớp với bài báo PulseDB, xem [provenance PulseDB](pulsedb_provenance.md), mục 6 |
| Thiết bị prototype (V1-module) | 512 sps (MAX30001, chốt 2026-10-23) | 200 sps mỗi khe, MAX30101 ba khe xanh/đỏ/IR, `SMP_AVE = 1` (chốt 2026-10-24) | Giá trị danh định; tốc độ thực phải đo. Độ rộng xung PPG 411 µs (chốt 2026-11-27). Lý do: [interface_power_sampling_v0.md, mục 4 và 6](../configs/hardware/interface_power_sampling_v0.md) |

Không giả định hai kênh dùng chung một tần số lấy mẫu hay một clock.

## 3. Ước lượng dung lượng

Ước lượng để lập kế hoạch lưu trữ, không phải số đo:

- Giả định (cập nhật 2026-10-25): raw là luồng packet nhị phân `raw.bin` của logger
  ([packet schema V0.1](../configs/hardware/Packet_Schema_V0.1.md) và V0.2), mỗi packet
  42 byte header/CRC cộng 4 byte mỗi mẫu; số mẫu mỗi packet như firmware V1 hiện dùng:
  ECG 512 sps, 16 mẫu (106 B); PPG 3 khe × 200 sps, 8 mẫu (74 B); IMU 6 trục × 100 Hz,
  10 mẫu (82 B); nhiệt độ 1 Hz; `0xD1`/`0xD2` mỗi 10 s.
- Kết quả: khoảng 3,4 + 5,6 + 4,9 kB/s ≈ 14 kB/s, tức khoảng 0,84 MB mỗi phút hay
  50 MB mỗi giờ `raw.bin`. `packets.csv` và `samples.csv` logger sinh ra lớn hơn
  vài lần; chúng sinh lại được từ raw.

Tính lại khi đổi số mẫu mỗi packet hay tốc độ lấy mẫu.

**Đo thật (2026-11-27, bo cổ tay ba chip, 21 phút ghi):** `raw.bin` 18,0 MB (khoảng 51 MB/giờ,
khớp ước lượng); `samples.csv` 83,3 MB, `packets.csv` 22,5 MB, `t_rx_packets.csv` 10,5 MB,
`rx_chunks.csv` 0,4 MB; tổng 134,6 MB. Với `packet_logger.py record --compress-tables` (thêm
2026-11-27, ứng dụng buổi đo luôn bật) bốn bảng CSV lưu dạng `.gz`: 3,7 + 10,5 + 1,4 + 0,1 MB, tổng
cả `raw.bin` 33,7 MB, tức khoảng **95 MB mỗi giờ ghi** thay vì khoảng 385 MB. Một buổi khoảng
70 phút ghi: khoảng 110 MB kể cả đầu ra ingest; 70 buổi của nghiên cứu: khoảng 8 GB. Không file nào
bị bỏ: `t_rx_packets.csv` (giờ PC nhận từng packet) không sinh lại được từ `raw.bin`.

## 4. Đầu ra của ingest phiên thiết bị (`device-session-v2` hiện hành từ 2026-11-27; `device-session-v1` là lịch sử, đề xuất 2026-11-13, định dạng duyệt 2026-11-14)

Giao diện giữa ingest, mốc/PAT và phân tích RQ1. Code:
[session_ingest.py](../software/device/session_ingest.py),
[features.py](../software/device/features.py), script
[device_session.py](../scripts/device_session.py), config
[device_session_v2.json](../configs/data/device_session_v2.json) (từ 2026-11-27: v1 cộng mô hình
trục thời gian ECG đường thẳng, PPG theo đoạn 10 s; v1 vẫn chạy với đường thẳng. Sửa 2026-12-06:
trục ECG theo đoạn 300 s hoặc 60 s, chọn trên một lượt riêng rồi mới ghi vào config; kế hoạch đo
đồng bộ mục 9, "Sửa đổi 2026-12-06"). Cách chạy và giới hạn ở
[device_session_pipeline.md](protocol/device_session_pipeline.md). Mục 4.7 và 4.8 (thêm 2026-12-23)
là hai file do người viết, không phải output của ingest: sổ lịch đo dự kiến và thông tin buổi.

### 4.1. Đầu vào và nơi ghi

- Đầu vào là một thư mục bản ghi của `packet-logger-v3` có `session_manifest.json`. Ingest
  kiểm SHA-256 của `raw.bin` và mọi file trong `outputs_sha256`, kiểm số packet của
  `packets.csv` với `decode.json`, số mẫu từng kênh của `samples.csv` với `decode.json`.
  Lệch một chỗ là dừng (`IngestError`), không sửa.
- Không ghi gì vào thư mục bản ghi. Output là thư mục mới, ngoài `data/raw/`: dữ liệu người
  ở `data/interim/<subject_id>/<session_id>/<recording>/`; SYNTHETIC và bring-up ở
  `runs/device_session/`. Không ghi đè.

### 4.2. Thời gian mẫu (`timebase.csv`, `window_samples.csv`)

- Mọi thời gian là **µs trên đồng hồ `esp_timer` của MCU** (`clock_id` của metadata), gốc là
  lúc MCU khởi động của `device_session_id` đó. Cột `t_us`, số thực.
- Mỗi kênh giữ thời gian riêng. Không resample, không dịch kênh này cho khớp kênh kia, không
  ghép theo chỉ số mẫu.
- Theo từng (`device_session_id`, kênh, `chain_id`): hồi quy `T_ANCHOR_US = a + b·k` trên các
  packet có `disposition = accepted`, k là chỉ số mẫu cuối của packet (Packet Schema V0.1 mục
  5.3). Rồi `t_us(k) = a + b·k − L`, L là `latency_l_us` của kênh trong metadata (ECG có mốc
  `SAMP` dùng `latency_samp_l_us`; không trộn hai nguồn mốc trong một chuỗi).
- Khe PPG j cộng (j − 1)·Δ(`LED_PW`) theo trạng thái MAX30101 của `0xD2` (Packet Schema V0.1
  mục 7). Không có `0xD2` hoặc `LED_PW` đổi trong phiên thì không cộng và gắn cờ
  `slot_offset_unknown`.
- L là null thì thời gian không trừ L, kênh mang cờ `latency_unknown`, và PAT không được tính
  (`pat:upstream_delay_unknown`). Với mốc FIFO, L của ECG và PPG chỉ được ghi sau khi loạt xác
  nhận của kế hoạch đo đồng bộ mục 11.9 đạt (Packet Schema V0.2, ghi chú đầu mục 7, chốt
  2026-12-06).
- L chỉ đúng với bo, bản dựng firmware, thanh ghi, nguồn mốc và mô hình trục thời gian lúc đo L. Khối
  `latency_setup` của config ghi lại các điều kiện đó; ingest so từng bản ghi thiết bị và từng cửa sổ.
  Cửa sổ khác một điểm mang cờ `pat:latency_setup_differs` và không có PAT; đặc trưng PPG và nhãn vẫn
  giữ (thêm 2026-12-23; Packet Schema V0.2 mục 7). Dòng LED không nằm trong điều kiện.
- **Cửa sổ mang cờ đó dùng thời gian chưa trừ L**, cả khi tính đặc trưng lẫn ở `window_samples.csv`.
  `latency_l_us` của `timebase.csv` là L của metadata, đã trừ ở các cửa sổ không mang cờ.
- `checked_time_span` của config là đoạn [602,04; 4 202,04) s trên đồng hồ MCU, tức đoạn đã kiểm độ
  lệch ECG–PPG. Cửa sổ của bản ghi thiết bị không nằm trọn trong đoạn đó mang cờ
  `time:outside_checked_span`; cờ này chỉ dùng cho endpoint 15 ([SAP v1](protocol/sap_v1.md) mục 3).
- `timebase.csv`: `device_session_id, channel, chain_id, n_anchors, a_us, b_us, fs_hz,
  residual_sd_us, residual_block_max_us, anchor_source, nominal_rate, latency_l_us`. Chuỗi chỉ có
  một mốc dùng tốc độ danh định (`nominal_rate = True`, cờ `single_anchor_nominal_rate`).
  `residual_block_max_us` (thêm 2026-11-15, chốt 2026-12-10) là trị tuyệt đối lớn nhất của trung vị
  phần dư theo khối 10 s, đúng thống kê của tiêu chí A3 (khối cuối dưới 5 s gộp vào khối trước;
  trống khi chuỗi dưới 3 mốc); vượt 0,2 ms thì có cờ `timebase_residual_above_a3` (chỉ báo,
  thời gian mẫu không đổi).
- `window_samples.csv`: `event_id, channel, name, chain_id, sample_index, t_us, value` cho mọi
  mẫu trong cửa sổ lưu `[t0 − 60 s, t0)` của từng lần cuff.
- Đơn vị `value`: mã ADC như `samples.csv`. ECG là nguyên word 24 bit của MAX30001; phần tính
  đặc trưng tách mẫu 18 bit có dấu (`ecg_codes`). PPG là số đếm 18 bit. Chưa đổi sang mV hay nA.

### 4.3. Sự kiện (`events.csv`)

`device_session_id, event_ordinal, code, name, t_us`. Mã: 1 `cuff_t0`, 2 `cuff_end`,
3 `sync_pulse`, 4 `operator_mark` (Packet Schema V0.1 mục 10). `t_us` là `T_ANCHOR_US` của packet
`0xC1`, không trừ độ trễ.

### 4.4. Nhật ký cuff (`cuff_log.csv`, đầu vào) và cửa sổ (`cuffs.json`)

Định dạng nhật ký cuff (chốt 2026-11-13, duyệt 2026-11-14; trước đó metadata ghi "chưa chốt"). Một
dòng mỗi lần bấm cuff, cột đúng thứ tự:

`recording, event_id, phase, device_session_id, t0_event_ordinal, phase_mark_event_ordinal,
cuff_end_event_ordinal, sbp_mmhg, dbp_mmhg, pulse_rate_bpm, status, safety_stop, led_readjusted,
pilot, note`

- `event_id` dạng `E01`, duy nhất trong buổi; `phase` ∈ {M0, M1, M2}.
- `status`: `valid` (có SBP/DBP), `no_result` (máy xả bình thường nhưng không ra số; lần đo lại
  là một dòng mới), `device_error` (máy lỗi). Chỉ dòng `valid` có SBP/DBP; DBP < SBP.
- `safety_stop`: 1 nếu lượt có cờ dừng an toàn (SAP mục 10), ngược lại 0.
- `led_readjusted`, `pilot` (thêm 2026-11-13, duyệt 2026-11-14): 0 hoặc 1, **giống nhau trên mọi dòng**
  của một nhật ký (một nhật ký là một buổi của một người); ingest từ chối nếu khác. `led_readjusted`
  = 1 khi buổi đó chỉnh lại mã LED (protocol 6.1, "Buổi sau lệch thang"). `pilot` = 1 khi người
  này làm pilot (SAP mục 1–2). Từ 2026-12-23, `pilot` lấy từ lựa chọn bắt buộc lúc chuẩn bị buổi và
  phải giống nhau ở hai buổi (mục 4.8). Lý do điền ở nhật ký cuff, không ở metadata phiên của logger:
  metadata được viết lúc bắt đầu ghi, trước khi biết buổi có phải chỉnh LED hay không; nhật ký cuff
  được điền trong và sau buổi, cùng chỗ với các thông tin khác của buổi.
- Ba cột `*_event_ordinal` là `event_ordinal` của sự kiện mã 1, 4, 2 trong `decode.json`, do
  người vận hành điền sau buổi. Ingest từ chối khi ordinal không có hoặc sai mã. `t0` bắt buộc;
  thiếu `cuff_end` thì gắn cờ `cuff_end_missing`; M1/M2 thiếu mốc pha thì `phase_mark_missing`.
- `recording` là tên thư mục bản ghi; một buổi nhiều bản ghi dùng chung một nhật ký.
- **Thứ tự sự kiện (thêm 2026-12-23).** Các dòng theo thứ tự đã đo, và ordinal phải theo đúng thứ tự
  đó: `t0` của lượt sau đứng sau `cuff_end` của lượt trước, mốc pha đứng giữa hai `t0`, `cuff_end` đứng
  sau `t0` của chính nó. Ứng dụng kiểm trước khi khóa, để hai lượt không bị ghép nhầm tín hiệu của nhau.
  Từ 2026-12-24 ứng dụng so thêm với nhật ký buổi: không nhận `t0` đã bị đánh dấu nhầm hay không được
  gán trong buổi, sự kiện của lượt khác, và mã 4 của nút khác.
- **Sửa sau buổi (thêm 2026-12-23).** Chỉ sửa bằng lệnh sửa của ứng dụng, theo phiếu giấy, với mã của
  hai người khác nhau: người sửa và người đối chiếu phiếu. Nhật ký buổi ghi giá trị cũ, giá trị mới, lý
  do, hai mã và giờ, rồi ghi lại hash của file mới. Nó ghi thêm lúc sửa đã có lần ingest nào bắt đầu
  chưa, đã có chỉ mục buổi nào chưa, và vị trí nào đổi lượt được chọn làm nhãn. File bị sửa ngoài đường
  này thì ứng dụng và lần chạy RQ1 từ chối. Không thêm, xóa hay đổi thứ tự lượt đo. Mỗi lần sửa phải
  ingest lại và sao lưu lại ([đặc tả ứng dụng](protocol/session_app_spec_v0.md) mục 10.3).

**`cuff-log-v2` (chốt 2026-11-27, [SAP v1](protocol/sap_v1.md) mục 2; cài cùng ngày trong
`session_ingest.read_cuff_log`, `device_session.py` từ chối v1 với dữ liệu người).** Giữ nguyên mọi
cột trên, thêm hai cột ở cuối:

- `repeat_of_event_id`: trống ở lượt gốc; ở lượt đo lại là `event_id` của lượt ngay trước nó ở
  cùng vị trí trong lịch. Lượt đó phải có trước, cùng người, cùng buổi và cùng `phase`, kể cả khi
  hai lượt nằm ở hai bản ghi khác nhau (MCU khởi động lại).
- `repeat_reason`: trống ở lượt gốc; ở lượt đo lại là `no_result` (lượt trước xả bình thường mà
  không ra số) hoặc `observed_motion` (người vận hành thấy cử động trong 60 s trước cuff và ghi
  trước `t0`).
- Chỉ M0 được có lượt đo lại; ingest từ chối lượt đo lại ở M1, M2, liên kết tới lượt không có hay
  ở dòng sau, lượt `device_error`, `no_result` khi lượt trước có số, một lượt bị đo lại hai lần,
  quá 2 lượt đo lại mỗi buổi, lượt đo lại có `t0` không sau `t0` của lượt nó đo lại (cùng bản ghi và
  phiên MCU), quá số lượt gốc của lịch (M0 hai, M1 một, M2 một; một lượt đo lại thiếu liên kết sẽ
  vượt số này), và dòng thiếu hay thừa cột. Điều kiện "cử động ghi trước `t0`" của `observed_motion` do ứng dụng
  buổi đo kiểm trên nhật ký buổi; ingest không thấy nhật ký đó.
- Tên version ghi ở dòng đầu của nhật ký buổi của ứng dụng và trong provenance của ingest; đọc
  nhầm version thì dừng.
- Bảng đặc trưng (mục 4.6) mang hai cột này sang để phân tích chọn nhãn cho mỗi vị trí.

`cuffs.json`: mỗi lần cuff có `t0_us`, `cuff_end_us`, cửa sổ lưu `stored_window_us` =
`[t0 − 60 s, t0)`, các cửa sổ phân tích `pre_10s`, `pre_20s`, `pre_30s`, `pre_60s`
(protocol 6.2), đoạn bơm `cuff_inflating_us` = `[t0, cuff_end]`, `inflation_s`,
`phase_mark_to_t0_s` và cờ `window_starts_before_phase_mark` khi cửa sổ lưu bắt đầu trước mốc
pha (protocol 6.4: cửa sổ phải nằm trọn trong nghiệm pháp).

### 4.5. Tóm tắt phiên (`session_summary.json`)

Thời lượng; theo kênh: tốc độ danh định, tốc độ ước lượng và độ lệch ppm, số chuỗi, packet
nhận, mất, tỷ lệ mất, mẫu nhận, mẫu mất đã đếm, số khoảng trống, packet bị cách ly, đếm bit
STATUS (FIFO tràn, bộ đệm MCU tràn, lead-off, lỗi AFE, ALC tràn), L đã trừ chưa, offset khe; số
sự kiện theo mã, số marker, số lần cuff theo `status`, `issue_counts` của logger, cờ của ingest,
`ppg_led_lock`. Thêm 2026-12-23: `latency_setup_problems` (các điểm khác với lúc đo L của bản ghi hay
của bất kỳ cửa sổ nào, rỗng là không khác; từng cửa sổ ở `hardware_quality` của `cuff_features.json`) và
`gyro_bias` (lần cuff M0 dùng làm lúc nghỉ, bias ba trục hay lý do không có).

### 4.6. Bảng đặc trưng theo lần cuff (`cuff_features.csv`)

Đầu vào của [run_rq1_analysis.py](../scripts/run_rq1_analysis.py). Một dòng mỗi lần cuff:

`subject_id, session_id, session_start_utc, recording, event_id, phase, status, safety_stop,
led_readjusted, pilot, repeat_of_event_id, repeat_reason, sbp_mmhg, dbp_mmhg, window_pre_s,
ppg_color, ppg_rise_time_ms,
ppg_width50_ms, ppg_amplitude, ppg_hr_bpm, ecg_hr_bpm, ecg_rmssd_ms, pat_ms,
pat_sqi_v2_median_ms, pat_n_valid, flags, source_type`

- Đặc trưng tính trên cửa sổ chính `[t0 − 30 s, t0)` (duyệt làm giá trị cho pilot, khóa trên
  pilot), của màu ghi ở `ppg_color` (xanh, khe 1, duyệt 2026-11-14); màu này dùng cho mọi đặc
  trưng PPG và PAT của dòng. Ô trống là không tính được.
- `session_start_utc` (thêm và duyệt 2026-11-14): `pc_start_time_utc` trong manifest của logger,
  ISO 8601 có múi giờ. Phân tích RQ1 bắt buộc cột này trên dòng không phải SYNTHETIC và dừng khi
  một bản ghi của phiên sau bắt đầu trước bản ghi muộn nhất của phiên trước.
- Cửa sổ không có mẫu ECG nào có cờ `ecg:absent` (thêm 2026-11-14); đặc trưng PPG vẫn được tính,
  PAT và đặc trưng ECG để trống.
- Kênh PPG phủ quá ít cửa sổ để tìm chân sóng (dưới 0,7 s) hay có thời gian không tăng thật sự
  thì có cờ `pat:no_foot_span` và PAT để trống (thêm 2026-11-15); buổi vẫn chạy tiếp.
- `ppg:led_not_locked` (sửa 2026-11-15, chốt 2026-12-10): máy không chạy với mã LED đã khóa trong cửa
  sổ, hay không xác minh được điều đó; trạng thái chi tiết (`led_lock_status`) ghi ở
  `cuff_features.json` ([SQI v1](protocol/sqi_specification_v1.md) mục 3.3). Phân tích RQ1 bỏ
  lần cuff mang cờ này khỏi hiệu chuẩn, tập chính và tập học ([SAP v1](protocol/sap_v1.md) mục 2).
- `pat_ms` là trung vị PAT hợp lệ của `pat-validity-v1`; `pat_sqi_v2_median_ms` là trung vị
  của cách ghép `features-sqi-v2`, giữ để so.
- `flags`: cờ SQI v1 (mục 3.1, 3.2, 3.3) và cờ cửa sổ, nối bằng `;`. Giá trị đứng sau mỗi cờ (tỷ số
  hướng QRS, trạng thái cử động cùng các đại lượng IMU, trạng thái mã LED) nằm trong
  `cuff_features.json`.
- `led_readjusted`, `pilot` (0/1) chép từ nhật ký cuff (mục 4.4; thêm 2026-11-13, duyệt 2026-11-14).
  Phân tích RQ1 bắt buộc hai cột này và `safety_stop` trên mọi dòng không phải SYNTHETIC; thiếu
  hay sai giá trị thì dừng, không mặc định 0. `led_readjusted` loại cả buổi đó (phiên ≥ 2) khỏi tập
  chính và tập học; `pilot` loại người đó (SAP mục 1–2).
- **Bản ghi bị ngắt (thêm 2026-12-23).** Bản ghi không có manifest, hay có manifest không đọc được vì mất
  điện lúc đang ghi, thì ingest chỉ tạo bảng nhãn: đủ các dòng cuff, cờ `recording:interrupted` và
  `ppg:led_not_locked`, mọi ô đặc trưng trống. Tín hiệu không được dùng
  ([SAP v1](protocol/sap_v1.md) mục 2). Manifest đọc được mà sai hash thì không phải bị ngắt: ingest dừng.

`provenance.json` đi kèm mỗi bảng: SHA-256 của `raw.bin`, manifest, nhật ký cuff, config và từng file
code; commit; version; SHA-256 của `cuff_features.csv` và `cuff_features.json`. Thêm 2026-12-23:
`subject_id`, `session_id` (cho bảng không có dòng nào) và `interrupted`.

**Chỉ mục buổi (`session-index-v2`, sửa 2026-12-23).** Mỗi thư mục buổi có `session_index.json`; sửa
nhật ký rồi ingest lại thì có thêm `session_index_2.json`, `_3`..., bản cũ giữ nguyên và chỉ bản mới
nhất được dùng. Chỉ mục ghi: người, buổi, SHA-256 của nhật ký cuff, danh sách `event_id`, từng lần
ingest với SHA-256 của bảng, các bộ mã LED đã khóa (`led_locks`, thứ tự xanh, đỏ, hồng ngoại), pilot,
thông tin người tham gia, kết quả đo hai tay, số vị trí đã bấm cuff theo pha (`slots_pressed`, đếm từ
nhật ký buổi), các chỗ đã sửa và các bản ghi bị ngắt. Buổi dừng trước bản ghi đầu tiên, ví dụ ở lần đo
sàng lọc, cũng có chỉ mục.

- `corrections`: mỗi giá trị đã sửa một mục, gồm `event_id` (`*` là cả buổi), `column`, `old`, `new`,
  `reason`, `by`, `checked_by`, `t_utc`, `after_ingest` (đúng khi lúc sửa đã có lần ingest nào bắt đầu,
  kể cả lần hỏng giữa chừng; thêm 2026-12-24) và `index_revision` (số của chỉ mục mới nhất lúc sửa;
  trống khi chưa có chỉ mục).
- `label_changes`: mỗi vị trí đổi lượt được chọn làm nhãn vì một lần sửa một mục, gồm `slot` (lượt gốc
  của vị trí), `old`, `new` (trống là không có lượt hợp lệ), `after_ingest`, `index_revision`, `t_utc`.

`report.json` của RQ1 đếm hai mục này theo buổi (`session_indexes.corrections`), không chép giá trị. Lần
chạy RQ1 từ chối khi:

- thiếu bảng, thừa bảng, bảng của buổi khác, hay chỉ mục cũ;
- `pilot` khác nhau giữa hai buổi, hay giữa bảng đặc trưng và chỉ mục;
- hai bản ghi hay hai buổi thành cùng một phiên sau xét duyệt mã phiên;
- hai buổi khác mã LED mà không có `led_readjusted`, so sau xét duyệt ([SAP v1](protocol/sap_v1.md)
  mục 2).

### 4.7. Sổ lịch đo dự kiến (`planned_visits.csv`, thêm 2026-12-23)

Bảng đặc trưng chỉ có các lần cuff đã bấm. Buổi không diễn ra và lần cuff không bấm chỉ thấy được khi so
với lịch dự kiến, nên nhóm giữ một sổ riêng. `run_rq1_analysis.py --planned-visits` bắt buộc với dữ
liệu thật ([SAP v1](protocol/sap_v1.md) mục 10).

CSV, UTF-8, cột đúng thứ tự:

`subject_id, session_id, pilot, planned_date, m0, m1, m2, outcome, reason`

- Mỗi người đúng hai dòng, S001 và S002, **ghi cả hai trước buổi 1**. Người bỏ giữa chừng vẫn còn dòng
  S002.
- `pilot`: 0 hoặc 1, giống nhau ở hai dòng và khớp với lựa chọn trong ứng dụng.
- `planned_date`: ngày hẹn đầu tiên, dạng `YYYY-MM-DD`. Dời hẹn thì **không sửa ô này**; ghi ngày mới và
  lý do vào `reason`.
- `m0`, `m1`, `m2`: số lần cuff dự kiến của từng pha. `m0` luôn là 2; `m1`, `m2` là 1, hoặc 0 khi người
  tham gia từ chối trước nghiệm pháp đó, và khi đó `reason` bắt buộc. M1, M2 bị bỏ trong buổi vì ngưỡng
  an toàn thì **giữ số dự kiến**, để số lần mất được đếm. Lượt đo lại không tính vào đây.
- `outcome`: `done` khi buổi đã bắt đầu thủ tục, kể cả bị dừng ở lần đo sàng lọc hay bị cách ly khi xét
  duyệt mã phiên; `missed` khi buổi không bao giờ bắt đầu, và khi đó `reason` bắt buộc. Trong lúc thu
  thì để trống; còn ô trống thì lần chạy RQ1 dừng.
- Buổi thứ ba (hẹn lại sau khi phiên 2 bị dừng) không ghi vào sổ này.
- `reason`: chữ tự do, không ghi tên, số điện thoại hay thông tin nhận dạng.

File để ở `data/processed/planned_visits.csv` (Git bỏ qua), sao lưu cùng dữ liệu người. Lần chạy RQ1 so
sổ với chỉ mục của các buổi đã đo, sau xét duyệt mã phiên. Nó dừng khi: buổi đã đo mà sổ không ghi `done`;
buổi sổ ghi `done` mà không có chỉ mục; người pilot khác nhau; hay một pha có số vị trí đã bấm nhiều hơn
dự kiến. Báo cáo ghi SHA-256 của sổ.

### 4.8. Thông tin buổi (`visit.json`, `session-app-visit-v2`, 2026-12-23)

Ứng dụng tạo file này một lần khi chuẩn bị buổi, trong thư mục buổi, và không bao giờ ghi đè. Muốn sửa
thì dùng lệnh sửa có lưu vết (mục 4.4); giá trị đã sửa nằm ở nhật ký buổi và chỉ mục buổi.

- `pilot`: người vận hành phải chọn, không có mặc định; buổi 2 phải giống buổi 1.
- `participant`, chỉ ở buổi 1, chép từ phiếu sàng lọc: `age_years` (số nguyên, 18–35), `sex` (`male`,
  `female`), `handedness` (`right`, `left`, `both`), `arm_circumference_cm` (chu vi bắp tay **phải**,
  15–60 cm), `cuff_size` (chữ in trên vòng bít). Không ghi tên và ngày sinh.
- Kết quả đo hai tay nằm ở nhật ký buổi: số đo từng tay, `sbp_difference_mmhg` và `interarm_diff` (đúng
  khi hiệu SBP ≥ 10 mmHg), hoặc lý do không đo tay trái. Chỉ mục buổi chép kết quả này khi nó khớp hai
  nhãn đã lưu, không thì để trống (sửa 2026-12-24).

### 4.9. Dự đoán theo lần cuff của RQ1 (`cuff_predictions.csv`, thêm 2026-12-23)

`run_rq1_analysis.py` ghi file này cạnh `report.json`, để vẽ lại hình hay tính lại bảng mà không phải chạy
lại phân tích. Mỗi dòng là một lần cuff và một đầu ra:

`subject_id, session_id, event_id, phase, cuff_set, target, delta_bp_mmhg`, rồi mỗi mô hình một cột.

- `cuff_set`: `main` là tập phân tích chính (phiên 2); `session1_maneuver` là cuff M1, M2 phiên 1, chỉ
  dùng cho RQ2b.
- `target`: `SBP` hoặc `DBP`. `delta_bp_mmhg`: ΔBP tham chiếu so với BP₀.
- Cột mô hình: ΔBP dự đoán ngoài fold (mmHg). Ô trống là mô hình đó không có dự đoán cho lần cuff này.

File có mã người và huyết áp, nên thư mục kết quả để ngoài Git. SHA-256 của file nằm trong `report.json`.
