# Đặc tả SQI v1: chất lượng tín hiệu của một lần đo cuff

> **Trạng thái: cấu trúc cờ và cách dùng chốt 2026-11-12; danh sách cờ theo
> `device-features-v8`, sửa 2026-12-27; ngưỡng chưa khóa, khóa theo mục 6.** Gộp các quyết định
> đã chốt ở
> [protocol v0.3](protocol_outline_v0.2.md) mục 7.3, cờ `features-sqi-v2`
> ([week04.py](../../software/feature_extraction/week04.py)) và `motion-sqi-v0`
> ([motion_sqi.py](../../software/feature_extraction/motion_sqi.py)) thành một đặc tả cho dữ
> liệu thiết bị, rồi thêm các cờ của phần cứng V1 (mục 3.3).
>
> - Mọi ngưỡng ở đây là đề xuất kỹ thuật **chưa có nguồn**. Chúng được khóa trên bản ghi G2 của
>   thành viên nhóm (mục 6; ghi ngày và commit) trước buổi pilot đầu tiên.
> - Không chọn ngưỡng theo sai số dự đoán BP.
> - Đặc tả này không áp cho PulseDB: PulseDB là dữ liệu đã làm sạch, không có STATUS hay IMU.
> - **Sửa 2026-11-15 (chốt 2026-12-10):** `ppg:led_not_locked` bắt thêm ba trường hợp và trở
>   thành cờ tuân thủ protocol (mục 1, 3.3); thêm `pat:no_foot_span` (mục 3.1); mục 8 ghi phần code
>   đã có.
> - **Sửa 2026-12-23 (chốt):** mục 3 thêm các cờ code đã có mà bản trước chưa ghi và các cờ mới của
>   `device-features-v6`; mục 3.2 ghi cách lấy bias của gyro; mục 5 ghi vì sao tập loại giữ nguyên;
>   mục 6 định nghĩa "bản ghi G2 của thành viên nhóm" và gộp ba phép kiểm K3–K5 của protocol; mục 7,
>   8 theo code.
> - **Sửa 2026-12-27 (chốt):** mục 3.3 thêm `ecg:low_amplitude` (ECG không thấy QRS) của
>   `device-features-v7`; mục 5 ghi vì sao cờ này không vào tập loại; mục 6 thêm phép kiểm để khóa
>   ngưỡng của nó. Cùng ngày, `device-features-v8`: hướng ECG khi R và S cao gần bằng nhau (mục 3.3,
>   bước 4 của mục 6).

## 1. Vai trò của SQI trong phân tích

- **Phân tích chính của RQ1 không loại lần đo nào theo SQI** (chốt 2026-10-29). Lần đo chỉ ra
  khỏi phép so sánh chính khi không **tính được** đặc trưng (mục 4), hoặc khi máy không chạy với
  mã LED đã khóa (`ppg:led_not_locked`; cờ tuân thủ protocol 6.1, không phải ngưỡng chất lượng;
  [SAP v1](sap_v1.md) mục 2, chốt 2026-12-10). Đây là điều kiện tính được,
  không phải ngưỡng chất lượng. Mất ECG hay mất PPG xử lý theo protocol mục 10 và
  [SAP v1](sap_v1.md) mục 10.
- **Phân tích phụ đăng ký trước:** lặp lại phép so sánh chính sau khi bỏ các lần đo có cờ trong
  tập loại của mục 5. Coverage được báo trên toàn bộ lần đo, theo từng người.
- **RQ3 (thăm dò):** dùng các chỉ số liên tục ở mục 3 làm điểm từ chối, so trên cùng một tập
  lần đo.

## 2. Đơn vị và cửa sổ

- Đơn vị là một lần đo cuff (`event_id`), cho đúng một cặp nhãn SBP/DBP (protocol 7.1). Không
  có cửa sổ nào thành mẫu riêng.
- Cửa sổ tín hiệu là `[t0 − L, t0)`, với `t0` là lúc bấm cuff (protocol 6.2). L được chọn trong
  10/20/30/60 s và khóa trên pilot. Đề xuất chính là 30 s, chờ pilot.
- Mỗi cờ được tính trên cả cửa sổ. Đặc trưng là trung vị theo nhịp trong cửa sổ, theo `week04.py`.

## 3. Các cờ và chỉ số

### 3.1. ECG và PPG (`features-sqi-v2`, đã có code)

| Cờ | Ý nghĩa |
| --- | --- |
| `ecg:<issue>`, `ppg:<issue>` | Kênh không chuẩn bị được (`prepare`: phẳng, không hữu hạn, quá ngắn) |
| `ecg:too_few_peaks`, `ecg:insufficient_rr_intervals` | Không đủ đỉnh R (dưới `min_beats`) hay khoảng RR để tính HR |
| `ppg:too_few_feet`, `ppg:insufficient_foot_intervals` | Không đủ chân sóng hay khoảng giữa chân sóng |
| `ppg:no_complete_half_height_pulse` | Không có nhịp đủ để đo độ rộng tại 50 % biên độ |
| `ppg:too_few_half_height_pulses` | Có nhịp đo được độ rộng 50 % nhưng ít hơn `min_beats` (3): độ rộng để trống (thêm 2026-12-23, `device-features-v6`; trước đó trung vị của một nhịp cũng được nhận) |
| `ppg:shape_inconsistent` | Tương quan hình dạng nhịp với template dưới `shape_min_correlation` |
| `pat:alignment_unverified`, `pat:clock_unverified`, `pat:upstream_delay_unknown` | Chưa đủ căn cứ thời gian để ghép R với chân sóng; PAT không tính |
| `pat:unmatched_beats` | Có nhịp R không tìm được chân sóng, hoặc chân sóng không phân định được |
| `pat:too_few_pairs` | Ít cặp R–foot hơn `min_beats`; của cách ghép cũ, từ `device-features-v4` chỉ còn để đối chiếu |
| `pat:ppg_not_usable` | Có R nhưng PPG của màu đó không chuẩn bị được (ví dụ quá ngắn cho bộ lọc): không tìm chân sóng, PAT không tính |
| `pat:too_few_valid` | Ít hơn 3 nhịp có PAT hợp lệ (trong 80–400 ms và không ngoại lai): PAT để trống |
| `pat:too_few_in_range_for_outlier_rule` | Ít hơn 3 nhịp trong 80–400 ms, nên không xét ngoại lai |
| `pat:mad_zero` | MAD của PAT bằng 0: chỉ dùng mức sàn 10 ms để xét ngoại lai. Không làm mất PAT |
| `pat:no_foot_span` | PPG phủ quá ít cửa sổ (dưới 2 × `edge_s` + `foot_lookback_s`, tức 0,7 s) hay thời gian PPG không tăng thật sự: không chân sóng nào tìm được, PAT không tính (thêm 2026-11-15; trước đó một cửa sổ như vậy làm dừng cả buổi) |
| `feature:<tên>:arithmetic_nonfinite` | Một đặc trưng tính ra không hữu hạn |

Chỉ số liên tục cho RQ3: `ppg_shape_correlation`, `pat_pair_fraction`, `pat_iqr_ms`, số đỉnh
và số chân sóng.

### 3.2. Cử động (`motion-sqi-v0`; có trong ingest từ `device-features-v6`)

Mỗi cửa sổ có đúng một nhãn: `motion`, `no_motion_detected` hoặc `not_evaluable`. Bảng đặc trưng
ghi cờ `motion` hoặc `motion:not_evaluable`; không có cờ nào nghĩa là `no_motion_detected`. Định
nghĩa theo protocol 7.3 ý 5:

- gia tốc lọc 0,5–10 Hz và gyro lọc thông thấp 10 Hz;
- lấy P95 trên cửa sổ trượt 1 s;
- ngưỡng nháp 0,15 g và 20 °/s.

Chỉ số liên tục: giá trị lớn nhất của P95 trượt, tỷ lệ mẫu vượt ngưỡng.

Cách tính trên bản ghi thiết bị (chốt 2026-12-23, `software/device/motion.py`):

- **Cửa sổ:** cửa sổ chính `[t0 − L, t0)`. Bộ lọc được dùng thêm tối đa 5 s trước cửa sổ nếu đoạn đó
  liền mạch; không dùng mẫu nào sau `t0`. Sáu trục có thể lệch nhau vài µs khi một trục mất packet, nên
  thời điểm muộn nhất của sáu trục là thời điểm của mẫu ghép; sáu trục lệch nhau từ nửa chu kỳ mẫu trở
  lên thì không thành một mẫu (tính là mất mẫu).
- **Bias của gyro:** lấy từ 30 s ngay trước `t0` của lần cuff M0 đầu tiên trong phiên MCU mà 60 s
  trước `t0` không có dấu nào của người vận hành (sự kiện mã 4). 30 s này cắt theo đồng hồ MCU, không
  theo số mẫu. Đoạn đó có mất mẫu, bão hòa hay cử động, **xét cả gyro lẫn gia tốc**, thì không có bias
  và không tìm đoạn khác. Khi đó cửa sổ vẫn có thể là `motion` theo gia tốc, nhưng không bao giờ là
  `no_motion_detected`.
- **Bias chỉ dùng cho cửa sổ có `t0` từ lúc đoạn nghỉ đó kết thúc trở đi.** Cửa sổ trước đó (ví dụ M0
  đầu bị đánh dấu nên bias lấy ở M0 sau) coi như thiếu bias, vì đoạn nghỉ nằm sau `t0` của nó.
- **`not_evaluable`** khi: không có IMU, metadata thiếu tốc độ danh định của một trục, mất mẫu trong cửa
  sổ, thiếu bias, bão hòa, hoặc trạng thái BMI270 đang có hiệu lực trong cửa sổ (`0xD2`) không phải chip
  đã cấu hình ở ±4 g và ±500 °/s. Trạng thái bắt đầu sau cửa sổ không xác nhận được gì cho cửa sổ đó.

### 3.3. Cờ của phần cứng V1 (mới ở v1; có code từ 2026-11-14)

Lấy từ STATUS và nội dung packet của Packet Schema V0.2 trong cửa sổ:

| Cờ | Định nghĩa | Ngưỡng đề xuất |
| --- | --- | --- |
| `ppg:adc_saturation` | Tỷ lệ mẫu PPG của từng màu chạm trần ADC. Trần lấy theo độ phân giải trong `0x0A` của `0xD2`, như dòng DC của logger ([packet_logger.md](packet_logger.md)). Từ `device-features-v5`, mẫu bằng 0 cũng tính là bão hòa | > 5 % thời gian cửa sổ, theo protocol 6.1 và 7.3 ý 1 |
| `ppg:alc_overflow` | Có packet PPG mang STATUS bit 6 | Bất kỳ |
| `ecg:lead_off` | Có packet ECG mang STATUS bit 2. **Sửa 2026-11-24** ([bring-up](../../hardware/test_reports/2026-11-20_v1_bringup.md) mục 9.10): bit 2 bật cả khi tiếp xúc tốt trên breakout v2, nên cờ đổi thành: trong cửa sổ có mẫu ECG thô có \|giá trị\| ≥ 35 mV (70 % thang ±50 mV; lúc tháo dây đo được khoảng 41 mV, ECG và nhiễu cử động trong mục 9.10 dưới 10 mV), tính cả 30 s sau mẫu như vậy cuối cùng; chỉ mẫu có ETAG hợp lệ; chỉ bắt tuột làm kịch biên, không bắt tiếp xúc kém mà không kịch biên; `device-features-v3` | Bất kỳ; cửa sổ **không tính PAT** ([kế hoạch đo đồng bộ](../../hardware/test_reports/sync_10min_test_plan.md) mục 11.4) |
| `ecg:timing_unverified` (thêm 2026-11-21, `device-features-v2`) | Có packet ECG mà A10 gắn cờ hoặc chưa chấm được (10 s đầu mỗi chuỗi), [kế hoạch đo đồng bộ](../../hardware/test_reports/sync_10min_test_plan.md) mục 11.2, 11.4 | Bất kỳ; cửa sổ **không tính PAT**, đặc trưng PPG vẫn tính |
| `ecg:afe_error` (thêm 2026-11-21, `device-features-v2`) | Có packet ECG mang STATUS bit 3 (lỗi đọc AFE, gồm lỗi kiểm tốc độ của chế độ FIFO) | Bất kỳ; cửa sổ **không tính PAT**, đặc trưng PPG vẫn tính |
| `ecg:absent` | Không có mẫu ECG nào trong cửa sổ | Bất kỳ; không có PAT, HR và RMSSD từ ECG; đặc trưng PPG vẫn tính |
| `ecg:low_amplitude` (thêm 2026-12-27, `device-features-v7`) | ECG quá nhỏ để thấy QRS: nhịp trung vị của cửa sổ, sau khi chặn 50 Hz, lệch khỏi mức nền dưới 0,15 mV theo cả hai phía. Nhắm vào ECG phẳng mà không kịch biên, như lượt ghi 2026-12-24 ([bring-up](../../hardware/test_reports/2026-11-20_v1_bringup.md) mục 12.23; lượt đó chưa chạy lại bằng quy tắc này). Cách tính, căn cứ và giới hạn: [pipeline](device_session_pipeline.md) mục 3.4. Dưới 5 nhịp thì không đo được: gắn `ecg:orientation_unclear`, nên cũng không có PAT. Số đo ở `hardware_quality.ecg_amplitude_mv` | 0,15 mV, bản nháp; coi như **không có ECG**: không có đỉnh R, PAT, HR và RMSSD từ ECG, không xét hướng; đặc trưng PPG vẫn tính |
| `ecg:fast_recovery` (2026-12-10, `device-features-v5`) | Trong cửa sổ, hay trong đoạn đệm mà bộ lọc dùng, có mẫu ECG mang ETAG hồi phục nhanh (001, 011): điện áp của mẫu đó không hợp lệ và được nội suy | Bất kỳ; **không tính PAT** |
| `ecg:inverted` (thêm 2026-12-23, `device-features-v6`) | QRS hướng xuống: phải kiểm lại vị trí dây tay trái và tay phải. Cờ không khẳng định dây bị đảo, vì Q hay S sâu tự nhiên cũng bật cờ này dù dây đúng (ghi rõ 2026-12-27). Quy tắc như P4 của [SAP bài 1](sap_paper1_v0.md): nhịp trung vị trong ±60 ms quanh QRS, so với mức nền trước nhịp; hướng theo sóng lớn hơn, hoặc theo sóng đến trước khi hai sóng cao gần bằng nhau (sửa 2026-12-27, `device-features-v8`) | Bất kỳ; **không tính PAT**, không tự đảo tín hiệu. HR, RMSSD và đặc trưng PPG vẫn tính |
| `ecg:orientation_unclear` (thêm 2026-12-23, `device-features-v6`) | Không xác định được hướng QRS: ít nhịp đủ để xét, hoặc hai sóng cao gần bằng nhau (sóng nhỏ trên 60 % sóng lớn) mà dưới 80 % số nhịp có cùng thứ tự. Trước `device-features-v8` (2026-12-27), mọi cửa sổ có hai sóng gần bằng nhau đều bị gắn cờ này. Ngưỡng ở khối `ecg_orientation` của config | Bất kỳ; **không tính PAT** |
| `pat:latency_setup_differs` (thêm 2026-12-23, `device-features-v6`) | Khác bộ đã đo độ trễ L (Packet Schema V0.2 mục 7). Xét cho cả bản ghi: bo, bản firmware, mô hình trục thời gian, chính giá trị L. Xét cho từng cửa sổ: trạng thái hai AFE có hiệu lực trong cửa sổ (chip đã cấu hình, đúng thanh ghi), nguồn mốc thời gian (đọc FIFO), và trục thời gian không phải lùi về một đường thẳng | Bất kỳ; **không tính PAT**, và L **không được trừ** trong cửa sổ đó. L sai mà vẫn trừ thì có thể kéo mẫu sau `t0` vào cửa sổ |
| `time:outside_checked_span` (thêm 2026-12-23, `device-features-v6`) | Cửa sổ chính không nằm trọn trong [602,04; 4 202,04) s của đồng hồ MCU, là đoạn đã kiểm độ lệch ECG–PPG | Bất kỳ; chỉ dùng cho endpoint phụ 15 của [SAP v1](sap_v1.md), không chặn gì |
| `recording:interrupted` (thêm 2026-12-23) | Bản ghi bị ngắt (logger dừng đột ngột, không có manifest): nhãn cuff được giữ, tín hiệu không dùng | Bất kỳ; không có đặc trưng nào, kèm `ppg:led_not_locked` vì không kiểm được mã LED |
| `afe:fifo_overflow` | Có packet ECG hay PPG mang STATUS bit 0 (mẫu cũ, mất mẫu) | Bất kỳ |
| `stream:gap` | Logger báo khoảng trống của kênh ECG hay PPG trong cửa sổ (`gaps`, `channel_holes` trong `decode.json`) | Bất kỳ |
| `ppg:led_not_locked` | Trạng thái MAX30101 trong cửa sổ không mang mã LED đã khóa (`ppg_led_lock`). Sửa 2026-11-15, gồm cả: mã khóa có hiệu lực sau đầu cửa sổ; không trạng thái nào của phiên thiết bị mang mã khóa (`ppg_led_lock_not_applied`, ví dụ MCU khởi động lại mà chưa gửi lại mã); trạng thái đang chạy lúc đầu cửa sổ hay bắt đầu trong cửa sổ có mã khác (`ppg_led_lock_mismatch`) hoặc không phải trạng thái chip đã cấu hình; bản ghi có `subject_id` mà metadata không có `ppg_led_lock`. Trạng thái chi tiết ở `led_lock_status` của `cuff_features.json` | Bất kỳ; ra khỏi phân tích chính ([SAP v1](sap_v1.md) mục 2) |

Chỉ số liên tục cho RQ3: tỷ lệ chạm trần theo màu, mức DC theo % thang đo.

## 4. Điều kiện tính được (không phải SQI)

Một lần đo vào phép so sánh chính khi thỏa đủ ba điều kiện:

- có nhãn cuff;
- có đủ đặc trưng PPG của bộ đã khóa (không có cờ `ppg:too_few_feet`,
  `ppg:insufficient_foot_intervals` và mọi đặc trưng PPG hữu hạn);
- tính được PAT (không có cờ `pat:*` làm PAT trống).

Các lần đo không tính được PAT nhưng có PPG vẫn vào phân tích phụ PPG-only trên toàn bộ lần đo
(protocol mục 10).

## 5. Tập loại của phân tích phụ lọc SQI

Đề xuất, chờ G2 xác nhận ngưỡng: loại một lần đo nếu nó có bất kỳ cờ nào sau đây.

- `motion`;
- `ppg:adc_saturation`, `ppg:alc_overflow`, `ppg:shape_inconsistent`, `ppg:led_not_locked` (từ
  2026-11-15 các lần đo này đã ra khỏi phân tích chính, SAP mục 2);
- `ecg:lead_off`, `afe:fifo_overflow`, `stream:gap`;
- `pat:unmatched_beats`.

Lần đo `not_evaluable` về cử động **không** bị loại. Phân tích phụ thứ hai loại thêm các lần đo
này (`5_sqi_filtered_motion_known` trong báo cáo RQ1). Không có bước "chọn tập loại tốt nhất".

Các cờ thêm ngày 2026-12-23 không vào tập loại (chốt cùng ngày). Cờ nào làm mất PAT hay độ rộng xung
thì lần đo đã ra khỏi phép so sánh chính theo mục 4, nên bộ lọc này không còn gặp nó.
`time:outside_checked_span` có endpoint riêng. `ecg:low_amplitude` (thêm 2026-12-27) cũng không vào tập
loại, vì cùng lý do: lần đo mang cờ này không có PAT.

## 6. Khóa ngưỡng trên bản ghi G2 của thành viên nhóm

**Nghĩa của cụm này (chốt 2026-12-23).** G2 có hai phần:

- *G2 trên bàn* (đo đồng bộ, không có người) đã đạt 2026-12-10.
- *Bản ghi G2 của thành viên nhóm* là đợt ghi thành viên nhóm đeo bộ thiết bị, sớm nhất Tuần 22
  (từ 15/02/2027), trước buổi pilot đầu tiên, chỉ sau khi có phê duyệt phù hợp. Chưa làm. Mọi tài
  liệu nói "khóa trên G2" hay "bản ghi G2" cho SQI, bộ lọc và K3–K5 đều chỉ đợt này.

Trong đợt đó:

1. Ghi lúc ngồi yên và lúc cử động theo hướng dẫn có nhãn độc lập.
2. Đặt ngưỡng cử động sao cho lúc ngồi yên gần như không bị gắn cờ.
3. Kiểm `shape_min_correlation` và `min_beats` trên đoạn ngồi yên.
4. Kiểm hướng ECG: một đoạn dán đúng (không được có cờ hướng) và một đoạn đổi chỗ dây LA với RA
   (phải có `ecg:inverted`). Trong số thành viên có người mang QRS dạng RS (hai sóng cao gần bằng nhau) thì
   kiểm cả người đó, và ghi `ecg_orientation_order_share` nhỏ nhất (thêm 2026-12-27).
5. Khóa ngưỡng của `ecg:low_amplitude` (thêm 2026-12-27). Cần: một đoạn dán đúng của mỗi người (không
   được có cờ; ghi số đo nhỏ nhất); ít nhất một đoạn tiếp xúc kém mà tín hiệu không kịch biên (phải có
   cờ; đoạn chỉ có `ecg:lead_off` không tính là đã kiểm ngưỡng này); một đoạn gồng tay để biết nhiễu cơ
   mạnh lọt qua tới mức nào. Chạy lại cả lượt ghi 2026-12-24.
6. Làm ba phép kiểm K3–K5 của [protocol](protocol_outline_v0.2.md) mục 5.4: ECG lúc thở chậm và lúc
   tính nhẩm; ECG lúc cuff bơm; dây có kéo bo cổ tay không. Ghi kết quả vào bảng 5.4.
7. Ghi các giá trị, ngày và commit vào file này trước buổi pilot đầu tiên.

Không dùng nhãn BP để chọn ngưỡng.

## 7. Báo cáo

- Theo người và theo nghiệm pháp: số lần đo, tỷ lệ có từng cờ, tỷ lệ không tính được PAT.
- Coverage của phân tích phụ lọc SQI trên toàn bộ lần đo, kèm phân bố |ΔBP| của lần đo bị loại
  so với lần đo được giữ (RQ v0.4 mục 6.D).

Báo cáo RQ1 có cả hai từ 2026-12-23: `counts.flags` đếm cờ trên mọi lần cuff có nhãn, kể cả của
người bị loại (trừ người pilot), vì tín hiệu kém chính là một lý do bị loại; `abs_delta_bp` cho tứ
phân vị của |ΔBP| ở nhóm bị bỏ và nhóm được giữ.

## 8. Code (cập nhật 2026-12-27)

- Đã có (2026-11-14): cờ mục 3.3 tính theo cửa sổ của từng `event_id` từ output của logger
  (`hardware_flags`, `led_lock_status` trong `software/device/features.py`) và gộp vào bảng mức
  lần đo (`cuff_row`); [pipeline thiết bị](device_session_pipeline.md) mục 3.
- Cờ cử động có từ 2026-12-23: ingest đọc sáu kênh IMU, `software/device/motion.py` chấm từng cửa
  sổ, bias ghi ở `gyro_bias` của `session_summary.json`.
- `ecg:low_amplitude` có từ 2026-12-27; ứng dụng buổi đo báo đỏ theo cùng phép đo và cùng ngưỡng trên
  10 s gần nhất ([đặc tả ứng dụng](session_app_spec_v0.md) mục 10.3 điểm 50).
- Mọi cờ của mục 3.2 và 3.3 có test SYNTHETIC (`tests/test_device_features.py`,
  `tests/test_device_motion.py`, `tests/test_device_ingest.py`, `tests/test_session_app_after.py`).
- Còn lại: kiểm mọi cờ trên bản ghi G2 của thành viên nhóm (mục 6).
