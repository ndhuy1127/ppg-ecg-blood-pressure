# Kế hoạch phân tích thống kê (SAP) bài 1: ΔPAT sau một lần hiệu chuẩn trên Aurora-BP và CAS-BP

> **Trạng thái: chưa khóa.** Nội dung chốt 2026-12-27, trừ hướng ECG (P4) và sóng được đánh dấu là R
> (mục 5): hai phần này sửa cùng ngày, chờ người thứ hai xem lại, dự kiến khóa 2026-12-28. Khóa ở Cổng B
> bằng commit có ngày và đăng ký công khai (OSF), **trước khi mở biến huyết áp** của bất kỳ bộ nào. Hash
> của commit khóa, SHA-256 và đường dẫn OSF ghi ở [kế hoạch bài 1](../plans/PAPER1_PUBLIC_DATA_16W.md)
> mục 5, vì từ commit khóa không sửa file này nữa; mọi thay đổi theo mục 12.
>
> - **Bốn loại mục.** "Chốt 2026-12-02" là quyết định ở kế hoạch bài 1 mục 7, chép vào đây để khóa.
>   "Chốt 2026-12-10" là mục mới của bản khung 2026-12-08 (tóm tắt ở mục 14). "Điền trước Cổng
>   B" là giá trị chỉ chốt được khi có cấu trúc file hoặc tín hiệu của nhóm phát triển, và được chốt
>   mà không dùng huyết áp (mục 13). "Chốt 2026-12-08" là các mục điền từ tài liệu và cấu trúc file
>   Aurora-BP trước Cổng A, chỉ đọc cột không phải huyết áp ([kế hoạch bài 1](../plans/PAPER1_PUBLIC_DATA_16W.md)
>   mục 7.4).
> - **Nguồn:** kế hoạch bài 1 mục 1 và 7; [câu hỏi nghiên cứu bài 1](../research_questions_paper1.md)
>   (lý do, đối chứng và bảng so thiết kế; thêm 2026-12-11); [đề cương CAS-BP](../literature/cas_bp_access_request.md)
>   mục 4 (phạm vi được phép dùng dữ liệu); [ghi chép Aurora-BP](../literature/aurora_bp_access_and_variables.md);
>   [SAP v1](sap_v1.md) của bài 2 (kiểu khoảng tin cậy, đa kiểm định và cách đọc theo δ dùng lại ở
>   đây); [định nghĩa chân sóng](device_ppg_foot_definition_v1.md).
> - **Không dùng để chốt bất kỳ mục nào:** giá trị huyết áp của hai bộ; các cột đặc trưng có sẵn của
>   Aurora-BP (`features.tsv`); kết quả của bất kỳ mô hình nào trên hai bộ.
> - **Bài 2** giữ SAP v1. Bài 1 không dùng dữ liệu thiết bị; bài 2 không dùng mô hình học từ dữ
>   liệu công khai.
> - **Sửa 2026-12-10 (chốt; tóm tắt ở mục 14):** mục 1 (RQ-A, phạm vi DUA), 2 (những
>   gì được đọc và đã xem trước khóa, bản kê khóa, hai pha của lần mở nhãn), 3.2–3.3 (thứ tự thời
>   gian, lần đo lại, cuff dùng chung), 4.3 (endpoint 7, 8, 9, 11, 14 mới), 5 (mốc R, hướng ECG,
>   đồng hồ Aurora-BP, trạng thái chân sóng, tập nhịp, bước nhảy PAT), 6 (chia fold, tập học thiếu
>   người), 7 (lượt rút suy biến, kiểm sai lầm loại I), 8 (mức CI theo Holm, p_lặp, mức và kiểm sai
>   lầm loại I của họ lặp lại), 9 (bảy nhóm đọc theo δ), 13.
> - **Sửa 2026-12-13 (chốt):** mục 2 (thứ tự mở nhãn giữa hai bộ), 12 (ngày cắt CAS-BP 20/02/2027
>   thay cho Cổng C), theo lịch 12 tuần của kế hoạch bài 1.
> - **Sửa 2026-12-20 (chốt):** mục 2 (pha đếm chạy trọn đường xử lý, tên khóa của hai file mở nhãn,
>   cách tính SHA-256, bản ghi cho phép mở nhãn Aurora-BP, danh sách nhóm phát triển nhận theo
>   SHA-256), 3.1 (không thêm điều kiện cho lần cuff hợp lệ), 5 (lọc có đệm và mép cửa sổ, P8 và số
>   nhịp tối thiểu của PAT, dung sai số học của P8 và P12, P11 bước dự phòng chỉ dùng PPG, "t bất
>   thường" bỏ cả đặc trưng PPG, nhịp tim PPG, mẫu đánh dấu [50; 95) s, phạm vi duyệt foot v1 cho
>   bài 1), 13.
> - **Sửa 2026-12-22 (chốt):** mục 2 (phụ lục CAS-BP khi được cấp quyền trước commit khóa; điều kiện
>   mở nhãn giữa hai bộ, ngày chót 14/03/2027 và trạng thái `excluded`; bản kê Cổng C liệt kê bản sửa
>   và bắt buộc có file cấu hình tín hiệu), 3.3 (đơn vị gắn nhãn và cuff dùng chung khi chưa xác định
>   được), 4.3 (quy tắc chung về mốc, hàng và học lại; endpoint 13, 14), 5 (việc phải làm khi không
>   đạt tiêu chí kỹ thuật; bản ghi được đánh dấu, cách rút thời điểm bắt đầu, R chuẩn của hai người;
>   cách gộp tiêu chí 1, số nhịp tối thiểu của tiêu chí 2 và 3; bản ghi của P11), 6 (hàm mất mát của
>   Ridge), 7 (cách rút bootstrap, luồng con và thứ tự rút, cách tìm biên), 8 (lặp lại khi trượt xác
>   nhận; cách báo khi chỉ mô tả), 12 (bản sửa sau khóa là file riêng, theo từng bộ).
> - **Sửa 2026-12-23 (chốt):** mục 2 (nhật ký mở nhãn ghi trước khi đọc nhãn; ba file của kiểm sai
>   lầm loại I ở Cổng C; tên khóa của `diagnostics`; tìm lại biên khi kiểm file mức quyết định; danh
>   sách nhóm phát triển dùng trọn từ Cổng B, SHA-256 của bản kê Cổng B gõ lại khi mở nhãn,
>   `source_pool_sha256` trong bản kê Cổng C, kiểm lại file đếm khi đọc), 5 (vị trí thống nhất khi xem
>   lại R, sườn của R chuẩn gộp từ nhiều dấu, làm rõ hai số báo thêm ở điểm 4; file dấu vết ghi trước lần
>   kiểm giữ lại duy nhất, dựng lại chuẩn ở mỗi lần dùng, trang đánh dấu chỉ hiện số thứ tự, tỷ lệ người
>   có R đúng ở cả hai lần đo), 7 (ghi rõ các chỗ còn đọc được hai cách khi viết code mô phỏng), 12 (hai
>   dòng bắt buộc trong file bản sửa).
> - **Sửa 2026-12-24 (chốt):** mục 2 (thứ tự việc trong pha phân tích; khi nào đọc `participants.tsv`;
>   lần chạy thử chạy cả phần phân tích), 4.3 (báo thêm ở endpoint 3, 7, 8), 4.4 mới (các chỗ còn đọc
>   được hai cách khi viết code phân tích Aurora-BP), 5 (P8 xét thêm bước nhảy PAT trước MAD; ngày
>   duyệt foot v1 cho bài 1), 7 (dung sai của hòa ở p_bt; mẫu hai người), 8 (mức CI khi hai p_IU bằng
>   nhau), 10 (cách đếm mất mẫu), 11 (bảng mô tả, hình, bảng sai lệch, đầu ra).
>   Quy tắc tuyên bố của phân tích chính không đổi.
> - **Sửa 2026-12-27 (chốt):** mục 5 (P1, P2: kênh không đổi trong đoạn lọc thì đầu ra bằng 0; ghi rõ cách
>   xử lý kênh có mẫu trống).
> - **Sửa 2026-12-27 (chờ xem lại):** mục 5 (P4 và "Hướng ECG theo bản ghi": hai sóng của QRS cao gần bằng
>   nhau thì hướng theo sóng đến trước, thêm q_pol; "Đánh dấu": sóng nào của QRS được đánh dấu là R; điểm 4:
>   báo số bản ghi theo cách quyết hướng), mục 1 (dẫn tới quy ước về R ở mục 5).

## 1. Câu hỏi và nguyên tắc

- **RQ-A (chính).** Chỉ dùng cuff và tín hiệu ở lần đo ban đầu làm mốc hiệu chuẩn, thêm duy nhất
  ΔPAT (đỉnh R → chân sóng PPG) vào cùng mô hình bốn đặc trưng PPG (mục 5) làm MAE theo người của
  ΔSBP và ΔDBP ở ngày sau thay đổi bao nhiêu, so với cùng mô hình không có ΔPAT? Trả lời riêng cho
  Aurora-BP (PPG cổ tay, lần khám quay lại theo giao thức) và CAS-BP (PPG ngón tay, D+7 tới D+21),
  riêng SBP và DBP. Sửa 2026-12-10: bản trước ghi Aurora-BP "sau ≥ 24 giờ" theo mô tả giao thức,
  trong khi khoảng cách đo được là 0,8–1,4 ngày (mục 3.2); không loại người hay hàng theo khoảng cách
  này. Kết luận chỉ nói về mô hình bốn đặc trưng; so với tập đặc trưng PPG lớn hơn là endpoint 14
  (mục 4.3).
- **RQ-B (phụ, chỉ CAS-BP).** Hiệu sai số giữa hai mô hình ở D+21 khác ở D+7 bao nhiêu (tương tác
  giữa ΔPAT và thời gian từ lúc hiệu chuẩn).
- **Nguyên tắc (chốt 2026-12-02):**
  - mỗi bộ phân tích riêng bằng cùng một code; không gộp, không liên kết bản ghi, không áp mô hình
    học từ bộ này sang bộ kia (DUA của cả hai bộ cấm kết hợp nguồn);
  - PAT = PEP + PTT, mốc R theo quy ước ở mục 5 ("Sóng được đánh dấu là R"; ghi rõ 2026-12-27); không gọi
    PAT là PTT. "rPAT" là tên cột của Aurora-BP, không dùng;
  - chia theo người; một lần cuff (hay một nhãn ghép từ các lần cuff theo mục 3) là một nhãn;
    đơn vị suy luận là người; bootstrap lấy mẫu lại người;
  - không chọn gì trên dữ liệu đem chấm: mọi lựa chọn có dùng nhãn đều nằm trong vòng trong của
    phần train (mục 6).
- **Phạm vi DUA (sửa 2026-12-10).** CAS-BP chỉ được dùng cho các phân tích trong đề cương (mục
  4.2–4.5). Năm điểm sau vượt chữ của đề cương; Ban truy cập dữ liệu CAS-BP phải xác nhận đích danh
  từng điểm trước khi chạy trên CAS-BP, và điểm nào không được xác nhận thì làm theo cách ghi sau
  dấu gạch, ghi vào bảng sai lệch (mục 11):
  1. thay mốc khi lượt 1 ngày D không hợp lệ (mục 3.3; đề cương ghi "lượt đầu của ngày D") — không
     được thì người có lượt 1 không hợp lệ bị loại;
  2. độ nhạy bỏ lần cuff ngoài 60–260 / 30–160 mmHg (mục 3.1) — không chạy trên CAS-BP;
  3. phép kiểm lặp lại p_lặp (mục 8; đề cương mục 4.6 chỉ hỏi việc báo hai kết quả cạnh nhau) —
     không có tuyên bố lặp lại;
  4. endpoint 14 (tập tám đặc trưng PPG) — không chạy trên CAS-BP;
  5. phân tích cùng ngày học lại mô hình trên hàng cùng ngày (endpoint 3), trong khi đề cương ghi
     "cùng các mô hình" — dùng chính các mô hình của phân tích chính, biến thời gian bằng 0, và ghi
     đây là ngoại suy.

  Các mục khác của mục 4.3 là cách báo của cùng các mô hình trong đề cương. Phân tích ngoài danh
  sách phải xin Ban truy cập trước. Với Aurora-BP: không tái định danh, không chia sẻ đặc trưng mức
  bản ghi, chỉ công bố kết quả tổng hợp.

## 2. Che nhãn và trình tự

**Trình tự (chốt 2026-12-10):**

1. Tải dữ liệu sau khi PI nhận trách nhiệm DUA (Aurora-BP) hay sau khi được cấp quyền (CAS-BP);
   kiểm kê mọi file kèm SHA-256.
2. Chốt các mục "điền trước Cổng B" (mục 13) trên tài liệu, cấu trúc file và tín hiệu của nhóm phát
   triển.
3. Commit khóa SAP và đăng ký OSF (Cổng B).
4. Chạy thử toàn bộ đường xử lý với nhãn tổng hợp (Cổng C), kể cả kiểm sai lầm loại I (mục 7);
   khóa code.
5. Mở nhãn và chạy **đúng một lần** theo SAP trên từng bộ.

**Phụ lục CAS-BP (sửa 2026-12-22).** Các mục "điền trước Cổng B" của CAS-BP (mục 13) chốt trong một
phụ lục có ngày, đăng OSF khi nhãn CAS-BP vẫn bị che, trước Cổng C của CAS-BP. Quy tắc này như nhau
dù quyền truy cập tới trước hay sau commit khóa. Được cấp quyền trước commit khóa thì vẫn khóa đúng
lịch: không chờ CAS-BP và không sửa SAP theo cấu trúc file vừa nhận. Phụ lục chỉ điền giá trị, không
đổi quy tắc đã khóa.

**Điều kiện mở nhãn của hai bộ (chốt 2026-12-13; viết lại 2026-12-22).** Chỉ mở nhãn Aurora-BP khi
Aurora-BP đã qua Cổng C **và** một trong ba điều sau đúng. Chưa điều nào đúng thì code Aurora-BP khóa
và chờ:

1. CAS-BP đã nhận dữ liệu tới hết ngày cắt 20/02/2027 và đã qua Cổng C của nó, không muộn hơn ngày
   chót 14/03/2027 (dưới đây); qua trước ngày cắt cũng được;
2. chưa nhận dữ liệu CAS-BP (được cấp quyền và tải được) tới hết ngày cắt: mở từ 21/02/2027. Dữ liệu
   về sau ngày cắt không đổi trạng thái này;
3. CAS-BP đã ra khỏi bài 1 theo văn bản ở dưới.

Mỗi thời điểm chỉ có một trạng thái, xét theo thứ tự (chốt 2026-12-22): đã có văn bản ra khỏi bài 1
thì là điều 3, kể cả khi CAS-BP đã qua Cổng C trước đó; không có văn bản thì xét điều 2, rồi điều 1;
không điều nào đúng thì chờ. Hết ngày cắt mà chưa nhận dữ liệu thì đã là điều 2, không lập văn bản
ra khỏi bài 1 nữa.

Một bộ "qua Cổng C" khi bản kê Cổng C của nó đã lập và SHA-256 của bản kê đã đăng OSF. Ngày qua là
ngày đăng bản kê đầu tiên; lập lại bản kê vì một bản sửa (mục 12) không đổi ngày này. CAS-BP chỉ qua
được Cổng C khi Ban truy cập đã đồng ý bằng văn bản việc báo hai bộ cạnh nhau (mục 8; đề cương mục
4.6). Thư cấp quyền không nhắc tới việc này thì chưa tính là đồng ý, cũng không phải từ chối: hỏi lại
và chờ.

Nhãn CAS-BP cũng chỉ mở khi Aurora-BP đã qua Cổng C. Mục đích: không chỉnh đường xử lý của bộ này sau
khi đã thấy kết quả của bộ kia, để CAS-BP là lần lặp lại độc lập
([kế hoạch bài 1](../plans/PAPER1_PUBLIC_DATA_16W.md) mục 5.1). Bản 2026-12-13 cấm mở trước ngày cắt kể
cả khi CAS-BP đã qua Cổng C; câu đó bỏ, vì khi cả hai bộ đã khóa code thì chờ thêm không bảo vệ gì.

*Khi nào CAS-BP ra khỏi bài 1 (chốt 2026-12-22).* Chỉ vì một trong bốn lý do, không lý do nào dùng
huyết áp hay kết quả. Nhiều lý do cùng đúng thì ghi lý do có trước; cùng ngày thì theo thứ tự này:

- `access_denied`: Ban truy cập từ chối đơn hay rút quyền đã cấp, bằng văn bản;
- `label_unit`: đã xác định nhãn cuff chỉ có một cặp cho cả người hay một cặp mỗi ngày (mục 3.3);
- `side_by_side_refused`: Ban truy cập không chấp thuận việc báo hai kết quả cạnh nhau (mục 8);
- `gate_c_deadline_missed`: đã nhận dữ liệu tới hết ngày cắt mà tới hết **ngày chót 14/03/2027** chưa
  qua Cổng C, kể cả vì chưa xác định được đơn vị gắn nhãn hay Ban truy cập chưa trả lời về việc báo
  cạnh nhau. Ngày chót là hết Tuần 25, khoảng ba tuần sau ngày cắt: kế hoạch bài 1 cần 2–3 tuần để
  kiểm kê, làm phụ lục, chỉnh và chạy thử, và vẫn giữ hạn nộp 09/04/2027.

Không đạt tiêu chí kỹ thuật (mục 5) không phải lý do để ra: CAS-BP vẫn qua Cổng C và báo mô tả. Văn
bản ghi ngày, mã lý do và căn cứ (loại và ngày của tài liệu, không chép nội dung thư hay giá trị dữ
liệu), để ngoài Git, đăng OSF trước khi mở nhãn Aurora-BP. Đã ra thì CAS-BP không quay lại bài 1
(mục 12).

*Cách kiểm (chốt 2026-12-20; thêm trạng thái thứ ba 2026-12-22).* Bản kê Cổng C của Aurora-BP lập cuối
tháng 1, nên không chứng nhận được trạng thái CAS-BP ở tháng 2. Trước pha đếm đầu tiên của bất kỳ bộ
nào, lập một **bản ghi cho phép mở nhãn** (JSON UTF-8, LF, ngoài Git, cùng chỗ với dữ liệu), lược đồ
`paper1-release-v1`: `schema_version`, `created_date` (ngày lập, giờ Việt Nam),
`aurora_gate_c_manifest_sha256` và `cas_bp_state`, một trong ba giá trị ứng với ba điều ở trên:

- `gate_c_passed`: CAS-BP đã nhận dữ liệu tới hết ngày cắt và đã qua Cổng C của nó tới hết ngày chót;
  thêm `cas_bp_gate_c_manifest_sha256` (đã đăng OSF). Bản ghi này không có điều kiện về ngày lập;
- `not_received_by_cutoff`: chưa nhận dữ liệu CAS-BP tới hết ngày 20/02/2027 (giờ Việt Nam; nhận
  trong ngày 20/02 là đã nhận). Chỉ hợp lệ từ 21/02/2027;
- `excluded`: CAS-BP đã ra khỏi bài 1; thêm `cas_bp_exclusion_reason` (một trong bốn mã trên) và
  `cas_bp_exclusion_record_sha256` (SHA-256 của văn bản, trên đúng các byte, đã đăng OSF). Mã
  `gate_c_deadline_missed` chỉ hợp lệ từ 15/03/2027.

SHA-256 của bản ghi này (trên đúng các byte) đăng OSF trước pha đếm đó; khi bản kê Cổng C phải lập
lại theo mục 12, bản ghi cũng lập và đăng lại. Bộ đọc từ chối cả hai giai đoạn mở nhãn của Aurora-BP
(pha đếm và pha phân tích) khi thiếu bản ghi, SHA-256 không khớp giá trị nhập lúc chạy (ghi vào nhật
ký), `aurora_gate_c_manifest_sha256` không khớp bản kê Cổng C đang dùng, `cas_bp_state` hay mã lý do
khác các giá trị trên, thiếu trường đi kèm, hay ngày hệ thống (giờ Việt Nam) trước ngày hợp lệ của
trạng thái. Bộ đọc CAS-BP dùng cùng bản ghi đó và chỉ mở nhãn khi `cas_bp_state` là `gate_c_passed`
và `cas_bp_gate_c_manifest_sha256` khớp bản kê Cổng C của CAS-BP đang dùng (chốt 2026-12-22). Ngày
hệ thống và hash chỉ chặn nhầm lẫn; bằng chứng về thứ tự là bản đăng OSF có dấu thời gian. Kế hoạch
bài 1 mục 5.1 có chỗ nào khác quy tắc này thì theo SAP.

**Trước commit khóa chỉ được dùng (sửa 2026-12-10):**

- tài liệu của hai bộ; tên cột, số dòng, tên file; với mọi người: cột định danh, `phase`,
  `measurement`, `date_time`, `optical_quality`, `waveforms_generated`, `waveform_file_path`
  (Aurora-BP) và các cột tương ứng của CAS-BP, để đếm và xếp hàng theo mục 3;
- **chặn theo mã người:** dạng sóng ECG, PPG và gia tốc, mọi đại lượng tính từ chúng (PAT, nhịp
  tim, đặc trưng, tỷ lệ nhịp dùng được) và `duration` chỉ được đọc cho người thuộc nhóm phát triển
  (mục 3.1). Bộ đọc nhận danh sách nhóm phát triển và từ chối mã khác khi chưa có bản kê Cổng B
  (dưới đây). Danh sách chỉ nhận từ file có SHA-256 khớp giá trị đăng ký (mục 3.1; phần chỉnh và
  phần giữ lại ở mục 5), không nhận danh sách truyền thẳng; giai đoạn của bộ đọc đặt một lần lúc tạo
  và không đổi được sau đó (sửa 2026-12-20). Từ Cổng B trở đi (chạy thử, pha đếm, pha phân tích) bộ
  đọc chỉ nhận danh sách của **cả** nhóm phát triển: với danh sách một phần, những người còn lại của
  nhóm sẽ bị tính là người được chấm (chốt 2026-12-23). Quy trình chỉnh (mục 5) chạy sau khi đã kiểm
  bản kê Cổng B nhưng vẫn dùng giai đoạn trước Cổng B của bộ đọc, với danh sách của phần đang làm
  (phần chỉnh hay phần giữ lại): phần kia của nhóm và mọi người được chấm đều bị từ chối (chốt
  2026-12-23). Với người khác chỉ chạy kiểm toàn vẹn tự động
  (mở được file, số mẫu, tần số, tên cột) và chỉ in số đếm đạt / không đạt; nhật ký và thông báo lỗi
  không chứa giá trị tín hiệu;
- **từ bản kê Cổng B tới bản kê Cổng C (thêm 2026-12-10):** người ngoài nhóm phát triển chỉ được đọc
  trong tiến trình chạy thử tự động của Cổng C. Tiến trình đó chỉ xuất số đếm theo trạng thái (người,
  hàng, cờ, loại lỗi) và thời gian chạy; không xuất, lưu hay hiển thị dạng sóng, PAT, đặc trưng hay
  lỗi kèm giá trị của từng người. Lỗi code sửa bằng nhóm phát triển hay dữ liệu tổng hợp, không mở tín
  hiệu của người được chấm. Đầu ra theo từng người chỉ có sau bản kê Cổng C (code đã khóa). Test của
  bộ đọc dùng mã ngoài nhóm phát triển ở cả ba giai đoạn;
- `duration` chỉ là của lần cuff trước, để kiểm cửa sổ cố định không chồng lên lần cuff đó, sau khi
  xác minh từ tài liệu nghĩa của cột và mốc giờ của nó. Không làm đầu vào, tiêu chí loại, biến phân
  tầng hay căn chỉnh cửa sổ của từng hàng: thời lượng một lần đo cuff có thể đi theo huyết áp (bơm
  quá SBP rồi xả qua dải đo);
- gia tốc (chốt 2026-12-08) chỉ để xét cửa sổ và chuyển động; không làm điều kiện của hàng trừ khi
  ghi vào SAP trước khi khóa.

**Đã xem trước khóa (ghi 2026-12-10):** ở lần kiểm kê 2026-12-08, `duration` và `pressure_quality`
của mọi người được nạp cùng danh sách cột cho phép và không dùng cho quyết định nào; từ 2026-12-10
`pressure_quality` không còn được đọc, `duration` chỉ đọc như trên. Số đếm theo `optical_quality` của
mọi người đã được xem trước khi chốt vị trí tay (mục 3.2) và ngưỡng 200 người của Cổng A. Ngưỡng đó
là quyết định khả thi đặt sau khi thấy số đếm, không phải tính cỡ mẫu, và được ghi như vậy trong
đăng ký OSF.

**Không được đọc giá trị** của các cột
huyết áp (Aurora-BP: `sbp`, `dbp` và cột của từng quan sát viên; CAS-BP: mọi cột cuff), của cột
`pressure` trong file sóng Aurora-BP (chốt 2026-12-08: sóng áp lực tonometry ở cổ tay, bám theo
huyết áp), của `features.tsv` (chỉ đọc tên cột) và của `participants.tsv` (chỉ đếm số dòng). Các cột
mô tả người trong `participants.tsv` chỉ đọc ở pha phân tích, để lập bảng mô tả của mục 11; pha đếm
không đọc (chốt 2026-12-24).

**Yêu cầu với code (chốt 2026-12-10):**

- Bộ đọc mặc định ở chế độ che nhãn: chỉ tách ra các cột có trong danh sách cho phép; ô của cột
  huyết áp không được tách ra, đổi thành số, giữ lại hay xuất ra. Dòng văn bản thô của file chỉ tồn
  tại trong lúc tách cột (ghi rõ 2026-12-23). Danh sách cho phép áp ngay lúc phân tích cú pháp và cả
  trong thông báo lỗi, nhật ký (chốt 2026-12-08); test dùng giá trị cấm tổng hợp, kể cả dòng hỏng và
  nội dung của ngoại lệ.
- Quy tắc lần cuff hợp lệ (mục 3.1) chỉ chạy trong lần mở nhãn, sau lần chạy thử của Cổng C. Số
  người đếm trước đó là cận trên của bước lọc này khi mỗi người chỉ có một ứng viên mốc (mục 7; sửa
  2026-12-23). Lần mở nhãn có hai pha (sửa 2026-12-10). Pha
  đếm áp quy tắc này và chỉ xuất số người và số hàng chấm theo người (chia theo ngày; với CAS-BP
  kèm cấu trúc cuff dùng chung giữa các hàng còn chấm được, sửa 2026-12-17), không xuất nhãn, đặc trưng
  hay kết quả nào, để chạy kiểm sai lầm loại I ở n thật (mục 7). Pha phân tích chỉ chạy sau khi
  mức quyết định đã ghi vào file và SHA-256 của file đã đăng OSF.
- **Pha đếm (chốt 2026-12-20)** chạy trọn đường xử lý đã khóa ngay trong tiến trình: chọn hàng của
  tập chấm, mốc, người đạt chuẩn (mục 3), lần cuff hợp lệ, tín hiệu và đặc trưng (mục 5), trên mọi
  người ngoài nhóm phát triển, chỉ cho tập chấm chính của RQ-A. "Hàng chấm dùng được" cần cả cuff
  hợp lệ lẫn tín hiệu dùng được (mục 3.1), nên không đếm được chỉ từ cột cuff. Phần chọn hàng, mốc và
  người đạt chuẩn là một module dùng chung cho pha đếm và pha phân tích; bộ đọc chỉ cho đọc dạng sóng
  ở giai đoạn này qua đúng lối vào đó. Đầu ra chỉ có file đếm và nhật ký mở nhãn; không xuất số lần
  cuff không hợp lệ hay ngoài khoảng, tóm tắt cuff, bảng lý do mất hay đầu ra trung gian nào (các số
  đó chỉ có ở pha phân tích). Pha phân tích tính lại tập hàng chấm dùng được theo người; khác file
  đếm thì dừng và ghi bảng sai lệch.
- **Thứ tự việc trong pha phân tích (chốt 2026-12-24):** ghi nhật ký; đọc nhãn; đếm lại rồi so với
  file đếm theo từng người (fold ngoài, số hàng chấm); khớp thì mới học mô hình. Khác thì ghi một file
  chỉ có tổng số người và số hàng, thêm một dòng nhật ký, rồi dừng. Chạy xong thì ghi SHA-256 của báo
  cáo vào nhật ký trước khi vẽ bảng và hình. Bảng và hình vẽ lại được từ báo cáo mà không mở nhãn lần
  nữa.
- Chế độ mở nhãn chỉ chạy khi có **bản kê khóa**, một file riêng (sửa 2026-12-10: config không
  chứa được SHA-256 của chính nó). Bản kê Cổng B ghi commit khóa SAP và SHA-256 của file SAP và
  config phân tích tại commit đó; SHA-256 của bản kê này ghi trong đăng ký OSF. Bản kê Cổng C ghi
  SHA-256 của bản kê Cổng B và của phụ lục CAS-BP nếu có, danh sách bản sửa sau khóa áp dụng cho bộ
  đó (rỗng khi không có) và config có hiệu lực (mục 12; thêm 2026-12-22), commit khóa code và SHA-256
  của file khóa môi trường (phiên bản Python và thư viện); SHA-256 của nó đăng OSF trước khi mở nhãn.
  Lúc mở nhãn phải nhập cả SHA-256 của bản kê Cổng B đã đăng ký; khác giá trị ghi trong bản kê Cổng C
  thì từ chối (chốt 2026-12-23). Khi mở nhãn, code tính lại các SHA-256 trên file đang dùng và kiểm commit đang chạy, cây làm việc
  sạch, thư viện đang cài khớp file khóa môi trường; lệch thì từ chối. Commit khóa chỉ là tổ tiên
  của HEAD thì chưa đủ, vì nội dung có thể đã bị sửa sau đó. Test chặn mọi trường hợp khác.
- **Cách tính SHA-256 (chốt 2026-12-20).** File theo dõi trong Git (SAP, config, code, file khóa môi
  trường) tính sau khi đổi CRLF thành LF (`software/_provenance.text_file_sha256`), để bản checkout
  trên Windows và Linux cho cùng giá trị. File ngoài Git (bản kê Cổng B và Cổng C, bản ghi cho phép
  mở nhãn, file đếm, file mức quyết định, các danh sách mã người, dữ liệu) tính trên đúng các byte đã
  ghi, không chuẩn hóa. Bản kê Cổng B và Cổng C là JSON UTF-8, LF, lưu cùng dữ liệu, ngoài Git (bản kê
  Cổng C ghi commit khóa code nên không nằm trong commit đó). Bản kê Cổng C **bắt buộc** ghi thêm
  SHA-256 của file cấu hình tín hiệu (mục 5, quy trình chỉnh điều 4 và 5), kể cả khi không đạt tiêu
  chí kỹ thuật; file này tách khỏi config phân tích của Cổng B (sửa 2026-12-22). Bắt buộc cả
  `source_pool_sha256`, SHA-256 của tập nguồn dưới đây (chốt 2026-12-23).
- Một lần chạy chỉ nạp một bộ; test chặn nạp hai nguồn trong cùng một tiến trình.
- Lần chạy thử dùng nhãn tổng hợp sinh từ seed, không hoán vị nhãn thật (hoán vị cần đọc nhãn
  thật).
- Mỗi lần mở nhãn ghi nhật ký: commit, thời điểm, SHA-256 của đầu vào và config. Dòng nhật ký ghi ra
  đĩa trước khi đọc nhãn và file nhật ký chỉ nối thêm, nên lần chạy hỏng giữa chừng vẫn để lại dấu
  (chốt 2026-12-23).
- **Ba file của kiểm sai lầm loại I ở Cổng C (chốt 2026-12-23).** JSON UTF-8, xuống dòng LF, ngoài
  Git, lập ở cùng một commit với cây làm việc sạch; mỗi file ghi commit đó.
  - `paper1-dry-run-v1`: số đếm của lần chạy thử; số người có hàng chấm trong đó là n_C (mục 7). Lần
    chạy thử cũng chạy hết phần phân tích (mục 4, 6–11) trên nhãn tổng hợp, chỉ trong bộ nhớ: không ghi
    hay in số nào của nó, file chỉ thêm `analysis_error_type` là tên loại lỗi, hay `null` khi chạy hết.
    Khác `null` thì báo cáo Cổng C không nhận file: sửa code rồi chạy thử lại (chốt 2026-12-24).
  - `paper1-source-pool-v1`: tập nguồn (mục 7), lập một lần khi đã có cấu hình tín hiệu và dùng cho cả
    hai lần chạy kiểm. Mỗi người phát triển có cặp mốc–hàng chấm theo cấu trúc file là một phần tử:
    mã, số hàng dùng được từng ngày (0 khi tín hiệu không cho cặp nào) và sáu đầu vào của từng hàng
    (biến thời gian, bốn đặc trưng PPG, ΔPAT); CAS-BP thêm cặp hàng chia lần cuff. File có giá trị
    của từng người nên lưu cùng dữ liệu, không đăng; SHA-256 của nó ghi trong báo cáo Cổng C, trong
    bản kê Cổng C và trong `diagnostics` của file mức quyết định (khi khối này khác `null`).
  - `paper1-gate-c-size-v1`: kết quả kiểm ở n_C và ⌈0,6 n_C⌉ (cùng các trường như file mức quyết
    định), kiểm ở c = 0 và k = 0, bảng khả năng phát hiện và f_signal (mục 7). Chỉ có số tổng hợp nên
    đăng nguyên file lên OSF.

  Lần quyết định chỉ nhận tập nguồn có SHA-256 ghi trong bản kê Cổng C và lập ở đúng commit khóa
  code; pha phân tích so SHA-256 trong file mức quyết định với bản kê đó. Đổi code sau khi lập thì
  lập lại cả ba file. Lý do: đặc trưng của tập nguồn phụ thuộc code xử lý tín hiệu, nên file cũ có
  thể không còn là đặc trưng của code đã khóa.
- **Hai file của lần mở nhãn (chốt 2026-12-17).** Cả hai là JSON UTF-8, xuống dòng LF, khóa sắp
  xếp, một file mỗi bộ dữ liệu. SHA-256 tính trên đúng các byte của file đã ghi; không cần sinh lại
  file để khớp hash.
  - *File đếm* (pha đếm), lược đồ `paper1-unmask-counts-v1`: bộ dữ liệu, SHA-256 của bản kê Cổng C,
    commit đang chạy; theo từng giao thức (Aurora-BP hai giao thức, CAS-BP một khối), **mọi** mã
    người ngoài nhóm phát triển, kể cả người không còn hàng nào, mỗi người gồm mã, fold ngoài và số
    hàng chấm dùng được ở từng ngày sau (Aurora-BP: lần quay lại; CAS-BP: đúng ba vị trí D+7,
    D+14, D+21 theo thứ tự, kể cả số 0). Hàng chấm dùng được là hàng của người đạt chuẩn (mục 3.1)
    qua mọi quy tắc của tập chấm; người không đạt chuẩn có mọi số đếm bằng 0. CAS-BP thêm, theo
    từng người, cặp hàng nào chia một lần cuff, chỉ giữa các hàng còn chấm được trong cùng ngày, đánh
    chỉ số nội bộ (vị trí ngày, thứ tự hàng còn chấm được trong ngày từ 1), không dùng số lượt gốc.
    Không có cờ riêng cho mốc,
    không có giá trị huyết áp, đặc trưng, PAT, thời gian hay bảng lý do mất (bảng lý do mất chỉ
    xuất ở pha phân tích). Chỉ cho tập chấm chính của RQ-A. File có mã người nên là dữ liệu mức bản
    ghi: lưu cùng dữ liệu, ngoài Git và ngoài OSF; OSF nhận SHA-256.
  - *File mức quyết định*, lược đồ `paper1-decision-level-v1`: bộ dữ liệu; SHA-256 của file đếm và
    của bản kê Cổng C; commit; ba bộ seed; với từng ρ, từng đầu ra và từng kịch bản (1: θ; 2: θ⁰):
    điểm biên (c hay k), θ̂ hay θ̂⁰ và sai số chuẩn Monte Carlo, trạng thái kẹp biên và toàn bộ
    bảng lưới đã chạy; số lượt đã chạy và số lượt bác bỏ x của từng thành phần ở a = α / 2 và
    a = α, cận trên Clopper–Pearson một phía; tiêu chí (a) theo đầu ra và tổng hai cận của tiêu chí
    (b); khi tìm α′, ước lượng điểm theo lưới α′ và kết quả xác nhận (mục 7). Kết quả: `status` là
    `nominal`, `alpha_prime` hay `descriptive_only`, mức một phía (0,025, α′ hay rỗng) và hai mức
    Holm. Aurora-BP chỉ tính cho giao thức dao động kế (mục 3.2). File không có dữ liệu mức bản ghi
    nên đăng nguyên file lên OSF trước pha phân tích. File nằm cùng dữ liệu, ngoài cây code đã
    khóa: commit nó sẽ đổi HEAD và làm trượt phép kiểm commit ở trên.
  - *Tên khóa của file đếm (chốt 2026-12-20).* `schema_version` (`"paper1-unmask-counts-v1"`),
    `dataset` (`"aurora_bp"` hay `"cas_bp"`), `gate_c_manifest_sha256`, `git_commit`, `protocols`.
    Aurora-BP **một file cho cả hai giao thức**: `protocols` có hai khóa `"auscultatory"`,
    `"oscillometric"`; kiểm sai lầm loại I chỉ đọc khối `"oscillometric"`. CAS-BP một khóa
    `"cas_bp"`. Mỗi khối là danh sách sắp theo `pid` (điểm mã Unicode), đủ mọi mã ngoài nhóm phát
    triển của giao thức; mỗi phần tử có `pid`, `outer_fold` (số nguyên 0–4 theo `outer_folds` của mục
    6, bắt buộc), `scored_rows_by_day` (danh sách số nguyên ≥ 0: Aurora-BP độ dài 1; CAS-BP độ dài 3
    theo D+7, D+14, D+21). CAS-BP thêm `shared_cuff_pairs`: danh sách `[d, i, j]`, d là chỉ số ngày
    trong `scored_rows_by_day` (0, 1, 2), 1 ≤ i < j ≤ số hàng chấm của ngày đó, i, j là thứ tự của hàng
    còn chấm được trong ngày theo thời gian của lượt (mục 3.3); không trùng, sắp tăng, rỗng khi không
    có cặp nào; j luôn bằng i + 1, vì nhãn là trung bình cuff trước và cuff sau của lượt nên hai hàng
    chỉ có thể chung lần cuff nằm giữa chúng (ghi rõ 2026-12-23). Ở mức file có `shared_cuff_assumed`
    (`true` khi cấu trúc dùng chung là giả định theo mục 3.3, không thì `false`; thêm 2026-12-22).
    Code ghi file kiểm trước khi ghi: fold khớp `outer_folds`, mọi chỉ số trong khoảng, cặp tạo lại
    đúng cấu trúc cuff dùng chung của các hàng còn chấm được. Lúc đọc file để mô phỏng hay phân tích,
    code kiểm lại fold, chỉ số và dạng của các cặp (chốt 2026-12-23).
  - *Tên khóa của file mức quyết định (chốt 2026-12-20).* Mức và ngưỡng ghi dạng chuỗi thập phân như
    trong SAP (ví dụ `"0.025"`, `"0.01125"`) để so khớp lưới không qua số thực; `size_runs` và
    `false_claims` không lưu tỷ lệ, chỉ lưu số lượt để tính lại.
    - định danh: `schema_version` (`"paper1-decision-level-v1"`), `dataset`, `protocol`
      (`"oscillometric"` hay `"cas_bp"`), `counts_file_sha256`, `gate_c_manifest_sha256`,
      `git_commit`, `seeds` (`boundary` 20261214, `check` 20261215, `confirm` 20261216);
    - cỡ mẫu: `n_subjects` (số mã trong khối của file đếm; mọi mã vào cấu trúc mô phỏng, kể cả mã có
      mọi số đếm bằng 0, mục 7), `n_with_rows` (số mã có ít nhất một hàng chấm), `n_rows`,
      `n_source_subjects` (số người nguồn khác nhau; không vượt số người của nhóm phát triển, bằng 0
      khi tập nguồn rỗng, `null` khi không đạt tiêu chí kỹ thuật; ghi rõ 2026-12-23);
    - `boundaries`: một phần tử cho mỗi (ρ, đầu ra, kịch bản) gồm `rho`, `outcome` (`"sbp"`,
      `"dbp"`), `scenario` (1, 2), `parameter` (`"c"`, `"k"`), `c`, `k` (giá trị dùng ở biên, cả
      hai), `estimate`, `mc_se`, `mc_lower95`, `mc_upper95` (mỗi cận là cận một phía 95 %, mục 7),
      `bracketed` (`false` khi không có điểm U của mục 7), `bracket_lower_value` (điểm L của mục 7, có
      cận dưới > 0; `null` khi không có điểm như vậy và lưới tinh bắt đầu từ 0; sửa 2026-12-22), `grid`
      (mọi điểm đã chạy: `stage` `"coarse"`, `"fine"` hay `"extension"`, `value`,
      `n_runs`, `estimate`, `mc_se`, `mc_lower95`, `mc_upper95`), `sign_changes` (số lần đổi dấu
      của mục 7; thêm 2026-12-23) và `leave_largest_source_out` (`value`, `estimate`, `mc_se`). Không
      kẹp được biên thì `c`, `k` và các ước lượng ở biên là `null` và `bracketed` = `false`. Đã tìm
      biên thì luôn đủ 8 phần tử, theo thứ tự ρ, đầu ra, kịch bản; kịch bản 2 không chạy vì kịch bản
      1 chưa kẹp được biên thì có `grid` rỗng và `sign_changes` = `null`. `leave_largest_source_out`
      là `null` khi tập nguồn chỉ có một người hay khi có biên chưa kẹp được (ghi rõ 2026-12-23);
    - `size_runs`: một phần tử cho mỗi (bộ seed `"check"` hay `"confirm"`, ρ, đầu ra, kịch bản, a) gồm
      `seed_set`, `rho`, `outcome`, `scenario`, `a`, `n_runs` (2 000), `n_reject`, `cp_upper` (cận
      trên một phía 95 % Clopper–Pearson). a chạy qua 12 giá trị khác nhau của {2,5 %; 1,25 %} và
      {α′; α′ / 2} với mọi α′ của lưới; một lần chạy đủ có 2 × 2 × 2 × 2 × 12 = 192 phần tử, kể cả khi
      mức danh nghĩa đạt (mục 7);
    - `criteria`: một phần tử cho mỗi (bộ seed, mức α xét, ρ) gồm `s_upper` (`sbp`, `dbp`: cận trên
      của s_j(α), s_j lấy lớn hơn của hai kịch bản, mục 7), `a_pass`, `half_upper` (`sbp`, `dbp`: cận
      trên của s_j(α / 2)), `b_sum_upper`, `b_pass`, `pass`;
    - `alpha_prime_search`: `null` khi mức danh nghĩa đạt trên bộ seed kiểm; không thì `candidates`
      (mỗi α′ của lưới và mỗi ρ: `s_point` theo đầu ra, `s_half_sum`, `pass`), `selected` (α′ lớn nhất
      đạt ở mọi ρ trên bộ seed kiểm, hay `null`) và `confirmation` (tiêu chí (a), (b) với α′ đó trên bộ
      seed xác nhận). Xác nhận chạy **một lần** cho α′ đã chọn; trượt thì `descriptive_only`, không
      thử α′ nhỏ hơn trên bộ seed xác nhận;
    - `diagnostics`: SD của tổng bốn đặc trưng và R² của ΔPAT theo bốn đặc trưng cùng biến thời gian
      (bộ sinh, mục 7); tỷ lệ tuyên bố sai của cả quy trình ở hai kịch bản theo bộ seed và ρ; thời
      gian chạy. Kiểm ở c = 0, k = 0 và khả năng phát hiện chỉ chạy ở Cổng C, không chạy lại ở n thật.
      Tên khóa (chốt 2026-12-23): `sd_sum_ppg_features`, `r2_pat_on_ppg_and_time` (`null` khi ΔPAT
      không đổi), `n_estimable_subjects` (số người mô phỏng có dự đoán theo fold và N_train của mục 6),
      `source_pool_sha256`, `false_claims` và `elapsed_seconds`. `false_claims` có một phần tử cho mỗi
      (bộ seed, ρ, kịch bản, mức α của danh nghĩa và lưới α′) gồm `seed_set`, `rho`, `scenario`,
      `alpha`, `n_runs`, `n_false`; `null` khi dừng vì chưa kẹp được biên. Ba lý do dừng trước đó
      thì cả `diagnostics` là `null`;
    - kết quả: `status` (`"nominal"`, `"alpha_prime"`, `"descriptive_only"`), `reason_code` (`null`
      khi `nominal`; `"nominal_failed"` khi `alpha_prime`; khi `descriptive_only` một trong
      `"technical_acceptance_failed"` (xét trước mọi lý do khác), `"empty_source_pool"`,
      `"no_estimable_subjects"` (mục 7; thêm 2026-12-22), `"boundary_not_bracketed"`,
      `"no_alpha_prime_candidate"`, `"alpha_prime_confirmation_failed"`), `alpha_one_sided`
      (`"0.025"`, α′ hay `null`), `holm_levels` (`[α / 2, α]` hay `null`). Phần không chạy được vì lý
      do trong `reason_code` để `null`. Bốn lý do dừng xét theo thứ tự đã liệt kê: không đạt tiêu
      chí kỹ thuật, tập nguồn rỗng, không ai ước lượng được, chưa kẹp được biên; ghi lý do đầu tiên
      đúng (ghi rõ 2026-12-23).
  - Trước khi chạy pha phân tích, một người đối chiếu SHA-256 sẽ nhập với bản đã đăng OSF và ghi
    kết quả đối chiếu vào nhật ký: ai đối chiếu, ngày nào (không trước ngày lập bản ghi cho phép mở
    nhãn), giá trị đọc trên OSF (ghi rõ 2026-12-23). Pha phân tích tính lại SHA-256 của file mức quyết định và so với
    giá trị nhập lúc chạy (ghi giá trị đó vào nhật ký); kiểm bộ dữ liệu, SHA-256 của file đếm
    và của bản kê Cổng C ghi trong file khớp các file đang dùng (cả hai bắt buộc), và mức khớp
    `status`. Thêm (sửa 2026-12-20): `git_commit` khớp commit khóa code của bản kê Cổng C;
    `size_runs` đủ 192 phần tử, trừ khi `reason_code` là lý do dừng trước bước kiểm cỡ
    (`technical_acceptance_failed`, `empty_source_pool`, `no_estimable_subjects`,
    `boundary_not_bracketed`); `reason_code` là `technical_acceptance_failed` khi và chỉ khi
    `technical_acceptance` của file cấu hình tín hiệu khác `"passed"` (thêm 2026-12-22); tính lại
    `cp_upper`, `criteria`, `alpha_prime_search`, `status` và mức từ `n_reject`, `n_runs` theo quy
    tắc của mục 7, α′ phải thuộc lưới. Thêm (chốt 2026-12-23): tìm lại từng biên theo các bước của mục
    7 trên bảng lưới đã ghi và so mọi số; tính lại số người ước lượng được từ file đếm, nên khi
    không dừng vì hai lý do xét trước, `reason_code` là `no_estimable_subjects` khi và chỉ khi số đó
    bằng 0; số lượt tuyên bố sai không vượt số lượt chạy và tổng số lượt bác bỏ của SBP và DBP ở
    α / 2, không giảm khi α tăng. Hash chỉ xác nhận đúng file, không xác nhận phép
    tính trong file. Lệch bất kỳ điểm nào thì dừng toàn bộ, không chạy cả phần mô tả. File hợp lệ có `status`
    = `descriptive_only` thì chỉ báo mô tả theo mục 8, không chạy phép kiểm.

## 3. Dữ liệu và tập phân tích

### 3.1. Quy tắc chung

- **Lần cuff hợp lệ (chốt 2026-12-10):** có cả SBP lẫn DBP, không mang mã lỗi hay cờ
  đo hỏng mà tài liệu của bộ dữ liệu mô tả, và SBP > DBP (giá trị không thể là huyết áp thật).
  Không thêm điều kiện nào khác, kể cả DBP > 0 (chốt 2026-12-20). Tài liệu công khai của Aurora-BP
  đã đọc ([ghi chép Aurora-BP](../literature/aurora_bp_access_and_variables.md)) không mô tả mã lỗi
  nào cho `sbp`, `dbp`, nên với Aurora-BP quy tắc chỉ còn: có cả hai giá trị, là số hữu hạn, và
  SBP > DBP. Giá trị như DBP = 0 có thể là mã lỗi không có trong tài liệu; nó rơi vào độ nhạy
  60–260 / 30–160 dưới đây, và không kiểm điều đó bằng nhãn trước khi mở nhãn. Không loại theo
  khoảng giá trị, vì loại theo nhãn có thể bỏ biến thiên thật và đổi BP₀. Báo số lần cuff
  ngoài 60–260 mmHg (SBP) hoặc 30–160 mmHg (DBP); có lần nào như vậy thì chạy thêm một độ nhạy bỏ
  chúng, báo cả số người đổi mốc.
- **Hàng chấm có tín hiệu dùng được:** tính được ΔPAT và cả bốn đặc trưng PPG trong cửa sổ của hàng
  (mục 5).
- **Mốc có tín hiệu dùng được:** tính được PAT tuyệt đối và cả bốn đặc trưng PPG tuyệt đối trong
  cửa sổ của mốc. Xét các ứng viên mốc theo thứ tự định trước, không nhìn hàng nào sau đó.
- **Nhóm phát triển (chốt 2026-12-02; cách rút 2026-12-08, chốt 2026-12-10):** khoảng 5 % người mỗi
  bộ, chỉ dùng tín hiệu để chỉnh xử lý tín hiệu và không vào bất kỳ mô hình hay endpoint nào. Cách
  rút: sắp mã người tăng dần theo thứ tự chuỗi, hoán vị bằng
  `numpy.random.Generator(PCG64(seed_dev))`, lấy ⌈0,05 × N⌉ người đầu; Aurora-BP rút riêng trong
  từng giao thức. Danh sách mã người lưu cùng dữ liệu, ngoài Git và ngoài OSF (là dữ liệu mức bản
  ghi); Git và OSF chỉ ghi thuật toán, seed và SHA-256 của danh sách. Danh sách được tạo trước khi
  xem tín hiệu của bất kỳ ai.
  - **Aurora-BP, đã rút 2026-12-08** (chưa ai mở file sóng): N là số `pid` khác nhau trong
    `measurements_<giao thức>.tsv`; file danh sách một mã mỗi dòng, xuống dòng LF, có dòng trống
    cuối. Nghe tim: N = 673, 34 người, SHA-256
    `189136dc0c04a6adc248ebf4bdc0ca323166b155b573d9c64db490589b02e6f8`. Dao động kế: N = 548,
    28 người, SHA-256 `f46651ae90b2d9b69a042b3b51d4fa2bec4222bebe2dff144efff475393357c1`.
- **Người đạt chuẩn:** không thuộc nhóm phát triển; có mốc với cuff hợp lệ và tín hiệu dùng được; có
  ít nhất một hàng chấm hợp lệ ở ngày sau. θ (mục 4) vì vậy là hiệu ứng trên những người và ngày còn
  chấm được.

### 3.2. Aurora-BP

- **Đơn vị:** người (`pid`, tiền tố `a` hay `o` cho hai giao thức), lần khám (`phase`: `initial`,
  `return`), phép đo (`measurement`). Bộ công bố có 1 221 mã (673 nghe tim, 548 dao động kế). Bài
  gốc tuyển 1 315 người và phân tích 1 125 người hoàn thành giao thức với đủ dữ liệu dùng được; bài
  báo không cho biết 96 mã còn lại tương ứng với ai, nên bài 1 báo 1 221 là số mã công bố.
- **Hàng được xét (chốt 2026-12-08):** `phase` ∈ {`initial`, `return`}, tư thế ngồi, có file sóng
  (`waveform_file_path` khác rỗng và `waveforms_generated` = 1), `date_time` đọc được. Nhãn tư thế
  ngồi:
  - nghe tim: lần đầu `Seated calibration 1–3`, `Static seated challenge 1–3`; lần quay lại
    `Temporal seated challenge 1–3`. Các nhãn có chữ "start" là nằm ngửa, không dùng. Điều này là
    suy luận từ thứ tự thời gian và mô tả giao thức (10 phút nằm nghỉ, sáu phép đo cách nhau 2 phút,
    nghỉ 5 phút ở tư thế mới, rồi sáu phép đo ngồi), tài liệu không ghi thẳng;
  - dao động kế: `Sitting arm lap` (hai tay đặt trên đùi), `Sitting arm up` (tay mang thiết bị giữ
    ngang tim, tay đo cuff đặt trên đùi), `Sitting arm down` (hai tay buông xuôi). Vòng bít ở tay đối
    diện thiết bị quang học và thiết bị tonometry.
  - Loại: phép đo sau vận động, pha `ambulatory`, nhãn `Signal check` (tài liệu không mô tả tư thế)
    và các phép đo nằm, đứng.

  PAT tự tính từ dạng sóng.
- **Thứ tự thời gian (chốt 2026-12-10):** chỉ loại phần mà thứ tự lệch làm mất khả năng
  xác định: (1) nghe tim: phép đo nhãn ngồi có `date_time` không sau mọi phép đo nằm ngửa (nhãn có
  "start") của cùng lần khám thì không xác định được tư thế, không dùng; (2) hàng ở lần quay lại có
  `date_time` không sau mốc thì không xác định được chiều thời gian, không dùng; (3) mốc vẫn theo thứ
  tự nhãn đã chốt (dưới đây). Giao thức dao động kế có nhãn tư thế cho từng phép đo nên chỉ áp (2).
  Báo số người và số hàng của từng loại.
- **Lần cuff đo lại do lỗi (chốt 2026-12-10):** tài liệu ghi căn thời gian không bảo
  đảm khi phép đo phải lặp do lỗi ([ghi chép Aurora-BP](../literature/aurora_bp_access_and_variables.md)),
  và cột công bố không có mã lần đo lại. Trước Cổng B xác định, từ tài liệu và cấu trúc file (không
  dùng huyết áp hay `duration`), dấu hiệu nhận ra một lần đo lại, ví dụ hai hàng cùng nhãn
  `measurement` trong một lần khám. Hàng có dấu hiệu đó không dùng làm mốc hay hàng chấm; báo số hàng
  và số người. Nếu không có dấu hiệu nào nhận ra được, đó là giới hạn của cả bộ: không loại hàng nào
  vì lý do này, ghi giới hạn trong bài, và ghi quyết định khả thi đó vào SAP trước Cổng B.
  *Cách kiểm (chốt 2026-12-17):* đếm các nhóm hàng trùng (`pid`, `phase`, `measurement`) trên mọi
  hàng của `measurements_<giao thức>.tsv`, **trước** mọi bước lọc theo file sóng hay `date_time`, để
  không mất dấu lần đo lỗi; chỉ đọc cột cho phép (mục 2). Có nhóm trùng thì mọi hàng trong nhóm không
  dùng làm mốc hay hàng chấm. Không có nhóm trùng chỉ nói dấu hiệu này không phát hiện được lần đo
  lại nào, không chứng minh bộ không có lần đo lại; điều đó ghi là giới hạn trong bài.
  *Kết quả (2026-12-17):* dao động kế 27 633 hàng, 548 mã; nghe tim 11 597 hàng, 673 mã; **không có
  nhóm trùng nào**, không hàng nào thiếu `pid`, `phase` hay `measurement`. Quyết định khả thi: bộ công
  bố không có dấu hiệu nhận ra lần đo lại; không loại hàng nào vì lý do này; nêu là giới hạn trong
  bài.
- **Nhãn (chốt 2026-12-10):** cột `sbp`, `dbp` như bộ dữ liệu công bố. Không tính lại
  từ cột của hai quan sát viên, vì kiểm quan hệ giữa các cột đó cần xem giá trị huyết áp.
- **Tham chiếu (chốt 2026-12-02; chốt không gộp 2026-12-08):** bản 2026-12-02 gộp hai giao thức
  khi điều kiện đo tương ứng nhau. Điều kiện gộp của bản khung là cả hai giao thức có phép đo ngồi
  ở cả hai lần khám **và** vị trí tay khi ngồi xác định được theo cùng một cách ở cả hai. Điều kiện
  này không đạt: ở giao thức nghe tim vị trí tay chỉ biết qua mô tả giao thức (hai tay trên bàn ngang
  tim, cho mọi phép đo ngồi), ở giao thức dao động kế thì qua nhãn từng phép đo, và vị trí chính là
  tay trên đùi. Vì vậy theo nhánh không gộp đã định trước:
  - mỗi giao thức học và chấm riêng, cùng code và cùng quy tắc;
  - **phép kiểm xác nhận của Aurora-BP (mục 8) chỉ dùng giao thức dao động kế**: cuff tự động gần
    cách hiệu chuẩn khi dùng thật, và lần quay lại chỉ có tư thế ngồi;
  - giao thức nghe tim là **ước lượng mô tả định trước**: báo θ, θ⁰, θˢ, CI và cách đọc theo δ,
    không tuyên bố;
  - bảng và hình luôn đặt hai giao thức cạnh nhau cho cả SBP và DBP, kèm số người, dù kết quả theo
    chiều nào. Hai giao thức lệch nhau thì báo sự lệch và độ bất định, giới hạn kết luận ở giao thức
    dao động kế, không quy chênh lệch cho loại cuff.
- **Mốc (chốt 2026-12-02, sửa 2026-12-08):** mỗi người một mốc duy nhất, chọn chỉ bằng thông tin
  của lần khám đầu. Ứng viên mốc chỉ gồm các phép đo cùng tư thế và cùng vị trí tay mang thiết bị
  với tập chấm, xét theo thứ tự:
  - dao động kế: chỉ `Sitting arm lap`. Mỗi vị trí có một phép đo mỗi lần khám nên không có ứng viên
    thay thế;
  - nghe tim: `Seated calibration 1` → `2` → `3` → `Static seated challenge 1` → `2` → `3`, lấy
    phép đo hợp lệ đầu tiên.

  Ở lần quay lại không có hàng chấm hợp lệ tương ứng thì người đó coi như mất theo dõi trong phân
  tích chính, không đổi mốc sang vị trí khác.

  *Lý do sửa:* bản khung cho lùi sang vị trí tay khác (tay trên đùi → tay buông → còn lại). Ở giao
  thức dao động kế, lùi như vậy làm đổi vị trí tay, và tập người thành một hỗn hợp được chọn theo
  chất lượng PPG.

  Giữ "tay trên đùi" làm vị trí chính vì:
  - hai tay cùng ở tư thế nghỉ, có chỗ đỡ, lặp lại được ở cả hai lần khám;
  - với "tay giơ", người tham gia phải tự giữ tay, có thể làm đổi huyết áp, PEP và gây chuyển động,
    và cửa sổ trước cuff có thể chứa lúc nâng tay.

  Số đếm theo cột chất lượng quang (mục 13) đã được xem trước khi chốt thứ tự này.
- **Tập chấm chính (chốt 2026-12-02, điền tên 2026-12-08):** các phép đo ngồi hợp lệ ở lần quay lại
  có **cùng vị trí tay với mốc**:
  - dao động kế: `Sitting arm lap` (một hàng mỗi người);
  - nghe tim: `Temporal seated challenge 1–3` (tối đa ba hàng; vị trí tay theo mô tả giao thức).

  Lý do: PAT đo ở cổ tay đổi theo độ cao của tay so với tim (áp thủy tĩnh), còn cuff đo ở bắp tay.
  Ghép hai vị trí tay khác nhau sẽ trộn hiệu ứng đó vào ΔPAT.
- **Độ nhạy theo vị trí tay (định trước 2026-12-08):** giao thức dao động kế với mốc
  `Sitting arm up` và hàng chấm `Sitting arm up` ở lần quay lại (mục 4.3).
- **Biến thời gian (chốt 2026-12-08):** `date_time` dùng được làm biến thời gian:
  - ngày đầu tiên của mọi người là 2018-01-01, tức ngày bị dịch theo từng người; tài liệu ghi ngày
    tương đối so với lần khám đầu được giữ nguyên;
  - khoảng cách giữa hai lần khám là 0,8–1,4 ngày.

  Biến thời gian là số ngày thực từ `date_time` của mốc tới `date_time` của hàng chấm. Hàng không có
  `date_time` (5 hàng ở giao thức dao động kế) không dùng làm mốc hay hàng chấm; báo số người bị ảnh
  hưởng. Không dùng giờ trong ngày, vì không xác minh được giờ địa phương.
- **Phân tích cùng ngày (chốt 2026-12-08):** chỉ làm ở giao thức nghe tim, trên các phép đo ngồi
  của lần khám đầu sau mốc. Giao thức dao động kế không có phép đo ngồi lặp lại cùng vị trí tay
  trong lần khám đầu nên không làm.

### 3.3. CAS-BP Dataset-1

- **Đơn vị:** người, ngày (D, D+7, D+14, D+21), lượt trong ngày (dự kiến ba lượt; điền trước Cổng
  B nếu khác).
- **Nhãn (chốt 2026-12-02):** nhãn một lượt là trung bình cuff trước và cuff sau lượt (mỗi lần cuff
  là trung bình hai người đọc). Lượt thiếu một trong hai lần cuff hợp lệ thì không có nhãn. Một lần
  cuff dùng chung cho hai lượt thì gắn cùng mã lần đo và ghi rõ nó được tính hai lần. Lần dùng chung
  nhận ra bằng mã lần cuff trong từng người và ngày, theo quy tắc thời gian và cách xử lý hai lần cuff
  trùng dấu thời gian (do làm tròn) chốt trước Cổng B; không bằng hai giá trị huyết áp trùng nhau (sửa
  2026-12-10). Lần cuff chỉ
  có một người đọc thì dùng số của người đó, báo số lần (chốt 2026-12-10).
- **Đơn vị gắn nhãn (chốt 2026-12-13):** tài liệu công khai cho bốn trường `SBPpre`, `DBPpre`,
  `SBPpost`, `DBPpost` trong `desc.csv`, nhưng chưa rõ mỗi lượt có cặp riêng hay chỉ một cặp cho cả
  người ([ghi chép CAS-BP](../literature/cas_bp_access_request.md) mục 7). Xác định bằng xác nhận bằng
  văn bản của Ban truy cập và bằng cấu trúc file (đường dẫn, tên cột, số dòng, mã lần đo nếu có);
  không so giá trị hay hash của file chứa huyết áp giữa các lượt, vì hash trùng cũng là thông tin về
  nhãn. Nhánh định trước:
  - mỗi lượt có cặp trước/sau riêng: giữ nguyên mục này;
  - một cặp cho cả người hay một cặp mỗi ngày: CAS-BP ra khỏi bài 1 bằng văn bản theo mục 2 (mã
    `label_unit`), kéo theo RQ-B và tuyên bố lặp lại (mục 8); thiết kế theo ngày cần SAP riêng. Lý do:
    nhãn theo người không cho ΔBP giữa các ngày (chép một cặp cho mọi lượt tạo ΔBP = 0 giả), còn nhãn
    theo ngày không cho ba nhãn cho ba lượt như mục này giả định;
  - chưa xác định được: CAS-BP chưa qua được Cổng C. Tới hết ngày chót ở mục 2 vẫn chưa xác định được
    thì CAS-BP ra khỏi bài 1, mã `gate_c_deadline_missed` (sửa 2026-12-22; bản trước không nói chờ tới
    khi nào).
- **Mốc (chốt 2026-12-02):** lượt 1 ngày D. Lượt 1 không hợp lệ (thiếu nhãn hay tín hiệu không dùng
  được) thì lấy lượt hợp lệ đầu tiên của ngày D; báo số người phải thay. Đề cương mục 4.2 ghi "lượt
  đầu của ngày D"; thay mốc là cách xử lý thiếu dữ liệu của cùng thiết kế một lần hiệu chuẩn, nêu rõ
  trong bài.
- **Tập chấm chính:** mọi lượt hợp lệ ở D+7, D+14, D+21.
- **Phân tích cùng ngày:** các lượt hợp lệ của ngày D **sau** mốc theo thời gian, bỏ lượt dùng chung
  lần cuff với mốc. Không nhận ra được lần cuff dùng chung với mốc thì không làm phân tích cùng ngày
  của CAS-BP (thêm 2026-12-13).
- **Không xác định được lần cuff dùng chung giữa các lượt chấm (chốt 2026-12-22):** khi tài liệu,
  cấu trúc file và trả lời của Ban truy cập không cho biết hai lượt kề nhau có chung một lần cuff
  không, phân tích chính giữ nguyên (mỗi lượt một nhãn) và bài nêu đây là giới hạn. File đếm và bộ
  sinh của kiểm sai lầm loại I (mục 2, 7) khi đó giả định cuff sau của một lượt là cuff trước của
  lượt kế tiếp, theo số lượt gốc trong ngày và trước khi lọc hàng; sau đó chỉ giữ cặp có cả hai hàng
  còn chấm được, và ghi `shared_cuff_assumed` = `true`. Lý do: giao thức đo cuff trước và sau mỗi
  lần ghi, các lượt liền nhau; danh sách cặp để rỗng sẽ ngầm coi sai số của các nhãn là độc lập.
- **ECG bấm ngón cái (thêm 2026-12-13):** ECG chỉ có khi người tham gia giữ ngón cái trên điện cực,
  nên tỷ lệ nhịp dùng được tính trên các R đã dò thấy bỏ sót đoạn mất tiếp xúc. Báo thêm tỷ lệ thời
  gian ECG đọc được của từng lượt và tỷ lệ người còn cặp mốc–ngày sau, riêng D+7, D+14, D+21.
- **Kênh (chốt 2026-12-02):** hồng ngoại cho ΔPAT chính và cho đặc trưng PPG; đỏ, vàng, xanh lam chỉ
  cho phân tích thăm dò ở mục 4.3.
- **Biến thời gian (chốt 2026-12-02; sửa 2026-12-13):** số ngày danh định (7, 14, 21), dạng số.
  Không thêm sin và cos của giờ trong ngày: tài liệu công khai chỉ có thời gian tương đối
  (`DIFFERENTIAL_TIME`), không có giờ tuyệt đối.
- Không dùng sóng áp lực động mạch quay (đề cương mục 4.4).

## 4. Estimand và endpoint

### 4.1. Ký hiệu và cách tính MAE

- e = dự đoán − tham chiếu của ΔBP ở một hàng, với ΔBP = BP − BP₀ và BP₀ là nhãn của mốc.
- **MAE_s (chốt 2026-12-02):** trung bình |e| các hàng trong một ngày → trung bình các ngày của
  người s → mỗi người nặng như nhau. Aurora-BP chỉ có một lần quay lại nên MAE_s là trung bình |e|
  các hàng của người đó. Ngày không có hàng hợp lệ thì bỏ ngày đó và báo số ngày mất.
- **Cài đặt (chốt 2026-12-10; cài 2026-12-13 ở `paper1_inference.subject_mae`):**
  `evaluate_bp(...).by_subject` hiện lấy trung bình |e| thẳng trên các hàng của một người, không qua
  ngày: người có ba lượt ở D+7 và một lượt ở D+21 sẽ bị tính hai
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
- Aurora-BP (chốt 2026-12-08): θ của giao thức dao động kế là estimand xác nhận; θ của giao thức
  nghe tim là ước lượng mô tả, báo cạnh nhau (mục 3.2). Không có θ gộp.

### 4.3. Endpoint phụ (không xác nhận)

Cùng tập chấm chung và cùng cách tính trừ khi ghi khác. CI 95 % theo mục 7, không vào họ kiểm định
của mục 8 trừ khi ghi khác.

**Mốc, hàng và học lại ở endpoint phụ (chốt 2026-12-22).** Trừ khi endpoint ghi khác:

- *Mốc:* giữ mốc của phân tích chính. Người có mốc không đạt điều kiện của endpoint thì ra khỏi
  endpoint đó, không đổi sang mốc khác.
- *Hàng và học lại:* hàng không đạt điều kiện bỏ khỏi cả tập học lẫn tập chấm. Mọi mô hình trong phép
  so học lại trên các hàng còn lại, cùng fold ngoài và fold trong, chọn lại α, cùng quy tắc N_train
  (mục 6), nên luôn chung người, mốc và hàng. Báo số người và số hàng mất so với phân tích chính.
- *Không học lại:* endpoint 1, 8 và 10 dùng dự đoán của phân tích chính; endpoint 9 dùng mô hình PPG đã
  học ở từng fold ngoài của phân tích chính (giữ nguyên chuẩn hóa và α) để dự đoán thêm các hàng không
  có ΔPAT; endpoint 11 không dùng mô hình.
- *Ngoại lệ của DUA:* với CAS-BP, mục 1 (các điểm phải được xác nhận) đi trước quy tắc này; endpoint 3
  không được xác nhận thì không học lại.
- *Có quy tắc mốc riêng:* endpoint 5, 12, 14, và người không có PAT ở mốc trong endpoint 9. Độ nhạy bỏ
  lần cuff ngoài khoảng (mục 3.1) cũng chọn lại mốc, vì lần cuff đó coi như không hợp lệ.

1. **RQ-B (chốt 2026-12-02, chỉ CAS-BP):** θ_B = E_s[d_s(D+21) − d_s(D+7)], với d_s(k) là hiệu MAE
   của hai mô hình chính chỉ trên ngày k, tính trên người có hàng hợp lệ ở cả hai ngày; bootstrap rút
   trên tập người đó; báo số người mất. Báo kèm MAE và d theo từng ngày D+7, D+14, D+21.
2. **Mô hình chỉ ΔPAT** (hiệu chuẩn theo người, mục 6): MAE_s(chỉ ΔPAT) − MAE_s(zero-change) và
   MAE_s(PPG + ΔPAT) − MAE_s(chỉ ΔPAT).
3. **Cùng ngày so với khác ngày:** ba mô hình học lại trên hàng cùng ngày (mục 3.2, 3.3), không có
   biến thời gian, cùng fold. Báo d cùng ngày trên mọi người chấm được ở ngày đó; rồi, chỉ trên người có
   cả hai ngày, báo d cùng ngày, d khác ngày và hiệu của hai số (ghi rõ 2026-12-24). Vì mô hình học
   lại, hiệu này là chênh lệch giữa hai quy trình (khác cả khoảng cách thời gian lẫn dữ liệu học), không
   phải hiệu ứng riêng của thời gian. Chỉ là kiểm tra nội bộ.
4. **Bước sóng (chỉ CAS-BP, thăm dò; cách hiệu chỉnh chốt 2026-12-10):** d_λ,s = MAE_s(PPG +
   ΔPAT_λ) − MAE_s(PPG) với λ ∈ {đỏ, vàng, xanh lam}; mô hình PPG giữ đặc trưng hồng ngoại. Chấm
   trên các hàng tính được ΔPAT ở cả bốn kênh; bootstrap rút trên tập người của chính tập này. Holm
   kiểm d_λ < 0 trên 3 kênh × 2 đầu ra (6 phép kiểm một phía, mức chung 2,5 %, giá trị p ở mục 7).
   Báo kèm d của hồng ngoại trên đúng tập đó và hiệu d_λ − d_hồng ngoại với CI 95 %, chỉ mô tả. Không
   xếp hạng chung với Aurora-BP (chỉ có xanh lá).
5. **Mốc khác (chốt 2026-12-02):** CAS-BP: mốc là trung bình ba lượt của ngày D (cả BP₀ lẫn đặc trưng
   nền), chỉ trên người có đủ ba lượt hợp lệ ở ngày D; báo số người mất. Aurora-BP (giao thức dao
   động kế; giao thức nghe tim chỉ có một vị trí tay khi ngồi): mốc riêng cho từng vị trí tay ngồi,
   mỗi phép đo ở lần quay lại ghép với phép đo cùng vị trí ở lần đầu, chấm mọi phép đo ngồi.
6. **Lọc chênh cuff (chốt 2026-12-02, chỉ CAS-BP):** bỏ lượt có |cuff sau − cuff trước| > 12 mmHg
   (SBP) hoặc > 8 mmHg (DBP); báo số người và số lượt mất.
7. **XGBoost thay Ridge** (mục 6). Báo riêng (sửa 2026-12-10): θ và θ⁰ có đổi dấu không; độ lớn đổi
   bao nhiêu; bề rộng CI đổi bao nhiêu; quyết định giao–hợp và Holm có đổi không. Chỉ ghi "không
   vững" khi quyết định đổi, kèm nguyên nhân theo ba mục kia: mất ý nghĩa có thể do CI rộng hơn hay
   do hiệu ứng nhỏ đi với CI hẹp hơn, hai trường hợp khác nhau. Còn một nguyên nhân nữa là thứ tự Holm:
   đầu ra kia không qua bước 1 thì đầu ra này không được xét, dù số của nó không đổi. Vì vậy báo cạnh
   nhau p, mức phải đạt và quyết định của Ridge và của XGBoost (thêm 2026-12-24).
8. **Kiểu CI khác** (mục 7). Quyết định chính theo giá trị p nên không đổi khi chỉ đổi kiểu CI; vì
   vậy endpoint này làm lại quyết định theo cận CI (sửa 2026-12-10): với mỗi kiểu CI (percentile,
   BCa, bootstrap-t riêng, Student t riêng), một đầu ra đạt một bước Holm khi cận trên của CI hai
   phía của θ và của θ⁰ ở mức của bước đó đều dưới 0, tức phép giao–hợp tương ứng với CI. Mức hai
   phía là 1 − α rồi 1 − 2α, với α là mức quyết định thật của bộ: 97,5 % rồi 95 % khi α = 2,5 %,
   98 % rồi 96 % nếu mục 7 đổi mức thành α′ = 2 % (sửa 2026-12-10). Báo như endpoint 7 (ước lượng điểm
   không đổi, chỉ CI và quyết định theo cận CI), cạnh quyết định chính. Ghi cả hai cận trên ở đúng mức
   của từng bước đã xét, vì mức đó có thể khác mức của CI in trong bảng (thêm 2026-12-24).
9. **Độ phủ của ΔPAT (chốt 2026-12-02; cách báo chốt 2026-12-10):** tỷ lệ hàng có PPG dùng được
   mà không tính được ΔPAT, mẫu số là các hàng chấm có nhãn hợp lệ và đủ bốn đặc trưng PPG; báo riêng
   ở mốc (số người mất vì mốc không có PAT) và ở ngày sau. Dùng lại mô hình PPG đã học của phân tích
   chính (không học lại) để dự đoán trên các hàng không có ΔPAT, báo MAE riêng cho hàng có và hàng
   không có ΔPAT. Người không có PAT ở mốc (thêm 2026-12-10): mốc PPG là ứng viên hợp lệ đầu tiên
   theo cùng thứ tự (mục 3.2, 3.3) có cuff hợp lệ và đủ bốn đặc trưng PPG, không cần PAT; người đó
   vẫn có fold ngoài (chia trước mọi bước lọc, mục 6), nên dùng mô hình PPG của fold đó. Chỉ mô tả.
10. **Mô tả:** MAE tuyệt đối của từng mô hình; Pearson r giữa ΔBP tham chiếu và dự đoán (zero-change
    dự đoán hằng số nên r ghi "không xác định"); tỷ lệ |e| ≤ 5 và ≤ 10 mmHg, trung bình đều theo
    người.
11. **Phụ lục, độ lặp lại (chốt 2026-12-02 là có trong đề cương; đưa vào bài hay không quyết ở Cổng
    D; cách tính chốt 2026-12-10):** dùng mọi cặp hai hàng khác ngày của cùng người có |chênh SBP|
    ≤ 5 mmHg và |chênh DBP| ≤ 5 mmHg. Với mỗi người, lấy trung bình bình phương hiệu của các cặp;
    gọi M là trung bình đều theo người của giá trị đó; SD trong người = √(M / 2), riêng PAT và từng
    đặc trưng PPG. CI bằng bootstrap theo người. Cặp được chọn theo nhãn cuff chênh ≤ 5 mmHg, nên đây
    là độ lặp lại **có điều kiện** khi huyết áp đo bằng cuff gần như không đổi (cuff cũng có sai số),
    không phải độ lặp lại chung; báo số người và số cặp trước và sau điều kiện (thêm 2026-12-10).
12. **Vị trí tay (chốt 2026-12-08, chỉ Aurora-BP dao động kế):** mốc và hàng chấm đều là
    `Sitting arm up` (mục 3.2). Báo cạnh phân tích chính, không vào họ kiểm định.
13. **Chất lượng quang (chốt 2026-12-08, Aurora-BP):** chỉ giữ mốc và hàng chấm có
    `optical_quality` ≥ 0,65 (ngưỡng bài gốc dùng cho thực nghiệm dự đoán). Mốc dưới ngưỡng thì bỏ
    người, không chọn mốc khác (chốt 2026-12-22): đổi mốc là đổi cả BP₀, nên không còn tách được ảnh
    hưởng của chất lượng quang. Vì vậy số người của giao thức nghe tim có thể ít hơn số đếm khả thi ở
    [kế hoạch bài 1](../plans/PAPER1_PUBLIC_DATA_16W.md) mục 7.4, vốn cho lùi sang mốc kế tiếp. Phân
    tích chính không lọc theo cột này.
14. **Đối chứng PPG mở rộng (độ nhạy định trước, chốt 2026-12-10):** mô hình PPG tám
    đặc trưng (bốn đặc trưng chính; Δ độ rộng ở 25 % và ở 75 % biên độ; Δ độ dốc lên lớn nhất chia
    biên độ; Δ thời gian từ chân sóng tới điểm dốc nhất) so với chính nó cộng ΔPAT, cùng cách chấm
    và cùng fold. Định nghĩa khóa trước Cổng B: cùng bộ lọc PPG của mục 5; giao lên đầu tiên sau
    chân sóng và giao xuống đầu tiên sau đỉnh, nội suy tuyến tính, nhịp thiếu một giao điểm trước
    chân sóng kế thì thiếu đặc trưng đó; đạo hàm sai phân trung tâm trên tín hiệu đã lọc, đơn vị s⁻¹
    sau khi chia biên độ; mỗi đặc trưng có N_min riêng (mục 5); chỉ dùng PPG. Chạy lại cặp bốn đặc
    trưng / bốn đặc trưng + ΔPAT trên đúng các hàng đủ tám đặc trưng, để tách ảnh hưởng của đặc
    trưng khỏi ảnh hưởng của việc đổi tập hàng. Mốc của endpoint này là ứng viên đầu tiên theo thứ
    tự của mục 3.2, 3.3 có cuff hợp lệ, PAT và đủ tám đặc trưng PPG tuyệt đối (sửa 2026-12-22: bản
    trước ghi "ΔPAT", nhưng ΔPAT tính so với mốc nên không dùng để chọn mốc được); cả bốn mô hình
    (bốn, bốn + ΔPAT, tám, tám + ΔPAT) dùng cùng mốc, cùng BP₀ và cùng hàng chấm; báo số người có mốc
    khác phân tích chính.
    Điểm dốc nhất là cực đại của đạo hàm trên đoạn từ chân sóng tới đỉnh tâm thu đầu tiên sau nó
    (hòa thì lấy điểm sớm nhất), không tìm sau đỉnh (thêm 2026-12-10). Chỉ mô tả; CAS-BP chỉ khi Ban
    truy cập xác nhận (mục 1). Lý do: bốn đặc trưng là đối chứng tối thiểu, có công trình dùng tập
    đặc trưng PPG lớn hơn nhiều ([tổng quan y văn](../literature/literature_update_2026-10-29.md)
    mục 3.4, N43 và N54); tám đặc trưng này không được chứng minh là tối ưu.

### 4.4. Cách cài cho Aurora-BP (chốt 2026-12-24)

Khi viết code phân tích, vài chỗ ở mục 3, 4.3, 8 và 9 còn đọc được hai cách. Chốt như dưới đây trước
khi khóa, chưa đọc huyết áp nào; không chỗ nào đổi phân tích chính. Code ở `software/evaluation/`:
`paper1_rows.py` (chọn hàng), `paper1_analysis.py` (mô hình, endpoint), `paper1_flow.py` (mất mẫu, mô
tả), `paper1_report.py` (bảng, hình), `paper1_analysis_runs.py` (lần chạy).

- *Mức của CI.* θˢ và hiệu MAE_s(PPG) − MAE_s(static) dùng cùng mức thật với θ (mục 8); câu "vượt
  baseline static" (mục 9) đọc ở mức đó. CI của endpoint 7 và 8 cũng ở mức của bảng chính, để bề rộng
  so được với nhau. MAE của từng mô hình và các endpoint khác: 95 %.
- *Endpoint 3.* Mốc là mốc chính. Một người vào endpoint này, cả tập học lẫn tập chấm, khi có ít nhất
  một hàng ngồi dùng được sau mốc ở lần khám đầu, kể cả khi không có hàng ở lần quay lại. Mô hình static
  ở đây chỉ còn BP₀.
- *Endpoint 5 và 12.* Mỗi vị trí tay có mốc, BP₀ và biến thời gian riêng. Các vị trí của một người là
  các hàng của cùng một ngày khi tính MAE_s.
- *Endpoint 7.* Cùng fold và cùng những người dự đoán được như Ridge. Nguyên nhân khi quyết định đổi
  đọc từ ba cột (đổi dấu, độ lớn đổi, bề rộng CI đổi) và từ bảng p, mức phải đạt của hai mô hình.
- *Endpoint 8.* Mức 1 − α và 1 − 2α chỉ dùng để xét đạt từng bước Holm. Mẫu suy biến không bao giờ đạt.
- *Số người đổi mốc* (endpoint 12, 14 và độ nhạy cuff ngoài khoảng). So mốc của mọi người có mốc, kể cả
  người không có hàng chấm. Báo riêng ba số: đổi sang mốc khác, có mốc trong khi phân tích chính không có,
  và mất mốc.
- *Endpoint 9.* MAE của nhóm hàng có ΔPAT và của nhóm hàng không có ΔPAT tính riêng, mỗi nhóm trên
  người của nhóm đó. Không tính hiệu hai nhóm, vì hai nhóm khác người.
- *Endpoint 10.* Pearson r tính trên các hàng với trọng số như mục 6, nên mỗi người nặng như nhau; CI
  percentile trên cùng các lượt rút người. Lượt rút có một cột là hằng số thì không có r: bỏ lượt đó và
  báo số lượt bỏ; bỏ quá 5 % số lượt thì không báo CI. Hai tỷ lệ là trung bình theo người với CI như mục
  7, nên một cận có thể vượt 0 hay 1.
- *Endpoint 11.* Ghép mọi ứng viên mốc ở lần khám đầu với mọi phép đo của tập chấm chính ở ngày lịch
  sau đó. Cả hai lần cuff phải hợp lệ, hai bản ghi cùng hướng ECG và có đủ PAT cùng bốn đặc trưng PPG,
  để mọi SD tính trên cùng các cặp. CI percentile, rút lại người.
- *Endpoint 13.* Hàng hay mốc không có giá trị `optical_quality` tính là không đạt.
- *Độ nhạy cuff ngoài khoảng (mục 3.1).* Đếm trên các lần cuff hợp lệ của ứng viên mốc và của phép đo
  thuộc tập chấm chính, sau khi bỏ các hàng mà cấu trúc file không cho dùng. Không có lần nào ngoài
  khoảng thì không chạy.
- *σ_rep (mục 9).* Cặp của giao thức nghe tim là `Seated calibration 1` và `Seated calibration 2`, sau
  mọi phép đo nằm (mục 3.2). Ở cả hai giao thức, bỏ cặp khi lần thứ hai không sau lần thứ nhất, khi có
  phép đo khác của lần khám đó nằm giữa hai lần, hay khi một phép đo của lần khám đó không ghi giờ.
  σ_rep = SD của hiệu / √2; báo số cặp và khoảng cách giữa hai lần.
- *Chưa cài, chờ bộ đọc CAS-BP:* endpoint 1, 4, 6, mốc trung bình ba lượt của endpoint 5 và phép kiểm
  lặp lại (mục 8).

## 5. Tín hiệu, PAT và đặc trưng

Mọi tham số ở mục này chốt trên tín hiệu của nhóm phát triển, theo độ chính xác mốc và tỷ lệ nhịp
dùng được, **không theo huyết áp hay sai số mô hình**. Giá trị đang có của thiết bị là điểm xuất
phát, không phải giá trị khóa.

- **Quy trình chỉnh trên nhóm phát triển (chốt 2026-12-13).** Cổng B khóa *quy trình*, chưa khóa giá
  trị của các tham số chỉnh được. Giá trị chọn sau Cổng B ghi vào file cấu hình tín hiệu có SHA-256
  đăng OSF (điều 4); đó là một bước đã định trước, không phải bản sửa theo mục 12 (sửa 2026-12-22).
  Lý do: tín hiệu của nhóm phát triển chưa được xử lý trước Cổng B, mà chọn vội để kịp 27/12 thì kém
  tin hơn một quy trình ghi trước. Điều kiện để hai cách tương đương:
  1. *Khóa ở Cổng B:* danh sách tham số chỉnh được, giá trị mặc định và lưới ứng viên của từng tham
     số, thứ tự ưu tiên của các cấu hình, tiêu chí chấp nhận kỹ thuật (không dùng huyết áp, ΔPAT hay
     sai số mô hình), cách lấy mẫu nhịp và cách đánh dấu (mục này và foot v1 mục 5), mẫu số của độ
     phủ, và mã của bộ đọc chặn người được chấm (mục 2).
  2. *Chia nhóm phát triển:* trong từng giao thức, danh sách người phát triển (mục 3.1) hoán vị bằng
     `numpy.random.Generator(PCG64(seed_tune))`, seed_tune = 20261213; ⌈n/2⌉ người đầu là phần chỉnh,
     còn lại là phần giữ lại. SHA-256 của hai danh sách ghi như mục 3.1.
     **Đã chia 2026-12-17:** trong từng giao thức, mã sắp theo điểm mã Unicode rồi hoán vị bằng một bộ
     sinh mới `PCG64(20261213)` (`rng.permutation(n)`); mỗi file một mã mỗi dòng, sắp tăng dần, LF,
     có dòng trống cuối; lưu cùng dữ liệu, ngoài Git. Danh sách nhóm phát triển dùng làm đầu vào khớp
     SHA-256 ở mục 3.1.

     | Giao thức | n | Phần chỉnh: số người, SHA-256 | Phần giữ lại: số người, SHA-256 |
     | --- | --- | --- | --- |
     | Dao động kế | 28 | 14, `50617f53d3a965467e938cc1a0911645401588287ff40cfc21e97f91893574b3` | 14, `3cfc461d0b141c9e31b630a031a0095d0ce33cb0cae4426aa65e174c4259d5a8` |
     | Nghe tim | 34 | 17, `b7199d73ef7074e725775e5fa978b24c4f4d707cc0efb9403614a8c8cc740c8c` | 17, `fa052388e43c3338db167d40c7e81282c9d2872a9389cdfd77f8ace591fd9ebc` |
  3. *Đúng một kết quả:* trên phần chỉnh, cấu hình đầu tiên theo thứ tự ưu tiên đạt mọi tiêu chí (mặc
     định đứng đầu) được chọn; chỉ cấu hình đó được kiểm **một lần** trên phần giữ lại. Trượt thì
     không thử cấu hình khác, kể cả khi còn cấu hình khác đạt trên phần chỉnh, và làm theo điều 5. Mọi
     cấu hình đã thử ghi vào nhật ký kèm kết quả tổng hợp. Tín hiệu của phần giữ lại chỉ mở khi phần
     chỉnh đã có R chuẩn khóa. Ngay trước khi chấm phần giữ lại, code ghi một file nêu cấu hình được
     kiểm, hướng PPG (P11) và SHA-256 của mọi đầu vào (kể cả tín hiệu) và của code. File nằm cạnh
     danh sách người của phần giữ lại (giao thức dao động kế), nên làm lại ở thư mục khác vẫn gặp nó.
     Đã có file này thì chỉ được chạy lại đúng lần kiểm đó, ví dụ sau khi máy dừng giữa chừng; cấu
     hình, tín hiệu, bản đánh dấu hay code khác thì code từ chối (thêm 2026-12-23).
  4. *Hạn:* SHA-256 của file cấu hình tín hiệu (cấu hình được chọn, hay cấu hình theo điều 5) đăng OSF
     **trước lần chạy thử đầu tiên trên người được chấm** (kế hoạch bài 1, Tuần 17), vì lần chạy thử
     xuất số người và trạng thái (mục 2) có thể ảnh hưởng tới việc chọn; bản kê khóa của Cổng C dẫn
     chiếu hash đó. File ghi tên cấu hình (C0–C5), đủ giá trị P1–P13, s của P11 hay việc dùng bước dự
     phòng, và kết quả chấp nhận kỹ thuật (sửa 2026-12-22). Đổi lưới hay tiêu chí sau Cổng B là một
     bản sửa riêng theo mục 12.
  5. *Không đạt tiêu chí kỹ thuật (chốt 2026-12-22):* RQ-A của bộ đó **chỉ báo mô tả** (mục 8), không
     dừng ở Cổng C.
     - Cấu hình dùng để báo đã định trước: trượt phần giữ lại thì giữ chính cấu hình đã chọn; không
       cấu hình nào đạt trên phần chỉnh thì dùng C0. Không chỉnh thêm.
     - File cấu hình tín hiệu vẫn được ghi và đăng hash như điều 4, với `technical_acceptance` là
       `"passed"`, `"no_tuning_candidate_passed"` hay `"holdout_check_failed"`.
     - Chạy thử, Cổng C, pha đếm và pha phân tích vẫn chạy một lần như thường. File mức quyết định ghi
       `descriptive_only` với `technical_acceptance_failed`; không chạy kiểm sai lầm loại I và khả
       năng phát hiện của bộ đó (vẫn báo f_signal, mục 7).
     - Bài ghi rõ tiêu chí nào trượt, ở phần nào, với số bao nhiêu; bảng sai lệch (mục 11) có một dòng.
     - Trạng thái này không đổi lại được: bản sửa lưới, tiêu chí hay bộ tìm lập sau khi đã biết kết
       quả của bước chỉnh không đưa RQ-A của bộ đó trở lại thành kết quả xác nhận.
     - Lý do: kết quả của một bộ đã đăng ký vẫn phải được báo, nhưng mốc chưa đủ tin thì không dùng
       để tuyên bố.

- **Tham số chỉnh được, mặc định và lưới (chốt 2026-12-13; duyệt ở Cổng B).** Mặc định lấy từ code và
  config đang có của thiết bị nhóm (`device_session_v2.json`, `fiducials.SignalConfig`), không từ dữ
  liệu Aurora-BP. Áp cho Aurora-BP; CAS-BP có phụ lục riêng theo mục 2 (cửa sổ khác P10). Chỉ P3 và P5
  chỉnh được; mọi tham số khác cố định, vì đổi riêng chúng không cứu được một cấu hình trượt tiêu chí
  (P7, P8 chạy sau trạng thái `ok`) hay đổi chính dạng sóng dùng làm chuẩn đánh dấu (P2).

  | # | Tham số | Giá trị | Lưới | Ghi chú |
  | --- | --- | --- | --- | --- |
  | P1 | Băng lọc ECG | Butterworth bậc 2 zero-phase 0,5–40 Hz, không notch; lọc trên [45; 110) s (từ đầu file nếu không đủ 5 s trước 50 s) rồi cắt về cửa sổ P10, không dùng mẫu từ 110 s trở đi (sửa 2026-12-20) | cố định | thông thấp 40 Hz đã dưới 50/60 Hz; đệm 5 s như foot v1 mục 3 |
  | P2 | Băng lọc PPG | 0,5–8 Hz, như trên, cùng đoạn đệm | cố định | người đánh dấu và bộ tìm nhìn cùng dạng sóng |
  | P3 | Mốc R | `r_method` "derivative_energy" (quyết định mới; code mặc định "prominence"; sửa tên 2026-12-22), ngưỡng "quantile", trơ 0,4 s, độ nổi 0,2; cửa sổ đường bao 100 ms, R là cực đại trong ±100 ms quanh ứng viên (W = độ rộng cửa sổ, như `fiducials.r_peaks`) | cửa sổ 60 ms (W = 60 ms) | |
  | P4 | Hướng ECG | đoạn nền [−200; −120] ms trước ứng viên QRS; m_pol 10; r_pol 0,6; q_pol 0,8 (thêm 2026-12-27) | cố định | bản ghi "không rõ hướng" vẫn ở trong mẫu kiểm |
  | P5 | Chân sóng: ngưỡng sườn lên, ngưỡng mơ hồ | 30 %, 15 % thang | (25 %, 12,5 %); (35 %, 17,5 %) | nối 10 ms / 2 %, khoảng tìm 0,9 s cố định |
  | P6 | Khoảng PAT hợp lệ | [80; 400] ms | cố định | báo số nhịp đổi trạng thái nếu dùng [100; 450] ms, chỉ mô tả |
  | P7 | MAD | k = 3, sàn 10 ms, m_MAD = 5 | cố định | |
  | P8 | Bước nhảy PAT | k = 10 nhịp mỗi khối, s = 20 ms; bước nhảy khi hiệu > s + 10⁻⁶ ms (dung sai số học, không đổi s; sửa 2026-12-20). Xét sau MAD; xét thêm trước MAD, chỉ tính khi mỗi khối có ≥ 7 nhịp trong ±s quanh trung vị của khối, và trung vị của mọi nhịp trước và của mọi nhịp sau điểm chia cũng lệch nhau quá s (thêm 2026-12-24) | cố định | báo riêng bản ghi mất vì < 2k nhịp và vì bước nhảy. Với PAT, số nhịp tối thiểu thực tế là max(N_min; 2k) = 20. Áp cho cả CAS-BP với cùng k, s; phụ lục CAS-BP không đổi (chốt 2026-12-20) |
  | P9 | N_min | 10 | cố định | cho từng đặc trưng PPG và số R của P11; PAT cần thêm 2k nhịp theo P8 |
  | P10 | Cửa sổ Aurora-BP | [50; 110) s tính từ đầu file | cố định | xem dưới |
  | P11 | Hướng PPG | quy tắc dưới | cố định | |
  | P12 | Cột `t` | đơn điệu tăng, mọi bước (hiệu hai giá trị liền nhau như đã đọc, không làm tròn) trong [1,98; 2,02] ms, kể cả hai đầu; `t` tính bằng giây, so hai đầu với dung sai tuyệt đối 10⁻⁹ s (chỉ sai số dấu phẩy động, không đổi khoảng; sửa 2026-12-20). Thời gian tính từ mẫu đầu và bước trung vị (dùng để đổi giây ra số mẫu) làm tròn tới 10⁻⁹ s, để mẫu ở đúng 110 s không lọt vào cửa sổ và 0,4 s là đúng 200 mẫu (thêm 2026-12-23) | cố định | kiểm trên cả file, kể cả ngoài cửa sổ P10. Bản ghi trượt: "t bất thường", không tính PAT và đặc trưng PPG (sửa 2026-12-20: trục thời gian hỏng làm sai cả thời gian lên, độ rộng và nhịp tim); báo riêng số bản ghi. Chỉ kiểm cột `t`; độ lệch đồng hồ ECG–PPG không kiểm được (giả định, mục này) |
  | P13 | Mép cửa sổ | `edge_s` = 0,1 s (mặc định `fiducials.SignalConfig`), tính từ mẫu đầu và mẫu cuối của đoạn đã cắt (chốt 2026-12-20) | cố định | R cách đầu hay cuối đoạn dưới 0,1 s bị bỏ (`fiducials.r_peaks`, sau khi áp thời gian trơ); chân sóng gán `edge` theo foot v1 mục 3 (chân sóng trong 0,1 s đầu, hay sườn chạm cuối đoạn). Nhịp PPG của đặc trưng chỉ dùng PPG thiếu giao điểm hay đỉnh trước khi hết đoạn thì thiếu đặc trưng đó |

  *P1, P2.* Kênh không đổi trong cả đoạn đưa vào lọc (khoảng giá trị ≤ 10⁻¹² lần trị tuyệt đối lớn nhất)
  thì đầu ra đặt bằng 0 (thêm 2026-12-27). Bộ lọc thông dải của một hằng số bằng 0; phần máy tính ra chỉ
  là sai số làm tròn, nhưng ngưỡng tìm đỉnh tính theo biên độ của chính cửa sổ nên đọc sai số đó thành
  nhịp, và kết quả khác nhau giữa các máy. Với quy tắc này, ECG không đổi thì không có R, PPG không đổi
  thì không có nhịp và thiếu đặc trưng PPG. Kênh có dao động trên ngưỡng đó được lọc như cũ.

  Kênh có mẫu trống hay không hữu hạn trong đoạn đưa vào lọc thì không lọc và không nội suy, mà coi như thiếu
  trong cả cửa sổ: thiếu ECG thì không có PAT; thiếu PPG thì không có PAT và đặc trưng PPG. Mẫu trống ngoài
  đoạn đó không ảnh hưởng. Báo riêng số bản ghi của từng kênh (ghi rõ 2026-12-27, code không đổi).

  *P10.* Tài liệu Aurora-BP ghi bản ghi bắt đầu *khoảng* 2 phút trước lần đo, nhưng chưa rõ điều đó áp
  cho các lần khám trong phòng hay không, và không có cột nào cho thời điểm bơm cuff ngoài cột
  `pressure` (bị cấm). Vì vậy P10 là **cửa sổ theo đầu file**, không gọi là "trước cuff". Kiểm trên
  phần chỉnh, không dùng huyết áp: độ dài file (báo phân bố; file ngắn hơn 110 s thì hàng đó không
  có cửa sổ) và gia tốc. Gia tốc: vector trung bình từng giây của (`accel_x`, `accel_y`, `accel_z`);
  góc của mỗi vector so với vector trung vị (theo từng trục) của cả cửa sổ; phân vị 95 của góc > 20°
  là "đổi tư thế trong cửa sổ", hàng không tính. Thiếu gia tốc (cột rỗng hay dưới 50 giây có giá
  trị) thì hàng vẫn dùng, gắn cờ và báo số hàng. Áp cho mọi hàng của cả hai pha, như các quy tắc chỉ
  dùng tín hiệu. 20° là ngưỡng kỹ thuật mới do nhóm đặt trước, chưa kiểm chứng bằng dữ liệu. Gia tốc
  không xác nhận được lúc bơm cuff ở tay đối diện, nên giả định cửa sổ nằm trước cuff được nêu là
  giới hạn.

  *P11.* Mỗi bản ghi, riêng từng kênh PPG (Aurora-BP có một kênh xanh): nhịp trung vị (theo từng
  mẫu) của PPG đã lọc theo P2, căn theo R của cửa sổ P10, trên [R − 100; R + 700] ms, cần ít nhất
  N_min R. Đạo hàm là sai phân trung tâm. Gọi U, D là đạo hàm dương lớn nhất và trị tuyệt đối của
  đạo hàm âm lớn nhất trong [R + 80; R + 500] ms; với s = −1 hai giá trị đổi chỗ. Chọn s mà độ dốc lên
  lớn hơn (sườn tâm thu dốc hơn sườn tâm trương). min(U, D)/max(U, D) > 0,8, max(U, D) = 0 hay dưới
  N_min R là "không rõ hướng PPG". Quyết một lần cho mỗi bộ và kênh, trên phần chỉnh, với R tìm theo
  C0, trước khi so các cấu hình (đổi P3 ở C1–C5 không quyết lại; sửa 2026-12-20). Bản ghi được tính là
  mọi bản ghi của mẫu đánh dấu (dưới đây) thuộc phần chỉnh; Aurora-BP gộp cả hai giao thức vì cùng
  thiết bị; mỗi bản ghi đếm một lần, không theo người (sửa 2026-12-22). Có ít nhất 10 bản ghi rõ hướng
  và ≥ 90 % số đó cùng một s thì áp s đó cho mọi bản ghi của bộ (cùng phần cứng), kể cả bản ghi không
  rõ hướng. s khi đó là hằng số của bộ, chốt trên nhóm phát triển, nên đặc trưng PPG của người được
  chấm không phụ thuộc ECG.

  *Bước dự phòng chỉ dùng PPG (chốt 2026-12-20).* Không đạt điều kiện trên thì mỗi bản ghi tự quyết
  s, không dùng R: trên PPG đã lọc theo P2 và cắt về cửa sổ P10, đạo hàm sai phân trung tâm trên các
  mẫu trong (bỏ mẫu đầu và mẫu cuối); U = max(0; phân vị 99), D = max(0; −phân vị 1), phân vị nội
  suy tuyến tính (mặc định của `numpy.percentile`); với s = −1 hai giá trị đổi chỗ; chọn s mà độ
  dốc lên lớn hơn. min(U, D)/max(U, D) > 0,8 hay max(U, D) = 0 là "không rõ hướng PPG": bản ghi đó
  không tính PAT và đặc trưng PPG. s của bản ghi dùng cho cả PAT lẫn đặc trưng PPG. Lý do: bước dự
  phòng theo R làm đặc trưng PPG phụ thuộc ECG (bản ghi mất ECG mất cả đặc trưng PPG), trái với quy
  tắc "Đặc trưng PPG không phụ thuộc ECG" dưới đây và với mẫu số của endpoint 9.

  0,8, 90 % và 10 bản ghi là quy ước mới do nhóm đặt trước, chưa kiểm chứng bằng dữ liệu. Báo số bản
  ghi rõ hướng của bước quyết theo bộ, số bản ghi và số người theo từng trường hợp, và số bản ghi mà
  hai cách (theo R và chỉ PPG) cho s khác nhau trên phần chỉnh (chỉ mô tả).

  *Thứ tự cấu hình.* C0 là mọi giá trị trên. C1: P3 sang 60 ms. C2, C3: P5 sang (25 %; 12,5 %) rồi
  (35 %; 17,5 %). C4, C5: P3 60 ms cùng P5 (25 %) rồi (35 %). Cấu hình đầu tiên theo thứ tự đó đạt mọi
  tiêu chí dưới đây trên phần chỉnh là cấu hình được chọn (mục "Quy trình chỉnh", điều 3); một cấu
  hình sau đạt cao hơn không thay nó. Không cấu hình nào đạt trên phần chỉnh, hay cấu hình đã chọn
  trượt phần giữ lại (kiểm một lần, không thử cấu hình khác), thì theo điều 5 của quy trình đó. Với
  Aurora-BP, cấu hình được chọn và kiểm chỉ trên mẫu của giao thức dao động kế (xác nhận). Giao thức
  nghe tim dùng cùng cấu hình; kết quả các tiêu chí trên mẫu của nó chỉ để báo, không đổi cấu hình hay
  trạng thái (sửa 2026-12-22).

  *Tiêu chí chấp nhận kỹ thuật* (không dùng huyết áp, ΔPAT hay sai số mô hình), trên phần chỉnh rồi
  kiểm một lần trên phần giữ lại. Mỗi tỷ lệ tính theo bản ghi, rồi trung bình đều theo bản ghi trong
  người, rồi đều theo người; ở tiêu chí 1 giá trị của một bản ghi là 1 khi đúng hướng, 0 khi không. Báo
  khoảng bootstrap 95 % lấy cụm theo người (10 000 lần, seed_tune) và số người có đủ cả hai lần khám.
  Ngưỡng xét trên ước lượng điểm; khoảng chỉ để báo, vì với khoảng 14 người giữ lại, ước lượng 95 % có
  khoảng tin cậy rộng vài điểm phần trăm (266/280 nhịp độc lập cho Wilson 91,8–97,0 %). Bản ghi có mẫu
  số 0 không vào trung bình của tỷ lệ đó, và người không còn bản ghi nào thì cũng không; báo số bản
  ghi và số người. Tiêu chí không tính được giá trị nào thì không đạt. Tiêu chí 2 và 3 còn cần ít nhất
  10 người có từ 5 nhịp có sườn đồng thuận trở lên; ít hơn thì chưa đủ bằng chứng và tính là không đạt
  (chốt 2026-12-22; 10 người và 5 nhịp là quy ước của nhóm, chưa kiểm chứng bằng dữ liệu).
  1. mốc R và hướng ECG (cách ghép nhịp ở "Hướng ECG theo bản ghi" dưới đây; cách gộp sửa 2026-12-22):
     tỷ lệ bản ghi đúng hướng, đều theo người như trên, ≥ 95 %; và trung vị qua các bản ghi (mỗi bản
     ghi một trọng số, không theo người) của trung vị sai số tuyệt đối trên các nhịp cùng sóng ≤ 4 ms.
     Bản ghi không có nhịp cùng sóng nào thì không có sai số; báo số bản ghi. Với 14 người giữ lại, mỗi
     người hai bản ghi: một bản ghi sai hướng thì còn đạt (96,4 %), hai bản ghi thì trượt (92,9 %);
  2. chọn đúng sườn: trên các nhịp có sườn đồng thuận mà bộ tìm cho `ok`, ≥ 95 % có **điểm dốc nhất
     của sườn bộ tìm đã chọn** nằm trong khoảng sườn đồng thuận (điểm A của foot v1 mục 3, đúng chỉ
     số bộ tìm đã dùng, không tính lại bằng cách khác; ghi rõ 2026-12-22). Chân sóng tiếp tuyến nằm
     sau điểm bắt đầu sườn khoảng 0,18 lần độ dài sườn (sườn dạng cos), nên không chấm chân sóng
     bằng khoảng đánh dấu; sai số thời gian của chân sóng thuộc phép thử trên dạng sóng biết trước
     (foot v1);
  3. độ phủ: ≥ 80 % nhịp có sườn đồng thuận nhận trạng thái `ok`; nhịp mà bộ tìm không cho trạng thái
     (không có R ghép được, hay bản ghi "không rõ hướng" ECG hoặc PPG) tính là không `ok` (ghi rõ
     2026-12-22);
  4. báo thêm, không dùng để chọn: tỷ lệ nhịp đồng thuận trên toàn mẫu; tỷ lệ `ok` trên nhịp bất đồng
     và trên nhịp cả hai người cho "không xác định"; cận xấu nhất của tiêu chí 2 khi coi mọi `ok`
     trên nhịp bất đồng và trên nhịp cả hai người cho "không xác định" là sai; số R tự động thừa
     (không ghép được với R chuẩn nào, trừ R cách một dấu không phân định được ≤ 15 ms) từ R chuẩn đầu
     tới R chuẩn cuối của mỗi bản ghi; tỷ lệ người có cả mốc lẫn hàng chấm đủ N_min nhịp, trên mọi
     người của mẫu (đủ là có ít nhất N_min PAT sau MAD và đủ bốn đặc trưng PPG; làm rõ 2026-12-23);
     tỷ lệ người có ít nhất một bản ghi đúng hướng ở mỗi lần khám, trên những người có bản ghi ở cả hai
     lần khám trong mẫu (thêm 2026-12-23; ghi rõ 2026-12-27); số bản ghi, và số bản ghi đúng hướng, theo
     hướng ECG (lên, xuống, không có) và cách quyết hướng (sóng lớn hơn hay thứ tự hai sóng) (thêm
     2026-12-27).

  *Mẫu nhịp và đánh dấu (viết lại 2026-12-22).* Mẫu khóa trước khi chạy bộ tìm và không lọc theo `ok`
  hay chất lượng bản ghi. Làm trên phần chỉnh trước, rồi phần giữ lại.
  - *Bản ghi:* mốc và hàng chấm của từng người, chọn chỉ bằng cấu trúc file (hàng được xét và thứ tự
    thời gian ở mục 3.2), không dùng cuff. Dao động kế: `Sitting arm lap` ở cả hai lần khám. Nghe tim:
    ứng viên mốc đầu tiên theo thứ tự nhãn, và mọi `Temporal seated challenge`. Người chỉ có bản ghi ở
    một lần khám vẫn ở trong mẫu.
  - *Bỏ trước khi rút thời điểm:* bản ghi mà P10 hay P12 đã loại khỏi phân tích (file ngắn hơn 110 s,
    đổi tư thế, "t bất thường"); báo số bản ghi theo lý do. Không bỏ bản ghi vì lý do khác. Ở giao
    thức nghe tim, ứng viên mốc bị bỏ thì lấy ứng viên kế tiếp.
  - *Thời điểm bắt đầu* t₀ chọn đều trong [50; 95) s: `Generator(PCG64(h)).uniform(50, 95)`, với h là
    số nguyên không dấu đọc từ 8 byte đầu (little-endian) của SHA-256 của chuỗi UTF-8
    `20261213:<pid>.<phase>.<measurement>` (20261213 là seed_tune; ba giá trị đúng như trong bảng phép
    đo). Vì vậy t₀ của một bản ghi không phụ thuộc các bản ghi khác. Cận trên là 95 s để 15 s còn lại
    đủ 10 nhịp khi nhịp tim ≥ 40 lần/phút (sửa 2026-12-20). Danh sách bản ghi kèm t₀ ghi ra file trước
    khi đánh dấu; SHA-256 của file ghi vào nhật ký chỉnh.
  - *Đánh dấu:* hai người đánh độc lập, không thấy đầu ra của bộ tìm, PAT hay huyết áp. Mỗi người đánh
    **mọi** R từ t₀ tới R thứ 10 (hay tới 110 s), để R bộ tìm bỏ sót vẫn có trong mẫu; và, trên PPG đã
    lọc theo P2, khoảng sườn tâm thu sau mỗi R hoặc "không xác định". Công cụ hiển thị không thô hơn
    1 ms mỗi điểm ảnh theo chiều ngang và không tự kéo vạch về đỉnh. Trang chỉ hiện số thứ tự của bản
    ghi, xếp theo t₀, không hiện mã người hay lần khám (thêm 2026-12-23). Đánh dấu một lần; P2 cố định
    nên đổi cấu hình không đánh dấu lại.
  - *Sóng được đánh dấu là R (thêm 2026-12-27):* nhìn dạng QRS thường gặp của bản ghi, so đỉnh cao nhất phía
    trên đường nền với đáy sâu nhất phía dưới. Đánh sóng lớn hơn trong hai sóng này, hướng lên hay xuống đều
    được; sóng nhỏ hơn vượt khoảng 60 % sóng lớn hơn (ước lượng bằng mắt) thì đánh sóng đến trước. Mọi nhịp
    của một bản ghi đánh cùng một sóng. Hai người chọn sóng bằng mắt, không thấy hướng code đã chọn.

    Vậy "R" trong SAP này là một mốc QRS theo quy ước, có khi là sóng S hay Q của điện tâm đồ. Với điện cực
    không theo đạo trình chuẩn, QRS có thể chủ yếu hướng xuống; đòi đánh sóng dương nhỏ trước một sóng S sâu
    thì một mốc vẫn dùng được sẽ bị tính là sai hướng. Quy ước cùng nguyên tắc với P4, nên tiêu chí 1 cho biết
    code có tìm đúng sóng mốc trên tín hiệu thật hay không, không cho biết sóng đó là R theo điện tâm đồ. ΔPAT
    cần hai lần khám dùng cùng một sóng, nhưng cùng sóng chưa đủ: mốc là S hay Q mà khoảng từ sóng đó tới R
    đổi giữa hai lần khám thì phần đổi đi thẳng vào ΔPAT, và không tiêu chí nào ở đây thấy được. Bài nêu cả
    hai giới hạn này.
  - *R chuẩn* (cho cả ba tiêu chí; mỗi nhịp tim nhiều nhất một R chuẩn): khóa hai bản đánh độc lập
    (SHA-256 vào nhật ký chỉnh), rồi ghép một–một các R của hai người cách nhau ≤ 15 ms: nhiều cặp
    nhất, rồi tổng độ lệch nhỏ nhất, còn hòa thì ưu tiên cặp sớm hơn. Mỗi cặp cho một R ở trung
    điểm, là R chuẩn trừ khi phải xem lại. Hai người cùng xem lại trên ECG, vẫn không thấy đầu ra
    của bộ tìm, PAT hay huyết áp: các R chưa ghép được, và mọi hai R liền nhau cách dưới 0,4 s (thời
    gian trơ của P3; có thể là hai dấu trên cùng một QRS). Mỗi R được xem lại có một trong ba kết
    luận: *R thật* (một vị trí thống nhất; hai dấu của cùng một nhịp gộp thành một), *không phải R*,
    hay *không phân định được* (không là R chuẩn). Vị trí thống nhất phải cách mọi R không thuộc diện
    xem lại ít nhất 0,4 s, cách dấu đang xem dưới 0,4 s và không nằm sau đầu sườn đã đánh cho dấu đó;
    hai vị trí thống nhất cách nhau ≤ 15 ms là cùng một nhịp nên phải gộp (chốt 2026-12-23). Không bỏ
    một R chỉ vì một người đánh, vì như vậy sẽ che nhịp khó. Danh sách R chuẩn khóa trước khi chạy bộ
    tìm trên mẫu của phần đó; mỗi lần dùng, code dựng lại nó từ hai bản đánh và bản xem lại, khác thì
    từ chối (thêm 2026-12-23). Mỗi bản ghi dùng 10 R chuẩn đầu tiên từ t₀. Báo số R theo từng kết
    luận.
  - *Sườn đồng thuận* (tiêu chí 2, 3): hai khoảng của cùng một R chuẩn chồng nhau ít nhất 50 % độ dài
    khoảng ngắn hơn; khoảng đồng thuận là phần giao. R chuẩn gộp từ nhiều dấu của cùng một người thì
    sườn của người đó là sườn đi với dấu gần vị trí thống nhất nhất, hòa thì dấu sớm hơn (chốt
    2026-12-23). Sườn không xem lại sau khi đánh độc lập. Nhịp chỉ một người xác định (kể cả R thật chỉ
    một người đánh), hay hai khoảng không chồng đủ, là "bất đồng".
    Nhịp bất đồng và nhịp cả hai người cho "không xác định" không vào mẫu số của tiêu chí 2–3, được báo
    ở điểm 4.
  - *CAS-BP (chốt 2026-12-22):* cùng cách làm, trừ các điểm sau. Mỗi người hai bản ghi, như giao
    thức dao động kế: lượt đầu tiên không bị bỏ của ngày D, và lượt đầu tiên không bị bỏ của ngày
    sau sớm nhất có lượt như vậy. Mọi giới hạn 110 s thay bằng cuối cửa sổ phân tích của lượt; lượt
    có cửa sổ không dài hơn 15 s bị bỏ như file ngắn. t₀ rút đều từ đầu cửa sổ tới 15 s trước cuối
    cửa sổ, với chuỗi `20261213:<mã người>.<ngày>.<lượt>`. Đánh sườn trên kênh hồng ngoại; chỉ kênh
    này quyết định chấp nhận kỹ thuật. Phụ lục điền cửa sổ và cách viết mã, ngày, lượt như trong bộ
    dữ liệu.

- **Hướng tín hiệu PPG:** quyết theo dạng sóng trên nhóm phát triển, riêng từng bộ và từng kênh
  (số đếm MAX30101 của thiết bị nhóm giảm theo mạch, [định nghĩa chân sóng](device_ppg_foot_definition_v1.md)
  mục 2). Quy tắc khóa ở Cổng B theo P11 (sửa 2026-12-17); áp trên phần chỉnh sau Cổng B, theo quy
  trình chỉnh ở đầu mục này.
- **Mốc R (sửa 2026-12-10):** ứng viên QRS lấy từ đường bao năng lượng của đạo hàm ECG (không phụ
  thuộc dấu); R là cực đại của ECG đã lọc và đã đổi hướng (dưới đây) trong ±W ms quanh mỗi ứng viên.
  Bộ lọc và tiêu chí nhận ứng viên cố định theo P1 và P3; W chọn theo lưới của P3 (sửa 2026-12-17). `fiducials.r_peaks` hiện có tìm đỉnh dương
  trực tiếp, nên chỉ đúng khi hướng đã đúng.
- **Hướng ECG theo bản ghi (chốt 2026-12-10; sửa 2026-12-27):** Aurora-BP đặt điện cực không theo đạo
  trình chuẩn (hai điện cực trên cùng tay, một trên ngực), nên dấu của QRS có thể khác giữa người.
  Mỗi bản ghi: ở từng ứng viên QRS có đủ cả đoạn nền lẫn ±60 ms trong cửa sổ, trừ mức nền của chính nhịp đó
  (trung vị của đoạn nền trước QRS); lấy nhịp trung vị trên các nhịp này, theo từng điểm thời gian; rồi đo độ
  lệch lớn nhất của nó lên trên và xuống dưới mức nền (hai cực trị; phía không có độ lệch thì bằng 0). Ít hơn
  m_pol nhịp như vậy thì bản ghi không có mốc R và không tính PAT, báo riêng (ghi rõ 2026-12-27).
  1. Cực trị nhỏ / cực trị lớn ≤ r_pol: hướng là dấu của cực trị lớn.
  2. Tỉ số > r_pol, kể cả hai cực trị bằng nhau: hướng là dấu của sóng đến trước (sửa 2026-12-27). Ở mỗi
     nhịp đã dùng để lấy nhịp trung vị, xét điểm cao nhất và điểm thấp nhất trong ±60 ms: ít nhất q_pol số
     nhịp có điểm cao nhất đến trước thì hướng lên; ít nhất q_pol số nhịp có điểm thấp nhất đến trước thì
     hướng xuống.
  3. Tỉ số > r_pol mà thứ tự không đạt q_pol ở cả hai chiều, hay cả hai cực trị bằng 0: "không rõ hướng",
     bản ghi không tính PAT.

  Lý do có bước 2: khi R và S cao gần bằng nhau (QRS dạng RS), một thay đổi nhỏ cũng làm đổi sóng lớn hơn,
  còn R luôn đến trước S. Bản trước coi mọi bản ghi như vậy là "không rõ hướng", nên người có QRS dạng này
  mất hết ΔPAT, và tiêu chí 1 có thể trượt chỉ vì dạng QRS. q_pol có vì nhiễu không có QRS cũng cho hai cực
  trị gần bằng nhau, nhưng thứ tự của chúng khác nhau giữa các nhịp. q_pol là quy ước của nhóm, chọn trên
  ECG công khai của bộ khác, nhiễu mô phỏng và bản ghi thử của nhóm, không dùng Aurora-BP hay huyết áp; tỷ lệ
  QRS dạng RS với điện cực của Aurora-BP chưa biết.

  Sóng lớn hơn có thể là S, và sóng đến trước có thể là Q: một Q sâu trước R cho cùng thứ tự với RS lật
  ngược. Mốc ở S hay Q vẫn dùng được nếu hai lần khám cùng một sóng và khoảng từ sóng đó tới R không đổi
  (điều thứ hai không kiểm được, xem "Sóng được đánh dấu là R"). Mốc lệch R ↔ S giữa hai lần khám tạo ΔPAT
  giả, nên một cặp (bản ghi mốc, bản ghi chấm) khác hướng thì không tính ΔPAT cho hàng chấm đó; các hàng
  chấm khác của người đó vẫn dùng nếu cùng hướng với mốc. Endpoint đổi mốc (5, 12, 14) xét cặp với
  mốc của chính endpoint đó. Mốc tính từ nhiều bản ghi (endpoint 5 của CAS-BP: ba lượt của ngày D)
  chỉ dùng khi mọi bản ghi của nó cùng hướng, và hướng của mốc là hướng chung đó; mốc có bản ghi
  khác hướng hay không rõ hướng thì không có ΔPAT ở endpoint đó, không bỏ bớt lượt để giữ mốc (thêm
  2026-12-10). Báo số cặp và số người bị ảnh hưởng (sửa 2026-12-10), số bản ghi có hướng xuống và số bản
  ghi có hướng theo bước 2 (thêm 2026-12-27). Đoạn nền, m_pol, r_pol và q_pol cố
  định theo P4 ở Cổng B (sửa 2026-12-27); sau Cổng B, theo quy trình chỉnh, so mốc tự động với R chuẩn
  của hai người đánh dấu trên phần chỉnh rồi kiểm một lần trên phần giữ lại (không xem huyết áp hay
  PAT), báo sai số thời gian và tỷ lệ người có ít nhất một bản ghi đúng hướng ở mỗi lần khám. Cùng hướng chưa
  chứng minh hai mốc là cùng một sóng (S sâu ở lần này, Q sâu ở lần kia đều là hướng xuống; giới hạn này nêu
  trong bài), nên tiêu chí chấp nhận khóa trước khi đánh dấu (chốt
  2026-12-10; sửa 2026-12-22 theo định nghĩa R chuẩn ở "Mẫu nhịp và đánh dấu"). Một nhịp cùng sóng khi
  mốc tự động cách R chuẩn ≤ 15 ms (ngắn hơn khoảng R–S), ghép một–một theo cùng cách ghép như khi lập
  R chuẩn; một bản ghi đúng hướng khi ≥ 8 trong 10 nhịp cùng sóng. Bản ghi chỉ có m R chuẩn, 1 ≤ m < 10
  (đoạn bị cắt ở 110 s, hay bớt sau khi xem lại; m gồm cả R bộ tìm bỏ sót), thì cần ≥ ⌈0,8 m⌉ nhịp cùng
  sóng; m = 0 tính là không đúng hướng (không theo quy tắc bỏ bản ghi có mẫu số 0) và báo riêng; báo
  số bản ghi theo m (sửa 2026-12-20). Ngưỡng và cách gộp ở tiêu chí 1 trên đây: tỷ lệ bản ghi đúng
  hướng, đều theo người, ≥ 95 %; sai số ≤ 4 ms. Không đạt trên phần chỉnh thì thử cấu hình kế tiếp
  theo thứ tự của quy trình chỉnh; hết cấu hình, hay cấu hình đã chọn trượt phần giữ lại, thì theo
  điều 5 của quy trình đó.
- **Đồng hồ ECG–PPG của Aurora-BP (sửa 2026-12-10):** ECG (ADS1292, 498,67 S/s gốc) và PPG
  (MAX30101, 250 S/s gốc) là hai chip ADC của thiết bị quang học; file sóng đặt cả hai lên chung cột
  `t` sau khi lấy mẫu lại 500 S/s. Chưa biết hai chip có chung xung nhịp không và độ lệch pha giữa
  chúng. Bản 2026-12-08 ghi một trễ cố định triệt tiêu trong ΔPAT; câu đó bỏ, vì một độ lệch hằng
  trong mỗi bản ghi vẫn có thể khác giữa hai lần khám. Hai phép chẩn đoán bất thường: cột `t` đơn
  điệu, bước đều; PAT từng nhịp trong một bản ghi không có bước nhảy (bản ghi có bước nhảy thì không
  tính PAT) hay trôi (chỉ báo, vì có thể do sinh lý hay do dò mốc). Cách tính (thêm 2026-12-10):
  trên các nhịp còn hợp lệ sau khoảng và MAD (mục này, dưới đây), bước nhảy là trị tuyệt đối của
  hiệu trung vị hai khối liền nhau, mỗi khối k nhịp, vượt s ms ở một điểm chia nào đó (trượt từng
  nhịp; PAT tăng hay giảm đều tính, sửa 2026-12-10), nên một nhịp lệch rồi trở về không thành bước.
  Xét thêm một lần trên các nhịp trong khoảng P6, trước khi MAD bỏ nhịp lệch (thêm 2026-12-24): MAD bỏ
  trước phía ít nhịp hơn của bước nhảy, nên sau MAD thường không còn thấy bước nằm lệch về một đầu cửa
  sổ (đo trên tín hiệu tổng hợp). Ở lần này chỉ tính khi PAT đổi mức và giữ mức mới: mỗi khối có ≥ 7 nhịp
  trong ±s ms quanh trung vị của chính nó, và trung vị của mọi nhịp trước và của mọi nhịp sau điểm chia
  cũng lệch nhau quá s ms. Đoạn ngắn lệch rồi trở về thì để MAD lo; đoạn từ 7 nhịp gần một đầu cửa sổ, hay
  đoạn dài, vẫn có thể làm mất PAT. Lần xét sau MAD giữ nguyên, vì nó còn loại bản ghi có chân sóng sai
  khắp nơi. Thấy bước ở một trong hai lần thì không tính PAT. Bước nằm trong 6 nhịp đầu hay 6 nhịp cuối
  thì thường không thấy.
  Bản ghi có ít hơn 2k nhịp hợp lệ thì không xét được bước nhảy và không tính PAT, như bản ghi có
  bước nhảy; báo số bản ghi theo từng lý do (thêm 2026-12-10). Vì vậy với PAT, số nhịp tối thiểu
  thực tế là max(N_min; 2k) = 20; N_min = 10 vẫn áp cho từng đặc trưng PPG và cho số R của P11. Báo
  gộp các bản ghi mất PAT vì dưới 20 nhịp, chia theo dưới N_min và từ N_min tới dưới 2k (sửa
  2026-12-20). Trôi là độ dốc Theil–Sen của PAT theo
  thời gian, báo ms/phút. k = 10 và s = 20 ms cố định theo P8 ở Cổng B (sửa 2026-12-17); tỷ lệ bản
  ghi dưới 2k nhịp đo trên phần chỉnh sau Cổng B. Áp cho mọi bản ghi, cả mốc
  và hàng chấm, vì chỉ dùng PAT, không dùng huyết áp. P8 áp cho cả CAS-BP với cùng k và s; phụ lục
  CAS-BP không đổi (chốt 2026-12-20; cấu trúc đồng hồ của CAS-BP chưa biết, và bản ghi khoảng 2 phút
  thường đủ 2k nhịp). Đạt hai phép này không chứng minh trễ giữa hai
  kênh không đổi giữa hai lần khám, nên đó luôn là giả định nêu trong bài (không có mốc đồng bộ độc
  lập). Khi θ không đạt, kết luận chỉ nói về ΔPAT đo bằng thiết bị và quy trình này, không viết
  "ΔPAT không giúp".
- **Chân sóng cho PAT (chốt 2026-12-02):** giao điểm của tiếp tuyến tại điểm dốc nhất của sườn lên
  với đường ngang qua cực tiểu ngay trước, tìm sau mỗi R theo foot v1 (hạn 25/12; foot v1 đã duyệt
  là điều kiện của Cổng B). PAT từng nhịp = chân sóng − R, giữ trạng thái từng R (`ok`,
  `out_of_range`, `no_rise`, `ambiguous`, `edge`, xét theo thứ tự của foot v1 mục 3). Khoảng PAT hợp
  lệ cố định [80; 400] ms (P6, sửa 2026-12-17). "Cực tiểu
  ngay trước" là mức B của foot v1: **giá trị tại điểm bắt đầu của sườn đã nối** (các đoạn cách nhau
  khoảng 10 ms, đúng 10 ms ở 500 S/s), không phải cực tiểu của cả đoạn (chốt 2026-12-13, khớp bản cài
  `fiducials.feet_after_r`). Cổng B khóa định nghĩa foot v1 mục 3 và thứ tự trạng thái; chỉ hai
  ngưỡng sườn lên và mơ hồ (30 %, 15 %) chỉnh theo lưới P5; nối 10 ms / 2 % và khoảng tìm 0,9 s cố
  định (sửa 2026-12-17). PPG của Aurora-BP lấy mẫu
  gốc 250 S/s rồi lấy mẫu lại 500 S/s: bước 2 ms trên file không có nghĩa là chân sóng chính xác 2 ms.
  *Phạm vi duyệt foot v1 cho bài 1 (chốt 2026-12-20):* duyệt trước Cổng B gồm foot v1 mục 3 (định
  nghĩa sườn lên, điểm dốc nhất, mức B, luật nối 10 ms / 2 %, thứ tự trạng thái) và lưới P5, ghi kèm
  ngày duyệt vào SAP này. Tài liệu foot v1 giữ trạng thái bản nháp cho dữ liệu thiết bị của bài 2
  (ngưỡng cổ tay khóa sau loạt ghi có kiểm soát); hai trạng thái độc lập với nhau.
  **Foot v1 cho bài 1: duyệt 2026-12-24** (người thứ hai đồng ý 2026-12-21).
- **Đặc trưng PPG không phụ thuộc ECG (chốt 2026-12-10):** nhịp PPG và chân sóng của
  nhịp được tìm chỉ trên PPG, như `features-sqi-v2`; trạng thái nhịp PPG (dùng được hay không) cũng
  chỉ dựa trên PPG. Không dùng nhịp `ok` của bước ghép R–chân sóng để tính đặc trưng PPG, nếu không
  mô hình PPG đã gián tiếp dùng ECG. Hai mô hình dùng cùng một cửa sổ thời gian.
- **Cửa sổ:**
  - Aurora-BP (sửa 2026-12-13): [50; 110) s tính từ đầu file, cửa sổ theo đầu file (mục 5, P10). Tài
    liệu ghi bản ghi bắt đầu khoảng 2 phút trước lần đo, nhưng không có cột nào cho thời điểm bơm
    cuff ngoài `pressure` (bị cấm), nên không xác minh được cửa sổ nằm trước cuff hay không chồng lần
    cuff trước; đó là giả định nêu trong bài. Trên nhóm phát triển chỉ kiểm độ dài file và đổi tư thế
    bằng gia tốc (P10).
  - CAS-BP: phần ghi của lượt nằm giữa cuff trước và cuff sau; cắt đầu và cuối: điền trước Cổng B.
- **Giá trị của một cửa sổ (sửa 2026-12-10):** PAT là trung vị trên các nhịp còn hợp lệ sau quy tắc
  khoảng và MAD của `pat-validity-v1`, chỉ xét các R có trạng thái `ok`; N_min đếm các nhịp này, sau
  MAD. Quy tắc MAD chỉ chạy khi có ít nhất m_MAD nhịp trong khoảng (`pat-validity-v1` dùng một số
  `min_pairs` cho cả hai việc; bài 1 ghi m_MAD riêng). Mỗi đặc trưng PPG là trung vị trên các nhịp có
  giá trị của chính đặc trưng đó (ví dụ độ rộng 50 % cần nhịp có đủ hai giao điểm), với N_min riêng
  đếm trên các nhịp đó, ở cả mốc và hàng chấm; nhịp tim PPG đếm số khoảng giữa hai chân sóng liên
  tiếp. Nhịp tim PPG = 60 / trung vị các khoảng (giây) giữa hai chân sóng PPG liên tiếp, mọi khoảng,
  không lọc theo độ dài khoảng, như `_heart_rate` của code thiết bị; cần ≥ N_min khoảng, tức ≥ 11
  chân sóng (chốt 2026-12-20). Chân sóng bị sót làm một khoảng dài gấp đôi; trung vị chịu được vài
  khoảng như vậy, còn một bộ lọc khoảng không đăng ký trước là thêm một cách chọn nhịp. N_min = 10
  và m_MAD = 5 cố định (P7, P9; chốt 2026-12-13). Code hiện có của thiết bị không đếm như vậy
  (`features-sqi-v2` lấy trung vị độ rộng 50 % trên mọi nhịp có giá trị khi đủ `min_beats` chân
  sóng), nên code bài 1 đếm riêng từng đại lượng. Không lọc thêm theo SQI.
- **Đầu vào của mô hình (chốt 2026-12-10),** mọi hiệu tính so với cửa sổ của mốc:
  - PPG: Δ thời gian lên (chân sóng → đỉnh), Δ độ rộng tại 50 % biên độ, log(biên độ / biên độ mốc),
    Δ nhịp tim từ PPG;
  - ΔPAT (ms);
  - mô hình chỉ ΔPAT: Δ(1/PAT²), PAT tính bằng giây.

  Bốn đặc trưng PPG giống SAP v1; SAP v1 cũng chuyển biên độ sang dạng log (chốt 2026-12-10,
  config `rq1-analysis-v2`). Biên độ dùng tỉ số log thay hiệu vì biên độ có đơn vị tùy người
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
- **Ridge (chốt 2026-12-10):** có hệ số chặn không phạt (BP₀ cần hệ số chặn để học hồi
  quy về trung bình); mọi đầu vào chuẩn hóa z bằng trung bình và SD (ddof 0, không trọng số) trên các
  hàng train của fold. Hệ số chặn b và β làm nhỏ nhất Σᵢ wᵢ (yᵢ − b − zᵢᵀβ)² + α ‖β‖², với wᵢ là trọng số
  của hàng (dưới đây). Phần sai số là **tổng**, không chia cho số hàng hay tổng trọng số; chia thì cùng
  một α phạt mạnh yếu khác nhau theo số người (ghi rõ 2026-12-22). α chọn trên lưới 10^k, k ∈ {−3; −2,5;
  …; 3} (13 giá trị), bằng 5 fold trong theo người; tiêu chí là MAE theo người tính như mục 4.1 trên dự
  đoán ngoài fold trong. Các α có MAE lớn hơn MAE nhỏ nhất m không quá 10⁻¹² × max(1; m) mmHg coi như
  bằng nhau (chỉ lệch do làm tròn; sửa 2026-12-13, ghi rõ 2026-12-22), khi đó lấy α lớn nhất trong số
  đó. Mỗi mô hình chọn α riêng (estimand so hai quy trình, mỗi quy trình tự chọn α).
  - Mỗi lần học trong vòng trong chỉ dùng người train của fold trong để tính chuẩn hóa, trọng số và
    hệ số; dự đoán trên fold trong còn lại được gộp theo người để tính tiêu chí. Chọn xong α thì học
    lại trên toàn bộ người train của fold ngoài, với chuẩn hóa tính lại trên đúng tập đó.
  - Cột có SD bằng 0 trên tập train thì giá trị chuẩn hóa đặt bằng 0 (cột không đóng góp), báo số
    lần. Cột hằng nhận bằng max = min, không bằng SD tính ra, vì SD của một giá trị không biểu diễn
    đúng (0,1) là ~10⁻¹⁷ (sửa 2026-12-13).
  - Cài đặt (2026-12-13): `software/evaluation/paper1_models.py` (chia fold, Ridge, mô hình chỉ ΔPAT,
    học chéo lồng, chặn hai bộ dữ liệu trong một lần chạy), test `tests/test_paper1_models.py`.
- **Mô hình chỉ ΔPAT (chốt 2026-12-10):** ΔBP̂ = β × Δ(1/PAT²), không hệ số chặn,
  đầu vào chỉ chia SD (không trừ trung bình) để Δ = 0 cho dự đoán 0; cùng hàm mất mát như Ridge ở trên
  với b = 0 (ghi rõ 2026-12-22); α chọn như trên. β học chung
  trên người train; phần riêng từng người chỉ là mốc (một mốc không đủ để ước lượng độ dốc riêng).
  Đây là dạng "BP₀ cộng một số hạng PAT" của hiệu chuẩn theo người.
- **Hàng train (chốt 2026-12-10):** cùng loại hàng với tập chấm, của người train
  (CAS-BP: lượt hợp lệ ở D+7, D+14, D+21; Aurora-BP: hàng của tập chấm chính của từng giao thức).
  Mốc không là hàng train.
  Không thêm hàng cùng ngày vào train của phân tích chính, vì biến thời gian khi đó bằng 0 và phân bố
  hàng khác tập chấm.
- **Trọng số (chốt 2026-12-10):** mỗi người train có tổng trọng số 1, chia đều cho các
  ngày, rồi chia đều cho các hàng trong ngày (như MAE_s). Tổng trọng số bằng số người train; khóa
  thang này vì nó đổi ý nghĩa của α.
- **Chia fold (chốt 2026-12-02; cách chia sửa 2026-12-10):** bỏ nhóm phát triển; phần còn lại chia
  5 fold ngoài theo người; mọi người được chấm đúng một lần bằng dự đoán ngoài fold. Không có tập test
  riêng vì không chọn gì trên dữ liệu chấm. Cách chia: lấy **mọi** mã người ngoài nhóm phát triển,
  trước mọi bước lọc theo tín hiệu hay nhãn (người bị loại sau đó không làm đổi fold của người
  khác); sắp theo điểm mã Unicode; hoán vị bằng `numpy.random.Generator(PCG64(seed_outer))`; người ở
  vị trí i (đếm từ 0) vào fold i mod 5, chỉ số fold 0–4. Aurora-BP chia riêng trong từng giao thức
  (chốt 2026-12-08: không gộp). Fold trong của fold ngoài k: tập người của bốn fold ngoài còn lại
  (trước lọc) chia thành 5 fold theo cùng cách, với seed_inner + k. Sau lọc, fold ngoài không còn
  người chấm được thì không cho dự đoán, fold trong như vậy không góp vào tiêu chí chọn α; không rút
  lại seed; báo số fold như vậy. Tập học thiếu người (thêm 2026-12-10): fold trong có tập học dưới
  N_train người không góp vào tiêu chí chọn α; fold ngoài có tập học dưới N_train người, hay không
  còn fold trong nào để chọn α, thì người của fold đó "không ước lượng được" trong phép phân tích đó
  (không có d_s; báo số người). N_train = 20 (chốt 2026-12-13). Chọn α của một fold ngoài cần đủ
  năm fold trong dùng được (tập học ≥ N_train người và có người kiểm); thiếu thì người của fold
  ngoài đó "không ước lượng được" như trên (thêm 2026-12-13: một fold trong còn lại không đủ để chọn
  α ổn định). Hai mô hình của cùng một phép
  so dùng cùng hàng, cùng mốc và cùng fold.
- **XGBoost (độ nhạy, chốt 2026-12-10):** cùng đầu vào như từng mô hình, cùng trọng số; tham số
  cố định của B3 (`configs/models/b3_pulsedb_v0.json`: 300 cây, độ sâu 4, tốc độ học 0,05, seed 42,
  `n_jobs` 1), không chỉnh, không dừng sớm. Chỉ cho PPG, PPG + ΔPAT và zero-change.
- **Seed (chốt 2026-12-10):** seed_dev = 20261208, seed_outer = 20261209, seed_inner = 20261210,
  seed_boot = 20261211; dùng chung cho hai bộ, ghi vào config khóa.

## 7. Ước lượng, khoảng tin cậy và giá trị p

- d_s, d⁰_s, dˢ_s tính trên dự đoán ngoài fold; θ là trung bình đều theo người.
- **Bootstrap theo người:** 10 000 lượt (chốt 2026-12-02), seed_boot; mỗi giao thức Aurora-BP rút
  riêng trên người của giao thức đó (chốt 2026-12-08: không gộp). Với mỗi tập người, rút một lần và
  dùng chung cho mọi phép so ghép cặp trên tập đó và cho cả hai đầu ra; tập người khác (RQ-B, tập đủ
  bốn kênh, mốc trung bình ba lượt) rút riêng trên tập của nó, cùng seed_boot. Cách rút (ghi rõ
  2026-12-22): n người của tập sắp theo điểm mã Unicode của mã, đánh số 0…n − 1; mỗi tập một bộ sinh
  mới `numpy.random.Generator(PCG64(seed_boot))`, gọi đúng một lần `integers(0, n, size=(10000, n))`;
  hàng thứ b của kết quả là các người của lượt rút b (như `rq1_sensitivity.draw_counts`). Kiểm sai lầm
  loại I (dưới đây) dùng đúng cách rút này.
- **CI chính (chốt 2026-12-10):** khoảng bao của bootstrap-t theo người và Student t
  trên d_s, như [SAP v1](sap_v1.md) mục 5; khoảng bao nằm dưới 0 chỉ khi cả hai cùng nằm dưới 0.
  Giữ để hai bài dùng cùng một cách tính và cùng code (`software/evaluation/mean_intervals.py`).
  Chưa biết số người sau lọc hay độ lệch của d_s, nên không giả định trước rằng hai khoảng gần
  trùng nhau. Mọi CI và mức sai lầm ở đây là xấp xỉ.
- **Không phân tầng (chốt 2026-12-08):** hai giao thức Aurora-BP không gộp nên không cần sai số
  chuẩn phân tầng; mọi phép rút và sai số chuẩn tính trên một tập người không phân tầng, như code
  hiện có (`cluster_draw`, `mean_intervals.interval`).
- **Giá trị p một phía (chốt 2026-12-10),** H₀: θ ≥ 0, H₁: θ < 0, với t = trung bình
  / sai số chuẩn:
  - p_t = F_{t, ν}(t), ν = n − 1;
  - p_bt = (1 + #{t*_b ≤ t}) / (B + 1), với t*_b = (trung bình*_b − trung bình) / sai số chuẩn*_b;
    hòa tính vào phía ≤. Lệch nhau không quá 10⁻⁹ × max(1; |t|) là hòa, vì cùng một giá trị tính theo hai
    đường có thể khác ở chữ số cuối (thêm 2026-12-24). Lượt rút có sai số chuẩn bằng 0 (mọi người được rút cùng một giá trị, nhận
    ra từ chính các giá trị chứ không từ phương sai tính ra): t*_b = 0 khi trung bình*_b bằng trung
    bình (sai khác trong mức làm tròn, tức n × 2⁻⁵² × giá trị tuyệt đối lớn nhất của d_s; ghi rõ
    2026-12-22), ngược lại t*_b mang dấu của hiệu đó với độ lớn bằng |t*| lớn
    nhất của các lượt khác cùng lần rút. Cùng quy tắc với CI (`mean_intervals.constant_draws`, sửa
    2026-12-10; trước đó t*_b = 0, kéo một lượt rút xa trung bình về giữa phân bố). Có lượt rút
    như vậy nằm xa trung bình mà không có t* khác 0 để thay (mọi lượt rút khác có t* = 0, như khi
    n = 2): p_bt và CI bootstrap-t không xác định, xử lý như mẫu gốc suy biến dưới đây (thêm
    2026-12-10);
  - mẫu gốc suy biến (sai số chuẩn bằng 0, như khi mọi d_s bằng nhau: mọi lượt rút trùng trung
    bình, t* = 0 hết và CI co về một điểm; hay n < 3, vì với n = 2 bootstrap-t không xác định như trên;
    sửa 2026-12-24): không có suy luận; báo trung bình, số người và trạng thái "suy biến", quy ước p = 1
    (không bác bỏ) để chạy Holm, cách đọc theo δ là "chưa kết luận" (thêm 2026-12-10);
  - p = max(p_t; p_bt).
  - **Quy tắc quyết định là giá trị p.** CI được báo ở mức tương ứng; cận trên của khoảng bao ở mức
    hai phía 1 − 2α nằm dưới 0 gần như đúng khi p ≤ α. Sát ngưỡng, hai cách có thể lệch nhau do
    bootstrap rời rạc và phân vị nội suy; khi đó theo p và ghi rõ.
- **Kiểm sai lầm loại I của cả quy trình (chốt 2026-12-10; thiết kế đăng ký ở Cổng B,
  chạy ở Cổng C, rồi ở n thật sau pha đếm, trước pha phân tích của lần mở nhãn):** 5-fold lồng với α
  chọn riêng cho từng mô hình, rồi p = max(p_t; p_bt), giao–hợp và Holm chưa được chứng minh giữ mức
  một phía 2,5 %. Kiểm bằng mô phỏng chạy đúng code đã khóa:
  - dữ liệu: đặc trưng lấy từ nhóm phát triển (rút lại người có hoàn lại, mỗi lần rút là một người
    mới), không từ người được chấm; BP₀, ΔBP, sai số cuff và phần dùng chung theo người và theo ngày
    đều sinh từ seed, không dùng nhãn thật. ΔBP = k × (phần tuyến tính theo biến static và bốn đặc
    trưng PPG + c × ΔPAT) + nhiễu; SBP và DBP tương quan ρ ∈ {0; 0,6}. Mỗi bộ (Aurora-BP, CAS-BP)
    kiểm riêng với nhóm phát triển của nó;
  - cỡ mẫu (sửa 2026-12-10): ở Cổng C chạy ở n_C (số người của tập chấm đếm ở lần chạy thử, trước
    quy tắc cuff hợp lệ, mục 2) và ở ⌈0,6 n_C⌉, để biết sớm mức có giữ không. Ở giao thức dao động
    kế, mỗi người chỉ có một ứng viên mốc nên n_C là cận trên của n thật. Khi có nhiều ứng viên
    (CAS-BP) thì không chắc: cuff không hợp lệ làm mốc chuyển sang ứng viên sau, và ứng viên này có
    thể cùng hướng ECG với hàng chấm trong khi ứng viên đầu thì không (sửa 2026-12-23). Lần quyết
    định chạy ở n thật, với mọi n: pha đếm của lần mở nhãn (mục 2) chỉ xuất số
    người và số hàng chấm theo người (file đếm, mục 2); code đã khóa chạy lại đặt biên và phép kiểm ở
    đúng cấu trúc đó (cách chia fold và quy tắc N_train, mục 6) với các bộ seed đã khóa, không dùng
    nhãn thật. Mức
    quyết định (α, hay α′ theo quy tắc dưới đây) ghi vào một file; SHA-256 của file đăng OSF trước
    pha phân tích, và pha phân tích chỉ đọc mức từ file đó;
  - đại lượng kiểm (sửa 2026-12-10): cỡ của từng phép kiểm thành phần tại biên của nó, đọc riêng SBP
    và DBP: tỷ lệ p_d ≤ a khi θ = 0 (kịch bản 1) và tỷ lệ p_d⁰ ≤ a khi θ⁰ = 0 (kịch bản 2), ghi ở
    a = α / 2 và a = α. Gọi s_j(a) là tỷ lệ lớn hơn của hai thành phần của đầu ra j. Một đầu ra có
    H₀ đúng chỉ được tuyên bố khi thành phần có H₀ đúng của nó cho p ≤ α (giao–hợp lấy max), và ở
    bước 1 của Holm chỉ khi p ≤ α / 2. Vì vậy, bất kể thành phần kia và đầu ra kia ra sao: chỉ một
    đầu ra có H₀ đúng thì xác suất tuyên bố sai ≤ s_j(α); cả hai có H₀ đúng thì cần một p ≤ α / 2
    ở bước 1, nên xác suất đó ≤ s_SBP(α / 2) + s_DBP(α / 2). Phép rút gọn này đúng với mọi tổ hợp
    (một đầu ra ở biên của θ hay của θ⁰, đầu ra kia có hay không có hiệu ứng) **nếu** s_j(a) là cỡ
    lớn nhất của thành phần trên cả miền H₀ của nó (sửa 2026-12-10). Mô phỏng chỉ đo cỡ ở các cấu
    hình đã chạy: biên của từng kịch bản theo mô hình sinh, ở các ρ và n đã chạy. Cỡ lớn nhất nằm ở
    biên là giả định (tỷ lệ bác bỏ giảm khi θ hay θ⁰ tăng, cả ở phía H₁ lẫn phía H₀; ghi rõ
    2026-12-22), thường gặp ở phép kiểm một phía của trung bình nhưng chưa được chứng minh cho quy
    trình chọn α trong CV; đổi c hay k cũng đổi phân bố sai số và mô hình được chọn. Vì vậy kết quả
    là bằng chứng ở các cấu hình đã chạy, không phải chứng minh cho mọi cấu hình của H₀, và bài viết
    nói đúng như vậy. Để kiểm phần nào giả định đó, báo thêm tỷ lệ bác bỏ của từng thành phần ở c =
    0 (kịch bản 1: ΔPAT không mang tín hiệu) và k = 0 (kịch bản 2: ΔBP chỉ là nhiễu), thường là hai
    điểm sâu về phía H₀ của mô hình sinh, ở n_C và ρ = 0, 2 000 lượt; tỷ lệ ở đó cao hơn ở biên quá
    hai sai số chuẩn Monte Carlo của hiệu thì ghi vào bảng sai lệch và nêu trong bài. Kiểm này dùng bộ
    seed kiểm, ở a = α / 2 và a = α; mỗi lượt có cùng số ngẫu nhiên với lượt ở biên nên hiệu tính theo
    cặp từng lượt, sai số chuẩn là SD (ddof 1) của hiệu chia căn số lượt (ghi rõ 2026-12-23). Báo thêm
    tỷ lệ tuyên bố sai của cả quy trình ở hai kịch bản: cả hai đầu ra cùng ở biên của kịch bản đó, một
    lượt tính là tuyên bố sai khi có ít nhất một đầu ra được tuyên bố sau giao–hợp và Holm (ghi rõ
    2026-12-23);
  - đặt biên (sửa 2026-12-10): kịch bản 1 chỉnh c với k = 1; kịch bản 2 chỉnh k với c giữ ở giá trị
    của kịch bản 1; riêng từng đầu ra. c = 0 không làm θ bằng 0 (thêm một đặc trưng không mang tín
    hiệu thường làm sai số ngoài mẫu tăng nhẹ). Trên bộ seed tìm biên, θ (hay θ⁰) là kỳ vọng của
    trung bình d_s (hay d⁰_s) qua các lần sinh dữ liệu, ước lượng bằng Monte Carlo ở mỗi điểm của một
    lưới cố định. Chọn điểm đầu tiên, đi từ phía H₀ sang phía H₁, mà cận trên **một phía** 95 %
    Monte Carlo của θ (hay θ⁰) ≤ 0, theo các bước ở "lưới và tìm biên" dưới đây (sửa 2026-12-22).
    Cách này nhằm đặt kịch bản ở biên hay hơi về phía H₁, nơi, theo giả định đơn điệu ở trên, tỷ lệ
    bác bỏ không thấp hơn ở biên thật. Cận tính riêng từng điểm, nên đây không phải bảo đảm 95 % cho
    điểm được chọn; điểm đó nếu còn ở phía H₀ thì chỉ lệch cỡ sai số chuẩn Monte Carlo (2 000 lượt:
    khoảng 0,02 SD của một lượt, tức tỷ lệ bác bỏ thấp hơn khoảng 0,1 điểm phần trăm). Không kẹp
    được biên theo các bước đó thì ghi vào bảng sai lệch và RQ-A chỉ báo mô tả. Báo θ̂, θ̂⁰ và sai
    số chuẩn Monte Carlo của mọi kịch bản;
  - tiêu chí: 2 000 lượt cho mỗi kịch bản, ρ và n (sai số Monte Carlo khoảng 0,35 điểm phần trăm
    quanh 2,5 %). Cận trên là cận **một phía** 95 % Clopper–Pearson (phân vị 0,95 của Beta(x + 1;
    2 000 − x), x là số lượt bác bỏ; x = 2 000 thì cận bằng 1; sửa 2026-12-10, bản trước không nói
    một hay hai phía). Đạt khi, ở mọi ρ của lần quyết định (n thật; hai lần ở Cổng C áp cùng tiêu
    chí, chỉ để báo trước):
    (a) với từng đầu ra, cận trên của s_j(α) ≤ 3,75 %, tức x ≤ 60 (ước lượng ≤ 3,0 %);
    (b) tổng hai cận trên của s_SBP(α / 2) và s_DBP(α / 2) ≤ 3,75 % (ví dụ cả hai x ≤ 27, ước lượng
    ≤ 1,35 %). Trần 3,75 % là dung sai của phép kiểm mô phỏng, không phải mức quyết định: mức danh
    nghĩa vẫn là 2,5 %, trần chỉ bắt lạm phát rõ;
  - không đạt: mức quyết định đổi thành α′, giá trị lớn nhất trên lưới {2,25; 2,0; 1,75; 1,5; 1,25;
    1,0} % mà theo ước lượng điểm s_j(α′) ≤ 2,5 % với từng đầu ra và s_SBP(α′ / 2) + s_DBP(α′ / 2)
    ≤ 2,5 %, ở mọi ρ của lần quyết định (tính lại trên các giá trị p đã lưu, không chạy thêm), rồi
    xác nhận α′ trên bộ seed độc lập bằng tiêu chí (a), (b) với α′ thay α; Holm dùng α′ / 2 rồi α′.
    Ước lượng điểm và chọn α′ dùng bộ seed kiểm; xác nhận chạy **một lần**, cho α′ đã chọn (sửa
    2026-12-20). Không α′ nào đạt trên bộ seed kiểm, hay α′ đã chọn trượt xác nhận (không thử α′ nhỏ
    hơn), thì RQ-A của bộ đó chỉ báo mô tả, không tuyên bố, ghi vào bảng sai lệch;
  - ba bộ seed (tìm biên, kiểm, xác nhận), lưới c, k và α′, bước lưới và tiêu chí khóa ở Cổng B; kết
    quả ở n_C và ⌈0,6 n_C⌉ đăng OSF ở Cổng C, kết quả ở n thật và mức quyết định đăng trước pha phân
    tích (sửa 2026-12-10). Ở n thật **luôn** chạy cả bộ seed kiểm và bộ seed xác nhận, kể cả khi mức
    danh nghĩa đạt, và lưu số lượt bác bỏ x của từng thành phần ở mọi a ∈ {2,5 %; 1,25 %} và a ∈ {α′;
    α′ / 2} với mọi α′ của lưới, cho cả hai bộ seed (sửa 2026-12-17). Nhờ vậy họ lặp lại (mục 8) tính
    được trên giá trị đã lưu mà không chạy thêm.
  - **Giá trị đăng ký (chốt 2026-12-13; giả định, không có dữ liệu người):**
    - seed: tìm biên 20261214, kiểm 20261215, xác nhận 20261216. Lượt r (đếm từ 0) dùng luồng con
      `Generator(PCG64(SeedSequence(seed, spawn_key=(d, i, n, r))))` của `numpy.random`, với d = 0
      cho Aurora-BP dao động kế, 1 cho CAS-BP; i = 0 khi ρ = 0, 1 khi ρ = 0,6; n là số người mô
      phỏng (ở n thật là `n_subjects` của file mức quyết định, mục 2; ghi rõ 2026-12-22). Luồng này
      **dùng lại ở mọi điểm lưới** và ở cả hai kịch bản (cùng số ngẫu nhiên giữa các điểm); SBP và
      DBP sinh chung trong một luồng, nên ρ giữ đúng;
    - thứ tự rút trong một luồng (chốt 2026-12-22): người mô phỏng sắp theo điểm mã Unicode của mã
      (ở Cổng C mã là số thứ tự từ 0, viết cùng số chữ số), hàng trong người theo ngày rồi lượt;
      người nguồn sắp theo mã, hàng nguồn theo ngày rồi lượt. Người không có hàng nào thì không rút.
      Rút lần lượt các mảng sau, mỗi mảng đúng một lần gọi:
      1. chỉ số người nguồn: `integers(0, S, size=m)`, S là số người nguồn, m là số người có hàng;
      2. chỉ số hàng nguồn (chỉ ở n thật): `integers(0, high)`, `high` là mảng số hàng nguồn rút
         được của từng hàng đích;
      3. BP₀ thật: một dòng mỗi người;
      4. phần riêng của người: một dòng mỗi người;
      5. phần riêng của ngày (chỉ CAS-BP): một dòng mỗi ngày sau có hàng;
      6. sai số đo: một dòng mỗi lần cuff vật lý, theo thời gian, mốc trước; lần cuff dùng chung chỉ
         có một dòng.

      Mảng 3 tới 6 là `standard_normal((số dòng, 2))`, cột đầu là z₁, cột sau là z₂; SBP dùng z₁,
      DBP dùng ρ z₁ + √(1 − ρ²) z₂;
    - người mô phỏng (sửa 2026-12-17): *tập nguồn* của một bộ (Aurora-BP: từng giao thức) là những
      người phát triển, phần chỉnh và phần giữ lại gộp lại, có mốc với tín hiệu dùng được và ít nhất
      một hàng cùng loại với tập chấm có tín hiệu dùng được. Tập nguồn xét **chỉ theo tín hiệu**,
      với cấu hình đã chọn; cuff của người phát triển không đọc. Tập nguồn rỗng, hay không người mô
      phỏng nào ước lượng được theo fold và N_train của mục 6 (`no_estimable_subjects`, thêm
      2026-12-22), thì không chạy được kiểm sai lầm loại I, RQ-A của bộ đó chỉ báo mô tả. Mỗi người
      mô phỏng nhận một người nguồn rút đều có hoàn lại, với **mã mới, BP₀ mới, hiệu ứng người/ngày
      mới và nhiễu mới**; đặc trưng của mốc lấy từ mốc của người nguồn. Kết quả là mức có điều kiện
      trên các kiểu đặc trưng của tập nguồn; báo số người nguồn khác nhau và chạy lại điểm biên khi
      bỏ người nguồn có nhiều hàng nhất (bằng nhau thì bỏ mã nhỏ nhất theo điểm mã Unicode; cùng bộ
      seed tìm biên và cùng số lượt; tập nguồn chỉ có một người thì ghi `null`; ghi rõ 2026-12-22).
      Cấu trúc hàng:
      - ở Cổng C (chưa có cấu trúc theo người): n_C người mô phỏng, mỗi người mang đúng các hàng có
        tín hiệu dùng được của người nguồn (số lần khám, số hàng mỗi ngày, đặc trưng, biến thời
        gian);
      - ở n thật: cấu trúc lấy từ file đếm (mục 2). Mỗi mã trong file là một người mô phỏng với đúng
        fold ngoài và số hàng từng ngày của mã đó (CAS-BP kèm cấu trúc cuff dùng chung); người có mọi
        số đếm bằng 0 vẫn giữ để chia fold trong và không nhận người nguồn. Mỗi hàng cần có lấy đặc
        trưng từ một hàng có tín hiệu dùng được của người nguồn, rút đều có hoàn lại (CAS-BP: trong
        các hàng cùng vị trí ngày; không có thì trong mọi hàng của người nguồn). Biến thời gian là
        của hàng đích: CAS-BP lấy số ngày danh định của vị trí (7, 14, 21); Aurora-BP chỉ có một vị
        trí (lần quay lại) nên lấy số ngày thực của hàng nguồn. Giả định nêu trong bài: đặc trưng
        không phụ thuộc số hàng của người;
    - z hóa cho bộ sinh (ghi rõ 2026-12-22): biến thời gian, bốn đặc trưng PPG và ΔPAT đều trừ trung
      bình rồi chia SD (ddof 0, không trọng số), tính trên mọi hàng của tập nguồn; cột có SD bằng 0 thì
      z = 0. Biến thời gian của hàng đích dùng cùng trung bình và SD đó. Khi chạy lại điểm biên mà bỏ
      người nguồn có nhiều hàng nhất, trung bình và SD tính lại trên các người nguồn còn lại (ghi rõ
      2026-12-23). Ridge vẫn z hóa lại trong từng fold (mục 6);
    - nhãn: BP₀ thật SBP ~ N(125; 15²), DBP ~ N(78; 10²). ΔBP thật = k × (biến thời gian + tổng bốn
      đặc trưng PPG + c × ΔPAT) + γ × (BP₀ thật − trung bình)/SD + phần riêng của người N(0; 4²) cho
      SBP, N(0; 3²) cho DBP (CAS-BP thêm phần riêng của ngày N(0; 3²), N(0; 2²)). Mỗi hệ số của từng
      đặc trưng là 1 mmHg trên một SD (chủ ý theo từng hệ số, không theo tổng); báo SD của tổng bốn
      đặc trưng và R² khi hồi quy ΔPAT lên bốn đặc trưng cùng biến thời gian, vì biên của θ phụ thuộc
      phần ΔPAT còn lại. Mỗi lần cuff vật lý (cả mốc) có sai số đo N(0; 5²), N(0; 4²), sinh một lần và
      dùng lại ở mọi hàng chia cùng lần cuff đó (CAS-BP, mục 3.3). ρ áp chung cho mọi thành phần ngẫu
      nhiên của cặp SBP–DBP;
    - γ khử thông tin của mốc quan sát về thay đổi quan sát khi k = 0. Gọi E₀, E_j là sai số của nhãn
      mốc và của nhãn hàng chấm (trung bình các lần cuff tạo nên nhãn, theo cấu trúc nhãn của bộ ở
      mục 3). Khi k = 0, Cov(mốc quan sát, thay đổi quan sát) = γ × SD(BP₀) − Var(E₀) + Cov(E₀, E_j), nên
      mô hình có BP₀ thắng "không đổi" chỉ nhờ hồi quy về trung bình. γ = [Var(E₀) − Cov(E₀, E_j)] /
      SD(BP₀) làm Cov bằng 0, tính riêng mỗi bộ, đầu ra và loại hàng: nhãn một lần cuff độc lập (SBP
      25/15 ≈ 1,67; DBP 16/10 = 1,6 mmHg trên một SD); nhãn trung bình hai lần cuff độc lập, khác ngày
      (CAS-BP: SBP 12,5/15 ≈ 0,83; DBP 8/10 = 0,80); hàng chia lần cuff với mốc thì trừ thêm phần
      chung. Với γ đó và nhiễu Gauss độc lập với hồ sơ nguồn, biến thời gian và đặc trưng không dự báo
      được thay đổi khi k = 0, nên k = 0 là H₀ của θ⁰ đúng nghĩa ("không có thông tin dự báo"); chi
      phí ước lượng của Ridge làm θ⁰ ở đó dương;
    - lưới và tìm biên (viết lại 2026-12-22): hai lượt quét một chiều như ở trên (kịch bản 1 chỉnh c
      với k = 1, kịch bản 2 chỉnh k); c, k ≥ 0 (k âm chỉ đảo dấu tín hiệu, Ridge học được cả hai dấu).
      Mỗi điểm lưới chạy 2 000 lượt. θ̂ (hay θ̂⁰) là trung bình qua các lượt của trung bình d_s (hay
      d⁰_s); SE là SD (ddof 1) của các lượt chia căn số lượt; hai cận là θ̂ ± 1,645 × SE, mỗi cận là cận
      **một phía** 95 % của riêng điểm đó. Các bước, riêng từng đầu ra và từng ρ:
      1. *lưới thô:* c ∈ {0; 0,5; …; 3}, k ∈ {0; 0,25; …; 1,5};
      2. *điểm U:* điểm thô đầu tiên, đi từ 0, có cận trên ≤ 0. Không có thì mở rộng lưới một lần (nhân
         đôi đầu trên, cùng bước) rồi tìm lại. Vẫn không có thì "chưa kẹp được biên": ghi bảng sai lệch,
         RQ-A chỉ báo mô tả, không chạy tiếp;
      3. *điểm L:* điểm thô gần U nhất, nằm trước U, có cận dưới > 0. Không có điểm như vậy thì L = 0 và
         báo rõ;
      4. *lưới tinh:* từ L tới U, kể cả hai đầu, bước 0,1 (c) hay 0,05 (k). Biên là điểm tinh đầu tiên,
         đi từ L, có cận trên ≤ 0; luôn có, vì U là một điểm tinh. Điểm tinh trùng một điểm thô thì
         giữ số của điểm thô: chạy lại cho đúng các số đó (ghi rõ 2026-12-23).

      Kịch bản 2 cần biên c của kịch bản 1, nên chỉ chạy khi cả bốn biên của kịch bản 1 (hai ρ, hai đầu
      ra) đều kẹp được (ghi rõ 2026-12-23).
      θ̂ đổi dấu nhiều lần dọc lưới thì vẫn theo các bước trên, báo số lần đổi dấu. Số lần đó đếm trên
      mọi điểm đã chạy, xếp theo giá trị, bỏ qua điểm có θ̂ đúng bằng 0 (ghi rõ 2026-12-23).
      *Lý do 2 000 lượt:* bản trước chạy 200 lượt và dừng khi SE ≤ 0,05 mmHg, nhưng SD của trung bình d_s
      (hay d⁰_s) giữa các lượt chỉ khoảng 0,02–0,10 mmHg, nên 200 lượt luôn đạt. Ít lượt thì điểm được
      chọn lệch về phía H₁ khoảng 1,645/√R lần SD đó: phép kiểm đúng mức 2,5 % sẽ bác bỏ khoảng 3,3 % ở
      đó khi R = 200 và 2,7 % khi R = 2 000, trong khi tiêu chí (a) chỉ cho ≤ 3,0 %. Thử trên đặc trưng
      sinh ngẫu nhiên (không dùng dữ liệu của bộ nào): biên tìm bằng 200 lượt cho x > 60 ở 3 trong 8
      trường hợp, bằng 2 000 lượt thì không có trường hợp nào (x từ 36 tới 54).
      *Khi không có L:* bản trước coi đó là "chưa kẹp được biên". Nhưng khi ΔPAT gần như suy ra được
      từ bốn đặc trưng PPG, θ ở c = 0 có thể đã xấp xỉ 0 hay âm nhẹ, và RQ-A sẽ mất phép kiểm vì một
      lý do không liên quan tới sai lầm loại I. Điểm được chọn khi đó có thể nằm hẳn ở phía H₁. Theo
      giả định đơn điệu ở trên, tỷ lệ bác bỏ ở đó không thấp hơn ở biên, nên phép kiểm chỉ khó đạt
      hơn. Bài ghi rõ giả định này, và rằng bộ sinh không có điểm nào chắc chắn thuộc H₀ nên cỡ tại
      θ = 0 chưa được kiểm trực tiếp;
    - tính toán: giữ nguyên CV lồng, 2 000 lượt kiểm độc lập ở mỗi biên và 10 000 bootstrap khi tính
      p; chạy thử thời gian trên một điểm trước Cổng C, ghi vào nhật ký chạy.
      Cài đặt (2026-12-23): `software/evaluation/paper1_simulation.py` (bộ sinh, các lượt chạy),
      `paper1_boundary.py` (các bước tìm biên, dùng chung với phép kiểm file mức quyết định),
      `paper1_size_runs.py` (tập nguồn, báo cáo Cổng C, file mức quyết định) và
      `scripts/paper1_size_check.py`; test so bộ sinh với một bản viết lại từng câu của mục này bằng
      vòng lặp. Thử trên tín hiệu tổng hợp ở 501 người, 12 tiến trình, một ρ: lưới thô của c mất 11 giây,
      một lần kiểm ở hai biên mất 27 giây;
    - đọc kết quả (sửa 2026-12-22): các mức sai số và hệ số ở đây là giả định. Chúng đổi vị trí biên, độ
      mạnh của phép kiểm, và có thể đổi cả tỷ lệ bác bỏ tại biên. Mô phỏng chỉ kiểm mức tại các biên
      tìm được với đúng các giá trị này, theo giới hạn đã nêu ở "đại lượng kiểm".
- **Khả năng phát hiện theo tỷ lệ giữ cặp (chốt 2026-12-17; thiết kế khóa ở Cổng B, kết quả đăng OSF
  ở Cổng C cùng kiểm sai lầm loại I; chỉ báo, không đổi quy tắc nào, không là điều kiện đi tiếp):**
  - bộ và tập: Aurora-BP, giao thức dao động kế, tập chấm chính. Tỷ lệ giữ f là tỷ lệ người có cặp
    mốc–hàng chấm dùng được (cuff hợp lệ và tín hiệu dùng được) trên mẫu số. Mẫu số chính: 501 người
    có cặp theo cấu trúc file, ngoài nhóm phát triển ([kế hoạch bài 1](../plans/PAPER1_PUBLIC_DATA_16W.md)
    mục 7.4). Kịch bản phụ: 224 người qua `optical_quality` ≥ 0,65. Cả hai mẫu số trừ thêm người mất
    theo quy tắc lần cuff đo lại (mục 3.2); quy tắc đó không loại hàng nào (kiểm 2026-12-17) nên hai
    mẫu số giữ nguyên (ghi rõ 2026-12-23). Lưới f ∈ {0,5; 0,6; 0,7; 0,8; 0,9}, n = ⌊f × mẫu số⌋;
  - bộ sinh, code, cách chia fold và quy tắc N_train như kiểm sai lầm loại I ở trên (người mô phỏng
    theo cách của Cổng C); ρ ∈ {0; 0,6};
  - kịch bản hiệu ứng: c và k dùng cùng một giá trị cho cả SBP và DBP trong một ô, nên xác suất qua
    Holm của đầu ra này tính với đầu ra kia ở cùng hệ số. Kịch bản 1: k = 1, c trên lưới thô của mục
    7; kịch bản 2: c giữ ở giá trị biên của kịch bản 1 tìm ở n_C trong kiểm sai lầm loại I (riêng
    từng đầu ra; hai đầu ra khác giá trị thì dùng giá trị lớn hơn cho cả hai), k trên lưới thô. Lưới
    thô ở đây không mở rộng. Ở ρ nào chưa kẹp được biên c của cả hai đầu ra thì không chạy kịch bản
    2; biên k không dùng ở đây nên không xét (sửa 2026-12-23).
    Ở mỗi ô báo θ̂, θ̂⁰ của từng đầu ra và sai số chuẩn Monte Carlo;
  - đọc lực: riêng từng đầu ra, từng kịch bản và từng ρ, nội suy tuyến tính xác suất tuyên bố theo
    θ̂ của đầu ra đó (kịch bản 1) hay theo θ̂⁰ (kịch bản 2), tại θ = −δ và θ = −2δ (δ ở mục 9; θ⁰
    cùng các giá trị ở kịch bản 2). Đoạn nội suy là cặp điểm lưới liền kề đầu tiên, theo chiều tăng
    của c (hay k), mà giá trị đích nằm giữa hai θ̂ (kể cả bằng một đầu); không có cặp nào như vậy thì
    báo "ngoài lưới";
  - đại lượng: xác suất tuyên bố đầu ra j sau toàn bộ quy trình (p = max(p_t; p_bt), giao–hợp, Holm)
    ở mức danh nghĩa 2,5 %, và ở α′ nếu kiểm sai lầm loại I ở n_C đổi mức;
  - 500 lượt mỗi ô (khoảng 95 % Monte Carlo khoảng ±4,4 điểm phần trăm ở lực 50 %), seed_power =
    20261217, luồng con như mục này;
  - báo thêm f_signal trên nhóm phát triển với cấu hình đã chọn: tỷ lệ người có cặp mốc–hàng chấm
    có tín hiệu dùng được, mẫu số là người phát triển của giao thức có cặp theo cấu trúc file (phần
    chỉnh và phần giữ lại gộp lại; khoảng bootstrap 95 % lấy cụm theo người: cách rút ở đầu mục này,
    phân vị 2,5 % và 97,5 % của tỷ lệ; ghi rõ 2026-12-23). f_signal không gồm
    phần mất do cuff, vì cuff còn che; phần đó chỉ biết sau khi mở nhãn.
- **Độ nhạy:** CI percentile, BCa, bootstrap-t riêng, Student t riêng.
- **Giới hạn (chốt 2026-12-02):** bootstrap trên dự đoán ngoài fold đã cố định coi d_s của các người
  là độc lập và không phản ánh biến thiên do các tập train chồng lấp; ghi trong bài.

## 8. Đa kiểm định và quy tắc kết luận (chốt 2026-12-02)

- **Riêng từng bộ.** Kết luận chính cho một đầu ra cần PPG + ΔPAT tốt hơn PPG **và** tốt hơn
  zero-change (kiểm định giao–hợp, như [SAP v1](sap_v1.md) mục 6, phương án A):
  p_IU = max(p_d; p_d⁰).
- **Holm giữa SBP và DBP** trên p_IU, mức một phía chung 2,5 %: p nhỏ hơn ≤ 1,25 % thì tuyên bố đầu
  ra đó rồi xét đầu ra kia ở 2,5 %; không thì dừng. Tương ứng xấp xỉ với các bước CI 97,5 % rồi
  95 % của SAP v1; sát ngưỡng thì theo p (mục 7). Bảng báo CI ở mức thật đã dùng: Holm dừng ở bước 1
  thì cả hai đầu ra báo CI 97,5 %; giao thức nghe tim và bộ chỉ báo mô tả (dưới đây) báo CI 95 % (sửa
  2026-12-10, 2026-12-22). Hai p_IU bằng nhau, như khi cả hai đều ở mức nhỏ nhất 1 / 10 001 của p_bt, thì
  không đầu ra nào đứng trước: tuyên bố không đổi, cả hai đầu ra báo CI 97,5 % (thêm 2026-12-24). Khi
  kiểm sai lầm loại I đổi mức thành α′ (mục 7), các mức của Holm đổi theo; CI mô tả vẫn là 95 %.
- **Aurora-BP (chốt 2026-12-08):** họ kiểm định của Aurora-BP là giao thức dao động kế; p_IU,Aurora
  là p_IU của giao thức này. Giao thức nghe tim không vào họ nào.
- **Lặp lại ở cả hai bộ** cho một đầu ra: p_lặp = max(p_IU,Aurora; p_IU,CAS), dùng p_IU **trước**
  Holm của từng bộ, rồi Holm trên hai đầu ra như trên. Phép này chỉ dùng hai giá trị p tổng hợp của
  hai phân tích riêng, không ghép dữ liệu; nó chỉ được làm khi Ban truy cập CAS-BP chấp thuận việc
  báo hai kết quả cạnh nhau (đề cương mục 4.6) **và** xác nhận đích danh phép p_lặp (mục 1, điểm 3;
  sửa 2026-12-10: chấp thuận báo cạnh nhau thôi chưa đủ). Không được chấp thuận việc báo cạnh nhau
  thì CAS-BP sang bài riêng; không được xác nhận p_lặp thì hai kết quả chỉ đặt cạnh nhau. Cả hai
  trường hợp đều không có tuyên bố lặp lại. Mức của họ lặp lại (thêm 2026-12-10): α_lặp là mức nhỏ
  hơn trong hai mức quyết định của hai bộ sau kiểm sai lầm loại I (mục 7; 2,5 % khi cả hai giữ
  nguyên), Holm dùng α_lặp / 2 rồi α_lặp; một bộ chỉ báo mô tả thì không có tuyên bố lặp lại.
  Kiểm sai lầm loại I của họ này (thêm 2026-12-10): tuyên bố lặp lại sai cho đầu ra j cần p_IU của
  bộ có H₀ đúng ≤ ngưỡng, nên dùng S_j(a), cận trên Clopper–Pearson lớn nhất của s_j(a) (mục 7)
  qua hai bộ và mọi ρ ở n thật; mỗi bộ lấy bộ seed đã quyết định mức của nó, tức bộ seed kiểm khi
  `nominal`, bộ seed xác nhận khi `alpha_prime` (ghi rõ 2026-12-22). Tiêu chí (a) giữ sẵn vì α_lặp không
  lớn hơn mức của bộ nào; (b) phải kiểm lại với S thay s: S_SBP(α_lặp / 2) + S_DBP(α_lặp / 2) ≤ 3,75 %.
  Hai bộ có thể cùng đạt (b) mà SBP cao ở bộ này, DBP cao ở bộ kia: cận 2,8 % và 0,7 % ở một bộ,
  đổi chỗ ở bộ kia, cho tổng 5,6 % ở họ lặp lại. Không đạt thì α_lặp hạ xuống giá trị lớn nhất của
  lưới α′ (mục 7), nhỏ hơn α_lặp ban đầu, mà đạt cả hai điều kiện ước lượng điểm của mục 7 trên bộ
  seed kiểm, với s_j là giá trị lớn nhất qua hai bộ và mọi ρ; rồi xác nhận **một lần** bằng (a) và (b),
  với S thay s, trên bộ seed xác nhận của hai bộ. Tính trên số lượt bác bỏ đã lưu ở mọi mức của lưới
  (mục 7, bộ seed xác nhận luôn chạy ở n thật; sửa 2026-12-17), không chạy thêm. Không giá trị nào của
  lưới đạt, hay trượt xác nhận (không thử giá trị nhỏ hơn), thì không tuyên bố lặp lại và hai kết quả
  chỉ đặt cạnh nhau; kết luận riêng của từng bộ không đổi (chốt 2026-12-22).
- **Chỉ báo mô tả (chốt 2026-12-22).** Áp cho giao thức nghe tim, và cho một bộ khi không đạt tiêu chí
  kỹ thuật (mục 5) hay khi file mức quyết định ghi `descriptive_only` (mục 7):
  - báo mọi ước lượng đã định trước (mục 4) kèm CI 95 % hai phía, số người và số hàng; cách đọc theo
    δ (mục 9) chỉ là phân loại mô tả. Phép so không có người ước lượng được hay có mẫu suy biến (mục
    6, 7) thì báo số người và trạng thái, không có CI;
  - không báo giá trị p và không chạy Holm, kể cả ở endpoint 4; endpoint 7 và 8 chỉ báo ước lượng và
    CI, không có quyết định;
  - không có tuyên bố cho bộ đó và không có tuyên bố lặp lại. Một bộ bị hạ xuống mô tả thì lý do ghi ở
    phần kết quả và ở bảng sai lệch.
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
  cuff liền nhau cùng điều kiện). Cặp của Aurora-BP (chốt 2026-12-08): giao thức dao động kế dùng
  `Supine 1` và `Supine 2` (liền nhau, cách khoảng 2 phút); giao thức nghe tim dùng hai phép đo ngồi
  liền nhau của lần khám đầu. Trước khi báo phải kiểm hai phép đo đúng là liền nhau theo thời gian
  và cùng điều kiện; ghi rõ σ_rep gồm cả biến đổi sinh lý ngắn hạn. Chênh cuff trước–sau của CAS-BP
  không dùng làm σ_rep vì chứa cả biến đổi trong lượt.
- **Cách đọc** trên CI của θ ở mức thật của mục 8, ký hiệu [L; U], như SAP v1 mục 7 (bảy nhóm, sửa
  2026-12-10):
  1. U < −δ: thêm ΔPAT giảm sai số ít nhất δ;
  2. L < −δ ≤ U < 0: có lợi, chưa chắc đạt δ;
  3. −δ ≤ L và U < 0: có lợi, không quá δ;
  4. −δ ≤ L ≤ 0 ≤ U ≤ δ: tương đương trong phạm vi δ; chỉ nhóm này là kết quả âm tính có thông tin;
  5. L > 0 và U ≤ δ: sai số tăng, không quá δ;
  6. L > 0 và U > δ: sai số tăng;
  7. còn lại: chưa kết luận; không viết "PAT không giúp".

  Nhóm 3, 4, 5 hợp lại là "CI nằm trong ±δ", nghĩa của nhóm "tương đương" trước 2026-12-10; báo kèm
  dấu của CI và việc CI có chứa 0. Bản trước gọi cả CI nằm hẳn dưới hay hẳn trên 0 là "âm tính có
  thông tin"; tách ra để không đọc một lợi ích hay một thiệt hại đã thấy thành "tương đương". Code:
  `software/evaluation/rq1_sensitivity.reading`. Mẫu gốc suy biến (mục 7) đọc là "chưa kết luận".

  CI ở mức của Holm không phải CI đồng thời cho các phát biểu tại ±δ, nên cách đọc theo δ là cách
  phân loại mô tả đi kèm kết luận chính, không phải một kiểm định có kiểm soát sai lầm chung (như SAP
  v1 mục 6).
- **Dùng dˢ khi viết bài (chốt 2026-12-10):** chỉ viết rằng mô hình theo được thay đổi
  huyết áp vượt mức đoán từ BP₀ và thời gian khi CI của θˢ nằm hẳn dưới 0. Không thì viết "chưa vượt
  được baseline static"; không viết rằng tín hiệu không có ích, vì CI chứa 0 không chứng minh điều đó.

## 10. Dữ liệu thiếu

- Không điền giá trị thiếu. Mọi so sánh trên tập chấm chung (mục 4.1).
- Báo theo từng bộ: số người và số hàng mất ở từng bước (cuff không hợp lệ, không có file sóng,
  không tính được đặc trưng PPG, không tính được ΔPAT, mốc phải thay, người không còn hàng chấm).
- **Cách đếm (chốt 2026-12-24).** Mỗi hàng tính một lần, ở bước đầu tiên nó không đạt, theo thứ tự cố
  định: cấu trúc file, thứ tự thời gian, cuff, file sóng, cửa sổ tín hiệu, bốn đặc trưng PPG, PAT,
  hướng ECG. Mỗi người bị mất tính một lần, ở bước xa nhất mà một hàng của họ tới được. "Mốc phải thay"
  là khi mốc không phải phép đo đầu tiên theo thứ tự ở mục 3.2. Hàng ở lần quay lại của người không có
  mốc đếm riêng.
- Việc mất ΔPAT có thể liên quan tới huyết áp (ví dụ tưới máu kém); kết quả chỉ áp cho các hàng tính
  được ΔPAT. Endpoint 9 cho biết mô hình PPG trên các hàng bị loại.

## 11. Báo cáo

- Sơ đồ luồng người và hàng cho từng bộ.
- Bảng mô tả: tuổi, giới, BMI (Aurora-BP tính từ chiều cao và cân nặng), tình trạng tăng huyết áp và
  thuốc tim mạch (Aurora-BP), giao thức; chỉ mô tả, không dùng để loại hay chia nhóm. Người trong tập
  chấm đặt cạnh người ngoài tập chấm (không kể nhóm phát triển); với người trong tập chấm thêm BP₀,
  ΔBP, PAT, ΔPAT và số ngày. Giá trị không có trong tài liệu của bộ dữ liệu tính là thiếu (chốt
  2026-12-24).
- Bảng chính: θ, θ⁰, θˢ với CI ở mức thật, cách đọc theo δ, MAE tuyệt đối từng mô hình; Aurora-BP
  có dòng dao động kế (xác nhận) và dòng nghe tim (mô tả) đặt cạnh nhau, mỗi dòng kèm số người.
- Hình: phân bố d_s (tổng hợp, không kèm mã người); CAS-BP thêm d theo ngày. Biểu đồ cột, hai giao
  thức của Aurora-BP chung cách chia cột; kèm trung bình, CI và dải ±δ (chốt 2026-12-24).
- Bảng sai lệch so với SAP, kèm lý do. Dòng tự sinh (chốt 2026-12-24): bộ chỉ được mô tả theo mục 7 và
  8; lần đếm, lần mở nhãn phân tích hay lần dừng vì đếm lệch trước đó, đọc từ nhật ký. Dòng ghi tay
  nằm ở một file riêng (`paper1-deviations-v1`: ngày, mục, việc, lý do), không có mã người.
- Đầu ra của pha phân tích (chốt 2026-12-24): báo cáo, bảng và hình chỉ có số tổng hợp, không có mã
  người; trước khi ghi, code dò mã của mọi người trong bộ, kể cả nhóm phát triển và mã nằm trong tên
  file. Dự đoán của từng hàng ghi ra một file riêng, để cùng dữ liệu, ngoài Git và OSF. Kết quả từ dữ
  liệu tổng hợp ghi SYNTHETIC ở mọi bảng, hình và tên file.
- Provenance của mỗi lần chạy: commit, SHA-256 của file dữ liệu và config, phiên bản Python và thư
  viện, seed. Mã phân tích công bố cùng bài, không kèm dữ liệu hay đặc trưng mức bản ghi.

## 12. Kiểm soát thay đổi

- Khóa bằng commit có ngày và đăng ký OSF ở Cổng B, trước khi mở nhãn.
- **Bản sửa sau khóa, trước khi mở nhãn (sửa 2026-12-22).** Sau commit khóa không sửa file SAP và file
  config đã khóa, vì bản kê Cổng B giữ SHA-256 của chúng (mục 2). Mỗi thay đổi là một file riêng trong
  Git, `docs/protocol/sap_paper1_amendment_NN.md` (NN đếm từ 01), ghi ngày, lý do, mục bị đổi, câu cũ
  và câu mới; đăng OSF trước khi chạy code dùng thay đổi đó. Đổi giá trị trong config thì kèm một file
  config mới, không ghi đè file cũ.
  - Mỗi file bản sửa có đúng một dòng bắt đầu bằng `Bộ dữ liệu áp dụng:` (giá trị `Aurora-BP`, `CAS-BP`
    hay `cả hai`) và đúng một dòng bắt đầu bằng `Config kèm theo:` (giá trị `không`, hay đường dẫn trong
    repo của file config mới). Code đọc hai dòng này để tự lập danh sách bản sửa của từng bộ; thiếu
    dòng, giá trị khác hay số NN nhảy cách thì từ chối (chốt 2026-12-23).
  - Mỗi bản sửa ghi bộ dữ liệu áp dụng (Aurora-BP, CAS-BP hay cả hai) và chỉ thay đúng những câu,
    giá trị nó nêu. Quy tắc có hiệu lực với một bộ là SAP đã khóa cộng các bản sửa áp dụng cho bộ
    đó, theo thứ tự số; cùng một câu hay giá trị thì bản sau thay bản trước. Config có hiệu lực với
    một bộ là file config mới nhất trong các bản sửa áp dụng cho bộ đó; không có thì là config của
    Cổng B.
  - Bản kê Cổng C của một bộ liệt kê các bản sửa áp dụng cho bộ đó theo thứ tự (đường dẫn, SHA-256)
    và ghi config có hiệu lực kèm SHA-256; code kiểm SAP gốc cùng các bản sửa đó và chỉ nạp config
    đó. Có bản sửa sau khi đã lập bản kê Cổng C thì lập lại bản kê của mọi bộ nó áp dụng, và bản ghi
    cho phép mở nhãn (mục 2) nếu đã có, rồi đăng hash mới trước khi mở nhãn.
  - Các bước đã định trước không phải bản sửa: file cấu hình tín hiệu (mục 5), phụ lục CAS-BP, văn bản
    CAS-BP ra khỏi bài 1, bản ghi cho phép mở nhãn, file đếm và file mức quyết định (mục 2).
- **Sau khi mở nhãn**, tính từ lúc pha đếm của bộ đầu tiên bắt đầu: không đổi mục nào, cho cả hai bộ.
  Sai lệch bắt buộc (lỗi code, cấu trúc dữ liệu khác mô tả) ghi vào bảng sai lệch và báo kết quả theo
  cả cách cũ lẫn cách mới khi chạy được cả hai.
- CAS-BP chưa nhận dữ liệu tới hết ngày cắt 20/02/2027 (sửa 2026-12-13, trước đó cắt ở Cổng C
  29/01/2027), hay ra khỏi bài 1 vì một trong bốn lý do ở mục 2 (sửa 2026-12-22): bài 1 chỉ dùng
  Aurora-BP, nêu rõ CAS-BP đã được đăng ký và vì sao không có trong bài; CAS-BP sang bài sau với SAP bổ
  sung riêng.

## 13. Việc còn lại trước Cổng B

Chốt mà không dùng huyết áp, ghi kèm ngày vào SAP này. Dòng của CAS-BP cần dữ liệu hay thư trả lời thì
chốt qua phụ lục ở mục 2 (sửa 2026-12-22).

| Mục | Cách chốt | Nguồn |
| --- | --- | --- |
| ~~Tải Aurora-BP và kiểm kê có SHA-256~~ **Xong 2026-12-08** (bản thứ nhất; md5 khớp Zenodo, SHA-256 trong [kế hoạch bài 1](../plans/PAPER1_PUBLIC_DATA_16W.md) mục 7.4). Người thứ hai đã review script đếm, không có lỗi cần sửa; Cổng A đạt, ghi 2026-12-13 (sửa 2026-12-10: bỏ bản tải thứ hai, khớp SHA-256 và đếm độc lập) | Trước Cổng A | Kế hoạch bài 1 mục 7.4 |
| ~~Tên nhãn tư thế ngồi và vị trí tay; thứ tự mốc; phân tích cùng ngày; cặp σ_rep~~ **Chốt 2026-12-08** | Cấu trúc file | Mục 3.2, 9 |
| ~~`date_time` làm biến thời gian; giờ địa phương~~ **Chốt 2026-12-08:** dùng số ngày thực; không dùng giờ trong ngày | Cấu trúc file, cột `date_time` | Mục 3.2 |
| ~~Ý nghĩa của `optical_quality`, `waveforms_generated`~~ **Chốt 2026-12-08:** `optical_quality` từ 0 tới 1, giá trị −1 trùng đúng các hàng không có file sóng; chỉ dùng cho đếm khả thi và độ nhạy (mục 4.3, endpoint 13); hàng phải có `waveforms_generated` = 1 và đường dẫn file sóng | Tài liệu, cấu trúc file | Mục 3.2 |
| ~~Số người mỗi giao thức; gộp hay không~~ **Chốt 2026-12-08:** 673 nghe tim, 548 dao động kế; không gộp | Đếm `pid`; cấu trúc file | Mục 3.2 |
| ~~Mã hóa nơi lưu bản Aurora-BP đã tải (đang lệch kế hoạch bài 1 mục 7.1)~~ **Xong 2026-12-10:** ổ chứa VeraCrypt, SHA-256 17/17 file khớp | Trước khi đọc dạng sóng | Kế hoạch bài 1 mục 7.1, 7.4 |
| Cửa sổ Aurora-BP không chồng lần cuff trước và không chứa lúc đổi tư thế. **Sửa 2026-12-13:** chồng lần cuff không xác minh được (giả định nêu trong bài); đổi tư thế kiểm bằng gia tốc theo P10 trên phần chỉnh | ECG, PPG, gia tốc của nhóm phát triển | Mục 5 |
| Độ nhạy của khả năng phát hiện theo tỷ lệ tín hiệu dùng được của nhóm phát triển và các kịch bản hiệu ứng tổng hợp (giao–hợp, Holm, p lớn hơn của hai cách), kể cả hàng mất vì ECG hay PAT; chỉ báo, không đổi quy tắc chính. **Sửa 2026-12-17:** thiết kế khóa ở Cổng B (mục 7, "Khả năng phát hiện theo tỷ lệ giữ cặp"), kết quả ở Cổng C: tỷ lệ dùng được của nhóm phát triển chỉ có sau quy trình chỉnh, và không quyết định đi tiếp nào phụ thuộc vào nó | Nhóm phát triển, dữ liệu tổng hợp | Kế hoạch bài 1 mục 7.4; mục 7 |
| Ban truy cập CAS-BP trả lời về việc báo hai bộ cạnh nhau (đề cương mục 4.6) | Thư trả lời; không được thì CAS-BP sang bài riêng (mã `side_by_side_refused`; sửa 2026-12-22) | Mục 2, 8 |
| CAS-BP: số lượt mỗi ngày, độ dài bản ghi, tần số lấy mẫu, lần cuff dùng chung (giờ trong ngày không dùng, chốt 2026-12-13, mục 3.3). Tài liệu công khai đọc 2026-12-13 ([ghi chép CAS-BP](../literature/cas_bp_access_request.md) mục 7): ba lượt mỗi ngày, khoảng 2 phút, ECG và PPG 1 000 Hz, không có giờ tuyệt đối; chưa rõ cặp cuff trước/sau gắn với từng lượt hay với cả người | Cấu trúc file khi được cấp quyền | Mục 3.3 |
| Hướng tín hiệu PPG từng bộ, từng kênh. **Quy tắc chốt 2026-12-13** (mục 5, P11); áp trên phần chỉnh. **Sửa 2026-12-20:** quyết theo bộ một lần với C0, cần ít nhất 10 bản ghi rõ hướng; bước dự phòng từng bản ghi chỉ dùng PPG | Dạng sóng nhóm phát triển | Mục 5 |
| ~~Foot v1 cho bài 1: tham số chỉnh được, mặc định, lưới, thứ tự ưu tiên, tiêu chí chấp nhận, cách lấy mẫu nhịp và đánh dấu~~ **Chốt 2026-12-13** (mục 5, "Tham số chỉnh được"); định nghĩa mục 3, thứ tự trạng thái, mức B đã chốt. Danh sách phần chỉnh/phần giữ lại **tạo và hash 2026-12-17** (mục 5, quy trình chỉnh điều 2). **Sửa 2026-12-22:** việc phải làm khi không đạt (điều 5), bản ghi được đánh dấu, R chuẩn của hai người | Tài liệu foot v1, SAP mục 5 | Mục 5 |
| Bộ lọc, tham số mốc R, khoảng PAT hợp lệ, N_min. **Chốt 2026-12-13** (mục 5, bảng tham số): bộ lọc, khoảng PAT [80; 400] ms và N_min = 10 cố định; mốc R chọn giữa hai cửa sổ theo quy trình chỉnh sau Cổng B | Độ chính xác mốc trên nhóm phát triển | Mục 5 |
| Cửa sổ Aurora-BP (thời điểm bắt đầu cuff) và cắt đầu cuối của CAS-BP. Aurora-BP: **chốt 2026-12-13** cửa sổ theo đầu file [50; 110) s, không gọi là "trước cuff" (P10); kiểm độ dài file và đổi tư thế bằng gia tốc trên phần chỉnh. CAS-BP: phụ lục | Cấu trúc file, tín hiệu nhóm phát triển | Mục 5 |
| ~~Gộp MAE theo lượt → ngày → người; giá trị p (code hiện chưa có)~~ **Cài 2026-12-13:** `software/evaluation/paper1_inference.py` (MAE_s ba bước, trọng số hàng train, p một phía = max(p_t; p_bt) với mẫu suy biến p = 1, giao–hợp, Holm), test đáp án biết trước gồm ví dụ 3–1 (`tests/test_paper1_inference.py`); bootstrap-t dùng chung `mean_intervals.studentized_draws` với CI. Không cần bootstrap phân tầng (chốt 2026-12-08) | Code và test đáp án biết trước, trước Cổng C | Mục 4.1, 7 |
| Mốc R, hướng ECG theo bản ghi: W, đoạn nền, m_pol, r_pol; tiêu chí chấp nhận khóa trước khi đánh dấu (10 nhịp mỗi bản ghi, cùng sóng ≤ 15 ms, ≥ 8/10 nhịp, ≥ 95 % bản ghi, sai số tuyệt đối trung vị ≤ 4 ms), rồi so với R đánh dấu trên một mẫu nhịp (thêm 2026-12-10). **Chốt 2026-12-13** (mục 5, P3–P4): đoạn nền [−200; −120] ms, m_pol 10, r_pol 0,6 cố định; W bằng cửa sổ đường bao, 100 ms hay 60 ms theo quy trình chỉnh. **Sửa 2026-12-20:** thời điểm bắt đầu trong [50; 95) s; đoạn bị cắt ở 110 s còn m < 10 R thì cần ⌈0,8 m⌉ nhịp cùng sóng, m = 0 là không đúng hướng; mép cửa sổ `edge_s` = 0,1 s (P13). **Sửa 2026-12-22:** so với R chuẩn của hai người; tỷ lệ 95 % bản ghi tính đều theo người. **Sửa 2026-12-27:** tỉ số > r_pol thì hướng theo sóng đến trước ở ≥ 80 % số nhịp (q_pol); sóng nào của QRS được đánh dấu là R | Dạng sóng nhóm phát triển | Mục 5 |
| Chẩn đoán bất thường của cột `t` và của PAT trong bản ghi Aurora-BP; k nhịp mỗi khối, ngưỡng bước nhảy s, tỷ lệ bản ghi dưới 2k nhịp (thêm 2026-12-10). **Chốt 2026-12-13** (mục 5, P8 và P12): k = 10, s = 20 ms, bước `t` 2 ms ± 0,02 ms; tỷ lệ bản ghi dưới 2k nhịp đo trên phần chỉnh. **Sửa 2026-12-20:** dung sai số học 10⁻⁹ s (P12) và 10⁻⁶ ms (P8); PAT cần ít nhất 20 nhịp; P8 áp cả CAS-BP; "t bất thường" kiểm trên cả file và bỏ cả đặc trưng PPG | Dạng sóng nhóm phát triển | Mục 5 |
| m_MAD; định nghĩa bốn đặc trưng thêm của endpoint 14 (thêm 2026-12-10). m_MAD: **chốt 2026-12-13** m_MAD = 5 (mục 5, P7). Bốn đặc trưng của endpoint 14 đã định nghĩa ở mục 4.3 | Dạng sóng nhóm phát triển | Mục 4.3, 5 |
| Dấu hiệu nhận ra lần cuff đo lại của Aurora-BP, hay quyết định khả thi khi không có (thêm 2026-12-10). ~~Cách kiểm~~ **Xong 2026-12-17** (mục 3.2): không có nhóm trùng (`pid`, `phase`, `measurement`) ở cả hai giao thức; không nhận ra được lần đo lại, không loại hàng nào, nêu là giới hạn | Tài liệu, cấu trúc file; không dùng huyết áp hay `duration` | Mục 3.2 |
| Thiết kế kiểm sai lầm loại I: ~~bộ sinh, lưới c và k, bước lưới, ba bộ seed~~ **chốt 2026-12-13** (mục 7, "Giá trị đăng ký"); ~~định dạng file đếm và file mức quyết định của hai pha mở nhãn (thêm 2026-12-10)~~ **chốt 2026-12-17** (mục 2, "Hai file của lần mở nhãn"; cấu trúc người mô phỏng ở n thật, mục 7); tên khóa của hai file, pha đếm chạy trọn đường xử lý, xác nhận α′ một lần **chốt 2026-12-20** (mục 2, 7). **Sửa 2026-12-22:** cách tìm biên và số lượt mỗi điểm lưới, luồng con, cách rút bootstrap (mục 7). **Cài 2026-12-23:** code chạy kiểm và ba file của Cổng C (mục 2, 7) | Đăng ký cùng SAP; chạy ở Cổng C và ở n thật trước pha phân tích | Mục 2, 7, 8 |
| ~~N_train của tập học ngoài và trong (thêm 2026-12-10)~~ **Chốt 2026-12-13: 20 người** cho cả fold ngoài và fold trong, kèm điều kiện đủ năm fold trong để chọn α | Như đề xuất; không dùng dữ liệu chấm. Với 60 người đạt, fold ngoài học trên khoảng 48 người, fold trong khoảng 38–39 | Mục 6 |
| Định dạng bản kê khóa và file khóa môi trường; bộ đọc chặn theo mã người, kể cả giai đoạn từ Cổng B tới Cổng C (thêm 2026-12-10). **Tách 2026-12-17:** trước Cổng B cần mã bộ đọc chặn người được chấm có test (mục 5, quy trình chỉnh điều 1) và bản kê Cổng B; định dạng bản kê Cổng C và file khóa môi trường hoàn thiện trước Cổng C. **Chốt 2026-12-20:** cách tính SHA-256 (file trong Git chuẩn hóa LF, file ngoài Git theo byte), bản kê ngoài Git; danh sách nhóm phát triển chỉ nhận theo SHA-256, giai đoạn bộ đọc không đổi được; bản ghi cho phép mở nhãn Aurora-BP (`paper1-release-v1`). **Sửa 2026-12-22:** bản ghi này có thêm trạng thái `excluded`; bản kê Cổng C liệt kê bản sửa sau khóa và bắt buộc có hash của file cấu hình tín hiệu | Code và test | Mục 2, 5 |
| Ban truy cập CAS-BP xác nhận năm điểm vượt chữ đề cương (thêm 2026-12-10) | Thư trả lời; điểm không được xác nhận làm theo mục 1 | Mục 1 |

## 14. Các mục chốt 2026-12-10

| Mục | Nội dung | Lý do ngắn |
| --- | --- | --- |
| Trình tự, yêu cầu code che nhãn, phụ lục CAS-BP sau Cổng B | Mục 2 | Không đọc được nhãn trước khóa kể cả do lỗi; nội dung chạy phải trùng bản khóa |
| Lần cuff hợp lệ | Thiếu số, mã lỗi có tài liệu, SBP ≤ DBP; khoảng 60–260 / 30–160 chỉ là độ nhạy | Không chọn hàng theo giá trị nhãn trong phân tích chính |
| Mốc có tín hiệu dùng được | PAT và đặc trưng tuyệt đối ở mốc | ΔPAT cần mốc nên không dùng được để xét mốc |
| Nhóm phát triển | Hoán vị có seed trên mã đã sắp; Aurora-BP rút riêng từng giao thức (đã rút 2026-12-08, mục 3.1); danh sách ngoài Git và OSF | Tái lập được; danh sách là dữ liệu mức bản ghi |
| Nhãn Aurora-BP | Cột `sbp`, `dbp` như công bố | Kiểm cột quan sát viên cần xem huyết áp |
| ~~Gộp hai giao thức; thứ tự mốc Aurora-BP~~ | **Chốt 2026-12-08** ở mục 3.2: không gộp, xác nhận trên giao thức dao động kế; mốc dao động kế chỉ `Sitting arm lap`, nghe tim theo thứ tự nhãn các phép đo ngồi | Điều kiện gộp không đạt; lùi sang vị trí tay khác đổi điều kiện đo |
| CAS-BP một người đọc | Dùng số của người đó | Không bỏ lần cuff vì thiếu một người đọc |
| Gộp MAE theo ngày trong code | Tính d_s theo ba bước rồi mới vào hàm CI; test 3–1 | Code hiện có gộp thẳng theo hàng |
| Bước sóng | Holm kiểm d_λ < 0 trên 3 kênh × 2 đầu ra; d_λ − d_hồng ngoại chỉ mô tả | Thăm dò nhưng vẫn hiệu chỉnh như đề cương |
| Độ phủ ΔPAT (endpoint 9) | Dùng lại mô hình PPG đã học, không học lại; mẫu số ghi rõ | Là cách báo của cùng mô hình |
| Phụ lục độ lặp lại | Cặp khác ngày có nhãn chênh ≤ 5 mmHg; SD = √(M / 2), trung bình đều theo người | Ưu tiên thấp nhất |
| Cửa sổ, N_min | Aurora-BP [50; 110) s theo đầu file (sửa 2026-12-13); N_min = 10 | Nhiều khả năng trước lần bơm cuff theo tài liệu; không xác minh được |
| Đầu vào PPG | Bốn đặc trưng của SAP v1, biên độ dạng log tỉ số; nhịp PPG chỉ dựa trên PPG | So được giữa người; nhánh PPG không dùng ECG |
| Ridge | Hệ số chặn không phạt; chuẩn hóa z tính lại trong từng fold trong; lưới α 13 giá trị; tiêu chí MAE theo người | BP₀ cần hệ số chặn; tiêu chí trùng estimand |
| Mô hình chỉ ΔPAT | Không hệ số chặn, chỉ chia SD, β chung | Δ = 0 cho dự đoán 0, như SAP v1 |
| Hàng train, trọng số | Cùng loại hàng với tập chấm; trọng số như MAE_s | Train và chấm cùng phân bố |
| Chia fold, seed | Mục 6 | Tái lập được |
| XGBoost | Tham số B3 cố định | Độ nhạy, không chỉnh trên dữ liệu |
| CI, giá trị p | Khoảng bao như SAP v1; p = max(p_t; p_bt) là quy tắc quyết định (sai số chuẩn phân tầng bỏ 2026-12-08 vì không gộp) | Cùng cách tính hai bài; một quy tắc duy nhất sát ngưỡng |
| Lặp lại | Chỉ khi Ban truy cập CAS-BP chấp thuận báo cạnh nhau và xác nhận đích danh phép p_lặp | Đề cương mục 4.6 |
| Dùng dˢ khi viết bài | Mục 9 | Static là đối chứng công bằng nhưng không phải điều kiện |
| Bảy nhóm đọc theo δ (2026-12-10) | Mục 9 | Nhóm "tương đương" cũ gom cả CI nằm hẳn một phía của 0 |
| Chặn dạng sóng theo mã người; `duration`; bỏ `pressure_quality`; ghi những gì đã xem (2026-12-10) | Mục 2 | Dạng sóng và đặc trưng của người được chấm không được xem trước khóa; `duration` có thể đi theo huyết áp |
| Bản kê khóa tách khỏi config, neo vào OSF (2026-12-10) | Mục 2 | Config không chứa được SHA-256 của chính nó; mở nhãn phải kiểm cả code và môi trường |
| Thứ tự thời gian; lần cuff đo lại; cuff dùng chung (2026-12-10) | Mục 3.2, 3.3 | Chỉ loại phần không xác định được; không nhận diện bằng giá trị huyết áp |
| Mốc R, hướng ECG theo bản ghi; đồng hồ Aurora-BP (2026-12-10) | Mục 5 | Điện cực không chuẩn, lệch R ↔ S tạo ΔPAT giả; hai chip ADC, độ lệch pha chưa biết |
| Tập nhịp và N_min từng đại lượng (2026-12-10) | Mục 5 | Một quy tắc đếm cho mọi đại lượng, sau MAD với PAT |
| Chia fold trước lọc, sắp theo điểm mã Unicode (2026-12-10) | Mục 6 | Tái lập được; loại người không đổi fold người khác |
| Lượt rút suy biến; mẫu gốc suy biến; kiểm sai lầm loại I (2026-12-10) | Mục 7 | Lượt rút suy biến không kéo về giữa; mức 2,5 % của 5-fold lồng chưa được kiểm |
| Phạm vi DUA CAS-BP (2026-12-10) | Mục 1 | Năm điểm vượt chữ đề cương cần xác nhận đích danh |
| RQ-A theo lần khám quay lại; endpoint 7, 8, 9, 11; endpoint 14 (2026-12-10) | Mục 1, 4.3 | Khớp dữ liệu thật; báo đúng mức độ; đối chứng PPG mở rộng |
| Kiểm sai lầm loại I theo cỡ từng phép kiểm thành phần, biên phía H₁, Clopper–Pearson một phía, hai cỡ mẫu; mức của họ lặp lại; endpoint 8 quyết định theo cận CI; quy tắc hướng ECG theo cặp; bước nhảy PAT; tập học thiếu người (sửa 2026-12-10) | Mục 4.3, 5, 6, 7, 8 | Cỡ thành phần chặn mọi tổ hợp giao–hợp và Holm, nếu đo được trên cả H₀ (mục 7); phép kiểm thận trọng và tái lập được; không loại cả người vì một hàng |
| Kiểm sai lầm loại I quyết định ở n thật qua pha đếm của lần mở nhãn; kết quả chỉ là bằng chứng ở cấu hình đã chạy, kiểm thêm c = 0 và k = 0; tiêu chí (b) qua hai bộ cho họ lặp lại; endpoint 8 ở 1 − α rồi 1 − 2α; mốc nhiều lượt phải cùng hướng; tiêu chí chấp nhận mốc R chi tiết; bước nhảy PAT theo trị tuyệt đối, bản ghi dưới 2k nhịp; điều kiện CI bootstrap-t không xác định (sửa 2026-12-10) | Mục 2, 4.3, 5, 7, 8 | Mọi n có quy tắc trước pha phân tích; không viết quá điều mô phỏng cho thấy; không lọt tổ hợp giữa hai bộ |
