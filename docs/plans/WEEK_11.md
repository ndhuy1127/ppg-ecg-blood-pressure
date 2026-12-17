# Kế hoạch Tuần 11 — G2 trên bàn, khởi động bài 1 trên dữ liệu công khai

> Tuần 11 là 30/11–06/12/2026. Mốc chi phối: **G2 trên bàn 06/12** (muộn nhất 27/12). Các mốc
> ngay sau: quyết C2 và M6 ngày 04/12; Cổng A (đi tiếp hay dừng Aurora-BP) và hạn gửi đơn CAS-BP
> ngày 11/12 ([kế hoạch bài 1](PAPER1_PUBLIC_DATA_16W.md), giai đoạn 0).
>
> Thứ tự ưu tiên: (1) G2 trên bàn; (2) báo thầy hướng hai bài và xin thầy đứng tên PI đơn
> CAS-BP. Nếu thiếu thời gian, các việc đọc toàn văn và tách tài liệu câu hỏi nghiên cứu lùi sang
> Tuần 12; chưa viết SAP bài 1 trong tuần này.

## Mục tiêu và ranh giới

- **Đường găng là G2 trên bàn:** bring-up xong, đồng bộ 10 phút, chạy liên tục 120 phút
  ([kế hoạch đo đồng bộ](../../hardware/test_reports/sync_10min_test_plan.md)).
- **Cách điện kín bo cổ tay trước mọi lượt đeo:** mối hàn ở mặt áp da chạm da làm mất ECG cả buổi
  29/11; đây cũng là lỗi an toàn.
- **Dải ADC chọn theo tiêu chí ghi trước** (thứ tự bốc thăm 4 096 → 8 192 → 16 384 nA, lặp lại
  dải đầu ở cuối); không đổi tiêu chí sau khi xem tín hiệu.
- **Bài 1 tuần này chỉ làm thủ tục và định vị:** chưa tải Aurora-BP (tải là chấp nhận DUA) trước
  khi thầy đồng ý chịu trách nhiệm DUA; không mở biến huyết áp của bộ nào trước khi SAP bài 1
  được khóa.
- Hai nghiên cứu không trộn dữ liệu: dữ liệu Aurora-BP, CAS-BP và dữ liệu thiết bị nằm ở thư mục,
  config và lượt chạy riêng.

| Hạng mục | Trạng thái đầu Tuần 11 |
| --- | --- |
| Bo cổ tay | Ba chip chạy qua cáp, trục BMI270 đúng (26/11); VLED+ và 3V3 đạt, độ rộng xung chốt 411 µs (27/11) ([báo cáo bring-up](../../hardware/test_reports/2026-11-20_v1_bringup.md) mục 12) |
| Dải ADC ở cổ tay | Chưa xong (29/11): lần 1–2 đeo nhầm tay, không dùng; lần 3 dải 4 096 nA chưa xác định vì mất ECG hai lần; chưa đo 8 192 và 16 384 nA. Cờ build chọn dải và script thử chưa commit |
| MAX30001 | Mốc đọc FIFO đạt A2, A3, A10; `SAMP` là công cụ trên bàn; phát hiện tuột điện cực từ tín hiệu (`device-features-v3`). Còn: phép đo có kích thích (A8, A11) cần mạch chia áp |
| Dụng cụ | Có oscilloscope và máy hàn (dùng 27/11). Chưa có USB tester; chưa ghi model máy đo huyết áp |
| Ứng dụng buổi đo | `session-app-v0` có màn hình Ghi; một nhãn mỗi vị trí, đo lại chỉ ở M0 (chốt 27/11) |
| C2 và M6 | Trần δ và điều kiện để M6 vào endpoint chính đã chốt 19/11 ([SAP v1](../protocol/sap_v1.md) mục 13); còn quyết có đo lặp cuff và có M6 hay không, hạn 04/12 |
| Bài 1 | Đã định vị lại câu hỏi nghiên cứu và có kế hoạch 16 tuần (01/12); chưa báo thầy, chưa có đơn CAS-BP |

## Phân công và tiêu chí kiểm tra

| Phụ trách | Việc | Đầu ra và nghiệm thu |
| --- | --- | --- |
| Đức&nbsp;Anh, Huy | **Cách điện bo cổ tay:** hai lớp băng cách điện phủ kín mặt MAX30101 và viền mép bo, chừa cửa sổ cảm biến; kiểm bằng đồng hồ đo giữa mối hàn và mặt ngoài lớp phủ; điện cực mới | ECG ổn ở cả ba vạch dây (chuẩn, siết, nới); ảnh lớp phủ và số đo ghi vào báo cáo bring-up |
| Huy | **Lần thử dải ADC thứ 4** theo tiêu chí ghi trước, đủ ba dải và lần lặp cuối; bản ghi có tháo và đeo lại | Dải chọn ghi kèm ngày vào báo cáo bring-up mục 12.9 và protocol; commit cờ build và script thử |
| Đức&nbsp;Anh | **Mạch chia áp** cho xung kích thích (kế hoạch đo đồng bộ mục 3) | Giá trị điện trở thực tế, biên độ đo bằng oscilloscope |
| Đức&nbsp;Anh, Huy | **Đồng bộ 10 phút** có kích thích (A11; A8 bằng bản `SAMP` trên bàn), rồi **chạy liên tục 120 phút** với firmware đã đóng băng dải ADC | Bản ghi, SHA-256 `raw.bin`, kết quả `analyze_sync` theo tiêu chí của kế hoạch đo đồng bộ |
| Đức&nbsp;Anh | Việc còn lại của BU mục 8: thông mạch cáp, dòng 5 V và dòng khởi động (cần USB tester), sườn SCL/SCK, `PPG_RDY` ba khe; thử che sáng cho nhiễu khoảng 100 Hz | Số đo ghi vào báo cáo bring-up; phần chưa làm ghi lý do |
| Đức&nbsp;Anh, Huy | **Máy đo huyết áp:** đúng model có validation đã công bố, đủ cỡ vòng bít; kiểm vận hành cùng ứng dụng buổi đo | Tên model ghi kèm ngày |
| Huy | **Quyết C2 và M6 (04/12):** đo lặp cuff hay không, có M6 hay không, dựa trên SAP v1 mục 9 kết quả 11 và quy tắc R1–R4 | **Xong 03/12** (SAP v1 mục 13 điểm 18–19): không thêm lần bơm cuff; M6 theo phương án (b). Báo thầy kèm rủi ro P(kết luận chính) 0,19 / 0,10 khi không có M6 |
| Huy | **Email báo thầy** (đầu tuần): hướng hai bài (bài 1 dữ liệu công khai, bài 2 thiết bị nhóm); nhóm chỉ dùng phần VitalDB của PulseDB; xin thầy đứng tên PI đơn CAS-BP và chịu trách nhiệm DUA Aurora-BP | Email đã gửi; trả lời của thầy lưu lại |
| Huy | **Bản nháp đơn CAS-BP và đề cương 2–3 trang:** RQ-A, RQ-B và mọi phân tích phụ ở kế hoạch bài 1 mục 1, cách lưu trữ, danh sách người được truy cập (thầy, Huy, Linh, Đức Anh) | Bản nháp gửi thầy trước 06/12 |
| Linh, Huy | **Đọc DUA gốc Aurora-BP:** cấm kết hợp nguồn, cấm phần mềm chẩn đoán, điều khoản đạo đức; lập bảng đối sánh biến từ tài liệu mô tả, chưa tải dữ liệu | Ghi chú điều khoản và bảng biến trong [ghi chép Aurora-BP](../literature/aurora_bp_access_and_variables.md) |
| Huy | Báo cáo Tuần 10 (`reports/weekly/week_10/README.md`) | Có commit |
| Huy (nếu còn thời gian) | Đọc toàn văn bài gốc CAS-BP (Hình 5, Hình 8, Bảng V), N44 phần sau Bảng 3, N46 | Bảng so thiết kế bài 1 với N6, S4, N19, N43, N44; nếu chưa xong chuyển Tuần 12 |

## Phụ thuộc giữa các việc

- **Cách điện → dải ADC → đóng băng firmware → chạy 120 phút.** Chưa có ECG ổn khi đeo thì không
  chọn được dải, và chưa chọn dải thì bản ghi 120 phút không dùng làm G2.
- **Đồng bộ 10 phút cần mạch chia áp.** Chưa có mạch thì chỉ chạy được lượt dài không kích thích.
- **Ngày 04/12 xét lại mốc G2:** nếu ECG khi đeo chưa ổn hoặc chưa có mạch chia áp, báo G2 lùi,
  nhắm muộn nhất 27/12; SAP bài 1 khi đó được lùi tới 03/01 theo kế hoạch bài 1, các cổng sau
  giữ nguyên.
- **Đơn CAS-BP cần thầy đồng ý đứng tên PI** trước khi gửi từ email cơ quan trong Tuần 12 (hạn
  11/12). Email cho thầy phải đi đầu tuần.
- Tải Aurora-BP và đếm số cặp (Tuần 12, Linh) chờ thầy đồng ý chịu trách nhiệm DUA.

## Bàn giao và review chéo

1. Mỗi bàn giao kèm commit hoặc PR và người review.
2. Quyết định trong tuần ghi vào tài liệu tương ứng kèm ngày, trước khi xem kết quả.
3. Review chéo: Linh đọc bản nháp đơn và đề cương CAS-BP; Huy review số đo bo cổ tay, mạch chia
   áp và bảng biến Aurora-BP.
4. Trước khi merge: `ruff check .`, `pytest -q`, `python scripts/check_environment.py`,
   `python -m pip check`.
5. **Mốc đóng tuần:** bo cổ tay cách điện, ECG ổn khi đeo; dải ADC đã chọn và firmware đóng băng;
   G2 đạt hoặc có ngày lùi ghi rõ; C2 và M6 đã quyết; email đã gửi thầy và có bản nháp đơn CAS-BP;
   ghi chú DUA Aurora-BP. Phần nào chưa đạt ghi người xử lý và tuần chuyển sang.
