# Kế hoạch phân tích thống kê (SAP) v1 cho RQ1

> **Trạng thái: đề xuất ngày 2026-11-07; mọi mục chốt ngày 2026-11-12; chưa khóa.**
> Các giá trị ghi "chốt sau pilot" và ngưỡng SQI (khóa trên bản ghi G2 của thành viên nhóm, trước
> buổi pilot đầu tiên) vẫn để trống theo quy tắc ở đây.
>
> - **Nguồn đã chốt hay đề xuất trước đó:** [RQ v0.4](../research_questions_v0.1.md) mục 4,
>   [protocol v0.3](protocol_outline_v0.2.md) mục 4.1, 6.4–6.5, 7.3, 9, 10;
>   [kịch bản bài báo](../paper_scenarios_v0.1.md). Chỗ nào SAP đổi so với các file đó đều ghi rõ;
>   các file đó đã được sửa theo ngày 2026-11-12.
> - **Khi nào khóa:** bằng một commit có ngày, **trước pilot**. Sau pilot chỉ được điền những giá
>   trị ghi "chốt sau pilot" (δ, số người), theo đúng quy tắc ở đây, trước khi thu
>   dữ liệu chính.
> - **Những gì không được dùng:** không dùng kết quả RQ1, cũng không dùng sai số mô hình trên
>   pilot hay dữ liệu chính, để chốt bất kỳ mục nào.
> - **Dữ liệu:** SAP này không phụ thuộc dữ liệu người nào. Mô phỏng ở mục 9 chỉ dùng giả định.
> - **RQ2b và RQ3:** dùng lại các quy tắc ở đây; RQ3 là thăm dò.
> - **Sửa 2026-11-10 (chốt 2026-11-12), sau thảo luận:**
>   mục 5 đổi kiểu khoảng tin cậy chính, vì kiểu percentile thiếu phủ ở 15–35 người; mục 6 và 7
>   thêm giới hạn của cách đọc; mục 9 chạy lại mô phỏng với config v2 (cùng giả định, thêm so
>   sánh các kiểu CI và bảng xác suất của từng cách đọc theo δ); mục 13 cập nhật.
> - **Sửa 2026-11-11 (chốt 2026-11-12):** mục 9 thêm hai mô phỏng còn thiếu (SBP và DBP chung
>   một nghiên cứu với Holm; Ridge huấn luyện thật trong LOSO), mục 4 thêm thang trọng số, mục 5
>   và 6 ghi kết quả, mục 13 cập nhật.
> - **Sửa 2026-11-15 (chốt 2026-12-10), sau thảo luận:**
>   lần cuff có cờ `ppg:led_not_locked` ra khỏi hiệu chuẩn, tập phân tích chính và tập học,
>   rồi vào lại endpoint 6 (mục 2, 3, 4); mục 4 ghi rõ tập học bỏ phiên `led_readjusted` và thêm
>   bộ lọc vào các lựa chọn khóa trên pilot; mục 11 chọn phương pháp LoA cho đo lặp; mục 13 cập nhật.
> - **Sửa 2026-11-12 (chốt), sau khi thảo luận:** thêm hai baseline
>   không dùng tín hiệu (trung bình theo pha, độ lệch hằng số) và endpoint phụ bắt buộc dᴾ (mục
>   3, 4, 7, 11); thêm hai endpoint phụ (biến chỉ pha, trung vị theo pha; mục 3); mục 9 thêm kết
>   quả 9 và 10; mục 13 cập nhật.
> - **Sửa 2026-11-19 (chốt), sau mô phỏng v3:** mục 9 thêm kết
>   quả 11 (nhiễu cuff 3–7 mmHg, M6, đo lặp cuff); mục 8 thêm trần δ; mục 13 thêm điểm 11–14
>   (trần δ, điều kiện để M6 vào endpoint chính, đo lặp cuff, máy cuff).
> - **Sửa 2026-11-21 (theo quyết định chốt 2026-11-19):** mỗi người đúng 2 phiên, phiên
>   2 cách phiên 1 từ 7 ngày tới 4 tuần ([protocol](protocol_outline_v0.2.md) mục 3). Mục 1, 2
>   đổi "phiên 2–3"/"ít nhất một phiên sau" thành phiên 2; mục 9 bỏ việc chọn phân bổ phiên sau
>   pilot (quy tắc chỉ còn chọn số người); mục 13 điểm 6 sửa theo. "Phiên ≥ 2" ở các mục khác
>   giữ nguyên chữ, nay nghĩa là phiên 2.
> - **Sửa 2026-11-27 (chốt):** code phân tích từng nhận "phiên 1
>   đạt và có một phiên ≥ 2 bất kỳ đạt", nay đòi đúng phiên 2 đạt. Mục 2 thêm: một nhãn cho mỗi vị
>   trí trong lịch đo và quy tắc đo lại; xét duyệt mã phiên và khoảng 7–28 ngày trước khi xem kết
>   quả. Mục 3 thêm endpoint phụ 12–14. Mục 13 thêm điểm 15–17. Code cài cùng ngày (mục 13,
>   "Còn lại").
> - **Sửa 2026-12-03 (chốt):** mục 13 thêm điểm 18 (C2: không thêm lần bơm cuff, σ_rep từ
>   cặp M0) và điểm 19 (M6: phương án (b), kèm rủi ro P(kết luận chính) thấp khi không có M6), cùng
>   một việc còn lại trước pilot.
> - **Sửa 2026-12-10 (chốt):** mục 3 ghi endpoint 8 là mô tả, chưa có trong code, và
>   thêm endpoint 15 (miền thời gian đã kiểm của đồng bộ ECG–PPG); mục 4 đưa biên độ PPG vào mô
>   hình dạng log (config `rq1-analysis-v2`); mục 5 ghi cách xử lý lượt rút bootstrap-t suy biến;
>   mục 7 tách thành bảy nhóm đọc theo δ; mục 8 thêm cách làm khi pilot không ước lượng được δ;
>   mục 9 ghi rõ các tỷ lệ "tương đương" của lần chạy cũ là tỷ lệ CI nằm trong ±δ; mục 11 tách ME
>   theo người khỏi ME và SD gộp cuff; mục 13 cập nhật.
> - **Sửa 2026-12-23 (chốt):** mục 2 ghi rõ cách xét ngưỡng bỏ M1, M2, nhãn của bản ghi bị ngắt, cách
>   sửa nhãn sau buổi, một bộ mã LED cho cả hai buổi và phần mô tả người tham gia; mục 3 thêm endpoint
>   16 (chênh huyết áp hai tay), thêm lần chạy thứ hai của endpoint 5 và ghi cờ của endpoint 15, cả
>   endpoint 8 đã có trong code; mục 10 thêm sổ lịch đo dự kiến; mục 11 ghi rõ cách tính CI của hai LoA,
>   công thức Zou và đổi cách vẽ hình Bland–Altman; mục 12 thêm lần chạy thử có che nhãn; mục 13 cập
>   nhật.
> - **Sửa 2026-12-24 (chốt):** mục 2 ghi rõ ngưỡng bỏ M1, M2 xét trên mọi số M0 đã gõ, riêng cho SBP và
>   DBP, và một lần sửa nhãn tính là "sau khi ingest" từ lúc nào.
> - **Sửa 2026-12-27 (chốt):** mục 10 ghi rõ ECG không thấy QRS tính là mất ECG.

## 1. Câu hỏi và nguyên tắc

- **RQ1:** ở người khỏe mạnh 18–35 tuổi không có trong dữ liệu huấn luyện, sau khi hiệu chuẩn
  bằng trung bình M0 của phiên 1, thêm PAT vào mô hình đặc trưng PPG có làm giảm sai số dự đoán
  ΔSBP và ΔDBP ở phiên 2 (từ 7 ngày tới 4 tuần sau phiên 1) so với chỉ dùng PPG hay không, và giảm bao nhiêu (RQ mục 4).
- SBP và DBP phân tích riêng. Một lần cuff là một nhãn. Đơn vị suy luận là người. Bootstrap lấy
  mẫu lại theo người.
- PAT = PEP + PTT (cách viết gọn, mốc R), không gọi PAT là PTT.
- **LOSO lồng** (protocol 9.1):
  - vòng ngoài chạy đúng một lần, sau commit khóa mọi lựa chọn;
  - người làm pilot không vào vòng ngoài.

## 2. Dữ liệu và tập phân tích

- **Lần cuff hợp lệ:** có SBP và DBP từ máy cuff, không bị dừng vì lỗi máy (protocol 6.4, mục
  "Số lần bơm").
- **Một nhãn cho mỗi vị trí trong lịch đo (chốt 2026-11-27).** Mỗi buổi có các vị trí cuff định
  trước (M0 ×2, M1, M2). Lần bơm đầu ở một vị trí là lượt gốc; lượt đo lại mang
  `repeat_of_event_id` và `repeat_reason` (`cuff-log-v2`,
  [quy ước dữ liệu](../data_convention.md) mục 4.4).
  - *Khi nào được đo lại:* chỉ ở **M0**, và chỉ khi lượt trước là `no_result`, hoặc người vận hành
    **thấy** người tham gia cử động trong 60 s trước cuff và ghi lại (sự kiện mã 4 loại cử động,
    có giờ) **trước khi bấm `t0`**, tức lúc chưa biết số đo. Quan sát ghi sau `t0` chỉ là sai lệch,
    không cho đo lại. Không đo lại vì số huyết áp, vì tín hiệu, SQI, thiếu PAT hay kết quả mô hình.
  - *Không đo lại ở M1, M2:* lượt đo lại phải chờ ≥ 2 phút, nên rơi vào thời điểm khác của nghiệm
    pháp (sau phút 15 của thở chậm, sau 90 s tính nhẩm). Vị trí M1 hay M2 không có số thì để trống
    nhãn.
  - *Nhãn được chọn:* lượt `valid` **đầu tiên** theo thời gian của vị trí, kể cả lượt gốc có đánh
    dấu cử động. Lượt gốc `no_result` thì lấy lượt đo lại hợp lệ đầu tiên, với cửa sổ tín hiệu của
    chính lượt đo lại. Không có lượt hợp lệ thì vị trí đó thiếu nhãn. Chọn nhãn **trước** khi xét
    tín hiệu: thiếu PAT hay SQI kém không làm đổi lượt được chọn. Mọi phần sau (BP₀, đặc trưng nền,
    ngưỡng ≥ 2 lần cuff của phiên đạt, tập học, tập đánh giá) chỉ dùng nhãn được chọn. Lượt không
    được chọn vẫn giữ trong raw và trong bảng đặc trưng.
  - *An toàn:* mọi số đo, kể cả lượt đo lại và lượt sàng lọc, đều được xét theo ngưỡng an toàn
    ngay khi có; một số đo sau không gỡ được lệnh dừng hay lệnh bỏ nghiệm pháp. Cách xét ngưỡng bỏ
    M1, M2 (chốt 2026-12-23): sau **mỗi** số đo M0, lấy trung bình các số đo M0 đã có của buổi; đạt
    SBP ≥ 140 hoặc DBP ≥ 90 mmHg một lần là bỏ M1 và M2 của cả buổi (protocol 6.4). Trung bình tính riêng
    cho SBP và cho DBP. Số vừa gõ luôn được xét, kể cả khi lượt đó chỉ có một trong hai số hay không
    thành nhãn hợp lệ (sửa 2026-12-24). M1 và M2 chỉ bắt đầu sau đủ hai lượt M0 và khi đã có ít nhất
    một số đo M0 để xét ngưỡng này. Vị trí bị bỏ thì thiếu nhãn. Nếu pilot cho thấy nhiều người mất M1,
    M2 vì quy tắc này thì sửa SAP trước khi thu chính, theo mục 12.
  - *Bản ghi bị ngắt (chốt 2026-12-23):* chương trình ghi bị tắt đột ngột hay máy tính mất điện thì
    bản ghi không có manifest, và tín hiệu của nó không được dùng. Các nhãn cuff của bản ghi đó **vẫn
    giữ vị trí trong lịch**, vì nhãn được chọn trước khi xét tín hiệu. Dòng của chúng mang cờ
    `recording:interrupted` và `ppg:led_not_locked`, không có đặc trưng và không có PAT, nên không vào
    hiệu chuẩn, tập học hay tập đánh giá. Mất tín hiệu không cho phép chọn lượt khác thay nhãn.
  - *Sửa nhãn sau buổi (chốt 2026-12-23):* chỉ sửa lỗi ghi chép, theo phiếu giấy của buổi đo, với hai
    người: một người sửa, một người khác đối chiếu với phiếu. Nhật ký buổi giữ giá trị cũ, giá trị mới,
    lý do và mã hai người. Nhãn của vị trí được chọn lại theo đúng quy tắc trên, và vị trí nào đổi lượt
    được chọn thì ghi rõ. Báo cáo RQ1 nêu số giá trị đã sửa, bao nhiêu giá trị sửa sau khi lần ingest đầu
    tiên của buổi đã bắt đầu (sửa 2026-12-24: kể cả khi lần đó hỏng giữa chừng), và các vị trí đổi nhãn.
    Lý do: sửa trạng thái của một lượt sau khi đã xem tín hiệu có thể làm đổi lượt được chọn.
  - Phân tích độ nhạy: endpoint phụ 12, 13 (mục 3).
- **Người đạt chuẩn** (định nghĩa của [kịch bản bài báo](../paper_scenarios_v0.1.md), chép lại
  để khóa):
  - đã qua sàng lọc;
  - có phiên 1 đạt và phiên 2 đạt (sửa 2026-11-21; bản trước: ít nhất một phiên sau đạt). Một
    phiên đạt khi có ≥ 2 lần cuff hợp lệ tính
    được PAT và đặc trưng PPG ([SQI v1](sqi_specification_v1.md) mục 4);
  - phiên 2 có cờ `led_readjusted` không được tính là phiên đạt;
  - người làm pilot không được tính.
- **Tập phân tích chính:** mọi nhãn được chọn ở phiên ≥ 2 (M0, M1, M2) của người đạt chuẩn,
  tính được cả PAT lẫn đặc trưng PPG. Không lọc theo SQI. Phiên `led_readjusted` không thuộc tập
  này.
- **Xét duyệt mã phiên và khoảng cách phiên (chốt 2026-11-27).** Protocol mục 3: mỗi người đúng
  2 phiên, phiên 2 cách phiên 1 từ 7 tới 28 ngày.
  - *Ai, khi nào:* hai người cùng xét, gồm người quản lý dữ liệu và một thành viên không vận hành
    buổi đó, dựa trên lịch hẹn, phiếu ghi buổi đo và manifest của bản ghi, **trước khi xem** huyết
    áp, PAT, SQI hay kết quả mô hình. Kết quả ghi vào một bảng xét duyệt có version (mã người, bản
    ghi, mã phiên gốc và sau xét, ngày và khoảng cách, bằng chứng, quyết định, lý do, hai người xét,
    ngày xét), khóa trước khi chạy phân tích. Raw và metadata không bao giờ bị sửa.
  - *Một buổi:* lịch hẹn bị hủy trước khi bắt đầu thủ tục thì không tính là buổi. Đã bắt đầu thì
    tính, kể cả buổi bị dừng. Nhiều bản ghi của một buổi (MCU khởi động lại) giữ cùng một mã phiên.
  - *Gõ nhầm mã phiên:* chỉ ánh xạ lại khi bằng chứng cùng lúc chỉ ra đúng một buổi; kiểm lại thứ
    tự thời gian và trùng `event_id` sau khi ánh xạ. Không chắc thì cách ly bản ghi và báo cáo.
  - *Buổi thứ ba thật* (ví dụ phiên 2 bị dừng rồi hẹn lại): tính vào an toàn và số lần bơm, loại
    khỏi mọi mô hình và endpoint của RQ1. Phiên 2 gốc, kể cả khi dở dang, xét theo quy tắc thường;
    trượt thì người đó không đạt chuẩn. Một buổi sau không thay được phiên 2.
  - *Phiên 2 ngoài 7–28 ngày* (hiệu số ngày lịch tại nơi đo giữa hai ngày bắt đầu buổi, tính cả
    ngày 7 và 28): giữ mã S002, gắn cờ sai lệch, người đó ra khỏi tập phân tích chính; endpoint phụ
    14 đưa họ vào lại. Ngày bắt đầu buổi là ngày bắt đầu của bản ghi sớm nhất có lần cuff trong buổi
    đó (ghi rõ 2026-12-23).
  - Code phân tích nhận **bảng đã xét duyệt** và vẫn dừng khi gặp mã khác S001, S002.
  - Báo: số lần sửa mã, ca chưa giải quyết, buổi thứ ba, buổi bị dừng, sai lệch khoảng cách, và số
    người mất khỏi phân tích chính vì từng lý do.
- **Lần cuff không chạy với mã LED đã khóa (sửa 2026-11-15, chốt 2026-12-10):** cờ
  `ppg:led_not_locked` ([SQI v1](sqi_specification_v1.md) mục 3.3) bật khi trạng thái MAX30101
  trong cửa sổ không mang mã LED đã khóa, khi bản ghi của người tham gia không có mã khóa, hay
  khi không xác minh được trạng thái đó. Protocol 6.1 chỉ cho đo sau khi mã khóa có hiệu lực,
  nên đây là cờ tuân thủ protocol, không phải ngưỡng chất lượng tín hiệu.
  - Lần cuff mang cờ không vào hiệu chuẩn (mục 4), không tính cho phiên đạt, không thuộc tập
    phân tích chính, tập học hay PPG-only trên mọi lần cuff (endpoint 3); endpoint 6 đưa chúng
    trở lại.
  - Chỉ bỏ đúng lần cuff đó, không bỏ cả phiên như `led_readjusted`, vì cờ được xác định theo
    từng cửa sổ; khi mã khóa không có hiệu lực cả buổi thì mọi lần cuff của buổi đều mang cờ.
  - Lý do: biên độ PPG đổi theo dòng LED, nên Δ đặc trưng so với nền không còn so được; một
    nền M0 chưa khóa làm lệch mọi Δ về sau, điều endpoint 5 (giữ hiệu chuẩn của phân tích
    chính) không sửa được.
  - Phương án đã cân nhắc và không chọn: chỉ dùng cờ cho endpoint 5 như các cờ SQI khác.
- **Một bộ mã LED cho cả hai buổi (chốt 2026-12-23).** Cờ trên chỉ so bản ghi với mã khóa của chính
  nó, nên lần chạy RQ1 kiểm thêm giữa hai buổi: buổi 1 phải có đúng một bộ mã; buổi 2 phải dùng cùng bộ
  mã đó, trừ khi cả buổi mang cờ `led_readjusted`. Không thỏa thì lần chạy dừng và nêu mã người, không
  tự loại ai. Chỉnh sai do ghi chép thì sửa trong nhật ký buổi có lưu vết rồi ingest lại.
  - Phép kiểm chạy **sau** xét duyệt mã phiên, nên buổi bị gõ nhầm mã cũng được so.
  - Bản ghi đo có mã khóa không rõ ở buổi 1 thì cũng dừng. Không sửa được thì hai người xét duyệt cách
    ly buổi đó kèm lý do; buổi đã cách ly không được so nữa.
  - Buổi 1 dừng trước bản ghi đo đầu tiên thì không có bộ mã nào để so, và người đó không có BP₀.
- **Báo kèm:** số người tuyển, sàng lọc, đạt chuẩn, bỏ cuộc và lý do; số lần cuff theo người,
  phiên, nghiệm pháp; tỷ lệ lần đo mất ECG theo người. Thêm 2026-12-23: tuổi, giới, tay thuận, chu vi
  bắp tay phải, cỡ vòng bít, số người chênh huyết áp hai tay và số người chưa biết chênh lệch, cho mọi
  người (trừ pilot) và cho người đạt chuẩn; chỉ báo khoảng giá trị và số đếm, không báo giá trị của
  từng người. Số lần cuff mang từng cờ và số lần cuff không có PAT báo theo phiên, pha và người.

## 3. Estimand và endpoint

- **Estimand chính** (RQ mục 4.A), riêng cho ΔSBP và ΔDBP:
  - θ = E_s[d_s], với d_s = MAE_s(PPG+PAT) − MAE_s(PPG-only);
  - MAE_s là trung bình |sai số| trên các lần cuff của người s trong tập phân tích chính;
  - mỗi lần cuff có trọng số như nhau trong một người, mỗi người có trọng số như nhau khi tính θ.
- **Estimand đồng chính:** θ⁰ = E_s[d⁰_s], với d⁰_s = MAE_s(PPG+PAT) − MAE_s(zero-change).
- **Endpoint phụ bắt buộc, so với baseline theo pha (chốt 2026-11-12):**
  - θᴾ = E_s[dᴾ_s], với dᴾ_s = MAE_s(PPG+PAT) − MAE_s(trung bình theo pha) (baseline ở mục 4);
  - báo trung bình và CI 95 % khoảng bao (mục 5), dùng chung lượt rút với d và d⁰, luôn có
    trong bảng chính;
  - không phải điều kiện của kết luận chính (mục 7 ghi cách dùng khi viết bài). Phương án đã
    cân nhắc và không chọn: đưa dᴾ thành điều kiện thứ ba của kết luận chính. Dưới các giả định
    của mục 9 (kết quả 9), CI của dᴾ nằm dưới 0 ở ≤ 0,3 % nghiên cứu, nên kết luận chính gần
    như không bao giờ đạt; câu hỏi chính của RQ1 là PAT so với PPG-only, không phải mô hình so
    với giao thức.
- **Lý do cần endpoint này:** PPG-only và PPG + PAT có HR từ PPG, mà HR đổi rõ theo nghiệm pháp.
  Một mô hình chỉ cần nhận ra lần cuff đang ở pha nào (M0, M1, M2) rồi dự đoán mức đổi điển hình
  của pha đó là đã có thể vượt zero-change, dù không theo được BP của riêng từng người. Phép so
  chính d cũng không được che hoàn toàn khỏi điều này: PAT có thể chỉ giúp nhận ra pha tốt hơn HR.
- **Endpoint phụ (không xác nhận), báo với cùng cách tính:**
  1. chỉ các lần cuff M0 ở phiên ≥ 2;
  2. theo từng nghiệm pháp;
  3. PPG-only trên mọi lần cuff có PPG, kể cả lần mất ECG;
  4. PAT-only và ablation PPG + PAT + HR/HRV từ ECG;
  5. tập đã lọc SQI ([SQI v1](sqi_specification_v1.md) mục 5). Báo hai lần (thêm 2026-12-23): theo tập
     loại đã định, rồi bỏ thêm các lần cuff không đánh giá được cử động (`motion:not_evaluable`);
  6. có cả các phiên `led_readjusted` và các lần cuff có cờ `ppg:led_not_locked` (thêm
     2026-11-15), chạy lại cả hiệu chuẩn và tư cách đạt chuẩn. Lần cuff của bản ghi bị ngắt **không**
     được đưa lại (2026-12-23): nhãn của nó không có tín hiệu đi kèm, nên chỉ làm đổi BP₀;
  7. bỏ các lần cuff mang cờ dừng an toàn (protocol 10);
  8. RQ2b: cùng phiên so với khác phiên (RQ mục 5.B); chỉ mô tả (RQ cập nhật 2026-12-01). Có trong
     code từ 2026-12-23: mỗi lượt LOSO của phân tích chính dự đoán thêm các lần cuff M1, M2 phiên 1
     của người được giữ lại. Các lần cuff này không vào tập chính và không đổi phần học. Ba mô hình
     (zero-change, PPG-only, PPG + PAT) dùng cùng các lần cuff, tức lần cuff có cả PPG và PAT như
     tập chính. Bản gộp cuff tính trên người có cuff nghiệm pháp ở cả hai tập. Báo MAE của từng tập và
     hiệu của chúng, mỗi số kèm CI 95 % theo mục 5;
  9. Pearson r giữa ΔBP tham chiếu và dự đoán; tỷ lệ |sai số| ≤ 5 và ≤ 10 mmHg (chỉ mô tả).
  10. **PAT khi mô hình đã biết pha** (chốt 2026-11-12): pha + PPG so với
      pha + PPG + PAT. Hai mô hình thêm cùng ba biến chỉ pha (mục 4), cùng cách chia SD, cùng
      α, cùng thang trọng số. Hiệu MAE theo người và CI như d. Đây là phép kiểm trực tiếp hơn
      cho câu hỏi PAT có thêm thông tin ngoài pha hay không, nhưng là một đặc tả mô hình mới,
      nên không thay phép so chính. Độ nhạy thấp (mục 9, kết quả 10), nên chỉ dùng để mô tả.
  11. Baseline theo pha dùng trung vị thay trung bình (mục 4; chốt 2026-11-12): MAE tối ưu ở trung vị, nên vượt
      trung bình theo pha có thể chỉ nhờ phân bố ΔBP lệch.
  12. **Chỉ lượt gốc** (chốt 2026-11-27): bỏ mọi lượt đo lại; vị trí có lượt gốc `no_result` thì
      thiếu nhãn.
  13. **Thay lượt cử động** (chốt 2026-11-27): ở vị trí M0 có lượt gốc `valid` mang đánh dấu cử
      động (trước `t0`) và có lượt đo lại hợp lệ, dùng lượt đo lại đầu tiên cùng cửa sổ của nó; các
      vị trí khác giữ như phân tích chính.
  14. **Có người phiên 2 ngoài 7–28 ngày** (chốt 2026-11-27): đưa phiên 2 gốc của họ vào, mọi quy
      tắc khác giữ nguyên; báo số người sớm, muộn và khoảng cách thật. Buổi thứ ba vẫn bị loại. Người
      còn trượt vì lý do khác (pilot, phiên không đạt) thì không tính là được đưa lại.
  15. **Miền thời gian đã kiểm của đồng bộ ECG–PPG** (chốt 2026-12-10). Phép đo A6
      chỉ kiểm độ trôi offset ECG–PPG từ phút 10 tới phút 70 tính từ sự kiện mã 3 đầu tiên, trên
      một lượt khoảng 72 phút chạy pin, và chấm trung bình của ba khối 20 phút, không chứng nhận
      từng lần cuff ([kế hoạch đo đồng bộ](../../hardware/test_reports/sync_10min_test_plan.md),
      A6; lượt đạt 2026-12-08 ở [báo cáo bring-up](../../hardware/test_reports/2026-11-20_v1_bringup.md)).
      Buổi đo có thể dài tới 120 phút và luôn bắt đầu bằng cắm USB.
      - Cờ xét trên **toàn bộ** cửa sổ đặc trưng danh định [t0 − L, t0) (các mẫu cho mốc và đặc
        trưng), cả cửa sổ M0 phiên 1 (đặc trưng nền) lẫn cửa sổ chấm, kể cả phần trước phút 10:
        cửa sổ có phần nằm ngoài miền đã kiểm thì mang cờ. Đệm lọc 5 s của code đặc trưng (từ
        `device-features-v5`) không tính, vì chỉ làm ổn định bộ lọc của từng kênh và không cho mốc nào, còn độ lệch thời
        gian giữa hai kênh chỉ ảnh hưởng tới việc ghép R với chân sóng. Ví dụ: cửa sổ
        [602,04; 632,04) s không mang cờ dù đệm bắt đầu ở 597,04 s; cửa sổ [602,00; 632,00) s mang
        cờ (thêm 2026-12-10).
      - Quy đổi thời gian (khóa cùng SAP): gốc là lúc đồng hồ MCU của lần khởi động đó bắt đầu.
        Ở lượt đạt, sự kiện mã 3 đầu tiên đến 2,04 s sau gốc đó (2,29 s sau lúc cắm USB trên
        logic analyzer; lượt trước cho cùng 2,29 s), nên miền đã kiểm là [602,04; 4 202,04) s
        trên đồng hồ MCU. MCU khởi động lại giữa buổi thì gốc là lần khởi động mới.
      - Endpoint chạy lại phép so chính chỉ trên người không có cửa sổ hiệu chuẩn nào mang cờ (bỏ
        cả người, vì tính lại đặc trưng nền từ một phần các lần M0 làm nền lệch mốc với BP₀). Với
        người còn lại, cách tính như endpoint 5 và 7 (dưới đây): mọi lần cuff mang cờ, kể cả
        M1, M2 phiên 1, bỏ khỏi tập học và tập đánh giá, học lại theo mục 4; không xét lại ngưỡng
        ≥ 2 lần cuff mỗi phiên; người không còn lần cuff đánh giá thì không có d_s (thêm
        2026-12-10). Báo số người bị bỏ, số người không còn lần cuff đánh giá và số lần cuff mất,
        riêng ΔSBP và ΔDBP.
      - Đã cài 2026-12-23: ingest (`device-features-v6`) gắn cờ `time:outside_checked_span` cho cửa sổ
        của bản ghi thiết bị không nằm trọn trong miền trên; cờ này không dừng phép tính nào ngoài
        endpoint 15. Để cửa sổ M0 đầu tiên không mang cờ, USB được cắm ít nhất 1 phút trước khi bắt
        đầu tính 10 phút nghỉ (protocol 6.1).
  16. **Bỏ người chênh huyết áp hai tay** (chốt 2026-12-23): bỏ người có hiệu SBP giữa hai tay
      ≥ 10 mmHg ở lần sàng lọc của buổi 1 (cờ `interarm_diff`, protocol mục 4 "Đo hai tay"), rồi chạy
      lại toàn bộ. Người chưa biết chênh lệch (không đo được tay trái) thì giữ lại và báo số người. Lý
      do: cuff ở tay phải còn PPG ở tay trái, nên chênh lệch hai tay có thể làm nhãn không khớp với
      tín hiệu. Ngưỡng 10 mmHg là quy ước của nhóm, chưa có nguồn.
- **Cách tính endpoint 5 và 7 (đề xuất và duyệt 2026-11-14).** BP₀, đặc trưng nền và tư cách
  đạt chuẩn giữ nguyên như phân tích chính. Bộ lọc của endpoint (cờ SQI thuộc tập loại; cờ dừng
  an toàn) chỉ bỏ lần cuff khỏi tập học và tập đánh giá, rồi học lại theo mục 4; không xét lại
  ngưỡng ≥ 2 lần cuff mỗi phiên sau khi lọc. Các mô hình so trên cùng tập cuff còn lại. Người
  không còn lần cuff đánh giá nào thì không có d_s trong endpoint đó; báo số người, lý do và số
  lần cuff còn lại theo người. Ước lượng và CI theo mục 5, riêng SBP và DBP. Phương án đã cân
  nhắc và không chọn: lọc cả lần cuff hiệu chuẩn (đổi BP₀ nên đổi nhãn ΔBP của mọi lần cuff,
  trộn hai hiệu ứng và có thể loại người); giữ BP₀ nhưng tính lại đặc trưng nền từ lần cuff qua
  lọc (BP₀ và đặc trưng nền lệch mốc với nhau). Endpoint 6 vẫn chạy lại toàn bộ vì nó đổi chính
  tập phân tích. Endpoint 12, 13, 14, 16 cũng chạy lại toàn bộ (hiệu chuẩn, tư cách đạt chuẩn, học,
  đánh giá), vì chúng đổi nhãn hay tập người; báo số người và số vị trí thay đổi so với phân tích
  chính, riêng ΔSBP và ΔDBP, kèm số lượt đo lại theo lý do và số vị trí thiếu nhãn theo pha.

## 4. Hiệu chuẩn và đặc trưng

- BP₀ của mỗi người là trung bình các lần cuff M0 hợp lệ ở phiên 1, không có cờ
  `ppg:led_not_locked` (thêm 2026-11-15, mục 2). ΔBP của một lần cuff bằng giá trị cuff trừ BP₀.
  Không còn lần cuff M0 nào như vậy ở phiên 1 thì người đó không đạt chuẩn.
- **Đặc trưng nền:** trung vị của từng đặc trưng trên các cửa sổ M0 phiên 1. Mô hình nhận Δ
  đặc trưng, tức giá trị ở lần cuff trừ giá trị nền. Làm rõ 2026-11-14, theo
  [protocol v0.3](protocol_outline_v0.2.md) mục 3: chỉ các cửa sổ của lần cuff M0 hợp lệ, tức
  cùng các lần cuff cho BP₀; mỗi đặc trưng dùng các cửa sổ có đặc trưng đó, và số cửa sổ được
  báo theo người.
- **Bộ đặc trưng** (RQ mục 4.B), khóa trên pilot, mỗi mô hình một tập cố định:
  - PPG-only: thời gian lên, độ rộng tại 50 % biên độ, log biên độ xung (dưới đây), HR từ PPG;
  - PPG + PAT: thêm ΔPAT;
  - PAT-only: Δ(1/PAT²);
  - ablation: thêm HR và HRV từ ECG.

  **Biên độ dạng log (chốt 2026-12-10; config `rq1-analysis-v2`):**
  - đặc trưng của một cửa sổ là ln A (`ppg_log_amplitude`, A là `ppg_amplitude`), thiếu khi
    A ≤ 0; nền và Δ theo quy tắc chung ở trên, nên Δ = ln A − trung vị của ln A trên các cửa sổ
    M0 phiên 1 có A > 0;
  - với hai cửa sổ M0, nền là ln của trung bình nhân hai biên độ, khác ln của trung vị biên độ
    thô (trung bình cộng); chọn cách này để mọi đặc trưng dùng một quy tắc nền;
  - lý do: biên độ có thang riêng từng người (mã LED khóa riêng, vị trí, da); chia SD trên tập
    học không khử hệ số nhân đó, còn hiệu log thì khử. Bài 1 dùng cùng dạng log tỉ số
    ([SAP bài 1](sap_paper1_v0.md) mục 5);
  - log chỉ khử hệ số nhân không đổi trong người; đổi lực tiếp xúc hay vị trí đeo giữa mốc và lần
    chấm vẫn vào kết quả, nêu là giới hạn (RQ mục 4.F);
  - áp cho mọi mô hình có biên độ: PPG-only, PPG + PAT, ablation và hai mô hình có biến chỉ pha.
    Config `rq1-analysis-v1` (biên độ thô) giữ để đối chiếu.

  Cửa sổ, bộ lọc (thêm 2026-11-15; giá trị dùng cho pilot ở
  [pipeline thiết bị](device_session_pipeline.md) mục 3.4), phương pháp mốc R và chân sóng, quy
  tắc ghép nhịp cũng khóa trên pilot, theo độ chính xác mốc, không theo sai số của RQ1.
- **Thuật toán (chốt 2026-11-12):** Ridge trên Δ đặc trưng, α = 1 cố định, không hệ số chặn.
  Hai mô hình của phép so sánh chính dùng cùng thuật toán và cùng α. Vì α cố định nên bỏ vòng
  trong (protocol 9.1 cho phép).
  - Không hệ số chặn để zero-change là trường hợp riêng: mọi Δ đặc trưng bằng 0 thì dự đoán 0.
  - Vì vậy mỗi Δ đặc trưng **chỉ chia** cho SD của nó trên các lần cuff của người huấn luyện
    trong lượt ngoài, **không trừ trung bình**: trừ trung bình sẽ làm Δ đặc trưng = 0 không còn
    cho dự đoán 0. ΔBP cũng không trừ trung bình.
  - Mô hình học trên mọi lần cuff có nhãn của người huấn luyện: M0, M1, M2 của mọi phiên, mỗi
    người cùng tổng trọng số. Ghi rõ 2026-11-15: trừ các phiên `led_readjusted` và các lần cuff có
    cờ `ppg:led_not_locked` (mục 2), và chỉ các lần cuff tính được cả PAT lẫn đặc trưng PPG; code
    làm vậy từ 2026-11-14 ([pipeline thiết bị](device_session_pipeline.md) mục 4.3 ý 1).
  - **Thang trọng số (đề xuất 2026-11-11, chốt 2026-11-12):** mỗi lần cuff của người s có trọng số
    1 / (số lần cuff của s trong tập huấn luyện), nên mỗi người huấn luyện có tổng trọng số 1 và
    tổng các trọng số bằng số người huấn luyện. α = 1 áp trên thang này. Phải khóa thang, vì với
    α cố định, nhân mọi trọng số với một hằng số sẽ đổi độ co của Ridge.
- Ghi chú: **zero-change** dự đoán ΔBP = 0, tức BP = BP₀.
- **Hai baseline không dùng tín hiệu (chốt 2026-11-12).** "Không dùng tín hiệu"
  nghĩa là không đọc ECG hay PPG của người được dự đoán; chỉ dùng nhãn của người huấn luyện và
  pha theo lịch đo.
  - **Trung bình theo pha (P):** trong mỗi lượt ngoài, với mỗi pha p ∈ {M0, M1, M2}, lấy trung
    bình ΔBP của từng người huấn luyện trên các lần cuff pha p **ở phiên ≥ 2** thuộc tập phân
    tích chính, rồi lấy trung bình đều theo người của các giá trị đó. P dự đoán đúng giá trị
    này cho mọi lần cuff pha p của người bị giữ lại. Nhãn của người bị giữ lại không bao giờ
    vào P.
  - **Độ lệch hằng số (C):** như P nhưng gộp mọi pha thành một, nên chỉ có một giá trị. C chỉ
    tách phần "vượt zero-change nhờ học độ lệch chung giữa các phiên". Nó gần với baseline
    "static" của S4 nhưng không giống: S4 hồi quy trên BP hiệu chuẩn và giờ trong ngày.
  - **Vì sao chỉ dùng phiên ≥ 2:** đó là quần thể được đánh giá. Ở phiên 1, trung bình ΔBP của
    M0 bằng 0 theo cách tính BP₀, nên gộp phiên 1 sẽ kéo mức M0 về 0 một cách giả tạo.
  - **Pha** lấy từ lịch đo (mã sự kiện của người vận hành), không suy ra từ BP đo được, vì suy
    từ BP sẽ làm rò nhãn.
  - **Thiếu pha:** nếu không người huấn luyện nào có lần cuff pha p trong lượt đó thì P dự đoán
    0 cho pha p. Báo số lượt rơi vào trường hợp này, cùng số lần cuff mỗi pha bị bỏ qua (ví dụ
    dừng an toàn trước M2). Vì việc bỏ pha có thể phụ thuộc BP, kết quả chỉ áp cho các lần cuff
    đã đo được.
  - **Trọng số:** trung bình đều theo người trong từng pha. Khi số lần cuff mỗi pha khác nhau
    giữa người, cách này không trùng trọng số 1 / số lần cuff dùng trong MAE_s; ghi rõ khi báo.
  - **Biến thể trung vị** (endpoint phụ 11): thay trung bình đều theo người bằng trung vị của
    các trung bình theo người, cũng trong từng pha.
- **Biến chỉ pha cho endpoint phụ 10:** ba biến 0/1 là M1, M2 và "phiên ≥ 2". Lần cuff M0 của
  phiên 1 có cả ba biến bằng 0, nên mô hình vẫn dự đoán 0 khi mọi Δ đặc trưng bằng 0, đúng như
  mô hình không hệ số chặn ở trên.

## 5. Ước lượng và khoảng tin cậy

- Với mỗi đầu ra, tính d_s và d⁰_s cho từng người đạt chuẩn, rồi trung bình đều theo người.
- **Bootstrap theo người:**
  - lấy mẫu lại người có hoàn lại, cùng các lượt rút cho d và d⁰;
  - 10 000 lượt, seed cố định ghi trong commit khóa.
- **Khoảng tin cậy chính (đổi ngày 2026-11-10, chốt 2026-11-12; bản 2026-11-07 dùng
  percentile):** khoảng bao của hai khoảng sau, tức lấy cận rộng hơn ở mỗi phía:
  - bootstrap-t theo người: mỗi lượt rút chia cho sai số chuẩn của chính lượt đó. Lượt rút mà
    mọi người được rút có cùng một giá trị (sai số chuẩn bằng 0, nhận ra từ chính các giá trị chứ
    không từ phương sai tính ra) cho t* = 0 khi trung bình của lượt bằng trung bình gốc trong mức
    làm tròn; ngược lại t* mang dấu của hiệu đó, với độ lớn bằng |t*| lớn nhất của các lượt khác
    (sửa 2026-12-10, `mean_intervals.constant_draws`; trước đó t* = 0). Với 15–35 người và d_s
    liên tục, lượt như vậy gần như không xảy ra. Có lượt như vậy nằm xa trung bình gốc mà không có
    t* khác 0 để thay (mọi lượt khác có t* = 0, như khi chỉ có hai người) thì CI bootstrap-t, và cả
    khoảng bao, không xác định (NaN): không tuyên bố, cách đọc theo δ là "chưa kết luận" (thêm
    2026-12-10). Mẫu có mọi d_s bằng nhau không thuộc trường hợp này: mọi lượt trùng trung bình,
    sai số chuẩn bằng 0 và CI là [trung bình; trung bình]. Trung bình và phương sai của từng lượt
    tính trên độ lệch so với trung bình gốc; phương sai của một lượt gần như chỉ có một giá trị tính
    lại trên các giá trị của lượt trừ một giá trị của nó, để không mang sai số làm tròn của giá trị
    (`mean_intervals.draw_variances`, sửa 2026-12-10);
  - Student t trên d_s: trung bình ± t(n − 1) × SD / √n.

  Khoảng bao nằm dưới 0 chỉ khi **cả hai** khoảng cùng nằm dưới 0.
- **Lý do đổi** (số ở mục 9, kết quả 5; mọi số là mô phỏng trên giả định):
  - percentile cho CI nằm dưới 0 ở 3,7 % nghiên cứu khi PAT không thêm gì, so với mức danh nghĩa
    2,5 %; BCa không khá hơn (4,0 %);
  - Student t giữ đúng mức khi d_s đối xứng (2,5 %), nhưng lên tới 8,3 % khi d_s lệch phải, tức
    khi vài người có sai số tăng mạnh lúc thêm PAT;
  - bootstrap-t chịu lệch tốt hơn (tối đa 4,1 %) nhưng lên tới 5,1 % khi d_s có đuôi nặng hoặc
    vài người ngoại lệ;
  - khoảng bao giữ 2,3 % ở mô hình BP và tối đa 4,1 % ở các dạng phân bố đã thử. Cái giá là CI
    rộng hơn percentile từ 9 % (35 người) tới 23 % (15 người).
  - Phương án đã cân nhắc và không chọn: chỉ dùng Student t. Đơn giản hơn, nhưng lên tới 8,3 %
    khi d_s lệch phải, mà với 15–35 người thì không kiểm được phân bố của d_s trước khi chạy.
- **Phân tích độ nhạy khai trước:** báo thêm CI percentile, BCa, bootstrap-t riêng và Student t
  riêng. Nếu kết luận chính đổi theo kiểu CI thì ghi rõ là kết luận không vững.
- **Giới hạn:**
  - Mọi kiểu CI ở đây coi d_s của các người là độc lập. Trong LOSO, các mô hình được huấn luyện
    trên những tập người chồng lấp nhau, nên d_s phụ thuộc nhau. Mô phỏng có huấn luyện Ridge
    thật trong LOSO (mục 9, kết quả 8; 2026-11-11) cho thấy phụ thuộc này làm CI trượt nhiều
    hơn danh nghĩa **ở phía trên** (CI nằm hẳn trên θ: tối đa khoảng 8 % so với 2,5 %), tức
    đánh giá thấp lợi ích. Phía dưới, chiều dẫn tới kết luận sai là PAT có lợi, không vượt
    2,5 % ở mọi kịch bản đã chạy. CI chính vì vậy giữ nguyên; độ phủ hai phía chỉ khoảng 92–95 %
    và phải nêu là giới hạn khi báo kết quả.
  - Code: `bootstrap_bp(..., contrasts=..., contrast_ci_methods=(...))` trong
    `software/evaluation/subject_bootstrap.py` tính năm kiểu CI cho hiệu MAE trung bình đều theo
    người (thêm 2026-11-11, có test đáp án biết trước). Công thức nằm ở
    `software/evaluation/mean_intervals.py`, dùng chung với mô phỏng ở mục 9, nên phân tích thật
    và mô phỏng tính CI giống hệt nhau.
- Phân tích hỗ trợ: Wilcoxon signed-rank trên d_s, hai phía, không dùng để kết luận.

## 6. Đa kiểm định (phương án A, chốt 2026-11-12)

Kết luận chính cho một đầu ra cần **cả hai** CI của trung bình d_s và d⁰_s nằm hoàn toàn dưới 0
(kiểm định giao–hợp, RQ mục 4.E). Mỗi CI dùng cùng một mức. Giữa SBP và DBP dùng Holm theo đúng
các bước sau:

1. Xét cả hai đầu ra với CI hai phía 97,5 %.
2. Nếu đúng một đầu ra đạt kết luận chính ở bước 1, xét đầu ra còn lại với CI 95 %.
3. Nếu cả hai đều đạt ở bước 1 thì cả hai đều được tuyên bố.
4. Nếu không đầu ra nào đạt ở bước 1 thì dừng: không đầu ra nào được tuyên bố.

Bảng báo CI ở mức thật đã dùng cho từng đầu ra. Lý do chọn A: kết luận chỉ đúng khi cả hai điều
kiện cùng đạt, nên kiểm định giao–hợp không cần chia mức trong một đầu ra; mô phỏng chung SBP và
DBP (kết quả 7) cho thấy A giữ sai lầm quanh mức danh nghĩa. Phương án đã cân nhắc và không chọn:
B, Holm trên bốn phép so sánh (2 đầu ra × 2 đối chứng). B chia mức thêm trong một đầu ra mà kiểm
định giao–hợp không cần, nên mất độ nhạy mà không giảm sai lầm của kết luận chính.

Ghi chú thêm ngày 2026-11-10:

- Bốn bước trên tương đương Holm với kiểm định một phía ở mức chung 2,5 %: ngưỡng 1,25 % ở bước
  1, rồi 2,5 % cho đầu ra còn lại.
- Sai lầm loại I của kết luận chính lớn nhất khi PAT không thêm gì (d = 0) còn mô hình chắc
  chắn vượt zero-change. Khi đó nó bằng tỷ lệ CI của d_s nằm dưới 0, tức cột `P(U<0)` của các dòng
  "null" ở mục 9.
- CI ở mức của Holm không phải CI đồng thời cho các phát biểu tại ±δ. Cách đọc theo δ ở mục 7 vì
  vậy là cách phân loại mô tả đi kèm kết luận chính, không phải một kiểm định có kiểm soát sai
  lầm chung.
- Mô phỏng chung SBP và DBP (mục 9, kết quả 7; 2026-11-11) cho xác suất sau đủ các bước Holm.
  Khi một đầu ra không có hiệu ứng, tỷ lệ tuyên bố nhầm đầu ra đó không quá 0,6 %, kể cả khi đầu
  ra kia mạnh và đi qua bước 1.

## 7. Đọc kết quả theo δ

Dùng CI của trung bình d_s ở mức thật của mục 6, ký hiệu [L; U]. Đọc đúng như RQ mục 4.E (bảy
nhóm, sửa 2026-12-10):

1. U < −δ: thêm PAT giảm sai số ít nhất δ;
2. L < −δ ≤ U < 0: có lợi, chưa chắc đạt δ;
3. −δ ≤ L và U < 0: có lợi, không quá δ;
4. −δ ≤ L ≤ 0 ≤ U ≤ δ: tương đương trong phạm vi δ; chỉ nhóm này là kết quả âm tính có thông tin;
5. L > 0 và U ≤ δ: sai số tăng, không quá δ;
6. L > 0 và U > δ: sai số tăng;
7. còn lại: chưa kết luận, không viết "PAT không giúp".

Nhóm 3, 4, 5 hợp lại là "CI nằm trong ±δ" (`within_delta` trong báo cáo), đúng nghĩa của nhóm
"tương đương" trước 2026-12-10; báo kèm dấu của CI và việc CI có chứa 0. Bản trước gọi cả CI nằm
hẳn dưới hay hẳn trên 0 là "âm tính có thông tin"; tách ra để một lợi ích hay một thiệt hại đã
thấy không bị đọc thành "tương đương". Cách đọc theo δ là mô tả trên chính CI của kết luận chính,
không có kiểm định riêng cho từng nhóm. Code: `software/evaluation/rq1_sensitivity.reading`, dùng
chung cho mô phỏng và cho `rq1_analysis`.

Ghi chú 2026-11-10: cách đọc thứ hai nghĩa là có lợi nhưng CI chưa loại được khả năng lợi ích
nhỏ hơn δ; nó không khẳng định lợi ích nhỏ hơn δ. Với dải ΔBP dự kiến, cách đọc thứ nhất gần như
ngoài tầm (mục 9, kết quả 6).

**Dùng dᴾ khi viết bài (chốt 2026-11-12).** Kết luận chính giữ đúng lời của RQ
mục 4.E: "thêm PAT làm giảm sai số so với PPG-only và vượt zero-change". dᴾ không đổi kết luận
đó, nhưng giới hạn những gì được viết thêm:

- Chỉ được viết rằng mô hình theo được thay đổi BP của từng người, vượt mức đoán theo pha của
  giao thức, khi CI của trung bình dᴾ_s nằm hoàn toàn dưới 0.
- Nếu CI của dᴾ không nằm hẳn dưới 0: viết "chưa chứng minh được mô hình vượt baseline theo
  pha". Không viết rằng lợi ích chắc chắn chỉ do nhận ra pha, vì CI chứa 0 không chứng minh
  điều đó.
- Vượt P chỉ cho biết mô hình hơn baseline này. Nó không chứng minh phần thông tin riêng từng
  người đến từ PAT; câu hỏi đó thuộc endpoint phụ 10. Khi kết luận chính đạt mà CI của endpoint
  phụ 10 chứa 0, viết rằng chưa tách được phần lợi ích của PAT ngoài việc nhận ra pha.

## 8. Mức hiệu ứng nhỏ nhất đáng quan tâm δ (chốt sau pilot)

- **Quy tắc (chốt 2026-11-12, chưa có nguồn; giá trị tính sau pilot):**
  - σ_rep,X = SD của hiệu hai lần M0 liền nhau trong cùng phiên, chia √2, tính trên mọi phiên
    pilot có hai lần M0 hợp lệ. Đây là SD lặp lại của một lần đo cuff.
  - δ_X = min(trần_X; max(1 mmHg; 0,5 × σ_rep,X)), làm tròn lên bước 0,5 mmHg, với trần_SBP =
    2 mmHg và trần_DBP = 1,5 mmHg (trần thêm 2026-11-19 sau mục 9, kết quả 11.6: nhiễu cuff lớn
    làm δ không trần tăng tới 3,5 mmHg và biến một lợi ích thật thành "tương đương" theo cách đọc
    trước 2026-12-10, nay là CI nằm trong ±δ, mục 7). Khi trần có hiệu lực, báo cả δ không trần
    trong bài.
- **Khi pilot không ước lượng được σ_rep (chốt 2026-12-10; mục 13 điểm 18):** với
  đầu ra có ít hơn hai cặp M0 đủ, ghi "δ theo pilot không ước lượng được". δ của đầu ra đó lấy
  bằng trần (2 / 1,5 mmHg) như một **quy ước**, không có căn cứ từ độ lặp lại của cuff. Trần là δ
  lớn nhất quy tắc cho phép, nên làm nhóm "CI nằm trong ±δ" dễ đạt nhất; vì vậy báo thêm cách đọc
  ở sàn 1 mmHg. Vài cặp cũng chỉ cho SD với rất ít bậc tự do (hai cặp: một bậc), nên mọi trường
  hợp đều báo số cặp đủ, số cặp thiếu và số người theo đầu ra. Trong config `rq1-analysis-v2`:
  `delta_source` của đầu ra đó là `cap_convention`, và báo cáo có thêm `reading_at_floor` ở
  `delta_floor_mmhg` = 1 (code 2026-12-10).
- **Lý do:** cải thiện MAE nhỏ hơn một nửa sai số lặp lại của chính tham chiếu thì khó tách khỏi
  nhiễu tham chiếu trong ứng dụng; sàn 1 mmHg tránh δ quá nhỏ khi pilot ít phiên.
- **Trước pilot**, mô phỏng dùng các kịch bản δ_SBP ∈ {1; 2; 3} và δ_DBP ∈ {1; 1,5; 2} mmHg.
- δ không đổi sau khi chốt, kể cả sau khi thấy dữ liệu chính.

## 9. Mô phỏng độ nhạy (2026-11-07, chạy lại 2026-11-10, v3 2026-11-19; chỉ giả định)

> **Ghi 2026-12-10:** mọi số trong mục này là của các lần chạy ghi ở tiêu đề, với code lúc đó.
> Tỷ lệ "tương đương" của các lần chạy đó là tỷ lệ CI nằm trong ±δ, tức nhóm 3–5 của mục 7 hiện
> nay: số giữ nguyên, chỉ đổi tên. Các lần chạy đó không tách theo dấu, nên không suy ra được tỷ
> lệ của từng nhóm 3, 4, 5. P(kết luận chính) (ví dụ 0,19 / 0,10 ở kết quả 11.2) không phụ thuộc
> cách đọc theo δ. Lượt rút bootstrap-t suy biến nay xử lý khác (mục 5); một lần chạy lại với code
> hiện nay ghi phiên bản riêng và có thể cho số hơi khác.

**Cách làm.** Code: `scripts/simulate_rq1_sensitivity.py` và
`software/evaluation/rq1_sensitivity.py`. Config: `configs/analysis/rq1_sensitivity_v2.json`
(cùng giả định với v1; v1 vẫn chạy được và cho lại số của bản 2026-11-07).

- Mỗi kịch bản mô phỏng 2 000 nghiên cứu. Mỗi nghiên cứu lấy CI theo người với 1 000 lượt rút,
  dùng chung cho d_s, d⁰_s, mọi mức CI và mọi kiểu CI (như mục 5). Các nghiên cứu của một kịch
  bản chia thành 10 khối, mỗi khối một bộ lượt rút riêng (bản v1 dùng chung một bộ).
- **Các bảng dưới đây dùng khoảng bao của mục 5.** Bản 2026-11-07 dùng percentile, nên các số
  của bản đó lạc quan hơn (CI hẹp hơn, tỷ lệ đạt kết luận chính cao hơn).
- Phép kiểm kiểu CI (kết quả 5) còn rút thẳng d_s có trung bình 0 theo năm dạng phân bố (chuẩn,
  t ba bậc tự do, lệch phải, lệch trái, 10 % người ngoại lệ), mỗi dạng 10 000 mẫu, vì mô hình BP
  ở đây dùng sai số chuẩn và d_s của nó gần đối xứng.
- Mỗi phiên đánh giá có 4 lần cuff: M0, M0, M1, M2.
- ΔBP thật gồm ba phần: dao động giữa các ngày (SD 2,5/2 mmHg cho SBP/DBP); M1 (−3/−1,5 mmHg);
  M2 theo ba kịch bản hẹp, vừa, rộng (+3/+8/+15 mmHg SBP; +2/+5/+9 mmHg DBP).
- Nhiễu cuff có SD 3/2,5 mmHg. BP₀ là trung bình hai lần M0.
- Mỗi mô hình bắt được một phần ΔBP thật và có sai số theo người và theo lần cuff.
- Ba kịch bản mô hình: "null" (PAT không thêm gì), "benefit" (PAT giúp vừa) và "strong" (PAT giúp
  mạnh).
- SBP và DBP được mô phỏng riêng, nên chưa chạy được bước Holm giữa hai đầu ra (mục 6). Bảng báo
  xác suất cho từng đầu ra ở mức 95 % (trước Holm) và 97,5 % (bước đầu của Holm).

Mọi tham số là giả định, ghi trong config; số mô hình là kịch bản tự đặt, không phải ước lượng.
Mức nhiễu cuff và dao động giữa ngày được chọn để trung vị |ΔSBP| giữa hai buổi lúc nghỉ khoảng
3 mmHg, như ước lượng đọc từ Hình 3 của S4. Bảng đầy đủ:
[reports/weekly/week_07/rq1_sensitivity_v2/summary.md](../../reports/weekly/week_07/rq1_sensitivity_v2/summary.md)
(SHA-256 `1d6b42cf…`, kèm `report.json`; chạy ngày 2026-11-10 trên bản chưa commit, hash của
code ghi trong `report.json`). Bản 2026-11-07 dùng CI percentile vẫn ở
[rq1_sensitivity/summary.md](../../reports/weekly/week_07/rq1_sensitivity/summary.md)
(SHA-256 `450ac6ed…`).

**Kết quả, chỉ đúng dưới các giả định trên:**

1. **Cùng số buổi thì 2 phiên và 3 phiên mỗi người cho CI gần như bằng nhau.** Độ rộng CI 95 %
   của trung bình d_s ở kịch bản M2 "vừa", mô hình "null" (mmHg):

   | Số buổi | Cách chia | SBP | DBP |
   | --- | --- | --- | --- |
   | 50–51 | 25 người × 2 phiên | 1,48 | 1,08 |
   | 50–51 | 17 người × 3 phiên | 1,45 | 1,04 |
   | 60 | 30 người × 2 phiên | 1,34 | 0,97 |
   | 60 | 20 người × 3 phiên | 1,31 | 0,94 |

   Chênh lệch chỉ 2–4 %, dưới mức 5 % của quy tắc chọn ở cuối mục, nên theo quy tắc đó cách
   nhiều người hơn được ưu tiên. Bản 2026-11-07 (percentile) cho 3 phiên lợi hơn rõ (7–8 %),
   vì percentile không tính tới việc ít người thì phân vị phải rộng hơn. Kết luận này vẫn phụ
   thuộc giả định nhiễu theo lần cuff lớn hơn sai số riêng theo người, nên chốt sau pilot.
   **Đã dùng ngày 2026-11-19:** dựa trên kết quả này, nhóm chốt mỗi người 2 phiên, phiên 2 cách
   phiên 1 từ 7 ngày tới 4 tuần, không có phiên 3 ([protocol](protocol_outline_v0.2.md) mục 3).
   Các dòng "× 3 phiên" ở đây và ở các kết quả sau chỉ còn để đối chiếu.
2. **Khi PAT không thêm gì,** CI dài 0,9–2,0 mmHg (SBP) và 0,7–1,5 mmHg (DBP). Với
   δ_SBP = 2 và δ_DBP = 1,5, ít nhất 92 % nghiên cứu (SBP) và 94 % (DBP) cho CI nằm trong ±δ.
   Bản 2026-11-10 gọi đó là "tương đương trong phạm vi δ", tức kết quả âm tính có thông tin; theo
   mục 7 từ 2026-12-10 đó là nhóm 3–5, chỉ nhóm 4 là âm tính có thông tin, và lần chạy này không
   tách theo dấu.
3. **Dải ΔBP và năng lực của mô hình cùng quyết định khả năng đạt kết luận chính.** Zero-change
   khó vượt khi ΔBP nhỏ. Tỷ lệ đạt kết luận chính (cả d_s lẫn d⁰_s dưới 0, mức 95 %, một đầu ra),
   trên mọi cách chia từ 15 người:

   | Kịch bản M2 | SBP "benefit" | SBP "strong" | DBP "benefit" | DBP "strong" |
   | --- | --- | --- | --- | --- |
   | Hẹp | 0 % | 3–6 % | 0 % | 2–5 % |
   | Vừa | 3–6 % | 20–66 % | 0–1 % | 10–35 % |
   | Rộng | 38–94 % | 84–100 % | 8–27 % | 54–98 % |

4. **R3 hiện tại gần như không phân biệt được dải ΔBP.** Thống kê R3 (trung vị qua người của
   trung vị |ΔSBP|) chỉ đi từ 3,7 lên 4,5 mmHg khi M2 tăng từ +3 lên +15 mmHg, vì một nửa số lần
   cuff là M0. Ngưỡng 15 mmHg vì vậy không bao giờ đạt, kể cả ở kịch bản rộng. Thống kê P2 mới đề
   xuất ở dưới thì đi theo đáp ứng M2 (2,9 → 15 mmHg SBP).
5. **Kiểu CI (thêm 2026-11-10).** Tỷ lệ nghiên cứu có CI 95 % của d_s nằm dưới 0 khi PAT không
   thêm gì (mức danh nghĩa 2,5 %), trung bình trên 36 dòng "null" của SBP; DBP cho số gần như
   trùng. Hai cột cuối là tỷ lệ lớn nhất ở mỗi phía trong phép kiểm theo dạng phân bố:

   | Kiểu CI | Mô hình BP, mức 95 % | Mô hình BP, mức 97,5 % (danh nghĩa 1,25 %) | Dạng phân bố: dưới 0 | Dạng phân bố: trên 0 |
   | --- | --- | --- | --- | --- |
   | Percentile | 3,7 % | 2,3 % | 9,3 % (lệch phải, 15 người) | 9,3 % |
   | BCa | 4,0 % | 2,5 % | 7,1 % (lệch phải, 15 người) | 7,1 % |
   | Bootstrap-t | 2,9 % | 1,5 % | 5,1 % (người ngoại lệ, 35 người) | 4,5 % |
   | Student t | 2,5 % | 1,2 % | 8,3 % (lệch phải, 15 người) | 8,2 % |
   | Khoảng bao (chọn) | 2,3 % | 1,1 % | 4,1 % (lệch phải, 15 người) | 4,2 % |

   - Bản 2026-11-07 ghi tỷ lệ của percentile là "3–5 %, gần mức 2,5 %". Câu đó sai: tỷ lệ này
     cao gấp rưỡi mức danh nghĩa, và ở mức 97,5 % của bước Holm đầu thì gần gấp đôi.
   - Không kiểu CI nào giữ được mức danh nghĩa khi d_s lệch mạnh và chỉ có 15 người. Khi báo kết
     quả phải kèm hình phân bố của d_s.
   - Với 1 000 lượt rút, đuôi 97,5 % chỉ có khoảng 12 lượt. Tăng lên 4 000 lượt thì tỷ lệ của
     bootstrap-t ở mức 97,5 % giảm từ 1,4 % xuống 1,1 % (d_s chuẩn, 15 người), nên 10 000 lượt
     của phân tích thật là cần thiết.
6. **Xác suất của từng cách đọc theo δ (thêm 2026-11-10).** Mức 95 %, δ_SBP = 2 và δ_DBP = 1,5,
   hai thiết kế 25 người × 2 phiên và 20 người × 3 phiên; d là hiệu ứng thật được giả định:

   | Đầu ra, kịch bản M2, mô hình | d (mmHg) | Giảm ít nhất δ | Có lợi, chưa chắc đạt δ | CI trong ±δ (cũ: "tương đương") |
   | --- | --- | --- | --- | --- |
   | SBP, hẹp, "benefit" | −0,61 | 0 % | 3–6 % | 93–97 % |
   | SBP, hẹp, "strong" | −1,17 | 0 % | 36–46 % | 53–64 % |
   | SBP, vừa, "benefit" | −0,81 | 0 % | 9–14 % | 85–91 % |
   | SBP, vừa, "strong" | −1,48 | 0 % | 71–76 % | 24–28 % |
   | SBP, rộng, "benefit" | −1,33 | 0 % | 54–59 % | 41–45 % |
   | SBP, rộng, "strong" | −2,26 | 8–10 % | 89–91 % | 0–1 % |
   | DBP, vừa, "strong" | −1,03 | 0 % | 60–64 % | 36–40 % |
   | DBP, rộng, "strong" | −1,45 | 1 % | 95 % | 4 % |

   - Cách đọc "sai số tăng" không xảy ra; "chưa kết luận" không quá 1 %.
   - **Cách đọc "giảm ít nhất δ" gần như ngoài tầm.** Chỉ kịch bản có hiệu ứng thật lớn hơn δ
     (SBP, rộng, "strong") mới đạt, và cũng chỉ 8–10 %. Mọi hiệu ứng giả định khác đều nhỏ hơn δ,
     nên kết quả tốt nhất có thể là "có lợi, chưa chắc đạt δ".
   - **Khi PAT giúp ở mức vừa, kết quả dễ gặp nhất là CI nằm trong ±δ** (85–99 % ở kịch bản
     hẹp và vừa; bản 2026-11-10 gọi là "tương đương trong δ"), dù hiệu ứng thật khác 0. Theo bảy
     nhóm của mục 7, phần CI nằm hẳn dưới 0 là "có lợi, không quá δ", phần CI chứa 0 là "tương
     đương"; lần chạy này không tách hai phần đó (sửa 2026-12-10). Bài báo khi đó phải viết là lợi
     ích, nếu có, không quá δ; không viết là PAT không có tác dụng.
7. **SBP và DBP chung một nghiên cứu, áp Holm (thêm 2026-11-11).** Code
   `software/evaluation/rq1_holm_loso.py`, `scripts/simulate_rq1_holm_loso.py`, config
   `configs/analysis/rq1_holm_loso_v1.json` (dùng nguyên target và mô hình của config v2); mọi
   thành phần ngẫu nhiên của DBP tương quan ρ với thành phần tương ứng của SBP, ρ ∈ {0; 0,6}
   (giả định). Kết quả: [rq1_holm_loso/summary.md](../../reports/weekly/week_07/rq1_holm_loso/summary.md)
   (SHA-256 `80d58cf5…`, kèm `report.json`; chạy 2026-11-11 trên bản chưa commit). Chạy lại
   2026-11-12 với runner v3 trên commit `edbe46d`, không có thay đổi chưa commit, để thêm kết quả
   9 và 10 (summary SHA-256 `e103e769…`). Mọi số của kết quả 7 và 8 trùng hệt lần trước, vì phần
   thêm không rút thêm số ngẫu nhiên nào.
   - Khi PAT không thêm gì ở cả hai đầu ra: tỷ lệ tuyên bố ít nhất một đầu ra ≤ 0,2 %. Cận
     trên khi mô hình chắc chắn vượt zero-change (Holm chỉ trên CI của d) là 1,5–2,8 %, quanh
     mức danh nghĩa 2,5 % (sai số Monte Carlo khoảng 0,35 điểm %).
   - Khi một đầu ra không có hiệu ứng và đầu ra kia mạnh: tuyên bố nhầm đầu ra không có hiệu
     ứng ≤ 0,6 %. Bước 2 của Holm vì vậy không làm tăng sai lầm trong các kịch bản đã chạy.
   - Cái giá của Holm: ví dụ M2 vừa, "strong" cả hai, 25 người × 2 phiên, ρ = 0: tuyên bố SBP
     26,7 % (một mình ở 95 %: 36,6 %), DBP 13,3 % (17,5 %), cả hai 6,3 %. ρ = 0,6 cho số gần
     như trùng.
   - Giới hạn: phần này dùng sai số mô hình đặt sẵn như các kết quả 1–6, không huấn luyện mô
     hình; chưa thử trường hợp phép so với zero-change là điều kiện chặn.
8. **Ridge huấn luyện thật trong LOSO (thêm 2026-11-11).** Cùng code và config, chỉ SBP, M2
   vừa và rộng. Đặc trưng sinh từ ΔBP thật theo một mô hình tự đặt: ba đặc trưng PPG yếu, một
   đặc trưng HR từ PPG chỉ đánh dấu M2, và ΔPAT với ba mức (không liên quan BP, vừa, mạnh); nền
   đặc trưng đo có nhiễu như BP₀. Mỗi lượt ngoài học Ridge như mục 4 trên n − 1 người. θ (trung
   bình d kỳ vọng của thiết kế) lấy từ một mô phỏng riêng 20 000 nghiên cứu.
   - Tương quan d giữa hai người cùng nghiên cứu gần 0 (−0,017 tới 0,004), và SD của trung bình
     d qua các nghiên cứu xấp xỉ sai số chuẩn ngây thơ (tỷ số 0,82–1,03).
   - Nhưng trung bình d của từng nghiên cứu lệch trái (độ lệch −0,26 tới −2,0): vài nghiên cứu
     có lợi ích lớn hơn hẳn, do các mô hình của một nghiên cứu học trên gần cùng một tập người.
     CI khoảng bao nằm hẳn dưới θ ở 0,4–2,1 % nghiên cứu, nằm hẳn trên θ ở 0,6–8,1 %. Xáo cột
     theo người giữa các nghiên cứu (giữ phân bố từng d_s, bỏ phụ thuộc) đưa hai tỷ lệ về
     1,8–3,3 % và 0,9–2,8 %, nên phần trượt thêm do phụ thuộc giữa các d_s.
   - Phía dưới là phía dẫn tới kết luận sai là PAT có lợi; phía này vẫn trong mức danh nghĩa với
     khoảng bao và Student t (≤ 2,5 %), nhưng không với percentile (tới 3,8 %) và BCa (tới
     4,3 %). Phía trên làm đánh giá thấp lợi ích, tức bảo thủ cho kết luận chính.
   - Khi ΔPAT không liên quan BP, thêm nó làm sai số tăng thật (θ = 0,012–0,050 mmHg); CI nằm
     dưới 0 ở ≤ 0,5 % nghiên cứu.
   - **Hệ quả:** giữ khoảng bao làm CI chính; báo độ phủ hai phía khoảng 92–95 % là giới hạn đã
     biết. Mọi số phụ thuộc mô hình đặc trưng tự đặt; chạy lại với tham số từ pilot.
9. **Hai baseline không dùng tín hiệu trong cùng các lượt LOSO (thêm 2026-11-12).** Cùng dữ
   liệu mô phỏng và các mô hình Ridge của kết quả 8 (summary mục "No-signal baselines"). θᴾ lấy
   từ cùng mô phỏng riêng 20 000 nghiên cứu như θ. Đơn vị mmHg, SBP.
   - **Trung bình theo pha thắng mọi mô hình ở mọi kịch bản.** MAE của nó 4,2–4,3 (M2 vừa) và
     4,4–4,5 (M2 rộng), so với zero-change 5,2 và 6,8, PPG-only 5,0–5,1 và 6,4–6,5, PPG + PAT
     4,7–5,2 và 5,4–6,6. θᴾ dương ở mọi dòng: 0,81–0,85 / 0,69–0,71 / 0,42–0,44 khi M2 vừa (PAT
     không liên quan, vừa, mạnh), 2,0–2,1 / 1,7 / 1,0–1,1 khi M2 rộng.
   - Vì vậy CI của dᴾ nằm dưới 0 ở ≤ 0,3 % nghiên cứu, kể cả khi mô hình đạt kết luận chính (tới
     92 % ở kịch bản mạnh nhất). CI nằm hẳn trên 0 ở 10–100 % nghiên cứu.
   - CI khoảng bao của dᴾ giữ mức: nằm hẳn dưới θᴾ ở 1,5–2,9 %, nằm hẳn trên ở 1,3–2,5 %.
   - Độ lệch hằng số kém zero-change 0,02–0,2 mmHg, vì mô phỏng không có độ lệch hệ thống giữa
     các phiên; nó chỉ có ích khi có độ lệch như vậy (như nhánh dao động kế của S4).
   - **Vì sao:** trong mô hình tự đặt, đặc trưng PPG chỉ theo BP rất yếu, HR chỉ đánh dấu M2 và
     với hệ số khác nhau giữa người, không gì đánh dấu M1, và Ridge không có hệ số chặn. Baseline
     theo pha thì biết đúng mức đổi trung bình của cả ba pha.
   - **Hệ quả:** nếu dᴾ là điều kiện của kết luận chính thì, dưới các giả định này, kết luận chính
     gần như không bao giờ đạt; đó là lý do giữ dᴾ là endpoint phụ bắt buộc. Kết quả cũng
     cho thấy vượt zero-change có thể còn rất xa mới vượt được mức đoán theo pha, nên quy tắc
     viết bài ở mục 7 là cần. Mọi số phụ thuộc mô hình đặc trưng tự đặt; chạy lại với tham số
     từ pilot.
10. **Endpoint phụ 10: cả hai nhánh Ridge có biến chỉ pha (thêm 2026-11-12).** Cùng dữ liệu và
    cùng các lượt LOSO (summary mục "PAT once the model knows the phase"); θᵂ lấy từ cùng mô
    phỏng riêng 20 000 nghiên cứu.
   - Có biến chỉ pha, MAE của hai nhánh xuống 4,1–4,6 mmHg, ngang trung bình theo pha (4,2–4,5);
     nhánh có PAT "strong" thấp hơn nó khoảng 0,1 mmHg.
   - **Phần lợi ích của PAT còn lại sau khi biết pha nhỏ hơn nhiều:** θᵂ = −0,02 tới −0,04 khi
     PAT "benefit" (θ không có biến chỉ pha: −0,09 tới −0,34), −0,13 tới −0,16 khi "strong" (θ:
     −0,37 tới −0,98). Trong mô hình tự đặt, phần lớn lợi ích của PAT ở d đến từ việc PAT theo
     mức đổi BP chung của từng pha.
   - CI nằm dưới 0 ở ≤ 2,4 % nghiên cứu khi "benefit" và 4,5–17 % khi "strong", so với 3–93 % của
     d. Endpoint này vì vậy chỉ để mô tả.
   - Khi PAT không liên quan BP: CI nằm dưới 0 ở ≤ 0,8 %, nằm hẳn dưới θᵂ ở ≤ 1,6 %; CI nằm hẳn
     trên 0 ở 12–25 %, tức thêm một đặc trưng nhiễu vào mô hình đã biết pha làm sai số tăng thấy
     được. Phía trên θᵂ trượt tới 12,5 % khi có hiệu ứng (bảo thủ, như kết quả 8).

**Lưới P2** (cùng summary, mục "P2 grid"): giữ mọi giả định khác, cho trung bình đáp ứng M2 đổi
từ 4 đến 15 mmHg SBP (2 đến 9 mmHg DBP), với 25 người × 2 phiên và 20 người × 3 phiên. Tỷ lệ đạt
kết luận chính ở mức 95 % theo thống kê P2:

| P2 SBP (mmHg) | 4 | 6 | 8 | 10 | 12 | 15 |
| --- | --- | --- | --- | --- | --- | --- |
| "benefit" | 0 % | 1 % | 4–5 % | 14–16 % | 33–37 % | 70–73 % |
| "strong" | 6–7 % | 17–18 % | 35–38 % | 64–66 % | 86–89 % | 98–99 % |

Không có mức P2 nào bảo đảm kết luận chính: xác suất phụ thuộc mạnh vào việc PAT giúp bao nhiêu,
mà điều này chưa biết trước pilot.

**P2/R3 (chốt 2026-11-12, đổi so với bản 2026-10-29 của protocol 6.5; protocol và kịch bản
bài báo đã sửa theo):**

- **Thống kê:** P2 ở pilot dùng trung vị qua người của ΔSBP **có dấu** ở lần cuff M2, so với
  trung bình M0 cùng buổi. Thống kê này đi theo đáp ứng M2, khác R3.
- **Ngưỡng:** **10 mmHg** làm mức báo động, không phải mức bảo đảm.
  - Ở mức 10 mmHg, ngay cả kịch bản PAT giúp mạnh cũng chỉ có khoảng hai phần ba khả năng đạt
    kết luận chính, còn kịch bản giúp vừa khoảng 15 % (số chạy lại 2026-11-10 với khoảng bao;
    bản trước ghi ba phần tư và dưới 25 %). Dưới 10 mmHg thì thấp hơn nữa.
  - Dưới ngưỡng thì báo thầy và rà lại nghiệm pháp (protocol 6.4, "Dự phòng") trước khi thu chính.
  - Con số 10 là lựa chọn dựa trên các kịch bản đã chạy, không suy ra được từ dữ liệu.
- **R3:** giữ làm chỉ số mô tả ở G4 kèm SD của ΔBP tham chiếu, không làm ngưỡng kích hoạt. Lý do:
  thống kê median |ΔSBP| trên mọi lần cuff phiên ≥ 2 gồm cả M0 các phiên sau, nên rất nhỏ ở người
  trẻ, và mô phỏng cho thấy không có ngưỡng nào của nó bảo đảm được kết luận chính; độ nhạy đã
  được phản ánh trong độ rộng CI.

**Kết quả 11: nhiễu cuff lớn hơn, M6 và đo lặp cuff (v3, 2026-11-19; chỉ giả định).**

- **Cách làm.** Config `configs/analysis/rq1_sensitivity_v3.json`, cùng code và runner (v3),
  cùng target và mô hình của v2. Nhiễu cuff SBP 3/5/7 mmHg và DBP 2,5/4/5 mmHg (giả định, chưa
  có nguồn). Thiết kế 15, 25 và 32 người × 2 phiên.
- **M6** là một lần cuff thêm vào mỗi phiên đánh giá, với đáp ứng tự đặt:
  - SBP +10 (SD 6) hoặc +20 (SD 8) mmHg; DBP +7 (SD 5) hoặc +14 (SD 6) mmHg;
  - mỗi mức có hai biến thể: PAT theo M6 như ở các pha khác, hoặc PAT không thêm gì ở M6.
- **Đo lặp cuff** là trường hợp tốt nhất: hai cuff ở M1, M2, M6 lấy trung bình, sai số tương
  quan 0,3, không trôi.
- Dao động giữa ngày giữ nguyên, nên nhiễu 5 và 7 mmHg cho trung vị \|ΔSBP\| lúc nghỉ 4,5 và
  6,0 mmHg. Hai mức này vì vậy không khớp với ước lượng khoảng 3 mmHg đọc từ S4 Hình 3; chúng
  là phép thử độ chịu nhiễu, không phải kịch bản đã hiệu chỉnh.
- Các dòng quyết định chạy lại với 10 000 lượt rút. Mọi số dưới đây là CI 97,5 % (bước Holm
  đầu); SBP và DBP mô phỏng riêng. Sai số Monte Carlo của một tỷ lệ tối đa 1,1 điểm %.
- Luật đọc kết quả (R1–R4) ghi trong config trước khi chạy.
- Kết quả: [rq1_sensitivity_v3/summary.md](../../reports/weekly/week_09/rq1_sensitivity_v3/summary.md)
  (SHA-256 `4e3fbc4c…`, kèm `report.json`; chạy trên commit `16e9103` có thay đổi chưa commit).

1. **Độ rộng CI gần như không đổi theo nhiễu cuff.** Với 32 × 2, M2 vừa, mô hình "null":
   - CI rộng 1,48 / 1,53 / 1,56 mmHg (SBP) và 1,08 / 1,10 / 1,12 mmHg (DBP);
   - tỷ lệ CI nằm trong ±δ cố định (2 / 1,5 mmHg; v3 gọi là "tương đương", tiêu chí R1) là 1,00.

   Tiêu chí R1 (≥ 80 %) vì vậy đạt ở mọi mức. Nhưng R1 đạt cả ở 25 × 2, nên nó **không phân biệt
   được** các thiết kế và không phải điểm nghẽn. Giữ nguyên R1 như đã ghi, không sửa sau khi xem
   kết quả.
2. **Nhiễu cuff làm nhỏ hiệu ứng nhìn thấy.** Ở kịch bản "strong", d so với cuff là −1,49 /
   −1,19 / −0,94 mmHg (SBP), trong khi d so với BP thật vẫn là −1,81 mmHg. P(kết luận chính)
   theo nhiễu cuff:

   | Đầu ra | Nhiễu thấp | Nhiễu vừa | Nhiễu cao |
   | --- | --- | --- | --- |
   | SBP | 0,35 | 0,19 | 0,12 |
   | DBP | 0,14 | 0,10 | 0,08 |

   Ở nhiễu tham chiếu (5 / 4 mmHg), P(kết luận chính) là 0,19 (SBP) và 0,10 (DBP), dưới mức
   báo động 0,50 của R2.
3. **Điểm nghẽn là vượt zero-change, không phải độ rộng CI của d.** Ở 32 × 2, nhiễu 5 mmHg,
   "strong", không có M6: CI của d nằm dưới 0 ở 82 % nghiên cứu, nhưng CI của d⁰ chỉ ở 21 %.
   Lý do: với M0–M2, ΔBP nhỏ nên zero-change khó bị vượt.
4. **Đo lặp cuff giúp ít:** thêm 0–0,11 vào P(kết luận chính), phần lớn ≤ 0,07, dù là trường
   hợp tốt nhất; mức thêm lớn nhất ở nhiễu 7 mmHg.
5. **M6 làm P(kết luận chính) tăng mạnh, phần lớn nhờ vượt zero-change dễ hơn.** Ở 32 × 2,
   nhiễu 5 mmHg, "strong":

   | M6 | PAT theo M6 như các pha khác | PAT không thêm gì ở M6 |
   | --- | --- | --- |
   | Không có M6 | 0,19 | — |
   | +10 mmHg | 0,81 | 0,45 |
   | +20 mmHg | 1,00 | 0,72 |

   - Khi PAT không thêm gì ở M6, CI của d⁰ dưới 0 tăng từ 21 % lên 93 % (M6 +20), còn CI của d
     dưới 0 giảm từ 82 % xuống 76 %. Phần tăng đến từ việc zero-change kém ở M6, không đến từ
     PAT.
   - d trên M0–M2 không đổi khi thêm M6. Thêm M6 cũng đổi estimand: tỷ trọng M0 đi từ 2/4 xuống
     2/5.
   - **Hệ quả:** nếu có M6, kết luận chính dễ đạt hơn mà không chứng minh PAT có ích hơn.
     Endpoint phụ dᴾ và quy tắc viết bài ở mục 7 càng cần. Báo d trên M0–M2 riêng là điều kiện
     để dùng M6.
6. **δ theo quy tắc mục 8 tăng theo nhiễu cuff:** 1,5 / 2,5 / 3,5 mmHg (SBP), 1,5 / 2 / 2,5 mmHg
   (DBP).
   - Ở kịch bản "strong", nhiễu 5 mmHg, 32 × 2, tỷ lệ CI nằm trong ±δ (v3 gọi là "tương đương
     trong δ") là 0,87 với δ theo quy tắc (2,5) và 0,45 với δ cố định 2 mmHg; nhiễu 7 mmHg cho
     1,00 và 0,68.
   - Nhiễu cuff lớn làm một lợi ích thật bị đọc thành "tương đương" theo cách đọc cũ. Theo mục 7
     từ 2026-12-10, phần CI nằm hẳn dưới 0 trong số đó là "có lợi, không quá δ"; δ lớn vẫn kéo một
     lợi ích thật về "không quá δ" (v3 không tách theo dấu).
   - Vì vậy quy tắc ở mục 8 có thêm trần 2 / 1,5 mmHg (chốt 2026-11-19, mục 13 điểm 11). Lần chạy
     v3 không áp trần (R4).
7. **Giới hạn:**
   - sai số mô hình không tăng theo nhiễu nhãn huấn luyện, nên đây chỉ là nhiễu ở nhãn đánh giá;
   - không có người không đáp ứng M6;
   - M2 và M6 không tương quan;
   - không áp Holm chung SBP và DBP;
   - đo lặp không có trôi.

   Mọi số phụ thuộc kịch bản tự đặt.

**Chốt sau pilot (quy tắc, không theo kết quả RQ1):**

1. Chạy lại mô phỏng với các tham số ước lượng từ pilot: SD lặp cuff, dao động giữa ngày, đáp
   ứng M1 và M2. Năng lực mô hình vẫn là kịch bản, vì không được dùng sai số mô hình trên pilot.
   Ghi config và hash.
2. Giữ trần tuyển 35 người, trừ người pilot, và lấy số buổi khả thi từ lịch thu chính.
3. Mỗi người 2 phiên (chốt 2026-11-19, theo kết quả 1). N là số người lớn nhất mà số buổi khả
   thi cho phép với 2 phiên mỗi người, trong trần tuyển; báo độ rộng CI kỳ vọng ở N đó. Nếu N cho
   ít hơn 15 người đạt chuẩn kỳ vọng thì báo thầy trước khi thu chính. (Bản 2026-11-12 chọn giữa
   các cách chia 2 hay 3 phiên cùng số buổi; bỏ khi số phiên đã cố định.)
4. Ghi N và δ vào file này kèm ngày và commit, trước buổi thu chính đầu tiên.

## 10. Dữ liệu thiếu và lượt dừng

Theo protocol mục 10, khóa lại ở đây:

- **Mất nhãn cuff:** lần đo bị hủy. Không điền nhãn.
- **Mất ECG nhưng PPG đạt:** ra khỏi phép so sánh chính; vẫn vào PPG-only trên mọi lần đo
  (endpoint phụ 3). Báo tỷ lệ theo người. **Thêm 2026-12-27:** ECG quá nhỏ để thấy QRS (cờ
  `ecg:low_amplitude`, [SQI v1](sqi_specification_v1.md) mục 3.3) cũng là mất ECG, nên lần đo đó không
  có PAT, HR và RMSSD từ ECG. Trước đó bộ tìm đỉnh có thể lấy nhiễu làm đỉnh R và cho ra một số PAT
  không ứng với nhịp tim nào. Quy tắc chỉ nhìn ECG, không nhìn PAT hay huyết áp. Hai mô hình của phép so
  sánh chính vẫn dùng đúng cùng các lần đo, nên kết luận chỉ nói về các lần đo có ECG dùng được. Ngưỡng
  0,15 mV là bản nháp, khóa cùng các ngưỡng SQI khác trước buổi pilot đầu tiên.
- **Mất PPG:** ra khỏi mọi mô hình có PPG.
- **Lượt bị dừng vì an toàn:** đã có nhãn đầy đủ thì giữ; endpoint phụ 7 bỏ các lượt này.
- **Người chỉ có phiên 1:** không đạt chuẩn, không vào RQ1; báo số người và lý do.
- **Buổi hay lần cuff không diễn ra (thêm 2026-12-23):** bảng đặc trưng chỉ có các lần cuff đã bấm,
  nên phần này đếm từ sổ lịch đo dự kiến ([quy ước dữ liệu](../data_convention.md) mục 4.7). Báo theo
  phiên và pha: số vị trí dự kiến, số vị trí mất vì cả buổi không diễn ra, số vị trí đã bấm cuff, số vị
  trí có nhãn; kèm danh sách buổi không diễn ra và lý do. Người làm pilot không tính. Số vị trí đã bấm
  lấy từ nhật ký buổi, nên gồm cả lần cuff đã bơm nhưng bị dừng trước khi có kết quả.
- **Không điền dữ liệu thiếu bằng mô hình.** Phân tích chính dùng mọi lần cuff có sẵn của người
  đạt chuẩn (complete case ở mức lần cuff).
- Nếu tỷ lệ mất ECG khác nhau rõ giữa nghiệm pháp, nêu là rủi ro thiên lệch, không sửa bằng
  trọng số.

## 11. Báo cáo

- Bảng chính theo đầu ra, cho zero-change, độ lệch hằng số, trung bình theo pha, PAT-only,
  PPG-only và PPG + PAT: MAE (trung bình đều theo người của MAE từng người); ME theo người (trung
  bình đều theo người của sai số trung bình từng người, cùng trọng số với MAE); ME gộp cuff và SD
  gộp cuff (mọi lần cuff như nhau, người nhiều cuff nặng hơn); sai số = ΔBP dự đoán − ΔBP tham
  chiếu; kèm số người và số lần cuff. Ba cột ME/SD tách riêng (sửa 2026-12-10), vì "ME ± SD" dễ
  ghép ME theo người với SD gộp cuff. Thêm trung bình d_s và d⁰_s, CI ở mức thật; trung bình dᴾ_s,
  CI 95 %; cách đọc theo δ. Thêm MAE và ME theo từng pha cho mọi dòng, vì giảm độ lệch thôi chưa
  đủ để nói mô hình theo được BP.
- Luôn báo SD của ΔBP tham chiếu và tỷ lệ |ΔBP| > 5 mmHg, gộp và theo nghiệm pháp.
- **Hình:** d_s theo người; phân bố ΔBP theo nghiệm pháp; Bland–Altman cho dữ liệu đo lặp. Có trong
  code từ 2026-12-23: lần chạy RQ1 ghi ba hình (PNG và PDF) cùng bảng dự đoán theo lần cuff.
- **Bland–Altman cho đo lặp (chọn 2026-11-15, trước khi có dữ liệu; chốt 2026-12-10):** chỉ để
  mô tả, không xác nhận.
  - Trên tập phân tích chính, riêng SBP và DBP, riêng PPG + PAT và PPG-only: mỗi lần cuff cho một
    hiệu e = ΔBP dự đoán − ΔBP tham chiếu.
  - Phương sai của e tách theo Bland và Altman (2007, J Biopharm Stat,
    [doi:10.1080/10543400701329422](https://doi.org/10.1080/10543400701329422)) cho nhiều lần
    đo mỗi người khi giá trị thật thay đổi: phương sai giữa người và trong người ước lượng bằng
    ANOVA một yếu tố ngẫu nhiên theo người, theo công thức của bài cho số lần cuff khác nhau
    giữa người; ước lượng âm thì lấy 0. LoA = độ lệch ± 1,96 × √(phương sai giữa người +
    phương sai trong người).
  - Độ lệch là trung bình đều theo người của trung bình e từng người, khớp cách lấy trung bình
    theo người của mục 3; bài gốc lấy trung bình mọi lần cuff, nên ghi rõ chỗ khác này khi báo.
  - CI 95 % của độ lệch và hai LoA: bootstrap theo người, 10 000 lượt, cùng seed với mục 5;
    mỗi lượt tính lại các thành phần phương sai, người được rút lặp tính là người khác nhau; CI
    là phân vị 2,5 % và 97,5 % của các lượt (ghi rõ 2026-12-23). Đây
    là CI xấp xỉ: dự đoán LOSO giữ cố định nên biến thiên do huấn luyện không được tính (mục 5,
    giới hạn). Phương pháp của Zou (Stat Methods Med Res,
    [doi:10.1177/0962280211402548](https://doi.org/10.1177/0962280211402548)) báo thêm làm độ
    nhạy.
  - **Công thức Zou (ghi rõ 2026-12-23):** phương sai của một hiệu = phương sai của trung bình từng
    người + (1 − 1/m_h) × phương sai trong người, với m_h là trung bình điều hòa của số lần cuff.
    Hai phần có giới hạn χ² với n − 1 và N − n bậc tự do, ghép bằng MOVER thành CI của phương sai,
    rồi ghép với CI của độ lệch thành CI của từng LoA.
  - **CI nào giữ mức (thêm 2026-12-23):** mô phỏng với 15–35 người, 2–4 lần cuff mỗi người, sai số
    phân bố chuẩn: CI bootstrap của hai LoA chỉ phủ 85–93 %, CI của Zou phủ 94–96 %. Vẫn báo cả
    hai. Khi hai CI khác nhau thì đọc CI của LoA theo Zou, và nêu rằng CI bootstrap quá hẹp khi ít
    người.
  - **Kiểm công thức (2026-12-23):** code `software/evaluation/repeated_agreement.py` ra đúng ví dụ
    đã công bố của Bland và Altman (12 người, 60 cặp). Phần Zou ra đúng các giới hạn của bài (bốn
    người đầu của bộ đó, lệch tối đa 0,01); số đối chiếu lấy qua test của gói R SimplyAgree, vì chưa
    đọc được toàn văn bài Zou.
  - Hình: e theo trung bình của ΔBP dự đoán và ΔBP tham chiếu. **Sửa 2026-12-23:** màu và ký hiệu
    cùng chỉ pha; các lần cuff của một người được nối bằng nét mảnh về điểm giữa của người đó. Bản
    trước ghi màu theo người, nhưng 15–35 người thì không có bảng màu nào giúp phân biệt từng người,
    nhất là với người mù màu.
  - Giả định cần nêu khi báo: phương sai trong người như nhau giữa người; sai số trong người
    độc lập (bỏ qua tương quan theo phiên và theo pha); số lần cuff không phụ thuộc giá trị đo.
  - Phương án đã cân nhắc và không chọn: LoA của công thức cho đo một lần (coi mọi lần cuff là
    độc lập), vì nó bỏ cấu trúc đo lặp theo người.
- Mọi kết quả phụ ghi là không xác nhận.

## 12. Kiểm soát thay đổi

- Mọi thay đổi sau khi khóa phải là một commit riêng có ngày và lý do, trước khi chạy vòng ngoài.
- Thay đổi sau khi đã chạy vòng ngoài thì tạo phiên bản mới và báo cả hai.
- Vòng ngoài chạy bằng một script ghi commit, hash dữ liệu, config, và từ chối chạy khi file
  này hay config chưa commit (như các runner B2, B5).
- **Chạy thử có che nhãn (thêm 2026-12-23).** Trong lúc thu dữ liệu, `scripts/rq1_trial_run.py` chạy đủ
  các bước của lần chạy RQ1, nhưng thay mọi số SBP và DBP bằng số giả ngay khi đọc bảng.
  - *Được báo:* phép kiểm nào sẽ làm lần chạy thật dừng; số người, buổi, lần cuff; tỷ lệ tính được đặc
    trưng PPG và PAT; tỷ lệ đỉnh R có chân sóng; trục thời gian; mất gói; các cờ.
  - *Không báo* sai số, CI hay kết luận của mô hình nào.
  - Đây không phải vòng ngoài của mục 1, nên chạy lại được. Kết quả của nó chỉ dùng để sửa chỗ code làm
    khác file này (commit riêng, có ghi nhật ký), không dùng để đổi lựa chọn đã khóa.

## 13. Các quyết định đã chốt và việc còn lại

Đã chốt 2026-11-12 (nhóm tự quyết; mỗi mục có lý do và phương án đã cân nhắc ở mục
tương ứng):

1. Phương án A cho đa kiểm định (mục 6); không chọn B.
2. Quy tắc δ (mục 8); giá trị tính sau pilot theo đúng quy tắc.
3. Ridge với α = 1, không hệ số chặn, không vòng trong (mục 4).
4. 10 000 lượt bootstrap, seed cố định ghi trong commit khóa; CI chính là khoảng bao của
   bootstrap-t và Student t (mục 5); không chọn Student t riêng.
5. P2: ΔSBP có dấu của M2, ngưỡng báo động 10 mmHg; R3 chỉ để mô tả (mục 9).
6. Quy tắc chọn số người sau pilot (mục 9); số phiên cố định là 2 (chốt 2026-11-19).
7. Các endpoint phụ 1–11 (mục 3); thêm sau: 12–14 (điểm 17), 15 (2026-12-10), 16 (2026-12-23).
8. SQI v1 ([sqi_specification_v1.md](sqi_specification_v1.md)): cấu trúc cờ và cách dùng; ngưỡng
   khóa trên bản ghi G2 của thành viên nhóm.
9. Thang trọng số của Ridge (mục 4).
10. Hai baseline không dùng tín hiệu, endpoint phụ bắt buộc dᴾ (không phải điều kiện của kết luận
    chính) và cách dùng khi viết bài (mục 3, 4, 7; mục 9, kết quả 9).

Đã chốt 2026-11-19 sau mô phỏng v3 (mục 9, kết quả 11):

11. **Trần δ:** δ_SBP ≤ 2 mmHg, δ_DBP ≤ 1,5 mmHg, ghi vào quy tắc ở mục 8. Lý do: nhiễu cuff lớn
    làm δ không trần tăng tới 3,5 mmHg và biến một lợi ích thật thành "tương đương" (kết quả
    11.6; cách đọc trước 2026-12-10, nay là CI nằm trong ±δ). Phương án đã cân nhắc: giữ quy tắc không trần (bỏ, vì lý do trên); dùng δ cố định
    không phụ thuộc pilot (bỏ, vì mất căn cứ từ độ lặp lại của cuff).
12. **Điều kiện để M6 vào endpoint chính** (nếu M6 có trong hồ sơ và đạt các tiêu chí pilot):
    - d và d⁰ tính trên các lần cuff M0–M2 được báo riêng, cạnh kết quả chính;
    - dᴾ (baseline theo pha) vẫn là endpoint phụ bắt buộc;
    - tỷ trọng các pha trong MAE cố định trước pilot.

    Lý do: kết quả 11.5 cho thấy M6 làm kết luận chính dễ đạt kể cả khi PAT không thêm gì ở M6,
    vì zero-change kém ở M6.
13. **Đo lặp cuff (C2) không chọn chỉ vì độ nhạy:** lợi ích chỉ 0–0,11, phần lớn ≤ 0,07 (kết quả
    11.4). Vẫn có thể chọn nếu cần ước lượng σ_rep tốt hơn cho δ; quyết cùng C2.
14. **Máy cuff:** ưu tiên model có validation và SD lặp lại nhỏ, vì nhiễu cuff làm giảm khả năng
    đạt kết luận chính nhiều hơn mọi lựa chọn thiết kế khác ngoài M6 (kết quả 11.2).

Đã chốt 2026-11-27:

15. **Một nhãn cho mỗi vị trí, đo lại chỉ ở M0** (mục 2). Phương án đã cân nhắc: giữ mọi lượt
    hợp lệ (bỏ, vì một vị trí có thể đóng góp hai nhãn và lượt đo lại có thể được chọn sau khi
    thấy số); cho M1 đo lại khi `no_result` bằng cách kéo dài thở chậm (bỏ, vì đổi thời lượng
    nghiệm pháp đã nộp hội đồng).
16. **Xét duyệt mã phiên và khoảng 7–28 ngày trước khi xem kết quả** (mục 2). Phương án đã cân
    nhắc: tự động bỏ dòng có mã lạ (bỏ, vì không phân biệt được gõ nhầm với buổi thứ ba); cho buổi
    sau thay phiên 2 trượt (bỏ, vì chọn người theo kết quả).
17. Endpoint phụ 12–14 (mục 3).

Đã chốt 2026-12-03:

18. **C2: không thêm lần bơm cuff.** Giữ lịch M0 × 2, M1 × 1, M2 × 1. Mỗi vị trí lấy nhãn hợp lệ
    đầu tiên, chỉ đo lại ở M0 (điểm 15).
    - Phương án đã cân nhắc:
      - đo hai lần ở M1, M2 rồi lấy trung bình;
      - thêm một lần cuff ở mỗi pha;
      - lặp lại chu kỳ nghiệm pháp.
    - Lý do không chọn: trong trường hợp tốt nhất của mô phỏng (lấy trung bình, không trôi), đo lặp chỉ
      tăng P(kết luận chính) 0–0,11, phần lớn ≤ 0,07 (kết quả 11.4, điểm 13). Thêm lần bơm làm buổi đo
      nặng hơn và có thể đổi thời điểm hay tỷ trọng các pha.
    - σ_rep cho δ (mục 8) lấy từ các cặp M0 của pilot: mỗi phiên đủ cặp cho một hiệu giữa nhãn hợp lệ
      đầu tiên ở hai vị trí M0. σ_rep = SD(M0₂ − M0₁)/√2, tính riêng SBP và DBP.
    - Báo kèm δ: số người, số cặp đủ và số cặp thiếu. Giữ sàn, trần và cách làm tròn của mục 8.
    - Cách xử lý khi có ít hơn hai cặp đủ (không tính được SD) phải ghi trước pilot (mục "Còn lại"
      dưới đây); chốt 2026-12-10 ở mục 8.
    - Máy cuff theo điểm 14: có validation, đủ cỡ vòng bít, độ lặp lại tốt.
    - Không đổi số lần bơm theo kế hoạch hay lịch của ứng dụng buổi đo.
19. **M6: phương án (b) cho kế hoạch nộp lần đầu, nghiệm pháp M0–M2**
    ([đề xuất Tuần 7](../meetings/week_07_de_xuat_sua_protocol_va_ho_so.md) mục 2.5).
    - Phương án (a), đưa M6 vào hồ sơ đầu và endpoint chính, có lợi về dải ΔBP. Nhưng tới ngày chốt
      chưa đạt tiêu chí nào:
      - chưa có thiết bị đo lực có phản hồi và biên bản thử trên bàn;
      - chưa có quy trình (lực, dung sai, thời lượng, tư thế, thời điểm cuff, hồi phục, tiêu chí
        dừng);
      - chưa kiểm K2, K3, K6 trên thành viên nhóm;
      - chưa có duyệt an toàn.
    - Khi hồ sơ sẵn sàng nộp, đối chiếu lại các tiêu chí của mục 2.5 và ghi ngày cùng bằng chứng.
      Chỉ xét lại (a) nếu đạt đủ. Không lùi ngày nộp để chờ M6.
    - Gói sửa đổi M6 chuẩn bị song song: thiết bị đo lực và biên bản thử trên bàn; cách xác định lực
      tối đa và rủi ro; tư thế, mức lực và dung sai, thời lượng, nhịp thở, thời điểm cuff, hồi phục,
      tiêu chí loại và dừng; kiểm K2, K3, K6 khi được phép; duyệt an toàn; các biểu mẫu ở mục 13 của
      [README hồ sơ đạo đức](../ethics/README.md).
    - Chỉ xem xét nộp sửa đổi M6 khi P2 ở pilot **< 10 mmHg**. P2 là trung vị qua người của SBP ở M2
      trừ trung bình M0 cùng buổi (điểm 5). Không tăng cường độ hay thời lượng M1, M2 để đạt P2.
    - Chỉ dùng M6 sau khi được duyệt. Muốn M6 vào endpoint chính thì phải khóa trước pilot có M6:
      tỷ trọng các pha trong MAE, cách áp δ, P2, R3, và tiêu chí đạt (giữ lực, cuff trong plateau, tín
      hiệu, hồi phục, gánh nặng). Pilot M6 phải đạt; áp điểm 12. Duyệt sau khi đã bắt đầu thu chính
      thì M6 chỉ vào phân tích phụ, endpoint chính và δ dùng M0–M2. Mỗi buổi ghi phiên bản protocol.
    - **Rủi ro đã biết:** không có M6, mô phỏng v3 (32 × 2, M2 vừa, nhiễu cuff tham chiếu,
      PAT có lợi "strong") cho P(kết luận chính) 0,19 với SBP và 0,10 với DBP, dưới mức báo động 0,50
      của R2 (kết quả 11.2). Đây là ước lượng theo kịch bản. Với M0–M2, khả năng cao là không vượt
      được zero-change. Chọn (b) là chấp nhận rủi ro này để hồ sơ không trễ.

Đã chốt 2026-12-23 (chi tiết ở mục 2, 3, 10):

20. **Ngưỡng bỏ M1, M2 xét sau mỗi số đo M0**, đạt một lần là bỏ. Phương án đã cân nhắc: chỉ xét
    trung bình của đủ hai số M0 (bỏ, vì trái với "một số đo sau không gỡ được lệnh bỏ nghiệm pháp" và
    kém an toàn hơn khi số đầu cao).
21. **Nhãn của bản ghi bị ngắt giữ vị trí, tín hiệu không dùng.** Phương án đã cân nhắc: giải mã lại
    `raw.bin` còn trên đĩa (chưa làm, vì mất phần kiểm toàn vẹn của manifest; `raw.bin` vẫn được giữ);
    bỏ cả nhãn (bỏ, vì làm đổi vị trí trong lịch theo việc có tín hiệu hay không).
22. **Endpoint 16** và phần mô tả người tham gia.
23. **Sổ lịch đo dự kiến là đầu vào bắt buộc** khi chạy trên dữ liệu thật.
24. **Sửa nhãn sau buổi cần hai người** và được đếm trong báo cáo (mục 2). Phương án đã cân nhắc: chỉ đòi
    người thứ hai khi lần sửa làm đổi lượt được chọn (bỏ, vì sửa một số huyết áp cũng làm đổi ΔBP, và
    một quy tắc cho mọi cột thì khó làm sai hơn).

Còn lại trước khi khóa (cập nhật 2026-12-23):

- ngưỡng SQI v1, khóa trên bản ghi G2 của thành viên nhóm ([SQI v1](sqi_specification_v1.md) mục 6);
- commit khóa SAP có ngày, trước buổi pilot đầu tiên, ghi seed bootstrap;
- ~~sổ lịch đo dự kiến (người, phiên, pha, số lần cuff định đo), trước pilot, để đếm lần đo và
  phiên bị bỏ (mục 4, "Thiếu pha"; mục 10); bảng đặc trưng chỉ có các lần cuff đã bấm (thêm
  2026-11-14)~~ **xong 2026-12-23**: định dạng ở [quy ước dữ liệu](../data_convention.md) mục 4.7, code
  đọc và đếm bằng `--planned-visits`. Còn phải mở sổ và ghi người đầu tiên trước buổi pilot đầu tiên;
- sau pilot, trước thu chính: δ (có trần, mục 8), số người, theo quy tắc ở mục 8
  và 9;
- nếu M6 có trong hồ sơ: tỷ trọng các pha trong MAE, trước pilot (mục 13 điểm 12);
- ~~thêm 2026-12-03: cách tính δ khi pilot có ít hơn hai cặp M0 đủ (không tính được σ_rep), trước
  pilot (mục 13 điểm 18)~~ **chốt 2026-12-10** ở mục 8;
- ~~thêm 2026-12-10: duyệt biên độ dạng log và config `rq1-analysis-v2` (mục 4); bảy nhóm đọc theo δ
  (mục 7); ba cột ME/SD (mục 11)~~ **chốt 2026-12-10**;
- ~~thêm 2026-12-10: code endpoint 8 (RQ2b, mô tả), trước lần chạy bài 2 (mục 3)~~ **xong
  2026-12-23**;
- thêm 2026-12-10: endpoint 15, trước pilot: ~~cờ miền thời gian đã kiểm trong code đặc trưng và
  phân tích; thứ tự buổi đo để các cửa sổ M0 nằm sau phút 10~~ **xong 2026-12-23** (mục 3; protocol
  6.1). Còn lại: kiểm trên pin cho đủ thời lượng buổi đo nếu làm được, khi đó mở rộng miền đã kiểm;
- ~~thêm 2026-11-15: code Bland–Altman cho đo lặp (mục 11) có test đáp án biết trước, trước lần
  chạy xác nhận~~ **xong 2026-12-23**, cùng ba hình của mục 11;
- ~~thêm 2026-11-15: kiểm mã LED khóa giống nhau giữa các phiên của cùng một người; hiện mỗi bản
  ghi chỉ được so với mã trong metadata của chính nó (mục 2), cần xong trước pilot~~ **xong
  2026-12-23** (mục 2, "Một bộ mã LED cho cả hai buổi");
- thêm 2026-11-15: đánh giá bộ lọc (mép cửa sổ, độ lệch chân sóng sau lọc) trên bản ghi G2 của thành
  viên nhóm, rồi khóa trên pilot (mục 4).
- thêm 2026-12-23: điền độ trễ L của ECG và PPG xanh cùng mã bo đã đo vào mẫu metadata và config
  ingest ([Packet Schema V0.2](../../configs/hardware/Packet_Schema_V0.2.md) mục 7), trước buổi pilot
  đầu tiên. Thiếu L thì không tính được PAT, và ứng dụng không cho mở buổi đo người tham gia.
- ~~thêm 2026-11-27: code cho mục 13 điểm 15–17~~ **xong 2026-11-27**: ingest đọc `cuff-log-v2`,
  phân tích chọn một nhãn cho mỗi vị trí, nhận bảng xét duyệt phiên, kiểm 7–28 ngày, endpoint 12–14,
  có test đáp án biết trước ([pipeline](device_session_pipeline.md) mục 1, 4.1). Kiểm "cử động ghi
  trước `t0`" nằm ở ứng dụng buổi đo. Để không thiếu bản ghi hay phiên MCU nào (thiếu bảng của lượt đo
  lại thì endpoint 12, 13 đổi mà không báo), mỗi buổi có `session_index.json` và lần chạy đòi
  `--session-indexes`; hash của bảng xét duyệt khóa trong
  `configs/data/session_adjudication_lock.json` được commit ([đặc tả ứng dụng buổi đo](
  session_app_spec_v0.md) mục 10.1). Đã cài 2026-11-27. Sửa 2026-12-23: khóa của bảng xét duyệt gồm
  người, buổi gốc và bản ghi, vì hai buổi của một người dùng chung tên bản ghi; chỉ mục buổi có số lần
  sửa, và chỉ bản mới nhất được dùng.

Chốt 2026-12-10: cờ `ppg:led_not_locked` loại theo từng lần cuff (mục 2, 3, 4);
phương pháp LoA cho đo lặp (mục 11).

Đã xong: mô phỏng có huấn luyện Ridge thật trong LOSO và mô phỏng chung SBP và DBP (2026-11-11,
mục 9, kết quả 7 và 8); baseline không dùng tín hiệu mạnh hơn zero-change (2026-11-12, kết quả 9
và 10; [RQ](../research_questions_v0.1.md) mục 8).
