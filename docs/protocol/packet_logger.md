# Logger packet phía máy tính (Packet Schema V0.1/V0.2)

## Phạm vi và ranh giới

Logger đọc luồng byte theo [Packet Schema V0.1](../../configs/hardware/Packet_Schema_V0.1.md)
(mục 6), làm các kiểm tra ở mục 12 theo **từng phiên và từng kênh**, ghi raw bất
biến, rồi ghi session manifest có hash. Phiên bản logger: `packet-logger-v3`
(config `configs/hardware/packet_logger.json` cùng version).

- **Đã có (2026-10-21):** decoder, kiểm tra, runner `record`/`replay`, test với
  luồng SYNTHETIC `synthetic-packet-v3` ([mô phỏng](packet_simulation.md)).
- **Sửa sau khi thảo luận Tuần 5 (2026-10-22):** kiểm
  `T_ANCHOR_US` hai chiều, thêm dung sai tốc độ, thêm cột `chain_id`, cách ly
  packet `FS_NOMINAL_MHZ = 0`, thêm cận trên số mẫu mất, đổi cách đếm lỗi decode.
  Chi tiết ở các mục dưới và trong `reports/weekly/week_05/README.md`. Vẫn là
  `packet-logger-v0`, vì trước lần sửa này code chưa từng được commit; v0 được
  commit ở `250139d`.
- **`packet-logger-v1` (2026-10-23):** cùng một luồng byte có thể cho output khác
  v0, nên nâng version (config và manifest cùng ghi `packet-logger-v1`):
  - thêm `channel_missing` và `channels_missing` của phiên;
  - kiểm số thứ tự sự kiện so với `SEQ` (`events_lost_before_send`,
    `event_ordinal_inconsistent`), thêm `event_ordinal` vào sự kiện (R1);
  - packet `FS_NOMINAL_MHZ = 0` không còn làm mốc index;
  - dung sai ±3 % áp lên tốc độ mẫu, không phải lên chu kỳ (dung sai mặc định);
  - packet có bit 0 giữ mẫu nhưng anchor không được kiểm, không làm mốc
    (`accepted_anchor_unreliable`, bước 6);
  - `record` ghi bản sao config/metadata trước byte đầu tiên;
  - đọc thêm Packet Schema V0.2 (2026-10-24, mục "Packet Schema V0.2" dưới).

  Metadata phiên (`packet-session-metadata-v0`) không đổi tên version; nhận thêm khóa
  kênh của V0.2. Config đổi trường `packet_schema` thành `packet_schemas`. Phiên ghi bằng v0 vẫn đọc được manifest; replay bằng v1 so với
  manifest v0 có thể lệch hash và manifest ghi rõ `logger_version` của mỗi bên.
- **`packet-logger-v2` (2026-10-25):** output và config đổi so với
  v1, nên nâng version:
  - đọc mục 12–13 của Packet Schema V0.2 (`0xD2`, `0xD3`; trước đó đã thêm dưới tên
    v1 cùng ngày, cùng `0xB1` mục 11);
  - thêm `channel_holes` của phiên, `channel_silent`, `channel_timing_unknown`;
  - kiểm pha nhịp tim `0xD1` (`device_info_anchor_inconsistent`);
  - config có thêm hai khóa bắt buộc `channel_silence_tolerance_us` và
    `device_info_anchor_tolerance_us`, nên config v1 đã lưu bị từ chối vì khác
    `schema_version`, không phải vì thiếu khóa.

  Replay một phiên ghi bằng v1 thì dùng config v2; manifest ghi rõ `logger_version`
  của mỗi bên.
- **`packet-logger-v3` (chốt 2026-10-29):** metadata, manifest và
  `decode.json` đổi, nên nâng version (config chỉ đổi `schema_version`; config v2 bị
  từ chối vì khác version):
  - metadata phiên `packet-session-metadata-v1` (mục "Metadata phiên"): `subject_id`,
    `session_id` (buổi nghiên cứu), `ppg_led_lock`, `cuff_log`;
  - manifest gọi `SESSION_ID` của firmware là `device_session_id`
    (`device_session_ids`, `sessions[].device_session_id`); trước đó là `session_id`,
    `session_ids`, `sessions[].session_id`. Trường `SESSION_ID` trên wire giữ nguyên;
  - kiểm mã LED đã khóa so với `0xD2` (mục "Mã LED đã khóa");
  - dữ liệu người chỉ ghi vào `data/raw/<subject_id>/<session_id>/<recording>/`
    (mục "Nơi ghi").

  Replay một phiên ghi bằng v2 thì dùng config v3. Replay đọc được metadata v0 và
  manifest v2: nó chỉ dùng hash và `logger_version`, không dùng các khóa đã đổi tên.
  `decode.json` của v3 khác v2 (thêm `ppg_led_lock` ở mỗi phiên), nên so với manifest
  v2 sẽ lệch hash `decode.json` và `logger_version`.
- **Sửa ngày 2026-11-07 (vẫn là `packet-logger-v3`):** `decode.json`,
  `packets.csv`, `samples.csv` trùng từng byte với trước khi sửa. Đã kiểm trên 98
  luồng mô phỏng (cả luồng làm hỏng byte ngẫu nhiên) và một luồng 100 103 packet.
  `tests/test_packet_streaming.py` so 98 luồng đó với hash do code ở `a7e0ea1` sinh ra
  (`tests/fixtures/packet_outputs_a7e0ea1.json`), và so cách ghi theo dòng với cách
  tính cũ viết lại trong test. Vì vậy
  không nâng version: config, metadata và các khóa của manifest giữ nguyên. Thay đổi:
  - bộ nhớ (mục "Đầu ra" và "Giới hạn"): `record` không giữ packet nào trong lúc ghi,
    ghi `rx_chunks.csv` và `t_rx_packets.csv` dần theo dòng, cuối buổi giải mã
    `raw.bin` **một lần** từ đĩa; DATA giữ dạng byte, ba file output ghi theo dòng;
  - người vận hành thấy ngay kết quả từng lệnh, mã LED MAX30101 so với mã đã khóa, và
    mức DC của PPG nếu bật `--dc-every-s` (mục "Hiển thị khi đang ghi");
  - `MARK_EVENT` quá 1,0 s thì không gửi nữa (mục "Lệnh xuống thiết bị");
  - thư mục người hay buổi trong `data/raw/` là liên kết sang người hay buổi khác
    cũng bị từ chối (mục "Nơi ghi").
- **Đọc cổng serial trực tiếp** (2026-10-24, `pyserial==3.5` được duyệt):
  `record --port ... --duration-s ...` (mục Nguồn byte). **Chờ:** chạy 10 phút với
  firmware khung trên bo thật.
- Không phải phép đo đồng bộ phần cứng, không ước lượng fs thật/drift/jitter
  (việc đó thuộc [kế hoạch đo 10 phút](../../hardware/test_reports/sync_10min_test_plan.md)),
  không tính PAT. Kết quả SYNTHETIC chỉ kiểm chứng code.

| Thành phần | Vai trò |
| --- | --- |
| `software/data_io/packet_wire.py` | Layout byte, CRC-16/CCITT-FALSE, `encode_packet`, `StreamDecoder` (thuần, không I/O); DATA giải mã thành `DataWords` (byte int32, bằng tuple cùng giá trị) |
| `software/data_io/packet_receiver.py` | Kiểm tra mục 12, metadata phiên, xuất JSON/CSV dạng byte hoặc ghi theo dòng vào file do bên gọi mở (`write_outputs`) |
| `software/data_io/command_desk.py` | Gửi lệnh, gửi lại, nhật ký lệnh, dòng báo kết quả cho người vận hành |
| `software/data_io/live_monitor.py` | Dòng báo khi đang ghi: mã LED MAX30101 so với mã khóa, nhắc gửi mã khóa, mức DC của PPG |
| `scripts/packet_logger.py` | I/O: `record` từ nguồn byte, `replay` từ raw, provenance, manifest |
| `configs/hardware/packet_logger.json` | Dung sai và kích thước đọc; `status: NOT_HARDWARE_VALIDATED` |
| `tests/test_packet_logger.py`, `tests/fixtures/packet_v3_expected.json` | Test với đáp án độc lập |
| `tests/test_packet_study_metadata.py` | Metadata v1, nơi ghi, mã LED đã khóa, đọc output cũ |
| `tests/test_packet_streaming.py`, `tests/test_live_monitor.py`, `tests/test_command_desk.py` | Bộ nhớ và ghi theo dòng (so với cách tính cũ), dòng báo khi đang ghi, lệnh và hạn tuổi `MARK_EVENT` |

## Nguồn byte

`record(source, ...)` nhận bất kỳ object nào có `read(n) -> bytes`; `b""` nghĩa
là hết phiên. CLI có hai nguồn:

- `--source-file`: mở file (chế độ `rb`), coi như luồng đến từ thiết bị.
- `--port COM5 --duration-s 600 [--baud 115200]`: đọc cổng serial bằng `pyserial`
  qua `SerialSource`. `read` của serial trả `b""` khi hết timeout (0,1 s); ở đây đó
  chỉ là chưa có byte, nên logger đọc tiếp tới khi hết `--duration-s`. Ctrl+C trong
  lúc đọc kết thúc phiên bình thường: raw, decode và manifest vẫn được ghi. Manifest
  ghi `source = {kind: "serial", name, baudrate, duration_s, stopped_by, stop_file,
  pyserial}`.
- `--stop-file <đường dẫn>` (thêm 2026-11-27, [đặc tả ứng dụng buổi đo](session_app_spec_v0.md)
  mục 3.2, L1): chương trình khác (ứng dụng buổi đo) kết thúc lần ghi bằng cách tạo file này,
  vì trên Windows không gửi Ctrl+C cho tiến trình con một cách tin cậy được. File được kiểm
  trước mỗi lần đọc, có byte hay không; thấy file thì kết thúc như hết `--duration-s`, với
  `stopped_by = "stop_file"`. File phải chưa có lúc bắt đầu; chỉ dùng với `--port`.
- **Mất cổng giữa chừng** (rút cáp, bo tắt; thêm 2026-12-23): `SerialSource` coi đó là hết phiên, không
  để lỗi làm dừng chương trình. Mọi byte đã nhận được giữ, manifest và file giải mã vẫn được viết, với
  `stopped_by = "port_error"` và `source.port_error` là nội dung lỗi. Logger in cảnh báo và không tự mở
  lại cổng; muốn đo tiếp thì tạo bản ghi mới. Không mở được cổng lúc bắt đầu thì vẫn báo lỗi như trước.
- `--wait-port-s <giây>` (chốt 2026-12-05, cho khởi động nguội ở
  [phép thử đồng bộ](../../hardware/test_reports/sync_10min_test_plan.md) mục 11.9): chạy logger
  trước, rồi mới cắm bo. Logger nạp sẵn các module, rồi thử mở cổng mỗi 5 ms tới khi mở được hoặc
  hết số giây này (thì dừng với lỗi). Lý do: lần chạy logger bằng tay 1–2 s sau khi COM4 hiện ra
  đã mất 10–13 gói ở khoảng 0,7 s thời gian thiết bị. Manifest thêm `source.port_wait = {wait_s,
  attempts, waited_s, opened_utc, first_byte_after_open_s}`; không dùng cờ này thì `source` như
  cũ. Chỉ dùng với `--port`. Đã dùng cho các lượt khởi động nguội của phép đo đồng bộ
  ([báo cáo bring-up](../../hardware/test_reports/2026-11-20_v1_bringup.md) mục 12.10–12.16).
- `--compress-tables` (thêm 2026-11-27): `packets.csv`, `samples.csv`, `rx_chunks.csv`,
  `t_rx_packets.csv` lưu thành `<tên>.gz` (gzip mức 6, header không tên và thời điểm 0, nên cùng
  nội dung thì cùng byte). `outputs_sha256` của manifest vẫn là SHA-256 của **nội dung chưa nén**;
  `compressed_outputs` ghi tên nào nằm ở file nào (rỗng khi không nén). `raw.bin`, `decode.json`,
  manifest và các bản sao đầu vào không nén. Ingest (`session_ingest.verify_recording`,
  `load_recording`) đọc cả hai dạng và kiểm hash trên nội dung. Trên bản ghi thật 21 phút: 134,6 MB
  thành 33,7 MB ([quy ước dữ liệu](../data_convention.md) mục 3). Mặc định vẫn không nén; `replay`
  không nén.
- Từ 2026-11-27 (L2), `raw.bin` được flush sau mỗi chunk, nên chương trình khác đọc được
  `raw.bin` trong lúc nó đang lớn (test đọc song song khi logger đang giữ file `xb`). Byte và
  hash không đổi; `fsync` vẫn chỉ ở cuối. Chưa thử trên laptop đo.
  Cổng được mở với DTR và RTS ở mức không kích hoạt, vì USB Serial/JTAG của
  ESP32-S3 khởi động lại chip với một số chuyển trạng thái DTR/RTS (như esptool
  dùng); chưa kiểm trên bo thật. Cổng USB gốc bỏ qua baud. Ghi xuống cổng có
  timeout 0,5 s (`record --commands`, mục "Lệnh xuống thiết bị"). Decoder nhận byte
theo từng đoạn bất kỳ: test xác nhận kết quả giống hệt nhau với đoạn 1, 2, 41,
4096 byte hoặc cả luồng.

## Decoder (mục 6; mục 12 bước 1, 2, 5)

1. Dò `SYNC` `0xA5 0x5A`. Byte không thuộc packet hợp lệ nào được gom thành từng
   đoạn liền nhau, mỗi đoạn một issue `skipped_bytes`.
2. Kiểm theo thứ tự: `VERSION` thuộc `wire_versions` của config (`0x01`, `0x02`), rồi `1 ≤ SAMPLE_COUNT ≤ 32`, rồi đủ
   `42 + 4N` byte, rồi CRC16 trên byte 2 … 39 + 4N, rồi `CHANNEL_ID` ∈ {`0xE1`,
   `0xF1`–`0xF4`, `0xC1`}.
3. Lỗi (`unsupported_version`, `bad_sample_count`, `crc_mismatch`) thì bỏ **một**
   byte và dò `SYNC` tiếp, **không** nhảy theo độ dài khai báo. Riêng
   `unknown_channel` đã qua CRC nên độ dài đáng tin, và cả packet được bỏ.
4. Cuối luồng thiếu byte thì báo `truncated_packet`, không đệm. Một byte `0xA5`
   lẻ ở cuối luồng (nửa đầu của `SYNC`) cũng là `truncated_packet`.

**Cách đếm lỗi decode: mỗi packet hỏng là một lỗi** (mục 12 bước 1). Sau một
`crc_mismatch`, các ứng viên `SYNC` bắt đầu bên trong độ dài khai báo của packet
đó, nếu bị từ chối, không cộng vào `errors`, mà được đếm riêng trong
`decode.sync_candidates_rejected`. Tương tự, `truncated_packet` đầu tiên phủ hết
phần còn lại của luồng. Ứng viên nào qua CRC bên trong vùng đó vẫn được nhận
(hoặc báo `unknown_channel`), và sau nó thì đếm lại bình thường. Byte của mọi ứng
viên bị từ chối vẫn nằm trong `skipped_bytes`.

**Khác với thứ tự liệt kê ở mục 12:** `VERSION` được kiểm trước CRC, vì gặp
version lạ thì không biết layout nên không tính được CRC. CRC16 được đọc
little-endian theo ghi chú "little-endian" của mục 6 (D1).
`SAMPLE_COUNT = 0` bị coi là header vô lý (D7). Không loại trừ được trường hợp
gặp `SYNC` giả mà CRC vẫn trùng (khoảng 1/65 536 mỗi ứng viên).

## Kiểm tra theo phiên và kênh (mục 12)

Đổi `SESSION_ID` thì ghi `session_change`. Mỗi phiên được kiểm riêng, không bao
giờ nối sang phiên khác.

| Bước mục 12 | Cách làm | Issue |
| --- | --- | --- |
| 3. `SEQ` | Mở rộng uint32 qua mốc 2³² (giá trị gần nhất với `SEQ` lớn nhất đã nhận). Thiếu = mất. Lặp cùng nội dung = trùng (giữ bản đầu). Lặp khác nội dung = xung đột (cách ly **cả hai** bản). Nhỏ hơn giá trị lớn nhất đã nhận = đảo thứ tự (vẫn nhận, sắp lại offline) | `missing_packets` (một issue mỗi đoạn, kèm `count`), `duplicate`, `conflicting_duplicate`, `out_of_order` |
| 4. `FIRST_SAMPLE_INDEX` | Mở rộng uint32 rồi so với `index + N` của packet trước. Packet `FS_NOMINAL_MHZ = 0` có header không tin được: có `sample_index_ext` trong `packets.csv` nhưng không bao giờ làm mốc cho packet sau (cách ly ở bước 6). Nhảy tiến khi `SEQ` liên tục: có bit 0 hoặc 1 thì biết số mẫu mất, không có bit nào là không giải thích được. Index nhảy kèm bit 5: neo lại, không biết số mẫu mất, chuỗi mới (`chain_id` + 1). Index lùi: cách ly packet. Báo bất nhất khi số mẫu mất ít hơn số packet vắng, hoặc nhiều hơn 32 × số packet vắng (`SAMPLE_COUNT` ≤ 32) mà không có bit 0/1. Kênh nhiệt độ `0xB1` (V0.2 mục 11): chỉ số là nhịp 1 s, nên nhảy tiến không ít hơn số packet vắng là khoảng trống đã đếm, không cắt chuỗi | `sample_gap_status`, `sample_gap_unexplained`, `sample_gap_counted`, `sample_index_reanchored`, `sample_index_overlap`, `sample_index_inconsistent` |
| 5. `STATUS` | Đếm từng bit theo kênh (`status_bit_counts`) và ghi `status` của từng packet trong `packets.csv`. Bit dự trữ khác 0 thì báo: V0.1 bit 7–15; V0.2 bit 9–15, và bit 8 ở mọi kênh trừ ECG `0xE1`; ở `0xB1` mọi bit trừ bit 1 và 3 (bit dự trữ không được đếm tên) | `status_reserved_bits` |
| 6. `T_ANCHOR_US` | Theo từng chuỗi (`chain_id`). Packet có `FS_NOMINAL_MHZ = 0` bị cách ly trước và không cắt chuỗi. Packet có bit 0 (FIFO AFE tràn) giữ mẫu nhưng anchor không được kiểm và không làm mốc, vì FIFO đã đầy nên anchor đến muộn so với mẫu cuối (`disposition` = `accepted_anchor_unreliable`, đếm ở `packets_anchor_unreliable`; từ 2026-10-23, trước đó cả packet bị cách ly `timestamp_anomaly`). Mỗi packet so với packet được giữ gần nhất trước nó: phải tăng cùng chiều với chỉ số mẫu, và \|Δk\|·T/(1 + r) − F ≤ ΔA ≤ \|Δk\|·T/(1 − r) + F (ΔA tính theo chiều của Δk), với T = 10⁹/`FS_NOMINAL_MHZ` µs, Δk là số mẫu tính từ mốc, r = `anchor_rate_tolerance_ppm`·10⁻⁶ (ECG: `ecg_anchor_rate_tolerance_ppm`) là dung sai của **tốc độ** mẫu (chu kỳ thật nằm trong [T/(1 + r), T/(1 − r)]) và F = `anchor_tolerance_samples`·T + `anchor_tolerance_extra_us`. `deviation_us` vẫn báo ΔA − Δk·T. Sai thì cách ly packet, mốc giữ nguyên. Phép kiểm chạy **xuôi và ngược**, giữ chiều cách ly ít packet hơn (bằng nhau thì giữ chiều xuôi). Chuỗi mới sau neo lại hoặc khi đổi FS. ECG V0.2: kiểm riêng từng nguồn mốc (mục "Packet Schema V0.2") | `timestamp_anomaly` (`kind` = `not_increasing`/`mismatch`, `deviation_us`, `reference_seq`), `fs_changed`, `fs_invalid` |
| 7. Không nội suy | `gaps` liệt kê lỗ hổng chỉ số mẫu (`index_from`, `index_to`, `lost_samples`, lý do). `samples.csv` chỉ chứa mẫu của packet được nhận | — |
| 8. Không ghép ECG–PPG | Không ghép theo chỉ số mẫu, không dịch kênh, không dùng PAT. Offset kênh chỉ tính ở mô phỏng (mục dưới) | `channel_offset` (chỉ SYNTHETIC) |

Kiểm tra bổ sung: `channel_without_metadata`, `fs_metadata_mismatch`, và
`data_out_of_range` (ECG ngoài [0, 2²⁴), PPG ngoài [0, 2¹⁸), mục 8; dữ liệu vẫn
giữ). Kênh dữ liệu (ECG/PPG) khai báo trong `channels` của metadata mà cả phiên
không có packet nào giải mã được thì báo `channel_missing` và liệt kê trong
`channels_missing` của phiên; kênh chỉ có packet bị cách ly vẫn tính là có mặt.
Metadata vì vậy chỉ khai báo các kênh dự kiến chạy. Không có packet `0xC1` thì không
báo (buổi bring-up có thể không bấm t0). Luồng không giải mã được packet nào thì không
có phiên để báo. Packet sự kiện: xem R1.

**Kênh im lặng (từ 2026-10-25):** `channel_missing` không thấy một kênh dừng giữa phiên
(AFE bị reset, chẳng hạn), bắt đầu muộn hay ngắt một quãng. Chỉ thời điểm tin được mới
tính:

- anchor của packet dữ liệu được chấp nhận **và đã so khớp với một anchor khác cùng
  chuỗi** ở bước 6 (chuỗi, với ECG V0.2 là từng nguồn anchor trong chuỗi, còn từ hai
  anchor trở lên sau khi cách ly; không tính packet
  bit 0/7, packet bị cách ly, hay packet đứng một mình trong chuỗi, như packet duy nhất
  sau một lần neo lại, vì nó không được so với gì). Hai anchor cùng chuỗi lệch cùng một
  lượng thì vẫn qua: kiểm này không bắt được cả chuỗi bị dịch;
- nhịp tim `0xD1`, để khoảng phiên vẫn kéo dài khi kênh dữ liệu duy nhất dừng.
  Firmware gửi `0xD1` mỗi 10 s (V0.2 mục 6) với số thứ tự ở `FIRST_SAMPLE_INDEX`, nên
  pha `T_ANCHOR_US − số thứ tự × 10 s` như nhau. Chỉ tính các packet hợp lệ có pha nằm
  trong một cửa sổ `device_info_anchor_tolerance_us` (1 000 000 µs, tạm, chốt
  2026-10-26; bản 2026-10-25 là 50 000 µs, quá chặt vì task gửi `0xD1` có ưu tiên thấp
  nhất và có thể chạy trễ) cùng ít nhất một packet khác (nhóm đông nhất); packet lệch
  pha báo `device_info_anchor_inconsistent` và không tính (sửa 2026-10-25:
  trước đó một `0xD1` mang timestamp sai kéo dài được phiên). **Giới hạn đã biết:**
  hai `0xD1` sai cùng một độ lệch thắng một `0xD1` đúng (nhóm đông hơn), và cả nhóm
  lệch cùng lượng thì không thấy; chỉ xảy ra khi firmware tạo timestamp sai, nên không
  thêm logic.

Khoảng phiên chạy từ thời điểm tin được đầu tới cuối (cùng đồng hồ MCU). Mỗi kênh dữ
liệu (không tính `0xC1`, `0xD1`, `0xD2`, `0xD3`) mà các anchor tin được của nó, cùng hai
đầu khoảng phiên, để lại một quãng dài hơn `channel_silence_tolerance_us`
(3 000 000 µs, tạm: kênh chậm nhất là `0xB1` 1 Hz) thì ghi vào `channel_holes` của
phiên (`channel`, `kind` = `late_start`, `gap`, `ended_early`, hay `whole_span` khi kênh
có packet mà không có anchor tin được nào, `from_us`, `to_us`, `packets_inside`,
`dropped_before_seq`). `packets_inside` là số `SEQ` của kênh nằm trong quãng, giữa
`SEQ` nhận được đầu và cuối của kênh: packet nhận được và packet mất sau khi có `SEQ`,
ở cả hai đầu (sửa 2026-10-25: trước đó ở hai đầu chỉ đếm packet nhận được);
`dropped_before_seq` là có packet trong quãng hay packet đóng quãng mang bit 1 (packet
bị bỏ trước khi có `SEQ`). `packets_inside` = 0 và không có bit 1: kênh không gửi gì,
báo `channel_silent`.
Ngược lại kênh vẫn sống nhưng không biết lúc nào, có thể vẫn im phần lớn quãng: báo
`channel_timing_unknown` (sửa 2026-10-25: trước đó một packet không kiểm
anchor nằm trong quãng là đủ để bỏ qua cả quãng, dù quãng dài bao nhiêu). Luồng của
generator (metadata `simulation` khác null) không kiểm (`channel_holes` = null), vì
generator cố ý cho các kênh dài khác nhau.

**Dung sai mặc định (chưa kiểm chứng trên phần cứng):** 1 chu kỳ mẫu + 500 µs, cộng
phần do tốc độ mẫu thật lệch tới ±3 % so với danh định (`anchor_rate_tolerance_ppm` =
30 000). ECG có dung sai tốc độ riêng ±1 000 ppm (`ecg_anchor_rate_tolerance_ppm`),
và mốc `SAMP` của ECG V0.2 có phần cố định riêng 200 µs (`samp_anchor_tolerance_us`);
cả hai là giá trị tạm, chốt 2026-10-24 (Packet Schema V0.2 mục 7.5), chỉnh sau
bring-up. Kênh nhiệt độ `0xB1` không so từng cặp: pha `T_ANCHOR_US` − k · 1 s của
cả chuỗi phải nằm trong một cửa sổ 150 ms (`temp_anchor_tolerance_us`, V0.2 mục 11.2,
chốt 2026-10-25); ở 1 Hz, dung sai 1 chu kỳ + 500 µs nhận cả hai anchor cách nhau
1 ms, và so từng cặp để pha trôi dần.

- **Phần cố định:** theo mục 5.1–5.2, `0 ≤ δ < 10⁶/fs + d`, với d khoảng
  0,1–0,2 ms (I²C) hoặc 6 µs (SPI). Vì vậy hiệu δ giữa hai packet nằm trong
  (−T − d, T + d).
- **Phần tăng theo Δk:** tốc độ thực khác danh định. Mục 4 của schema cho clock
  ADC MAX30101 10,2–10,8 MHz và ghi rằng tốc độ PPG thực **chưa biết**. Giá trị
  ±3 % dựa trên **giả định** tốc độ mẫu tỉ lệ với clock ADC và giá trị danh định
  ứng với khoảng giữa dải (10,5 MHz ± 2,9 %); datasheet không nêu điều này.
- Sau một khoảng mất k packet, sai số do tốc độ tích lũy theo cả khoảng: với
  Δk = k · N mẫu, khoảng thời gian thật nằm trong [Δk·T/1,03; Δk·T/0,97]. Nếu
  không có phần này, mọi packet sau khoảng mất bị cách ly (review 2026-10-22: lệch
  3 % và mất 10 packet PPG là đủ). Trước 2026-10-23, logger áp ±3 % lên **chu kỳ**
  (3 % · Δk · T hai phía), tức tốc độ chậm đúng 3 % bị loại oan.
- Từ 2026-10-24, ECG dùng hệ số riêng ±1 000 ppm: tốc độ ECG theo FCLK 32,768 kHz
  (mục 4), nên ±3 % chỉ làm giảm độ nhạy. Hệ số này áp cho ECG của cả V0.1 lẫn V0.2
  (tốc độ là của chip, không phụ thuộc version); các luồng mô phỏng V0.1 cho cùng
  kết quả như trước.
- Hệ số này không phải ước lượng tốc độ thực ở mục 5.3. Thay bằng số đo bring-up
  khi có (D10).

### Quy tắc R1–R6 (ghi ngày 2026-10-21, đối chiếu với firmware ngày 2026-10-23)

R1–R4 và R6 khớp quy ước của firmware khung (D3–D7 ở cuối tài liệu) và đã
chạy đúng trên luồng giả lập theo firmware (mục "Đối chiếu với firmware khung").
R5 vẫn là giá trị tạm, chờ số đo bring-up trên PCB V1 (D8, D10).

- **R1, packet `0xC1`:** kiểm CRC/`SYNC`/`VERSION` và `SEQ` (bước 1–3, 5), **bỏ
  bước 6**; `FS_NOMINAL_MHZ`, `T_FIRST_US` được ghi lại nhưng không diễn giải.
  `SAMPLE_COUNT` phải bằng 1 (mục 10). Từ 2026-10-23 bước 4 áp cho thứ tự sự kiện:
  `FIRST_SAMPLE_INDEX` là số thứ tự sự kiện (`event_ordinal` trong `decode.json`).
  `SEQ` gán lúc gửi, nên giữa hai sự kiện nhận được, số thứ tự tăng bằng khoảng
  `SEQ` (sự kiện mất trên USB, đã có `missing_packets`) cộng số sự kiện bị bỏ trước
  khi có `SEQ`. Tăng nhiều hơn: `events_lost_before_send` kèm `lost`. Tăng ít
  hơn hoặc lùi: `event_ordinal_inconsistent`, rồi kiểm tiếp từ sự kiện đó (số mất
  cạnh một số thứ tự sai không tin được). Bit 1 mà không có khoảng đếm được (sự
  kiện đầu, hoặc firmware bỏ một cạnh t0 trước khi thành sự kiện):
  `events_lost_before_send` với `lost` = null. Không suy ra `SEQ` bắt đầu
  từ 0; mất sự kiện cuối phiên không phát hiện được. Trước 2026-10-23 logger bỏ cả
  bước 4, nên t0 (mốc bơm cuff) bị bỏ trong hàng đợi MCU không để lại issue nào.
- **R2:** bit 0/1/5 ở packet **trước hoặc sau** chỗ nhảy đều được chấp nhận làm
  lời giải thích.
- **R3:** bit 1 (tràn bộ đệm MCU) giải thích một bước nhảy index khi `SEQ` liên
  tục, với giả định `SEQ` được gán lúc gửi.
- **R4:** `VERSION` được kiểm trước CRC; CRC16 little-endian; `SAMPLE_COUNT = 0`
  là vô lý.
- **R5:** dung sai ở `configs/hardware/packet_logger.json`, kể cả dung sai tốc độ
  ±3 % (thêm 2026-10-22), dung sai tốc độ ECG ±1 000 ppm và dung sai mốc `SAMP`
  200 µs (thêm 2026-10-24).
- **R6 (2026-10-22):** chuỗi chỉ số/thời gian (`chain_id`) đánh số từ 0 trong
  từng phiên và kênh, tăng 1 khi index nhảy kèm bit 5 (neo lại, `sample_index_reanchored`)
  hoặc khi `FS_NOMINAL_MHZ` đổi. Theo R2 bit 5 có thể ở packet trước hoặc sau chỗ
  nhảy, nên bit 5 mà index vẫn liên tục **không** cắt chuỗi; nếu khi đó anchor cũng
  đổi thì bước 6 báo `timestamp_anomaly`. Đây là giới hạn đã biết: neo lại mà chỉ
  số tình cờ trùng giá trị kỳ vọng không được coi là chuỗi mới. Phiên mới luôn bắt
  đầu chuỗi 0 của phiên đó. Packet `FS_NOMINAL_MHZ = 0` bị cách ly (`fs_invalid`)
  và không cắt chuỗi.

## Packet Schema V0.2 (từ 2026-10-24)

Logger đọc cả V0.1 và V0.2 ([spec V0.2](../../configs/hardware/Packet_Schema_V0.2.md)).
Config `wire_versions` = `[1, 2]`, `packet_schemas` = `["packet-v0.1", "packet-v0.2"]`.

- **Bảng mã kênh theo version** (decoder, sau CRC): `0xA1`–`0xA6` (IMU) và `0xD1`
  (thông tin thiết bị) chỉ hợp lệ ở V0.2; ở V0.1 là `unknown_channel`. Bit `STATUS`
  dự trữ: 7–15 ở V0.1; 9–15 ở V0.2, cộng bit 8 ở mọi kênh trừ `0xE1`.
- **Một phiên trộn version:** `version_mixed_in_session`; mọi packet được giữ và kiểm
  riêng theo (phiên, version), nên `decode.json` có một mục phiên cho mỗi version
  (`packet_schema`), issue theo kênh mang trường `version`, và kênh khai báo mà
  version đó không có sẽ thành `channel_missing`.
- **IMU:** dữ liệu có dấu, nhận −32 768 … 32 767. Packet bit 7 (phần tồn đọng) giữ
  mẫu, không kiểm anchor, không làm mốc (`accepted_anchor_unreliable`), như bit 0.
- **Bit 5 ở V0.2:** chỉ xét bit của chính packet; packet bit 5 luôn bắt đầu chuỗi mới,
  kể cả khi chỉ số liên tục (`sample_index_reanchored`, `lost_samples` = null). Bit
  của packet `FS_NOMINAL_MHZ = 0` (bị cách ly) được áp cho packet tin cậy kế tiếp,
  nên ranh giới neo lại không mất. V0.1 giữ R2/R6.
- **Thông tin thiết bị `0xD1`:** kiểm payload (`device_info_invalid` kèm `problem`:
  `sample_count`, `layout`, `header`, `status`, `text`); số thứ tự so với `SEQ`
  (`device_info_lost_before_send`, `device_info_ordinal_inconsistent`, cùng khóa
  `ordinal`/`lost` như sự kiện); mỗi phiên có `device_info` (`valid_packets`, các
  định danh khác nhau theo thứ tự `SEQ`). Báo `device_info_changed`,
  `device_info_missing` (phiên V0.2 nguồn `DEVICE` không có `0xD1` hợp lệ) và
  `firmware_metadata_mismatch`. `0xD1` không vào `samples.csv` và không thuộc kiểm
  `channel_missing`.
- **Nhiệt độ trong chip `0xB1` (V0.2 mục 11, từ 2026-10-25):** chỉ hợp lệ ở V0.2. Trước
  bước 4, packet phải có `SAMPLE_COUNT = 1`, `FS_NOMINAL_MHZ = 1 000`,
  `T_FIRST_US = T_ANCHOR_US` và chỉ bit 1, 3; sai thì `temp_header_invalid` và cách ly
  (header không tin được: không làm mốc, bit `STATUS` của nó không áp cho packet sau).
  Dữ liệu có dấu, nhận −2 048 … 2 047 (1/16 °C). Chỉ số nhảy nhiều hơn số packet
  vắng là `sample_gap_counted` (khoảng trống biết độ dài, chuỗi giữ nguyên nên
  timing vẫn được kiểm qua khoảng trống); nhảy đúng bằng số packet vắng chỉ có
  `missing_packets`. Timing kiểm theo cửa sổ pha (`timestamp_anomaly` với `kind` =
  `phase`). Không tham gia `channel_offset` (anchor là thời điểm đọc ra). Chỉ khai báo
  `0xB1` trong metadata khi firmware có gửi.
- **Mốc `SAMP` của ECG (bit 8, spec mục 7; từ 2026-10-24):** packet ECG bit 8 có
  `T_ANCHOR_US` là cạnh `SAMP` của mẫu cuối; không có bit 8 là mốc đọc FIFO như V0.1.
  Trong mỗi chuỗi, bước 6 chạy **riêng** cho từng nguồn: packet bit 8 chỉ so với
  packet bit 8, với F = `samp_anchor_tolerance_us` (200 µs, không cộng chu kỳ mẫu)
  để lệch một mẫu (1,953 ms) bị bắt; packet mốc đọc FIFO so với nhau với F như cũ.
  Hai nguồn lệch nhau một khoảng chưa biết (thời gian mẫu nằm trong FIFO cộng độ trễ
  đọc), nên không bao giờ so chéo; đổi nguồn không cắt chuỗi. `timestamp_anomaly`
  của ECG V0.2 có thêm `anchor_source` (`samp` hoặc `fifo_read`).
  - Phép kiểm `SAMP` qua n mẫu là **yếu** khi (n + 1)·T/(1 + r) − F ≤ n·T/(1 − r) + F:
    anchor muộn một mẫu, ở tốc độ nhanh nhất trong dung sai và sai số anchor tới F,
    vẫn lọt (sớm một mẫu chỉ lọt khi muộn một mẫu đã lọt). Với giá trị mặc định là
    n ≥ 398 mẫu (khoảng 0,78 s; với packet 16 mẫu là từ 24 packet mất liền). Logger
    báo `anchor_check_weak` (`seq`, `reference_seq`, `steps`) thay vì coi là đã kiểm;
    chuỗi chỉ nhận được đúng một packet bit 8 (không có gì để so) cũng báo, với
    `reference_seq` và `steps` = null.
  - Tóm tắt kênh ECG V0.2 có `anchor_sources`: số packet theo bit 8 như firmware gửi
    (`samp`, `fifo_read`), tính trên **mọi** packet nhận được trừ bản trùng và packet
    xung đột (kể cả packet bị cách ly hoặc có bit 0/7), và `switch_seqs` (các `SEQ`
    mà bit 8 đổi so với packet nhận được trước đó). Nhờ vậy một lần rơi về mốc đọc
    FIFO luôn lộ ra; anchor dùng được hay không xem ở `packets_anchor_unreliable` và
    `disposition`. Bit 8 được đếm trong `status_bit_counts` với tên `anchor_samp`.
  - Theo spec mục 7.2, mốc `SAMP` chỉ trở lại sau khi khởi động lại ánh xạ bằng
    `SYNCH`, mà packet đầu tiên sau đó mang bit 5. Packet bit 8 đi ngay sau (`SEQ`
    liền, không mất gì ở giữa) một packet không có bit 8 mà không có bit 5 (của chính
    nó, hoặc chuyển từ các packet `FS_NOMINAL_MHZ = 0` ngay trước nó như ở bước 4) thì
    báo `samp_resumed_without_reanchor`. Có `SEQ` mất ở giữa thì không báo, vì packet
    bit 5 có thể nằm trong phần mất.
  - Luồng có packet bit 8 mà metadata `0xE1` thiếu `latency_samp_l_us` thì báo
    `samp_latency_metadata_missing` (spec mục 8): độ trễ của mốc `SAMP` khác của mốc
    đọc FIFO.
  - Lệch cố định một mẫu ngay từ packet bit 8 đầu tiên của chuỗi thì logger **không**
    bắt được (spec mục 7.2); chỉ phép đo kích thích bắt được.
  - Một lệch phát sinh giữa chuỗi bị bắt, nhưng theo quy ước số đông logger cách ly
    phía ngắn hơn, có thể là phía đúng (ca mô phỏng `samp_shift`).
- **Cấu hình AFE `0xD2` (spec mục 12, từ 2026-10-25):** không có mẫu, không cần khóa
  metadata, không thuộc `channel_missing`. Packet sai báo `afe_config_invalid` kèm
  `problem` (`header`, `status`, `sample_count`, `layout`, `afe`, `source_or_state`,
  `generation`, `registers`: đúng bộ và thứ tự thanh ghi của từng chip, giá trị 8 bit
  với MAX30101 và BMI270). Số thứ tự so với `SEQ` đếm packet mất
  (`afe_config_lost_before_send`); khác `0xD1`, bit 1 **không** tính vào đó vì ba AFE dùng
  chung kênh: bit 1 thuộc riêng AFE của packet (một `0xD2` hay bước chuyển trước đó của
  nó bị mất) và được báo `afe_config_transition_lost` kèm tên AFE. Mỗi phiên có
  `afe_config`: theo từng AFE, các trạng thái khác nhau (`first_seq`, `t_anchor_us`,
  nguồn, đang chạy hay không, thế hệ, thanh ghi dạng hex, số packet). Báo
  `afe_config_generation_backwards`, `afe_config_changed_in_generation`; với phiên
  `DEVICE`, theo từng AFE có kênh khai báo trong metadata: `afe_config_missing`,
  `afe_not_configured`, `afe_fake_source`.
- **Xác nhận lệnh `0xD3` (spec mục 13):** kiểm miền từng trường và quan hệ giữa kết
  quả và thế hệ (`command_ack_invalid`: chỉ `SET_PPG_LED` xong mới có thế hệ, `PING` và
  `MARK_EVENT` luôn 0); `SET_PPG_LED` xong mà phiên không có `0xD2` của MAX30101 cùng
  thế hệ báo `command_ack_without_config`; kết quả khác 0 báo `command_failed` kèm tên
  kết quả. Mỗi phiên có `commands`. Tên lệnh: `ping`, `set_ppg_led`, `mark_event` (từ
  2026-10-29).

## Lệnh xuống thiết bị (spec mục 13, từ 2026-10-25)

`record --port ... --duration-s ... --commands` tạo `command_inbox.jsonl` (rỗng) trong
thư mục output. Trong lúc ghi, người vận hành dùng:

Bản ghi có người nằm ở `data/raw/SUB###/S###/<recording>`; thay đường dẫn trong ví dụ cho đúng (`record --commands` in đường dẫn ra stderr lúc bắt đầu).

```powershell
.\.venv\Scripts\python.exe scripts/device_command.py --recording runs/packet_logger/<thư mục> ping
.\.venv\Scripts\python.exe scripts/device_command.py --recording runs/packet_logger/<thư mục> set-ppg-led --green 18 --red 36 --ir 36
.\.venv\Scripts\python.exe scripts/device_command.py --recording runs/packet_logger/<thư mục> mark --event cuff_end
.\.venv\Scripts\python.exe scripts/device_command.py --recording runs/packet_logger/<thư mục> mark --event operator
```

| Lệnh | Dòng hộp thư | Thiết bị |
| --- | --- | --- |
| `ping` | `{"cmd": "ping"}` | Chỉ xác nhận |
| `set-ppg-led` | `{"cmd": "set_ppg_led", "green": 18, "red": 36, "ir": 36}` | Đổi dòng LED PPG, `0xD2` thế hệ mới |
| `mark --event cuff_end` / `operator` | `{"cmd": "mark_event", "event": "cuff_end"}` / `"operator"` | `MARK_EVENT` (từ 2026-10-29): packet sự kiện `0xC1` mã 2 / mã 4 |

- **Mã dòng LED** theo bước 0,2 mA, xanh là mã **mỗi nhánh** (LED3 và LED4). Trần cho
  cả nghiên cứu là `0x7F` (127; chốt 2026-10-29, spec mục 13). Mã lớn hơn bị từ chối
  ngay ở `device_command.py` (không ghi gì vào hộp thư, thoát mã 1) và ở vòng ghi;
  firmware cũng từ chối (kết quả 8, `out_of_range`). Cờ
  `--allow-over-firmware-limit` cho mã lớn hơn đi qua PC (dòng hộp thư có thêm
  `"allow_over_firmware_limit": true`, nằm lại trong nhật ký). Cờ này chỉ dùng ở
  bring-up, không người, để kiểm firmware tự từ chối.
- **`mark`** cho mốc là **lúc thiết bị nhận lệnh** (`T_ANCHOR_US` của packet `0xC1`),
  không phải lúc gõ lệnh. Độ trễ PC → thiết bị (hộp thư đọc tối đa mỗi 0,1 s, USB,
  firmware) chưa đo: đủ cho mốc cỡ giây như lúc cuff xả xong, không dùng cho mốc cần
  chính xác tới ms; `t0` vẫn là nút SW1. Gửi lại cùng byte không tạo sự kiện thứ hai.
  `0xD3` kết quả 0 nghĩa là sự kiện đã vào hàng đợi của firmware; packet `0xC1` vẫn có
  thể mất (logger báo như mọi sự kiện mất). Sự kiện mã 2 và 4 nằm trong `events` của
  phiên trong `decode.json`.
- **Hạn tuổi của `mark` (chốt 2026-12-10):** một `mark` chỉ được gửi, kể cả gửi lại,
  khi chưa quá **1,0 s** kể từ lúc vòng ghi đọc khối hộp thư chứa nó (mọi dòng của
  một lần đọc cùng một mốc, nên dòng lỗi đứng trước không làm `mark` trẻ ra)
  (`MARK_EVENT_MAX_AGE_S` trong `command_desk.py`). Lý do: firmware đóng dấu thời gian
  lúc nhận lệnh, nên một mốc xếp hàng sau lệnh khác (ví dụ `set_ppg_led` chờ tới
  2,5 s) sẽ trễ vài giây mà trông vẫn hợp lệ.
  - Chưa gửi được trước hạn (lệnh khác còn đang chờ, hoặc chưa có packet nào nên chưa
    biết `SESSION_ID`): ghi `expired`, **không gửi**. Logger in
    `WARNING: ... NOT SENT`; người vận hành tự ghi giờ vào sổ.
  - Đã gửi mà chưa có `0xD3` thì gửi lại sau 0,5 s như mọi lệnh. Lần gửi lại nào rơi
    vào sau hạn thì không gửi: ghi `unknown` với `reason` `mark_event_age_limit` (mốc
    có thể thiếu). Gửi đúng ở 0; 0,5; 1,0 s vẫn trong hạn ("không quá 1,0 s"); khi đó
    ba lần gửi đã dùng hết và kết quả là `unknown` thường, không có lý do này.
    `0xD3` tới muộn vẫn khớp và ghi `late_ack`.
  - Tuổi được kiểm trên đồng hồ đọc **ngay trước khi ghi cổng**. Vì vậy các dòng nhật
    ký và dòng báo in ngay trước đó (cũng tốn thời gian) không đẩy được `mark` quá hạn
    (sửa 2026-11-07).
  - Tuổi tính từ lúc đọc hộp thư, nên chưa gồm khoảng chờ tối đa khoảng 0,1 s từ
    `device_command.py` tới lần đọc hộp thư, và chưa gồm USB và firmware. 1,0 s là
    giới hạn chờ gửi phía PC, không bảo đảm sai số đầu cuối của mốc nhỏ hơn 1 s.
  - Lệnh khác không có hạn tuổi.
- "queued" chỉ nghĩa là đã ghi vào hộp thư. Vòng ghi xem hộp thư sau mỗi lần đọc cổng
  (kể cả khi không có byte), lấy `SESSION_ID` đích từ packet gần nhất, gửi một lệnh mỗi
  lần, chờ `0xD3` 500 ms, gửi lại cùng byte tối đa 3 lần, rồi ghi kết quả "không biết".
  Riêng `set_ppg_led` chỉ ghi "không biết" khi đã 2,5 s từ lần gửi đầu, vì firmware có
  thể mất tới 2 s mới trả lời (chốt 2026-10-29). Hai lần gửi bất kỳ (lệnh mới hay gửi
  lại) cách nhau ít nhất 0,5 s.
- `0xD3` tới sau khi đã ghi "không biết" vẫn được khớp theo `CMD_SEQ` và ghi
  `late_ack` (kèm kết quả, thế hệ, `after_first_send_s`), một lần mỗi lệnh; dòng
  "không biết" giữ nguyên.
- `CMD_SEQ` không lặp trong một lần ghi: sau 65 536 lệnh, các lệnh sau bị từ chối. Dòng
  hộp thư dài quá 1 024 byte bị bỏ tới hết ký tự xuống dòng. `SESSION_ID` đổi (MCU khởi
  động lại) thì lệnh đang chờ bị hủy.
- Mọi bước ghi vào `commands_sent.jsonl` (`queued`, `rejected`, `sent`, `acked`,
  `unknown`, `late_ack`, `session_changed`, `inbox_truncated`, `not_sent`, từ
  2026-11-07 `expired`, `inbox_unreadable`, và từ 2026-12-23 `closed`), kèm thời điểm PC
  `pc_monotonic_s`. `closed` là dòng cuối của mọi bản ghi kết thúc bình thường: logger thôi
  đọc hộp thư, nên lệnh ghi vào sau đó không được gửi. Manifest chỉ lấy hash của phần hộp
  thư logger đã đọc, và ghi số byte của phần đó ở `commands.inbox_bytes`; một dòng ghi vào
  muộn không làm bản ghi bị báo sai hash (sửa 2026-12-24). Manifest cũ không có số byte thì
  hash là của cả file. Từ 2026-11-07:
  - các bước `sent`, `acked`, `late_ack`, `session_changed`, `unknown`, `not_sent`,
    `expired` có thêm trường `cmd` (tên lệnh);
  - một lần ghi cổng nhận ít byte hơn khung lệnh là lỗi (`error`: `short write: n of m
    bytes`);
  - hộp thư không đọc được nữa (bị xóa chẳng hạn) thì ghi `inbox_unreadable` và thôi
    đọc lệnh, còn việc ghi dữ liệu vẫn tiếp tục.
- **Kết quả hiện ngay (từ 2026-11-07):** mỗi kết quả cũng được in thành một dòng
  ra stderr của `record`, ví dụ `command line 3 (set_ppg_led): device answered ok,
  LED generation 2`. Các trường hợp `WARNING:`: kết quả khác `ok` (ví dụ `busy`,
  `out_of_range`); `unknown` (không biết lệnh đã tới chưa, chưa chắc là lỗi);
  `late_ack`; dòng hộp thư bị từ chối; `mark` không gửi; lệnh bị hủy vì
  `SESSION_ID` đổi; lỗi ghi cổng; hộp thư bị cắt. `queued` và lần gửi bình thường
  không in. `device_command.py` vẫn chỉ báo "queued". Thời điểm PC chỉ để tham khảo, không phải mốc sự kiện. Hai
  file có hash trong manifest (`commands`). `decode.json`, `packets.csv`, `samples.csv`
  chỉ phụ thuộc `raw.bin`, nên replay không cần nhật ký lệnh.

## Lệch kênh: chỉ có nghĩa trong mô phỏng

Trên thiết bị, ECG và PPG đi qua hai AFE có độ trễ hiệu dụng `L` khác nhau và
chưa đo. Logger không thể biết lệch kênh từ packet, nên với `DEVICE`, giá trị
`offset_vs_ecg_us` là `null` kèm lý do. Offset thật được đo bằng kích thích
chung theo kế hoạch đo 10 phút.

Với `SYNTHETIC`, generator khai báo `common_index_epoch: true` (mẫu 0 của mọi
kênh cùng thời điểm), trừ ca V0.2 `samp_remap`: index ECG bắt đầu lại từ 0 sau
`SYNCH` trong khi thời gian vẫn chạy, nên ca này khai `false` và không có offset
kênh. Logger ước lượng epoch của mỗi kênh là `T_ANCHOR_US` của
packet được nhận đầu tiên trừ `k_last·T`, rồi lấy hiệu so với ECG. Vượt
`channel_offset_tolerance_us` thì báo `channel_offset`. Giá trị dương nghĩa là
nhãn thời gian của kênh đó muộn hơn ECG, cùng quy ước với `offset_ppg_minus_ecg_us`
của v2, tức `L_PPG − L_ECG`. Offset này **không phải PAT**.

## Chạy

Từ Git root, PowerShell, môi trường đã cài theo repo:

```powershell
.\.venv\Scripts\python.exe scripts/simulate_packets.py --config configs/hardware/packet_simulation_v3.json --case crc --output runs/packet_simulation_v3/crc_01
.\.venv\Scripts\python.exe scripts/packet_logger.py record --source-file runs/packet_simulation_v3/crc_01/stream.bin --metadata runs/packet_simulation_v3/crc_01/session_metadata.json --output runs/packet_logger/crc_record_01
.\.venv\Scripts\python.exe scripts/packet_logger.py replay --raw runs/packet_logger/crc_record_01/raw.bin --metadata runs/packet_simulation_v3/crc_01/session_metadata.json --expect runs/packet_logger/crc_record_01/session_manifest.json --output runs/packet_logger/crc_replay_01
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests/test_packet_logger.py
```

Ghi trên người tham gia (mã ví dụ, cổng ví dụ):

```powershell
.\.venv\Scripts\python.exe scripts/packet_logger.py record --port COM5 --duration-s 3600 --commands --metadata <metadata v1 của SUB001, buổi S001> --subject-id SUB001 --session-id S001
```

Buổi đầu của một người, lúc chỉnh LED (protocol mục 6.1), thêm `--dc-every-s 2`:
cứ 2 s logger in mức DC trung bình 10 s gần nhất của từng màu (mục "Hiển thị khi
đang ghi").

Không truyền `--output` thì output là `runs/packet_logger/<UTC>_record` hoặc
`_replay`; với `--subject-id` dạng `SUB###` là `data/raw/<subject_id>/<session_id>/<UTC>`
(mục "Nơi ghi"). Với `--commands`, logger in thư mục bản ghi ra stderr lúc bắt đầu,
để dùng cho `device_command.py --recording`. Mọi dòng báo cho người vận hành (kết
quả lệnh, mã LED, mức DC) cũng ra stderr, mỗi dòng một việc; dòng cần xử lý bắt đầu
bằng `WARNING:`. Mọi thư mục output phải là thư mục
mới; mọi file được mở bằng exclusive create (`xb`). Exit 1 nghĩa là
input/config/metadata/nơi ghi sai, hoặc replay khác manifest. Exit 0 **không** có
nghĩa là luồng sạch: phải đọc `issue_counts`.

## Nơi ghi (chốt 2026-10-29)

| Dữ liệu | Nơi ghi |
| --- | --- |
| Người tham gia (`subject_id` = `SUB###`) | Chỉ `data/raw/<subject_id>/<session_id>/<recording>/`, một `raw.bin` mỗi lần ghi |
| Bring-up không người (`subject_id` null), SYNTHETIC (null hoặc `SYN_*`) | Ngoài `data/raw/`; mặc định `runs/packet_logger/` |
| Output của `replay` | Ngoài `data/raw/` (dữ liệu dẫn xuất); mặc định `runs/packet_logger/` |

- Với dữ liệu người, `record` cần `--subject-id` và `--session-id` **bằng** giá trị
  trong metadata. Nhờ vậy metadata cũ của người khác bị bắt trước khi đọc byte nào.
- `<recording>` là một tên thư mục, bắt đầu bằng chữ hoặc số; mặc định là giờ UTC.
- Đường dẫn sai, kể cả bất kỳ chỗ nào trong `runs/`, thì `record` từ chối trước khi
  tạo thư mục.
- `data/raw/` có thể là một liên kết (symlink, junction) tới ổ khác, ví dụ ổ mã hóa.
  Thư mục người hay buổi bên trong mà là liên kết ra ngoài `data/raw/` thì bị từ chối.
  Từ 2026-11-07, liên kết sang người khác hay buổi khác **bên trong** `data/raw/`
  (ví dụ `SUB001/S001` trỏ tới `SUB002/S001`) cũng bị từ chối: sau khi giải liên kết,
  đường dẫn vẫn phải đúng `<subject_id>/<session_id>/<recording>`.
  Bản ghi không có người bị từ chối nếu nằm trong `data/raw/` theo đường dẫn đã gõ
  hoặc sau khi giải liên kết.
- Bản ghi `DEVICE` mới cần metadata v1: bring-up phải ghi rõ `subject_id` null kèm
  lý do. Metadata v0 chỉ còn dùng cho SYNTHETIC (generator) và để replay bản cũ.
- Raw vẫn bất biến, không ghi đè. Một buổi có nhiều lần ghi (hiệu chuẩn, ghi đo, ghi
  lại sau sự cố) thì có nhiều `<recording>` trong cùng thư mục buổi.
- Output của `replay` trên dữ liệu người vẫn chứa tín hiệu của người đó (`samples.csv`).
  Khi người đó rút lui và chọn xóa, phải xóa cả các output này
  ([quy ước dữ liệu](../quy_uoc_du_lieu.md) mục 1).

## Metadata phiên (đầu vào, mục 11)

`--metadata` là JSON `packet-session-metadata-v1` (chốt 2026-10-29). Logger vẫn đọc
`packet-session-metadata-v0` (generator v3, bản ghi cũ), coi bốn trường nghiên cứu
dưới đây là null; `record` từ chối v0 khi `source_type` là `DEVICE`. Metadata gồm:

- bốn trường nghiên cứu (chỉ v1):
  - `subject_id`: mã giả danh `SUB` + 3 chữ số (`SUB001`), bắt buộc với dữ liệu người
    và chỉ đi với `DEVICE`. `SYN_*` (ví dụ `SYN_A`) là mã test, chỉ đi với `SYNTHETIC`.
    Null kèm lý do khi không có người (bring-up, SYNTHETIC);
  - `session_id`: mã **buổi nghiên cứu** `S` + 3 chữ số (`S001`); có khi và chỉ khi có
    `subject_id`. Đây không phải `SESSION_ID` của firmware: manifest gọi cái đó là
    `device_session_id`, và một buổi có thể có nhiều `device_session_id` (MCU khởi
    động lại);
  - `ppg_led_lock`: mã LED đã khóa cho người này (protocol mục 6.1), object
    `{"green", "red", "ir", "outside_dc_range"}`. Ba mã là số nguyên 0 … 127 (`0x7F`,
    trần của nghiên cứu), bước 0,2 mA, xanh là mã mỗi nhánh. `outside_dc_range` liệt
    kê các màu chưa vào khoảng DC sau 6 vòng chỉnh (protocol mục 6.1 bước 4), rỗng
    nếu không có. Cần một kênh PPG trong `channels`. Null kèm lý do ở bản ghi hiệu
    chuẩn của buổi đầu (chưa khóa) và ở bring-up. Kiểm ở mục "Mã LED đã khóa";
  - `cuff_log`: đường dẫn tương đối tới tệp nhật ký cuff của buổi (`event_id` ↔
    SBP/DBP ↔ nghiệm pháp), tính từ `data/raw/<subject_id>/<session_id>/`, ví dụ
    `cuff_log.csv`. Cần `session_id`. Định dạng tệp: đề xuất 2026-11-13, duyệt 2026-11-14, ở
    [quy ước dữ liệu](../data_convention.md) mục 4.4 (ingest đọc và hash tệp này,
    `scripts/device_session.py`); logger không đọc và không hash tệp này, vì nó được
    điền trong hoặc sau lúc ghi. Null kèm lý do khi chưa có tệp số (chỉ có phiếu giấy);
- `source_type` (`SYNTHETIC` hoặc `DEVICE`), `clock_id`, `firmware_version`,
  `firmware_commit`, `device_id`, `operator`, `electrode_type`,
  `electrode_placement`;
- `channels`, khóa dạng `"0xE1"`, mỗi kênh có `sensor`, `fs_nominal_mhz`,
  `latency_l_us`, `latency_source`, `unit_conversion`, `afe_config` (object
  thanh ghi AFE theo mục 11, ví dụ `ECG_RATE`, `LED_PW`). Riêng `0xE1` có thể
  thêm cặp `latency_samp_l_us`, `latency_samp_source` (V0.2 mục 8: độ trễ của mốc
  `SAMP`; `latency_l_us` là của mốc đọc FIFO): có cả hai hoặc không có cái nào,
  kênh khác không được có. Phiên có packet ECG bit 8 phải khai báo cặp này (null
  kèm lý do khi chưa đo), nếu không logger báo `samp_latency_metadata_missing`;
- `simulation` (chỉ cho SYNTHETIC, `null` với DEVICE);
- `null_reasons`.

Mọi trường `null` (trừ `simulation`) phải có lý do trong `null_reasons`, với
khóa là đường dẫn như `channels.0xE1.latency_l_us`. Lý do cho trường không null
bị từ chối. Generator v3 tự ghi `session_metadata.json`. Với thiết bị, người vận
hành điền tay trước phiên; không có giá trị thì để `null` kèm lý do, không đoán.

Với firmware khung (`firmware/README.md`), lấy các giá trị sau:

- `firmware_version`: **chỉ** phiên bản ứng dụng (`esp_app_desc_t.version`, ví dụ
  `v0.2.0-12-gabc1234`), không ghép ELF SHA-256 (Packet Schema V0.2 mục 6). Phiên bản
  này và ELF SHA-256 đã nằm trong packet `0xD1` của luồng raw (`decode.json` →
  `sessions[].device_info.identities[]`), nên không cần cáp thứ hai đọc log UART0: để
  `null` kèm lý do nếu chưa biết trước phiên, rồi so với `device_info` sau khi ghi.
  Ghi khác phiên bản ứng dụng trong `0xD1` thì logger báo
  `firmware_metadata_mismatch`. `firmware_commit`: commit đã build. `SESSION_ID` có
  trong mọi packet.
- `electrode_placement`: theo protocol v0.2 mục 5.2 (LA cẳng tay trái, RA cổ tay
  phải, RL cẳng tay trái; LA dời từ cổ tay, chốt 2026-12-10).
- Mỗi kênh trong luồng phải có mục trong `channels`, kể cả `0xC1`; thiếu thì logger
  báo `channel_without_metadata`.
- `afe_config` của PPG ghi cả ánh xạ khe → LED (schema mục 7, 11).

## Mã LED đã khóa (`ppg_led_lock`, chốt 2026-10-29)

Firmware khởi động với mã LED mặc định và không lưu mã qua lần khởi động (Packet
Schema V0.2 mục 13). Vì vậy PC gửi lại mã đã khóa ở đầu mỗi `SESSION_ID`. Khi
metadata có `ppg_led_lock`, logger so mã đó với `LED1_PA`–`LED4_PA` (`0x0C` đỏ, `0x0D`
IR, `0x0E` và `0x0F` xanh) trong các trạng thái MAX30101 của `0xD2` (nguồn chip, đang
chạy), theo từng `SESSION_ID`:

- Trạng thái đầu tiên mang đúng mã khóa (cả hai nhánh xanh) là lúc mã khóa có hiệu
  lực: `decode.json` → `sessions[].ppg_led_lock.applied` (`seq`, `t_anchor_us`,
  `generation`). Manifest chép lại trong `sessions[]`. Lượt đo chỉ bắt đầu sau mốc
  này (protocol mục 6.1).
- Các trạng thái trước mốc đó (mã mặc định lúc khởi động, lúc chỉnh) không bị báo.
- Sau mốc đó, một trạng thái có mã khác báo `ppg_led_lock_mismatch` (`seq`,
  `generation`, `led_codes`). Ví dụ: lần chỉnh lại ở buổi sau, là sai lệch protocol.
- Một `SESSION_ID` không có trạng thái nào mang mã khóa báo
  `ppg_led_lock_not_applied` (`after_session_change`, `last_led_codes`).
  `after_session_change` = true khi `SESSION_ID` đã đổi trong luồng: MCU khởi động
  lại giữa buổi và chưa ai gửi lại mã. Phiên V0.1 (không có `0xD2`) luôn báo issue này.
- Trong `record --commands`, mỗi khi gặp một `SESSION_ID` mới, logger in ra stderr
  một dòng nhắc kèm lệnh `device_command.py ... set-ppg-led` với đúng mã khóa. Logger
  không tự gửi lệnh.
- Từ 2026-11-07, việc so mã khóa với `0xD2` cũng chạy **ngay trong lúc ghi** (mục
  "Hiển thị khi đang ghi"). Logger báo khi mã khóa bắt đầu có hiệu lực ("Locked LED
  codes in effect: measurement may start"). Một trạng thái sau đó có mã khác thì in
  `WARNING: MAX30101 LED codes ... differ from the locked ...` ngay khi `0xD2` tới.
  Kết quả chính thức vẫn là `decode.json` sau buổi.

Không có `ppg_led_lock` thì `sessions[].ppg_led_lock` là null và không kiểm gì sau buổi;
trong lúc ghi logger vẫn in mã LED của mỗi trạng thái MAX30101 mới.

## Hiển thị khi đang ghi (đề xuất 2026-11-07, duyệt 2026-11-14)

`software/data_io/live_monitor.py` đọc các packet vừa giải mã và in từng dòng ra
stderr của `record`. Module này không đổi `raw.bin`, output decode hay file nào khác.
Đây chỉ là gợi ý cho người vận hành; bản ghi chính thức là `decode.json`.

- **Mã LED MAX30101** từ `0xD2` (nguồn chip, đang chạy). Mỗi trạng thái mới (thế hệ
  hoặc mã đổi) in một dòng. `0xD2` lặp lại mỗi 10 s nhưng chỉ in một lần. Khi
  metadata có `ppg_led_lock`, các dòng nói rõ mã đã là mã khóa hay chưa, và cảnh báo
  khi lệch sau mốc (mục "Mã LED đã khóa").
- **Mức DC của PPG** cho quy trình chỉnh LED ở protocol mục 6.1, bật bằng
  `--dc-every-s <giây>`; cửa sổ mặc định `--dc-window-s 10`. Mỗi dòng gồm:
  - với từng màu: trung bình của các mẫu trong cửa sổ, tính bằng % thang đo ADC
    (2¹⁸ mã), và giá trị lớn nhất. Cờ `LOW` (< 30) hay `HIGH` (> 70) xét trên giá trị
    đã làm tròn 0,1 % đúng như được in;
  - số mẫu chạm trần ADC. Trần lấy theo độ phân giải trong thanh ghi `0x0A`
    (`LED_PW`; dữ liệu căn trái nên 18 bit là `0x3FFFF`, 17 bit là `0x3FFFE`);
    chưa có `0xD2` thì dùng `0x3FFFE`;
  - số packet có STATUS bit 6 (ALC overflow).
- **Tên màu** lấy từ `0x11`/`0x12` (`MULTI_LED_CTRL`: 1 đỏ, 2 IR, 3 xanh). Chưa có
  `0xD2` thì in `slot1`…`slot4`. Cấu hình V1: khe 1 xanh, khe 2 đỏ, khe 3 IR.
- **Cửa sổ ghi lại từ đầu** khi:
  - MAX30101 có trạng thái mới (mỗi `set_ppg_led` xong), hoặc `0xD2` báo chip không
    chạy (nguồn giả hoặc chưa cấu hình; in `WARNING: MAX30101 not running ...`). Sau
    báo không chạy, PPG không được tính và không có dòng DC cho tới khi `0xD2` báo chip
    chạy lại;
  - một packet PPG có bit 5 (chip neo lại), kể cả packet có `FS_NOMINAL_MHZ = 0`;
  - chỉ số mẫu của kênh không nối tiếp (mất hoặc lặp packet);
  - `SESSION_ID` đổi. Khi đó tên màu và trần ADC của phiên cũ cũng bị bỏ, cho tới
    `0xD2` của phiên mới.

  Nhờ vậy trung bình chỉ gồm các mẫu liên tục của mã LED hiện hành. Khi cửa sổ chưa
  đủ, dòng ghi `only 4.2 of 10 s so far`: đợi đủ 10 s rồi mới đọc (protocol 6.1
  bước 2).
- Màu nào không có mẫu mới quá 1 s theo đồng hồ PC thì hiện
  `STALE (no sample for … s)`, không hiện mức cũ như số hiện tại.
- Số mẫu chạm trần in kèm tỷ lệ trong cửa sổ, ví dụ `red 13 (0.6 %)`.
- Cửa sổ tính theo số mẫu (`FS_NOMINAL_MHZ` × giây), không theo thời gian mẫu; nhịp in
  tính theo đồng hồ PC. Ở 2 s một dòng, buổi 120 phút có khoảng 3 600 dòng; chỉ bật
  `--dc-every-s` khi cần, ví dụ lúc chỉnh LED, hoặc đặt nhịp thưa hơn.

Mức DC này chỉ để chỉnh LED trong buổi; không dùng làm số liệu. Khoảng 30–70 % vẫn là
đề xuất kỹ thuật chưa có nguồn (protocol 6.1).
Một `SESSION_ID` quay lại sau một `SESSION_ID` khác được gộp làm một phiên, như mọi kiểm
khác của logger. Firmware lấy `SESSION_ID` ngẫu nhiên 32 bit mỗi lần khởi động
(`esp_random`), nên việc này gần như không xảy ra.

## Đầu ra

`record` ghi các file sau. Hai bản sao đầu vào được ghi **trước** byte đầu tiên,
nên phiên bị ngắt vẫn biết đã thu với config và metadata nào; manifest ghi **sau
cùng**. Thiếu manifest nghĩa là phiên chưa hoàn tất: giữ nguyên `raw.bin` dở để
kiểm tra, không xóa. Bản sao đầu vào chỉ giúp khi tiến trình bị ngắt, không bảo
đảm dữ liệu còn nguyên khi mất điện.

| File | Nội dung |
| --- | --- |
| `raw.bin` | Đúng từng byte đã nhận, kể cả byte lỗi; mở `xb`, `fsync` cuối phiên |
| `rx_chunks.csv` | Mỗi lần đọc: offset trong luồng, số byte, `t_rx_monotonic_ns` của PC |
| `t_rx_packets.csv` | `t_rx` của từng packet (theo lần đọc chứa byte cuối). Chỉ dùng chẩn đoán đường truyền, **không bao giờ** là thời gian mẫu |
| `decode.json` | Lỗi decode, `sync_candidates_rejected`, issue, `issue_counts`, tóm tắt từng phiên/kênh (kể cả số chuỗi `chains`), `gaps`, sự kiện, offset (chỉ SYNTHETIC), giới hạn |
| `packets.csv` | Mỗi packet đã giải mã theo thứ tự đến: trường header (kể cả `version`), `seq_ext`, `sample_index_ext`, `chain_id`, `disposition`. `chain_id` để trống với bản trùng, xung đột và packet `0xC1`/`0xD1` |
| `samples.csv` | Mẫu của packet được nhận: phiên, kênh, `chain_id`, `seq_ext`, `sample_index_ext`, giá trị, `version` (cột cuối, từ 2026-10-24). Sắp theo (phiên, version, kênh, `chain_id`, `sample_index_ext`); khóa này là duy nhất, kể cả khi một phiên trộn hai version, còn `sample_index_ext` có thể lặp giữa hai chuỗi khi neo lại lùi. Không có cột thời gian |
| `logger_config.json`, `session_metadata.json` | Bản sao đầu vào, ghi trước khi đọc nguồn |
| `session_manifest.json` | Trường mục 11 (`packet_schemas` của luồng, `session_metadata_version`, `subject_id`, `session_id` (buổi nghiên cứu), `ppg_led_lock`, `cuff_log`, `device_session_id`/`device_session_ids` (`SESSION_ID` của firmware), `sessions` với `device_session_id`, `packet_schema`, `device_info` và `ppg_led_lock` của từng phiên, `clock_id`, firmware, thiết bị, giờ PC lúc bắt đầu/kết thúc, metadata kênh, `null_reasons`); SHA-256 raw và mọi output; `issue_counts`; hash config/metadata; git commit/dirty, hash code (LF), Python; `source_type`. Với metadata v0, bốn trường nghiên cứu là null kèm lý do `not in packet-session-metadata-v0`. Manifest của logger v2 trở về trước dùng `session_id`/`session_ids`/`sessions[].session_id` cho `SESSION_ID` của firmware |

`decode.json`, `packets.csv`, `samples.csv` giữ tên trường wire `session_id` cho
`SESSION_ID` của firmware (chính là `device_session_id` của manifest), không phải buổi
nghiên cứu.

Trong `record`, decode chạy trực tiếp theo từng đoạn đọc, để phục vụ lệnh và các dòng
báo; không giữ lại packet nào. Từ 2026-11-07, `rx_chunks.csv` và `t_rx_packets.csv`
được ghi dần trong lúc ghi. Cuối buổi, `raw.bin` được đọc lại từ đĩa theo từng đoạn
`read_chunk_bytes` và decode **một lần**; các phép kiểm và ba file output dùng kết
quả này, ghi theo dòng. `record` dừng (không có manifest) nếu:

- SHA-256 hoặc số byte của `raw.bin` trên đĩa khác các byte đã nhận;
- ranh giới packet và nhật ký decoder (lỗi, đoạn bỏ qua, ứng viên SYNC bị loại) của
  lần decode lại khác lần decode trực tiếp.

Cả hai cùng được ghi là `live_equals_offline_decode`. Trước 2026-11-07, điều kiện này
được kiểm bằng cách so từng byte của output; nay output chỉ được tạo một lần.

Hết phần thu, logger in `Capture ended ...; decoding raw.bin from disk` và, khi
manifest đã ghi, `Recording complete: ...` (với buổi 120 phút cách nhau khoảng 40 s,
mục "Giới hạn"). Không đóng cửa sổ giữa hai dòng này. Mọi file của phần thu (`raw.bin`,
hai file thời gian nhận, nhật ký lệnh) được đóng dù có lỗi ở bước nào. Nếu phần cuối bị
ngắt hay lỗi, `raw.bin` vẫn nguyên và không có manifest. Khi đó chạy `replay` trên
`raw.bin` đó để có output decode, ghi vào chỗ khác `data/raw/`, và ghi lại sự cố.

`replay` ghi `decode.json`, `packets.csv`,
`samples.csv` và `replay_report.json`. Report có `session_metadata_version` và bốn
trường nghiên cứu của metadata (từ 2026-10-29), để biết output là tín hiệu của ai mà
không cần mở manifest gốc. Với `--expect`, hash raw, ba output decode và hash
config/metadata được so với manifest.

## Giới hạn

- Đã ghi dữ liệu `DEVICE` qua cổng serial từ 2026-11-20, trên bàn và thử trên thành viên nhóm
  ([báo cáo bring-up](../../hardware/test_reports/2026-11-20_v1_bringup.md)); chưa có buổi đo nào với
  người tham gia.
- Không phát hiện được packet mất trước `SEQ` đầu tiên hoặc sau `SEQ` cuối cùng
  đã nhận. D5 nay đã chốt `SEQ` bắt đầu từ 0 mỗi phiên, nên logger có thể báo mất
  đầu phiên khi `SEQ` nhận đầu tiên lớn hơn 0; code hiện chưa dùng điều này.
- Trên thiết bị, cổng USB native có chữ của ROM và bootloader trước packet đầu
  tiên. Decoder bỏ qua và báo một `skipped_bytes` ở offset 0; đây là bình thường,
  không phải lỗi đường truyền.
- Một raw có thể kéo qua nhiều lần MCU khởi động lại (reset, nạp lại firmware). Mỗi
  lần là một phiên mới (`session_change`, `SEQ`, chỉ số và đồng hồ từ 0), chữ ROM lại
  xuất hiện trước packet đầu của phiên, và reset có thể cắt cụt packet đang gửi:
  packet đó hỏng CRC (`crc_mismatch`) và bị bỏ cùng chữ ROM sau nó trong một
  `skipped_bytes`. Packet bị cắt là `SEQ` cuối của kênh trong phiên cũ nên không có
  khoảng trống nào chỉ ra nó. Manifest ghi `device_session_ids` và `sessions` theo từng
  `SESSION_ID` (`packet_schema`, `device_info`); firmware nạp lại giữa hai phiên hiện
  thành hai định danh ở hai phiên, không phải `device_info_changed`. Kiểm bằng
  `tests/test_packet_v02.py` (ba lần khởi động trong một raw, 2026-10-24).
- `T_ANCHOR_US` được kiểm xuôi và ngược, rồi giữ chiều cách ly ít packet hơn. Vì
  vậy một anchor sai ở đầu chuỗi, ở cuối chuỗi, hoặc ngay sau khoảng mất (khi dung
  sai đã nới theo Δk) chỉ làm mất packet đó. Hai trường hợp vẫn khó:
  - Một bước nhảy thời gian kéo dài làm **phía ngắn hơn** của chuỗi bị cách ly.
    Logger không biết phía nào đúng, nên đây là quy ước số đông. Issue
    `timestamp_anomaly` vẫn lộ rõ, và người xem phải kiểm tra raw.
  - Nếu cả anchor đầu lẫn anchor cuối của một chuỗi đều sai, hai chiều cách ly
    bằng nhau. Chiều xuôi được giữ, nên các packet **đúng** ở giữa bị cách ly
    (ECG 8 packet, đầu và cuối cùng +20 ms: cách ly SEQ 1–6).
- Dung sai tốc độ ±3 % (ECG ±1 000 ppm) là giả định chưa đo (xem dung sai mặc
  định). Một bước nhảy thời gian nhỏ hơn dung sai đã nới sau một khoảng mất dài
  không bị phát hiện; với mốc `SAMP`, trường hợp này được báo `anchor_check_weak`.
- Logger không kiểm được lệch cố định của ánh xạ xung `SAMP` ↔ mẫu, và không dùng
  `latency_samp_l_us` (không tính thời gian mẫu).
- **RAM (đo 2026-11-07, Windows, Python 3.11, đỉnh working set của
  `record --source-file`).** Luồng SYNTHETIC theo nhịp của V1: ECG 512 Hz, ba khe
  PPG 200 Hz, sáu kênh IMU 100 Hz, `0xD1`/`0xD2` mỗi 10 s; khoảng 114 packet/s.
  - Trong lúc ghi, bộ nhớ Python không tăng theo độ dài buổi: còn khoảng 2 MB sau 120
    phút dữ liệu sạch. Nhật ký lỗi của decoder vẫn tăng theo số lỗi, và `decode.json`
    vẫn được dựng trọn trong RAM (cỡ issue và tóm tắt, không có mẫu).
  - Cuối buổi, phần decode và output vẫn tăng theo số packet, khoảng 1,1 KB mỗi
    packet:

    | Buổi | Packet | Đỉnh RAM | Thời gian |
    | --- | --- | --- | --- |
    | 30 phút | 205 024 | 254 MB | 10 s |
    | 75 phút | 512 554 | 598 MB | 25 s |
    | 120 phút | 820 084 | 921–936 MB (hai lần đo) | 40–42 s |

    `replay` 120 phút: 938 MB. Trước khi sửa, luồng 100 103 packet cần 993 MB (ước
    khoảng 9 GB cho 120 phút); nay luồng đó cần 120 MB.
  - Đây là số đo trên luồng tổng hợp, chưa đo trên laptop dùng cho buổi đo hay với
    thiết bị thật. Nghiệm thu bằng lần chạy cả hệ 120 phút ở bring-up.
- **RAM trên laptop dùng cho buổi đo (đo 2026-11-13, đề xuất duyệt 2026-11-14).** Luồng vẫn là
  SYNTHETIC, nên số này chỉ nói về bộ nhớ của logger và máy, không nói về tín hiệu
  hay thiết bị thật.
  - Máy: Intel Core i7-13700HX (16 lõi, 24 luồng), RAM 16 106 MiB (16 886 MB), Windows
    11 Home 10.0.26300, Python 3.11.9 (bản gốc của venv, không qua file chạy
    `python.exe` của venv, vì file đó chỉ là lớp khởi chạy và chiếm khoảng 4 MB).
  - Luồng: V1, ECG 512 Hz (16 mẫu/packet), ba khe PPG 200 Hz (29 mẫu/packet), sáu
    kênh IMU 100 Hz (10 mẫu/packet), `0xB1` mỗi 1 s, `0xD1` mỗi 10 s, hai sự kiện
    `0xC1`; 819 288 packet (113,8 packet/s), 83,8 MB, 120 phút, 0 issue. Không có
    `0xD2`. Config gốc chỉ cho tối đa 10 000 packet mỗi kênh (khoảng 5 phút ECG), nên
    luồng này do một script tạm trong `tmp/` sinh theo từng kênh rồi trộn theo mốc
    thời gian; script đó không nằm trong repo.
  - Lệnh (mỗi lần, thư mục output mới; metadata từ `session_metadata()` của simulator):
    `python scripts/packet_logger.py record --source-file stream.bin --metadata
    session_metadata.json --output <thư mục mới>`; lần 3 thêm `--dc-every-s 2`.
  - Cách đo: một script tạm chạy logger như tiến trình con, lấy mẫu mỗi 0,5 s working
    set của tiến trình đó và RAM khả dụng của hệ thống (`GlobalMemoryStatusEx`,
    gồm cả vùng đệm đĩa thu hồi được, khớp `FreePhysicalMemory` lúc bắt đầu). Đỉnh
    working set lấy từ bộ đếm đỉnh của hệ điều hành, đọc ngay khi logger in
    `Capture ended` (đỉnh lúc ghi) và ở lần lấy mẫu cuối (đỉnh lúc giải mã). MB ở bảng
    là 10⁶ byte.

    | Lần | Điều kiện | Đỉnh lúc ghi | Đỉnh lúc giải mã | Thời gian giải mã | RAM trống tối thiểu của máy | % RAM còn trống (tối thiểu) |
    | --- | --- | --- | --- | --- | --- | --- |
    | 1 | Máy như đang dùng (trình soạn thảo, trình duyệt, máy ảo WSL đang mở) | 24 MB | 894 MB | 36 s | 847 MB | 5,0 % (lúc bắt đầu 12,2 %) |
    | 2 | Như lần 1, chạy lặp lại | 24 MB | 895 MB | 36 s | 1 193 MB | 7,1 % (lúc bắt đầu 14,5 %) |
    | 3 | Thêm `--dc-every-s 2` và một Edge (hồ sơ riêng, bốn tab trang tĩnh, khoảng 900 MB) | 24 MB | 895 MB | 40 s | 715 MB | 4,2 % (lúc bắt đầu 9,2 %) |

    Phần thu mất 4–5 s vì `--source-file` đọc file nhanh hết mức, không phát lại theo
    thời gian thực; cả `record` xong sau khoảng 39–46 s.
  - Kết quả: đỉnh 894–895 MB (khoảng 5,3 % RAM) khớp bảng 2026-11-07 (921–936 MB),
    nên luồng này không làm bộ nhớ của logger tăng thêm. RAM trống tối thiểu của máy
    đều **dưới 25 %**, kể cả ngay lúc bắt đầu (9–15 %), trước khi logger chạy. Phần lớn
    RAM đã bị các ứng dụng đang mở chiếm (khoảng 2,5 GB trình soạn thảo, 1,7 GB trình
    duyệt, 1,7 GB máy ảo WSL, hơn 1 GB dịch vụ hệ thống ở thời điểm đo). Số của máy
    đã đóng ứng dụng: mục dưới (2026-11-25).
  - Giới hạn của phép đo: luồng tổng hợp một phiên, không có lỗi; không có thiết bị,
    cổng serial, `--commands`, lệnh xuống hay `0xD2`. Chế độ `--source-file` không
    phát lại thời gian thực, nên phần ghi chỉ kéo dài vài giây và các dòng báo mức DC
    (`--dc-every-s`) gần như không xuất hiện; chưa đo lúc ghi 120 phút thật với trình
    xem chạy liên tục. Repo không có trình xem tín hiệu dạng cửa sổ, nên "trình xem"
    ở lần 3 chỉ là dòng báo của `live_monitor.py`. Đỉnh RAM chỉ lấy mẫu mỗi 0,5 s,
    còn đỉnh working set từ bộ đếm của hệ điều hành. Mỗi điều kiện đo 1–2 lần.
  - Đề xuất (duyệt 2026-11-14: làm bước 1; chưa sửa code, định dạng output không đổi). Đỉnh chỉ xuất hiện
    ở khâu giải mã cuối buổi (khoảng 36–40 s); lúc ghi, logger chỉ dùng khoảng
    24 MB. `raw.bin` đã nằm trên đĩa trước khi giải mã, nên thiếu RAM ở bước này không
    làm mất dữ liệu: chạy `replay` trên `raw.bin` sau khi đóng ứng dụng.
    1. Trước buổi đo, đóng trình duyệt và trình soạn thảo nặng, tắt máy ảo WSL
       (`wsl --shutdown`), và chỉ bấm dừng khi RAM khả dụng còn ít nhất 2 GB. Công:
       không có; mất vài phút ở danh sách việc trước buổi đo. Chưa đo tác dụng thật
       trên máy sạch. Đã đưa vào protocol v0.2 mục 5.1 (duyệt 2026-11-14); bước 2 chỉ làm
       nếu phép đo trên máy đã đóng ứng dụng vẫn cho RAM trống dưới 2 GB.
    2. Nếu bước 1 chưa đủ: giải mã theo khối ở khâu cuối buổi, ghi tạm theo từng kênh
       rồi gộp theo khóa sắp xếp hiện có của `samples.csv`, để đỉnh không còn tỷ lệ
       với số packet (hiện khoảng 1,1 KB mỗi packet). Ước 2–3 ngày làm và kiểm (so
       từng byte với output hiện tại; đã có các test tương đương trong
       `tests/test_packet_streaming.py`). Chỉ làm khi bước 1 không đủ, vì chưa có
       trường hợp thiếu RAM cụ thể.
- **RAM trên laptop buổi đo khi đã đóng ứng dụng (đo 2026-11-25).** Cùng máy, cùng luồng như lần
  2026-11-13 (819 288 packet, 120 phút, sinh lại bằng script tạm trong `tmp/`, không nằm trong
  repo), cùng cách đo (logger chạy như tiến trình con, lấy mẫu mỗi 0,5 s; Python 3.11.9 gốc, không
  qua lớp khởi chạy của venv). Trước khi đo: đóng trình duyệt, trình soạn thảo và các ứng dụng nặng,
  chạy `wsl --shutdown`; chỉ giữ ứng dụng điều khiển phiên làm việc. Logger báo 0 issue.

  | Lần | Đỉnh lúc ghi | Đỉnh lúc giải mã | Thời gian giải mã | RAM trống lúc bắt đầu | RAM trống tối thiểu |
  | --- | --- | --- | --- | --- | --- |
  | 1 | 24 MB | 895 MB | 34 s | 11 623 MB (68,8 %) | 10 459 MB (61,9 %) |
  | 2 | 24 MB | 895 MB | 34 s | 11 198 MB (66,3 %) | 10 338 MB (61,2 %) |

  - Đỉnh của logger không đổi so với lần 2026-11-13 (894–895 MB). RAM trống tối thiểu khoảng
    10,3 GB, gấp khoảng 5 lần mức 2 GB của bước 1. **Bước 1 đủ; không cần bước 2** (giải mã theo
    khối). Giới hạn như lần trước: luồng tổng hợp, không có thiết bị hay `--commands`.
- Chỉ dùng thư viện chuẩn; chưa có hiệu chỉnh `L`, fs thật hay drift.

## Quy ước packet của firmware (D1–D10)

Chốt ngày 2026-10-23 theo firmware khung
([firmware/README.md](../../firmware/README.md), mục "Quy ước packet của
firmware"). D8 và D10 là dung sai thời gian, chỉ chốt được bằng số đo khi bring-up trên
PCB V1.

- **D1.** Byte order của CRC16: little-endian như các trường khác (đang giả định)
  hay big-endian? → **Little-endian.**
- **D2.** Firmware có lúc nào gửi `VERSION` khác `0x01` trên cùng cổng không? Đổi
  layout thì có tăng `VERSION` (mục 2) không? → **Từ 2026-10-24 firmware gửi
  `VERSION = 0x02` (Packet Schema V0.2, `firmware/include/packet_wire.h`); firmware
  cũ gửi `0x01`. Logger đọc cả hai (`wire_versions` = `[1, 2]`). Đổi layout thì tăng
  `VERSION` cùng bản firmware mới, không trộn trong một phiên (trộn thì logger báo
  `version_mixed_in_session`).** (Sửa 2026-10-29: bản trước ghi "luôn `0x01`".)
- **D3.** Bit 0/5 bật ở packet nào so với khoảng mất (packet đọc lúc phát hiện
  tràn hay packet đã neo lại)? `SEQ` được gán trước hay sau bộ đệm MCU (bit 1)?
  → **Bit 0 bật ở packet đọc lúc phát hiện tràn; packet kế có index nhảy. `SEQ`
  gán lúc gửi, sau hàng đợi MCU: packet bị bỏ ở hàng đợi không có `SEQ`, packet
  kế bật bit 1 (đúng giả định của R3); nếu packet mang bit 0 hoặc 1 bị bỏ ở hàng
  đợi hoặc firmware gửi thất bại (driver USB không nhận trong 20 ms), các bit đó
  chuyển sang packet gửi được kế tiếp (bit 0 từ
  2026-10-23). Firmware sinh bit 5 khi neo lại (từ 2026-10-24: ECG khởi động lại,
  IMU và PPG đọc lại; xem `firmware/README.md`).**
- **D4.** Bit 4 bật từ khi nào và tắt khi nào (theo từng cấu hình sau bring-up)?
  Có bật cho `0xC1` không? → **Bật trên mọi packet ECG/PPG cho tới khi đo xong
  `L` của cấu hình; không bật cho `0xC1`.**
- **D5.** `SEQ` và `FIRST_SAMPLE_INDEX` có bắt đầu từ 0 ở mỗi phiên không? →
  **Có.**
- **D6.** Packet `0xC1`: gửi giá trị gì cho `FIRST_SAMPLE_INDEX`, `FS_NOMINAL_MHZ`,
  `T_FIRST_US`? `SEQ` của `0xC1` có đếm riêng không? (mục 15) → **Như quy tắc tạm
  R1: số thứ tự sự kiện, 0, `T_ANCHOR_US`; `SEQ` đếm riêng (schema mục 10).**
- **D7.** Có khi nào `SAMPLE_COUNT = 0` (đọc FIFO rỗng) không? Có gửi packet đó
  không? → **Không gửi.**
- **D8.** Sau bring-up: `d_ptr_us`/`d_word_us` đo được để chốt dung sai `T_ANCHOR_US`.
- **D9.** USB CDC: baud, kích thước buffer; có log text nào đi chung cổng packet
  không (mục 13)? → **Packet đi USB Serial/JTAG native, không có baud; bộ đệm TX
  8 192 byte, hàng đợi MCU 64 packet, timeout ghi 20 ms. Log chữ đi UART0;
  firmware không ghi chữ ra cổng packet, nhưng lúc khởi động có thể có chữ của
  ROM và bootloader trước packet đầu tiên.**
- **D10 (thêm 2026-10-22).** Tốc độ lấy mẫu thật của PPG (và ECG) lệch bao nhiêu so
  với `FS_NOMINAL_MHZ` trên board? Logger đang giả định ±3 %
  (`anchor_rate_tolerance_ppm` = 30 000), suy từ clock ADC MAX30101
  10,2–10,8 MHz ở mục 4. Phép đo 10 phút có cho số này không? → **ECG: tạm
  ±1 000 ppm (`ecg_anchor_rate_tolerance_ppm`, chốt 2026-10-24, Packet Schema V0.2
  mục 7.5), chỉnh sau bring-up. PPG vẫn chờ số đo.**

## Đối chiếu logger với spec và firmware

Đối chiếu ngày 2026-10-23 với firmware khung (`firmware/`):

- [x] `HEADER = struct.Struct("<2sBBIIIQQIHH")` và vị trí DATA/CRC khớp struct
      firmware: encoder C (`firmware/app/packet_v01.c`, từ 2026-10-24 là
      `firmware/app/packet_wire.c` gửi V0.2) ghi đúng thứ tự, độ rộng,
      little-endian, CRC trên byte 2 … 39 + 4N.
- [x] CRC: known answer `0x29B1` cho `"123456789"`; packet ví dụ 50 byte trong
      `tests/fixtures/packet_v3_expected.json` giống từng byte với known-answer của
      firmware lúc đó (`tests/test_firmware_packet_kat.py`; từ 2026-10-24 firmware
      tự kiểm bằng known-answer V0.2, packet V0.1 vẫn nằm trong fixture). Encoder C chạy thật trên máy
      tính trong `tests/test_firmware_c_encoder.py` (cần trình biên dịch C, xem
      `firmware/README.md`), cho cùng byte với `packet_wire.py` trên packet ngẫu
      nhiên. Firmware tự kiểm lại trên bo lúc khởi động (chạy trên bo từ 2026-11-20).
- [x] Mã kênh (mục 7) và tên bit STATUS (mục 9) trong `packet_wire.py` khớp
      `firmware/include/packet_v01.h` (nay là `packet_wire.h`, thêm mã kênh và bit
      `STATUS` của V0.2).
- [x] Quy tắc R1–R6: R1–R4 và R6 giữ nguyên; R5 giữ giá trị tạm tới khi có số đo
      bring-up.
- [x] Dung sai mặc định phù hợp cấu hình dự kiến (ECG 512 sps, N = 16): dung sai
      một packet bình thường khoảng 3,4 ms. Dung sai tốc độ ±3 % giữ tới khi có
      số đo (D10). Từ 2026-10-24 ECG dùng ±1 000 ppm: khoảng 2,48 ms với mốc đọc
      FIFO, 0,23 ms với mốc `SAMP`.
- [x] Trường metadata phiên đủ cho mục 11; cách điền cho firmware khung ở mục
      "Metadata phiên".
- [ ] Khi có bo và cách đọc cổng serial được duyệt: chạy 10 phút không tải,
      `SEQ` và `T_ANCHOR_US` tăng đơn điệu, lưu raw + manifest, ghi rõ là dữ liệu
      thiết bị, không đo trên người.

### Đối chiếu với firmware khung

[`tests/test_firmware_stream_compat.py`](../../tests/test_firmware_stream_compat.py)
dựng luồng byte theo đúng quy ước của firmware khung trong 10 phút (V0.2 từ
2026-10-24): chữ ROM ở đầu, ECG giả 1 953 µs × 16 mẫu, PPG giả ba khe 5 000 µs × 8
mẫu dùng chung mốc neo, IMU giả sáu trục 10 000 µs × 10 mẫu dùng chung mốc neo,
task đọc trễ ngẫu nhiên 20–400 µs, 7 sự kiện t0, packet thông tin thiết bị `0xD1`
mỗi 10 s, nhiệt độ giả `0xB1` mỗi 1 s (đọc ra 29–39 ms sau nhịp), một lần tràn hàng
đợi MCU kèm USB timeout của chính packet mang bit 1, một USB timeout ở PPG khe 2. Với
config mặc định, logger nhận 101 046 packet (gồm 60 packet `0xD1`, 36 000 packet IMU,
600 packet `0xB1` và 180 packet `0xD2`; trước khi có `0xD1` và IMU là 64 206), 1 027 792
mẫu, tất cả
đúng công thức `DATA` của firmware. Phần tồn đọng và FIFO IMU đầy được
kiểm riêng trong `tests/test_firmware_imu_plan.py`. Chỉ có các issue đã cài: `skipped_bytes` (chữ ROM ở offset 0) và 2
`missing_packets`, cùng hai khoảng trống: ECG mất 32 mẫu (bit 1 đã chuyển sang
packet kế), PPG khe 2 mất 8 mẫu. Không có `timestamp_anomaly`. Test thứ hai cho
thấy khi mất 48 mẫu ECG (hai lần tràn hàng đợi cộng một USB timeout), logger chỉ
giải thích được khoảng trống nhờ bit 1 được chuyển sang packet kế; không chuyển
thì báo `sample_index_inconsistent`. Tương tự với bit 0: một packet ECG báo tràn
FIFO AFE 40 mẫu rồi gửi thất bại chỉ được giải thích khi bit 0 được chuyển sang
packet kế. Hai test khác kiểm sự kiện t0: packet sự kiện bị bỏ ở hàng đợi MCU cho
`events_lost_before_send` với `lost` = 1; cạnh bị hàng đợi ISR bỏ cho issue
đó với `lost` = null ở sự kiện kế tiếp. Đây là luồng SYNTHETIC dựng bằng
`encode_packet` trong Python theo quy ước của firmware, không phải byte từ MCU.
