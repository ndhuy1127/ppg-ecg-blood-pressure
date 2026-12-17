# Báo cáo tiến độ Tuần 10

## 1. Tóm tắt công việc của tuần (mục tiêu)

Theo [kế hoạch Tuần 10](../../../docs/plans/WEEK_10.md) (23/11–29/11/2026):

1. Chuẩn bị G2 trên bàn: hàn bo cổ tay, rõ nguồn breakout MAX30001, mạch chia áp cho xung kích thích,
   dụng cụ (máy hàn, oscilloscope, USB tester).
2. Chuẩn bị quyết C2 (đo lặp cuff) và M6 trước ngày 04/12.
3. Máy đo huyết áp đúng model có validation.
4. Aurora-BP: bảng đối sánh biến, đếm số cặp, ước lượng công sức trước ngày 11/12.

Ngày 2026-11-25 bỏ khỏi tuần: hồ sơ đạo đức, hỏi hội đồng, đo dòng rò, tìm 2 người trực. Ngày
2026-11-26 bỏ đầu chuyển ECG. Có một lần thử kỹ thuật ECG trên một thành viên nhóm (24/11) và các lần
thử dải ADC ở cổ tay (29/11); không đo huyết áp.

## 2. Thành viên phụ trách và phân công công việc

| Thành viên | Công việc Tuần 10 |
| --- | --- |
| Đức Anh | MAX30001 (mốc FIFO với INT2B tắt, bản `SAMP` trên bàn, nguồn breakout); hàn bo cổ tay và BU mục 8; dụng cụ; mạch chia áp; M6 trên bàn; máy đo huyết áp |
| Linh | Aurora-BP: đếm số cặp, ước lượng công sức |
| Huy | Phương án C2; theo dõi hãng về MAX30001; phát hiện tuột điện cực ECG; ứng dụng buổi đo; trục thời gian PPG; báo cáo Tuần 9; kế hoạch Tuần 11 |

## 3. Tóm tắt công việc đã hoàn thành của từng người

### Đức Anh

- **Mốc FIFO với INT2B tắt** (f0b5d37, 7a67387, 2026-11-23): chạy lại hai lượt dài, A2, A3, A10 đạt,
  mốc ECG lệch theo tải +0,1 µs. Thử sạc/chạy pin ba khối A/B/A: số đợt `PLLINT` như nhau (khoảng
  100 đợt/s), sạc laptop không phải nguồn của phần `PLLINT` ngẫu nhiên.
- **Bản `SAMP` trên bàn và INTB/INT2B nối chung** (744f653, 2026-11-24): env
  `esp32s3_devkitc_ecg_samp_bench`; quy tắc đổi mốc khóa ở kế hoạch đo đồng bộ mục 11.8 (mốc FIFO vẫn
  là mốc chính). Đo thông mạch thấy INTB và INT2B nối chung phía chip; firmware chặn bốn env bật cả hai
  đầu ra ngắt. Lượt 26 phút có lịch tải: 0 lỗi ánh xạ; rung pha theo từng cạnh `SAMP` trong 20 phút
  không quá 0,5 µs.
- **Nguồn breakout MAX30001 v2** (744f653, f117b61, 2026-11-24): I/O 3,3 V; có ổn áp 1,8 V, nhiều khả
  năng cấp AVDD/DVDD (chưa lần tới chân chip). Hãng chưa trả lời issue; nhóm đi tiếp với kết quả đo này.
- **Bỏ đầu chuyển ECG** (b1a43e1, 2026-11-26): cáp điện cực cắm thẳng vào breakout; cập nhật đề xuất
  bo mạch A.2 và tài liệu phần cứng.
- **Bo cổ tay qua cáp, ba chip cùng chạy** (b711a8d, 2026-11-26): hàn header MAX30101 và BMI270, không
  sửa module. MAX30101, MAX30001, BMI270 cùng khởi động; ECG 512,001 sps, PPG 199,94 sps, IMU
  100,69 Hz; dấu trục BMI270 đúng; lượt 20 phút không mất packet sau khi logger mở cổng.
- **Dụng cụ** (2026-11-27): có máy hàn và oscilloscope; chưa có USB tester.
- **VLED+ và 3V3 tại module, độ rộng xung** (940abf4, 2026-11-27): nguồn LED và 3V3 tại M1 đạt ở LED
  `0x7F`; theo luật viết trước 2026-10-29, **chốt độ rộng xung 411 µs**.
- **Thử dải ADC ở cổ tay, lần 1–3** (2026-11-29, ghi ở báo cáo bring-up mục 12.9): tiêu chí và thứ tự
  bốc thăm ghi trước bản ghi đầu tiên. Lần 1–2 đeo nhầm tay, không dùng; lần 3 dải 4 096 nA chưa xác
  định vì mất ECG hai lần (mối hàn ở mặt áp da chạm da). Chưa đo 8 192 và 16 384 nA.

### Linh

- **Aurora-BP:** chưa tải dữ liệu nên chưa đếm được số cặp. Việc tải chờ thầy đồng ý chịu trách nhiệm
  DUA ([kế hoạch bài 1](../../../docs/plans/PAPER1_PUBLIC_DATA_16W.md) mục 7.1). Bảng đối sánh biến từ
  các trang công khai đã có (c1db33e, 2026-11-26; báo ở Tuần 9).

### Huy

- **Phát hiện tuột điện cực ECG từ tín hiệu** (f117b61, 2026-11-24): ECG đầu tiên trên một thành viên
  nhóm, QRS 1,08 mV, 76 nhịp/phút. Cờ lead-off của chip không dùng được ở ±400 lẫn ±500 mV, nên
  `device-features-v3` bỏ bit 2: cửa sổ có mẫu ECG thô |giá trị| ≥ 35 mV, tính cả 30 s sau đó, thì
  không tính PAT. Test SYNTHETIC cho ngưỡng, biên, khoảng giữ.
- **Định nghĩa chân sóng PPG cho dữ liệu thiết bị** (6cdca9f, 2026-11-26): commit phần đã báo ở
  Tuần 9 (`device-foot-v1`, hình ví dụ các trường hợp khó).
- **Trang xem trực tiếp** (1cab948, 2026-11-26): ECG, PPG, IMU qua Web Serial, gửi mã LED.
- **Bản chẩn đoán mốc PPG theo cạnh `PPG_RDY`** (e7c572d, b711a8d, 2026-11-27): đo đồng hồ MAX30101
  và trễ đọc; chỉ dùng trên bàn. **Chốt 2026-11-26 trục thời gian:** PPG theo đoạn 10 s, ECG đường
  thẳng; cài vào ingest và phân tích đồng bộ (c129cf5, 2026-11-29, `device-session-v2`).
- **Ứng dụng buổi đo** (04277e3, 1258bf2, 0fe0e33, e35208a, 2026-11-27): đặc tả `session-app-v0`
  chốt 2026-11-27 (một nhãn mỗi vị trí, đo lại chỉ ở M0, sao lưu sau mỗi buổi); lõi quản lý lượt cuff,
  đếm lần bơm, ngưỡng an toàn; màn hình Ghi.
- **RQ1 và nhãn cuff** (f2c54ae, 15e680c, 2026-11-27): người đạt chuẩn khi phiên 1 và phiên 2 cùng
  đạt; `cuff-log-v2` một nhãn mỗi vị trí, đo lại chỉ M0; bảng xét duyệt phiên áp trước phân tích;
  `session_index.json` mỗi buổi.
- **Logger** (e6f50c3, 00491df, 2026-11-27): dừng bằng `--stop-file`, ghi `raw.bin` sau mỗi chunk; nén
  bốn bảng CSV lớn (bản ghi 21 phút từ 134,6 MB còn 33,7 MB), ingest đọc cả hai dạng.
- **Phương án C2:** chuẩn bị các phương án đo lặp cuff (đo hai lần ở M1, M2; thêm một lần ở mỗi pha;
  lặp chu kỳ nghiệm pháp), quyết ở Tuần 11.
- **Báo cáo Tuần 9, kế hoạch Tuần 10 sửa và kế hoạch Tuần 11** (db3b5d7, 2026-11-26; 5ec2f7b,
  2026-12-01). Tài liệu chỉ ghi ngày chốt (352998a, 2026-11-29).

## 4. Danh mục sản phẩm đầu ra và đường dẫn

| STT | Sản phẩm | Người làm | Đường dẫn |
| --- | --- | --- | --- |
| 1 | Báo cáo bring-up: mốc FIFO INT2B tắt, `SAMP` trên bàn, nguồn breakout, ECG trên người, bo cổ tay, VLED+, dải ADC lần 1–3 | Đức Anh | [2026-11-20_v1_bringup.md](../../../hardware/test_reports/2026-11-20_v1_bringup.md) mục 9.5–9.10, 12.1–12.9 |
| 2 | Firmware: env `SAMP` trên bàn, chặn hai đầu ra ngắt, đo rung pha `SAMP` | Đức Anh | [firmware/README.md](../../../firmware/README.md), [platformio.ini](../../../firmware/platformio.ini) |
| 3 | Bỏ đầu chuyển ECG | Đức Anh | [custom_board_proposal.md](../../../configs/hardware/custom_board_proposal.md) A.2 |
| 4 | Phát hiện tuột điện cực từ tín hiệu (`device-features-v3`) | Huy | [sync_10min_test_plan.md](../../../hardware/test_reports/sync_10min_test_plan.md) mục 11.4, [features.py](../../../software/device/features.py) |
| 5 | Định nghĩa chân sóng `device-foot-v1` | Huy | [device_ppg_foot_definition_v1.md](../../../docs/protocol/device_ppg_foot_definition_v1.md) |
| 6 | Trục thời gian ECG đường thẳng, PPG đoạn 10 s (`device-session-v2`) | Huy | [sync_10min_test_plan.md](../../../hardware/test_reports/sync_10min_test_plan.md) mục 9, [session_ingest.py](../../../software/device/session_ingest.py), [device_session_v2.json](../../../configs/data/device_session_v2.json) |
| 7 | Ứng dụng buổi đo `session-app-v0` | Huy | [session_app_spec_v0.md](../../../docs/protocol/session_app_spec_v0.md), [session_app.py](../../../scripts/session_app.py) |
| 8 | RQ1 hai phiên, `cuff-log-v2`, xét duyệt phiên | Huy | [sap_v1.md](../../../docs/protocol/sap_v1.md) mục 2, 3, 13 |
| 9 | Logger dừng bằng file, nén bảng | Huy | [packet_logger.md](../../../docs/protocol/packet_logger.md), [data_convention.md](../../../docs/data_convention.md) mục 3 |
| 10 | Báo cáo Tuần 9, kế hoạch Tuần 10, 11 | Huy | [week_09](../week_09/README.md), [WEEK_10.md](../../../docs/plans/WEEK_10.md), [WEEK_11.md](../../../docs/plans/WEEK_11.md) |

## 5. Tóm tắt các nội dung chuyên môn chính

### 5.1. ECG trên người và tuột điện cực

Lần ghi đầu (24/11) không thấy QRS; sau khi kiểm phích và điện cực thì thấy rõ QRS và sóng T, nhiễu
đẳng điện khoảng 8 µV, 50 Hz trên tín hiệu thô 1,0 mV rms. Cờ lead-off của MAX30001 trên breakout v2
không dùng được (VMID khoảng 1,05–1,10 V không khớp công thức), nên tuột điện cực được phát hiện từ biên
độ tín hiệu: lúc tháo dây đo được khoảng 41 mV, ECG và nhiễu cử động dưới 10 mV, ngưỡng 35 mV (70 %
thang ±50 mV).

### 5.2. Trục thời gian PPG

Mốc theo cạnh `PPG_RDY` cho thấy trễ đọc gần như không đổi, còn nhịp ra mẫu của MAX30101 trôi so với
ESP32 (−1 075 ppm trong lượt 20 phút, −794 → −1 171 ppm theo từng phút; lượt trước −846 ppm). Một đường
thẳng cho phần dư khoảng 10 ms. Theo quy tắc chọn duyệt trước lượt này, chốt 2026-11-26: PPG khớp theo
đoạn 10 s (ba khe dùng chung một trục), ECG giữ đường thẳng; quy tắc cắt và gộp cho khoảng trống mốc
đầu bản ghi chốt 2026-11-27.

### 5.3. Bo cổ tay

Ba chip chạy cùng nhau qua cáp; VLED+ và 3V3 đạt. Lỗi lớn nhất tuần: mối hàn ở mặt áp da chạm da làm mất
ECG khi đeo (29/11). Đây cũng là lỗi an toàn; mặt áp da phải cách điện kín trước mọi lượt đeo.

## 6. Kết quả kiểm tra kỹ thuật

Không chạy lại kiểm tra toàn repo riêng cho Tuần 10; lần chạy ở báo cáo Tuần 11 bao gồm mọi commit
của Tuần 10.

| Hạng mục | Kết quả |
| --- | --- |
| Mốc FIFO INT2B tắt, hai lượt dài | A2, A3, A10 đạt; lệch theo tải +0,1 µs |
| Bản `SAMP` trên bàn, 26 phút có tải | 0 lỗi ánh xạ; rung pha ≤ 0,5 µs |
| ECG trên người (lần 2) | QRS 1,08 mV, nhiễu đẳng điện khoảng 8 µV |
| Bo cổ tay, ba chip, 20 phút | Không mất packet sau khi mở cổng; kiểm tốc độ ECG 125 cửa sổ 0 lỗi |
| VLED+, 3V3 tại M1 | Đạt; độ rộng xung chốt 411 µs |
| Dải ADC ở cổ tay | Chưa xác định (lần 1–3) |

## 7. Mốc đóng Tuần 10 và việc chuyển sang Tuần 11

Đánh giá theo mục "Mốc đóng tuần" của [kế hoạch Tuần 10](../../../docs/plans/WEEK_10.md).

| Mốc | Trạng thái | Người xử lý | Chuyển sang |
| --- | --- | --- | --- |
| Phương án C2 và mô tả M6 sẵn để quyết 04/12 | **Đạt phần C2.** M6 chưa có thiết bị đo lực, quy trình và lần thử trên bàn | Huy, Đức Anh | Tuần 11: quyết C2 và M6 (xong 03/12) |
| Tên model máy đo huyết áp | **Chưa** | Đức Anh, Huy | Tuần 11 |
| Quyết định về MAX30001 ghi kèm ngày | **Đạt:** đi tiếp với nguồn đo được (24/11), mốc FIFO, `SAMP` chỉ là công cụ trên bàn | Đức Anh | — |
| Bo cổ tay đã hàn, số đo BU mục 8 | **Đạt phần lớn:** hàn xong, ba chip chạy, VLED+ đạt. Còn thông mạch cáp, dòng 5 V (chưa có USB tester), sườn SCL/SCK, che sáng | Đức Anh | Tuần 11 |
| Mạch chia áp kích thích | **Chưa** | Đức Anh | Tuần 11 |
| Bảng đối sánh biến Aurora-BP | **Đạt phần từ tài liệu công khai.** Số cặp chờ tải dữ liệu | Linh | Tuần 12 (sau khi thầy đồng ý) |

**Đường găng** Tuần 11 là G2 trên bàn (06/12): cách điện bo cổ tay → dải ADC → đóng băng firmware →
đo đồng bộ.
