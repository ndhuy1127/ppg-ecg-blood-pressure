# Kế hoạch 12 tuần: bài 1 trên dữ liệu công khai (Aurora-BP, CAS-BP)

> **Trạng thái:** bản nháp 2026-12-01; thủ tục dữ liệu và thiết kế phân tích chốt 2026-12-02
> (mục 7). **Rút từ 16 xuống 12 tuần làm việc, chốt 2026-12-13** (mục 7.5). Chạy song song với
> phần cứng; phần cứng vẫn theo kế hoạch tuần (`WEEK_NN.md`).
>
> **Khung thời gian:** Tuần 11 (30/11/2026) tới Tuần 24 (07/03/2027): 12 tuần làm việc, Tuần
> 20–21 nghỉ Tết (mùng 1 là 06/02/2027). Đường chính (CAS-BP về trước khoảng 03/01): bản thảo đủ
> và gói nộp xong cuối Tuần 24, nộp khi thầy đồng ý (mục tiêu Tuần 25). **Ngày cắt CAS-BP:
> 20/02/2027.** Hạn nộp muộn nhất giữ **09/04/2027** cho trường hợp CAS-BP về muộn (mục 5.1).
> Bản 16 tuần cũ: Tuần 11 tới Tuần 29, nộp 09/04.

## 1. Bài 1 là gì

| Mục | Nội dung |
| --- | --- |
| Câu hỏi chính (RQ-A) | Chỉ dùng cuff và tín hiệu ở lần đo ban đầu làm mốc hiệu chuẩn, thêm duy nhất ΔPAT (đỉnh R → chân sóng PPG) vào mô hình bốn đặc trưng PPG làm thay đổi MAE theo người của ΔSBP, ΔDBP ở **lần khám sau** bao nhiêu, so với cùng mô hình chỉ PPG? Trả lời riêng trên Aurora-BP (PPG cổ tay, lần khám quay lại theo giao thức, cách 0,8–1,4 ngày theo kiểm kê 2026-12-08) và CAS-BP (PPG ngón tay, 1–3 tuần sau), riêng SBP và DBP. Kết luận chỉ cho mô hình bốn đặc trưng; bộ đặc trưng PPG lớn hơn là endpoint phụ (sửa 2026-12-10, như [SAP bài 1](../protocol/sap_paper1_v0.md) mục 1) |
| Câu hỏi phụ (RQ-B, chỉ CAS-BP) | Hiệu sai số (PPG + PAT − PPG) ở D+21 khác ở D+7 bao nhiêu, tức tương tác giữa PAT và thời gian từ lúc hiệu chuẩn. Không báo lại riêng việc sai số tăng theo thời gian vì đã có (N45; trên CAS-BP: N59; sửa 2026-12-11, bỏ N6 vì số trong lời văn của N6 khớp \|ΔBP\| chứ không khớp sai số mô hình) |
| Đối chứng bắt buộc | Zero-change; baseline "static" (BP hiệu chuẩn cộng biến thời gian, như S4 và N44; cách dựng ở mục 7.2); phân tích phụ: mô hình chỉ ΔPAT hiệu chuẩn theo người (nối với N19) |
| Phân tích phụ, không gọi là câu hỏi | (1) Cùng ngày so với khác ngày: kiểm tra nội bộ, trích N45, N4. (2) Bước sóng, chỉ CAS-BP, thăm dò: mô hình PPG giữ đặc trưng hồng ngoại, thêm ΔPAT của đỏ, vàng hoặc xanh lam; Holm trên 3 kênh × 2 đầu ra; d của hồng ngoại chỉ báo mô tả trên cùng tập đủ bốn kênh; báo số người thực tế sau lọc ([SAP bài 1](../protocol/sap_paper1_v0.md) mục 4.3; sửa 2026-12-11); trích N46, N59; Aurora-BP chỉ có xanh lá nên không xếp hạng chung. (3) Phụ lục: SD trong người của PAT và đặc trưng PPG ở các cặp ngày có cuff gần nhau, trích N49, N50 |
| Định vị | Tóm tắt: khác N43 (mốc hiệu chuẩn dùng cả dữ liệu đem chấm, cùng ca mổ), N44 (Aurora-BP, bỏ PAT, chấm gộp cùng buổi với buổi quay lại), N19 (không có nhánh PPG), S4 (không tách riêng PAT), N6 (chỉ so tổ hợp tín hiệu khi không hiệu chuẩn). Bảng so thiết kế, câu định vị và giới hạn ở [câu hỏi nghiên cứu bài 1](../research_questions_paper1.md) mục 4, 7. Mã nguồn theo [tổng quan 2026-10-29](../literature/literature_update_2026-10-29.md) mục 3.4, 5.4. Sửa 2026-12-01, 2026-12-11 |
| Dữ liệu | Aurora-BP (PPG cổ tay MAX30101, hai lần khám theo giao thức, cách 0,8–1,4 ngày; không loại theo khoảng cách, sửa 2026-12-10). CAS-BP Dataset-1 nếu được cấp quyền kịp (1 272 người, PPG ngón tay 4 bước sóng, 4 ngày cách 1 tuần) |
| Nguyên tắc | Mỗi bộ phân tích riêng, cùng code, không gộp dữ liệu (DUA của cả hai bộ cấm kết hợp nguồn). Chia theo người; một lần đo cuff là một nhãn; bootstrap theo người; không chọn gì trên dữ liệu đánh giá |
| Đăng ký trước | SAP bài 1 khóa bằng commit có ngày và đăng ký công khai **trước khi mở biến huyết áp** của từng bộ |
| Quan hệ với bài 2 | Bài 2 (thiết bị của nhóm) giữ RQ1 và SAP v1 hiện tại; trích kết quả bài 1, không dùng mô hình học từ dữ liệu công khai |

## 2. Phân công

| Người | Vai trò chính trong bài 1 | Phần cứng song song |
| --- | --- | --- |
| Huy | SAP bài 1; đơn CAS-BP và đề cương; đường xử lý CAS-BP; mô-đun nhãn, hiệu chuẩn, đánh giá dùng chung; viết bài | Duyệt quyết định phần cứng; định nghĩa foot v1 (dùng chung hai bài) |
| Linh | Đường xử lý Aurora-BP (đọc dữ liệu, kiểm kê, đặc trưng, PAT); bảng đối sánh biến; chạy chính trên Aurora | Logger, đọc dữ liệu thiết bị khi cần |
| Đức Anh | Review chéo hình và bảng | **Đường găng phần cứng:** G2 trên bàn, bring-up, đồng bộ |
| Thầy | Đứng tên PI đơn CAS-BP; xác nhận chịu trách nhiệm DUA Aurora-BP; văn bản xác nhận miễn xét duyệt; đọc bản thảo | — |

 Nguyên tắc: G2 do Đức Anh dẫn, SAP do Huy dẫn, Aurora do Linh dẫn; không ai dẫn hai việc găng cùng tuần.

Lịch 12 tuần (chốt 2026-12-13) làm mỗi tuần nặng hơn ở ba chỗ: Linh khoảng 15–20 giờ/tuần cho
Aurora ở Tuần 15–17; Huy làm CAS-BP và thống kê cùng lúc với viết; trước mỗi cổng có người thứ hai
kiểm code và số (Cổng B: SAP; Cổng C: kết quả chạy thử; Cổng D: đối chiếu từng số trong bảng với
output).

## 3. Lịch theo tuần

### Giai đoạn 0: thủ tục và định vị (Tuần 11–12)

| Tuần | Việc | Người | Đầu ra |
| --- | --- | --- | --- |
| 11 (30/11–06/12) | Báo thầy hướng hai bài; xin thầy đồng ý đứng PI đơn CAS-BP và chịu trách nhiệm DUA Aurora-BP | Huy | Email đồng ý của thầy |
| 11 | Soạn đơn CAS-BP và đề cương 2–3 trang: RQ-A, RQ-B và mọi phân tích phụ ở mục 1 (DUA chỉ cho dùng trong phạm vi đề cương), cách lưu trữ, danh sách người được truy cập (thầy, Huy, Linh, Đức Anh) | Huy | Bản nháp đơn và đề cương gửi thầy |
| 11 | Đọc PDF DUA gốc của Aurora-BP cùng thầy: cấm kết hợp nguồn, cấm phần mềm chẩn đoán, điều khoản đạo đức | Linh, Huy | Ghi chú điều khoản vào [ghi chép Aurora-BP](../literature/aurora_bp_access_and_variables.md) |
| 11–12 | Đọc toàn văn: bài gốc CAS-BP (kiểm Hình 5, Hình 8, Bảng V), bài JBHI 2025 về PPG nhiều bước sóng tự hiệu chuẩn (Chen và cộng sự, DOI [10.1109/JBHI.2025.3587042](https://doi.org/10.1109/JBHI.2025.3587042), kiểm siêu dữ liệu 2026-12-10), bài IEEE Sensors 2026 về mô hình phân tầng (ngày 2026-12-10 chưa tìm thấy theo tên, tác giả hay DOI; cần ghi nguồn gốc trước khi đọc), N46 (bước sóng), N44 (phần sau Bảng 3). N19, N43 đã đọc ngày 2026-12-01 | Huy | Bảng so thiết kế bài 1 với N6, S4, N19, N43, N44. **Bảng so thiết kế xong 2026-12-11** ([câu hỏi nghiên cứu bài 1](../research_questions_paper1.md) mục 4, 5): đọc toàn văn N44 (phần chính), N46, bài của Chen (N59), kiểm lại các hình và bảng của N6. Bài IEEE Sensors 2026 nhiều khả năng là N60 (Fu và cộng sự, DOI [10.1109/jsen.2026.3709367](https://doi.org/10.1109/jsen.2026.3709367); nguồn gốc ở [tổng quan](../literature/literature_update_2026-10-29.md) mục 2.4), chỉ đọc abstract vì toàn văn đóng. Cùng ngày tra IEEE Xplore bốn truy vấn (tổng quan mục 2.5), trong tiêu đề và abstract đã xem chưa thấy mô tả phép so của RQ-A; đã kiểm phụ lục V38 của N44, chưa thấy Bảng S10; N20 chưa tìm được bản mở |
| 12 (07/12–13/12) | Thầy ký và gửi đơn CAS-BP từ email cơ quan; xin văn bản xác nhận miễn xét duyệt cho nhánh dữ liệu công khai | Thầy, Huy | Đơn đã gửi (**hạn 11/12**) |
| 12 | Tải Aurora-BP; kiểm kê file, hash; bảng đối sánh biến; đếm số cặp dùng được; ước lượng công sức (trần 120 giờ) **mà không mở cột huyết áp** | Linh | Bảng đối sánh và số cặp |
| 12 | **Cổng A (11/12):** đi tiếp hay dừng Aurora-BP | Cả nhóm | Quyết định ghi kèm ngày. **Cổng A đạt, ghi 2026-12-13:** Linh đã review script đếm, không có lỗi cần sửa; số đếm giữ nguyên (224 người ở dòng xác nhận) |
| 12 | Tách tài liệu câu hỏi nghiên cứu thành phần bài 1 và bài 2 | Huy | RQ bài 1 có commit. **Xong 2026-12-11:** [câu hỏi nghiên cứu bài 1](../research_questions_paper1.md); [v0.4](../research_questions_v0.1.md) giữ cho bài 2 |

### Giai đoạn 1: SAP bài 1 (Tuần 12–14)

| Tuần | Việc | Người | Đầu ra |
| --- | --- | --- | --- |
| 12–13 | Viết SAP bài 1: estimand, nhãn từ cuff (Aurora: theo nhánh tham chiếu; CAS-BP: cuff trước/sau mỗi lượt), mốc hiệu chuẩn, tập đánh giá, cửa sổ, đặc trưng PPG, ΔPAT, Ridge với chọn siêu tham số vòng trong, k-fold ngoài theo người, bootstrap theo người và seed, quy tắc δ, đa kiểm định, đối chứng zero-change và static, mô hình chỉ ΔPAT, RQ-B, các phân tích phụ ở mục 1, độ nhạy với XGBoost. Với Aurora-BP: dựng mốc hiệu chuẩn từ các lượt thật có cuff + ECG + PPG (dòng "Calibration average values" không có dạng sóng) và loại các lượt đó khỏi tập chấm; PAT tự tính từ dạng sóng | Huy | Bản SAP đủ mục |
| 13 | Quy tắc nhóm phát triển: chọn ngẫu nhiên khoảng 5 % người mỗi bộ (seed ghi trong SAP) để chỉnh bộ dò chân sóng; loại họ khỏi mọi đánh giá | Huy, Linh | Mục trong SAP |
| 13–14 | Rà soát độc lập SAP; sửa | Huy, Linh | Bản sửa |
| 14 (21/12–27/12) | **Cổng B (27/12):** khóa SAP bài 1 bằng commit có ngày; đăng ký công khai (OSF) | Huy | Commit khóa, đường dẫn đăng ký |
| 12–14 | Định nghĩa foot v1 (hạn 25/12): quy tắc đáy có gờ, đáy phẳng, nhiễu, nhịp yếu; thử trên bản ghi công khai | Huy | Tài liệu foot v1, dùng chung bài 1 và bài 2 |

Trước Cổng B chỉ được dùng tài liệu, cấu trúc file và **tín hiệu không kèm huyết áp**. Code đọc dữ
liệu phải có chế độ che nhãn, và có test chặn việc đọc cột huyết áp khi chưa có commit khóa.

### Giai đoạn 2: đường xử lý với nhãn bị che (Tuần 13–19)

Sửa 2026-12-13 (lịch 12 tuần): viết sớm dời lên trước; bộ đọc CAS-BP viết sẵn trước khi có dữ liệu;
Aurora chạy thử ở Tuần 17 như cũ, nhưng không mở nhãn khi CAS-BP còn đang làm (mục 5.1).

| Tuần | Việc | Người | Đầu ra |
| --- | --- | --- | --- |
| 13–14 | Aurora: đọc dữ liệu, kiểm kê có hash, cấu trúc người → lần khám → lần đo | Linh | Module và test |
| 13–15 | Module dùng chung: tạo nhãn ΔBP từ cuff, hiệu chuẩn theo người, chạy mô hình, đánh giá; test chặn nạp hai nguồn trong một lần chạy | Huy | Module và test. Phần Aurora-BP xong 2026-12-24, trên dữ liệu tổng hợp ([SAP bài 1](../protocol/sap_paper1_v0.md) mục 4.4) |
| 13–15 | Viết sớm: Introduction, Related Work (nghỉ 01/01) | Huy | Bản nháp hai mục |
| 14–16 | Viết sẵn bộ đọc CAS-BP theo mô tả định dạng trong bài gốc và tài liệu của bộ dữ liệu, chế độ che nhãn, test bằng dữ liệu tổng hợp; để từ lúc nhận dữ liệu tới lúc mở nhãn còn khoảng 2 tuần. **Khung xong 2026-12-24** ([`cas_bp.py`](../../software/data_io/cas_bp.py): cấu trúc, kiểm kê, tín hiệu của nhóm phát triển); còn đọc nhãn, chọn mốc và hàng chấm, pha đếm, cắt cửa sổ, chạy thử | Huy | Module và test |
| 15–16 | Aurora: lọc, mốc R, chân sóng theo foot v1, cặp R–foot, SQI, đặc trưng PPG; chỉnh trên phần chỉnh của nhóm phát triển theo quy trình ghi trước (SAP mục 5), hai người đánh dấu sườn tâm thu, kiểm cấu hình đã chọn **một lần** trên phần giữ lại; nhật ký mọi cấu hình đã thử | Linh, Huy | Hình kiểm tra; SHA-256 cấu hình đã chọn đăng OSF **trước lần chạy thử Tuần 17** |
| 17 | Aurora: chạy thử toàn bộ với nhãn bị che (nhãn tổng hợp sinh từ seed, không hoán vị nhãn thật; sửa 2026-12-22 theo SAP mục 2), kiểm sai lầm loại I ở n_C. Sửa 2026-12-24: đủ bảng và hình sinh từ người tổng hợp (`scripts/paper1_analysis.py trial`), ghi SYNTHETIC; lần chạy trên tín hiệu thật (`scripts/paper1_size_check.py dry-run`) chạy hết phần phân tích nhưng chỉ xuất số đếm và loại lỗi | Linh | Lần chạy thử không lỗi |
| Từ khi nhận CAS-BP, 2–3 tuần | CAS-BP: kiểm kê, rút nhóm phát triển, chốt các mục "điền trước Cổng B" trong phụ lục đăng OSF khi nhãn còn che ([SAP bài 1](../protocol/sap_paper1_v0.md) mục 2), chỉnh trên nhóm phát triển, nhãn trước/sau, PAT theo 4 bước sóng (bước sóng là phân tích phụ), chạy thử với nhãn bị che | Huy | Phụ lục OSF; lần chạy thử không lỗi |
| 16–19 | Viết sớm: Methods (dữ liệu, xử lý tín hiệu, mô hình, thống kê) theo đúng SAP; khung bài đủ mục với bảng, hình trống | Huy, Linh | Bản nháp Methods, khung bài |
| 19 (25/01–31/01) | **Cổng C (29/01):** khóa code Aurora (commit, hash môi trường). CAS-BP đã chạy thử đạt thì khóa luôn và vào giai đoạn 3; chưa thì xử lý theo mục 5.1 | Cả nhóm | Quyết định ghi kèm ngày; bản kê Cổng C |

### Tết (Tuần 20–21, 01/02–14/02)

Không đặt việc. Ai rảnh thì phác Results trên kết quả đã có, hoặc đọc lại bản nháp.

### Giai đoạn 3–5: mở nhãn, viết, nộp (đường chính)

Đường chính là trường hợp CAS-BP về trước khoảng 03/01 và cả hai bộ qua Cổng C ngày 29/01. Các
trường hợp khác dời theo mục 5.1; thứ tự các bước giữ nguyên.

| Tuần | Việc | Người | Đầu ra |
| --- | --- | --- | --- |
| 19 (25/01–31/01) | Mở nhãn từng bộ **một lần** theo SAP (pha đếm, mức quyết định đăng OSF, rồi pha phân tích): RQ-A, RQ-B, các đối chứng, các phân tích phụ, độ nhạy XGBoost | Linh (Aurora), Huy (CAS-BP) | `runs/` có provenance đầy đủ |
| 22 (15/02–21/02) | Kiểm tra kết quả: đối chiếu số người, số nhãn, tỷ lệ mất PAT; bảng sai lệch so với SAP. **Đóng băng kết quả (Cổng D, 21/02):** snapshot, hash, bảng và hình sinh bằng script. Results; hình chính (hiệu sai số theo người, theo ngày), hình phụ theo bước sóng | Huy, Linh | Thư mục kết quả bất biến; bản nháp Results |
| 23 (22/02–28/02) | Discussion (so với N6, S4, N19, N43, N44; giới hạn; ý nghĩa cho thiết bị đeo cổ tay); phụ lục và tuyên bố dữ liệu, code; **bản thảo v1 gửi thầy**; review chéo trong nhóm; chọn 2–3 tạp chí theo kết quả thật (thử Q1 trước, ví dụ IEEE JBHI), kiểm hạng Q trên SJR/JCR | Huy, Linh, Đức Anh, thầy | Bản thảo v1; danh sách tạp chí |
| 24 (01/03–07/03) | Sửa theo góp ý, bản thảo v2; định dạng theo tạp chí; thư gửi biên tập; kiểm tham khảo; preprint nếu tạp chí cho phép | Huy | Bản thảo v2, gói nộp |
| 25 (08/03–14/03) | **Thầy đồng ý thì nộp** (mục tiêu); muộn nhất 09/04 | Thầy, Huy | Bằng chứng đã nộp |

## 4. Nhánh phần cứng chạy song song (tóm tắt)

| Tuần | Mốc phần cứng | Liên quan bài 1 |
| --- | --- | --- |
| 11–14 | G2 trên bàn (06/12, muộn nhất 27/12): bring-up, đồng bộ 10 phút, chạy liên tục 120 phút. **Lùi, chốt 2026-12-06:** mục tiêu 13/12, hạn cuối giữ 27/12 ([báo cáo Tuần 11](../../reports/weekly/week_11/README.md) mục 7). **Đạt, chốt 2026-12-10** (kết quả 2026-12-08: A1–A6, A9, A10, A11 đạt, A8 không đánh giá được; [kế hoạch đo đồng bộ](../../hardware/test_reports/sync_10min_test_plan.md)); SAP bài 1 không phải lùi | Không phụ thuộc. G2 trượt qua 13/12 thì SAP được lùi tới 03/01 (mục 6) |
| 12–14 | Định nghĩa foot v1 (25/12) | **Dùng chung**: foot v1 áp cho Aurora, CAS-BP và thiết bị |
| 15–19 | Theo kế hoạch tuần: ứng dụng buổi đo, kiểm logger, chuẩn bị pilot | Thiết bị đã chốt kênh xanh lá cho PAT (duyệt 2026-11-14), cùng màu với Aurora-BP; phân tích bước sóng trên CAS-BP chỉ là thăm dò, không chặn phần cứng |
| 22 trở đi | Theo kế hoạch tuần | Kết quả bài 1 (độ ổn định đặc trưng) chỉ đưa vào SAP bài 2 khi có trước commit khóa SAP v1, và không đổi quy tắc δ của bài 2: δ bài 2 theo [SAP v1](../protocol/sap_v1.md) mục 8 (σ_rep từ M0 của pilot, có trần). Có sau khi khóa thì chỉ dùng ở phần bàn luận (sửa 2026-12-10) |

Thời điểm nộp hồ sơ đạo đức cho bài 2 không thuộc kế hoạch này.

## 5. Các cổng

| Cổng | Ngày | Điều kiện đạt | Không đạt thì |
| --- | --- | --- | --- |
| A: Aurora-BP | 11/12/2026 | Thầy chịu trách nhiệm DUA; DUA cho phép phân tích và công bố; bảng đối sánh biến; đủ cặp dùng được (**chốt 2026-12-08:** ≥ 200 người ngoài nhóm phát triển, giao thức dao động kế, có cặp tay trên đùi ở hai lần khám, qua `optical_quality` ≥ 0,65 ở mốc và hàng chấm); công sức ≤ 120 giờ; người thứ hai review script đếm, đối chiếu từng quy tắc với SAP mục 3.2 (sửa 2026-12-10, mục 7.4) | Bài 1 chỉ dựa vào CAS-BP; nếu CAS-BP cũng không có thì dừng bài 1, ghi lý do |
| B: khóa SAP | 27/12/2026 | Commit khóa có ngày; đăng ký công khai; định nghĩa foot v1 và **quy trình chỉnh trên nhóm phát triển** đã khóa (SAP mục 5, sửa 2026-12-13: giá trị tham số chọn sau Cổng B, đăng OSF trước lần chạy thử Tuần 17) | Không mở nhãn; lùi lịch tương ứng |
| C: dữ liệu và đường xử lý | 29/01/2027 | Aurora-BP chạy thử với nhãn bị che không lỗi, khóa code. CAS-BP đã nhận dữ liệu và chạy thử đạt thì khóa luôn, hai bộ mở nhãn Tuần 19 (sửa 2026-12-13) | Aurora-BP khóa code và chờ, không mở nhãn; CAS-BP qua Cổng C riêng khi chạy thử đạt, nếu đã nhận dữ liệu trước ngày cắt (mục 5.1) |
| Cắt CAS-BP (thêm 2026-12-13) | 20/02/2027 | Đã nhận dữ liệu CAS-BP (được cấp quyền và tải được) | Bài 1 chỉ dùng Aurora-BP, mở nhãn Tuần 23; CAS-BP chuyển sang bài sau, cần SAP bổ sung riêng. CAS-BP về sau ngày này thì không đưa vào bài 1, kể cả khi bài chưa nộp |
| Ngày chót Cổng C của CAS-BP (thêm 2026-12-22) | 14/03/2027 | CAS-BP nhận trước ngày cắt đã qua Cổng C của nó | CAS-BP ra khỏi bài 1 bằng văn bản đăng OSF ([SAP bài 1](../protocol/sap_paper1_v0.md) mục 2); bài 1 chỉ dùng Aurora-BP, mở nhãn từ 15/03 |
| D: kết quả đóng băng | 21/02/2027 trên đường chính; các trường hợp khác khoảng 1 tuần sau khi mở nhãn (mục 5.1). Bản 16 tuần: 28/02 | Snapshot bất biến; bảng sai lệch so với SAP | Không viết Results trên kết quả chưa đóng băng |
| E: nộp | Tuần 25 (08/03–14/03) trên đường chính; muộn nhất 09/04/2027 | Thầy đồng ý; gói nộp đủ | Nộp muộn nhất cuối tháng 4; báo thầy |

**Khóa Cổng B của Aurora-BP (2026-12-28).** Cổng B **chưa đạt**: còn thiếu bản đăng ký OSF công khai. Phần đã có:

| Mục | Giá trị |
| --- | --- |
| Commit khóa trên `develop` (PR #35) | `1590d2390ac0b6f09f1fc8329b1031267cc06091` |
| SHA-256 của [SAP bài 1](../protocol/sap_paper1_v0.md) | `334923445fb3cac55285a3d8eead6bc80eec227b76357085459d54e81a7e9b9d` |
| SHA-256 của [config phân tích](../../configs/analysis/paper1_analysis_v1.json) | `f07a6dd1de2c4e3414eca7ec90b0d521ce307df64d35af3c693f7d8d5b7ac3ae` |
| SHA-256 của bản kê Cổng B (ngoài Git, cùng chỗ dữ liệu) | `c77a976a9cd67b8740e454cc7743f42b7e004be01b650150fd95d98f4efeed05` |
| Đường dẫn đăng ký OSF | Chưa có |

### 5.1. CAS-BP về muộn (chốt 2026-12-13)

Từ lúc nhận dữ liệu CAS-BP tới lúc mở nhãn cần khoảng 2–3 tuần, kể cả khi bộ đọc đã viết sẵn: kiểm
kê, rút nhóm phát triển, phụ lục OSF khi nhãn còn che, chỉnh trên nhóm phát triển, chạy thử, khóa
code. Sau khi mở nhãn còn khoảng 1 tuần để đưa kết quả vào bài. Phần này không rút được bằng cách
tăng giờ làm.

**Không mở nhãn Aurora-BP khi CAS-BP còn đang làm.** Code Aurora-BP khóa ở Cổng C (29/01) nhưng chỉ
mở nhãn khi một trong ba điều sau đúng (sửa 2026-12-22 theo [SAP bài 1](../protocol/sap_paper1_v0.md)
mục 2): CAS-BP đã qua Cổng C của nó; chưa nhận dữ liệu CAS-BP tới hết ngày cắt 20/02; CAS-BP đã ra
khỏi bài 1 bằng văn bản, kể cả vì chưa qua Cổng C tới hết ngày chót 14/03. Thấy kết quả Aurora-BP
trước rồi mới chỉnh đường xử lý CAS-BP thì CAS-BP không còn là lần lặp lại độc lập.

| Nhận dữ liệu CAS-BP | Mở nhãn | Đóng băng, bản thảo, nộp |
| --- | --- | --- |
| Trước khoảng 03/01 | Cả hai bộ, Tuần 19 | Cổng D 21/02; bản thảo v1 Tuần 23; nộp Tuần 25 (đường chính, mục 3) |
| 04/01 – khoảng 24/01 | Cả hai bộ khi CAS-BP qua Cổng C, khoảng Tuần 22 | Đóng băng Tuần 23; v1 Tuần 24; nộp cuối tháng 3 |
| 25/01 – 20/02 | Cả hai bộ khi CAS-BP qua Cổng C, 2–3 tuần sau khi nhận (không tính Tết), muộn nhất 14/03 (ngày chót, SAP mục 2; sửa 2026-12-22) | Nộp trước 09/04; không kịp thì muộn nhất cuối tháng 4, báo thầy |
| Đã nhận nhưng CAS-BP ra khỏi bài 1 (thêm 2026-12-22) | Chỉ Aurora-BP, sau khi văn bản đăng OSF; vì quá ngày chót thì từ 15/03 | Như dòng cuối, đếm từ ngày mở nhãn; nộp trước 09/04, không kịp thì muộn nhất cuối tháng 4 |
| Chưa nhận tới 20/02 | Chỉ Aurora-BP, Tuần 23 (22/02–28/02) | Đóng băng Tuần 23; v1 Tuần 24; nộp cuối tháng 3. Bài thiếu RQ-B, phân tích bước sóng và tuyên bố lặp lại ở hai bộ |

Trong thời gian chờ chỉ làm việc không cần nhãn: viết Introduction, Related Work, Methods, khung bài
với bảng và hình trống, phụ lục.

## 6. Rủi ro

| Rủi ro | Ảnh hưởng | Cách giảm |
| --- | --- | --- |
| CAS-BP duyệt chậm hoặc từ chối | Mất thiết kế 4 ngày, RQ-B và phân tích bước sóng; khả năng Q1 giảm; về muộn thì mở nhãn cả hai bộ lùi theo | Gửi đơn trước 11/12 (đã gửi 07/12); bộ đọc CAS-BP viết sẵn từ Tuần 14; ngày cắt 20/02 (sửa 2026-12-13, trước đó cắt ở Cổng C 29/01); bài 1 vẫn đứng được với Aurora-BP (mục 5.1) |
| Lịch ép làm sót lỗi (thêm 2026-12-13) | Sai số trong bảng, lỗi code phát hiện sau khi mở nhãn | Người thứ hai kiểm trước mỗi cổng (mục 2); test đáp án biết trước trước Cổng C; đối chiếu từng số với output trước khi gửi thầy |
| Dò chân sóng không ổn định (như PulseDB) | Trễ 2–3 tuần ở Giai đoạn 2 | Foot v1 có quy tắc cho đáy có gờ, đáy phẳng; SQI và tỷ lệ cặp R–foot hợp lệ ghi trong SAP; chỉnh trên nhóm phát triển |
| Aurora-BP ít cặp dùng được (thiếu ECG hoặc PPG ở một lần khám) | Khoảng tin cậy rộng | Đếm cặp ở Cổng A trước khi đầu tư; báo độ phủ. Đếm 2026-12-08 (mục 7.4): giao thức dao động kế 501 người theo cấu trúc file, 224 người qua ngưỡng chất lượng quang; chất lượng quang ở tay trên đùi kém hơn tay giơ, nên tỷ lệ tính được PAT ở nhóm phát triển phải xem trên phần chỉnh, sau Cổng B và trước lần chạy thử đầu tiên trên người được chấm (sửa 2026-12-17; SAP mục 5) |
| Kết quả "PAT không giúp" | Bài khó hơn để viết | Kết quả âm tính với khoảng tin cậy hẹp vẫn trả lời câu hỏi "có cần ECG trên đồng hồ"; δ khóa trước để đọc tương đương |
| Huy quá tải Tuần 12–14 | Trễ SAP hoặc G2 | Tách người dẫn (mục 2); SAP được lùi tới 03/01 nếu G2 cần, các cổng sau giữ nguyên |
| Vi phạm DUA vô ý (trộn nguồn, người không có tên giữ dữ liệu) | Mất quyền dùng dữ liệu | Thư mục riêng ngoài Git cho từng bộ; test chặn nạp hai nguồn; chỉ người có tên trong đơn giữ CAS-BP |

## 7. Quyết định đã chốt và việc còn mở

### 7.1. Thủ tục và dữ liệu (chốt 2026-12-02)

| Mục | Quyết định | Lý do |
| --- | --- | --- |
| Nêu Aurora-BP trong đề cương CAS-BP | Có ([hồ sơ CAS-BP](../literature/cas_bp_access_request.md) mục 4.6): hai bộ phân tích riêng, không gộp, không liên kết bản ghi, không dùng mô hình học từ bộ này cho bộ kia; xin xác nhận việc báo hai kết quả cạnh nhau | Không nói trước thì việc báo cạnh nhau có thể bị coi là vi phạm điều khoản "không kết hợp nguồn" khi bài đăng |
| Nơi lưu | Máy cá nhân của người có tên trong đơn: mã hóa ổ đĩa (Device encryption của Windows; không có thì dùng ổ chứa VeraCrypt), tài khoản có mật khẩu; ngoài thư mục repo và ngoài thư mục đồng bộ đám mây (ví dụ `D:\datasets\cas_bp\`, `D:\datasets\aurora_bp\`); code nhận đường dẫn qua config. **Lệch 2026-12-08:** bản Aurora-BP của Huy tải vào `D:\datasets\aurora_bp\` khi ổ chưa mã hóa; mã hóa trước khi đọc dạng sóng, ghi ngày khi xong. **Đã mã hóa 2026-12-10:** máy của Huy không bật được Device encryption, nên chép cả thư mục (dữ liệu Zenodo, danh sách nhóm phát triển, `gate_a_tools`) vào ổ chứa VeraCrypt `D:\datasets\aurora_bp.hc` (AES, NTFS, 10 GB; mount khi dùng); SHA-256 của 17/17 file khớp bản gốc, 8 file Zenodo khớp bảng ở mục 7.4; bản chưa mã hóa `D:\datasets\aurora_bp\` đã xóa cùng ngày (trên SSD, xóa không bảo đảm xóa hẳn dữ liệu cũ). Code nhận đường dẫn ổ đã mount qua config. Linh tải thẳng vào ổ đã mã hóa | DUA chỉ yêu cầu kiểm soát truy cập. Windows 11 Home không tạo được ổ ngoài mã hóa BitLocker |
| Hạn giữ dữ liệu | Đến 31/12/2027 rồi xóa; còn sửa bài thì xin gia hạn | Bài nộp khoảng 04/2027, vòng phản biện có thể cần chạy lại |
| Văn bản miễn xét duyệt | Không chờ văn bản để gửi đơn CAS-BP; đơn ghi "đã xin, gửi khi có" | Không để hạn 11/12 phụ thuộc thủ tục của trường |
| Người tải Aurora-BP | Linh và Huy, mỗi người tự tải (trang Zenodo: ai dùng phải tự lấy quyền truy cập, không chép cho nhau); Đức Anh chỉ xem bảng, hình tổng hợp. Tải sau khi thầy đồng ý và nhóm đọc xong DUA. Huy tải trước Cổng A; Linh tải khi bắt đầu làm với dữ liệu (sửa 2026-12-10), không cần cho Cổng A | Tải là chấp nhận DUA |
| Độ lặp lại của đặc trưng | Ghi trong đề cương CAS-BP; có đưa vào bài hay không quyết ở Cổng D | Không ghi thì sau này không được làm (dữ liệu chỉ dùng trong phạm vi đề cương); ưu tiên thấp nhất |
| Chân sóng PPG v1 | Tiếp tuyến cắt nhau: tiếp tuyến tại điểm dốc nhất của sườn lên cắt đường ngang qua cực tiểu ngay trước. Chỉnh tham số trên bản ghi thiết bị của nhóm và nhóm phát triển (khoảng 5 % người mỗi bộ, chỉ tín hiệu); ghi rõ chỉnh trên dữ liệu nào | Định nghĩa phổ biến nhất cho PAT; chỉnh thuật toán trên bộ này rồi áp sang bộ kia không phải kết hợp dữ liệu |

### 7.2. Thiết kế phân tích (chốt 2026-12-02, đưa nguyên vào SAP bài 1)

| Mục | Quyết định | Lý do và phương án đã cân nhắc |
| --- | --- | --- |
| δ | Cố định, chung cho hai bộ: δ_SBP = 2 mmHg, δ_DBP = 1,5 mmHg. σ_rep chỉ báo mô tả khi có cặp đo đúng định nghĩa (hai lần cuff liền nhau cùng điều kiện) | Ngưỡng diễn giải do nhóm chọn, trùng trần của SAP v1 để hai bài đọc cùng thước. Đã cân nhắc tính δ từ σ_rep của từng bộ (bỏ: phải mở cột huyết áp, và chênh cuff trước–sau của CAS-BP chứa cả biến đổi trong lượt) |
| Quy tắc kết luận | Riêng từng bộ. Trong mỗi bộ: Holm giữa SBP và DBP; kết luận chính cần PPG + ΔPAT tốt hơn PPG **và** tốt hơn zero-change (kiểm định giao–hợp như SAP v1 phương án A). Tuyên bố "lặp lại ở cả hai bộ" cho một đầu ra dùng p_lặp = max(p_Aurora, p_CAS), rồi Holm trên hai đầu ra. Câu viết sẵn: chỉ một bộ đạt → "chỉ xác nhận ở bộ đó"; hai ước lượng trái dấu, CI rộng → "chưa đủ bằng chứng về khác biệt". Không quy khác biệt cho một yếu tố; không phân tích gộp. Chỉ có Aurora-BP thì kết luận chỉ trên Aurora-BP. δ dùng để đọc CI (lợi ích ≥ δ, tương đương), không phải ngưỡng kiểm định | Thêm PAT mà vẫn thua zero-change thì không có giá trị dùng (N19 gặp ở SBP). Đã cân nhắc Holm trên cả 2 bộ × 2 đầu ra (bỏ: hai bộ là hai lần lặp độc lập, mỗi bộ một kết luận) |
| Nhãn CAS-BP | Nhãn một lượt = trung bình cuff trước và sau lượt (mỗi lần cuff là trung bình hai người đọc). Phân tích chính giữ mọi lượt có đủ cặp cuff hợp lệ; lọc chênh trước–sau > 12 mmHg SBP hoặc > 8 mmHg DBP chỉ là độ nhạy, báo số người và số lượt mất. Một lần cuff dùng chung cho hai lượt thì gắn cùng mã lần đo và ghi rõ nó được tính hai lần | Lọc theo biến động huyết áp là chọn lượt bằng chính nhãn; chênh trước–sau có thể là biến đổi sinh lý thật |
| Mốc CAS-BP | Lượt 1 ngày D (cuff + tín hiệu); lượt 1 hỏng thì lấy lượt hợp lệ đầu tiên của ngày D, báo số người phải thay. Chấm mọi lượt ở D+7, D+14, D+21. Lượt 2–3 ngày D chỉ cho phân tích cùng ngày; lượt dùng chung cuff với mốc thì bỏ khỏi phân tích đó. Độ nhạy: mốc là trung bình ba lượt ngày D (cả BP0 lẫn đặc trưng) | Một lần hiệu chuẩn như khi dùng thật |
| Mốc Aurora-BP | Một mốc duy nhất: phép đo ngồi đầu tiên ở lần khám đầu có đủ cuff, ECG, PPG, theo thứ tự tư thế định trước trong SAP. Chấm các phép đo ngồi ở lần quay lại, cùng vị trí tay nếu metadata có. Loại sau vận động, pha synthetic, pha ambulatory. Độ nhạy: mốc riêng cho từng tư thế. **Sửa 2026-12-08** (mục 7.4): ứng viên mốc chỉ ở cùng vị trí tay với tập chấm; dao động kế chỉ tay trên đùi, không lùi sang vị trí khác | Ghép mốc theo tư thế là hiệu chuẩn nhiều lần, trái câu hỏi "một lần hiệu chuẩn" |
| Tham chiếu Aurora-BP | Gộp hai giao thức (nghe tim, dao động kế); bootstrap giữ tỷ trọng giao thức; báo d và CI từng giao thức ngay cạnh số gộp. Metadata không cho thấy điều kiện đo tương ứng thì báo riêng từng giao thức. **Chốt 2026-12-08: không gộp** (mục 7.4); kiểm định xác nhận chỉ trên giao thức dao động kế | Mỗi người chỉ ở một giao thức, Δ trong người luôn cùng loại cuff; ước lượng gộp là hiệu ứng trung bình trên người Aurora-BP đủ điều kiện. Chênh giữa hai giao thức không quy cho loại cuff |
| Mô hình và baseline static | Ba mô hình xếp lớp, cùng tập biến nền: **static** = BP0 của đầu ra tương ứng + biến thời gian; **PPG** = static + đặc trưng PPG; **PPG + ΔPAT** = PPG + ΔPAT. Cặp so sánh chính chỉ khác ΔPAT. Biến thời gian: CAS-BP dùng số ngày danh định (7, 14, 21), không dùng giờ trong ngày (sửa 2026-12-22 theo SAP mục 3.3, chốt 2026-12-13: tài liệu công khai chỉ có thời gian tương đối); Aurora-BP dùng khoảng cách thật từ `date_time` nếu kiểm được, không thì không có biến thời gian. Phân tích phụ: mô hình chỉ ΔPAT hiệu chuẩn theo người | BP0 vào cả ba mô hình để static là đối chứng công bằng (bắt được hồi quy về trung bình). Đã cân nhắc static không có BP0 (bỏ) và hai baseline static theo giờ và theo ngày (bỏ: gộp vào một) |
| Bước sóng PAT chính trên CAS-BP | Hồng ngoại, chốt trước khi xem dữ liệu; đỏ, vàng, xanh lam là thăm dò. Aurora-BP chỉ có xanh lá | Kênh chuẩn khi đo ở ngón tay; bài gốc dùng kênh này khi so tổ hợp tín hiệu. CAS-BP không có xanh lá nên kết quả chỉ so với thiết bị ở mức kết luận |
| Cách tính MAE | Một dự đoán mỗi lượt → trung bình các lượt trong ngày → trung bình các ngày trong người → trung bình đều theo người. Ngày không có lượt hợp lệ thì bỏ ngày đó, báo số ngày mất | Mỗi người nặng như nhau, không để người có nhiều lượt chi phối |
| RQ-B | d_s(D+21) − d_s(D+7) trên người có cả hai ngày; phân tích phụ, báo ước lượng và CI, không đưa vào họ kiểm định chính; báo số người mất | Tránh so hai nhóm người khác nhau |
| Tập chấm chung | Hai mô hình chấm trên đúng cùng người, mốc, lượt và cửa sổ (lượt không tính được PAT thì loại khỏi cả hai). Báo riêng tỷ lệ lượt có PPG dùng được nhưng không tính được PAT. Đặc trưng PPG không phụ thuộc ECG | So ghép cặp chỉ có nghĩa trên cùng tập |
| Huấn luyện và suy luận | Nhóm phát triển (khoảng 5 % người mỗi bộ, seed ghi trong SAP) loại khỏi mọi đánh giá. Phần còn lại: 5 fold ngoài theo người; chuẩn hóa và chọn α của Ridge (lưới cố định, 5 fold trong) chỉ trên phần train của từng fold; mọi người được chấm một lần bằng dự đoán ngoài fold. CI: bootstrap theo người 10 000 lượt trên dự đoán ngoài fold, seed cố định | Không có tập test riêng vì không chọn gì trên dữ liệu chấm. Giới hạn ghi trong bài: bootstrap trên dự đoán đã cố định không phản ánh hết biến thiên do các tập train chồng lấp |

### 7.3. Còn mở

- SAP bài 1 ([`sap_paper1_v0.md`](../protocol/sap_paper1_v0.md)): khóa 2026-12-28, có commit khóa và bản
  kê Cổng B (mục 5). Còn thiếu đăng ký OSF công khai; có rồi thì ghi đường dẫn vào mục 5. Các
  mục "điền trước Cổng B" (mục 13 của SAP) của Aurora-BP đã chốt, foot v1 cho bài 1 duyệt 2026-12-24;
  của CAS-BP chốt qua phụ lục có ngày khi nhận dữ liệu (mục 2 của SAP).
- Đơn CAS-BP **đã gửi 2026-12-07** (thầy đứng PI, ký, gửi từ email cơ quan tới
  `fenmiao@uestc.edu.cn`; địa chỉ SIAT đã bị khóa); chờ trả lời. Ngày cắt 20/02/2027 (mục 5.1).
- Thầy **đã nhận trách nhiệm DUA Aurora-BP** (ghi nhận 2026-12-08). Huy đã tải bản thứ nhất ngày
  2026-12-08, kiểm kê và đếm không mở cột huyết áp (mục 7.4). Linh đã review script đếm; Cổng A
  đạt, ghi 2026-12-13 (mục 7.4). Bản của Huy đã mã hóa 2026-12-10 (mục 7.1).
- Kiểm khi có dữ liệu, chỉ bằng cấu trúc file và tín hiệu (không xem huyết áp): cuff CAS-BP có dùng
  chung giữa các lượt không, chốt trong phụ lục (sửa 2026-12-22: không còn kiểm giờ trong ngày của
  CAS-BP, vì mô hình không dùng). Các mục của
  Aurora-BP đã kiểm 2026-12-08 (mục 7.4), dấu hiệu lần cuff đo lại kiểm 2026-12-17: không có hàng trùng,
  không loại hàng nào (SAP mục 3.2).

### 7.4. Cổng A: kiểm kê, số cặp và quyết định (2026-12-08)

**Nguồn số liệu.** Bản tải của Huy ngày 2026-12-08 từ Zenodo (DOI 10.5281/zenodo.19099166), md5 của
cả 8 file khớp số Zenodo công bố. Chỉ đọc danh sách cột cho phép (`pid`, `phase`, `measurement`,
`date_time`, `duration`, `optical_quality`, `pressure_quality`, `waveform_file_path`,
`waveforms_generated`), dòng tiêu đề của các bảng, và tên file trong hai file zip (không giải nén,
không mở file sóng). `participants.tsv` chỉ đếm dòng. Sửa 2026-12-10: `duration` và
`pressure_quality` có trong danh sách nạp nhưng không dùng cho quyết định nào; từ nay
`pressure_quality` không còn được đọc, còn `duration` (có thể đi theo huyết áp) chỉ đọc cho nhóm phát
triển ([SAP bài 1](../protocol/sap_paper1_v0.md) mục 2).

SHA-256 của bản tải:

| File | SHA-256 |
| --- | --- |
| `DataUseAgreement_AuroraBPStudyData.pdf` | `6906b75bb1280888d186a56d1b89ce6fc62035f083a2eb4c5cbe3c52753160dd` |
| `README.md` | `ef663d00eafac7b806fa595443ac348bca0f5676cebe7d1ff6dedc3b3abba4e9` |
| `participants.tsv` | `eacae7417eb6d69410fcf2fd3ae44fd3e20ca54382c3593c21da45db20b2c6cd` |
| `features.tsv` | `33aebbe30ae0f71bd81b356dc8ea5d91bd0e1f61ec7a109261c390128ec18c1e` |
| `measurements_auscultatory.tsv` | `080155b797e76f7bfab2a359dc3b58b109142731d2a8bdba76c7e91a4e26ea81` |
| `measurements_oscillometric.tsv` | `a2ef200d935fdf1caf1d6e97cd5f6fa58bb92bb2911d21f8e94f7ce7803c6224` |
| `measurements_auscultatory.zip` | `1d34d7782e3e4cd58f3eaa674e9170cb1e838cadb2ae464f4d86e951a6c72a0f` |
| `measurements_oscillometric.zip` | `313f362d765f1f9252599881141651b36d81d7cd51042b9156d8f6dd6c64d695` |

**Cấu trúc.**

- 1 221 mã: 673 nghe tim, 548 dao động kế; `participants.tsv` có 1 221 dòng.
- Hai file zip có 11 427 và 27 196 file sóng, đúng bằng số dòng có đường dẫn file sóng trong hai
  bảng phép đo.
- Mọi người đều có ngày đầu là 2018-01-01 (ngày bị dịch theo từng người); hai lần khám cách nhau
  0,8–1,4 ngày.
- Nhãn tư thế, vị trí tay và các quy tắc chốt từ cấu trúc file: [SAP bài 1](../protocol/sap_paper1_v0.md)
  mục 2, 3.1, 3.2, 9 và 13.

**Số người có cặp** (ngoài nhóm phát triển; chưa áp quy tắc cuff hợp lệ nên là cận trên):

| Tập | Mã | Nhóm phát triển | Có cặp theo cấu trúc file | Qua `optical_quality` ≥ 0,65 |
| --- | --- | --- | --- | --- |
| Dao động kế, tay trên đùi (xác nhận) | 548 | 28 | 501 | **224** |
| Dao động kế, tay giơ (độ nhạy) | 548 | 28 | 504 | 355 |
| Nghe tim, ngồi (mô tả) | 673 | 34 | 434 người, 1 288 hàng chấm | 386 người, 1 084 hàng chấm |

"Có cặp" là có mốc và ít nhất một hàng chấm cùng vị trí tay ở lần quay lại, cả hai có file sóng.
Ở cột chất lượng, ngưỡng cũng áp khi xét mốc, nên ở giao thức nghe tim mốc có thể lùi sang phép đo
ngồi kế tiếp (cùng vị trí tay).

**Quyết định (chốt 2026-12-08):**

| Mục | Quyết định | Lý do |
| --- | --- | --- |
| Đi tiếp hay dừng | **Đi tiếp có điều kiện.** Ghi Cổng A đạt ngày 11/12 khi Linh đã review script đếm (`gate_a_count.py`, Huy gửi riêng script, không kèm dữ liệu): đối chiếu từng quy tắc lọc, ghép cặp và ngưỡng với SAP mục 3.2, nhận xét ghi lại. Review ra lỗi thì Huy sửa, chạy lại, ghi số mới vào bảng trên rồi mới xét ngưỡng. **Cổng A đạt, ghi 2026-12-13:** Linh đã review script đếm, không có lỗi cần sửa; số đếm giữ nguyên (224 người ở dòng xác nhận) **Sửa 2026-12-10:** bỏ yêu cầu Linh tải bản riêng, khớp SHA-256 và tự đếm | md5 của bản tải đã khớp Zenodo, nên bản thứ hai giống hệt, khớp SHA-256 không bắt thêm lỗi. Rủi ro còn lại là logic đếm sai, việc này review script bắt được mà không cần tải |
| Ngưỡng "đủ cặp" | ≥ 200 người ở dòng xác nhận, cột chất lượng (đang có 224). Đây là mục tiêu khả thi, không phải tính cỡ mẫu. Ngưỡng đặt khi đã thấy số đếm (235 người tay trên đùi qua ngưỡng chất lượng, trước khi bỏ nhóm phát triển), nên là quyết định khả thi hồi cứu và được ghi như vậy trong đăng ký OSF (SAP bài 1 mục 2, ghi 2026-12-10). Để tham khảo: với SD(d_s) = 4δ, một phép so ở mức một phía 1,25 % cần khoảng 200 người để có lực 90 % khi θ = −δ. Phép tính này chưa gồm kiểm định giao–hợp, Holm và p lớn hơn của hai cách | Cột chất lượng quang chỉ phản ánh gần đúng tỷ lệ mất tín hiệu, không bắt được lỗi ECG, chân sóng hay cuff. Độ nhạy của khả năng phát hiện theo tỷ lệ giữ cặp: thiết kế khóa ở Cổng B, kết quả đăng ở Cổng C (sửa 2026-12-17; SAP mục 7, 13); mẫu số chính 501 người theo cấu trúc file, 224 là kịch bản phụ |
| Đếm không mở huyết áp | Chỉ đọc danh sách cột cho phép, kể cả không đọc cột huyết áp để xem ô trống. Quy tắc cuff hợp lệ chỉ chạy khi mở nhãn | SAP mục 2 |
| Hai giao thức | **Không gộp.** Kiểm định xác nhận chỉ trên giao thức dao động kế; giao thức nghe tim là ước lượng mô tả định trước, luôn báo cạnh nhau | Điều kiện gộp không đạt (SAP mục 3.2). Bài gốc kết luận loại tham chiếu và tư thế so với lúc hiệu chuẩn đều ảnh hưởng sai số |
| Mốc dao động kế | **Chỉ tay trên đùi**, không lùi sang vị trí khác; tay giơ là độ nhạy định trước | Tay giơ phải tự giữ tay, có thể đổi huyết áp, PEP và gây chuyển động; cửa sổ trước cuff có thể chứa lúc nâng tay. Tay giơ có nhiều người qua ngưỡng chất lượng hơn (355 so với 224), nhưng chọn theo số đó là chọn theo dữ liệu. Bài gốc: độ lệch chuẩn sai số SBP giảm 15–20 % khi chỉ xét đúng tư thế lúc hiệu chuẩn |
| Công sức | Dự báo **108 giờ người**, tính cả hai người. Đọc dữ liệu có che nhãn, đọc thẳng từ zip: 8. Rút nhóm phát triển, kiểm kê, đếm, review script đếm: 4. Chỉnh xử lý ECG, PPG: 18. Kiểm cửa sổ: 6. Đặc trưng: 8. Ridge với fold lồng nhau và trọng số: 10. Gộp theo ngày, giá trị p, giao–hợp, Holm (dùng chung với CAS-BP): 12. Test đáp án biết trước: 14. Chạy thử với nhãn tổng hợp: 4. Bảng, hình: 8. Dự phòng lỗi file nén, lệch thời gian: 8. XGBoost: 2. Mục thăm dò: 6. Ghi giờ trong báo cáo tuần | Vượt 120 giờ ở Cổng B hoặc C thì bỏ lần lượt phân tích cùng ngày và σ_rep của giao thức nghe tim, rồi XGBoost, rồi xét lại. Không bỏ độ nhạy mốc theo vị trí và phần báo độ phủ ΔPAT (chốt 2026-12-02) |
| Nơi lưu | Bản của Huy đã mã hóa 2026-12-10 (ổ chứa VeraCrypt); Linh, khi tải, tải thẳng vào ổ đã mã hóa (mục 7.1) | DUA i.D, i.E |
| Không có CAS-BP tới ngày cắt 20/02 (sửa 2026-12-13, trước đó: ở Cổng C) | Bài đi tiếp với Aurora-BP; kết luận giới hạn ở phép đo ngồi, cổ tay, ngày hôm sau; không có tuyên bố lặp lại; giao thức nghe tim chỉ là so sánh trong cùng bộ | Mục 5, 5.1 |
| Người làm | Huy: tải, kiểm kê, đếm bản thứ nhất (xong 08/12). Linh: review script đếm trước 11/12 (sửa 2026-12-10); xong, ghi 2026-12-13. Cả nhóm ghi Cổng A | Mục 7.1 |

Script đếm (`gate_a_tools\gate_a_count.py`) và danh sách nhóm phát triển nằm ngoài repo, trong
ổ chứa VeraCrypt `D:\datasets\aurora_bp.hc` trên máy của Huy (từ 2026-12-10); script không chứa dữ liệu, danh sách là dữ liệu mức bản
ghi (SAP mục 3.1).

### 7.5. Rút còn 12 tuần (chốt 2026-12-13)

| Mục | Quyết định | Lý do |
| --- | --- | --- |
| Độ dài | 12 tuần làm việc tính từ Tuần 11, trừ Tết: bản thảo đủ và gói nộp xong cuối Tuần 24 (07/03/2027), nộp khi thầy đồng ý (mục tiêu Tuần 25). Giữ nguyên RQ-A, RQ-B, đối chứng, phân tích phụ, SAP và các cổng A, B | Công sức dự báo nhỏ (Aurora-BP 108 giờ người, mục 7.4); lịch 16 tuần dài vì chờ chứ không vì khối lượng. Rút bằng cách viết song song với code, viết sẵn bộ đọc CAS-BP và mở nhãn trước Tết |
| Mở nhãn | Đường chính: cả hai bộ Tuần 19, sau Cổng C; Cổng D từ 28/02 lên 21/02 | Đưa kết quả về trước Tết để sau Tết chỉ còn viết và thầy đọc |
| Ngày cắt CAS-BP | 20/02/2027. Chưa nhận dữ liệu thì bài 1 chỉ dùng Aurora-BP; nhận trước ngày này thì vào bài 1, nộp muộn nhất 09/04 (mục 5.1), trừ khi CAS-BP ra khỏi bài 1 theo SAP mục 2 (sửa 2026-12-22) | Phía CAS-BP có thể trả lời rất muộn hoặc không trả lời; có ngày cắt thì lịch không treo. 20/02 cộng 2–3 tuần làm CAS-BP và 1 tuần đưa vào bài vẫn kịp 09/04 |
| Thứ tự mở nhãn | Không mở nhãn Aurora-BP khi CAS-BP đã nhận nhưng chưa qua Cổng C, hoặc khi chưa tới ngày cắt. **Sửa 2026-12-22:** theo ba điều ở mục 5.1; CAS-BP đã qua Cổng C thì mở được trước ngày cắt | Giữ CAS-BP là lần lặp lại độc lập: không chỉnh đường xử lý CAS-BP sau khi đã thấy kết quả Aurora-BP |
| Khối lượng | Linh khoảng 15–20 giờ/tuần cho Aurora-BP ở Tuần 15–17; Huy làm CAS-BP, thống kê và viết cùng lúc; người thứ hai kiểm trước mỗi cổng (mục 2) | Khối lượng mỗi tuần tăng thì thời gian kiểm lỗi phải ghi thành việc riêng |
| Tên file | Giữ `PAPER1_PUBLIC_DATA_16W.md` | Tránh làm hỏng các liên kết đang trỏ tới file |
