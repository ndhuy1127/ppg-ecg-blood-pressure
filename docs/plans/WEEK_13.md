# Kế hoạch Tuần 13 — SAP bài 1 và foot v1 trước Cổng B, đường xử lý có che nhãn

> Tuần 13 là 14/12–20/12/2026. Mốc chi phối: **Cổng B của bài 1 ngày 27/12** (khóa SAP bài 1, đăng ký
> OSF, định nghĩa foot v1 và quy trình chỉnh trên nhóm phát triển đã khóa, sửa 2026-12-13; hạn 25/12), theo [kế hoạch bài 1](PAPER1_PUBLIC_DATA_16W.md) lịch 12
> tuần (chốt 2026-12-13).
>
> Thứ tự ưu tiên: (1) điền các mục "điền trước Cổng B" của SAP bài 1 trên nhóm phát triển; (2) foot
> v1; (3) đọc dữ liệu Aurora-BP có che nhãn và module dùng chung; (4) ghi cổ tay khi đeo dây và máy đo huyết
> áp cho bài 2. Introduction và Related Work của bài 1 viết
> xen, xong muộn nhất Tuần 15.

## Mục tiêu và ranh giới

- **Trước Cổng B** chỉ dùng tài liệu, cấu trúc file và tín hiệu của nhóm phát triển; không đọc giá trị
  huyết áp, `pressure`, `features.tsv`. Bộ đọc chặn theo mã người ([SAP bài 1](../protocol/sap_paper1_v0.md)
  mục 2).
- **Không mở nhãn Aurora-BP khi CAS-BP còn đang làm**; ngày cắt CAS-BP 20/02/2027 (kế hoạch bài 1
  mục 5.1).
- Hai nghiên cứu không trộn dữ liệu (DUA Aurora-BP ii.b, CAS-BP).
- **Firmware giữ bản `d4da796`**, chỉ nạp đúng file đã lưu. Bố trí điện cực theo protocol mục 5.2.

| Hạng mục | Trạng thái đầu Tuần 13 |
| --- | --- |
| G2 trên bàn | Đạt (chốt 2026-12-10); chỉ dùng cho ΔPAT, PAT tuyệt đối chưa kiểm |
| Cổng A (Aurora-BP) | Đạt (Linh review script đếm, ghi 2026-12-13); 224 người ở dòng xác nhận |
| CAS-BP | Đơn gửi 07/12, chờ trả lời |
| SAP bài 1 | Bản khung 08/12, sửa 10/12; còn các mục "điền trước Cổng B" (mục 13) |
| Foot v1 | Bản nháp; mục 2 chốt, mục 3 đã cài, ngưỡng chưa khóa |
| Bước chỉnh LED | Diễn tập 08/12 chạy đúng protocol 6.1 (xanh ngoài khoảng chỉ để mô tả; đỏ và IR không vào khoảng sau sáu lần đo, được khóa và gắn cờ) |
| Ghi trên cổ tay | Lượt 300 s giữ bo bằng tay; lượt diễn tập 08/12 đeo dây velcro, đã phân tích 13/12 nhưng mốc theo kịch bản (bring-up mục 12.21) |
| Máy đo huyết áp | Chưa có model |

## Phân công và tiêu chí kiểm tra

| Phụ trách | Việc | Đầu ra và nghiệm thu |
| --- | --- | --- |
| Huy | **SAP bài 1, mục 13:** cửa sổ Aurora-BP (thời điểm bắt đầu cuff, không chồng lần cuff trước, không chứa lúc đổi tư thế); hướng tín hiệu PPG; bộ lọc, tham số mốc R, khoảng PAT hợp lệ, N_min; chẩn đoán cột `t` và bước nhảy PAT; m_MAD và bốn đặc trưng của endpoint 14; dấu hiệu cuff đo lại; N_train; thiết kế kiểm sai lầm loại I. Chỉ dùng nhóm phát triển | Mỗi mục ghi giá trị kèm ngày; mục chưa chốt được ghi lý do và ngày dự kiến trong Tuần 14. **Ghi 2026-12-13:** đã chốt bộ lọc, mốc R, hướng ECG và PPG, khoảng PAT, N_min, m_MAD, k và s của bước nhảy, dung sai cột `t`, cửa sổ Aurora-BP theo đầu file, N_train, giá trị mô phỏng sai lầm loại I (SAP mục 5, 6, 7). Còn các mục phải đo trên dạng sóng nhóm phát triển (cần mở ổ dữ liệu) và định dạng file đếm, file mức quyết định |
| Huy | **Foot v1 cho bài 1** (SAP bài 1 mục 5, "Quy trình chỉnh", sửa 2026-12-13): ghi trước danh sách tham số chỉnh được, mặc định, lưới, thứ tự ưu tiên, tiêu chí chấp nhận kỹ thuật, cách lấy mẫu nhịp và cách hai người đánh dấu sườn; tạo và hash hai danh sách phần chỉnh/phần giữ lại (seed_tune). Giá trị tham số chọn ở Tuần 15–16, không cần trước Cổng B | Bản đủ mục để duyệt đầu Tuần 14; duyệt muộn nhất **25/12**. **Ghi 2026-12-13:** bảng tham số, sáu cấu hình theo thứ tự, tiêu chí chấp nhận, mẫu nhịp và cách đánh dấu đã ghi (SAP mục 5); còn tạo và hash danh sách (cần ổ dữ liệu) |
| Linh | **Aurora-BP: bộ đọc có che nhãn** (đọc thẳng từ zip), cấu trúc người → lần khám → lần đo, kiểm kê có hash; test dùng giá trị cấm tổng hợp và mã ngoài nhóm phát triển | Module và test có commit; Linh tải bản riêng thẳng vào ổ đã mã hóa khi bắt đầu |
| Huy | **Module dùng chung:** nhãn ΔBP từ cuff, hiệu chuẩn theo người, mô hình, đánh giá; test chặn nạp hai nguồn trong một lần chạy | Bản đầu có test (xong muộn nhất Tuần 15). **Ghi 2026-12-13:** đã có gộp MAE và p-value (`paper1_inference`), chia fold, Ridge, mô hình chỉ ΔPAT, học chéo lồng và chặn hai nguồn (`paper1_models`); còn nhãn ΔBP từ cuff và nối với bộ đọc |
| Huy | **Bộ đọc CAS-BP viết sẵn** theo mô tả định dạng trong bài gốc và tài liệu của bộ dữ liệu; test bằng dữ liệu tổng hợp | Bắt đầu Tuần 14, xong Tuần 16; tuần này chỉ ghi mô tả định dạng cần có |
| Huy, Linh | **Rà soát độc lập SAP bài 1** sau khi điền mục 13 | Nhận xét và bản sửa trong Tuần 14, trước 27/12 |
| Huy | Introduction, Related Work của bài 1 | Bản nháp, muộn nhất Tuần 15 |
| Đức&nbsp;Anh | **Lượt diễn tập 08/12:** ~~phân tích theo từng điều kiện~~ **xong 2026-12-13** (bring-up mục 12.21). ~~Còn: xác nhận lượt đó có đeo dây velcro và các mốc giờ chẵn (15:32–15:37) có ứng với thao tác thật không; nguyên nhân nhiễu ECG và PPG ở 165–340 s~~ **Xong 2026-12-20:** xác nhận có đeo dây velcro, mốc 15:32–15:37 khớp lúc thao tác thật, nhiễu 165–340 s do cử động tay/chỉnh dây đeo và điện cực khi thử mã LED 127; đã cập nhật bring-up mục 12.21 | Ghi vào bring-up mục 12.21 |
| Đức&nbsp;Anh, Huy | **Ghi lặp có kiểm soát trên cổ tay khi đeo dây velcro:** chỉnh LED theo protocol 6.1, siết chặt, nới lỏng, tháo và đeo lại vài lần, **bấm mốc đúng lúc thao tác**; laptop chạy pin; chờ qua mốc 10 phút sau khi cắm bo | Kết quả ở báo cáo bring-up: gói, ECG, DC ba khe, tỷ lệ chân sóng xanh, biên độ mạch, PAT theo từng điều kiện. **Đã ghi lượt đầu 2026-12-17** (bring-up mục 12.22, script `scripts/wrist_repeatability_test.py`); còn thiếu cửa sổ chuẩn sạch, thứ tự cân bằng chặt–lỏng–lỏng–chặt (≥ 60 s/điều kiện), chỉnh LED đủ vòng protocol 6.1 có `ppg_led_lock` và file log pin 30 s → **chuyển lượt ghi bổ sung sang Tuần 14 (Đức Anh, Huy)** |
| Đức&nbsp;Anh, Huy | **Máy đo huyết áp:** model có validation đã công bố, đủ cỡ vòng bít, độ lặp lại tốt (SAP v1 mục 13 điểm 14); kiểm vận hành cùng ứng dụng buổi đo | Tên model ghi kèm ngày. **Chưa chốt model (ghi nhận 2026-12-20, trễ từ Tuần 12):** chuyển sang Tuần 14 (người xử lý: Đức Anh, Huy) |
| Huy | Báo cáo Tuần 13 | Có commit |

## Phụ thuộc giữa các việc

- **Mục 13 của SAP và foot v1 → Cổng B (27/12).** Chưa đủ thì không khóa, không mở nhãn, lùi lịch tương
  ứng (kế hoạch bài 1 mục 5).
- **CAS-BP về trong tuần:** kiểm kê, rút nhóm phát triển, ghi các mục "điền trước Cổng B" của CAS-BP;
  sau Cổng B thì vào phụ lục đăng OSF khi nhãn còn che (SAP bài 1 mục 2).
- **Xác nhận lượt diễn tập 08/12 → ghi lặp có kiểm soát.** Lượt 08/12 có mốc theo kịch bản nên chỉ
  là quan sát; ghi lặp với mốc bấm lúc thao tác mới dùng được cho foot v1 mục 6.

## Bàn giao và review chéo

1. Mỗi bàn giao kèm commit hoặc PR và người review.
2. Quyết định trong tuần ghi vào tài liệu tương ứng kèm ngày, trước khi xem kết quả.
3. Review chéo: Linh đọc mục 13 của SAP bài 1; Huy review bộ đọc Aurora-BP có che
   nhãn; Huy review số đo cổ tay khi đeo dây.
4. Trước khi merge: `ruff check .`, `pytest -q`, `python scripts/check_environment.py`,
   `python -m pip check`.
5. **Mốc đóng tuần:** mục 13 của SAP bài 1 điền đủ hoặc ghi rõ phần
   còn lại cho Tuần 14; foot v1 đủ mục để duyệt; bộ đọc Aurora-BP có che nhãn và test; lượt ghi lặp
   có kiểm soát khi đeo dây; có tên model máy đo huyết áp. Phần nào chưa đạt ghi người xử lý và tuần chuyển sang.
