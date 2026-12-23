# Câu hỏi nghiên cứu bài 1: ΔPAT sau một lần hiệu chuẩn trên Aurora-BP và CAS-BP

> **Ngày lập:** 2026-12-11. Tách từ [kế hoạch bài 1](plans/PAPER1_PUBLIC_DATA_16W.md) mục 1,
> [tổng quan 2026-10-29](literature/literature_update_2026-10-29.md) mục 5.4 và
> [câu hỏi nghiên cứu v0.4](research_questions_v0.1.md) mục 1; tài liệu v0.4 nay chỉ dành cho bài 2.
>
> **Vai trò:** vì sao hỏi, đối chứng nào cần có, và bài 1 khác các bài đã có ở đâu. Phát biểu dùng để
> khóa, estimand và mọi quy tắc phân tích nằm ở [SAP bài 1](protocol/sap_paper1_v0.md) (khóa ở Cổng
> B, 27/12/2026); hai tài liệu lệch nhau thì theo SAP. Mã nguồn (N6, S4, …) theo
> [tổng quan 2026-10-29](literature/literature_update_2026-10-29.md); mức đã đọc ở dòng cuối bảng
> mục 4 và ở mục 5.
>
> **Bài 2** (thiết bị của nhóm): [câu hỏi nghiên cứu](research_questions_v0.1.md) và
> [SAP v1](protocol/sap_v1.md).

## 1. Vấn đề

Sau một lần hiệu chuẩn bằng cuff, giữ nguyên giá trị cuff (zero-change) đã là dự đoán khó vượt
([câu hỏi nghiên cứu bài 2](research_questions_v0.1.md) mục 1, vấn đề 1). PAT = PEP + PTT, nên thêm
ECG có giúp hay không là câu hỏi thực nghiệm. Trên chính hai bộ dữ liệu của bài 1, các kết quả hiện
có chưa định lượng cùng một hiệu ứng:

- **CAS-BP (N6).** Ba mô hình gọi là "PTT", hiệu chuẩn theo từng người bằng ngày D, có MAE SBP
  9,20–9,26 mmHg, cao hơn baseline có hiệu chuẩn (8,46). Chỉ hai trong ba dùng PAT, và ở một trong
  hai, DBP tính từ PIR. Tổ hợp tín hiệu chỉ được so ở mô hình không hiệu chuẩn: Bảng A2 có PPG hồng
  ngoại 9,99 và ECG + PPG hồng ngoại 9,90 mmHg (SBP, AdaBoost), không có kiểm định trực tiếp cho cặp
  này.
- **Aurora-BP (N19).** Mô hình PAT tốt nhất có MAE SBP cao hơn baseline giữ BP lúc nghỉ về số trị
  (14,23 so với 13,04 mmHg; p = 0,118) và MAE DBP thấp hơn (9,67 so với 10,91; p = 0,0018). Có
  102/307 người khớp được mô hình, tập người chấm đổi theo mốc chân sóng, tập chấm gộp pha lưu động
  với buổi quay lại, và không có mô hình PPG.
- **Aurora-BP (S4).** Nhóm "optical" (thêm rPAT, 1/rPAT, độ dài nhịp, HR và HRV tính từ ECG) có SD sai
  số SBP 10,0 mmHg so với 10,1 của nhóm "smart watch" chỉ có PPG (tham chiếu nghe tim). Hai nhóm khác
  nhau ở nhiều đặc trưng, nên chênh lệch này không ước lượng được phần riêng của PAT.

Bài gần nhất về thiết kế trên Aurora-BP (N44) so ghép cặp khối PPG sau hiệu chuẩn nhưng bỏ PAT; bài
thêm đúng PAT vào bộ đặc trưng PPG (N43) dùng mốc hiệu chuẩn có cả dữ liệu đem chấm (mục 4).

## 2. Câu hỏi

Tóm tắt; phát biểu chính thức ở SAP bài 1 mục 1, estimand ở mục 4, quy tắc kết luận ở mục 8.

- **RQ-A (chính).** Hai mô hình ridge cùng có BP₀, biến thời gian và bốn đặc trưng PPG lấy hiệu so
  với mốc; một mô hình thêm ΔPAT. Mốc hiệu chuẩn chỉ là lần đo ban đầu. Hỏi MAE theo người của ΔSBP,
  ΔDBP ở lần khám sau thay đổi bao nhiêu khi thêm ΔPAT; riêng Aurora-BP và CAS-BP, riêng SBP và DBP.
  Bộ đầu vào chỉ khác ΔPAT; mỗi mô hình tự chọn mức phạt theo cùng một quy tắc.
- **RQ-B (phụ, chỉ CAS-BP).** θ_B là trung bình theo người của hiệu giữa (MAE hai mô hình chênh nhau
  ở D+21) và (chênh lệch đó ở D+7), trên người có hàng hợp lệ ở cả hai ngày. Không báo lại riêng việc
  sai số tăng theo thời gian sau hiệu chuẩn, vì đã có (N45; trên CAS-BP: N59).
- **Phân tích phụ, không gọi là câu hỏi:**
  1. cùng ngày so với khác ngày, kiểm tra nội bộ (N45, N4);
  2. bước sóng, chỉ CAS-BP, thăm dò: mô hình PPG giữ đặc trưng hồng ngoại, thêm ΔPAT của đỏ, vàng hay
     xanh lam, chấm trên hàng tính được ΔPAT ở cả bốn kênh, báo kèm d của hồng ngoại trên cùng tập
     (N46, N59). Aurora-BP chỉ có xanh lá nên không xếp hạng chung;
  3. phụ lục: SD trong người của PAT và đặc trưng PPG ở các cặp ngày có cuff gần nhau (N49, N50).

## 3. Đối chứng và lý do

| Đối chứng | Vai trò trong SAP bài 1 | Lý do từ các bài đã có |
| --- | --- | --- |
| Zero-change (ΔBP = 0 so với mốc) | Đồng chính θ⁰ (mục 4.2) | N19 và N44 có baseline giữ mốc, mỗi bài theo mốc của mình. N6 không báo dự đoán giữ BP nền như một baseline (chú thích dưới bảng) |
| Static (BP₀ + biến thời gian) | Bắt buộc báo θˢ (mục 4.2) | S4: static (ridge trên BP hiệu chuẩn và giờ trong ngày) có SD sai số gần bằng các nhóm có tín hiệu. N44: cùng nhánh hiệu chuẩn, có biến thời gian thì MAE SBP 8,426 mmHg, bỏ biến thời gian thì 10,021 |
| Chỉ ΔPAT | Endpoint phụ 2 (mục 4.3) | Nối với N19 và các mô hình "PTT" của N6. Khác N19: đầu vào là Δ(1/PAT²), độ dốc học chung trên người train, phần riêng từng người chỉ là mốc |

Chú thích:

- Ở N6, các mô hình học máy được hiệu chuẩn theo phương trình (4): (1 − α)·f_uncal + α·BP nền, với
  BP nền là trung bình BP ngày đầu, nên ở α = 1 tám mô hình ở Hình A1 dự đoán đúng BP nền. Ba mô hình
  "PTT" hiệu chuẩn riêng theo người bằng dữ liệu ngày D và không có trong Hình A1. MAE SBP ở α = 1
  khoảng 8,46–8,47 mmHg (đọc từ Hình A1). Ở α = 0,6 các đường trên hình khớp Bảng IV (AdaBoost 7,38,
  BiLSTM 7,90), nên hình và bảng nhiều khả năng chấm trên cùng tập (suy luận). Baseline có hiệu chuẩn
  ở Bảng IV (AdaBoost, đầu vào BP ban đầu và nhân khẩu học) có MAE SBP 8,46, xấp xỉ số trên. MAE gần
  bằng nhau không có nghĩa là hai dự đoán giống nhau; nhận định chỉ cho SBP trên toàn bộ người.
- Ở nhóm con của N6, hai số này có thể khác nhau: ở nhóm tăng huyết áp độ 2, baseline có hiệu chuẩn
  có MAE SBP khoảng 10,8 mmHg (Hình 6(a)), còn |ΔSBP| khoảng 13,1 mmHg (Hình 7(d)); cả hai đọc từ
  hình. Chú thích Hình 5 chỉ nói ΔSBP so với ngày D. Nếu đó là BP nền của phương trình (4) thì |ΔSBP|
  là sai số của dự đoán giữ BP nền, và trong nhóm này baseline thấp hơn dự đoán đó (suy luận).
- Ở N44, tập chấm gộp lần đo cùng buổi (tới 0,728 giờ sau mốc) với buổi quay lại, nên phần lợi của
  biến thời gian ở đó có thể đến từ việc phân biệt hai loại lần đo này, và không chuyển thẳng sang tập
  chấm chỉ gồm lần khám sau của bài 1 (suy luận).
- Biến thời gian của bài 1: Aurora-BP là số ngày thực từ mốc; CAS-BP là số ngày danh định 7, 14, 21.
  Không dùng giờ trong ngày ở cả hai bộ: Aurora-BP không xác minh được giờ địa phương, tài liệu công
  khai của CAS-BP chỉ có thời gian tương đối (SAP mục 3.2, 3.3; sửa 2026-12-22 cho khớp SAP).

## 4. Bảng so thiết kế

| | Bài 1 | N6 | S4 | N19 | N43 | N44 |
| --- | --- | --- | --- | --- | --- | --- |
| Dữ liệu, vị trí đo | Aurora-BP: PPG cổ tay (MAX30101, xanh lá), ECG đạo trình I (hai điện cực trên tay đeo thiết bị, một ở ngực). CAS-BP Dataset-1: 1 272 người cấp theo yêu cầu, số đủ phân tích chưa biết; PPG ngón tay bốn bước sóng, ECG cổ tay–ngón cái. Mỗi bộ phân tích riêng | CAS-BP, 3 077 người (gồm cả phần không công khai); PPG ngón trỏ ấn lên đồng hồ, ECG cổ tay trái–ngón cái phải, PPW động mạch quay | Aurora-BP, 1 125 người; PPG cổ tay MAX30101; ECG điện cực âm ở ngực | Aurora-BP: 537 người, 307 đủ điều kiện, 102 khớp được mô hình | VitalDB: 420 bệnh nhân phẫu thuật trên 50 tuổi | Aurora-BP: 653 người |
| Tham chiếu, tập người | Aurora-BP: hai giao thức không gộp; phép kiểm xác nhận chỉ trên giao thức dao động kế (mốc và hàng chấm ở tư thế ngồi, tay trên đùi), giao thức nghe tim là ước lượng mô tả. CAS-BP: nhãn một lượt là trung bình cuff trước và sau lượt. Nhóm phát triển khoảng 5 % mỗi bộ không vào đánh giá | Nghe tim, hai người đo mù nhau, trung bình trước và sau mỗi lần ghi | Hai nhánh: nghe tim (642 người) và dao động kế (483); số trích ở bảng này thuộc nhánh nghe tim | Nhánh có pha lưu động, tức dao động kế (suy luận từ S4) | Chưa ghi lại | Nhánh nghe tim: 653 người có ít nhất ba lần cuff đầu hợp lệ, trong 672 người có dạng sóng; tập chấm gồm các pha tĩnh, vận động và thử thách thời gian |
| Mốc hiệu chuẩn | Một lần đo ở buổi đầu: Aurora-BP một phép đo ngồi chọn theo thứ tự định trước (SAP mục 3.2); CAS-BP lượt 1 ngày D, thay lượt khác chỉ khi được chấp thuận theo DUA (SAP mục 1) | BP nền = trung bình BP ngày D, trộn với mô hình chung theo α = 0,6, α chọn theo sai số của chính các mô hình được báo (Hình A1). Đầu vào dạng sóng của mô hình học máy là giá trị tuyệt đối theo mô tả phương pháp. Mô hình PTT hiệu chuẩn theo người bằng ngày D | Giá trị hiệu chuẩn ở buổi đầu (tư thế nằm) | Các lần đo buổi đầu (tối đa 11), khớp mô hình PAT riêng từng người | Trung bình BP và đặc trưng trên toàn bộ bản ghi, kể cả phần đem chấm | Trung bình ba lần cuff đầu; không cập nhật cuff sau đó |
| Tập chấm | Chỉ lần khám sau: Aurora-BP lần quay lại (0,8–1,4 ngày sau), cùng vị trí tay với mốc; CAS-BP mọi lượt hợp lệ ở D+7, D+14, D+21. Cùng ngày chỉ là phân tích phụ | D+7, D+14, D+21 (bài không nói Bảng IV có tính ngày D cho mô hình học máy không) | BP lúc nghỉ ở buổi quay lại (≥ 24 giờ theo giao thức) | Pha lưu động và buổi quay lại, chấm gộp | Cùng ca mổ | 7 879 lần đo, gộp lần đo cùng buổi (tới 0,728 giờ sau mốc) với buổi quay lại (21,051–32,853 giờ); phần chính không tách theo buổi |
| Phép so chính | Hai ridge cùng BP₀, biến thời gian và bốn đặc trưng PPG; một mô hình thêm ΔPAT. Hiệu MAE theo người, trên cùng người và cùng hàng | Nhiều mô hình so với baseline. Tổ hợp tín hiệu chỉ so ở AdaBoost không hiệu chuẩn, chỉ SBP: Bảng A2 có PPG hồng ngoại 9,99 và ECG + PPG hồng ngoại 9,90, không có kiểm định trực tiếp (Hình 8 không có cột ECG + PPG hồng ngoại) | Nhóm "smart watch" (PPG) so với "optical" (thêm rPAT, 1/rPAT, độ dài nhịp, HR và HRV từ ECG); cả hai có góc tay và giờ trong ngày | Sáu mô hình PAT × năm mốc chân sóng so với baseline | 14 đặc trưng PPG so với cùng 14 đặc trưng + PAT; kiểm định ghép cặp của bài so PPG + PAT với PPG + HR | Giai thừa 2 × 2 (ngữ cảnh tư thế, hoạt động × PPG) trên nhánh hiệu chuẩn, có và không có biến thời gian; cùng người, cùng fold, hiệu MAE theo người |
| Mô hình | Ridge; mức phạt chọn ở vòng trong theo người | AdaBoost, SVM, ridge, RF, bốn mạng sâu; ba mô hình "PTT" | Ridge | Sáu mô hình PAT theo từng người | Hồi quy tuyến tính | Cây tăng cường dự đoán ΔBP |
| PAT | ΔPAT tự tính từ dạng sóng (đỉnh R → chân sóng, giao điểm tiếp tuyến) | PTT_RM1 (đỉnh R → điểm dốc nhất PPG) trong hai mô hình "PTT" và trong đặc trưng học máy | rPAT quang | PAT, năm mốc chân sóng | Đỉnh R → giao điểm tiếp tuyến | Không có ("Pulse-arrival time was entirely missing and omitted") |
| Zero-change, static | Zero-change (đồng chính); static = BP₀ + biến thời gian (bắt buộc báo) | Baseline có hiệu chuẩn: AdaBoost, đầu vào BP ban đầu + nhân khẩu học; không báo dự đoán giữ BP nền (mục 3) | Zero và static (ridge trên BP hiệu chuẩn + giờ trong ngày) | Baseline giữ BP lúc nghỉ (zero-change theo mốc của bài) | Không có | Giữ ba lần cuff đầu (zero-change theo mốc của bài); nhánh hiệu chuẩn có và không có biến thời gian |
| Suy luận thống kê | MAE theo người gộp lượt → ngày → người; hai mô hình chấm trên cùng hàng tính được ΔPAT và cả bốn đặc trưng; CI bootstrap theo người; Holm; SAP khóa trước khi mở biến huyết áp | 5-fold theo người; t-test giữa các ngày và giữa tổ hợp; không có CI theo người | Kiểm định chéo giữ nguyên người; 100 lần bootstrap 90 % số người, Welch t-test trên giá trị bootstrap; báo bias và SD, không báo MAE | Kiểm định theo người; tập người chấm đổi theo mốc chân sóng | 5-fold theo người | 3 × 5-fold theo người; CI bootstrap theo người; Holm chỉ cho hai endpoint chính, khoảng ở Bảng 4 là thăm dò, không hiệu chỉnh; preprint |
| Kết quả liên quan tới RQ-A (mmHg) | — | Mô hình "PTT" có hiệu chuẩn: MAE SBP 9,20–9,26, DBP 6,59–6,78, so với baseline 8,46 / 5,78; tốt nhất SBP 7,38 (AdaBoost), DBP 5,13 (SVM), ở α = 0,6 (bài không nói α chọn trên tập nào) | SD SBP / DBP, nhánh nghe tim, mọi người: optical 10,0 / 7,60; smart watch 10,1 / 7,66; static 10,2 / 7,87; zero 10,3 / 8,12 | SBP: PAT tốt nhất 14,23 so với baseline 13,04 (p = 0,118); DBP: 9,67 so với 10,91 (p = 0,0018) | Thêm PAT, MAE SBP 10,25 → 9,32 (đái tháo đường) và 9,06 → 8,30 (không); DBP 4,87 → 4,68 và 4,94 → 4,82 | Bảng 4: có biến thời gian, PPG giảm MAE 0,315 / 0,209 (không ngữ cảnh) và 0,214 / 0,135 (có ngữ cảnh); nhánh hiệu chuẩn 8,426 / 6,472, bỏ biến thời gian 10,021 / 6,807; giữ ba lần cuff đầu 9,790 / 6,767 (Bảng 3) |
| Bài 1 khác ở | — | Thêm riêng ΔPAT sau hiệu chuẩn, hiệu MAE theo người có CI; mốc một lượt; mức phạt chọn ở vòng trong; đặc trưng lấy hiệu so với mốc | Tách riêng ΔPAT; MAE và hiệu theo người | Có mô hình PPG; mọi mô hình chấm trên cùng tập người và hàng | Mốc chỉ từ lần đo ban đầu; chấm ở lần khám sau | Có ΔPAT; chỉ chấm lần khám sau |
| Mức đã đọc | — | Toàn văn (2026-10-30); kiểm lại Hình 5–8, A1 và Bảng IV, V, A2 ngày 2026-12-11 | Toàn văn (2026-10-30) | Toàn văn bản tác giả (2026-12-01) | Toàn văn tới phần Kết quả (2026-12-01) | Toàn bộ phần chính bản HTML (2026-12-11); Bảng S10 của phụ lục chưa xem được (mục 7) |

## 5. Các bài khác trên cùng dữ liệu hoặc cùng câu hỏi phụ

- **N59** (Chen và cộng sự, *IEEE JBHI* 2026, online 2025; đọc toàn văn bản HTML ngày 2026-12-11, các
  bảng là ảnh nên số chép từ lời văn): CAS-BP, giữ 767 người đủ 12 bản ghi. So năm chiến lược hiệu
  chuẩn, gồm hai chiến lược tự hiệu chuẩn không cần cuff; không có zero-change; ECG chỉ có ở mô hình
  thầy, không có phép bỏ riêng ECG hay PAT. Tác giả báo MAE tăng gần 2,1 mmHg từ D tới D+21 khi chỉ
  hiệu chuẩn bằng cuff ở bản ghi đầu; câu văn nói chung cho SBP và DBP, không tách số. Theo lời văn ở
  phép bỏ mô hình trò, hồng ngoại quan trọng hơn đỏ và vàng quan trọng hơn xanh lam, với đích là lớp
  BP, không phải ΔPAT.
- **N60** (Fu và cộng sự, *IEEE Sens J* 2026; chỉ abstract, toàn văn đóng): CAS-BP 1 272 người; PPG
  hồng ngoại và PPW của một lần ghi để xếp người vào tầng sinh lý; mô hình Transformer theo tầng,
  tinh chỉnh trên 30 s dữ liệu từng người. Abstract không nói tới ECG, PAT hay tập chấm ở ngày sau.
- **N54** (Huang và cộng sự, arXiv 2026, preprint): Aurora-BP và một bộ smartwatch riêng; tín hiệu chỉ
  có PPG, cộng nhân khẩu học, thời điểm đo và BP nền; BP nền là phần đóng góp lớn nhất; không có ECG
  hay PAT.
- **N46** (Scandelli và cộng sự, *IEEE Sens J* 2025; đọc toàn văn ngày 2026-12-11): 10 người khỏe, PPG
  ngón tay; đỏ và hồng ngoại đo truyền qua, xanh lá đo phản xạ, nên bước sóng lẫn với cách đo; một
  buổi, tham chiếu BP ngón tay. Xanh lá cho sai số SBP lớn hơn; bài không kiểm định giữa các bước
  sóng. Phân tích bước sóng của bài 1 khác ở chỗ thêm ΔPAT của từng màu vào cùng mô hình PPG và chấm
  ở ngày sau; CAS-BP không có xanh lá.
- **N20** (Liu và cộng sự, *IEEE JBHI* 2024; chỉ abstract, toàn văn đóng): cùng nhóm tác giả với N6,
  dùng cả CAS-BP và Aurora-BP. Abstract không cho biết bài có tách mô hình PPG với PPG + PAT hay chấm
  ở ngày sau, nên chưa loại trừ được. Ngày 2026-12-11 chưa tìm được bản mở qua OpenAlex hay Semantic
  Scholar; IEEE Xplore yêu cầu đăng nhập để đọc tiếp. Kho code của tác giả chỉ có định nghĩa mô hình:
  ví dụ trên CAS-BP nhận ECG, PPG, PPW, BP nền, nhân khẩu học và 47 đặc trưng thủ công, tức là mô hình
  có hiệu chuẩn bằng BP nền (đọc kho code); không có code chia dữ liệu, hiệu chuẩn hay phép bỏ thành
  phần.
- **BP-LLaMA** (Liu và cộng sự, *IEEE Trans Comput Biol Bioinform*, bản sớm online 2026-10-30; chỉ
  abstract, tìm thấy trên IEEE Xplore ngày 2026-12-11): chung tác giả với N6 và N20 (Liu ZD, Miao F,
  Li Y); đặc trưng từ ECG và PPG đưa vào LLaMA3-8B, trên CAS-BP và Aurora-BP, có chế độ hiệu
  chuẩn. Abstract báo lợi ích của tri thức BP và thông tin người dùng trong phép bỏ thành phần; phần đã
  đọc không mô tả phép bỏ riêng PAT, mốc hiệu chuẩn hay ngày chấm.
- **SO-MoE** (Chen và cộng sự, *Proc IEEE EMBC* 2025; chỉ abstract): CAS-BP hơn 700 người; abstract
  không nói tín hiệu đầu vào, mốc hiệu chuẩn hay ngày chấm.
- **S6** (Mehta và cộng sự, *Sci Rep* 2024; đọc lại toàn văn trên PMC ngày 2026-12-11): trên Aurora-BP,
  Bảng 8 đo thông tin tương hỗ giữa SBP và từng đặc trưng, kể cả rPAT và dạng lấy hiệu so với giá trị
  nền (hiệu giữa hai tư thế); mọi đặc trưng gộp lại chỉ chiếm 9,89 % entropy của SBP. Đây là phân tích thông tin, không phải
  mô hình hiệu chuẩn chấm ở lần khám sau.

## 6. Không phải điểm mới

- Thêm riêng PAT vào cùng bộ đặc trưng PPG khi mốc và dữ liệu chấm nằm trong cùng bản ghi (N43).
- Chấm ở buổi quay lại trên Aurora-BP, có baseline zero và static (S4).
- So mô hình PAT với baseline giữ BP lúc nghỉ, chấm gộp pha lưu động và buổi quay lại (N19).
- So ghép cặp khối PPG sau hiệu chuẩn trên Aurora-BP, có baseline giữ cuff và nhánh có biến thời gian
  (N44, chấm gộp cùng buổi với buổi quay lại).
- Hiệu chuẩn ở bản ghi đầu rồi theo dõi tới D+21 trên CAS-BP, và sai số tăng theo thời gian sau hiệu
  chuẩn (N59; nói chung: N45).
- Cùng ngày so với khác ngày (N45, N4).
- Câu hỏi bước sóng nào tốt hơn cho PAT (N46) và so bước sóng PPG trên CAS-BP (N59).
- Đổi đích từ BP sang ΔBP: cộng lại cùng mốc thì sai số như nhau.

Đóng góp khả dĩ là ước lượng tổ hợp ở câu dưới, giới hạn ở mô hình bốn đặc trưng.

## 7. Câu định vị và giới hạn

**Câu nên viết trong bài:** "Trong các nguồn đã tra (PubMed, Europe PMC, OpenAlex, và tra web trên
PMC, arXiv, medRxiv, trang nhà xuất bản, tới 2026-12-01; ngày 2026-12-11 thêm các bài trích dẫn N6 từ 06/2025 và các bài trích
dẫn S4 từ 09/2026 trên OpenAlex, và bốn truy vấn trên IEEE Xplore; chưa tra Scopus, Web of Science), chúng tôi
chưa thấy nghiên cứu ước lượng theo cặp, trên cùng người và cùng lần đo, mức thay đổi MAE khi thêm
riêng ΔPAT vào cùng bộ đầu vào PPG, dùng một lần đo ở buổi đầu làm mốc hiệu chuẩn và chấm riêng các
lần khám sau." Không viết "đầu tiên". Câu kết quả đi kèm phải nói ước lượng chỉ áp cho mô hình ridge
với bốn đặc trưng PPG định trước; bộ đặc trưng PPG lớn hơn là endpoint phụ (SAP bài 1 mục 1).

Giới hạn:

- N20 chưa loại trừ được: chưa tìm được bản mở, IEEE Xplore yêu cầu đăng nhập (mục 5).
- Ngoài N20 và N60, bốn bài dùng CAS-BP sau đây mới đọc abstract, chưa rõ mốc hiệu chuẩn và ngày chấm: BpBLS
  ([10.1109/jbhi.2025.3640660](https://doi.org/10.1109/jbhi.2025.3640660)), bài few-shot
  ([10.1109/jbhi.2026.3665810](https://doi.org/10.1109/jbhi.2026.3665810)), BP-LLaMA
  ([10.1109/tcbbio.2026.3748973](https://doi.org/10.1109/tcbbio.2026.3748973), dùng ECG và PPG trên
  cả CAS-BP và Aurora-BP) và SO-MoE ([10.1109/embc58623.2025.11251555](https://doi.org/10.1109/embc58623.2025.11251555)).
- N44 là preprint; phần chính cho biết Supplementary Table S10 báo các phép so có điều kiện và tương
  tác. Chưa xem được S10: trang arXiv v1 không liệt kê tệp phụ, gói mã nguồn TeX chưa mở, phụ lục bản
  V38 trong kho code của tác giả không có bảng này (kiểm 2026-12-11). Nhận định ở đây chỉ dựa trên
  phần chính.
- N60 chỉ đọc abstract.
- Lượt tra bài trích dẫn ngày 2026-12-11 đọc tiêu đề và 18 abstract; bốn truy vấn IEEE Xplore cùng
  ngày sàng lọc tiêu đề 47 bản ghi và đọc 10 abstract
  ([tổng quan](literature/literature_update_2026-10-29.md) mục 2.4, 2.5).
- Bảng và nhận định ở đây là lượt đọc trong nhóm, không phải bình duyệt.

## 8. Quan hệ với bài 2

- Bài 2 giữ RQ1 và SAP v1, trích kết quả bài 1, không dùng mô hình học từ dữ liệu công khai (kế hoạch
  bài 1 mục 1).
- Hai bài cùng có: bốn đặc trưng PPG, thêm ΔPAT, so ghép cặp theo người, zero-change, CI theo người và
  cách đọc theo δ định trước. Khi bài 1 công bố trước, các yếu tố này không còn phân biệt bài 2.
- Bài 2 khác ở (suy luận): PPG cổ tay và ECG giữa hai tay trên cùng một bo nối dây (Aurora-BP có điện
  cực ECG ở ngực; CAS-BP đo PPG ở ngón tay); mốc là trung bình các lần cuff M0 hợp lệ của phiên 1;
  phiên 2 cách 7–28 ngày, chấm cả lúc nghỉ (M0) lẫn khi làm nghiệm pháp M1–M2, có báo riêng theo
  từng nghiệm pháp (endpoint phụ ở SAP v1 mục 3). Khoảng
  7–21 ngày sau hiệu chuẩn đã có ở CAS-BP trong bài 1. Ghi ở
  [câu hỏi nghiên cứu bài 2](research_questions_v0.1.md) mục 1.
