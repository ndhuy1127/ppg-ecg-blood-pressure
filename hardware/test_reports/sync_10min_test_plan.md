# Kế hoạch đo đồng bộ ECG–PPG 10 phút (thử trên bàn với PCB V1, không người)

> **G2 trên bàn đạt, chốt 2026-12-10** (theo kết quả 2026-12-08; mục tiêu cũ 13/12, lùi từ 06/12 ngày
> 2026-12-06). Cấu hình FIFO đạt theo cách đọc ở mục 11.2: chọn trục ECG 300 s (2026-12-07), năm lượt
> ngày 2 và A5 đạt (2026-12-08, khoảng biến thiên 163,5 µs), A6 đạt (2026-12-08, khoảng biến thiên
> 20,5 µs), A11 đạt (2026-12-08, chênh −67 µs). A1–A6, A9, A10, A11 cùng đạt, A8 "không đánh giá
> được" ([báo cáo bring-up](2026-11-20_v1_bringup.md) mục 12.12–12.19). Firmware nghiên cứu
> `d4da796`. Kết luận chỉ dùng cho ΔPAT giữa các phiên; PAT tuyệt đối vẫn chưa kiểm chứng.
>
> Sửa 2026-12-04: phép thử trước PPG ở mục 3 không đạt (bộ khử ánh sáng nền của MAX30101 trừ hết
> ánh sáng LED ngoài); phía PPG đo bằng mốc quang ghi ngoài theo mục 11.9 (duyệt 2026-12-04). Kích thích
> ECG đổi sang 1 MΩ / 1,33 kΩ (mục 11.9).
>
> **Chốt 2026-11-21: với breakout MAX30001 v2 `03/24` đang dùng, ECG không có mốc `SAMP`; áp
> dụng mục 11 (chế độ mốc đọc FIFO).** Mục 11 thay các chỗ dùng `SAMP` ở mục 2, 3, 9 và 10 cho
> cấu hình này; phần còn lại giữ nguyên.
>
> **Tiêu chí đạt/không đạt ở mục 9 đề xuất ngày 2026-11-11, duyệt ngày 2026-11-14**, viết trước khi
> có số đo nào. Bản trước ghi "chưa chốt, chỉ đặt sau khi có số đo đầu tiên"; đặt ngưỡng sau
> khi đã thấy số thì ngưỡng không còn kiểm được gì. Sau khi đo không đổi ngưỡng. Nếu buộc phải
> đổi thì ghi lý do, ngày, và báo kết quả theo cả ngưỡng cũ lẫn ngưỡng mới.

## 1. Mục tiêu

Trên thiết bị V1 (PCB V1-module) đã qua bring-up, đo trong 10 phút liên tục:

1. Tốc độ lấy mẫu **thực** của từng kênh so với tốc độ danh định.
2. Drift: tốc độ thực của mỗi kênh lệch bao nhiêu so với clock MCU, và hai kênh
   lệch nhau bao nhiêu theo thời gian.
3. Jitter của mốc đọc FIFO (`T_ANCHOR_US`).
4. Độ trễ hiệu dụng của từng kênh (gộp `d_pipe` và `δ` trong packet schema) và
   **lệch thời gian ECG–PPG** (offset) sau khi dựng lại thời điểm mẫu.
5. Tỷ lệ mất packet, mất mẫu bên trong AFE và lỗi CRC.

Kết quả dùng để hiệu chỉnh thời gian trước khi tính PAT. Phép đo này **không**
dùng PAT hay mốc sinh lý để suy ra lệch clock.

## 2. Điều kiện trước khi đo

- Bring-up đạt tới bước giao tiếp và thu được dữ liệu từ cả hai AFE
  ([v1_bringup_procedure.md](v1_bringup_procedure.md) mục 7–8).
- Firmware gửi packet có `FIRST_SAMPLE_INDEX`, `T_ANCHOR_US` và packet sự kiện
  `0xC1`. Phép đo `L_ECG,SAMP` cần firmware V0.2 có mốc `SAMP` (bit 8, Packet Schema
  V0.2 mục 7); lần đo với firmware V0.1 chỉ cho `L_ECG` của mốc đọc FIFO và ghi riêng.
- Cấu hình AFE (tốc độ, FMSTR, chế độ LED, lấy trung bình, bộ lọc) đã ghi vào
  metadata phiên. Mỗi cấu hình khác nhau là một lần đo riêng.
- **Độ rộng xung LED đã chốt** (thêm 2026-10-29) theo luật viết trước ở
  [interface_power_sampling_v0.md](../../configs/hardware/interface_power_sampling_v0.md)
  mục 6, từ số đo bring-up mục 8. Chưa chốt thì chưa đo: khoảng lệch giữa các khe PPG
  và `L_PPG` phụ thuộc độ rộng xung. `sync10` mặc định 411 µs; chọn 215 µs thì build
  với `-DBOARD_PPG_LED_PW_US=215` (mục 3). Kiểm `SPO2_CONFIG` trong `0xD2` của phiên
  khớp độ rộng xung đã chọn. **Đã chốt 411 µs ngày 2026-11-27** (bring-up mục 12.8), nên điều
  kiện này đã đủ.
- **Cực tính `SAMP` đã kiểm** ở bring-up mục 7 bước 4, cùng việc xung `SAMP` đầu tiên
  ứng với mẫu đầu tiên của FIFO (mục 3).
- **Không gắn điện cực lên người.** Mọi đo đạc dùng tín hiệu nhân tạo.

## 3. Bố trí kích thích chung

Cần một sự kiện vật lý mà **cả hai kênh cùng thấy**, với thời điểm do chính MCU
ghi lại:

- GPIO6 của ESP32-S3, đưa ra header J3 (GPIO6, GND) trên bo đế (chốt 2026-10-24,
  `custom_board_proposal.md` A.2), phát xung vuông, chu kỳ 1 s, độ rộng khoảng
  50 ms.
  MCU gửi packet sự kiện mã `3` với `T_ANCHOR_US` tại cạnh lên.
- **Firmware (chốt 2026-10-25; loạt đo đã dùng `esp32s3_devkitc_sync_fifo`, mục 11):** bản build
  `pio run -d firmware -e esp32s3_devkitc_sync10` (ba chip thật, capture `SAMP` có
  bit 8 nhờ `BOARD_SAMP_VERIFIED=1`, xung bật bằng `BOARD_STIM=1`). Chỉ nạp bản này sau
  khi bring-up mục 7 đã xác nhận cạnh `SAMP` đầu tiên ứng với mẫu đầu tiên của FIFO;
  chưa xác nhận thì packet ECG mang bit 8 sai mốc (sửa 2026-10-25: bản trước thiếu cờ
  này nên không có bit 8, không đo được `L_ECG,SAMP`). Cạnh lên đầu tiên 2 s sau khi khởi động; các cạnh sau
  cách nhau 1 000 000 µs cộng độ lệch đều trong [0; 1 953) µs (`stim_plan.c`,
  xorshift32), lịch tính theo thời điểm đích nên độ trễ callback không cộng dồn;
  độ rộng 50 000 µs. `T_ANCHOR_US` của packet mã 3 là `esp_timer` đọc **ngay sau**
  khi đặt GPIO6 lên mức cao (sai số cỡ µs, gồm cả độ trễ ghi GPIO). Seed của dãy độ
  lệch là `SESSION_ID`, có trong mọi packet: mỗi lần khởi động một dãy mới, tái lập
  được. Số thứ tự sự kiện đếm chung với sự kiện t0 (Packet Schema V0.1 mục 10).
- **Cờ build của `sync10` (chốt 2026-10-29):** env này đặt sẵn `BOARD_SAMP_VERIFIED=1`
  và `BOARD_STIM=1`, nên chỉ dùng sau khi bring-up mục 7 bước 4 đã kiểm cực tính
  `SAMP`, và phải truyền đúng cạnh đo được. Mặc định của firmware là cạnh xuống
  (`BOARD_SAMP_RISING_EDGE=0`). Sai cạnh thì mốc bit 8 lệch một khoảng cố định, cỡ độ
  rộng xung `SAMP` (khoảng 488 µs); logger không bắt được lệch cố định này, và
  `L_ECG,SAMP` đo ở đây chỉ đúng với cạnh đã dùng. Độ rộng xung LED truyền cùng lúc.
  Giá trị đo được truyền lúc build bằng biến môi trường, không sửa `platformio.ini`
  ([firmware/README.md](../../firmware/README.md) mục "Bản build"):

  ```powershell
  $env:PLATFORMIO_BUILD_FLAGS = "-DBOARD_SAMP_RISING_EDGE=1 -DBOARD_PPG_LED_PW_US=411"
  pio run -d firmware -e esp32s3_devkitc_sync10 -t upload --upload-port COM5
  Remove-Item Env:PLATFORMIO_BUILD_FLAGS
  ```

  (ví dụ: cạnh lên, 411 µs.) Ghi nguyên văn biến môi trường, commit và ELF SHA-256
  (packet `0xD1`) vào báo cáo; cực tính `SAMP` không có trong luồng packet.
- **Kênh ECG:** đưa xung qua mạch chia áp vào đầu vào điện cực của breakout
  MAX30001, để biên độ ở mức vài mV (đúng dải ECG). Mạch chia áp là mức bắt buộc tối
  thiểu (chốt 2026-10-29, [bring-up](v1_bringup_procedure.md) mục 7 bước 5). ECG/patient
  simulator có QRS, nếu lab có, dùng cho bước tùy chọn kiểm phát hiện R-peak (bring-up
  mục 7 bước 6); chỉ thay mạch chia áp trong phép đo này khi simulator có đầu vào
  trigger nhận xung GPIO6. Không nối GPIO trực tiếp vào đầu vào ECG.
  **Nút tham chiếu (chốt 2026-10-25): nút "cơ thể" nối chân sleeve của jack điện
  cực** (RL → R3 trên breakout, ≈ 10 kΩ theo kết luận tạm → VCM; không dùng đầu chuyển ECG, chốt
  2026-11-26), không phải GND của bo. Lý do: ở AVDD = 1,8 V đầu
  vào ECG chỉ làm việc trong VMID ± 550 mV, VMID = AVDD/2,15 ≈ 0,84 V, tức khoảng
  0,29–1,39 V (MAX30001 tr. 3, tr. 22); GND 0 V nằm ngoài dải này, còn VCM 0,65 V
  (tr. 8) nằm trong. Đấu nối: tip (RA) nối sleeve; GPIO6 → điện trở trên cỡ 10 MΩ →
  ring (LA) → điện trở dưới cỡ 3,3 kΩ → sleeve. Ước lượng (kiểm bằng
  oscilloscope trước khi chạy; mạch là GPIO6 → 10 MΩ → 3,3 kΩ → khoảng 10 kΩ tới VCM
  0,65 V; điện trở tip/ring trên breakout không có dòng chảy qua vì đầu vào ECG trở kháng cao,
  nên vi sai không đổi; tính lại 2026-11-26 khi bỏ đầu chuyển): khi GPIO6 ở 3,3 V, dòng khoảng
  (3,3 − 0,65) V / 10,01 MΩ ≈ 0,26 µA, cho vi sai khoảng +0,87 mV ở LA so với RA và đẩy mức
  chung lên khoảng 2,6 mV qua R3; khi GPIO6 ở 0 V, dòng khoảng −65 nA, vi sai khoảng
  −0,21 mV, mức chung lệch khoảng −0,7 mV. Biên độ xung vi sai vì vậy khoảng 1,08 mV, mọi mức vẫn trong dải trên. Ghi
  giá trị điện trở thực tế và số đo vào sơ đồ đấu nối.
- **Kênh PPG:** cùng xung đó điều khiển một LED ngoài (qua điện trở hạn dòng)
  đặt trên cửa sổ cảm biến MAX3010x, trong hộp tối. Ánh sáng tăng làm số đếm ADC
  tăng. Chọn dòng LED để không bão hòa ADC hay tràn khử ánh sáng môi trường
  (STATUS bit 6 phải bằng 0).
- **Chưa kiểm:** MAX3010x có khử ánh sáng môi trường (ambient light
  cancellation, ALC). LED ngoài sáng liên tục trong cả xung 50 ms có thể bị ALC
  coi là ánh sáng môi trường và trừ đi, khi đó số đếm ADC không tăng như giả định
  ở trên [chưa đối chiếu datasheet]. Bit 6 = 0 (`ALC_OVF` không bật) chỉ cho biết
  ALC chưa tràn, không chứng minh kích thích thấy được trong dữ liệu PPG. Phải
  thử trên bàn với PCB V1 (không người), sau bring-up mục 8, nhìn trực tiếp số đếm
  ADC tại cạnh xung, trước khi chạy đủ 10 phút (mục 8).
- **Phép thử trước 1 phút và phương án thay thế (đề xuất 2026-11-11, duyệt 2026-11-14).** Ghi 1
  phút có kích thích trong hộp tối. Kích thích PPG được coi là **thấy được** khi, ở cả ba
  khe, bước nhảy trung vị của số đếm ADC tại cạnh lên lớn hơn 10 lần độ lệch chuẩn của số đếm
  lúc không có xung, và STATUS bit 6 bằng 0 suốt 1 phút. Không đạt thì **không chạy** phép đo
  10 phút với LED ngoài sáng liên tục, và không đổi ngưỡng 10 lần để cho qua. Khi đó phải
  thiết kế và duyệt một phương án khác trước khi đo. Hai ứng viên, chưa thử:
  1. đo thẳng thời điểm xung LED của chính cảm biến bằng photodiode và oscilloscope, lấy cạnh
     GPIO6 làm mốc. Xung LED là lúc cảm biến lấy mẫu quang, nên cách này không phụ thuộc ALC;
     phải thêm cách xác định xung nào ứng với mẫu nào;
  2. chớp LED ngoài thật ngắn (ngắn hơn độ rộng xung của cảm biến) ở pha ngẫu nhiên, rồi xem
     chớp nào làm đổi số đếm: tập các pha có đáp ứng cho biết cửa sổ lấy mẫu nằm ở đâu so với
     clock MCU. Rủi ro: chớp có thể rơi đúng lúc ALC lấy mẫu ánh sáng nền;
  3. chắn và mở đường phản xạ của chính LED cảm biến bằng một màn chắn quang, đo thời điểm chắn
     bằng một photodiode tham chiếu (gợi ý khi thảo luận).

  Bước nhảy lớn hơn 10 lần nhiễu chỉ cho biết kích thích thấy được, không chứng minh thời điểm
  đo được là đúng.

  Nếu chưa có phương án nào đạt thì offset ECG–PPG **chưa đo được**, và không tính PAT từ thiết
  bị (mục 9).
- Ghi lại sơ đồ đấu nối thực tế, giá trị điện trở, khoảng cách LED–cảm biến.

Nếu chưa dựng được kích thích chung, vẫn đo được mục 1–3 và 5 (chỉ dùng chỉ số
mẫu và `T_ANCHOR_US`), nhưng **chưa** đo được offset ECG–PPG (mục 4).

Trên KiCad V1-module (pin map chuẩn của V1), INT2B của MAX30001 đã nối vào GPIO47
(`configs/hardware/custom_board_proposal.md` mục A.6, A.7). Firmware bật xung `SAMP`
luôn và dùng làm mốc thời gian ECG (chốt 2026-10-24; xung ở tốc độ dữ liệu ECG, lúc
mẫu vào FIFO chứ không phải lúc lấy mẫu analog; MAX30001 tr. 42, tr. 44;
`Packet_Schema_V0.1.md` mục 5.2), nên bản cuối cũng phải nối INT2B. Trong phép đo
này, ghi thêm thời điểm các cạnh xung.
Chúng cho tốc độ ECG thực độc lập với mốc đọc FIFO và kiểm tra chéo được kết quả
hồi quy ở mục 5.

Độ trễ ECG dự kiến để đối chiếu với `L_ECG` đo được: MAX30001 tr. 26, Bảng 4 chỉ
cho độ trễ bộ lọc số (ví dụ 512 sps: 19,836 ms không LPF, 31,555 ms có LPF). Ghi
chú ứng dụng của ADI cho MAX30003 đo thêm 1,003 ms trễ lấy mẫu ADC, tức 20,839 /
32,558 ms tính từ lúc lấy mẫu analog tới cạnh xuống của xung `SAMP` (ngay sau khi
mẫu vào FIFO), độ lệch chuẩn khoảng 3–4 µs (`Packet_Schema_V0.1.md` mục 5.2).
`L_ECG` tính theo `T_ANCHOR_US` còn cộng thêm thời gian mẫu nằm trong FIFO trước khi
được đọc. Kết quả đo lệch xa các giá trị này là dấu hiệu sai cấu hình hoặc sai cách
gán thời điểm.

Từ V0.2, packet ECG có bit 8 mang mốc `SAMP` (Packet Schema V0.2 mục 7). Với các packet này,
đại lượng đo là `L_ECG,SAMP`: độ trễ từ lúc lấy mẫu analog tới cạnh `SAMP` đã chốt,
**không** gồm thời gian mẫu nằm trong FIFO. Tính và báo riêng `L_ECG,SAMP` và `L_ECG`
của mốc đọc FIFO; khi phân tích không trừ cả hai. Nếu ánh xạ xung ↔ mẫu lệch cố định
một mẫu, `L_ECG,SAMP` đo được lệch 1,953 ms so với giá trị dự kiến: phép đo này là
kiểm tra độc lập cho ánh xạ đó.

## 4. Quy trình

1. Khởi động MCU, ghi metadata phiên. Laptop chạy pin.
2. Thu 1 phút để ổn định, bỏ khỏi phân tích (ghi lại, không xóa).
3. Thu 10 phút liên tục với kích thích khoảng 1 Hz: khoảng 600 sự kiện. Mỗi xung
   cách xung trước 1 s cộng một độ lệch ngẫu nhiên đều trong [0; 1 953) µs (seed là
   `SESSION_ID`, ghi lại vào metadata; thời điểm thật của từng xung đã có trong packet
   sự kiện), để pha của
   xung phủ đều một chu kỳ mẫu ECG; vì độ lệch cộng dồn, pha cũng phủ đều chu kỳ mẫu PPG
   (mục 5, "Độ phủ pha của kênh PPG"). Một chu kỳ cố định (ví dụ 1 000 049 µs) có thể
   khóa pha nếu tốc độ ECG thật lệch đúng khoảng −49 ppm. Khi phân tích, đo độ phủ pha
   so với cạnh `SAMP`; chỉ báo `L_ECG,SAMP` với độ phân giải dưới một mẫu khi độ phủ
   đạt, nếu không thì khởi động lại MCU (`SESSION_ID` mới là seed mới) và đo lại.
4. Lặp lại **5 lần** cho mỗi cấu hình, khởi động lại MCU giữa các lần, rồi **5 lần nữa vào một
   ngày khác**, bo tắt nguồn giữa hai ngày (sửa 2026-11-11, bản trước ghi 3 lần: tiêu chí A5 ở
   mục 9 so offset giữa các lần khởi động, và ΔPAT của nghiên cứu so các phiên khác ngày).
5. Lưu: file packet nhị phân thô, file `t_rx` của PC, metadata JSON, sơ đồ đấu nối,
   SHA-256 của từng file, commit firmware và commit script phân tích.
6. **Một lần chạy dài có kích thích** (thêm 2026-11-11) cho tiêu chí A6. Bản đầu là 120 phút,
   bằng buổi đo dài nhất; sửa 2026-12-06 thành khoảng 72 phút chạy pin (A6 ở mục 9). Lần chạy này tách khỏi phép thử nhiệt và lần chạy cả hệ 120 phút của bring-up, vì
   LED ngoài che cửa sổ cảm biến.

## 5. Phân tích

Ký hiệu cho mỗi kênh c: `k` là chỉ số mẫu tích lũy của mẫu cuối mỗi packet,
`A_us(k)` là `T_ANCHOR_US` tương ứng (µs); `fs_c` tính bằng Hz.

Mọi hồi quy và chỉ số dưới đây tính riêng cho từng phiên, từng chuỗi liên tục (ranh
giới bit 5) và, với ECG, từng nguồn mốc (bit 8 = 1: mốc `SAMP`; bit 8 = 0: mốc đọc
FIFO; Packet Schema V0.2 mục 7.5); bỏ anchor của packet bit 0/bit 7. Không gộp hai
nguồn mốc trong một hồi quy, và `L_ECG` luôn ghi kèm nguồn mốc.

**Ba khe PPG (chốt 2026-10-29).** Theo quy ước offset giữa các khe
([Packet_Schema_V0.1.md](../../configs/hardware/Packet_Schema_V0.1.md) mục 7): mốc
`t'` của khe j là mốc dựng theo V0.1 mục 5.3 cộng (j − 1) · Δ(PW), gốc là khe 1, Δ
suy từ `SPO2_CONFIG` trong `0xD2` của phiên.

- `L_PPG` đo trên trục thời gian **đã cộng** Δ: một giá trị `L_PPG` cho cấu hình, ước
  lượng từ cạnh kích thích thấy trên các khe sau khi cộng Δ.
- Phần dư theo từng khe (`L_PPG,j` riêng từng khe trừ `L_PPG`) chỉ để kiểm quy ước (ví
  dụ Δ sai hay một khe lệch), **không** trừ lần hai khi dựng thời gian mẫu.
- Ghi version của quy ước cùng kết quả; Δ danh định 1 107 µs (411 µs) hay 720 µs
  (215 µs), Δ dùng thật suy từ `0xD2`.

| Chỉ số | Cách tính |
| --- | --- |
| Tốc độ thực `fs_c` | Hồi quy tuyến tính `A_us(k) = a_us + b_us · k`, với `b_us = 10⁶ / fs_c` (µs/mẫu; ví dụ 200 Hz cho `b_us ≈ 5 000`). Suy ra `fs_c = 10⁶ / b_us`, báo cáo kèm khoảng tin cậy |
| Drift so với danh định | `(fs_c / fs_danh_định − 1) × 10⁶` ppm |
| Drift ECG so với PPG | Hiệu hai giá trị ppm; quy ra µs lệch tích lũy sau 10 phút |
| Jitter mốc đọc | Độ lệch chuẩn và phân vị 99 của phần dư hồi quy (µs) |
| Thời điểm mẫu tạm | `t'_us[i]` theo packet schema mục 5.3, dùng `fs_c` đã ước lượng nhưng **tạm đặt** `δ = 0`, `d_pipe = 0` |
| Độ trễ hiệu dụng `L_c` | Với mỗi sự kiện: thời điểm tâm xung của đáp ứng theo `t'` trừ tâm xung vào (`T_ANCHOR_US` của packet sự kiện cộng nửa độ rộng xung); lấy trung bình, báo kèm trung vị (sửa 2026-11-11, mục 9; bản trước dùng thời điểm cạnh và trung vị). `L_c` gộp `d_pipe` và giá trị trung bình của `δ`, chính là lượng cần trừ khỏi `t'` |
| Jitter theo sự kiện | Độ lệch chuẩn của hiệu trên qua 600 sự kiện |
| Offset ECG–PPG | `L_ECG − L_PPG` cho từng nguồn mốc ECG (`L_ECG,SAMP` và `L_ECG` của mốc đọc FIFO báo riêng), kèm khoảng tin cậy |
| Ổn định theo thời gian | Vẽ hiệu trên theo thời gian; độ dốc khác 0 là drift chưa hiệu chỉnh |
| Mất dữ liệu | Số `SEQ` thiếu / tổng; số mẫu mất từ `FIRST_SAMPLE_INDEX`; số lần STATUS bit 0, 1, 5; số lỗi CRC |

**Dấu của offset so với mô phỏng.** `L_c` là lượng thời điểm cạnh trên trục `t'`
của kênh c đi sau `T_ANCHOR_US` của sự kiện, nên cùng một cạnh vật lý có nhãn
thời gian trên kênh PPG trừ nhãn trên kênh ECG bằng `L_PPG − L_ECG`. Mô phỏng
`synthetic-packet-v2` báo `offset_ppg_minus_ecg_us` = anchor PPG − anchor ECG
(`software/data_io/packet_simulation.py`, `replay_packets`; anchor là
`timestamp_us` của packet hợp lệ đầu tiên quy về sequence start, hai kênh cùng
epoch giả lập), tức cùng ý nghĩa "nhãn PPG trừ nhãn ECG". Vì vậy
`offset_ppg_minus_ecg_us` tương ứng `L_PPG − L_ECG = −(L_ECG − L_PPG)`: đổi dấu
offset ở bảng trên trước khi so với mô phỏng. Dương nghĩa là kênh PPG gán nhãn
muộn hơn kênh ECG.

Cách phát hiện cạnh (ngưỡng, nội suy giữa hai mẫu) phải chốt **trước** khi xem
kết quả và giữ nguyên cho mọi lần đo. Độ phân giải thời gian bị giới hạn bởi
chu kỳ lấy mẫu; ghi rõ trong báo cáo.

**Quy tắc cạnh (chốt 2026-11-21, trước mọi lần đo; chế độ mốc FIFO).**
Cài ở `software/device/sync_analysis.py` (`sync-analysis-v2`, hằng `EDGE`), chạy bằng
`scripts/analyze_sync.py`. Thời điểm tính từ mốc sự kiện `T_e` (packet mã 3), trên trục `t'`
(mô hình thời gian của loạt đo, mục 9: đường thẳng hoặc đường gấp khúc 60 s mỗi chuỗi; cộng
j · Δ cho khe PPG, **không** trừ L; metadata phải để
`latency_l_us` rỗng, nếu không công cụ từ chối):

| Bước | Quy tắc |
| --- | --- |
| Nền | Trung bình của trung vị [`T_e` − 250 ms, `T_e` − 50 ms) và trung vị [`T_e` + 200 ms, `T_e` + 400 ms); hai phía để bù trôi nền ECG (không có lọc thông cao) |
| Nhiễu | Độ lệch chuẩn của đoạn trước |
| Đỉnh | Trung vị của khoảng phẳng, khóa theo kênh: ECG [`T_e` + 45, `T_e` + 75) ms, PPG [`T_e` + 10, `T_e` + 40) ms. Giả định L_ECG khoảng 33–37 ms (trễ bộ lọc 31,6 ms cộng trễ đọc), L_PPG khoảng 0–8 ms; lệch xa hơn thì cạnh rơi ngoài cửa sổ và sự kiện bị loại, không bị đo sai |
| Thấy được | Biên độ (đỉnh − nền) ≥ max(10 × nhiễu, 20 mã ADC); sàn 20 mã để tín hiệu phẳng (nhiễu 0) không qua |
| Ngưỡng | Nền + biên độ / 2 |
| Cạnh lên | Đúng một lần cắt lên, không lần cắt xuống nào, với mẫu sau trong [`T_e` − 20 ms, đầu khoảng phẳng); thời điểm nội suy tuyến tính giữa hai mẫu kề (mẫu trước có thể nằm trước cửa sổ) |
| Cạnh xuống | Đúng một lần cắt xuống, không lần cắt lên, trong [cuối khoảng phẳng, cuối khoảng phẳng + 60 ms); cùng cách nội suy |
| Kiểm | Độ rộng (xuống − lên) = 50 ± 10 ms; cả đoạn [`T_e` − 250, `T_e` + 400) ms cùng một chuỗi, chỉ số liên tục; không mẫu nào chạm biên mã (ECG ± 2¹⁷, PPG 0 hay 2¹⁸ − 1) |
| Kết quả | Tâm = (lên + xuống) / 2; L_c của sự kiện = tâm − (`T_e` + 25 ms). Sự kiện bị loại ghi lý do (`not_detected`, `rise_not_unique`, `fall_not_unique`, `bad_width`, `gap`, `clipped`) |

- L_PPG của sự kiện là trung bình ba khe, chỉ khi cả ba khe đạt; offset của sự kiện =
  L_ECG − L_PPG, chỉ khi ECG và cả ba khe đạt. Báo thêm phần dư từng khe và hiệu từng cặp khe
  (kèm CI): một khe hoán vị hay Δ sai lộ ở đây, không lộ ở trung bình.
- Bỏ các sự kiện trong phút đầu (mục 4 bước 2).
- **A4** dùng nửa độ rộng **lớn hơn** của hai CI 95 %: bootstrap theo sự kiện và bootstrap theo
  khối 60 s (sự kiện cùng khối không độc lập); B = 2 000, seed cố định. Thiếu CI theo khối (dưới
  hai khối) thì A4 "không đánh giá được".
- A1 cộng packet thiếu của **mọi** kênh trong phiên, kể cả packet sự kiện; A2 và A3 chấm từng
  chuỗi (chuỗi dưới hai mốc thì "không đánh giá được"). A5 cần 10 lượt khác nhau (theo SHA-256 của
  raw và `SESSION_ID`), 5 lượt mỗi ngày trong hai ngày UTC, mỗi lượt đạt A1, A4, A9. A6 và A11 chỉ
  được chấm khi A3 và A9 đạt; A6 dùng ba khối 20 phút cố định từ 600 s sau sự kiện mã 3 đầu tiên
  của phiên (sửa 2026-12-06; bản trước: sáu khối tính từ xung đầu tiên được phân tích).
- **A9**: pha của `T_e` trên lưới mẫu của từng kênh, `frac((T_e − a − j·Δ) / b)` với đường
  thẳng của chuỗi chứa sự kiện; báo thêm L trung bình theo từng ô pha.
- **A3** không đạt với đường thẳng: phân tích lại **cả loạt** bằng mô hình theo đoạn (mục 9,
  "Mô hình theo đoạn"). A3 không đạt với cả hai mô hình thì A4–A6 và A11 "không đánh giá được".
- **Offset theo từng phút** (từ sự kiện đầu tiên được phân tích) chỉ để báo cáo, không phải tiêu
  chí: với mốc FIFO, trễ đọc trôi chậm và đồng hồ lấy mẫu trôi cho cùng một dãy mốc; chỉ offset
  từ xung kích thích cho thấy khác biệt (mục 9).
- **Tâm xung vào** dùng độ rộng danh định 50 ms của firmware. Sai số độ rộng thật triệt tiêu
  trong offset (cùng sự kiện, cả hai kênh) nhưng làm lệch từng L; độ rộng thật đo bằng
  oscilloscope khi có.
- Điểm mù đã biết: lệch cố định từ đầu lượt (ví dụ một mẫu ECG) dời L_ECG và offset mà không
  tiêu chí nào trượt; vì vậy A8 "không đánh giá được" và PAT tuyệt đối không được kiểm (11.1).

**Độ phủ pha của kênh PPG (thêm 2026-11-11, sửa cùng ngày).** Lịch kích thích tính theo thời
điểm đích, nên độ lệch ngẫu nhiên **cộng dồn**: cạnh thứ n cách cạnh đầu n × 1 s cộng tổng n độ
lệch. Cả 1 s lẫn tổng các độ lệch đều không phải bội của 5 000 µs, và 1 s là bội đúng của cả
1 953,125 µs (512 chu kỳ) lẫn 5 000 µs (200 chu kỳ), nên pha của cạnh so với lưới mẫu là một bước
ngẫu nhiên trên vòng tròn, với bước trung bình khoảng 976 µs. Sau 600 cạnh, bước này đã quay
khoảng 117 vòng chu kỳ PPG, nên pha phủ đều cả chu kỳ 5 000 µs dù mỗi độ lệch chỉ dài tối đa
1 953 µs. Test `tests/test_firmware_stim_plan.py` kiểm điều này trên dãy thật của firmware, ở tốc
độ danh định và ở tốc độ lệch ± 3 %. Bản đầu của đoạn này cho rằng pha PPG chỉ phủ khoảng 39 % chu
kỳ và đề xuất đổi dải độ lệch thành [0; 125 000) µs; nhận định đó coi các độ lệch như không cộng
dồn, và đã bỏ. **Không cần sửa firmware.** Khi phân tích vẫn đo độ phủ pha cho **cả hai kênh**
(tiêu chí A9 ở mục 9), vì phép kiểm trên giả định tốc độ lấy mẫu không đổi trong lần đo.

## 6. Báo cáo

Lưu tại `hardware/test_reports/` dưới dạng báo cáo có ngày, kèm: cấu hình, sơ đồ
đấu nối, đường dẫn và SHA-256 của dữ liệu thô (dữ liệu thô lưu ngoài Git theo
chính sách dữ liệu), bảng chỉ số ở mục 5 cho từng lần đo, các bất thường và giới
hạn. Ghi riêng "giá trị thiết kế/datasheet" và "giá trị đo được".

## 7. Giới hạn

- Kích thích nhân tạo không có hình thái sinh lý; kết quả chỉ nói về thời gian
  của chuỗi đo, không nói về chất lượng tín hiệu trên người.
- Độ trễ của LED ngoài và mạch chia áp được coi là không đáng kể so với chu kỳ
  lấy mẫu; nếu nghi ngờ, kiểm tra bằng oscilloscope.
- Độ trễ hiệu dụng phụ thuộc cấu hình: đổi tốc độ, bộ lọc hay lấy trung bình
  thì phải đo lại.

## 8. Việc còn mở

1. Kích thích PPG bằng LED ngoài có bị ALC của MAX3010x trừ đi không, và cách
   hiểu STATUS bit 6 (`ALC_OVF`) trong phép đo này (mục 3). Kiểm trước, khi thử
   trên bàn với PCB V1 (không người) sau bring-up mục 8.
2. MAX30101 ở multi-LED ba khe: datasheet không có bảng tổ hợp tốc độ × độ rộng
   xung cho chế độ này (`custom_board_proposal.md` A.6 mục 3), và chip tự đổi tốc
   độ khi tổ hợp không được phép. Trước khi đo, đọc lại thanh ghi `SPO2_SR`; khi
   đo, so tốc độ thực từng khe với tốc độ cấu hình chia `SMP_AVE` (bắt đầu với
   `SMP_AVE = 1`). Chênh lệch nằm trong sai số dao động nội là bình thường; chênh
   theo bội số (ví dụ còn một nửa) nghĩa là chip đã đổi tốc độ.

## 9. Tiêu chí chấp nhận (đề xuất 2026-11-11, duyệt 2026-11-14; viết trước khi đo)

Áp cho cấu hình sẽ dùng trên người (512 sps, 200 sps ba khe, độ rộng xung đã chốt). Mọi ngưỡng
là đề xuất kỹ thuật, **chưa có nguồn**; căn cứ ghi ở cuối mục.

| # | Đại lượng | Đạt khi | Căn cứ của ngưỡng |
| --- | --- | --- | --- |
| A1 | Toàn vẹn dữ liệu trong một lần 10 phút | 0 mẫu mất trong AFE (STATUS bit 0), 0 lỗi CRC, 0 packet thiếu. Lần có mất dữ liệu thì không tính và đo lại; quá 1 trong 5 lần phải đo lại thì không đạt | Mất mẫu cắt chuỗi liên tục, làm hồi quy thời gian phải chia đoạn |
| A2 | Tốc độ thực | PPG: mỗi khe trong 200 sps ± 3 %. ECG: trong 512 sps ± 1 000 ppm | Dùng lại hai dung sai đã có: [interface_power_sampling_v0.md](../../configs/hardware/interface_power_sampling_v0.md) mục 6 ý (b) và Packet Schema V0.2 mục 7 (tạm) |
| A3 | Mô hình thời gian tuyến tính | Phần dư của hồi quy mốc theo chỉ số mẫu, lấy trung vị theo khối 10 s, không vượt ± 0,2 ms trong cả lần đo, cho từng kênh (ECG dùng mốc `SAMP`) | Một đường thẳng cho cả bản ghi chỉ dùng được khi tốc độ không trôi trong lúc ghi |
| A4 | Độ bất định của offset ECG–PPG trong một lần đo | Nửa độ rộng CI 95 % của `L_ECG,SAMP − L_PPG` ≤ 0,15 ms. Offset ước lượng bằng **trung bình** qua các sự kiện, gộp ba khe PPG sau khi cộng Δ; CI lấy bằng bootstrap theo sự kiện | Đủ nhỏ để A5 phân biệt được các lần khởi động; phép tính ở dưới |
| A5 | Offset lặp lại giữa các lần khởi động | Giá trị lớn nhất trừ nhỏ nhất của offset qua **10 lần** (5 lần ngày thứ nhất, 5 lần vào một ngày khác, bo tắt nguồn giữa hai ngày) ≤ 0,3 ms | Bảo vệ ΔPAT giữa các phiên khác ngày; phép tính ở dưới |
| A6 | Offset không trôi trong buổi đo dài | **Sửa 2026-12-06:** lượt khoảng 72 phút chạy pin; ba khối 20 phút cố định, nửa mở, từ phút 10 tới phút 70 tính từ sự kiện mã 3 đầu tiên (600–1800, 1800–3000, 3000–4200 s); offset của từng khối, lớn nhất trừ nhỏ nhất ≤ 0,4 ms. Lượt phải có sự kiện tới giây cuối của khối 3, nếu không thì "không đánh giá được". 10 phút làm ấm chỉ báo cáo (trung bình, chênh so với khối 1, số sự kiện mỗi khối, độ dốc theo phút kèm CI). Bản trước: lượt 120 phút, sáu khối. Lần 10 phút chỉ báo độ dốc kèm CI, không có ngưỡng | Buổi đo dài tới 120 phút; trôi cộng thẳng vào ΔPAT giữa các lần cuff. Trong 10 phút, nhiễu của phép đo lớn hơn mức trôi cần bắt. Lý do sửa: ECG trên bàn phải chạy pin (cắm sạc thì nhiễu 50 Hz, A9 trượt), pin chỉ đủ khoảng 70–80 phút. Phút 70–120 của buổi đo không được kiểm |
| A7 | Jitter theo sự kiện | **Chỉ báo cáo, không phải tiêu chí đạt/không đạt:** độ lệch chuẩn của (thời điểm đáp ứng − mốc sự kiện) từng kênh | Giá trị kỳ vọng do lượng tử một chu kỳ mẫu (chu kỳ / √12): 0,56 ms với ECG, 1,44 ms với một khe PPG. Lớn hơn hẳn thì tìm nguyên nhân |
| A8 | Độ trễ ECG so với thiết kế | \|`L_ECG,SAMP` − 32,558 ms\| ≤ 0,98 ms, với `L_ECG,SAMP` đo theo **tâm xung** (xem dưới) | Nửa chu kỳ mẫu ECG: lệch cố định một mẫu (1,953 ms) phải bị bắt. Giá trị 32,558 ms theo mục 3 |
| A9 | Độ phủ pha của kích thích | Chia chu kỳ mẫu của mỗi kênh thành 10 ô pha; mỗi ô có ít nhất 5 % số sự kiện (kỳ vọng 10 %) | Chỉ khi pha phủ đều thì ước lượng qua các sự kiện mới có độ phân giải dưới một mẫu |

Cách đọc (với cấu hình không có `SAMP`, dùng tiêu chí và cách đọc của mục 11):

- **Đạt** khi A1–A6, A8 và A9 cùng đạt. A9 không đạt ở kênh nào thì A4–A6 và A8 là "không đánh
  giá được", không tính là đạt; khởi động lại (`SESSION_ID` mới là dãy độ lệch mới) rồi đo lại.
- **A3 không đạt** với một đường thẳng: dùng hồi quy theo đoạn 60 s rồi xét lại A3–A6 với mô
  hình đó. Mô hình nào đạt thì đó là mô hình **bắt buộc** khi dựng thời gian cho dữ liệu buổi
  đo, kể cả buổi 120 phút (dù A6 chỉ kiểm tới phút 70, sửa 2026-12-06).

**Mô hình theo đoạn (chốt 2026-11-21, trước mọi lần đo).** Cài ở
`software/device/session_ingest.py` (`fit_timebase(..., model="segmented-60s")`,
`segment_knots`, `timebase_at`, `timebase_index_at`).

| Mục | Quy tắc |
|---|---|
| Dạng | Hàm tuyến tính từng đoạn **liên tục** theo chỉ số mẫu mở rộng `k`, mỗi chuỗi một hàm; bình phương tối thiểu trên cùng các mốc mà đường thẳng dùng. Không dùng các đường thẳng rời nhau: thời điểm mẫu sẽ nhảy ở ranh giới đoạn và một sự kiện gần ranh giới bị tính trên hai trục khác nhau. Chuỗi mới (reset, mất mẫu) vẫn là trục riêng |
| Nút | Gốc là `k` của mốc đầu tiên trong chuỗi; nút cách nhau round(60 s × tốc độ danh định) mẫu, cộng nút cuối ở `k` của mốc cuối. Đoạn cuối ngắn hơn nửa đoạn (30 s) gộp vào đoạn trước. Nút theo `k`, nên trễ đọc FIFO không dời được nút. Ngoài hai đầu, kéo dài đoạn đầu và đoạn cuối |
| Điều kiện | Mỗi đoạn có ít nhất 3 mốc và các mốc trải ít nhất nửa đoạn; độ dốc mọi đoạn dương. Vi phạm thì mô hình "không dùng được" cho chuỗi đó (cờ `segmented_fit_invalid`), A3 "không đánh giá được", trục thời gian quay về đường thẳng |
| A2 | Vẫn dùng đường thẳng của cả chuỗi (tốc độ trung bình) |
| A3 | Cùng thống kê (trung vị phần dư theo khối 10 s, ± 0,2 ms), phần dư lấy quanh hàm gấp khúc; báo kèm A3 của đường thẳng |
| A9 | Pha của `T_e` là phần lẻ của chỉ số mẫu tại `T_e` − j · Δ, lấy bằng hàm ngược của trục thời gian |
| A10 | Không đổi: A10 dùng hồi quy nhân quả 10 s riêng, không dùng trục thời gian chung, nên "xét lại A10" của mục 11.2 cho cùng kết quả |

Quy tắc chọn mô hình (một lần cho **cả loạt** kiểm định, không chọn từng lượt):

- Mọi lượt của loạt kiểm định (10 lượt A5, lượt dài cho A6, lượt A11) phân tích trước bằng
  đường thẳng. Chỉ khi có ít nhất một lượt có A3 **không đạt** (không tính "không đánh giá
  được") thì phân tích lại **mọi** lượt của loạt bằng `segmented-60s`, và mọi tiêu chí phải đạt
  với cùng mô hình đó. Không chọn mô hình theo A4–A6 hay A11. A5 từ chối 10 lượt không cùng một
  mô hình.
- **Đã cài 2026-11-27** cho cặp mô hình chốt 2026-11-26 (xem đoạn "Sửa đổi 2026-11-26" dưới):
  - `configs/data/device_session_v2.json` ghi `timebase_model = ecg-line-ppg-segmented-10s`, là
    config mặc định của `device_session.py`. Config v1 vẫn chạy và vẫn là đường thẳng.
  - `timebase.csv` có thêm các cột `model`, `segment_problem`, `knots_k`, `knot_t_us`.
  - Khóa RQ1 lấy config qua `device_session.CONFIG`, nên tự đổi sang v2.
  - `scripts/analyze_sync.py` mặc định dùng cặp này.

  Đoạn dưới giữ nguyên làm hồ sơ.
- Mô hình đạt trở thành mô hình bắt buộc của dữ liệu buổi đo. Tới khi đó `device_session.py`
  dựng thời gian bằng đường thẳng (`configs/data/device_session_v1.json` hiểu là đường thẳng).
  Nếu loạt kiểm định chọn mô hình theo đoạn: thêm `device_session_v2.json` ghi rõ mô hình (thiếu
  hoặc lạ thì từ chối), ghi nút và giá trị tại nút của từng chuỗi vào bảng trục thời gian, cập
  nhật khóa cấu hình ở `scripts/run_rq1_analysis.py` cùng lúc.
- **Giới hạn:** với mốc FIFO, trễ đọc trôi chậm và tốc độ lấy mẫu trôi cho cùng một dãy mốc
  (test SYNTHETIC có cặp như vậy). Hàm gấp khúc theo mốc nên mang theo cả trễ đọc trôi chậm vào
  thời điểm mẫu, còn đường thẳng lấy trung bình. Chỉ xung kích thích chung thấy được khác biệt:
  A6 (khối 20 phút) và offset theo từng phút (chỉ báo cáo). Hai sai số ngược chiều trong cùng một
  khối 20 phút có thể bù nhau trong A6. A3 chọn mô hình trên chính các mốc dùng để chấm nó; một
  mô hình linh hoạt hơn luôn có thêm cơ hội đạt, nên quy tắc trên chỉ cho chuyển khi đường thẳng
  trượt.
- A7 chỉ để báo cáo.
- **A4, A5, A6 hoặc A8 không đạt:** không tính PAT từ thiết bị cho tới khi tìm ra nguyên nhân,
  sửa, và đo lại đủ bộ. Không nới ngưỡng để cho qua.
- Độ trễ PPG `L_PPG` không có giá trị thiết kế để so (datasheet không cho), nên chỉ xét độ lặp
  lại qua A5.
- Kết quả đạt chỉ đúng cho cấu hình đã đo. Đổi tốc độ, bộ lọc, độ rộng xung, cực tính `SAMP`
  hay firmware phần thời gian thì đo lại.

**Sửa đổi 2026-11-26: trục thời gian PPG theo đoạn 10 s (chốt trước mọi lần đo xác nhận;
quy tắc chọn duyệt trước khi chạy phép đo dùng để chọn).** Quy tắc cũ ở trên
giữ nguyên để đối chiếu; với PPG, đoạn dưới đây thay nó.

- **Lý do.** Bring-up (báo cáo 2026-11-20 mục 12.4 và 12.7): tốc độ lấy mẫu của MAX30101 so với
  đồng hồ ESP32 lệch −336 đến −1 383 ppm tùy ngày, đi xuống khoảng 300 ppm trong vài phút đầu khi bo
  áp lên da, sau đó dao động khoảng ±100 ppm trong từng 10 s. Trên các mốc đọc FIFO của lượt 20 phút,
  đường thẳng và đoạn 60 s đều trượt A3 (31,3 ms và 959 µs), nên theo quy tắc cũ A4–A6 và A11 "không
  đánh giá được". Bản chẩn đoán trên bàn (`esp32s3_devkitc_all_real_fifo_ppg_edge`) neo gói PPG theo
  cạnh `PPG_RDY` của mẫu mới nhất (thời điểm ISR ghi trên đồng hồ ESP32): trễ đọc trung bình mỗi
  10 s nằm trong 441–451 µs suốt 20 phút, trong khi mốc theo cạnh vẫn dao động như trên. Trong lượt
  này phần dao động không do trễ đọc FIFO mà nằm ở nhịp ra mẫu của MAX30101 so với ESP32, nên làm
  trơn trên 60 s không bù được. Thời điểm cạnh ngắt chưa được đối chiếu với thời điểm lấy mẫu quang.
- **Quy tắc chọn (duyệt trước khi chạy lượt dùng để chọn):** chọn đoạn **dài nhất** trong 60, 10 và
  5 s mà sai số của trục thời gian so với thời điểm cạnh `PPG_RDY`, tính bằng trung vị phần dư lớn
  nhất theo khối 30 s (thang của cửa sổ phân tích chính), không quá 0,2 ms. ECG giữ đường thẳng.
- **Kết quả** (lượt `2026-11-26_ppg_edge_long20`, bo đặt hờ ở mặt lưng cổ tay, bỏ 90 s đầu gồm
  lúc đặt bo; 1 127 s): đoạn 60 s cho 806 µs (khối 10 s: 1 083 µs), **10 s cho 77 µs** (khối 10 s:
  234 µs), 5 s cho 22 µs. ECG với đường thẳng: 38 µs.
- **Chốt:** cặp mô hình **ECG đường thẳng, PPG `segmented-10s`** (hàm tuyến tính từng đoạn liên
  tục như mô hình 60 s ở trên, nút cách nhau round(10 s × 200) = 2 000 mẫu, cùng điều kiện hợp lệ:
  mỗi đoạn ít nhất 3 mốc trải ít nhất nửa đoạn, độ dốc dương; đoạn cuối ngắn hơn 5 s gộp vào đoạn
  trước). Ba khe PPG dùng chung một trục với khoảng cách khe như cũ. Cặp này cố định cho **cả loạt**
  kiểm định (10 lượt A5, lượt dài cho A6, lượt A11) và cho dữ liệu buổi đo; không đổi theo từng
  lượt.
- **A3 của PPG: sửa đổi riêng, ghi sau lượt chọn, áp cho các lượt từ nay.** Quy tắc duyệt trước
  lượt chỉ là thống kê *chọn mô hình* (khối 30 s); việc đổi *tiêu chí* A3 của PPG sang khối 30 s
  quyết định sau khi đã thấy lượt đó. Theo A3 gốc (khối 10 s) đoạn 10 s **không đạt** (234 µs); theo
  A3 sửa đổi (khối 30 s, ± 0,2 ms) đạt (77 µs). Lý do: cửa sổ phân tích chính 30 s. Cả hai là cực đại
  của trị tuyệt đối trung vị theo khối, không chặn sai số từng mốc hay từng cửa sổ cuff. Báo kèm khối
  10 s, đường thẳng và đoạn 60 s. Vì nút dày hơn khối, A3 gần như luôn đạt và chỉ bắt lỗi thô (mất
  mẫu, mốc nhảy); độ đúng của trục thời gian PPG do phép đo có kích thích kiểm (A4–A6 và A11, gồm
  khớp lại theo từng khối tải); offset theo từng phút chỉ báo cáo. ECG giữ A3 theo khối 10 s như cũ.
- **Cài đặt (2026-11-27):** mô hình `ecg-line-ppg-segmented-10s` trong
  `software/device/session_ingest.py`, test ở `tests/test_timebase_pair.py`.
  - A3 của PPG lấy khối 30 s; báo kèm khối 10 s, đường thẳng và đoạn 60 s.
  - ECG giữ đường thẳng và khối 10 s.
- **Khoảng trống mốc trong trục PPG 10 s (chốt 2026-11-27, sửa cùng ngày):**
  - **Vì sao cần:**
    - Mỗi bản ghi bắt đầu bằng vài gói tồn từ trước lúc logger mở cổng, rồi một khoảng trống mốc,
      rồi mới liên tục.
    - Khoảng trống này dài đúng bằng thời gian MCU chạy trước khi logger mở cổng. Trên bàn đã gặp
      1 976, 2 688, 3 016 và 89 832 mẫu (khoảng 10 s tới 7,5 phút).
    - Với quy tắc cũ, đoạn 10 s đầu thưa nên **cả chuỗi** rơi về đường thẳng. Lượt dùng để chọn mô
      hình bỏ 90 s đầu nên không gặp.
  - **Quy tắc:** chỉ áp cho `segmented-10s`. Mô hình 60 s và đường thẳng giữ nguyên.
    1. **Cắt:** khoảng trống giữa hai mốc liên tiếp dài hơn một đoạn danh định cộng hai gói
       (2 000 + 16 mẫu) chia mốc thành các phần.
       - Mỗi phần có nút riêng, tính từ mốc đầu của phần, và khớp riêng.
       - Hai phần liền nhau nối bằng đoạn thẳng qua khoảng trống, trong đó không có mẫu nào, nên
         trục vẫn là một hàm tăng.
       - Phần có dưới 3 mốc làm cả chuỗi không hợp lệ.
    2. **Gộp:** trong một phần, đoạn không đạt (dưới 3 mốc, hoặc trải chưa tới nửa đoạn) nhập vào
       đoạn kề.
       - Chỉ nhận cách gộp mà đoạn gộp có ít nhất 3 mốc, dài tối đa hai đoạn danh định (4 000 mẫu),
         và không có khoảng trống mốc nào dài hơn 2 016 mẫu. Khoảng trống tính tới mốc gần nhất bên
         ngoài đoạn, nên một khoảng trống bị nút cắt đôi vẫn là một khoảng trống.
       - Trong các cách gộp được nhận, lấy cách cho đoạn ngắn hơn; bằng nhau thì lấy phía phải.
       - Lặp lại tới khi mọi đoạn đạt. Không có cách gộp nào được nhận thì cả chuỗi về đường thẳng,
         gắn cờ, ghi "no admissible merge".
    3. **Một trục cho ba khe:** mốc của ba khe PPG trong cùng một chuỗi được gộp lại, mỗi lần đọc
       FIFO một mốc.
       - Lý do: đường truyền có thể bỏ gói của riêng một khe. Lượt 12.4 có 30 019, 29 995 và
         29 992 gói PPG trong cùng một chuỗi.
       - Chuỗi cùng số của các khe mà không chồng lên nhau về chỉ số mẫu thì không gộp, gắn cờ
         `ppg_axis_not_shared`.
       - `sync_analysis` khớp lại từng khối A11 theo cùng cách.
    4. **Điều kiện độ dốc dương** giữ nguyên, áp cho cả đoạn nối qua khoảng trống.
  - **Ghi lại:**
    - bảng trục thời gian có `merged_knots_k` và `split_gaps_k`;
    - cờ `segments_merged` và `timebase_split` chỉ để mô tả, không loại dữ liệu;
    - số đối chiếu "đoạn 60 s" là mô hình 60 s đúng như đã chốt (không gộp, không cắt). Khi mô
      hình đó không hợp lệ thì báo `None` kèm lý do (`segmented60_problem`).
  - Các giới hạn 2 016 và 4 000 mẫu đặt trước mọi lượt kiểm định, để chặn đoạn không có mốc. Đây
    không phải sai số đã đo.
  - **Kết quả trên bản ghi có sẵn,** chỉ để kiểm code, không phải lượt kiểm định:

    | Bản ghi | Mốc | Xử lý | A3 khối 30 s | Đường thẳng |
    | --- | --- | --- | --- | --- |
    | `2026-11-26_assembled_long20` (12.4) | đọc FIFO | gộp 1 đoạn | 68 µs | 36 730 µs |
    | `2026-11-26_ppg_edge_long20` (12.7, giữ cả đoạn đầu) | theo cạnh | cắt 1 lần | 50 µs | 52 217 µs |
    | `2026-11-27_vled_pw411`, chuỗi 1, 2, 3, 11 (LED `0x7F`, bo trên bàn) | đọc FIFO | không cần | 31, 3, 40, 36 µs | 2 039, 381, 30 993, 8 616 µs |
    | `2026-11-26_assembled_finger` (60 s, MCU chạy 7,5 phút trước khi mở cổng) | đọc FIFO | cắt 1 lần | 234 µs | 5 992 µs |

  - **Giới hạn:**
    - Thời gian của các gói tồn ở đầu chuỗi chỉ dựa vào khoảng 16 mốc, kém chính xác hơn phần còn
      lại.
      - Thử với số liệu giả, biết trước đáp án, có khoảng trống khoảng 10 s được gộp: mép sau khoảng
        trống lệch dưới 0,3 ms; mép gói tồn lệch tới cỡ 0,4–1,6 ms nếu mốc gói tồn bị trễ.
      - Cửa sổ cuff và cửa sổ chấm A1–A11 không được nằm trong đoạn gói tồn. Buổi đo có nghỉ ổn
        định ≥ 10 phút trước M0, phép đo đồng bộ bỏ 1 phút đầu.
    - A11 khớp lại từng khối 2 phút từ mốc đầu của khối, nên cùng một khoảng trống có thể được xử
      lý khác nhau ở từng khối. Báo cáo khối chưa ghi nút và phần cắt.
- **Còn phải kiểm trước loạt kiểm định:** một lượt độc lập ghi từng gói cả lúc
  đọc FIFO và cạnh ngắt (bản chẩn đoán in dòng `PE` trên UART0), khớp mô hình trên **lúc đọc** như
  bản nghiên cứu rồi chấm theo cạnh ngắt, báo riêng phần lệch cố định và phần dao động. Nếu sai số
  khối 30 s vượt 0,2 ms thì xét lại lựa chọn này trước khi đo.
- **Giới hạn:** chọn trên một lượt, một người, bo chưa có dây đeo, một ngày, trên chính các mốc
  dùng để chấm (tự khớp thiên về mô hình linh hoạt). Cửa sổ phân tích
  phụ 10 s có sai số tới khoảng 0,23 ms. Trong bản dùng trên người mốc là lúc đọc FIFO (trễ khoảng
  0,45 ms, gần như không đổi), không phải cạnh ngắt. Nếu A6 hoặc offset theo từng phút cho thấy trục
  10 s sai thì xét mốc theo cạnh `PPG_RDY` cho bản nghiên cứu (sửa Packet Schema, quyết định riêng),
  không nới ngưỡng.
- **Cần cài trước loạt kiểm định:** `fit_timebase` nhận độ dài đoạn và mô hình theo kênh;
  `device_session_v2.json` ghi cặp mô hình (thiếu hoặc lạ thì từ chối) cùng nút và giá trị tại nút
  của từng chuỗi; `scripts/analyze_sync.py` và phép gộp A5 dùng cặp mô hình; khóa cấu hình ở
  `scripts/run_rq1_analysis.py` cập nhật cùng lúc.

**Sửa đổi 2026-12-06: trục thời gian ECG theo đoạn (chốt sau khi đã thấy năm lượt xác nhận ngày 1
và lượt A6, trước lượt dùng để chọn).** Đoạn này thay quy tắc "ECG giữ đường thẳng" của sửa đổi
2026-11-26. Trục PPG `segmented-10s` giữ nguyên.

- **Lý do.** Lượt A6 chạy pin, khởi động nguội (báo cáo bring-up mục 12.13): A3 của ECG với một
  đường thẳng là 469 µs. Tốc độ ECG so với đồng hồ MCU đổi khoảng 0,85 ppm trong 30 phút đầu
  (−5,18 ppm ở phút 0–10, −6,0 ppm từ phút 30). Buổi đo thật cũng khởi động nguội và dài tới 120
  phút, nên đường thẳng không dùng được cho dữ liệu buổi đo. Lượt 10 phút không bắt được vì đường
  thẳng ngắn tự bám theo. Lựa chọn 2026-11-26 dựa trên một lượt 20 phút với bo đã ấm (38 µs).
- **Công khai.** Sửa đổi này làm sau khi đã thấy A3 và offset của năm lượt ngày 1 và lượt A6.
  Kết quả theo cặp cũ giữ nguyên trong báo cáo. Ứng viên và thứ tự cố định trước lượt chọn; không
  chọn theo A4–A6 hay A11.
- **Ứng viên, xét theo thứ tự:**
  1. `segmented-300s`: hàm tuyến tính từng đoạn liên tục như mô hình 60 s, nút cách nhau
     round(300 s × 512) = 153 600 mẫu;
  2. `segmented-60s-cut`: như trên, nút cách nhau 30 720 mẫu.

  Cả hai dùng quy tắc cắt và gộp của trục PPG 10 s (chốt 2026-11-27) với bước bằng độ dài đoạn,
  để chịu được khoảng trống mốc ở đầu bản ghi. Dung sai khoảng trống giữ đúng 16 mẫu như cài đặt
  (một gói ECG; giới hạn chặn đoạn không có mốc, không phải sai số đo): cắt khi khoảng trống dài hơn
  153 616 hoặc 30 736 mẫu. Không dùng 10 s cho ECG: nút dày hơn khối thì A3
  gần như mất tác dụng. A2 vẫn dùng đường thẳng.
- **A3 của ECG** giữ nguyên: trung vị phần dư theo khối 10 s, ± 0,2 ms, trên cả lượt, phần dư
  lấy quanh hàm gấp khúc; báo kèm A3 của đường thẳng.
- **Lượt chọn:**
  - khởi động nguội kiểu dài (bo rút USB ít nhất 5 phút), laptop chạy pin, firmware và bố trí như
    loạt; logger ghi ít nhất 2 400 s (phủ giai đoạn tốc độ đổi ở lượt A6);
  - lượt chọn không tính vào loạt;
  - chỉ chấm mốc ECG bằng `scripts/select_ecg_timebase.py`: không phân tích đáp ứng kích thích,
    không tính offset, không xem D0/D1;
  - lượt chỉ dùng được khi bản ghi có đúng một phiên thiết bị (khởi động nguội, logger chờ cổng
    trước khi cắm) với đúng một chuỗi ECG, tốc độ danh định ECG 512 Hz, mốc trải ít nhất 2 400 s
    và không có khoảng trống giữa hai mốc liên tiếp quá 10 s (để thấy được giai đoạn làm ấm);
    không thì làm lại.
- **Quy tắc chọn:** lấy ứng viên đầu tiên hợp lệ (không có `segment_problem`) và có A3 của ECG
  ≤ 0,2 ms. Cả hai trượt thì cấu hình FIFO không đạt (mục 11, "Cách đọc"), theo nhánh của mục 11.8.
- **Áp dụng cho cả loạt** với một cặp mô hình duy nhất:
  - năm lượt ngày 1 phân tích lại bằng cặp được chọn; đây là bằng chứng hồi cứu, báo cả kết quả
    theo cặp cũ;
  - năm lượt ngày 2, lượt A6 chạy lại và lượt A11 phân tích bằng cặp được chọn;
  - lượt A6 ngày 2026-12-06 chỉ báo cáo. Nó vẫn "không đánh giá được" vì có xung rung D1, nên phải
    chạy lại;
  - dữ liệu buổi đo: `device_session_v2.json` ghi cặp được chọn.

  Ngày 2 chạy trước khi có lượt chọn thì chỉ xem chất lượng ghi (gói mất, logic analyzer), không xem
  A3 hay offset cho tới khi chọn xong.
- **Chạy lại A6:** kẹp chặt 3DU và cố định dây D1, kiểm quang đủ 5 phút (quy tắc cài đặt điểm 12),
  rồi rút bo ít nhất 5 phút, khởi động nguội, chạy pin. Báo thời gian từ lúc cắm USB tới sự kiện
  mã 3 đầu tiên, và offset theo từng phút cùng A6.
- **Giới hạn:**
  - A3 chấm trên chính các mốc dùng để khớp. Trục theo đoạn có thể nuốt phần trôi chậm của độ trễ
    đọc FIFO vào trục ECG. Phần đó vẫn hiện trong offset so với logic analyzer (A6, A11), nhưng
    không có tham chiếu độc lập cho thời điểm lấy mẫu ECG, và trôi ngược chiều của ECG và PPG có
    thể bù nhau.
  - A10 dùng hồi quy nhân quả 10 s riêng nên không đổi; trôi chậm vẫn có thể lọt A10.
  - Phút 70–120 của buổi đo vẫn chưa được kiểm (A6).
  - Mốc cuff không hiệu chỉnh lại trục ECG. Một cửa sổ 30 s có thể mang sai lệch mà trung bình
    khối 20 phút không thấy; lịch sử nhiệt, tải hay giờ cuff khác nhau giữa các phiên có thể biến
    nó thành ΔPAT giả.
- **Đã cài 2026-12-06:**
  - `session_ingest`: cặp `ecg-segmented-300s-ppg-segmented-10s` và
    `ecg-segmented-60s-ppg-segmented-10s`;
  - `la_sync` và `scripts/analyze_la_sync.py --timebase-model`;
  - `scripts/select_ecg_timebase.py`;
  - test SYNTHETIC ở `tests/test_ecg_segmented_timebase.py`.

- **Kết quả lượt chọn: chốt 2026-12-07, cặp `ecg-segmented-300s-ppg-segmented-10s`.** Lượt
  `2026-12-07_select_dai_161409` (báo cáo bring-up mục 12.14): một phiên, một chuỗi ECG, mốc trải
  2 521 s, khoảng trống lớn nhất 32 ms. A3 của ECG: đường thẳng 221 µs (trượt), `segmented-300s`
  18 µs (đạt, 8 đoạn); `segmented-60s-cut` 7 µs chỉ báo kèm. Đã ghi vào `device_session_v2.json`;
  `scripts/analyze_la_sync.py` và `scripts/analyze_sync.py run` lấy cặp này làm mặc định.
  `scripts/run_rq1_analysis.py` không khóa mô hình trục thời gian nên không phải sửa.

**Cách đo độ trễ (sửa 2026-11-11 sau khi thảo luận).** Thời điểm của đáp ứng lấy ở **tâm
xung**: trung điểm của hai lần cắt mức 50 % ở sườn lên và sườn xuống của đáp ứng. Tâm xung vào
bằng mốc sự kiện cộng nửa độ rộng xung, với độ rộng xung đo bằng oscilloscope. Giá trị thiết kế
32,558 ms được nhà sản xuất xác minh theo tâm xung vào và tâm xung ra (theo kết quả thảo luận;
chưa đối chiếu lại với ghi chú ứng dụng); thời điểm cắt ngưỡng trên
một sườn đã qua bộ lọc thì phụ thuộc mức ngưỡng và đáp ứng của bộ lọc, nên không so thẳng được
với giá trị đó. Mục 5 trước đây lấy trung vị qua các sự kiện; nay lấy trung bình và báo kèm trung
vị, vì với sai số lượng tử phân bố đều, trung vị kém chính xác hơn trung bình khoảng 1,7 lần.

**Phép tính cho A4 và A5** (giả định sai số chỉ do lượng tử, pha phủ đều, 600 sự kiện):

- Độ lệch chuẩn mỗi sự kiện: ECG 1,953 / √12 = 0,56 ms; PPG một khe 5 / √12 = 1,44 ms; PPG gộp
  ba khe lệch nhau Δ = 1,107 ms khoảng 0,64 ms.
- Nửa CI 95 % của offset: 1,96 × √(0,56² + 1,44²) / √600 = 0,12 ms với một khe, và
  1,96 × √(0,56² + 0,64²) / √600 = 0,07 ms khi gộp ba khe. Ngưỡng 0,15 ms vì vậy chỉ dư ít nếu
  phải dùng một khe.
- Với độ chính xác kỳ vọng ở trên (nửa CI 0,07–0,12 ms), khoảng biến thiên của mười ước lượng
  đúng nằm dưới 0,3 ms trong hơn 95 % trường hợp. Nếu nửa CI sát ngưỡng 0,15 ms thì khoảng một
  phần mười trường hợp vượt 0,3 ms chỉ vì nhiễu đo; khi đó đo lại với nhiều sự kiện hơn, không
  nới ngưỡng. Một lần khởi động gán nhầm mốc ít nhất 488 µs sẽ đẩy khoảng biến thiên lên khoảng
  0,49 ms, vượt ngưỡng 0,3 ms.

**A5 và A8 không bắt được gì.** Các lỗi gán mốc đã biết đều rời rạc: sai cực tính `SAMP` khoảng
488 µs (mục 3); lệch một khe PPG 720 µs hay 1 107 µs (mục 5); lệch một mẫu ECG 1 953 µs; lệch
một mẫu PPG 5 000 µs.

- A5 chỉ bắt lỗi **đổi giữa các lần khởi động**. Lỗi giống nhau ở mọi lần cho khoảng biến thiên
  bằng 0. Lỗi như vậy là offset cố định: nó triệt tiêu trong ΔPAT, nhưng làm sai PAT tuyệt đối.
- A8 bắt lệch một mẫu ECG, không bắt sai cực tính `SAMP` (488 µs nhỏ hơn dung sai 0,98 ms). Cực
  tính được kiểm riêng bằng oscilloscope ở bring-up mục 7 bước 4.
- Phía PPG không có giá trị thiết kế, nên lệch cố định một khe hay một mẫu PPG **không có phép
  kiểm độc lập nào** trong kế hoạch này. Muốn kiểm phải đo thẳng thời điểm xung LED của cảm biến
  (mục 3, phương án thay thế 1). Cho tới khi làm được, PAT tuyệt đối từ thiết bị có thể lệch cố
  định tới 5 ms; báo cáo phải ghi điều này.
- A3 kiểm tổng của thời gian lấy mẫu và độ trễ đọc FIFO; hai phần có thể bù nhau. A6 là phép kiểm
  độc lập hơn cho trôi.

## 10. Ngân sách sai số PAT (đề xuất 2026-11-11, duyệt 2026-11-14)

Phân tích dùng ΔPAT: trung vị PAT của một cửa sổ trừ trung vị PAT của cửa sổ hiệu chuẩn
([SAP v1](../../docs/protocol/sap_v1.md) mục 4). Bảng dưới là ước lượng khi các tiêu chí ở mục 9 đạt.

| Nguồn sai số | Loại | Độ lớn | Ghi chú |
| --- | --- | --- | --- |
| Định vị đỉnh R, 512 sps, không nội suy | Ngẫu nhiên theo nhịp | SD 0,56 ms | Chu kỳ 1,953 ms / √12 |
| Định vị chân sóng PPG, 200 sps, không nội suy | Ngẫu nhiên theo nhịp | SD 1,44 ms | Chu kỳ 5 ms / √12; phương pháp có nội suy dưới mẫu thì nhỏ hơn, chưa đo |
| Trung vị PAT của một cửa sổ, 20 cặp nhịp | Ngẫu nhiên theo cửa sổ | Sai số chuẩn khoảng 0,56 ms | Sai số mỗi nhịp là hiệu của hai phân bố đều (rộng 1,953 và 5 ms), mật độ tại 0 là 0,2 /ms, nên sai số chuẩn của trung vị là 1 / (2 × 0,2 × √20); 20 cặp là 30 s ở nhịp 40 lần/phút |
| ΔPAT giữa hai cửa sổ | Ngẫu nhiên | Sai số chuẩn khoảng 0,8 ms | √2 × 0,56 ms, nếu hai cửa sổ độc lập |
| Offset ECG–PPG, phần không đổi | Hệ thống, cố định | Triệt tiêu trong ΔPAT | Chỉ ảnh hưởng PAT tuyệt đối và khoảng PAT hợp lệ 80–400 ms; có thể tới 5 ms (mục 9) |
| Offset đổi giữa các lần khởi động | Hệ thống, giữa phiên | Tối đa 0,3 ms | A5 |
| Offset trôi trong buổi đo | Hệ thống, trong phiên | Tối đa 0,4 ms từ phút 10 tới phút 70; phút 70–120 chưa kiểm (sửa 2026-12-06) | A6 |

- Đây là ước lượng theo các giả định ghi trong bảng, **không phải cận trên đã chứng minh**. Nếu
  A5 và A6 đạt thì sai số hệ thống của ΔPAT giữa hai phiên do thiết bị vào khoảng 0,5–0,7 ms
  (0,7 ms nếu hai phần cộng thẳng), chỉ cho các cửa sổ PAT từ phút 10 tới phút 70 sau khi cắm USB
  (sửa 2026-12-06). Cửa sổ 30 s trước lần bơm cuff đầu tiên phải bắt đầu ít nhất 10 phút sau lúc
  cắm USB, tức mốc cuff đầu tiên ít nhất 10 phút 30 s sau lúc cắm. Phần này **không giảm** khi lấy trung bình nhiều nhịp.
- Bảng chưa gồm: độ trễ đọc FIFO của kênh PPG; pha lấy mẫu của MAX30101 đổi sau mỗi lần khởi
  động; lỗi gán khe; và sự dịch mốc do bộ lọc khi hình dạng sóng đổi.
- **Chưa quy được các con số này ra mmHg.** Độ nhạy của PAT theo huyết áp ở quần thể và vị trí
  đo của nhóm chưa biết. Pilot cho độ lệch chuẩn của ΔPAT sinh lý giữa các lần cuff; nếu sai số
  hệ thống ở trên không nhỏ hơn hẳn giá trị đó thì kết quả về PAT phải nêu giới hạn này.
- Bảng chưa gồm sai số sinh lý và sai số thuật toán (nhịp bị bỏ sót, mốc giả, thay đổi hình
  dạng sóng); các phần đó thuộc [tài liệu mốc Tuần 5](../../docs/protocol/week05_fiducials_pat_validity.md).

## 11. Chế độ mốc đọc FIFO cho ECG (chốt 2026-11-21)

**Lý do.** Bring-up ngày 2026-11-20 và 2026-11-21 ([báo cáo](2026-11-20_v1_bringup.md) mục 9):
breakout MAX30001 v2 `03/24` không đưa xung `SAMP` ra MCU ở chân ngắt nào, và `PLLINT` luôn bật
khi ECG chạy, dù tốc độ lấy mẫu đúng 512 sps (+3 ppm). Chưa có schematic v2; không mua được bo
thứ hai. Chốt 2026-11-21. Mục này thay các chỗ dùng `SAMP` ở mục 2, 3, 9 và 10
cho cấu hình này; mọi phần khác của kế hoạch giữ nguyên.

Sửa 2026-11-23: `SAMP` thực ra tới MCU khi chỉ một đầu ra ngắt của chip đẩy (báo cáo mục 9.6); cấu
hình cũ, INTB = EINT cùng INT2B = `SAMP`, che mất nó. Mốc đọc FIFO vẫn là mốc chính; `SAMP` dùng làm
công cụ đo trên bàn và quy tắc đổi mốc khóa trước ở mục 11.8.

### 11.1. Phạm vi

- Chỉ đánh giá **ΔPAT giữa các phiên trên chính bo này** (estimand của RQ1 dùng ΔPAT,
  [SAP v1](../../docs/protocol/sap_v1.md) mục 4). **PAT tuyệt đối không được kiểm chứng**; báo cáo
  và luận văn phải ghi điều này, cùng với giới hạn có sẵn về mốc PPG (mục 9).
- Packet ECG: bit 8 luôn tắt. Mốc là thời điểm `esp_timer` ngay sau khi đọc word EOF, gán cho
  mẫu cuối packet; các mẫu trước tính lùi theo chỉ số.
- Hai bản ghi chẩn đoán ngày 2026-11-21 (`2026-11-21_s7_diag_pll_skip`,
  `2026-11-21_s7_pll_diag_env`) là **pilot**, không dùng làm bằng chứng nghiệm thu. Số liệu pilot
  chỉ dùng để đặt ngưỡng A10 dưới đây, trước mọi lần đo xác nhận.

### 11.2. Tiêu chí

| # | Thay đổi so với mục 9 |
| --- | --- |
| Mục 2 | Bỏ điều kiện "cực tính `SAMP` đã kiểm". Thêm: firmware là bản build nghiên cứu ở chế độ FIFO (11.3), đúng bản sẽ dùng trên người |
| A1, A2, A5, A6, A9 | Giữ nguyên |
| A3 | ECG dùng mốc đọc FIFO; ngưỡng giữ ± 0,2 ms |
| A4 | Offset là `L_ECG,FIFO − L_PPG`; ngưỡng giữ 0,15 ms |
| A7 | Giữ: chỉ báo cáo |
| A8 | **Không đánh giá được.** Không có giá trị dự báo độc lập cho `L_ECG,FIFO`: 31,555 ms chỉ là trễ bộ lọc, phần từ lúc lấy mẫu tới lúc đọc FIFO chưa đo được khi không có `SAMP` hay oscilloscope. Báo giá trị `L_ECG,FIFO` đo được để tham khảo |
| **A10 (mới)** | **Phần dư mốc từng packet ECG.** Với mỗi packet, dự đoán mốc của mẫu cuối bằng hồi quy tuyến tính mốc theo chỉ số trên các packet hợp lệ trong **10 s ngay trước** packet đó (chỉ dùng quá khứ). \|mốc đo − mốc dự đoán\| > **0,5 ms** (hai phía) thì gắn cờ packet, cắt chuỗi, và chỉ tính tiếp sau khi có lại 10 s hợp lệ. **Đạt khi 0 lần vượt** trong mọi lần đo xác nhận (10 lần của A5, toàn bộ lượt xác nhận A6 kể cả giai đoạn làm ấm, lần đo A11; sửa câu chữ 2026-12-06) |
| **A11 (mới)** | **Offset theo tải.** Một lần chạy 24 phút, luân phiên khối 2 phút tải thường và tải cao theo lịch cố định (thường, cao, thường, cao…; 6 khối mỗi loại). Offset ECG–PPG tính riêng cho từng loại tải. **Đạt khi** \|offset tải cao − offset tải thường\| ≤ 0,3 ms |

Căn cứ của ngưỡng (đề xuất kỹ thuật, chưa có nguồn):

- A10: phần dư lớn nhất ở pilot là 175 µs trên 4 706 packet (khoảng 150 s), không có bước nhảy
  nào trên 1 ms giữa hai packet liền nhau. 0,5 ms gấp khoảng 2,9 lần giá trị đó và bằng khoảng ¼
  chu kỳ mẫu ECG, nên bắt được lệch một mẫu (1,953 ms) và các bước nhảy pha từ 0,5 ms. Bước nhỏ
  hơn có thể lọt; A3 (trung vị 10 s, ± 0,2 ms) vẫn giữ.
- A11: ngưỡng bằng ngưỡng A5. Mốc đọc FIFO gồm thời gian phục vụ ngắt, đánh thức task, đọc SPI;
  phần này có thể đổi theo tải CPU và USB, đi thẳng vào ΔPAT nếu tải khác nhau giữa các phiên.
- Logger cài A10 phải qua test trước khi dùng: chèn giả bước ± 1,953 ms và ± 0,75 ms vào giữa
  một chuỗi sạch thì phát hiện được, chuỗi sạch thì không gắn cờ.

**Cách đọc.** Cấu hình FIFO **đạt** khi A1–A6, A9, A10 và A11 cùng đạt; A8 ghi "không đánh giá
được". Không đạt thì không tính PAT từ thiết bị (như mục 9), không nới ngưỡng.

- Mô hình thời gian: từ 2026-11-26 dùng cặp cố định ECG đường thẳng, PPG `segmented-10s` cho cả loạt
  (mục 9, "Sửa đổi 2026-11-26"); không còn chuyển sang đoạn 60 s khi A3 trượt. Sửa 2026-12-06: trục
  ECG theo đoạn 300 s hoặc 60 s, chọn trên một lượt riêng (mục 9, "Sửa đổi 2026-12-06"). A3 không đạt với cặp
  này thì A4–A6 và A11 "không đánh giá được" (A10 không phụ thuộc mô hình); A9 không đạt thì A4–A6
  và A11 "không đánh giá được", khởi động lại và đo lại.
- A11: kiểm A9 **riêng cho từng loại tải**, để chênh lệch về pha không thành chênh lệch offset giả.
- A10 chưa chấm được trong 10 s đầu của mỗi chuỗi (chưa đủ quá khứ). Packet trong khoảng này là
  "chưa kiểm": không tính vào số lần vượt, nhưng báo số packet đã chấm và chưa chấm của mỗi lần
  đo; dữ liệu buổi đo xử lý theo 11.4.

**Ngân sách sai số (mục 10) với mốc FIFO.** Thêm một thành phần hệ thống giữa phiên: chênh lệch
offset do tải, tối đa 0,3 ms (A11). Nếu cộng thẳng với A5 và A6, sai số hệ thống của ΔPAT giữa hai
phiên do thiết bị có thể tới khoảng 1,0 ms, thay cho 0,5–0,7 ms của mục 10. Vẫn là ước lượng, không
phải cận trên đã chứng minh.

### 11.3. Firmware và `PLLINT`

- Bản build nghiên cứu ở chế độ FIFO: bit 8 tắt; không chờ cạnh `SAMP`, không `SYNCH` định kỳ
  vì thiếu `SAMP`. `PLLINT` **chỉ ghi vào bộ đếm trong log**, không bật bit 3 và không làm dừng
  ECG (với bo này cờ bật ở mọi lần đọc, nên gắn vào bit 3 sẽ làm mọi packet mang lỗi).
- Bảo vệ thay cho `PLLINT`: firmware so số mẫu ECG với `esp_timer` trên mỗi cửa sổ 10 s; lệch
  quá 512 sps ± 1 000 ppm thì bật bit 3 trên packet kế tiếp và cắt chuỗi (bit 5, V0.2 mục 5).
  Logger kiểm A10 trên mọi bản ghi và ghi riêng nguyên nhân của từng cờ (A10, kiểm tốc độ, lỗi
  AFE khác), gắn với chỉ số mẫu.
- Các lần đo xác nhận chạy **đúng bản build sẽ dùng trên người** (cùng commit, cùng cờ build,
  đối chiếu ELF SHA-256). Kích thích ở mục 3 cần bật được trong chính bản đó (11.5). Bản này chỉ
  được dùng trên người sau khi mục 11.2 đạt. Đổi firmware phần thời gian thì đo lại.
- Trước đó chỉ dùng bản chẩn đoán `esp32s3_devkitc_ecg_pll_diag`.

### 11.4. Dữ liệu buổi đo: khi nào không tính PAT (khóa trước khi xem huyết áp)

- Cửa sổ có packet ECG bị A10 gắn cờ, hoặc packet mang bit 3 (lỗi AFE, gồm lỗi kiểm tốc độ), hoặc
  packet "chưa kiểm" của 10 s đầu chuỗi, thì **không tính PAT cho cửa sổ đó**. Cùng quy tắc cho mọi
  người, phiên và nghiệm pháp.
- **Tuột điện cực ECG (chốt 2026-11-24, bring-up mục 9.10):** cửa sổ có mẫu ECG thô có \|giá trị\| ≥ 35 mV (70 % thang ±50 mV; lúc tháo dây đo được khoảng 41 mV, ECG và nhiễu cử động trong mục 9.10 dưới 10 mV), tính cả 30 s sau mẫu như vậy cuối cùng, thì **không
  tính PAT**. Cờ lead-off của chip (STATUS bit 2) không dùng: trên breakout v2 nó bật cả khi tiếp xúc
  tốt. Ngưỡng 35 mV đặt từ phép thử tháo dây, không dùng nhãn huyết áp. Cài trong
  `software/device/features.py` (`device-features-v3`).
- Đây chỉ là một nguyên nhân "không tính được PAT". Nhãn cuff không bị loại; lần cuff không còn
  cửa sổ nào có PAT được xử lý đúng như mọi lần mất ECG theo [SAP v1](../../docs/protocol/sap_v1.md)
  mục 2–4 (tập đánh giá chính chỉ gồm các lần cuff tính được cả PAT lẫn đặc trưng PPG; lần mất ECG
  còn PPG thuộc endpoint phụ đã khai báo). Mục này không thêm hay đổi quy tắc nào của SAP.
- Báo tỷ lệ cửa sổ và lần cuff không tính được PAT vì nguyên nhân thời gian ECG, theo người và theo
  nghiệm pháp. Từ 2026-11-24 báo riêng phần do tuột điện cực (`ecg:lead_off`), cả ở các lần cuff
  hiệu chuẩn, trước khi lọc người đủ điều kiện, vì một người có thể mất mốc PAT hiệu chuẩn hay rơi
  xuống dưới số lần cuff tối thiểu.

### 11.5. Việc còn mở (phải chốt trước lần đo xác nhận đầu tiên)

- ~~Định nghĩa cụ thể **tải cao** cho A11~~ (chốt 2026-11-21, mục 11.7).
- ~~Công cụ tính offset từ xung kích thích~~ (xong 2026-11-21): `software/device/sync_analysis.py`,
  `scripts/analyze_sync.py` (`run` cho một lượt, `a5` cho 10 lượt), quy tắc cạnh ở mục 5. Test
  SYNTHETIC `tests/test_sync_analysis.py`: L và offset đúng đáp án (sai số dưới 0,1 ms), cả khi ECG
  có dao động tắt dần của bộ lọc lý tưởng 41 Hz; kích thích khóa pha trượt A9; PPG phẳng không
  được nhận; bước 1,953 ms giữa chuỗi trượt A10; lệch cố định từ đầu không bị bắt (điểm mù); A11
  bắt 0,4 ms và cho qua 0,1 ms; thiếu mốc ranh giới thì không đánh giá được.
- ~~Hồi quy theo đoạn khi A3 trượt~~ (xong 2026-11-21, `sync-analysis-v2`; mục 9, "Mô hình theo
  đoạn"). Test SYNTHETIC: đồng hồ ECG trôi 6 ppm mỗi phút trong 240 s làm A3 của đường thẳng
  trượt, mô hình theo đoạn đạt A3 và cho L, offset đúng đáp án (sai số dưới 0,1 ms); trễ đọc trôi
  cho cùng dãy mốc thì A3 vẫn đạt nhưng offset theo từng phút trôi hơn 1,5 ms; nút liên tục, gộp
  đoạn cuối ngắn, từ chối đoạn thưa; A11 với nút lệch khỏi ranh giới khối vẫn bắt 0,4 ms của ECG
  và của PPG; A5 từ chối loạt trộn mô hình.
- Cách bật kích thích của mục 3 trong chính bản build nghiên cứu, ví dụ bằng lệnh từ PC lúc chạy.
  Nếu chỉ làm được bằng một bản build khác cờ `BOARD_STIM`, ghi ELF SHA-256 của cả hai và nêu là
  giới hạn của phép đo.
- ~~Cài A10 và test chèn bước~~ (xong 2026-11-21): `software/device/ecg_anchor_residual.py`
  (`ecg-anchor-residual-v1`), chạy bằng `scripts/check_ecg_anchor_residual.py` trên thư mục bản
  ghi, không sửa logger (`packet-logger-v3` giữ nguyên). Hai điểm kế hoạch chưa ghi, chốt trong
  module trước mọi lần đo xác nhận: (1) "packet hợp lệ" là một dãy mẫu liên tục có mốc tin cậy;
  chuỗi mới, đổi nguồn mốc, mẫu bị thiếu, hay một packet có mốc không tin cậy (bit 0, bit 7) đều
  bắt đầu lại 10 s lịch sử; (2) "10 s" tính theo chỉ số mẫu ở tốc độ danh định, không theo mốc
  đang kiểm, để một mốc sai không tự quyết định nó có được kiểm hay không. Test
  `tests/test_ecg_anchor_residual.py`: chuỗi sạch không gắn cờ; bước ± 1,953 ms và ± 0,75 ms bị
  bắt đúng packet bắt đầu bước, kể cả ngay packet đầu tiên đủ 10 s; bước 0,4 ms lọt (đúng thiết
  kế); phần dư khớp một phép hồi quy tính lại độc lập khi tốc độ trôi. Hai bản ghi pilot không
  chấm được packet nào: bản chẩn đoán khởi động lại ánh xạ mỗi 10 s nên không chuỗi nào đủ 10 s
  liên tục. Phép nghiệm thu A10 vì vậy cần firmware chế độ FIFO (không `SYNCH` định kỳ).
- ~~Cài kiểm tốc độ và chế độ FIFO trong firmware~~ (xong 2026-11-21): cờ `BOARD_ECG_FIFO_MODE`,
  `app/ecg_rate.c`, env `esp32s3_devkitc_ecg_fifo` (ECG thật, PPG và IMU giả),
  `esp32s3_devkitc_all_real_fifo` (bản nghiên cứu) và `esp32s3_devkitc_sync_fifo` (thêm
  `BOARD_STIM`). Kích thích chưa bật được lúc chạy, nên phép đo đồng bộ dùng bản chỉ khác cờ
  `BOARD_STIM` (giới hạn đã nêu ở trên). Pilot trên bàn 190 s với `ecg_fifo`
  (`runs/bringup_v1/2026-11-21_s7_ecg_fifo`): một chuỗi, kiểm tốc độ 19 cửa sổ 0 lỗi, A10 chấm
  5 763 packet, 0 cờ, phần dư lớn nhất 138 µs, p99 32 µs. Chỉ là pilot, không thay phép đo xác
  nhận.
- ~~Đưa A10 vào `device_session.py` để áp quy tắc 11.4~~ (xong 2026-11-21,
  `device-features-v2`): cờ `ecg:timing_unverified`, `ecg:afe_error`, cửa sổ có cờ không tính
  PAT ([pipeline thiết bị](../../docs/protocol/device_session_pipeline.md) mục 3.4).
- ~~Sửa Packet Schema V0.2 mục 7 và metadata (`latency_l_us`, `latency_source` cho mốc FIFO) cho
  khớp.~~ (xong 2026-12-06, ghi chú đầu mục 7 của Packet Schema V0.2): đo trên bàn để null; buổi
  đo nghiên cứu để null (không tính PAT) tới khi loạt xác nhận đạt, sau đó ghi trung bình L_ECG,FIFO
  và L_PPG xanh lá trên cùng tập sự kiện có offset của 10 lượt A5.
- ~~Nếu ProtoCentral trả lời có cách bật `SAMP` trên bo v2
  ([issue #2](https://github.com/Protocentral/protocentral_max30001/issues/2)), quay lại tiêu chí
  mục 9 gốc và đo lại.~~ Thay bằng mục 11.8 (2026-11-23): nhóm tự tìm ra cách lấy `SAMP`
  (báo cáo mục 9.6); việc đổi mốc theo quy tắc khóa ở mục 11.8, không theo câu trả lời của hãng.

### 11.6. Giới hạn ghi trong luận văn

Một breakout duy nhất; `PLLINT` luôn bật chưa giải thích được; không có mốc `SAMP`; thời gian
ECG chỉ được kiểm bằng phép đo đầu–cuối (mục 11.2); PAT tuyệt đối không được kiểm chứng; mọi
kết luận về PAT dựa trên ΔPAT giữa các phiên trên chính bo này. Mô hình PAT-only dùng
Δ(1/PAT²), phụ thuộc giá trị PAT tuyệt đối, nên một offset cố định chưa biết làm đổi thang của
đặc trưng này; ghi là giới hạn của endpoint phụ đó.

### 11.7. Tải của A11 (chốt 2026-11-21, trước mọi lần đo xác nhận)

Đề xuất kỹ thuật, duyệt ngày 2026-11-21. Mục đích: mốc đọc
FIFO gồm thời gian phục vụ ngắt, chuyển task và chờ USB; A11 kiểm phần này không đổi khi thiết bị
và máy tính bận hơn.

| | Tải thường | Tải cao |
| --- | --- | --- |
| Firmware | `esp32s3_devkitc_sync_fifo` (bản nghiên cứu cộng kích thích), ba chip thật | như tải thường |
| Mã LED PPG | mã dùng cho nghiên cứu, khóa từ đầu lượt, không đổi trong lượt | như tải thường |
| Logger | `record --commands --dc-every-s 2` (như protocol) | như tải thường |
| Lệnh từ PC | không gửi | `ping` mỗi 1 s và `mark --event operator` (mã 4) mỗi 5 s |
| Máy tính | chạy pin, không chạy gì khác | thêm một tiến trình nền chiếm trọn một lõi CPU (cố định trong `scripts/sync_load_schedule.py`) |

- **Lịch:** làm ấm 10 phút (thiết bị chạy, logger chưa cần ghi), rồi một lượt 24 phút gồm 12 khối
  2 phút, xen kẽ, bắt đầu bằng tải thường. `scripts/sync_load_schedule.py` chạy song song với
  `record --commands`, đổi tải theo đồng hồ PC và gửi `mark --event cuff_end` (mã 2) ở **đầu mỗi
  khối và cuối khối cuối** làm mốc ranh giới trên đồng hồ thiết bị (mã 2 khác mã 4 dùng làm tải).
  Không gửi lệnh nào trong 2 s trước và 0,5 s sau mốc ranh giới, để mốc không bị lệnh khác chặn
  (lệnh `MARK_EVENT` chờ quá 1 s thì không gửi); lệnh đến hạn muộn rơi vào khoảng này thì bỏ và
  ghi `skipped_late`. Script từ chối bản ghi trong `data/raw/` và ghi nhật ký JSONL: tham số thực,
  giờ PC đơn điệu và UTC của mỗi hành động, kết quả (`queued` chỉ là đã ghi vào hộp thư; thiết
  bị trả lời gì xem `commands_sent.jsonl`), lúc bật và tắt tải CPU (tắt không được thì `kill`).
- **Gán khối:** ranh giới là các sự kiện `0xC1` mã 2 theo thứ tự (13 mốc). Số mốc khác 13 thì
  cả lượt "không đánh giá được", đo lại (một quy tắc duy nhất, không ghép khối khi thiếu mốc). Bỏ các xung kích thích (mã 3) trong **10 s sau mỗi ranh giới**; mỗi
  khối còn khoảng 110 xung.
- **Tính:** offset ECG–PPG theo cách của A4, riêng cho mỗi loại tải, gộp các khối cùng loại.
  Trục thời gian của một lượt khớp trên **cả lượt**, nên trễ đọc FIFO đổi theo tải chỉ làm mốc
  lệch quanh trục, không dời thời điểm mẫu; một phiên đo thật có trục riêng, theo trễ đọc trung
  bình của phiên đó. Vì vậy mỗi khối được xét như một phiên riêng: khớp lại trục thời gian (cùng
  mô hình của loạt, mục 9) **chỉ trên các mốc của khối**, rồi đo lại các xung của khối trên trục
  đó (sửa 2026-11-21, trước mọi lần đo). Cách gần đúng trước đó, offset
  trên trục của cả lượt cộng (phần dư mốc ECG trung bình − phần dư mốc PPG trung bình) của khối,
  chỉ dời hệ số chặn; nó vẫn được báo (`residual_corrected`), không phải tiêu chí. Khoảng khớp
  của khối cũng bỏ 10 s đầu (mốc trong lúc chuyển tải không thuộc loại tải nào, và một phiên đo
  thật không chứa chỗ chuyển tải); xung chỉ được dùng khi cửa sổ đáp ứng (tới 400 ms sau xung)
  kết thúc trước mốc ranh giới kế tiếp. A9 của từng loại tải tính trên chính các xung cho offset
  A11, với pha theo trục khớp lại của khối. Đạt
  khi \|offset tải cao − offset tải thường\| ≤ 0,3 ms (A11). Báo thêm, không phải tiêu chí:
  chênh lệch của 6 cặp khối liền kề (thường, cao), đồ thị offset theo khối (để thấy trôi theo
  nhiệt lẫn với tải), `tx_timeout` và `queue_drop` của từng khối. A9 tính riêng cho từng loại
  tải; A9 không đạt thì A11 "không đánh giá được". A10 chấm trên cả lượt.
- **Bản ghi:** thử trên bàn, không người, ngoài `data/raw/`; ghi ELF SHA-256 của
  `esp32s3_devkitc_sync_fifo` và `esp32s3_devkitc_all_real_fifo`. Mark mã 2 và 4 ở đây chỉ là
  tải và mốc ranh giới; chỉ xung kích thích mã 3 dùng để tính offset.
- **Giới hạn:** đây là phép thử tải lệnh và tải CPU. Trường hợp máy tính khựng hẳn (logger ngừng
  đọc USB một lúc) không được tạo lại; nó chỉ được theo dõi qua A1 và số `tx_timeout`,
  `queue_drop`. Kết luận chỉ đúng cho mức tải đã tạo.

### 11.8. Mốc `SAMP` trên bàn và quy tắc đổi mốc (chốt 2026-11-23, trước mọi lần đo xác nhận)

Sau khi thấy `SAMP` tới MCU khi chỉ một đầu ra ngắt đẩy ([báo cáo](2026-11-20_v1_bringup.md) mục
9.6). Chốt 2026-11-23, trước mọi lần đo xác nhận và trước khi xem huyết áp
hay sai số RQ1.

- **Mốc chính giữ là mốc đọc FIFO.** Mục 11.1–11.7 giữ nguyên; bản nghiên cứu vẫn là
  `esp32s3_devkitc_all_real_fifo`.
- **`SAMP` là công cụ đo trên bàn**, env `esp32s3_devkitc_ecg_samp_bench` (ECG thật, PPG và IMU
  giả): INTB tắt (`EN_INT = 0`), INT2B = `SAMP` kiểu CMOS, bắt cạnh xuống trên GPIO47 (xung tích cực
  thấp). Vì hai header luôn cùng mức, GPIO21 cũng mang `SAMP`, nên bản này không dùng ngắt hay mức
  của GPIO21; FIFO được đọc sau mỗi 16 cạnh `SAMP`, có đường đọc dự phòng khi 40 ms không có mẫu.
  `PLLINT` chỉ đếm, timeout PLL lúc khởi động không gây lỗi, kiểm tốc độ 10 s như chế độ FIFO.
  Ánh xạ `SAMP` chạy (mục 7.2–7.3 của Packet Schema V0.2) nhưng **bit 8 tắt**; log UART0 ghi từng
  packet nhận ánh xạ: chỉ số mẫu cuối, thời điểm đọc xong FIFO (`t_EOF`) và thời điểm cạnh `SAMP`
  của mẫu đó (`t_SAMP`). Không dùng bản này cho bản ghi tính PAT.
- **Kiểm trên bàn của bản `SAMP`** (báo cáo, không phải tiêu chí của bản FIFO): sai số đổi đồng hồ
  MCPWM sang `esp_timer` ≤ 5 µs; không tràn FIFO; số lỗi ánh xạ theo nguyên nhân và số lần ánh xạ
  lại; phân bố `t_EOF − t_SAMP` khi tải thường và tải cao (lịch tải mục 11.7). Lịch đọc của bản này
  khác bản FIFO (đánh thức theo cạnh `SAMP`, không theo EINT), nên phân bố đó chỉ mô tả lịch đọc
  này.
- **Ánh xạ cạnh–mẫu** chỉ coi là đã kiểm khi phép đo có kích thích cho `L_ECG,SAMP` đạt A8 (lệch một
  mẫu, 1,953 ms, bị bắt). Chưa có oscilloscope nên không kiểm trực tiếp được cạnh đầu tiên sau
  `SYNCH`; trước khi A8 đạt, bit 8 tắt.
- **Quy tắc đổi mốc (khóa trước; không xét lại sau khi xem số):**
  1. Làm loạt xác nhận của bản FIFO trước. Bản FIFO **đạt** khi A1–A6, A9, A10 và A11 cùng đạt
     (mục 11.2; A8 không đánh giá được), theo quy tắc đo lại của mục 9 và 11.2. Đạt thì giữ mốc
     FIFO, kể cả khi bản `SAMP` cho số tốt hơn.
  2. Bản FIFO **trượt** khi một trong các tiêu chí trên không đạt sau quy tắc đo lại. Chỉ khi đó mới
     viết và duyệt bản nghiên cứu có mốc `SAMP` (bit 8) và làm loạt xác nhận đầy đủ cho nó. Đổi sang
     mốc `SAMP` khi và chỉ khi bản đó đạt A1–A6, A8, A9 (mục 9), A11 trên chính cấu hình `SAMP` (A9
     riêng cho từng loại tải) và **0 lần mất ánh xạ hoặc quay về mốc FIFO** ngoài phép chèn lỗi,
     trong toàn bộ loạt.
  3. Cả hai không đạt: không tính PAT từ thiết bị (như mục 9).
  4. Mọi lượt có bản `SAMP` báo số packet mất ánh xạ theo tải và theo lần đo; không chọn đoạn.
  5. **Số lần đo lại (thêm 2026-11-23, trước mọi lần đo xác nhận):** A1 giữ quy
     tắc của mục 9 (quá 1 trong 5 lần phải đo lại thì không đạt). Mỗi lượt được đo lại tối đa hai lần
     vì A9 (tổng ba lần thử); hết ba lần mà A9 vẫn không đạt thì tiêu chí phụ thuộc A9 của bản đang
     thử là **không đánh giá được**: không tính là đạt, cũng không tính là trượt để sang nhánh 2.
     Khi đó dừng loạt, sửa bố trí kích thích, ghi lại lý do, và làm lại loạt của bản đó từ đầu. Mọi
     lượt, kể cả lượt bị loại hay đo lại, được ghi và báo; điều kiện "0 lần mất ánh xạ" của nhánh 2
     tính trên mọi lượt đã chạy của loạt `SAMP`, không chỉ lượt được giữ.
- **Giới hạn:** A8 chỉ kiểm phía ECG, và 32,558 ms dựa một phần vào phép đo của ADI trên MAX30003;
  một lệch cố định phía PPG không bị A8 bắt. Kể cả với mốc `SAMP`, PAT tuyệt đối vẫn ghi là chưa
  kiểm chứng (mục 11.1, 11.6).

### 11.9. Phía PPG đo bằng mốc quang ghi ngoài (đề xuất và duyệt 2026-12-04)

Viết trước mọi lần đo offset. Chưa ai xem số huyết áp nào của nghiên cứu.

**Lý do.** Phép thử trước 1 phút ở mục 3 **không đạt**. Đo ngày 2026-12-04 trên bàn, bản
`esp32s3_devkitc_sync_fifo` đóng băng (ELF SHA-256 `8a5d9633…`); bản ghi ở
`runs/sync_fifo/2026-12-04_*`.

- LED vàng 5 mm qua 1 kΩ từ GPIO6, đặt cách cửa sổ cảm biến 1–2 cm, trong hộp tối. Tỉ số bậc/nhiễu
  ở ba khe ≤ 0,8 qua bốn lần ghi, trong khi ngưỡng là > 10.
- Đèn pin điện thoại chiếu thẳng vào cửa sổ, bật/tắt mỗi 5 s, chỉ làm khe IR đổi khoảng 15 đếm.
  Không lần nào có `ALC_OVF`.

Bộ khử ánh sáng nền của MAX30101 trừ gần hết ánh sáng ngoài kéo dài. Theo mục 3: không chạy 10
phút với LED ngoài sáng liên tục, không đổi ngưỡng.

Đã cân nhắc và **không chọn**:
- **Chớp LED ngoài ngắn.** Một chớp không trúng đồng thời ba khe cách nhau khoảng 1,1 ms. Đổi độ
  rộng GPIO6 làm hỏng kích thích ECG 50 ms, và cần build mới.
- **Màn chắn đường phản xạ.** Trễ cơ khí thay đổi từng lần, nên vẫn cần đầu thu tham chiếu.
- **So PAT trên người qua các lần khởi động lại.** Trung bình PAT 2 phút lúc nghỉ có thể đổi cỡ
  2–5 ms, ngang lỗi cần bắt. Cách này chỉ dùng được để sàng lọc lỗi thô, không thay A4–A6 và A11.

**Kích thích ECG (sửa 2026-12-04).** Mạch ở mục 3 đổi thành GPIO6 → 1 MΩ → LA → 330 Ω nối tiếp
1 kΩ → RA và RL nối chung.

- Ba đầu cáp bấm vào điện cực dùng một lần. Jumper áp vào mặt gel, dán băng và đè cố định. Cắm
  thẳng jumper vào nút bấm thì tiếp xúc chập chờn (nhiễu 50 Hz 70–90 mV).
- Đo được, theo đúng quy tắc cạnh ở mục 5: biên độ khoảng 4,3 mV, nhiễu 0,36 mV, tỉ số khoảng 12,
  49/49 xung nhận (bản ghi `2026-12-04_ecg133k_1`).
- Với 330 Ω đơn lẻ, biên độ chỉ khoảng 1,0 mV (tỉ số 4,4) và 0/608 xung nhận.
- Ước tính 1,08 mV ở mục 3 cho mạch 10 MΩ / 3,3 kΩ không dùng nữa. Ghi giá trị điện trở đo bằng
  đồng hồ vào báo cáo.

**Kiểm sớm (không phải lượt xác nhận).** Lượt `2026-12-04_bench01`, 670 s sau khởi động lại:
- A1: 0 gói mất;
- A2: ECG +4 ppm, PPG −606 ppm;
- A3: ECG 10 µs, PPG 101 µs;
- A10: 0 cờ trên 21 119 gói, lớn nhất 348 µs.

Lượt này không tính vào loạt xác nhận: loạt chạy lại cùng phép đo quang dưới đây.

#### Bố trí

Logic analyzer USB 8 kênh 24 MHz (chip FX2), ghi bằng `sigrok-cli` (`fx2lafw`) ở **1 MHz**.
- Ghi liên tục từ **trước** lúc khởi động lại bo tới hết lượt, kể cả 10 phút làm ấm ở A11.
- Lưu nhị phân hoặc VCD.
- Mọi kênh dùng chung GND với bo đế.
- Không hàn hay sửa module nào; chỉ cắm hoặc kẹp vào chân header.

| Kênh | Tín hiệu | Điểm lấy |
| --- | --- | --- |
| D0 | GPIO6, xung kích thích (cũng là xung vào ECG) | J3 chân 1 |
| D1 | Phototransistor 3DU7 (silicon NPN, đỉnh 880 nm), lấy tín hiệu ở collector; mức thấp khi có sáng | Collector kéo lên 3,3 V qua R_L, emitter nối GND. Dán sát cửa sổ MAX30101, nhìn vào LED của chính cảm biến |
| D2 (nếu cần) | Phototransistor ánh sáng nhìn thấy, đỉnh nhạy gần vùng xanh lá (ví dụ TEPT4400), mắc như D1 | Dán cạnh D1; dùng khi D1 không thấy khe xanh lá |

- **R_L** chọn trong 4,7 / 10 / 47 kΩ ở lượt thăm dò: giá trị **nhỏ nhất** còn bắt tin cậy mọi
  xung của các khe cần đo (bước 4). Chốt R_L, đầu thu và vị trí gá, ghi lại, không đổi trong loạt.
- **Kênh `PPG_INT`, SCL và SDA** chỉ ghi khi cần chẩn đoán một lượt bất thường. Chúng không
  thuộc tiêu chí.

**Trước loạt xác nhận**, chạy thử bộ ghi trên đúng laptop này, đủ 120 phút, có lịch tải A11.
Đạt khi:
- không báo mất mẫu;
- số mẫu khớp thời lượng;
- D0 ghép đủ với mọi sự kiện mã 3;
- D1 không có khoảng trống.

Không đạt thì chưa làm loạt. Không dùng cách ghi ngắt quãng.

#### Đại lượng đo

1. **Đổi đồng hồ** (sửa 2026-12-06). Ghép một–một từng cạnh lên D0 với sự kiện `0xC1` mã 3
   trong cùng phiên.
   - Hồi quy `T_e` theo thời điểm trên logic analyzer bằng **đường gấp khúc liên tục**, bình
     phương tối thiểu, điểm gãy cách nhau 300 s theo `T_e` tính từ sự kiện ghép đầu tiên, đặt lên
     trục logic analyzer bằng nội suy giữa các cặp. Điểm gãy cuối cách sự kiện cuối dưới 150 s
     thì bỏ, nên đoạn cuối dài 150–450 s và lượt không quá 450 s là một đường thẳng. Ngoài hai đầu
     dùng đoạn đầu và đoạn cuối. Giữ mọi cặp, không loại điểm nào.
   - Kiểm thứ tự, và khoảng cách giữa hai cạnh liền nhau **sau khi quy đổi qua đường hồi quy**
     khớp với khoảng cách giữa hai `T_e` liền nhau trong ± 30 µs, kể cả qua điểm gãy.
   - `max |phần dư|` ≤ 50 µs thì phép ghép đạt; vượt thì lượt "không đánh giá được". Đây là ngưỡng
     chất lượng của phép đo, không phải tiêu chí thiết bị.
   - Liệt kê mọi cặp có phần dư hoặc khoảng cách vượt 20 µs, kèm thời điểm và khối tải.
   - Lý do sửa: lượt chạy thử bộ ghi 120 phút (2026-12-06) ghép đủ và duy nhất 7492 cặp, nhưng
     tốc độ hai đồng hồ trôi từ −58,41 tới −58,63 ppm, phần lớn trong lúc bo ấm lên. Một đường
     thẳng cho phần dư 190 µs; đường gấp khúc 1200 s còn 83 µs ở 20 phút đầu; 300 s còn 24,9 µs.
     Vài sự kiện lẻ trễ 15–26 µs (4/7492 vượt 20 µs, ngoài lúc chạy tải) nên ngưỡng khoảng cách
     là 30 µs. Lượt 120 phút cho A6 không thể đạt quy tắc một đường thẳng 20 µs cũ. Khoảng
     300 s chọn trên chính lượt này; phương pháp đóng băng từ đây và được kiểm lại trên một lượt
     khởi động nguội độc lập. Kết quả A6/A11 báo kèm độ nhạy khi đổi sang 600 s (chỉ báo cáo).
   - Đường gấp khúc vẫn có thể hấp thụ một độ lệch chậm của `T_e` như thể trôi đồng hồ; phép ghép
     chỉ bắt được bước nhảy và sự kiện lẻ.
   - Báo độ dốc, phần dư theo thời gian và theo tải. Trễ cố định giữa lúc ghi GPIO và lúc đọc
     `esp_timer` đi vào hệ số chặn.
2. **Tâm phát sáng.**
   - Với mỗi xung LED trên D1, tâm phát sáng là trung điểm của cạnh xuống (bắt đầu sáng) và cạnh
     lên (hết sáng) tại ngưỡng logic của D1, quy về đồng hồ `esp_timer`.
   - Nhận dạng khe theo cấu hình `0xD2` (`LED_PW`, thứ tự khe), thứ tự ba xung trong khung và
     khoảng nghỉ giữa hai khung.
   - Khi mỗi khung chỉ thấy hai xung, khoảng cách Δ không phân biệt được cặp xanh–đỏ với cặp
     đỏ–IR. Vì vậy ở lượt thăm dò, đổi tạm dòng của riêng LED đỏ để nhận dạng, rồi khôi phục và
     xác nhận `0xD2` đúng cấu hình nghiên cứu trước loạt.
   - Đây là **thời điểm phát sáng đo tại ngưỡng D1**, không phải thời điểm tích phân hiệu dụng của
     photodiode trong chip. Trễ của phototransistor (`(d_on + d_off)/2`) nằm trong đó. Với gá và
     R_L cố định, trễ này giả định không đổi trong loạt; nó không triệt tiêu PAT tuyệt đối nhưng
     triệt tiêu khi so ΔPAT.
   - Báo độ rộng xung D1 theo khe và tâm theo màu.
3. **Gán khung quang với chỉ số mẫu.**
   - Firmware đặt `WR_PTR`, `OVF`, `RD_PTR` = 0 rồi mới ghi `MODE` (`max30101.c`). Trước đó LED
     của cảm biến tắt.
   - **Kiểm lần rút FIFO đầu tiên trong từng lượt.** D0/D1 ghi từ trước khởi động; bộ ghi packet
     thu từ đầu phiên, kể cả lúc làm ấm A11.
     - Ba gói khe đầu phải cùng `FIRST_SAMPLE_INDEX` = 0, cùng `SAMPLE_COUNT` = N và cùng
       `T_ANCHOR_US`. Ba gói này tính là một lần rút.
     - Tại `T_ANCHOR_US` đó, số khung quang D1 đã hoàn tất kể từ khung đầu tiên phải xác định
       **duy nhất** là N.
     - Biên bất định khóa trước: khung có cuối khung (điểm 3 của quy tắc cài đặt: cạnh LED bật
       của xung cuối cộng `LED_PW`) cách `T_ANCHOR_US` dưới 300 µs là khung mơ hồ. Nếu cả N và N ± 1 đều phù hợp thì lượt "không đánh giá được".
   - Khi lần rút đầu khớp, khung quang q ứng với mẫu k = q. **Không chọn ánh xạ theo offset đẹp
     nhất.**
   - **Áp phép đếm tích lũy cho mọi lần rút tiếp theo**, cùng biên bất định: số khung quang hoàn
     tất tại mỗi `T_ANCHOR_US` = `FIRST_SAMPLE_INDEX + SAMPLE_COUNT` của lần rút đó.
   - **Chuỗi mới (bit 5).** Bit 5 không đặt chỉ số về 0 và không chứng minh có lần ghi `MODE`
     mới. Chỉ nối tiếp đếm khi có bằng chứng cấu hình lại: khoảng tắt LED trên D1, rồi khung đầu
     mới. Khi đó k = k đầu chuỗi + q. Không có bằng chứng thì phần sau "không đánh giá được".
   - **Cờ nhảy.** L_PPG của cửa sổ 10 s đổi ≥ 2,5 ms so với cửa sổ trước thì kích hoạt kiểm tra.
     - Phép kiểm chính vẫn là đối chiếu từng lần rút ở trên, vì một lệch 5 ms kéo dài 1 s chỉ làm
       trung bình cửa sổ đổi 0,5 ms.
     - Chỉ kết luận **lỗi thiết bị** khi bản ghi đủ và xác nhận được sai lệch.
     - Khung D1 mơ hồ hoặc mất bằng chứng thì "không đánh giá được".
   - **Phạm vi.**
     - A5 **có thể phát hiện** trường hợp các lượt đã đo có ánh xạ khác nhau. Một lỗi hiếm có thể
       không xuất hiện trong 10 lượt: lỗi ở 1 % lần khởi động thì xác suất 10 lượt không gặp là
       khoảng 90 %. Vì vậy phép kiểm lần rút đầu là bắt buộc ở mọi lượt.
     - Mỗi ngày xen kẽ hai kiểu khởi động, thứ tự cố định: dài, ngắn, dài, ngắn, dài. Cả hai đều
       rút USB rồi cắm lại (sửa 2026-12-05): **dài** là rút ít nhất 5 phút, **ngắn** là rút khoảng
       10 s. Ghi kiểu khởi động, thời điểm mở cổng USB và `T_ANCHOR_US` của gói đầu.
     - Bỏ khởi động bằng lệnh reset qua USB (sửa 2026-12-05). Lý do: buổi đo thật luôn bắt đầu
       bằng cắm USB; reset qua USB chỉ khởi động lại ESP32, MAX30101 vẫn chạy, D1 chỉ tối 7–8 ms
       (đo 2026-12-05), không qua quy tắc khung đầu ≥ 20 ms, và khoảng đó không phân biệt được
       với một khung bị sót (khoảng tối thường giữa hai khung khoảng 2,4 ms, sót một khung thành
       khoảng 7,4 ms). Giới hạn: không kiểm trường hợp chỉ ESP32 khởi động lại khi cảm biến còn
       điện.
     - Lượt ngắn đầu tiên phải cho thấy MAX30101 mất điện thật: D1 tối ≥ 20 ms trước khung đầu và
       lần rút đầu khớp. Không thấy thì bỏ kiểu ngắn, chỉ dùng kiểu dài.
     - Logger chạy trước rồi mới cắm bo, với `--wait-port-s` (chốt 2026-12-05): mở cổng ngay khi
       COM4 hiện ra. Lần chạy logger bằng tay 1–2 s sau khi cổng hiện ra đã mất 10–13 gói ở khoảng
       0,7 s thời gian thiết bị; A1 vẫn tính trên cả lượt.
     - Một lệch cố định giống nhau ở mọi lần khởi động chỉ triệt tiêu trong ΔPAT tuyến tính khi nó
       ổn định giữa các phiên. Với Δ(1/PAT²), xem giới hạn ở mục 11.6.
4. **L_PPG.**
   - `t′_j(k) = f_PPG(k) + (j − 1)·Δ`, với j = 1, 2, 3 là xanh lá, đỏ, IR.
   - `f_PPG` là trục chung `segmented-10s` của loạt, metadata chưa trừ latency. Δ là
     `SLOT_SPACING_US` theo `LED_PW`, cộng đúng một lần.
   - `L_PPG,j(k) = t′_j(k) − t_quang,j(k)`.
   - **Ước lượng khóa trước.**
     - Nghiên cứu tính PAT từ khe xanh lá (`configs/data/device_session_v2.json`), nên **L_PPG
       chính là của khe xanh lá**, đo trực tiếp bằng D1 hoặc D2.
     - Khe đỏ và IR được báo để kiểm trục khung chung, không gộp vào trung bình.
     - Đây là thay đổi so với mục 5 (trung bình ba khe).
   - **Chọn đầu thu** trong lượt thăm dò, trước loạt xác nhận, **chỉ theo khả năng thấy xung**.
     - Nếu cả D1 lẫn D2 không thấy khe xanh lá tin cậy, L_PPG là trung bình đỏ và IR, cả hai đo
       trực tiếp.
     - Khi đó kết luận cho ΔPAT của khe xanh lá dựa trên giả định khoảng xanh–đỏ ổn định giữa
       ngày và tải; ghi là giới hạn.
     - Khe xanh lá không bao giờ suy từ khe đỏ để đưa vào trung bình.
   - Thiếu khe cần đo, hoặc có khung không nhận dạng được: lượt "không đánh giá được".
   - Báo chênh đỏ–IR riêng cho cạnh bắt đầu và cho tâm, so với Δ.
5. **Offset.**
   - L_ECG,FIFO tính theo quy tắc cạnh ở mục 5. **Tâm xung vào thực** lấy từ hai cạnh D0 trên
     đồng hồ đã quy đổi; báo chênh của nó so với `T_e` + 25 ms mà script hiện dùng.
   - Khoảng PPG của mỗi sự kiện chia trước theo trung điểm giữa **mọi** sự kiện mã 3 liền nhau,
     trước khi loại sự kiện ECG nào.
   - Khoảng bị cắt ở biên chuỗi và ở biên phân tích A6/A11.
   - Sự kiện bị loại không dồn mẫu sang sự kiện kế. Offset của sự kiện = L_ECG của sự kiện − trung bình
     L_PPG trong khoảng đó.
   - A4 dùng đúng quy tắc CI của mục 5 trên các offset theo sự kiện: lấy nửa CI lớn hơn giữa
     bootstrap theo sự kiện và theo khối 60 s, B = 2000, seed cố định. Không coi từng mẫu PPG là
     một quan sát độc lập.

#### Tiêu chí

Giữ nguyên các ngưỡng của mục 9 và 11.2:
- **A4:** nửa độ rộng CI ≤ 0,15 ms.
- **A5:** khoảng biến thiên ≤ 0,3 ms trên 10 lượt (5 lượt mỗi ngày, hai ngày).
- **A6 (sửa 2026-12-06, trước lượt A6; lúc sửa đã thấy lượt chạy thử bộ ghi 120 phút cắm sạc và
  bốn lượt 10 phút đầu của loạt):** lượt khoảng 72 phút chạy pin, khởi động nguội kiểu dài như
  loạt, logger ghi 4320 s. Ba khối 20 phút nửa mở 600–1800, 1800–3000, 3000–4200 s tính từ sự
  kiện mã 3 đầu tiên của phiên (cùng gốc cho chấm điểm và cho chỗ cắt khoảng PPG); khoảng biến
  thiên ≤ 0,4 ms. Ổn định 60 s vẫn áp cho các phân tích khác. Không có sự kiện tới giây cuối của
  khối 3 thì A6 "không đánh giá được" và không thay được lượt này trong điều kiện đạt của cấu hình
  FIFO. Báo thêm: thời gian từ lúc cắm USB tới sự kiện mã 3 đầu tiên, trung bình 60–600 s và chênh
  so với khối 1, số sự kiện mỗi khối, độ dốc theo phút kèm CI. Lượt chạy thử bộ ghi 120 phút
  (cắm sạc, chỉ 463 sự kiện, chỉ chẩn đoán) gợi ý offset phẳng sau 20 phút đầu, nhưng không chứng
  minh phút 70–120.
- **A11:** chênh lệch theo tải ≤ 0,3 ms. Giữ mục 11.7: 10 phút làm ấm, 13 mốc mã 2, bỏ 10 s
  chuyển tải cho cả hai kênh, khớp lại **cả hai trục** trong từng khối, A9 của ECG chấm riêng
  từng tải.

Các điều chỉnh:
- **A9** chỉ áp dụng cho phía ECG; phía PPG đo từng khung.
- **Gán khung (bước 3)** đạt khi, trong mọi lượt xác nhận:
  - lần rút đầu và mọi lần rút sau khớp;
  - 0 khung thiếu hoặc thừa;
  - không có sai lệch được xác nhận.

  Sai lệch được xác nhận là lỗi thiết bị: cả loạt không đạt, không tính PAT từ thiết bị.
- **Lượt `PE` ở mục 9.** Phép đo quang thay cho lượt kiểm trục PPG bằng dòng `PE` trên UART0, vì
  nó cho thẳng thời điểm lấy mẫu của từng khung.
  - Chấm mô hình `segmented-10s` (khớp trên lúc đọc, như bản nghiên cứu) theo tâm phát sáng.
  - Thống kê khối 30 s, ngưỡng 0,2 ms như mục 9.
  - Vượt ngưỡng thì xét lại lựa chọn mô hình trước khi chấm loạt.
- **Lượt "không đánh giá được"** là lỗi của bộ đo, không phải lỗi thiết bị:
  - phép ghép đồng hồ trượt;
  - logic analyzer mất mẫu hoặc có khoảng trống D1;
  - thiếu khe đỏ hoặc IR;
  - mất bản ghi.

  **Quy tắc bổ sung:**
  - Mỗi lượt được đo lại tối đa hai lần vì lỗi bộ đo. Hết ba lần vẫn lỗi thì dừng loạt, sửa bộ
    đo, ghi lý do và làm lại loạt từ đầu.
  - Quy tắc A1 (mục 9) và quy tắc đo lại vì A9 (mục 11.8 điểm 5) giữ riêng.
  - Mọi lượt đều được báo.
  - Chỉ chuyển sang nhánh đổi mốc 11.8 khi bản FIFO trượt một tiêu chí thiết bị.

#### Quy tắc cài đặt `la-sync-v2` (chốt 2026-12-05, trước mọi lần xem offset; bước 1 sửa 2026-12-06)

Script `scripts/analyze_la_sync.py` (`software/device/la_sync.py`). Các quy tắc dưới đây làm rõ
bước 1–5 và tiêu chí ở trên. Chúng không đổi ngưỡng nào của mục 9, 11.2 và 11.9.

1. **Ghép đồng hồ.**
   - Mỗi `T_e` mã 3 ghép đúng một cạnh lên D0, theo thứ tự. Ứng viên căn đầu được lọc thô: 8
     khoảng đầu khớp trong 60 µs, sau khi quy đổi tỉ lệ ước từ chính ứng viên; tỉ lệ lệch tối đa
     1 %. Lọc thô không bỏ cách căn nào đạt bước 1 (sửa 2026-12-06): trên một cách căn đạt, 8
     khoảng đầu nằm trên một đoạn, sai số từng khoảng tối đa 30 µs và tổng sai số là hiệu hai
     phần dư (tối đa 100 µs), nên sai số lọc thô tối đa 30 + 100/8 = 42,5 µs < 60 µs với khoảng
     kích thích đều 1 s. Sau đó áp đường gấp khúc 300 s, quy tắc ± 30 µs và phần dư ≤ 50 µs của bước 1.
   - Có hơn một cách căn đạt thì từ chối ghép.
   - **Cạnh D0 thừa** (không ghép được) nằm trong khoảng từ 1,5 s trước `T_e` đầu tới 0,5 s sau
     `T_e` cuối của phiên thì từ chối ghép. Cạnh xa hơn (ví dụ của lần khởi động trước) bỏ qua.
   - Lưu các điểm gãy trên cả hai đồng hồ, ppm của từng đoạn, phần dư của từng cặp và các cặp
     vượt 20 µs. Mọi phép quy đổi (D0, D1, đầu bản ghi) dùng cùng một đường; độ rộng D0 là hiệu
     và tâm D0 là trung bình của hai cạnh đã quy đổi.
2. **Khung quang.**
   - Xung D1 cách xung trước lớn hơn 1,5·Δ thì mở khung mới. Mỗi khung phải đủ 3 xung; kiểm
     liên tục tới lần rút cần dùng cuối cùng. Xung bị cắt ở đầu hoặc cuối bản ghi bị bỏ.
   - **Lọc xung nhiễu D1** (chốt 2026-12-06), làm trước mọi bước dùng D1: khoảng tối ngắn hơn
     20 µs giữa hai xung sáng thì nối lại thành một xung (từ cạnh bật đầu tới cạnh tắt cuối),
     sau đó bỏ xung sáng ngắn hơn 20 µs. Số khoảng đã nối và số xung đã bỏ ghi vào kết quả.
     Lý do: lối ra 3DU với R_L 47 kΩ lên chậm qua ngưỡng logic, nhiễu làm nó cắt ngưỡng hai lần
     và thêm một xung sáng khoảng 1 µs ngay sau cạnh tắt IR (đo 2026-12-06: 1 khung trong 1998,
     khoảng 1 lần mỗi 10 s, đủ làm mọi lượt 10 phút "không đánh giá được"). Xung LED thật dài ít
     nhất 69 µs (`LED_PW` mã 0) và cách nhau ít nhất 358 µs tối, nên ngưỡng 20 µs không chạm tới
     xung thật.
     Xung sau khi nối mà chỉ gồm các mảnh dưới 20 µs (rung) cũng bị bỏ và được liệt kê; nếu có
     xung rung từ 20 ms trước khung đầu **của lượt** (khung đầu sau khoảng tắt LED, điểm 3) tới hết
     khung cuối được dùng để kiểm (khung cuối được đếm hoặc mốc của lần rút cuối cộng 300 µs, lấy cái
     muộn hơn) thì lượt "không đánh giá được" (sửa lỗi code 2026-12-06, phát hiện sau khi đã thấy kết
     quả lượt xác nhận 1: code lấy nhóm xung đầu tiên của bản ghi, ở khởi động dài là nhiễu của D1
     thả nổi lúc bo mất điện, cách lượt hàng phút; nó có
     thể bù một khe thiếu hoặc cắt khoảng tối trước khung đầu). Ngày 2026-12-06 chỉ thấy rung
     trên D1 thả nổi khi bo chưa có điện, 61 ms trước khung đầu.
   - **Khung đầu** là khung đầu tiên sau một khoảng tắt LED ≥ 20 ms trên D1. Đầu bản ghi chỉ tính là
     khoảng tối khi D1 ở mức 1 (không sáng) lúc bắt đầu ghi.
   - Thứ tự màu khe phải đúng xanh lá, đỏ, IR theo `0xD2`.
3. **Gán khung.**
   - Lần rút đầu: phải có `FIRST_SAMPLE_INDEX` = 0 ở đủ ba khe, và chỉ một lần rút có chỉ số 0.
   - Biên 300 µs hiểu là "dưới 300 µs": khung có cuối khung cách `T_ANCHOR_US` < 300 µs là mơ hồ.
   - **Cuối khung** (sửa 2026-12-05) là cạnh LED bật của xung cuối (khe IR) cộng `LED_PW`
     (411 µs), không phải cạnh LED tắt đo trên D1. Cạnh tắt của phototransistor trễ thêm một
     khoảng tăng theo R_L (đo 2026-12-05: khe IR rộng khoảng 455 µs với 10 kΩ, 538 µs với 47 kΩ,
     599 µs với 100 kΩ), còn cạnh bật nhanh. Chỉ dùng cho phép đếm khung và kiểm mơ hồ; khoảng
     tối trước khung đầu vẫn đo từ cạnh tắt (thận trọng hơn), và tâm xung để tính L_PPG vẫn là
     trung điểm hai cạnh. Script báo cả khoảng mốc − cuối khung và mốc − cạnh tắt.
   - **Một lần rút mơ hồ ở bất kỳ vị trí nào** (không chỉ lần đầu) làm lượt "không đánh giá được".
   - Thiếu gói của một khe trong một lần rút, ba khe không cùng số đếm hoặc mốc, hoặc A1 có gói
     mất: thiếu bằng chứng, lượt "không đánh giá được".
   - Chỉ kết luận **lỗi thiết bị** khi bản ghi đủ (A1 đạt, đủ khe) và có lần rút lệch số đếm.
4. **Phạm vi của offset.** Offset và A4 chỉ được chấm khi gán khung đạt, A3 đạt và A9 (ECG) đạt.
   Ngược lại các số L và offset chỉ là chẩn đoán, không tính vào loạt.
5. **Thay lượt `PE`.** Phần dư = L_PPG xanh lá − trung vị của lượt. Lấy trung vị phần dư trong
   từng khối 30 s đủ; cần ít nhất 2 khối đủ; đạt khi max |trung vị khối| ≤ 0,2 ms.
6. **Cờ nhảy** tính trên cửa sổ 10 s theo trục `f_PPG`, ngưỡng 2,5 ms như bước 3.
7. **Từ chối đầu vào.** Bản ghi ECG có bit `SAMP` (bản nghiên cứu là FIFO), hoặc metadata có khai
   latency, thì script dừng.
8. **Chuỗi mới (bit 5).**
   - Mọi chuỗi có mẫu hoặc gói PPG đều phải được kiểm. Chuỗi chỉ có gói mốc không tin cậy là
     thiếu bằng chứng, lượt "không đánh giá được".
   - Lần rút đầu của chuỗi xác định trên mọi gói đã giải mã. Gói đó phải có mốc tin cậy ở đủ ba
     khe.
   - Bằng chứng cấu hình lại là D1 tối ≥ 20 ms **tính từ lần rút cuối của chuỗi trước**, rồi có
     khung đầu mới trước lần rút đầu của chuỗi.
   - Khung q của chuỗi ứng với mẫu k0 + q, với k0 là `FIRST_SAMPLE_INDEX` của lần rút đầu. Mỗi
     chuỗi chỉ dùng khung của mình, tới khung đầu của chuỗi sau.
9. **Chia khoảng PPG theo sự kiện.**
   - Khoảng của mỗi sự kiện được cắt ở biên chuỗi và ở biên khối A6 20 phút, tính từ 600 s sau
     sự kiện mã 3 đầu tiên (sửa 2026-12-06, cùng gốc với A6).
   - Sự kiện nằm giữa hai chuỗi (trong khoảng tắt LED) không có khung PPG, nên không có offset.
10. **A11** (mục 11.7, phía PPG đo quang).
    - Quy tắc mốc giữ như mục 11.7: 13 mốc, khoảng cách, bỏ 10 s, cửa sổ đáp ứng kết thúc trước
      mốc kế.
    - Mỗi khối khớp lại trục ECG (mô hình ECG của cặp; đường thẳng trước sửa đổi 2026-12-06 ở mục
      9) và trục PPG chung (`segmented-10s`) chỉ trên mốc trong khối.
    - Offset của sự kiện = L_ECG trên trục khối − trung bình L_PPG xanh lá trên trục khối. Khoảng
      PPG cắt ở biên khối.
    - Chỉ khớp những chuỗi mà sự kiện của khối cần. Chuỗi cần mà khớp không hợp lệ thì khối không
      có offset.
    - A9 của ECG chấm theo từng loại tải, với pha theo trục khối.
    - `residual_corrected` vẫn được báo, không phải tiêu chí.
    - Cổng A11 chỉ chấm khi gán khung, A3 và A9 cùng đạt.
11. **Chưa cài:** phương án hai màu khi đầu thu không thấy khe xanh lá.
12. **R_L của 3DU** chốt 47 kΩ (2026-12-05), đo trên bàn cùng ngày với 3DU dán trên cửa sổ:

    | R_L | Khe thấy | Khe xanh lá / IR rộng | Mốc − cạnh tắt IR, trung bình / thấp nhất (đánh giá cũ theo cạnh tắt) |
    |---|---|---|---|
    | 10 kΩ | đỏ, IR (mất xanh lá) | — / khoảng 455 µs | chưa đo |
    | 33 kΩ | 3 (31 khung có 4 xung) | 313 / 500 µs | 338 / 310 µs |
    | 47 kΩ | 3 | 422 / 538 µs | 308 / 283 µs |
    | 100 kΩ | 3 | — / khoảng 599 µs | 253 µs; lần rút đầu mơ hồ theo cạnh tắt |

    - 33 kΩ không chọn: theo cạnh tắt, biên thấp nhất chỉ hơn ngưỡng 300 µs 10 µs, và khe xanh lá
      sát ngưỡng. Với 47 kΩ và cuối khung theo
      điểm 3, mốc − cuối khung trung bình 391 µs, thấp nhất 363 µs (lượt reset 185 s,
      2026-12-05).
    - Trước mỗi lượt đo, lượt dò 5 phút phải đạt ở mọi cửa sổ 0,5 s: đủ 3 khe, không có khung
      4 xung (sau bộ lọc xung nhiễu ở điểm 2), khe xanh lá rộng từ 380 µs và không trôi (sửa
      2026-12-06). Độ rộng khe xanh lá đổi mạnh khi 3DU xê dịch: cùng 47 kΩ, sau một lần thay điện trở chỉ còn khoảng 110 µs và
      608 khung 4 xung; ngày 2026-12-06, 3DU chỉ dán băng dính trôi từ 547 xuống 361 µs trong
      khoảng 4 phút. Sau khi ép chặt, 3DU giữ 555–560 µs suốt 5 phút.

#### Việc phải xong trước lượt xác nhận đầu tiên

1. **Script** đọc bản ghi logic analyzer, ghép với bản ghi packet, tính bước 1–5. Viết và test
   xong trước khi xem dữ liệu thật. Đã có `la-sync-v1` (2026-12-05; bản `la-sync-v2` 2026-12-06
   chỉ đổi bước 1), gồm cả A11 và nối chuỗi
   bit 5; chỉ còn thiếu phương án hai màu (điểm 11 của quy tắc cài đặt). Test SYNTHETIC:
   - offset và L đúng đáp án, sai số < 10 µs;
   - dịch toàn bộ ánh xạ ± 1 khung mà giữ nguyên mọi tổng đếm: phép kiểm lần rút đầu bắt được;
   - lệch 1 khung trong 1 s rồi trở lại, trong cùng một cửa sổ 10 s: phép đối chiếu từng lần rút
     bắt được;
   - khung sát biên bất định: lượt ra "không đánh giá được", không tự chọn;
   - thiếu một cạnh D0 thì từ chối ghép.
2. **Lượt thăm dò 2 phút**, không tính vào loạt. Ghi vào báo cáo bring-up. Xong 2026-12-06
   (báo cáo bring-up mục 12.10): hai lượt khởi động nguội, lần rút đầu khớp, gán khung 5012/5012,
   0 gói mất; lượt rút ngắn chứng minh MAX30101 mất điện.
   - Chỉnh R_L và chọn đầu thu.
   - Nhận dạng khe bằng cách đổi tạm dòng LED đỏ.
   - Đo độ rộng và tâm theo màu.
3. **Chạy thử bộ ghi 120 phút** có tải, như ở phần bố trí. Xong 2026-12-06 (báo cáo bring-up mục
   12.11): đạt cả bốn tiêu chí; dẫn tới sửa bước 1 (`la-sync-v2`).

**Giới hạn.**
- Phép đo chỉ cho thời điểm phát sáng tại D1. Thời điểm tích phân hiệu dụng của photodiode
  trong chip và trễ tuyệt đối của 3DU7 không được kiểm độc lập. PAT tuyệt đối vẫn chưa kiểm
  chứng (mục 11.1, 11.6).
- Kết luận về ΔPAT dựa trên giả định trễ của bộ đo không đổi giữa ngày và tải, với gá và R_L cố
  định.
- Cuối khung theo điểm 3 của quy tắc cài đặt dựa trên độ rộng `LED_PW` của datasheet và giả định
  trễ cạnh bật của 3DU nhỏ. Hai giá trị này chưa đo bằng đầu thu nhanh độc lập; với 10 kΩ khe
  IR rộng khoảng 455 µs, nên độ rộng thật không quá giá trị đó.
