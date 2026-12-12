# Kế hoạch Tuần 12 — hoàn tất G2 trên bàn, gửi đơn CAS-BP, Cổng A

> Tuần 12 là 07/12–13/12/2026. Mốc chi phối: **G2 trên bàn 13/12** (lùi từ 06/12, chốt 2026-12-06;
> hạn cuối giữ 27/12), **đơn CAS-BP gửi trước 11/12** và **Cổng A (Aurora-BP) ngày 11/12**
> ([kế hoạch bài 1](PAPER1_PUBLIC_DATA_16W.md), giai đoạn 0–1).
>
> Thứ tự ưu tiên: (1) thầy duyệt, ký và gửi đơn CAS-BP; (2) G2 trên bàn; (3) Cổng A; (4) bắt đầu SAP
> bài 1. Nếu thiếu thời gian, đọc toàn văn và tách tài liệu câu hỏi nghiên cứu lùi sang Tuần 13; SAP
> bài 1 vẫn phải có khung trước 13/12 để kịp Cổng B (27/12).

## Mục tiêu và ranh giới

- **G2 trên bàn theo đúng sửa đổi 2026-12-06** ([kế hoạch đo đồng bộ](../../hardware/test_reports/sync_10min_test_plan.md)
  mục 9 và 11.9): lượt chọn trục ECG chạy **trước** khi xem A3 hay offset của các lượt ngày 2; ứng
  viên và thứ tự đã cố định; không chọn theo A4–A6 hay A11.
- **Firmware giữ bản đóng băng `d4da796`**, chỉ nạp đúng file đã lưu.
- **Bài 1:** chưa tải Aurora-BP khi thầy chưa đồng ý chịu trách nhiệm DUA (tải là chấp nhận DUA). Trước
  Cổng B chỉ dùng tài liệu, cấu trúc file và tín hiệu không kèm huyết áp; code đọc dữ liệu phải có chế
  độ che nhãn.
- Hai nghiên cứu không trộn dữ liệu (DUA Aurora-BP ii.b cấm kết hợp với nguồn khác).

| Hạng mục | Trạng thái đầu Tuần 12 |
| --- | --- |
| Đo đồng bộ | Lượt thăm dò và chạy thử bộ ghi 120 phút đạt; loạt xác nhận ngày 1: 5/5 lượt đạt; A6 chạy pin 72 phút "không đánh giá được" (A3 ECG 469 µs, 1 xung rung D1). Trục ECG đổi sang theo đoạn, chưa chọn ([báo cáo bring-up](../../hardware/test_reports/2026-11-20_v1_bringup.md) mục 12.10–12.13) |
| Dải ADC, firmware | Chốt tạm 16 384 nA (03/12); firmware đóng băng `d4da796` |
| Bo cổ tay | Một lớp băng cách điện; LA dời lên cẳng tay; chưa kiểm ba vạch dây |
| BU mục 8 | Còn thông mạch cáp, dòng 5 V (chưa có USB tester), sườn SCL/SCK, `PPG_RDY` ba khe, che sáng |
| Máy đo huyết áp | Chưa ghi model |
| CAS-BP | Bản nháp đơn và đề cương có; chờ thầy duyệt, chưa gửi |
| Aurora-BP | Đã đọc toàn văn DUA (06/12); chưa tải |

## Phân công và tiêu chí kiểm tra

| Phụ trách | Việc | Đầu ra và nghiệm thu |
| --- | --- | --- |
| Huy | **Email báo thầy** (thứ Hai 07/12) nếu chưa gửi: hướng hai bài; xin thầy đứng tên PI đơn CAS-BP, chịu trách nhiệm DUA Aurora-BP; kèm tóm tắt DUA gốc (không chữ ký, tải là chấp nhận, cấm kết hợp nguồn) | Email đã gửi; trả lời của thầy lưu lại. **Thầy đã nhận trách nhiệm DUA Aurora-BP** (ghi nhận 08/12) |
| Thầy, Huy | **Đơn CAS-BP:** thầy duyệt đề cương, điền thông tin PI, ký; Huy, Linh, Đức Anh ký phần người cùng nghiên cứu; gửi từ email cơ quan; xin văn bản miễn xét duyệt (không chờ văn bản để gửi) | Đơn đã gửi **trước 11/12**; ngày gửi ghi vào [hồ sơ CAS-BP](../literature/cas_bp_access_request.md). **Đã gửi 07/12** tới địa chỉ UESTC (địa chỉ SIAT bị khóa) |
| Linh | Review chéo bản nháp đơn và đề cương CAS-BP trước khi gửi thầy ký | Nhận xét ghi lại, sửa trước 09/12 |
| Đức&nbsp;Anh, Huy | **Lượt chọn trục ECG:** khởi động nguội (rút USB ≥ 5 phút), laptop chạy pin, logger ≥ 2 400 s; chỉ chấm mốc ECG bằng `scripts/select_ecg_timebase.py` | Cặp mô hình được chọn ghi kèm ngày vào kế hoạch đo đồng bộ mục 9 và `device_session_v2.json` |
| Đức&nbsp;Anh, Huy | **Loạt xác nhận ngày 2:** năm lượt 10 phút ở ngày UTC khác ngày 1; phân tích lại ngày 1 bằng cặp được chọn (báo kèm kết quả theo cặp cũ); chấm A5 trên 10 lượt | Bảng 10 lượt và A5 trong báo cáo bring-up |
| Đức&nbsp;Anh, Huy | **Chạy lại A6** (kẹp chặt 3DU, cố định dây D1, kiểm quang 5 phút, rút bo ≥ 5 phút, chạy pin) và **lượt A11 chạy pin** | A6, A11 chấm theo tiêu chí; báo thời gian từ lúc cắm USB tới sự kiện mã 3 đầu tiên. **G2 trên bàn đạt, chốt 2026-12-10:** trục ECG 300 s chọn 07/12; ngày 2, A5, A6, A11 đạt 08/12; A1–A6, A9, A10, A11 cùng đạt, A8 không đánh giá được ([kế hoạch đo đồng bộ](../../hardware/test_reports/sync_10min_test_plan.md)) |
| Đức&nbsp;Anh, Huy | **Cách điện bo cổ tay:** hai lớp băng phủ kín mặt áp da và viền mép bo, chừa cửa sổ cảm biến; đo bằng đồng hồ giữa mối hàn và mặt ngoài lớp phủ | ECG ổn ở cả ba vạch dây (chuẩn, siết, nới) sau 60 s ổn định; ảnh và số đo trong báo cáo bring-up. **Đóng 2026-12-08: cách điện đủ**, theo lần chạy 5 ngày 03/12 (C1, C3, C4 hợp lệ ngay lần đầu ở 8 192 và 16 384 nA sau khi dán thêm băng dày; [báo cáo bring-up](../../hardware/test_reports/2026-11-20_v1_bringup.md) mục 12.9) |
| Đức&nbsp;Anh | Việc còn lại của BU mục 8 (thông mạch cáp, dòng 5 V và khởi động, sườn SCL/SCK, `PPG_RDY` ba khe, che sáng); mua hoặc mượn USB tester | Số đo trong báo cáo bring-up; phần chưa làm ghi lý do. **Chốt 2026-12-10:** chỉ giữ bước 10 (nhiễu đèn, thử che sáng), **xong 2026-12-11, đạt** (bring-up mục 12.20); bước 1, 2, 4–5, 8 và đối chiếu sai số tốc độ bỏ, không cần USB tester; `PPG_RDY` ba khe đã đo (mục 12.7); lý do ở [báo cáo bring-up](../../hardware/test_reports/2026-11-20_v1_bringup.md) mục 16 |
| Đức&nbsp;Anh, Huy | **Máy đo huyết áp:** model có validation đã công bố, đủ cỡ vòng bít, độ lặp lại tốt (SAP v1 mục 13 điểm 14); kiểm vận hành cùng ứng dụng buổi đo | Tên model ghi kèm ngày |
| Linh | **Aurora-BP (sau khi thầy đồng ý):** Linh và Huy mỗi người tự tải; kiểm kê file, hash; đếm số cặp dùng được, ước lượng công sức (trần 120 giờ) **không mở cột huyết áp** | Bảng đối sánh và số cặp trước 11/12. **08/12:** Huy đã tải bản thứ nhất (md5 khớp), kiểm kê SHA-256, rút nhóm phát triển, đếm cặp (dao động kế tay trên đùi 224 người qua ngưỡng chất lượng, 501 theo cấu trúc file), dự báo công sức 108 giờ; bảng đối sánh biến cập nhật ([kế hoạch bài 1](PAPER1_PUBLIC_DATA_16W.md) mục 7.4). Còn: Linh review script đếm, đối chiếu từng quy tắc với SAP mục 3.2, nhận xét ghi lại (sửa 2026-12-10: bỏ bản tải thứ hai, khớp SHA-256 và đếm độc lập; Linh tải khi bắt đầu làm với dữ liệu). **Xong, ghi 2026-12-13:** Linh đã review script đếm, không có lỗi cần sửa |
| Cả nhóm | **Cổng A (11/12):** đi tiếp hay dừng Aurora-BP theo điều kiện ở kế hoạch bài 1 mục 5 | Quyết định ghi kèm ngày. **Tiêu chí chốt 08/12:** đi tiếp có điều kiện, ngưỡng ≥ 200 người, không gộp hai giao thức, mốc tay trên đùi (kế hoạch bài 1 mục 7.4). **Cổng A đạt, ghi 2026-12-13** |
| Huy | Mã hóa bản Aurora-BP đã tải (đang ở ổ chưa mã hóa, lệch kế hoạch bài 1 mục 7.1) | Xong trước khi đọc dạng sóng; ghi ngày. **Xong 2026-12-10:** ổ chứa VeraCrypt `D:\datasets\aurora_bp.hc`, SHA-256 17/17 file khớp ([kế hoạch bài 1](PAPER1_PUBLIC_DATA_16W.md) mục 7.1) |
| Huy | **SAP bài 1, khung:** estimand, nhãn, mốc hiệu chuẩn, tập đánh giá, mô hình, đối chứng, đa kiểm định (kế hoạch bài 1, giai đoạn 1) | Bản khung có commit trước 13/12 |
| Huy | Báo cáo Tuần 12 | Có commit |
| Huy (nếu còn thời gian) | Đọc toàn văn bài gốc CAS-BP (Hình 5, Hình 8, Bảng V), N44 phần sau Bảng 3, N46; tách tài liệu câu hỏi nghiên cứu thành bài 1 và bài 2 | Bảng so thiết kế bài 1 với N6, S4, N19, N43, N44; nếu chưa xong chuyển Tuần 13. **Xong 2026-12-11:** bảng ở [câu hỏi nghiên cứu bài 1](../research_questions_paper1.md) mục 4; tài liệu câu hỏi nghiên cứu đã tách, [v0.4](../research_questions_v0.1.md) giữ cho bài 2. Cùng ngày tra IEEE Xplore bốn truy vấn; trong tiêu đề và abstract đã xem chưa thấy mô tả phép so của RQ-A. Còn mở: các bài chỉ đọc abstract ([câu hỏi nghiên cứu bài 1](../research_questions_paper1.md) mục 7); Bảng S10 của N44 chưa xem được; N20 chưa tìm được bản mở, chưa loại trừ được |

## Phụ thuộc giữa các việc

- **Lượt chọn trục ECG → phân tích ngày 2, A5, A6, A11.** Ngày 2 chạy trước lượt chọn thì chỉ xem chất
  lượng ghi (gói mất, logic analyzer), không xem A3 hay offset cho tới khi chọn xong.
- **G2 đạt → bản nghiên cứu vào danh sách `builds` của ứng dụng buổi đo.** Cả hai ứng viên trục ECG trượt
  thì cấu hình FIFO không đạt, theo nhánh kế hoạch đo đồng bộ mục 11.8.
- **G2 trượt qua 13/12:** báo ngay, nhắm hạn cuối 27/12; SAP bài 1 khi đó được lùi tới 03/01, các cổng
  sau giữ nguyên.
- **Tải Aurora-BP:** thầy đã nhận trách nhiệm DUA (ghi nhận 2026-12-08), nên tải và đếm số cặp được
  làm ngay, trước Cổng A 11/12. Bản thứ nhất xong 08/12; Cổng A chỉ ghi đạt khi Linh đã review script
  đếm (sửa 2026-12-10; không cần bản tải thứ hai).

## Bàn giao và review chéo

1. Mỗi bàn giao kèm commit hoặc PR và người review.
2. Quyết định trong tuần ghi vào tài liệu tương ứng kèm ngày, trước khi xem kết quả.
3. Review chéo: Linh đọc bản nháp đơn CAS-BP và khung SAP bài 1; Huy review số đo bo cổ tay, kết quả
   đo đồng bộ và bảng số cặp Aurora-BP.
4. Trước khi merge: `ruff check .`, `pytest -q`, `python scripts/check_environment.py`,
   `python -m pip check`.
5. **Mốc đóng tuần:** G2 trên bàn đạt (A1–A11 theo kế hoạch đo đồng bộ) hoặc có ngày mới trong hạn
   27/12; đơn CAS-BP đã gửi; Cổng A đã quyết; bo cổ tay cách điện, ECG ổn ở ba vạch dây; có tên model máy
   đo huyết áp; có khung SAP bài 1. Phần nào chưa đạt ghi người xử lý và tuần chuyển sang.
