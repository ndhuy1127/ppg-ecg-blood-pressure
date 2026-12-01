# Kế hoạch 16 tuần: bài 1 trên dữ liệu công khai (Aurora-BP, CAS-BP)

> **Trạng thái:** bản nháp 2026-12-01, chờ nhóm chốt. Chạy song song với phần cứng; phần cứng
> vẫn theo kế hoạch tuần (`WEEK_NN.md`).
>
> **Khung thời gian:** Tuần 11 (30/11/2026) tới Tuần 29 (09/04/2027): 17 tuần làm việc, Tuần
> 20–21 nghỉ Tết (mùng 1 là 06/02/2027). Hạn nộp bài 1: **09/04/2027**.

## 1. Bài 1 là gì

| Mục | Nội dung |
| --- | --- |
| Câu hỏi chính (RQ-A) | Chỉ dùng cuff và tín hiệu ở lần đo ban đầu làm mốc hiệu chuẩn, thêm duy nhất ΔPAT (đỉnh R → chân sóng PPG) vào cùng mô hình đặc trưng PPG làm thay đổi MAE theo người của ΔSBP, ΔDBP ở **ngày sau** bao nhiêu, so với cùng mô hình chỉ PPG? Trả lời riêng trên Aurora-BP (PPG cổ tay, buổi quay lại sau ≥ 24 giờ) và CAS-BP (PPG ngón tay, 1–3 tuần sau), riêng SBP và DBP |
| Câu hỏi phụ (RQ-B, chỉ CAS-BP) | Hiệu sai số (PPG + PAT − PPG) ở D+21 khác ở D+7 bao nhiêu, tức tương tác giữa PAT và thời gian từ lúc hiệu chuẩn. Không báo lại riêng việc sai số tăng theo thời gian vì đã có (N45, N6) |
| Đối chứng bắt buộc | Zero-change; baseline "static" (BP hiệu chuẩn cộng giờ trong ngày hoặc thời gian từ lúc hiệu chuẩn, như S4 và N44); phân tích phụ: mô hình chỉ ΔPAT hiệu chuẩn theo người (nối với N19) |
| Phân tích phụ, không gọi là câu hỏi | (1) Cùng ngày so với khác ngày: kiểm tra nội bộ, trích N45, N4. (2) Bước sóng, chỉ CAS-BP, thăm dò: thêm lần lượt ΔPAT tới hồng ngoại, đỏ, vàng, xanh lam vào cùng mô hình, có hiệu chỉnh đa so sánh, trích N46; Aurora-BP chỉ có xanh lá nên không xếp hạng chung. (3) Phụ lục: SD trong người của PAT và đặc trưng PPG ở các cặp ngày có cuff gần nhau, trích N49, N50 |
| Định vị | Khác N43 (mốc hiệu chuẩn dùng cả dữ liệu đem chấm, cùng ca mổ), N44 (Aurora-BP, bỏ PAT), N19 (không có nhánh PPG), S4 (không tách riêng PAT), N6 (chỉ so tổ hợp tín hiệu khi không hiệu chuẩn). Mã nguồn theo [tổng quan 2026-10-29](../literature/literature_update_2026-10-29.md) mục 3.4, 5.4. Sửa 2026-12-01 |
| Dữ liệu | Aurora-BP (PPG cổ tay MAX30101, hai lần khám cách ≥ 24 giờ). CAS-BP Dataset-1 nếu được cấp quyền kịp (1 272 người, PPG ngón tay 4 bước sóng, 4 ngày cách 1 tuần) |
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

Mỗi tuần Huy gánh cả hai nhánh, nên Tuần 12–14 (SAP, đơn, G2 cùng lúc) là tuần nặng nhất. Nguyên
tắc: G2 do Đức Anh dẫn, SAP do Huy dẫn, Aurora do Linh dẫn; không ai dẫn hai việc găng cùng tuần.

## 3. Lịch theo tuần

### Giai đoạn 0: thủ tục và định vị (Tuần 11–12)

| Tuần | Việc | Người | Đầu ra |
| --- | --- | --- | --- |
| 11 (30/11–06/12) | Báo thầy hướng hai bài; xin thầy đồng ý đứng PI đơn CAS-BP và chịu trách nhiệm DUA Aurora-BP | Huy | Email đồng ý của thầy |
| 11 | Soạn đơn CAS-BP và đề cương 2–3 trang: RQ-A, RQ-B và mọi phân tích phụ ở mục 1 (DUA chỉ cho dùng trong phạm vi đề cương), cách lưu trữ, danh sách người được truy cập (Huy, Linh, thầy) | Huy | Bản nháp đơn và đề cương gửi thầy |
| 11 | Đọc PDF DUA gốc của Aurora-BP cùng thầy: cấm kết hợp nguồn, cấm phần mềm chẩn đoán, điều khoản đạo đức | Linh, Huy | Ghi chú điều khoản vào [ghi chép Aurora-BP](../literature/aurora_bp_access_and_variables.md) |
| 11–12 | Đọc toàn văn: bài gốc CAS-BP (kiểm Hình 5, Hình 8, Bảng V), bài JBHI 2025 về PPG nhiều bước sóng tự hiệu chuẩn, bài IEEE Sensors 2026 về mô hình phân tầng, N46 (bước sóng), N44 (phần sau Bảng 3). N19, N43 đã đọc ngày 2026-12-01 | Huy | Bảng so thiết kế bài 1 với N6, S4, N19, N43, N44 |
| 12 (07/12–13/12) | Thầy ký và gửi đơn CAS-BP từ email cơ quan; xin văn bản xác nhận miễn xét duyệt cho nhánh dữ liệu công khai | Thầy, Huy | Đơn đã gửi (**hạn 11/12**) |
| 12 | Tải Aurora-BP; kiểm kê file, hash; bảng đối sánh biến; đếm số cặp dùng được; ước lượng công sức (trần 120 giờ) **mà không mở cột huyết áp** | Linh | Bảng đối sánh và số cặp |
| 12 | **Cổng A (11/12):** đi tiếp hay dừng Aurora-BP | Cả nhóm | Quyết định ghi kèm ngày |
| 12 | Tách tài liệu câu hỏi nghiên cứu thành phần bài 1 và bài 2 | Huy | RQ bài 1 có commit |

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

| Tuần | Việc | Người | Đầu ra |
| --- | --- | --- | --- |
| 13–14 | Aurora: đọc dữ liệu, kiểm kê có hash, cấu trúc người → lần khám → lần đo | Linh | Module và test |
| 13–15 | Module dùng chung: tạo nhãn ΔBP từ cuff, hiệu chuẩn theo người, chạy mô hình, đánh giá; test chặn nạp hai nguồn trong một lần chạy | Huy | Module và test |
| 15–16 | Aurora: lọc, mốc R, chân sóng theo foot v1, cặp R–foot, SQI, đặc trưng PPG; chỉnh trên nhóm phát triển | Linh | Hình kiểm tra trên nhóm phát triển |
| 15 (28/12–03/01) | Nghỉ 01/01. Viết sớm: Introduction, Related Work | Huy | Bản nháp hai mục |
| 16–17 | CAS-BP (nếu đã có dữ liệu): đọc dữ liệu, kiểm kê, nhãn trước/sau, PAT theo 4 bước sóng (bước sóng là phân tích phụ) | Huy | Module và test |
| 17 | Aurora: chạy thử toàn bộ với nhãn bị che (nhãn ngẫu nhiên hóa), sinh đủ bảng và hình trống | Linh | Lần chạy thử không lỗi |
| 18 | CAS-BP: chạy thử với nhãn bị che | Huy | Lần chạy thử không lỗi |
| 17–19 | Viết sớm: Methods (dữ liệu, xử lý tín hiệu, mô hình, thống kê) theo đúng SAP | Huy, Linh | Bản nháp Methods |
| 19 (25/01–31/01) | **Cổng C (29/01):** CAS-BP đã có và chạy thử đạt thì vào bài 1; chưa có thì bài 1 chỉ dùng Aurora-BP, CAS-BP chuyển sang bài sau | Cả nhóm | Quyết định ghi kèm ngày |
| 19 | Khóa đường xử lý: commit, hash môi trường | Huy, Linh | Commit khóa code |

### Tết (Tuần 20–21, 01/02–14/02)

Không đặt việc. Đọc lại bản nháp nếu có thời gian.

### Giai đoạn 3: chạy chính (Tuần 22–23)

| Tuần | Việc | Người | Đầu ra |
| --- | --- | --- | --- |
| 22 (15/02–21/02) | Mở nhãn; chạy **một lần** theo SAP trên từng bộ: RQ-A, RQ-B, các đối chứng, các phân tích phụ, độ nhạy XGBoost | Linh (Aurora), Huy (CAS-BP) | `runs/` có provenance đầy đủ |
| 22–23 | Kiểm tra kết quả: đối chiếu số người, số nhãn, tỷ lệ mất PAT; ghi mọi sai lệch so với SAP kèm lý do | Huy, Linh | Bảng sai lệch so với SAP |
| 23 (22/02–28/02) | Đóng băng kết quả: snapshot, hash, bảng và hình sinh bằng script | Huy | Thư mục kết quả bất biến |

### Giai đoạn 4: viết bài (Tuần 23–27)

| Tuần | Việc | Người | Đầu ra |
| --- | --- | --- | --- |
| 23–24 | Results; hình chính (hiệu sai số theo người, theo ngày); hình phụ theo bước sóng | Huy | Bản nháp Results |
| 24–25 | Discussion: so với N6, S4, N19, N43, N44; giới hạn (khác quần thể, vị trí PPG, tham chiếu); ý nghĩa cho thiết bị đeo cổ tay | Huy | Bản thảo v1 đủ mục |
| 25 | Phụ lục: chi tiết SAP, sai lệch, kiểm tra chất lượng tín hiệu; tuyên bố dữ liệu và code | Linh | Phụ lục |
| 25 (08/03–14/03) | Chọn 2–3 tạp chí theo kết quả thật (thử Q1 trước, ví dụ IEEE JBHI); kiểm hạng Q trên SJR/JCR | Huy, thầy | Danh sách tạp chí |
| 26 (15/03–21/03) | Thầy đọc bản thảo v1; review chéo trong nhóm | Thầy, Linh, Đức Anh | Góp ý |
| 27 (22/03–28/03) | Sửa theo góp ý; bản thảo v2 | Huy | Bản thảo v2 |

### Giai đoạn 5: nộp (Tuần 28–29)

| Tuần | Việc | Người | Đầu ra |
| --- | --- | --- | --- |
| 28 (29/03–04/04) | Định dạng theo tạp chí; thư gửi biên tập; kiểm tham khảo; preprint nếu tạp chí cho phép | Huy | Gói nộp |
| 29 (05/04–11/04) | **Thầy đồng ý nộp; nộp trước 09/04** | Thầy, Huy | Bằng chứng đã nộp |

## 4. Nhánh phần cứng chạy song song (tóm tắt)

| Tuần | Mốc phần cứng | Liên quan bài 1 |
| --- | --- | --- |
| 11–14 | G2 trên bàn (06/12, muộn nhất 27/12): bring-up, đồng bộ 10 phút, chạy liên tục 120 phút | Không phụ thuộc |
| 12–14 | Định nghĩa foot v1 (25/12) | **Dùng chung**: foot v1 áp cho Aurora, CAS-BP và thiết bị |
| 15–19 | Theo kế hoạch tuần: ứng dụng buổi đo, kiểm logger, chuẩn bị pilot | Thiết bị đã chốt kênh xanh lá cho PAT (duyệt 2026-11-14), cùng màu với Aurora-BP; phân tích bước sóng trên CAS-BP chỉ là thăm dò, không chặn phần cứng |
| 22 trở đi | Theo kế hoạch tuần | Kết quả bài 1 (δ, độ ổn định đặc trưng) đưa vào SAP bài 2 trước khi khóa |

Thời điểm nộp hồ sơ đạo đức cho bài 2 không thuộc kế hoạch này.

## 5. Các cổng

| Cổng | Ngày | Điều kiện đạt | Không đạt thì |
| --- | --- | --- | --- |
| A: Aurora-BP | 11/12/2026 | Thầy chịu trách nhiệm DUA; DUA cho phép phân tích và công bố; bảng đối sánh biến; đủ cặp dùng được; công sức ≤ 120 giờ | Bài 1 chỉ dựa vào CAS-BP; nếu CAS-BP cũng không có thì dừng bài 1, ghi lý do |
| B: khóa SAP | 27/12/2026 | Commit khóa có ngày; đăng ký công khai; foot v1 đã duyệt | Không mở nhãn; lùi lịch tương ứng |
| C: dữ liệu và đường xử lý | 29/01/2027 | Chạy thử với nhãn bị che không lỗi trên mỗi bộ dùng; CAS-BP đã cấp quyền thì vào bài | Bài 1 chỉ dùng Aurora-BP; CAS-BP chuyển sang bài sau, cần SAP bổ sung riêng |
| D: kết quả đóng băng | 28/02/2027 | Snapshot bất biến; bảng sai lệch so với SAP | Không viết Results trên kết quả chưa đóng băng |
| E: nộp | 09/04/2027 | Thầy đồng ý; gói nộp đủ | Nộp muộn nhất cuối tháng 4; báo thầy |

## 6. Rủi ro

| Rủi ro | Ảnh hưởng | Cách giảm |
| --- | --- | --- |
| CAS-BP duyệt chậm hoặc từ chối | Mất thiết kế 4 ngày, RQ-B và phân tích bước sóng; khả năng Q1 giảm | Gửi đơn trước 11/12; Cổng C cắt ngày 29/01; bài 1 vẫn đứng được với Aurora-BP |
| Dò chân sóng không ổn định (như PulseDB) | Trễ 2–3 tuần ở Giai đoạn 2 | Foot v1 có quy tắc cho đáy có gờ, đáy phẳng; SQI và tỷ lệ cặp R–foot hợp lệ ghi trong SAP; chỉnh trên nhóm phát triển |
| Aurora-BP ít cặp dùng được (thiếu ECG hoặc PPG ở một lần khám) | Khoảng tin cậy rộng | Đếm cặp ở Cổng A trước khi đầu tư; báo độ phủ |
| Kết quả "PAT không giúp" | Bài khó hơn để viết | Kết quả âm tính với khoảng tin cậy hẹp vẫn trả lời câu hỏi "có cần ECG trên đồng hồ"; δ khóa trước để đọc tương đương |
| Huy quá tải Tuần 12–14 | Trễ SAP hoặc G2 | Tách người dẫn (mục 2); SAP được lùi tới 03/01 nếu G2 cần, các cổng sau giữ nguyên |
| Vi phạm DUA vô ý (trộn nguồn, người không có tên giữ dữ liệu) | Mất quyền dùng dữ liệu | Thư mục riêng ngoài Git cho từng bộ; test chặn nạp hai nguồn; chỉ người có tên trong đơn giữ CAS-BP |

## 7. Việc còn mở trước khi chốt kế hoạch

- Thầy đồng ý đứng PI và nhận trách nhiệm DUA.
- Quy tắc δ cho bài 1: lấy từ độ lặp lại của cuff tham chiếu trong chính bộ dữ liệu (cần mở biến
  huyết áp, nên phải làm sau Cổng B theo quy tắc đã khóa) hay từ nguồn ngoài; chốt trong SAP.
- Aurora-BP: dùng nhánh tham chiếu nào (nghe tim, dao động kế, hay cả hai báo riêng).
- Có đưa phân tích phụ về độ ổn định đặc trưng vào bài 1 hay để riêng cho SAP bài 2.
- Baseline static dùng biến thời gian nào: giờ trong ngày (như S4) hay thời gian từ lúc hiệu chuẩn
  (như N44); có thể đăng ký cả hai, một chính một phụ.
