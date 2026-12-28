# Kế hoạch Tuần 15 — Đăng ký OSF, đánh dấu phần chỉnh Aurora-BP, ghi lại độ lặp lại PAT

> Tuần 15 là 28/12/2026–03/01/2027, nghỉ T6 01/01. Mốc chi phối: **bản đăng ký OSF công khai**, tức là Cổng B
> đạt (hạn cũ 27/12). Quy trình chỉnh trên nhóm phát triển Aurora-BP chỉ bắt đầu sau mốc này và phải xong trong
> Tuần 16, trước lần chạy thử Tuần 17 ([kế hoạch bài 1](PAPER1_PUBLIC_DATA_16W.md) mục 3).
>
> Thứ tự ưu tiên: (1) đăng ký OSF; (2) hai người đánh dấu phần chỉnh; (3) ghi lại độ lặp lại PAT với ECG đạt;
> (4) máy đo huyết áp; (5) bản nháp Introduction bài 1 và Methods phần thiết bị. Tuần chỉ có bốn ngày làm việc
> và hai ngày cuối tuần: thiếu giờ thì bỏ từ dưới lên.

## Mục tiêu và ranh giới

- **Không sửa [SAP bài 1](../protocol/sap_paper1_v0.md) và
  [config phân tích](../../configs/analysis/paper1_analysis_v1.json)**: SHA-256 của hai file nằm trong bản kê
  Cổng B. Cần đổi quy tắc thì theo SAP mục 12.
- Chưa có bản đăng ký công khai thì không mở tín hiệu của nhóm phát triển để đánh dấu.
- Tuần này chỉ mở **phần chỉnh**. Phần giữ lại chỉ mở khi phần chỉnh đã khóa R chuẩn, và chỉ kiểm một lần (SAP
  mục 5). Không đọc huyết áp, không chạy gì trên người được chấm.
- Mỗi người dùng bản Aurora-BP tự tải; không chép dữ liệu, trang đánh dấu hay hình dạng sóng cho nhau, không
  đưa vào Git.
- Firmware giữ bản `d4da796`.

| Hạng mục | Trạng thái đầu Tuần 15 |
| --- | --- |
| SAP, config, foot v1 bài 1 | Duyệt xong 28/12 ([biên bản](../meetings/week_14_review_sap_paper1_va_foot_v1.md) mục 5.4, 5.5) |
| Commit khóa, bản kê Cổng B | Có 28/12: commit khóa `1590d23` (PR #35), bản kê kiểm đạt; các hash ở [kế hoạch bài 1](PAPER1_PUBLIC_DATA_16W.md) mục 5 |
| Đăng ký OSF | Chưa nộp; [bản nháp](../paper1/osf_registration_v0.md) đủ nội dung các ô |
| Công cụ chỉnh | Chạy trọn các bước trên tín hiệu tổng hợp; chưa chạy trên tín hiệu thật |
| CAS-BP | Đơn gửi 07/12, chưa có dữ liệu; thư nhắc đã soạn; khung bộ đọc đã có |
| Độ lặp lại PAT khi tháo và đeo lại | Lượt 24/12 không có PAT vì ECG phẳng (bring-up mục 12.23) |
| Máy đo huyết áp | Chưa chốt model; có [bảng so sánh và đề xuất](../meetings/week_14_chon_may_do_huyet_ap.md) |

## Lịch tuần

| Ngày | Việc | Người |
| --- | --- | --- |
| T2 (28/12) | Commit khóa trên `develop`, bản kê Cổng B; bắt đầu xác nhận hai mục "Prior" của bản đăng ký | Huy, Linh |
| T3 (29/12) | **Nộp đăng ký OSF, mọi quản trị viên duyệt trong ngày**; Linh chạy thử công cụ đánh dấu trên máy mình | Huy, Linh |
| T3–T4 (29–30/12) | Ghi lại độ lặp lại PAT; gửi gói bản ghi thô mục 12.22, 12.23; chốt máy đo huyết áp | Đức&nbsp;Anh, Huy |
| T5 (31/12) | **Hạn cuối để bản đăng ký công khai mà lịch chỉnh không đổi**; tạo mẫu và trang đánh dấu của phần chỉnh | Huy, Linh |
| T6 (01/01) | Nghỉ | — |
| T7 (02/01) | Hai người đánh dấu độc lập phần chỉnh | Linh, Huy |
| CN (03/01) | Xem lại chung, khóa R chuẩn của phần chỉnh; ghi nhánh lịch CAS-BP; đóng tuần | Linh, Huy |

## Phân công và tiêu chí kiểm tra

### Huy

| Việc | Đầu ra và nghiệm thu |
| --- | --- |
| **Cổng B:** đọc và duyệt bản nháp OSF; lấy xác nhận của từng người đứng tên cho hai mục "Prior Publication" và "Prior knowledge"; đưa SAP, bản PDF và config vào dự án OSF; nộp, duyệt | Bản đăng ký mở được ở cửa sổ ẩn danh; đường dẫn ghi vào kế hoạch bài 1 mục 5 và [báo cáo Tuần 14](../../reports/weekly/week_14/README.md) |
| **Đánh dấu phần chỉnh**, người thứ nhất: tạo mẫu, đánh dấu một mình, rồi xem lại chung | File nhãn khóa SHA-256 trước khi xem nhãn của người kia |
| **CAS-BP:** nhờ thầy gửi [thư nhắc](../literature/cas_bp_access_request.md) (mục 8) trước hết 29/12. Tới hết 03/01 chưa nhận dữ liệu thì ghi chuyển sang nhánh lịch kế tiếp ở kế hoạch bài 1 mục 5.1 | Ngày gửi và nhánh lịch được ghi |
| **Chốt model máy đo huyết áp** trước hết 30/12 | Điền bảng ở mục 5 của bảng so sánh: model, vòng bít, mua hay mượn, ngày |
| **Kiểm số liệu mục 12.22 từ bản ghi thô** (người thứ hai), sau khi nhận gói | R xét, tỷ lệ `ok`, DC ba khe, PAT trung vị theo từng mốc khớp; nhận xét ghi vào mục 12.22 |
| **Introduction bài 1**, bản nháp tiếng Anh, nối với [Related Work](../paper1/related_work_v0.md) | Có commit trước hết 03/01; mỗi câu dẫn nguồn trỏ về tổng quan; câu định vị theo [câu hỏi nghiên cứu](../research_questions_paper1.md) mục 7 |
| Báo cáo Tuần 15 | Có commit |

### Linh

| Việc | Đầu ra và nghiệm thu |
| --- | --- |
| **Xác nhận hai mục "Prior"** của bản đăng ký, nêu đúng phần dữ liệu mình đã mở; duyệt trên OSF ngày nộp nếu là quản trị viên | Trả lời trong T2–T3 |
| **Chuẩn bị máy để đánh dấu:** bản Aurora-BP tự tải, nằm trong ổ đã mã hóa; bốn file danh sách người (hai giao thức, mỗi giao thức phần chỉnh và phần giữ lại); chạy `python scripts/paper1_tuning_tool.py synthetic-demo` | SHA-256 của bốn danh sách khớp SAP mục 5; lệnh thử chạy hết trước 30/12 |
| **Đánh dấu phần chỉnh**, người thứ hai: tạo mẫu từ bản dữ liệu của mình, đánh dấu một mình, rồi xem lại chung | SHA-256 file mẫu trùng với bản của Huy trước khi đánh dấu; file nhãn khóa SHA-256 |
| **Khóa R chuẩn của phần chỉnh** (lệnh `reference`), ghi SHA-256 vào nhật ký chỉnh. Lệnh `select` để Tuần 16, khi cả hai phần đã có R chuẩn | File R chuẩn của phần chỉnh; số R theo từng kết luận khi xem lại |
| **Chuẩn bị chạy thử Tuần 17** (làm khi chờ OSF, dữ liệu tổng hợp): nối file mức quyết định với script mô phỏng, nối lần chạy thử với script phân tích | Test trên dữ liệu tổng hợp; phần chưa xong giữ hạn Tuần 17–18 (biên bản mục 4) |

### Đức Anh

| Việc | Đầu ra và nghiệm thu |
| --- | --- |
| **Ghi lại độ lặp lại PAT ở cùng vạch dây**, các bước như mục 12.23. Trước khi mở `record`: thấy đỉnh QRS và số p99 \|ECG\| trên trang xem trực tiếp trên 0,3 mV. Kiểm lại ngay sau lượt ghi, khi chưa tháo điện cực | Bring-up mục 12.24: PAT theo từng mốc từ script v2, ECG đạt ở mọi cửa sổ; chỉ mô tả, một lượt chưa suy luận về lực ép |
| **Gói bản ghi thô của mục 12.22 và 12.23** gửi Huy; chạy lại script v2 trên hai bản ghi, thay cột biên độ mạch theo danh sách cuối mục 12.23 | SHA-256 của gói khớp số đã ghi; hai file JSON mới có SHA-256 trong bring-up; xong trước 31/12 |
| **Mua hoặc mượn máy đo huyết áp** ngay sau khi chốt model; tắt chế độ tự đo lặp nếu máy có | Ảnh mã máy và cỡ vòng bít; có máy thì kiểm vận hành cùng ứng dụng buổi đo ở Tuần 16 |
| **Methods phần thiết bị**, bản nháp: phần cứng, firmware, đồng bộ, lấy số từ [kế hoạch đo đồng bộ](../../hardware/test_reports/sync_10min_test_plan.md) và bring-up | Có commit trước hết 03/01; mỗi số trỏ về mục báo cáo; A8 ghi đúng là "không đánh giá được" |

## Phụ thuộc giữa các việc

- **OSF công khai → tạo mẫu và đánh dấu.** OSF chờ mọi quản trị viên duyệt, tối đa 48 giờ, nên phải nộp trong
  29/12 để chắc có trước hết 31/12. Công khai sau 31/12 thì việc đánh dấu phần chỉnh sang đầu Tuần 16.
- **Phần chỉnh → phần giữ lại → chạy thử.** Tuần 16 làm đánh dấu phần giữ lại, chạy `select`, đăng OSF SHA-256
  của cấu hình đã chọn. Chưa đăng hash thì Tuần 17 chưa chạy thử trên người được chấm.
- **Linh có bản dữ liệu của mình → đánh dấu độc lập.** Chưa tải xong trước 31/12 thì báo ngay; không mượn bản
  của Huy.
- **Chốt model → mua hoặc mượn → kiểm vận hành.** Việc này không chặn bài 1.
- **Gói bản ghi thô → kiểm mục 12.22.** Gói tới sau 31/12 thì phần kiểm sang Tuần 16.

## Chuyển sang Tuần 16

- Phần giữ lại: đánh dấu, `select`, đăng hash cấu hình lên OSF (Linh, Huy).
- Phần còn lại của bộ đọc CAS-BP: nhãn, mốc và hàng chấm, pha đếm, cắt cửa sổ, chạy thử (Huy).
- SOP vận hành buổi đo và bảng tình huống lỗi: Đức Anh viết phần thiết bị, Linh viết phần dữ liệu và ứng dụng,
  Huy duyệt. Kiểm máy đo huyết áp và dòng báo mất ECG của ứng dụng buổi đo trên bo thật (Đức Anh).
- Khung bài và Methods bài 1 (Huy, Linh).

## Bàn giao và review chéo

1. Mọi thay đổi vào `develop` đi qua PR có người review và CI xanh; mỗi người làm trên nhánh của mình, bắt đầu
   từ `develop` mới nhất.
2. Review chéo: Linh đọc Introduction; Huy đọc Methods phần thiết bị và mục 12.24; hai file nhãn không ai xem
   trước khi cả hai đã khóa.
3. Trước khi merge: `ruff check .`, `pytest -q`, `python scripts/check_environment.py`,
   `python -m pip check`.
4. **Mốc đóng tuần:** bản đăng ký OSF công khai; R chuẩn của phần chỉnh đã khóa; mục 12.24 có PAT; có tên model
   máy đo huyết áp; hai bản nháp có commit. Phần nào chưa đạt ghi người xử lý và tuần chuyển sang.
