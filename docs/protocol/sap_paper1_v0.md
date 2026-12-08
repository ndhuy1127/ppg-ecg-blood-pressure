# Kế hoạch phân tích thống kê (SAP) bài 1: ΔPAT sau một lần hiệu chuẩn trên Aurora-BP và CAS-BP

> **Trạng thái: bản khung 2026-12-08, chưa khóa.** Khóa bằng một commit có ngày và đăng ký công khai
> (OSF) ở Cổng B (27/12/2026), **trước khi mở biến huyết áp** của bất kỳ bộ nào
> ([kế hoạch bài 1](../plans/PAPER1_PUBLIC_DATA_16W.md) mục 5).
>
> - **Ba loại mục.** "Chốt 2026-12-02" là quyết định ở kế hoạch bài 1 mục 7, chép vào đây để khóa.
>   "Đề xuất 2026-12-08, chờ duyệt" là mục mới của bản khung (tóm tắt ở mục 14). "Điền trước Cổng
>   B" là giá trị chỉ chốt được khi có cấu trúc file hoặc tín hiệu của nhóm phát triển, và được chốt
>   mà không dùng huyết áp (mục 13).
> - **Nguồn:** kế hoạch bài 1 mục 1 và 7; [đề cương CAS-BP](../literature/cas_bp_access_request.md)
>   mục 4 (phạm vi được phép dùng dữ liệu); [ghi chép Aurora-BP](../literature/aurora_bp_access_and_variables.md);
>   [SAP v1](sap_v1.md) của bài 2 (kiểu khoảng tin cậy, đa kiểm định và cách đọc theo δ dùng lại ở
>   đây); [định nghĩa chân sóng](device_ppg_foot_definition_v1.md).
> - **Không dùng để chốt bất kỳ mục nào:** giá trị huyết áp của hai bộ; các cột đặc trưng có sẵn của
>   Aurora-BP (`features.tsv`); kết quả của bất kỳ mô hình nào trên hai bộ.
> - **Bài 2** giữ SAP v1. Bài 1 không dùng dữ liệu thiết bị; bài 2 không dùng mô hình học từ dữ
>   liệu công khai.

## 1. Câu hỏi và nguyên tắc

- **RQ-A (chính).** Chỉ dùng cuff và tín hiệu ở lần đo ban đầu làm mốc hiệu chuẩn, thêm duy nhất
  ΔPAT (đỉnh R → chân sóng PPG) vào cùng mô hình đặc trưng PPG làm MAE theo người của ΔSBP và ΔDBP
  ở ngày sau thay đổi bao nhiêu, so với cùng mô hình không có ΔPAT? Trả lời riêng cho Aurora-BP (PPG
  cổ tay, lần quay lại sau ≥ 24 giờ) và CAS-BP (PPG ngón tay, D+7 tới D+21), riêng SBP và DBP.
- **RQ-B (phụ, chỉ CAS-BP).** Hiệu sai số giữa hai mô hình ở D+21 khác ở D+7 bao nhiêu (tương tác
  giữa ΔPAT và thời gian từ lúc hiệu chuẩn).
- **Nguyên tắc (chốt 2026-12-02):**
  - mỗi bộ phân tích riêng bằng cùng một code; không gộp, không liên kết bản ghi, không áp mô hình
    học từ bộ này sang bộ kia (DUA của cả hai bộ cấm kết hợp nguồn);
  - PAT = PEP + PTT, mốc R; không gọi PAT là PTT. "rPAT" là tên cột của Aurora-BP, không dùng;
  - chia theo người; một lần cuff (hay một nhãn ghép từ các lần cuff theo mục 3) là một nhãn;
    đơn vị suy luận là người; bootstrap lấy mẫu lại người;
  - không chọn gì trên dữ liệu đem chấm: mọi lựa chọn có dùng nhãn đều nằm trong vòng trong của
    phần train (mục 6).
- **Phạm vi DUA.** CAS-BP chỉ được dùng cho các phân tích trong đề cương (mục 4.2–4.5). Mọi phân
  tích của SAP này nằm trong phạm vi đó; các mục báo thêm ở mục 4.3 là cách báo của cùng các mô
  hình. Phân tích ngoài danh sách phải xin Ban truy cập dữ liệu CAS-BP trước. Với Aurora-BP: không
  tái định danh, không chia sẻ đặc trưng mức bản ghi, chỉ công bố kết quả tổng hợp.

## 2. Che nhãn và trình tự

**Trình tự (đề xuất 2026-12-08, chờ duyệt):**

1. Tải dữ liệu sau khi PI nhận trách nhiệm DUA (Aurora-BP) hay sau khi được cấp quyền (CAS-BP);
   kiểm kê mọi file kèm SHA-256.
2. Chốt các mục "điền trước Cổng B" (mục 13) trên tài liệu, cấu trúc file và tín hiệu của nhóm phát
   triển.
3. Commit khóa SAP và đăng ký OSF (Cổng B).
4. Chạy thử toàn bộ đường xử lý với nhãn tổng hợp (Cổng C), khóa code.
5. Mở nhãn và chạy **đúng một lần** theo SAP trên từng bộ.

CAS-BP được cấp quyền sau Cổng B thì các mục "điền trước Cổng B" của CAS-BP được chốt trong một phụ
lục có ngày, đăng OSF khi nhãn CAS-BP vẫn bị che, trước Cổng C. Phụ lục chỉ điền giá trị, không đổi
quy tắc đã khóa.

**Trước commit khóa chỉ được dùng:** tài liệu của hai bộ; tên cột, số dòng, tên file; cột định
danh, `phase`, `measurement`, `date_time`, cột chất lượng tín hiệu; dạng sóng ECG và PPG. **Không
được đọc giá trị** của các cột huyết áp (Aurora-BP: `sbp`, `dbp` và cột của từng quan sát viên;
CAS-BP: mọi cột cuff), của `features.tsv` (chỉ đọc tên cột) và của `participants.tsv` (chỉ đếm số
dòng).

**Yêu cầu với code (đề xuất 2026-12-08, chờ duyệt):**

- Bộ đọc mặc định ở chế độ che nhãn: chỉ phân tích các cột có trong danh sách cho phép, không đọc
  cột huyết áp vào bộ nhớ.
- Chế độ mở nhãn chỉ chạy khi config ghi `sap_lock_commit` và SHA-256 của file SAP và config phân
  tích tại commit đó; file đang dùng phải trùng đúng các SHA-256 này, và trùng bản đã đăng ký OSF.
  Commit khóa chỉ là tổ tiên của HEAD thì chưa đủ, vì nội dung có thể đã bị sửa sau đó. Test chặn
  mọi trường hợp khác.
- Một lần chạy chỉ nạp một bộ; test chặn nạp hai nguồn trong cùng một tiến trình.
- Lần chạy thử dùng nhãn tổng hợp sinh từ seed, không hoán vị nhãn thật (hoán vị cần đọc nhãn
  thật).
- Mỗi lần mở nhãn ghi nhật ký: commit, thời điểm, SHA-256 của đầu vào và config.

## 3. Dữ liệu và tập phân tích

### 3.1. Quy tắc chung

- **Lần cuff hợp lệ (đề xuất 2026-12-08, chờ duyệt):** có cả SBP lẫn DBP, không mang mã lỗi hay cờ
  đo hỏng mà tài liệu của bộ dữ liệu mô tả, và SBP > DBP (giá trị không thể là huyết áp thật). Không
  loại theo khoảng giá trị, vì loại theo nhãn có thể bỏ biến thiên thật và đổi BP₀. Báo số lần cuff
  ngoài 60–260 mmHg (SBP) hoặc 30–160 mmHg (DBP); có lần nào như vậy thì chạy thêm một độ nhạy bỏ
  chúng, báo cả số người đổi mốc.
- **Hàng chấm có tín hiệu dùng được:** tính được ΔPAT và cả bốn đặc trưng PPG trong cửa sổ của hàng
  (mục 5).
- **Mốc có tín hiệu dùng được:** tính được PAT tuyệt đối và cả bốn đặc trưng PPG tuyệt đối trong
  cửa sổ của mốc. Xét các ứng viên mốc theo thứ tự định trước, không nhìn hàng nào sau đó.
- **Nhóm phát triển (chốt 2026-12-02; cách rút đề xuất 2026-12-08):** khoảng 5 % người mỗi bộ, chỉ
  dùng tín hiệu để chỉnh xử lý tín hiệu và không vào bất kỳ mô hình hay endpoint nào. Cách rút: sắp
  mã người tăng dần theo thứ tự chuỗi, hoán vị bằng `numpy.random.Generator(PCG64(seed_dev))`, lấy
  ⌈0,05 × N⌉ người đầu; Aurora-BP rút riêng trong từng giao thức. Danh sách mã người lưu cùng dữ
  liệu, ngoài Git và ngoài OSF (là dữ liệu mức bản ghi); Git và OSF chỉ ghi thuật toán, seed và
  SHA-256 của danh sách. Danh sách được tạo trước khi xem tín hiệu của bất kỳ ai.
- **Người đạt chuẩn:** không thuộc nhóm phát triển; có mốc với cuff hợp lệ và tín hiệu dùng được; có
  ít nhất một hàng chấm hợp lệ ở ngày sau. θ (mục 4) vì vậy là hiệu ứng trên những người và ngày còn
  chấm được.

### 3.2. Aurora-BP

- **Đơn vị:** người (`pid`, tiền tố `a` hay `o` cho hai giao thức), lần khám (`phase`: `initial`,
  `return`), phép đo (`measurement`).
- **Hàng được xét:** `phase` ∈ {`initial`, `return`}, tư thế ngồi, có file sóng. Loại: phép đo sau
  vận động, pha `synthetic`, pha `ambulatory`, và dòng giá trị hiệu chuẩn trung bình (không có dạng
  sóng). PAT tự tính từ dạng sóng.
- **Nhãn (đề xuất 2026-12-08, chờ duyệt):** cột `sbp`, `dbp` như bộ dữ liệu công bố. Không tính lại
  từ cột của hai quan sát viên, vì kiểm quan hệ giữa các cột đó cần xem giá trị huyết áp.
- **Tham chiếu (chốt 2026-12-02):** gộp hai giao thức (nghe tim, dao động kế); bootstrap phân tầng
  theo giao thức để giữ tỷ trọng; báo d và CI của từng giao thức ngay cạnh số gộp. Metadata không
  cho thấy điều kiện đo tương ứng giữa hai giao thức thì chỉ báo riêng từng giao thức. Chênh giữa
  hai giao thức không quy cho loại cuff.
  - *Điều kiện gộp (đề xuất 2026-12-08, chờ duyệt; quyết trước Cổng B theo cấu trúc file):* cả hai
    giao thức có phép đo ngồi ở cả hai lần khám, và vị trí tay của phép đo ngồi xác định được
    (hoặc cùng không xác định được) theo cùng một cách ở cả hai. Quyết định gộp hay không ghi kèm
    ngày vào SAP trước khi khóa.
  - *Không gộp (đề xuất 2026-12-08, chờ duyệt):* mỗi giao thức học và chấm riêng, cùng quy tắc. Phép
    kiểm xác nhận của Aurora-BP (mục 8) chỉ dùng giao thức dao động kế, vì cuff tự động gần với cách
    hiệu chuẩn khi dùng thật và lần quay lại chỉ có tư thế ngồi; giao thức nghe tim báo ước lượng
    và CI, không tuyên bố.
- **Mốc (chốt 2026-12-02):** một mốc duy nhất, là phép đo ngồi hợp lệ đầu tiên ở lần khám đầu theo
  thứ tự ưu tiên định trước. Thứ tự (đề xuất 2026-12-08, chờ duyệt): ngồi, tay đặt trên đùi → ngồi,
  tay buông xuôi → các phép đo ngồi còn lại theo thời gian. Tên nhãn `measurement` tương ứng: điền
  trước Cổng B.
- **Tập chấm chính (chốt 2026-12-02):** các phép đo ngồi hợp lệ ở lần quay lại có **cùng vị trí tay
  với mốc**, khi metadata ghi vị trí tay; không ghi thì mọi phép đo ngồi. Metadata thiếu vị trí tay
  ở một số phép đo thì các phép đo đó không vào tập chấm chính, báo số lượng. Lý do: PAT đo ở cổ tay đổi theo độ cao
  của tay so với tim (áp thủy tĩnh), còn cuff đo ở bắp tay; ghép hai vị trí tay khác nhau trộn hiệu
  ứng đó vào ΔPAT.
- **Biến thời gian:** khoảng cách thật (ngày, số thực) từ `date_time` của mốc tới hàng chấm, nếu
  kiểm trước Cổng B thấy `date_time` dùng được (tiêu chí điền trước Cổng B). Không dùng được thì
  baseline static chỉ có BP₀.
- **Phân tích cùng ngày:** chỉ làm nếu cấu trúc file cho thấy có phép đo ngồi cùng vị trí tay với
  mốc, khác mốc, ở lần khám đầu (quyết trước Cổng B theo tên phép đo).

### 3.3. CAS-BP Dataset-1

- **Đơn vị:** người, ngày (D, D+7, D+14, D+21), lượt trong ngày (dự kiến ba lượt; điền trước Cổng
  B nếu khác).
- **Nhãn (chốt 2026-12-02):** nhãn một lượt là trung bình cuff trước và cuff sau lượt (mỗi lần cuff
  là trung bình hai người đọc). Lượt thiếu một trong hai lần cuff hợp lệ thì không có nhãn. Một lần
  cuff dùng chung cho hai lượt thì gắn cùng mã lần đo và ghi rõ nó được tính hai lần. Lần cuff chỉ
  có một người đọc thì dùng số của người đó, báo số lần (đề xuất 2026-12-08).
- **Mốc (chốt 2026-12-02):** lượt 1 ngày D. Lượt 1 không hợp lệ (thiếu nhãn hay tín hiệu không dùng
  được) thì lấy lượt hợp lệ đầu tiên của ngày D; báo số người phải thay. Đề cương mục 4.2 ghi "lượt
  đầu của ngày D"; thay mốc là cách xử lý thiếu dữ liệu của cùng thiết kế một lần hiệu chuẩn, nêu rõ
  trong bài.
- **Tập chấm chính:** mọi lượt hợp lệ ở D+7, D+14, D+21.
- **Phân tích cùng ngày:** các lượt hợp lệ của ngày D **sau** mốc theo thời gian, bỏ lượt dùng chung
  lần cuff với mốc.
- **Kênh (chốt 2026-12-02):** hồng ngoại cho ΔPAT chính và cho đặc trưng PPG; đỏ, vàng, xanh lam chỉ
  cho phân tích thăm dò ở mục 4.3.
- **Biến thời gian (chốt 2026-12-02):** số ngày danh định (7, 14, 21), dạng số. Thêm sin và cos của
  giờ trong ngày chỉ khi xác minh được giờ địa phương trước Cổng B.
- Không dùng sóng áp lực động mạch quay (đề cương mục 4.4).

## 4. Estimand và endpoint

### 4.1. Ký hiệu và cách tính MAE

- e = dự đoán − tham chiếu của ΔBP ở một hàng, với ΔBP = BP − BP₀ và BP₀ là nhãn của mốc.
- **MAE_s (chốt 2026-12-02):** trung bình |e| các hàng trong một ngày → trung bình các ngày của
  người s → mỗi người nặng như nhau. Aurora-BP chỉ có một lần quay lại nên MAE_s là trung bình |e|
  các hàng của người đó. Ngày không có hàng hợp lệ thì bỏ ngày đó và báo số ngày mất.
- **Cài đặt (đề xuất 2026-12-08):** `evaluate_bp(...).by_subject` hiện lấy trung bình |e| thẳng trên
  các hàng của một người, không qua ngày: người có ba lượt ở D+7 và một lượt ở D+21 sẽ bị tính hai
  ngày theo trọng số 3/4 và 1/4 thay vì 1/2 và 1/2. Code bài 1 tính d_s theo đúng ba bước trên rồi
  mới đưa mảng d_s vào hàm CI (`mean_intervals.interval`); cùng phép gộp cho tiêu chí chọn α (mục
  6). Test đáp án biết trước với ví dụ 3–1 này có trước khi khóa code.
- **Tập chấm chung (chốt 2026-12-02):** mọi mô hình so với nhau được chấm trên đúng cùng người, mốc
  và hàng; hàng không tính được ΔPAT bị loại khỏi mọi mô hình.

### 4.2. Estimand chính và đồng chính

Riêng từng bộ, riêng ΔSBP và ΔDBP:

- **Chính:** θ = E_s[d_s], d_s = MAE_s(PPG + ΔPAT) − MAE_s(PPG).
- **Đồng chính:** θ⁰ = E_s[d⁰_s], d⁰_s = MAE_s(PPG + ΔPAT) − MAE_s(zero-change).
- **Bắt buộc báo, không phải điều kiện kết luận:** θˢ = E_s[dˢ_s], dˢ_s = MAE_s(PPG + ΔPAT) −
  MAE_s(static); kèm MAE_s(PPG) − MAE_s(static). Cách dùng khi viết bài ở mục 9.
- Aurora-BP: θ gộp là trung bình đều trên mọi người đạt chuẩn của cả hai giao thức, báo kèm θ của
  từng giao thức.

### 4.3. Endpoint phụ (không xác nhận)

Cùng tập chấm chung và cùng cách tính trừ khi ghi khác. CI 95 % theo mục 7, không vào họ kiểm định
của mục 8 trừ khi ghi khác.

1. **RQ-B (chốt 2026-12-02, chỉ CAS-BP):** θ_B = E_s[d_s(D+21) − d_s(D+7)], với d_s(k) là hiệu MAE
   của hai mô hình chính chỉ trên ngày k, tính trên người có hàng hợp lệ ở cả hai ngày; bootstrap rút
   trên tập người đó; báo số người mất. Báo kèm MAE và d theo từng ngày D+7, D+14, D+21.
2. **Mô hình chỉ ΔPAT** (hiệu chuẩn theo người, mục 6): MAE_s(chỉ ΔPAT) − MAE_s(zero-change) và
   MAE_s(PPG + ΔPAT) − MAE_s(chỉ ΔPAT).
3. **Cùng ngày so với khác ngày:** ba mô hình học lại trên hàng cùng ngày (mục 3.2, 3.3), không có
   biến thời gian, cùng fold. Báo d cùng ngày và hiệu (d cùng ngày − d khác ngày) trên người có cả
   hai. Vì mô hình học lại, hiệu này là chênh lệch giữa hai quy trình (khác cả khoảng cách thời gian
   lẫn dữ liệu học), không phải hiệu ứng riêng của thời gian. Chỉ là kiểm tra nội bộ.
4. **Bước sóng (chỉ CAS-BP, thăm dò; cách hiệu chỉnh đề xuất 2026-12-08):** d_λ,s = MAE_s(PPG +
   ΔPAT_λ) − MAE_s(PPG) với λ ∈ {đỏ, vàng, xanh lam}; mô hình PPG giữ đặc trưng hồng ngoại. Chấm
   trên các hàng tính được ΔPAT ở cả bốn kênh; bootstrap rút trên tập người của chính tập này. Holm
   kiểm d_λ < 0 trên 3 kênh × 2 đầu ra (6 phép kiểm một phía, mức chung 2,5 %, giá trị p ở mục 7).
   Báo kèm d của hồng ngoại trên đúng tập đó và hiệu d_λ − d_hồng ngoại với CI 95 %, chỉ mô tả. Không
   xếp hạng chung với Aurora-BP (chỉ có xanh lá).
5. **Mốc khác (chốt 2026-12-02):** CAS-BP: mốc là trung bình ba lượt của ngày D (cả BP₀ lẫn đặc trưng
   nền), chỉ trên người có đủ ba lượt hợp lệ ở ngày D; báo số người mất. Aurora-BP: mốc riêng cho
   từng tư thế ngồi, mỗi phép đo ở lần quay lại ghép với phép đo cùng tư thế ở lần đầu, chấm mọi phép
   đo ngồi.
6. **Lọc chênh cuff (chốt 2026-12-02, chỉ CAS-BP):** bỏ lượt có |cuff sau − cuff trước| > 12 mmHg
   (SBP) hoặc > 8 mmHg (DBP); báo số người và số lượt mất.
7. **XGBoost thay Ridge** (mục 6). Kết luận chính đổi thì ghi là không vững.
8. **Kiểu CI khác** (mục 7). Kết luận chính đổi thì ghi là không vững.
9. **Độ phủ của ΔPAT (chốt 2026-12-02; cách báo đề xuất 2026-12-08):** tỷ lệ hàng có PPG dùng được
   mà không tính được ΔPAT, mẫu số là các hàng chấm có nhãn hợp lệ và đủ bốn đặc trưng PPG; báo riêng
   ở mốc (số người mất vì mốc không có PAT) và ở ngày sau. Dùng lại mô hình PPG đã học của phân tích
   chính (không học lại) để dự đoán trên các hàng không có ΔPAT, báo MAE riêng cho hàng có và hàng
   không có ΔPAT. Chỉ mô tả.
10. **Mô tả:** MAE tuyệt đối của từng mô hình; Pearson r giữa ΔBP tham chiếu và dự đoán (zero-change
    dự đoán hằng số nên r ghi "không xác định"); tỷ lệ |e| ≤ 5 và ≤ 10 mmHg, trung bình đều theo
    người.
11. **Phụ lục, độ lặp lại (chốt 2026-12-02 là có trong đề cương; đưa vào bài hay không quyết ở Cổng
    D; cách tính đề xuất 2026-12-08):** dùng mọi cặp hai hàng khác ngày của cùng người có |chênh SBP|
    ≤ 5 mmHg và |chênh DBP| ≤ 5 mmHg. Với mỗi người, lấy trung bình bình phương hiệu của các cặp;
    gọi M là trung bình đều theo người của giá trị đó; SD trong người = √(M / 2), riêng PAT và từng
    đặc trưng PPG. CI bằng bootstrap theo người.

## 5. Tín hiệu, PAT và đặc trưng

Mọi tham số ở mục này chốt trên tín hiệu của nhóm phát triển, theo độ chính xác mốc và tỷ lệ nhịp
dùng được, **không theo huyết áp hay sai số mô hình**. Giá trị đang có của thiết bị là điểm xuất
phát, không phải giá trị khóa.

- **Hướng tín hiệu PPG:** quyết theo dạng sóng trên nhóm phát triển, riêng từng bộ và từng kênh
  (số đếm MAX30101 của thiết bị nhóm giảm theo mạch, [định nghĩa chân sóng](device_ppg_foot_definition_v1.md)
  mục 2). Điền trước Cổng B.
- **Mốc R:** `fiducials.r_peaks` trên ECG; bộ lọc và tham số điền trước Cổng B. Aurora-BP: ECG và
  PPG của thiết bị quang học chung một đồng hồ, đã lấy mẫu lại 500 mẫu/s; một trễ cố định do lấy
  mẫu lại triệt tiêu trong ΔPAT.
- **Chân sóng cho PAT (chốt 2026-12-02):** giao điểm của tiếp tuyến tại điểm dốc nhất của sườn lên
  với đường ngang qua cực tiểu ngay trước, tìm sau mỗi R theo foot v1 (hạn 25/12; foot v1 đã duyệt
  là điều kiện của Cổng B). PAT từng nhịp = chân sóng − R, giữ trạng thái từng R (`ok`,
  `out_of_range`, `no_rise`, `ambiguous`). Khoảng PAT hợp lệ: điền trước Cổng B.
- **Đặc trưng PPG không phụ thuộc ECG (đề xuất 2026-12-08, chờ duyệt):** nhịp PPG và chân sóng của
  nhịp được tìm chỉ trên PPG, như `features-sqi-v2`; trạng thái nhịp PPG (dùng được hay không) cũng
  chỉ dựa trên PPG. Không dùng nhịp `ok` của bước ghép R–chân sóng để tính đặc trưng PPG, nếu không
  mô hình PPG đã gián tiếp dùng ECG. Hai mô hình dùng cùng một cửa sổ thời gian.
- **Cửa sổ:**
  - Aurora-BP: bản ghi bắt đầu khoảng 2 phút trước lần đo cuff. Đề xuất 2026-12-08: 60 s kết thúc
    10 s trước thời điểm bắt đầu cuff danh định. Cách xác định thời điểm đó (danh định hay thấy được
    trên tín hiệu): điền trước Cổng B.
  - CAS-BP: phần ghi của lượt nằm giữa cuff trước và cuff sau; cắt đầu và cuối: điền trước Cổng B.
- **Giá trị của một cửa sổ:** PAT là trung vị trên các R có trạng thái `ok`; mỗi đặc trưng PPG là
  trung vị trên các nhịp PPG dùng được. Mỗi đại lượng tính được khi có ít nhất N_min nhịp tương ứng
  (đề xuất 2026-12-08: N_min = 10; điền trước Cổng B). Không lọc thêm theo SQI.
- **Đầu vào của mô hình (đề xuất 2026-12-08, chờ duyệt),** mọi hiệu tính so với cửa sổ của mốc:
  - PPG: Δ thời gian lên (chân sóng → đỉnh), Δ độ rộng tại 50 % biên độ, log(biên độ / biên độ mốc),
    Δ nhịp tim từ PPG;
  - ΔPAT (ms);
  - mô hình chỉ ΔPAT: Δ(1/PAT²), PAT tính bằng giây.

  Bốn đặc trưng PPG giống SAP v1. Biên độ dùng tỉ số log thay hiệu vì biên độ có đơn vị tùy người
  (vị trí cảm biến, da, độ khuếch đại), nên hiệu không so được giữa người, còn tỉ số thì so được. Tỉ
  số chỉ khử được hệ số nhân không đổi trong người; đổi độ khuếch đại hay tiếp xúc giữa hai lần đo
  vẫn vào kết quả và được nêu là giới hạn. Biên độ ≤ 0 ở mốc hay ở hàng thì đặc trưng đó không tính
  được.

## 6. Mô hình, huấn luyện và chia fold

- **Ba mô hình xếp lớp (chốt 2026-12-02),** cùng tập biến nền, riêng mỗi đầu ra:
  - **static:** BP₀ của đầu ra đó + biến thời gian (mục 3);
  - **PPG:** static + bốn đặc trưng PPG;
  - **PPG + ΔPAT:** PPG + ΔPAT. Cặp so sánh chính chỉ khác ΔPAT.
- **Zero-change:** dự đoán ΔBP = 0.
- **Ridge (đề xuất 2026-12-08, chờ duyệt):** có hệ số chặn không phạt (BP₀ cần hệ số chặn để học hồi
  quy về trung bình); mọi đầu vào chuẩn hóa z bằng trung bình và SD (ddof 0, không trọng số) trên các
  hàng train của fold. α chọn trên lưới 10^k, k ∈ {−3; −2,5; …; 3} (13 giá trị), bằng 5 fold trong
  theo người; tiêu chí là MAE theo người tính như mục 4.1 trên dự đoán ngoài fold trong; bằng nhau
  thì lấy α lớn hơn. Mỗi mô hình chọn α riêng (estimand so hai quy trình, mỗi quy trình tự chọn α).
  - Mỗi lần học trong vòng trong chỉ dùng người train của fold trong để tính chuẩn hóa, trọng số và
    hệ số; dự đoán trên fold trong còn lại được gộp theo người để tính tiêu chí. Chọn xong α thì học
    lại trên toàn bộ người train của fold ngoài, với chuẩn hóa tính lại trên đúng tập đó.
  - Cột có SD bằng 0 trên tập train thì giá trị chuẩn hóa đặt bằng 0 (cột không đóng góp), báo số
    lần.
- **Mô hình chỉ ΔPAT (đề xuất 2026-12-08, chờ duyệt):** ΔBP̂ = β × Δ(1/PAT²), không hệ số chặn,
  đầu vào chỉ chia SD (không trừ trung bình) để Δ = 0 cho dự đoán 0; α chọn như trên. β học chung
  trên người train; phần riêng từng người chỉ là mốc (một mốc không đủ để ước lượng độ dốc riêng).
  Đây là dạng "BP₀ cộng một số hạng PAT" của hiệu chuẩn theo người.
- **Hàng train (đề xuất 2026-12-08, chờ duyệt):** cùng loại hàng với tập chấm, của người train
  (CAS-BP: lượt hợp lệ ở D+7, D+14, D+21; Aurora-BP: hàng của tập chấm chính). Mốc không là hàng train.
  Không thêm hàng cùng ngày vào train của phân tích chính, vì biến thời gian khi đó bằng 0 và phân bố
  hàng khác tập chấm.
- **Trọng số (đề xuất 2026-12-08, chờ duyệt):** mỗi người train có tổng trọng số 1, chia đều cho các
  ngày, rồi chia đều cho các hàng trong ngày (như MAE_s). Tổng trọng số bằng số người train; khóa
  thang này vì nó đổi ý nghĩa của α.
- **Chia fold (chốt 2026-12-02):** bỏ nhóm phát triển; phần còn lại chia 5 fold ngoài theo người;
  mọi người được chấm đúng một lần bằng dự đoán ngoài fold. Không có tập test riêng vì không chọn gì
  trên dữ liệu chấm. Cách chia (đề xuất 2026-12-08): sắp mã người, hoán vị bằng seed_outer, chia
  vòng; Aurora-BP phân tầng theo giao thức. Fold trong chia theo cùng cách với seed_inner + chỉ số
  fold ngoài.
- **XGBoost (độ nhạy, đề xuất 2026-12-08):** cùng đầu vào như từng mô hình, cùng trọng số; tham số
  cố định của B3 (`configs/models/b3_pulsedb_v0.json`: 300 cây, độ sâu 4, tốc độ học 0,05, seed 42,
  `n_jobs` 1), không chỉnh, không dừng sớm. Chỉ cho PPG, PPG + ΔPAT và zero-change.
- **Seed (đề xuất 2026-12-08):** seed_dev = 20261208, seed_outer = 20261209, seed_inner = 20261210,
  seed_boot = 20261211; dùng chung cho hai bộ, ghi vào config khóa.

## 7. Ước lượng, khoảng tin cậy và giá trị p

- d_s, d⁰_s, dˢ_s tính trên dự đoán ngoài fold; θ là trung bình đều theo người.
- **Bootstrap theo người:** 10 000 lượt (chốt 2026-12-02), seed_boot; Aurora-BP phân tầng theo
  giao thức (mỗi lượt rút giữ đúng số người của từng giao thức). Với mỗi tập người, rút một lần và
  dùng chung cho mọi phép so ghép cặp trên tập đó và cho cả hai đầu ra; tập người khác (RQ-B, tập đủ
  bốn kênh, mốc trung bình ba lượt) rút riêng trên tập của nó, cùng seed_boot.
- **CI chính (đề xuất 2026-12-08, chờ duyệt):** khoảng bao của bootstrap-t theo người và Student t
  trên d_s, như [SAP v1](sap_v1.md) mục 5; khoảng bao nằm dưới 0 chỉ khi cả hai cùng nằm dưới 0.
  Giữ để hai bài dùng cùng một cách tính và cùng code (`software/evaluation/mean_intervals.py`).
  Chưa biết số người sau lọc hay độ lệch của d_s, nên không giả định trước rằng hai khoảng gần
  trùng nhau. Mọi CI và mức sai lầm ở đây là xấp xỉ.
- **Sai số chuẩn khi phân tầng (đề xuất 2026-12-08, chờ duyệt):** θ của Aurora-BP gộp là trung bình
  đều theo người, tức Σ_h w_h × trung bình_h với w_h = n_h / n. Sai số chuẩn dùng SE² = Σ_h w_h² ×
  s_h² / n_h, trên mẫu gốc lẫn trên từng lượt rút; nhánh Student t dùng bậc tự do n − H (H là số giao
  thức). Code hiện có (`cluster_draw`, `mean_intervals.interval`) rút không phân tầng và dùng SD gộp,
  nên phải bổ sung kèm test đáp án biết trước. CAS-BP không phân tầng.
- **Giá trị p một phía (đề xuất 2026-12-08, chờ duyệt),** H₀: θ ≥ 0, H₁: θ < 0, với t = trung bình
  / sai số chuẩn:
  - p_t = F_{t, ν}(t), ν = n − 1 (n − H khi phân tầng);
  - p_bt = (1 + #{t*_b ≤ t}) / (B + 1), với t*_b = (trung bình*_b − trung bình) / sai số chuẩn*_b;
    hòa tính vào phía ≤; lượt rút có sai số chuẩn bằng 0 cho t*_b = 0 (như code hiện có);
  - p = max(p_t; p_bt).
  - **Quy tắc quyết định là giá trị p.** CI được báo ở mức tương ứng; cận trên của khoảng bao ở mức
    hai phía 1 − 2α nằm dưới 0 gần như đúng khi p ≤ α. Sát ngưỡng, hai cách có thể lệch nhau do bootstrap
    rời rạc và phân vị nội suy; khi đó theo p và ghi rõ.
- **Độ nhạy:** CI percentile, BCa, bootstrap-t riêng, Student t riêng.
- **Giới hạn (chốt 2026-12-02):** bootstrap trên dự đoán ngoài fold đã cố định coi d_s của các người
  là độc lập và không phản ánh biến thiên do các tập train chồng lấp; ghi trong bài.

## 8. Đa kiểm định và quy tắc kết luận (chốt 2026-12-02)

- **Riêng từng bộ.** Kết luận chính cho một đầu ra cần PPG + ΔPAT tốt hơn PPG **và** tốt hơn
  zero-change (kiểm định giao–hợp, như [SAP v1](sap_v1.md) mục 6, phương án A):
  p_IU = max(p_d; p_d⁰).
- **Holm giữa SBP và DBP** trên p_IU, mức một phía chung 2,5 %: p nhỏ hơn ≤ 1,25 % thì tuyên bố đầu
  ra đó rồi xét đầu ra kia ở 2,5 %; không thì dừng. Tương đương các bước CI 97,5 % rồi 95 % của
  SAP v1; bảng báo CI ở mức thật đã dùng.
- **Lặp lại ở cả hai bộ** cho một đầu ra: p_lặp = max(p_IU,Aurora; p_IU,CAS), dùng p_IU **trước**
  Holm của từng bộ, rồi Holm trên hai đầu ra như trên. Phép này chỉ dùng hai giá trị p tổng hợp của
  hai phân tích riêng, không ghép dữ liệu; nó chỉ được làm khi Ban truy cập CAS-BP chấp thuận việc
  báo hai kết quả cạnh nhau (đề cương mục 4.6). Không được chấp thuận thì CAS-BP sang bài riêng và
  không có tuyên bố lặp lại.
- **Phạm vi kiểm soát sai lầm:** mỗi họ (từng bộ; lặp lại) kiểm soát sai lầm loại I của riêng nó ở
  mức một phía 2,5 %, xấp xỉ. Không có kiểm soát chung trên mọi phát biểu (từng bộ, lặp lại, static,
  tương đương, endpoint phụ).
- **Câu viết sẵn:** chỉ một bộ đạt → "chỉ xác nhận ở bộ đó"; hai ước lượng trái dấu, CI rộng →
  "chưa đủ bằng chứng về khác biệt". Không quy khác biệt giữa hai bộ cho một yếu tố (vị trí PPG,
  quần thể, tham chiếu); không phân tích gộp. Chỉ có Aurora-BP thì kết luận chỉ trên Aurora-BP.
- δ dùng để đọc CI (mục 9), không phải ngưỡng kiểm định.

## 9. Đọc kết quả theo δ

- **δ (chốt 2026-12-02):** cố định, chung cho hai bộ: δ_SBP = 2 mmHg, δ_DBP = 1,5 mmHg. Trùng trần
  của SAP v1 để hai bài đọc cùng thước. σ_rep chỉ báo mô tả khi có cặp đo đúng định nghĩa (hai lần
  cuff liền nhau cùng điều kiện; có thể là hai phép đo nằm ngửa liền nhau của giao thức dao động kế,
  điền trước Cổng B). Chênh cuff trước–sau của CAS-BP không dùng làm σ_rep vì chứa cả biến đổi trong
  lượt.
- **Cách đọc** trên CI của θ ở mức thật của mục 8, ký hiệu [L; U], như SAP v1 mục 7:
  - U < −δ: thêm ΔPAT giảm sai số ít nhất δ;
  - U < 0 và L < −δ ≤ U: có lợi, chưa chắc đạt δ;
  - −δ ≤ L và U ≤ δ: tương đương trong phạm vi δ, là kết quả âm tính có thông tin;
  - L > 0 và U > δ: sai số tăng;
  - còn lại: chưa kết luận; không viết "PAT không giúp".

  CI ở mức của Holm không phải CI đồng thời cho các phát biểu tại ±δ, nên cách đọc theo δ là cách
  phân loại mô tả đi kèm kết luận chính, không phải một kiểm định có kiểm soát sai lầm chung (như SAP
  v1 mục 6).
- **Dùng dˢ khi viết bài (đề xuất 2026-12-08, chờ duyệt):** chỉ viết rằng mô hình theo được thay đổi
  huyết áp vượt mức đoán từ BP₀ và thời gian khi CI của θˢ nằm hẳn dưới 0. Không thì viết "chưa vượt
  được baseline static"; không viết rằng tín hiệu không có ích, vì CI chứa 0 không chứng minh điều đó.

## 10. Dữ liệu thiếu

- Không điền giá trị thiếu. Mọi so sánh trên tập chấm chung (mục 4.1).
- Báo theo từng bộ: số người và số hàng mất ở từng bước (cuff không hợp lệ, không có file sóng,
  không tính được đặc trưng PPG, không tính được ΔPAT, mốc phải thay, người không còn hàng chấm).
- Việc mất ΔPAT có thể liên quan tới huyết áp (ví dụ tưới máu kém); kết quả chỉ áp cho các hàng tính
  được ΔPAT. Endpoint 9 cho biết mô hình PPG trên các hàng bị loại.

## 11. Báo cáo

- Sơ đồ luồng người và hàng cho từng bộ.
- Bảng mô tả: tuổi, giới, BMI (Aurora-BP tính từ chiều cao và cân nặng), tình trạng tăng huyết áp và
  thuốc tim mạch (Aurora-BP), giao thức; chỉ mô tả, không dùng để loại hay chia nhóm.
- Bảng chính: θ, θ⁰, θˢ với CI ở mức thật, cách đọc theo δ, MAE tuyệt đối từng mô hình; Aurora-BP
  có dòng gộp và dòng từng giao thức.
- Hình: phân bố d_s (tổng hợp, không kèm mã người); CAS-BP thêm d theo ngày.
- Bảng sai lệch so với SAP, kèm lý do.
- Provenance của mỗi lần chạy: commit, SHA-256 của file dữ liệu và config, phiên bản Python và thư
  viện, seed. Mã phân tích công bố cùng bài, không kèm dữ liệu hay đặc trưng mức bản ghi.

## 12. Kiểm soát thay đổi

- Khóa bằng commit có ngày và đăng ký OSF ở Cổng B, trước khi mở nhãn.
- Sau khóa, trước khi mở nhãn: sửa đổi ghi ngày, lý do và phần bị đổi, đăng bản sửa lên OSF.
- Sau khi mở nhãn: không đổi mục nào; sai lệch bắt buộc (lỗi code, cấu trúc dữ liệu khác mô tả) ghi
  vào bảng sai lệch và báo kết quả theo cả cách cũ lẫn cách mới khi chạy được cả hai.
- CAS-BP chưa được cấp quyền ở Cổng C (29/01/2027): bài 1 chỉ dùng Aurora-BP; CAS-BP sang bài sau
  với SAP bổ sung riêng.

## 13. Việc còn lại trước Cổng B

Chốt mà không dùng huyết áp, ghi kèm ngày vào SAP này.

| Mục | Cách chốt | Nguồn |
| --- | --- | --- |
| Tải Aurora-BP và kiểm kê có SHA-256 (PI đã nhận trách nhiệm DUA, ghi nhận 2026-12-08) | Trước mọi việc dưới | Kế hoạch bài 1 mục 7.3 |
| Tên nhãn `measurement` của tư thế ngồi và vị trí tay; thứ tự ưu tiên mốc; có làm được phân tích cùng ngày không; cặp đo cho σ_rep | Cấu trúc file | Mục 3.2, 9 |
| `date_time` dùng được làm biến thời gian không; giờ địa phương | Cấu trúc file, cột `date_time` | Mục 3.2 |
| Ý nghĩa của `optical_quality`, `waveforms_generated`; có dùng làm điều kiện của hàng không | Tài liệu, cấu trúc file | Mục 3.2 |
| Số người mỗi giao thức Aurora-BP; gộp hay không gộp hai giao thức theo điều kiện ở mục 3.2 | Đếm `pid`; cấu trúc file | Mục 3.2 |
| Ban truy cập CAS-BP trả lời về việc báo hai bộ cạnh nhau (đề cương mục 4.6) | Thư trả lời; không được thì bỏ tuyên bố lặp lại | Mục 8 |
| CAS-BP: số lượt mỗi ngày, độ dài bản ghi, tần số lấy mẫu, lần cuff dùng chung, giờ địa phương | Cấu trúc file khi được cấp quyền | Mục 3.3 |
| Hướng tín hiệu PPG từng bộ, từng kênh | Dạng sóng nhóm phát triển | Mục 5 |
| Foot v1 đã duyệt (hạn 25/12) | Tài liệu foot v1 | Mục 5 |
| Bộ lọc, tham số mốc R, khoảng PAT hợp lệ, N_min | Độ chính xác mốc trên nhóm phát triển | Mục 5 |
| Cửa sổ Aurora-BP (thời điểm bắt đầu cuff) và cắt đầu cuối của CAS-BP | Cấu trúc file, tín hiệu nhóm phát triển | Mục 5 |
| Gộp MAE theo lượt → ngày → người; bootstrap phân tầng và sai số chuẩn phân tầng; giá trị p (code hiện chưa có) | Code và test đáp án biết trước (ví dụ 3–1 ở mục 4.1), trước Cổng C | Mục 4.1, 7 |
| Duyệt các mục ở mục 14 | Trước commit khóa | Mục 14 |

## 14. Các mục đề xuất 2026-12-08, chờ duyệt

| Mục | Đề xuất | Lý do ngắn |
| --- | --- | --- |
| Trình tự, yêu cầu code che nhãn, phụ lục CAS-BP sau Cổng B | Mục 2 | Không đọc được nhãn trước khóa kể cả do lỗi; nội dung chạy phải trùng bản khóa |
| Lần cuff hợp lệ | Thiếu số, mã lỗi có tài liệu, SBP ≤ DBP; khoảng 60–260 / 30–160 chỉ là độ nhạy | Không chọn hàng theo giá trị nhãn trong phân tích chính |
| Mốc có tín hiệu dùng được | PAT và đặc trưng tuyệt đối ở mốc | ΔPAT cần mốc nên không dùng được để xét mốc |
| Nhóm phát triển | Hoán vị có seed trên mã đã sắp; Aurora-BP phân tầng; danh sách ngoài Git và OSF | Tái lập được; danh sách là dữ liệu mức bản ghi |
| Nhãn Aurora-BP | Cột `sbp`, `dbp` như công bố | Kiểm cột quan sát viên cần xem huyết áp |
| Gộp hai giao thức Aurora-BP | Điều kiện gộp ở mục 3.2; không gộp thì xác nhận trên giao thức dao động kế | Quyết trước khóa, không chọn giao thức sau khi thấy kết quả |
| Thứ tự mốc Aurora-BP | Tay trên đùi → tay buông → còn lại theo thời gian | Gần tư thế dùng đồng hồ khi nghỉ; tránh tay giơ cao |
| CAS-BP một người đọc | Dùng số của người đó | Không bỏ lần cuff vì thiếu một người đọc |
| Gộp MAE theo ngày trong code | Tính d_s theo ba bước rồi mới vào hàm CI; test 3–1 | Code hiện có gộp thẳng theo hàng |
| Bước sóng | Holm kiểm d_λ < 0 trên 3 kênh × 2 đầu ra; d_λ − d_hồng ngoại chỉ mô tả | Thăm dò nhưng vẫn hiệu chỉnh như đề cương |
| Độ phủ ΔPAT (endpoint 9) | Dùng lại mô hình PPG đã học, không học lại; mẫu số ghi rõ | Là cách báo của cùng mô hình |
| Phụ lục độ lặp lại | Cặp khác ngày có nhãn chênh ≤ 5 mmHg; SD = √(M / 2), trung bình đều theo người | Ưu tiên thấp nhất |
| Cửa sổ, N_min | Aurora-BP 60 s kết thúc 10 s trước cuff; N_min = 10 | Tránh lần bơm cuff; chốt lại trên nhóm phát triển |
| Đầu vào PPG | Bốn đặc trưng của SAP v1, biên độ dạng log tỉ số; nhịp PPG chỉ dựa trên PPG | So được giữa người; nhánh PPG không dùng ECG |
| Ridge | Hệ số chặn không phạt; chuẩn hóa z tính lại trong từng fold trong; lưới α 13 giá trị; tiêu chí MAE theo người | BP₀ cần hệ số chặn; tiêu chí trùng estimand |
| Mô hình chỉ ΔPAT | Không hệ số chặn, chỉ chia SD, β chung | Δ = 0 cho dự đoán 0, như SAP v1 |
| Hàng train, trọng số | Cùng loại hàng với tập chấm; trọng số như MAE_s | Train và chấm cùng phân bố |
| Chia fold, seed | Mục 6 | Tái lập được |
| XGBoost | Tham số B3 cố định | Độ nhạy, không chỉnh trên dữ liệu |
| CI, sai số chuẩn phân tầng, giá trị p | Khoảng bao như SAP v1; SE phân tầng; p = max(p_t; p_bt) là quy tắc quyết định | Cùng cách tính hai bài; một quy tắc duy nhất sát ngưỡng |
| Lặp lại | Chỉ khi Ban truy cập CAS-BP chấp thuận báo cạnh nhau | Đề cương mục 4.6 |
| Dùng dˢ khi viết bài | Mục 9 | Static là đối chứng công bằng nhưng không phải điều kiện |
