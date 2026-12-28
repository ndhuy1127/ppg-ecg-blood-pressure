# Kế hoạch Tuần 14 — Cổng B bài 1: duyệt foot v1, khóa SAP, đăng ký OSF

> Tuần 14 là 21/12–27/12/2026. Mốc chi phối: **duyệt foot v1 cho bài 1 (25/12)** và **Cổng B
> (27/12)**: commit khóa SAP bài 1, bản kê Cổng B, đăng ký OSF, theo [kế hoạch bài 1](PAPER1_PUBLIC_DATA_16W.md)
> mục 3 và 5.
>
> Thứ tự ưu tiên: (1) bộ đọc Aurora-BP chặn người được chấm qua review lại và vào `develop` bằng PR;
> (2) config phân tích bài 1 trong Git; Linh xác nhận duyệt SAP và foot v1; (3) commit khóa, bản kê
> Cổng B, đăng ký OSF; (4) máy đo huyết áp (chuyển từ Tuần 10); (5) công cụ đánh dấu cho quy trình
> chỉnh Tuần 15–16. Introduction và module dùng chung không đặt tuần này, hạn giữ Tuần 15; bộ đọc
> CAS-BP tuần này chỉ làm khung, hạn giữ Tuần 16; Methods phần thiết bị bắt đầu Tuần 15.

## Mục tiêu và ranh giới

- **Tới commit khóa** vẫn theo [SAP bài 1](../protocol/sap_paper1_v0.md) mục 2: chỉ tài liệu, cấu trúc
  file và tín hiệu của nhóm phát triển; không đọc giá trị huyết áp, `pressure`, `features.tsv`.
  **Sau bản kê Cổng B** người ngoài nhóm phát triển chỉ được đọc trong tiến trình chạy thử tự động
  của Cổng C, nên tuần này không chạy gì trên họ.
- Cổng B khóa *quy trình* chỉnh (SAP mục 5); chọn P3, P5 và đo trên dạng sóng phần chỉnh làm ở Tuần
  15–16, sau Cổng B.
- **Sau commit khóa không sửa file SAP và config đã khóa** (sửa là đổi SHA-256 trong bản kê). Đường
  dẫn OSF và hash ghi vào kế hoạch bài 1 và báo cáo Tuần 14 bằng commit riêng. Sửa sau khóa theo SAP
  mục 12.
- Không mở nhãn Aurora-BP khi CAS-BP còn đang làm; hai bộ không trộn dữ liệu (DUA Aurora-BP ii.b,
  CAS-BP).
- **Firmware giữ bản `d4da796`**, chỉ nạp đúng file đã lưu. Bố trí điện cực theo protocol mục 5.2.

| Hạng mục | Trạng thái đầu Tuần 14 |
| --- | --- |
| SAP bài 1 | Mục 13 điền xong (17/12); Linh rà soát độc lập 19/12, nêu 7 điểm ([biên bản](../meetings/week_14_review_sap_paper1_va_foot_v1.md)); các mục còn mở trước Cổng B và Cổng C chốt 20/12 (PR #32, chờ merge) |
| Foot v1 | Đủ mục để duyệt; danh sách phần chỉnh/phần giữ lại có SHA-256 (17/12); phạm vi duyệt cho bài 1 tách khỏi bài 2 (20/12). Chờ Linh xác nhận duyệt |
| Bộ đọc Aurora-BP có che nhãn | Linh cài 19/12 bộ đọc (`76f6039`) và xử lý tín hiệu P1–P12 (`57f1350`), đẩy thẳng `develop` không qua PR; Huy review 20/12; bản sửa nộp trước đầu Tuần 14, cần review lại |
| Config phân tích bài 1 | Chưa có file trong `configs/analysis/`; tham số P1–P13, C0–C5 đang nằm trong code (`Paper1SignalConfig`) |
| CAS-BP | Đơn gửi 07/12, chưa có trả lời (20/12) |
| Ghi trên cổ tay khi đeo dây | Lượt ghi lặp có kiểm soát 17/12 (bring-up mục 12.22, PR #30); phần diễn giải đã sửa theo review; số liệu chưa có người thứ hai kiểm từ dữ liệu thô |
| Máy đo huyết áp | Chưa có model (chuyển từ Tuần 10) |

## Lịch Cổng B

| Ngày | Việc | Người |
| --- | --- | --- |
| T2–T3 (21–22/12) | Review lại bộ đọc và xử lý tín hiệu sau sửa; merge PR #32; viết config phân tích bài 1 và test khớp; thêm câu về CAS-BP cấp quyền trước khóa vào SAP mục 2 | Huy, Linh |
| T4 (23/12) | Bộ đọc vào `develop` qua PR, CI xanh; **bản nháp đăng ký OSF sẵn** (mẫu, các trường, thành viên quản trị); chốt model máy đo huyết áp | Huy, Linh, Đức&nbsp;Anh |
| T5 (24/12) | Người thứ hai kiểm config và bảng kiểm Cổng B | Linh |
| T6 (25/12) | **Hạn duyệt foot v1 và SAP**: Linh ghi xác nhận vào biên bản rà soát; Huy ghi ngày duyệt foot v1 cho bài 1 vào SAP mục 5 | Linh, Huy |
| T7 (26/12) | Sửa dòng trạng thái SAP thành "khóa"; PR khóa merge vào `develop`; lấy hash commit trên `develop`; lập và kiểm bản kê Cổng B; **nộp đăng ký OSF và duyệt ngay** | Huy |
| CN (27/12) | **Cổng B đạt khi bản đăng ký đã công khai**; ghi đường dẫn và hash vào kế hoạch bài 1 mục 5 (commit riêng) | Huy |

## Phân công và tiêu chí kiểm tra

| Phụ trách | Việc | Đầu ra và nghiệm thu |
| --- | --- | --- |
| Huy | **Review lại bộ đọc Aurora-BP** (`aurora_bp.py`, `paper1_guard.py`, test). Phải đóng trước Cổng B: giai đoạn đặt một lần lúc tạo và không đổi được; danh sách nhóm phát triển chỉ nhận từ file có SHA-256 đăng ký, kể cả khi người gọi tự đưa danh sách khác kèm hash khớp với chính nó; không tách cột cấm thành giá trị trong bộ nhớ; đầu ra chạy thử, cờ và thông báo lỗi không mang giá trị tín hiệu (lối nào chưa an toàn thì tắt); `features.tsv` thiếu dòng tiêu đề thì từ chối; kiểm toàn vẹn người ngoài nhóm phát triển chỉ kiểm cấu trúc, không đổi giá trị tín hiệu ra số; bản kê ngoài Git băm trên đúng các byte, không chuẩn hóa xuống dòng (SAP mục 2) | Mỗi điểm có test với mã ngoài nhóm phát triển và giá trị cấm tổng hợp, ở cả ba giai đoạn của bộ đọc; nhận xét ghi trong PR. Còn điểm nào trong nhóm này chưa đóng thì Cổng B lùi (mục "Phụ thuộc") |
| Huy | Review lại xử lý tín hiệu theo SAP chốt 20/12, **trước quy trình chỉnh Tuần 15**: P11 quyết theo bộ một lần với C0, cần ít nhất 10 bản ghi rõ hướng, bước dự phòng chỉ dùng PPG; mốc R có khoảng trơ 400 ms sau tinh chỉnh và cắt mép `edge_s`; P8 với dung sai số học và ít nhất 20 nhịp; P6 xét lại trạng thái ở cả hai khoảng; nhịp tim từ trung vị khoảng chân sóng | Test cho từng điểm; so config bằng nhau chưa đủ, phải thử hành vi |
| Linh | Sửa nốt theo review lại; đưa bộ đọc và xử lý tín hiệu vào `develop` **qua PR** từ `dev/ngoclinh` | Bộ đọc merge trước hết 23/12, CI xanh |
| Huy | **Config phân tích bài 1** (`configs/analysis/paper1_analysis_v1.json`): P1–P13, C0–C5 theo thứ tự, lưới P5, `seed_tune`, ba bộ seed kiểm sai lầm loại I, N_train, số fold, `edge_s`; khớp SAP mục 5–7 tại cùng commit | File và test so config với `Paper1SignalConfig` có commit trước 24/12 |
| Huy | **CAS-BP cấp quyền trước commit khóa:** thêm vào SAP mục 2 (trước khóa) rằng trường hợp này cũng chốt các mục "điền trước Cổng B" qua phụ lục có ngày, quy tắc không đổi; không chờ CAS-BP để khóa | Câu thêm có trong commit khóa |
| Linh | **Kiểm của người thứ hai trước Cổng B** (kế hoạch bài 1 mục 2): đối chiếu từng giá trị của config với SAP; bảng kiểm Cổng B gồm tiêu chí chấp nhận kỹ thuật, cách rút mẫu nhịp, cách đánh dấu, mẫu số độ phủ, lưới thống kê đã ghi trong SAP; chạy `verify_gate_b_manifest` trên bản kê thử; xác nhận duyệt SAP và foot v1 sau phản hồi 20/12 cho 7 điểm | Ghi vào [biên bản rà soát Tuần 14](../meetings/week_14_review_sap_paper1_va_foot_v1.md) mục 3 **trước hết 25/12** |
| Huy | **Đăng ký OSF:** bản nháp sẵn 23/12: mẫu đăng ký cho dữ liệu đã có, ngôn ngữ các trường tóm tắt, thành viên quản trị dự án OSF (bản đăng ký chờ mọi quản trị viên duyệt, tối đa 48 giờ, nên ai cũng phải duyệt được ngay ngày 26/12); nội dung gồm SAP ở commit khóa (PDF và đường dẫn commit), SHA-256 của SAP, config và bản kê Cổng B, phần "Đã xem trước khóa" của SAP mục 2 | Bản nháp các trường sẵn 23/12 |
| Huy | **Cổng B:** ghi ngày duyệt foot v1 cho bài 1 vào SAP mục 5; sửa dòng trạng thái SAP thành "khóa 26/12, đăng ký 27/12"; commit khóa vào `develop` qua PR; vì PR merge kiểu squash, `sap_commit` là hash đầy đủ trên `develop` sau merge; bản kê `paper1-gate-b-lock-v1` (JSON UTF-8, LF, ngoài Git, cùng chỗ dữ liệu, `osf_registration` để `null`) kiểm đạt bằng `verify_gate_b_manifest` (luôn kiểm cả Git, sửa 2026-12-23); nộp OSF; kiểm bản đăng ký đã công khai | Commit khóa, SHA-256 bản kê, đường dẫn OSF ghi vào kế hoạch bài 1 mục 5 và báo cáo Tuần 14 |
| Huy | **Thư nhắc CAS-BP** nếu tới 23/12 chưa có trả lời: Huy soạn, thầy gửi từ email cơ quan | Ngày gửi ghi vào [hồ sơ CAS-BP](../literature/cas_bp_access_request.md) |
| Linh | **Công cụ cho quy trình chỉnh Tuần 15–16:** rút mẫu nhịp theo seed, giao diện hai người đánh dấu sườn tâm thu, nhật ký cấu hình đã thử; chỉ chạy trên dữ liệu tổng hợp | Script và test trên dữ liệu tổng hợp, hết 27/12 |
| Linh | **Danh sách việc của bộ đọc trước Cổng C** (review 20/12 và SAP mục 2 chốt 20/12): pha đếm chạy trọn đường xử lý, không xuất tóm tắt cuff; file mức quyết định kiểm lại tiêu chí và lưới α′; bản ghi cho phép mở nhãn; nhật ký mở nhãn; kiểm code đang chạy đúng commit khóa và file khóa môi trường; hash của cấu hình tín hiệu đã chọn; cuff hợp lệ là `SBP > DBP`, bỏ điều kiện DBP dương; kèm tuần làm (trước 29/01) | Danh sách trong báo cáo Tuần 14 |
| Huy | **Bộ đọc CAS-BP viết sẵn:** khung module và chế độ che nhãn theo mô tả định dạng đã ghi (13/12) | Khung có commit; xong cả module và test tổng hợp ở Tuần 16 |
| Huy | Kiểm số liệu bring-up mục 12.22 từ dữ liệu thô (người thứ hai): R xét, tỷ lệ `ok`, DC ba khe, PAT trung vị theo từng mốc | Nhận xét trong PR #30; khớp thì merge |
| Đức&nbsp;Anh, Huy | **Máy đo huyết áp:** Đức Anh lập bảng 2–3 model có validation đã công bố, độ lặp lại, cỡ vòng bít, giá, nơi mua hay mượn; Huy chốt 23/12; mua hoặc mượn | Tên model ghi kèm ngày vào báo cáo Tuần 14; **không chuyển tuần nữa** |
| Đức&nbsp;Anh | **Độ lặp lại PAT khi tháo và đeo lại ở cùng vạch dây:** đánh dấu vạch chuẩn trước khi đeo; một lượt khác ngày với 12.22; chờ qua mốc 10 phút sau khi cắm bo; chỉnh và khóa LED theo protocol 6.1; tay đặt cố định; thứ tự chặt–lỏng–lỏng–chặt; ba lần tháo và đeo lại ở vạch chuẩn; bấm mốc đúng lúc thao tác; laptop chạy pin | Bring-up mục 12.23; chỉ mô tả: một lượt không loại được ảnh hưởng của thứ tự và thời gian, không suy luận về lực ép |
| Huy | Báo cáo Tuần 14 | Có commit |

## Phụ thuộc giữa các việc

- **Bộ đọc qua review lại và Linh duyệt SAP, foot v1 → Cổng B.** Còn điểm làm lộ nhãn hay dạng sóng
  người được chấm chưa đóng, hoặc chưa có duyệt tới 25/12, thì không khóa. Theo kế hoạch bài 1 mục 5,
  việc sau lùi tương ứng: lùi một tuần thì quy trình chỉnh sang Tuần 16–17, chạm lần chạy thử Tuần 17
  (Tuần 15 có nghỉ 01/01). Cổng C 29/01 khi đó chỉ là mục tiêu, giữ được nếu xong đánh dấu hai người,
  kiểm một lần trên phần giữ lại và đăng OSF hash cấu hình đã chọn trước lần chạy thử đầu tiên trên
  người được chấm. Lùi phải là quyết định của nhóm, ghi kèm ngày và lịch phụ thuộc mới.
- **Config phân tích → bản kê Cổng B.** Bản kê ghi SHA-256 của SAP và config tại commit khóa (SAP mục
  2); không có config trong Git thì không lập được bản kê.
- **Merge kiểu squash đổi hash.** Lấy `sap_commit` sau khi PR khóa đã merge vào `develop`, không lấy
  hash trên `dev/huy`. Ngày commit khóa (26/12) và ngày đăng ký (27/12) ghi riêng.
- **OSF duyệt tối đa 48 giờ.** Bản đăng ký nộp 26/12 và mọi quản trị viên duyệt ngay; chưa công khai
  thì Cổng B chưa đạt.
- **CAS-BP:** cấp quyền trong tuần thì theo câu thêm vào SAP mục 2 (phụ lục có ngày, đăng OSF khi nhãn
  còn che, trước Cổng C). Không chờ CAS-BP để khóa.
- **Model máy đo huyết áp → mua hoặc mượn → kiểm vận hành cùng ứng dụng buổi đo** ở Tuần 15.

## Bàn giao và review chéo

1. Mọi thay đổi vào `develop` đi qua PR có người review và CI xanh; không đẩy thẳng `develop`.
2. Quyết định trong tuần ghi vào tài liệu tương ứng kèm ngày, trước khi xem kết quả.
3. Review chéo: Huy review lại bộ đọc và xử lý tín hiệu Aurora-BP; Linh kiểm config và bản kê Cổng B;
   Huy kiểm số liệu bring-up 12.22; Linh hoặc Huy đọc bảng model máy đo huyết áp.
4. Trước khi merge: `ruff check .`, `pytest -q`, `python scripts/check_environment.py`,
   `python -m pip check`.
5. **Mốc đóng tuần:** bộ đọc có che nhãn trên `develop`; config phân tích bài 1 có commit; Linh xác
   nhận duyệt SAP và foot v1; commit khóa, bản kê Cổng B kiểm đạt, bản đăng ký OSF công khai; công cụ
   đánh dấu chạy trên dữ liệu tổng hợp; có tên model máy đo huyết áp. Phần nào chưa đạt ghi người xử
   lý và tuần chuyển sang.
