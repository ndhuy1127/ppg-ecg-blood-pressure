# Hồ sơ xin truy cập CAS-BP Dataset-1

> **Trạng thái:** **đã gửi 2026-12-07**, chờ phía CAS-BP trả lời; thư nhắc soạn 2026-12-24, chưa gửi
> (mục 8). Bản nháp 2026-12-01; nội dung khớp quyết định chốt 2026-12-02
> ([kế hoạch bài 1](../plans/PAPER1_PUBLIC_DATA_16W.md) mục 7). Hạn gửi là 11/12/2026. Thầy duyệt, ký
> và gửi từ email cơ quan, kèm ba file PDF: mẫu đơn đã ký, đề cương, CV của PI. Địa chỉ
> `fen.miao@siat.ac.cn` trả thư về ("User suspended"), nên đơn được gửi lại cùng ngày tới
> `fenmiao@uestc.edu.cn` làm người nhận chính. Bản đã gửi lưu ngoài Git.
> Nguồn yêu cầu: README của kho `zdzdliu/CAS-BP` và mẫu `CAS_BP_Study_Data_Access_Request.pdf`
> (3 trang, đọc 2026-12-01). Trong file này chỉ có chỗ trống; tên, email, chữ ký điền vào bản
> nộp, không ghi vào Git.

## 1. Hồ sơ gồm những gì

| Thành phần | Ai làm | Ghi chú |
| --- | --- | --- |
| Mẫu đơn PDF trang 1, nửa trên: thông tin PI (họ tên, chức danh, cơ quan, email, địa chỉ) | Thầy | PI phải là thầy: DUA chỉ cho PI và người dưới sự hướng dẫn trực tiếp của PI dùng dữ liệu |
| Mẫu đơn trang 1, nửa dưới (5 khối): người cùng nghiên cứu (họ tên, chức danh, cơ quan, email, **chữ ký**) | Huy, Linh, Đức&nbsp;Anh | Ghi đủ cả nhóm ngay từ đầu: người không có tên không được giữ hay xem dữ liệu, và thêm người sau phải xin duyệt lại. Mỗi người tự ký |
| Mẫu đơn trang 2: DUA mục A–K, lời xác nhận của PI (tên, chữ ký, ngày) và mục Attachments. Trang 3 chỉ là ghi chú nơi gửi | Thầy | Thầy ký là xác nhận đã đọc đề cương và thông tin người cùng nghiên cứu là đúng |
| Đề cương nghiên cứu (research protocol), 2–3 trang tiếng Anh | Huy soạn, thầy duyệt | Mục 4 của file này. **Dữ liệu chỉ được dùng trong phạm vi đề cương**, nên mọi phân tích dự định phải có trong đó |
| CV của PI | Thầy | Mẫu đơn nhấn mạnh hai file đính kèm là đề cương và CV của PI |
| Văn bản miễn xét duyệt đạo đức của cơ quan (nếu có) | Thầy | Không bắt buộc trong mẫu, nhưng mẫu nói quá trình duyệt có thể cần xét duyệt đạo đức; thầy đã gợi ý xin văn bản này |
| Thư gửi kèm | Thầy gửi từ email cơ quan | README ghi `fen.miao@siat.ac.cn` và `fenmiao@uestc.edu.cn`; ngày 2026-12-07 địa chỉ SIAT đã bị khóa, dùng địa chỉ UESTC. Mục 5 |

## 2. Các điều khoản DUA cần lưu ý cho thiết kế

Tóm tắt mẫu đơn trang 2 và README:

| Mục | Nội dung | Hệ quả cho nhóm |
| --- | --- | --- |
| A, I(i) | Chỉ dùng cho mục đích trong đề cương | Ghi đủ RQ-A, RQ-B, đối chứng, phân tích phụ (bước sóng, cùng ngày/khác ngày, độ lặp lại), độ nhạy XGBoost. Phân tích mới về sau phải báo và xin duyệt |
| B, C | Chỉ PI và người dưới sự hướng dẫn trực tiếp; không chuyển cho người khác | Chỉ thầy, Huy, Linh, Đức&nbsp;Anh giữ dữ liệu; không đưa lên máy dùng chung, không gửi người ngoài danh sách |
| D | Bảo mật dữ liệu | Máy cá nhân mã hóa ổ đĩa, ngoài thư mục repo, không đồng bộ đám mây (mục 4.7) |
| E | Không dùng để xây phần mềm chẩn đoán | Bài 1 là phân tích phương pháp; không đưa mô hình học từ CAS-BP vào thiết bị |
| F | Không thương mại | Đề tài học thuật |
| I(ii) | **Không kết hợp với nguồn dữ liệu khác** | Không gộp với Aurora-BP, PulseDB hay dữ liệu thiết bị; không dùng mô hình học từ bộ khác. Aurora-BP chỉ báo cạnh nhau ở mức thống kê tóm tắt, và nói rõ điều này trong đề cương để được duyệt trước |
| I(iii) | Không tái định danh, không liên lạc người tham gia, không dịch ngược | Không ghép tuổi, giới, ngày đo với bất kỳ nguồn nào |
| J | Trích dẫn bài gốc | Liu và cộng sự, IEEE JBHI 2023, 27(9):4216–4227 |
| K | Khuyến khích mở mã | Mã phân tích công bố cùng bài (không kèm dữ liệu) |

**Nêu Aurora-BP trong đề cương: có (chốt 2026-12-02).** Lý do: báo hai bộ cạnh nhau có thể bị coi là "kết hợp" nếu không nói trước. Nêu rõ thì hội đồng
duyệt có thể đồng ý hoặc yêu cầu bỏ, và nhóm biết sớm. Phương án đã cân nhắc: không nhắc Aurora-BP
(bỏ, vì rủi ro bị coi là vi phạm mục I(ii) khi bài đăng).

## 3. Thông tin cần điền

| Trường | Giá trị |
| --- | --- |
| PI: Full Name / Title / Affiliation / Email / Address | [thầy điền] |
| Người cùng nghiên cứu 1: Full Name / Title / Affiliation / Email / Signature | [Huy điền; chức danh, ví dụ "Undergraduate researcher"] |
| Người cùng nghiên cứu 2: Full Name / Title / Affiliation / Email / Signature | [Linh điền] |
| Người cùng nghiên cứu 3: Full Name / Title / Affiliation / Email / Signature | [Đức Anh điền] |
| Acknowledgement: tên PI, chữ ký, ngày | [thầy ký] |
| Attachments | Research protocol (mục 4), PI CV, [văn bản miễn xét duyệt nếu có] |

## 4. Đề cương nghiên cứu (tiếng Anh, để dán)

Chỗ trong ngoặc vuông phải điền hoặc xác nhận trước khi gửi.

**Title:** Does pulse arrival time add to PPG features for cuffless blood pressure tracking on later
days after a single cuff calibration? A preregistered secondary analysis

**Principal investigator:** [name, title, institution]
**Investigators:** [names], under the direct supervision of the PI
**Funding:** [none / source]. Non-commercial academic research.

### 4.1 Background

Cuffless blood pressure (BP) devices are usually calibrated with a cuff reading and then track
changes from that point. Pulse arrival time (PAT, from the ECG R-peak to the foot of the PPG
pulse) is the most common physiological marker added to PPG waveform features, but it is rarely
tested in isolation: published comparisons change several inputs at once, evaluate on the same
day as calibration, or use calibration data that overlap with the evaluation data. The CAS-BP
Dataset-1 (Liu et al., IEEE JBHI 2023) is one of very few public datasets with ECG, PPG and
reference cuff BP on several days separated by one week, which allows the added value of PAT to
be measured on days after the calibration day.

### 4.2 Research questions

1. **Primary.** With calibration fixed to the cuff readings and signals of the first session of
   day D only, how much does adding change in PAT (ΔPAT, infrared PPG channel) to a model of PPG
   features change the per-subject mean absolute error of ΔSBP and ΔDBP on later days (D+7, D+14,
   D+21), compared with the same model without ΔPAT? Both models also contain the calibration BP
   and the time since calibration, use the same algorithm (ridge regression), the same subjects and
   the same sessions, and differ only by ΔPAT.
2. **Secondary.** Does the difference in error between the two models change between D+7 and
   D+21 (interaction between PAT and time since calibration)?

### 4.3 Comparators and secondary analyses

- Zero-change baseline (BP stays at the calibration value).
- "Static" baseline without signals: calibration BP and time since calibration (plus time of day
  if it can be verified), i.e. the common inputs of both main models.
- A model with ΔPAT only, calibrated per subject.
- Same-day versus later-day error of the same models (internal check, sessions 2–3 of day D).
- Exploratory: PAT to the foot of each other PPG wavelength (red, yellow, blue), each added in
  turn to the same model, with correction for multiple comparisons.
- Appendix: within-subject variability of PAT and PPG features across days.
- Sensitivity analyses: gradient-boosted trees (XGBoost) in place of ridge regression; calibration
  on the mean of the three sessions of day D; exclusion of sessions whose cuff readings before and
  after differ by more than 12 mmHg (SBP) or 8 mmHg (DBP).

### 4.4 Data to be used

ECG, the four PPG channels, reference cuff readings taken before and after each session, and the
demographic variables available in the dataset that are needed for subject-level description and
exclusion (for example age and sex). The radial pulse pressure wave will not be used. Only Dataset-1 is requested.

### 4.5 Methods

- Signal quality checks, R-peak and PPG foot detection with definitions fixed before any BP value
  is opened.
- A statistical analysis plan (SAP) will be locked by a dated commit and registered publicly
  (OSF) **before the BP variables are opened**. Thresholds, features, model settings and the
  equivalence margin are fixed in the SAP; no choice is made on evaluation data.
- The reference BP of a session is the mean of the cuff readings taken before and after it.
- About 5 % of subjects, drawn with a fixed seed, are used only to tune signal processing (no BP)
  and are excluded from all evaluation.
- Cross-validation is by subject (outer folds; scaling and the ridge penalty chosen on training
  folds only). Error is averaged per day, then per subject, with equal weight per subject.
  Confidence intervals use a subject-level bootstrap. Comparisons are paired within subject.

### 4.6 Relation to other datasets

The same pre-registered analysis will be run **separately** on the Aurora-BP dataset (Microsoft
Research), which is obtained under its own data use agreement. The two datasets will not be
merged, pooled or linked at record level, and no model trained on one dataset will be applied to
the other. Only summary results of the two separate analyses will be reported side by side in the
same manuscript. We describe this here so that the Data Access Committee can confirm that it is
compatible with clause I(ii); if not, CAS-BP results will be reported in a separate manuscript.

### 4.7 Data security

- Data stored on the personal computers of the investigators listed in this form, with full-disk
  encryption and password-protected user accounts; no copies to anyone else.
- Data kept outside any version-control repository and any cloud-synchronised folder.
- No attempt to identify or contact participants, and no linkage with any other data.
- Data retained until 31 December 2027 and then securely deleted, unless an extension is
  approved by the Data Access Committee.

### 4.8 Ethics

Secondary analysis of de-identified data collected by SIAT under the original CAS-BP study
protocol. [Kiểm trong bài gốc mục phương pháp: tên hội đồng đạo đức đã duyệt nghiên cứu gốc.]
An exemption letter has been requested from the PI's institution and will be provided as soon as
it is issued. [Nếu đã có văn bản lúc gửi, thay câu này bằng: "The PI's institution has confirmed
that this analysis is exempt from further review (letter attached)."]

### 4.9 Outputs and timeline

- Analysis: [December 2026 – March 2027]. Manuscript submission: [April 2027].
- One journal manuscript; the CAS-BP study is acknowledged and Liu et al. (2023) is cited.
- Analysis code will be released openly (without data).

## 5. Thư gửi kèm (tiếng Anh, thầy gửi từ email cơ quan)

> Subject: CAS-BP Dataset-1 data access request – [institution]
>
> Dear Dr. Miao,
>
> I would like to request access to CAS-BP Dataset-1 for a preregistered secondary analysis of
> pulse arrival time for cuffless blood pressure tracking on days after calibration. Please find
> attached the completed and signed Data Access Request Form, the research protocol and my
> curriculum vitae[, and the ethics exemption letter from our institution].
>
> The data will be used only by the investigators listed in the form, within the scope of the
> attached protocol, and in accordance with the Data Use Agreement. Section 4.6 of the protocol
> describes a separate analysis on the Aurora-BP dataset; we would be grateful if you could
> confirm whether reporting the two separate analyses side by side is acceptable.
>
> Thank you for making the dataset available.
>
> Kind regards,
> [PI name, title, institution, contact]

## 6. Việc còn mở trước khi gửi

Đã xong khi gửi 2026-12-07: thầy đứng PI và ký; ba người cùng nghiên cứu tự ký. Mục 8 (Ethics) của
bản gửi ghi trường của PI không có hội đồng đạo đức y sinh và sẽ gửi xác nhận của trường khi được yêu
cầu, thay cho câu "đã xin văn bản miễn xét duyệt" ở mục 4.8. Còn mở: kiểm mã hóa ổ đĩa trước khi nhận
dữ liệu; tên hội đồng đạo đức của nghiên cứu gốc.

Đã chốt 2026-12-02: nêu Aurora-BP (mục 2), nơi lưu và hạn giữ (mục 4.7), không chờ văn bản miễn
xét duyệt (mục 4.8), biến thời gian của baseline static và các độ nhạy (mục 4.3).

- Thầy đồng ý đứng tên PI và duyệt đề cương.
- Mỗi người có tên kiểm máy mình bật được mã hóa ổ đĩa trước khi nhận dữ liệu.
- Tên hội đồng đạo đức của nghiên cứu gốc (mục 4.8).
- Chữ ký của Huy, Linh, Đức Anh ở nửa dưới trang 1 và của thầy ở trang 2.

## 7. Định dạng Dataset-1 theo tài liệu công khai (đọc 2026-12-13)

Nguồn: README của kho `github.com/zdzdliu/CAS-BP` và `docs/README.md` trong kho đó. Kho chỉ có một
mẫu nhỏ để minh họa cấu trúc; chưa mở notebook mẫu. Đây là mô tả cần có để viết sẵn bộ đọc (kế
hoạch bài 1, Tuần 14–16); mọi điểm phải kiểm lại trên dữ liệu thật khi được cấp.

| Mục | Theo tài liệu |
| --- | --- |
| Cấu trúc thư mục | Một thư mục mỗi người (`BA2001`); trong đó một thư mục mỗi lượt `ID_ngày_lượt` (`BA2001_1_1` là ngày D lượt 1, `BA2001_4_2` là D+21 lượt 2); ngày 1–4 là D, D+7, D+14, D+21; ba lượt mỗi ngày, tối đa 12 lượt mỗi người; có người thiếu lượt (bỏ cuộc hay tín hiệu kém) |
| File mỗi lượt | `ppg_ecg.csv`, `ppw.csv`, `desc.csv` (CSV) |
| `ppg_ecg.csv` | Cột `DIFFERENTIAL_TIME`, `ECG`, `PPGCIR`, `PPGCR`, `PPGCY`, `PPGCB`; 1 000 Hz; PPG bốn màu (hồng ngoại, đỏ, vàng, xanh lam) ở ngón trỏ phải, bước sóng nm không ghi; ECG hai điện cực ở cổ tay trái, điện cực thứ ba bấm bằng ngón cái phải |
| `ppw.csv` | Cột `DIFFERENTIAL_TIME`, `PPW`; 200 Hz; sóng áp lực mạch ở động mạch quay, đơn vị tùy ý (SAP bài 1 không dùng) |
| Thời gian | Chỉ `DIFFERENTIAL_TIME`, thời gian tương đối, không ghi đơn vị; không có giờ tuyệt đối hay ngày |
| Độ dài lượt | Khoảng 2 phút ghi đồng thời |
| `desc.csv` | Tuổi, chiều cao, cân nặng, giới, tiền sử tăng huyết áp (1/0), `SBPpre`, `DBPpre`, `SBPpost`, `DBPpost` |
| Cuff | Bắp tay trái, ống nghe đôi với huyết áp kế thủy ngân, hai người đọc độc lập; lệch ≤ 5 mmHg thì lấy trung bình, không thì đo lại |
| Thiết bị | Đồng hồ nguyên mẫu của Huawei |
| Số người | README ghi Dataset-1 có 1 272 người; `docs/README.md` ghi 3 077 người tham gia nghiên cứu theo dõi khoảng một tháng (có lẽ là cả hai phần; tài liệu không giải thích) |

**Lệch với giả định của SAP bài 1 mục 3.3, phải kiểm khi có dữ liệu (trước Cổng B hay trong phụ lục
đăng OSF khi nhãn còn che):**

1. *Cuff gắn với lượt nào.* `desc.csv` nằm trong thư mục mỗi lượt theo cây thư mục, nhưng phần mô tả
   lại gọi nó là file của người tham gia; giao thức mô tả cuff trước và sau mỗi lần ghi. Nhánh định
   trước ở SAP bài 1 mục 3.3 (chốt 2026-12-13): cặp riêng từng lượt thì giữ thiết kế; một cặp cho cả
   người hay mỗi ngày thì CAS-BP ra khỏi bài 1; chưa xác định được thì chờ, tới hết 14/03/2027 vẫn
   chưa rõ mới ra (sửa 2026-12-22 theo SAP mục 2, 3.3). Xác định bằng thư xác nhận của
   Ban truy cập (cần hỏi khi có trả lời đơn) và bằng cấu trúc file (đường dẫn, tên cột, số dòng, mã
   lần đo nếu có). Không so giá trị hay hash của `desc.csv` giữa các lượt: hash trùng cũng tiết lộ
   quan hệ giữa các nhãn (sửa 2026-12-13). Vì vậy kiểm kê ghi một SHA-256 chung cho mọi `desc.csv`,
   tính trên đường dẫn và nội dung của tất cả, không ghi hash hay kích thước từng file; các file khác
   ghi SHA-256 riêng như thường (chốt 2026-12-24, `software/data_io/cas_bp.py`).
2. *Lần cuff dùng chung giữa hai lượt.* Tài liệu không nói cuff sau lượt 1 có phải cuff trước lượt 2.
   Không có giờ tuyệt đối thì chỉ nhận ra được qua tài liệu hay thư hỏi Ban truy cập; không nhận ra
   được thì ghi là giới hạn, và kiểm sai lầm loại I giả định hai lượt kề nhau trong ngày dùng chung
   (SAP bài 1 mục 3.3, chốt 2026-12-22).
3. *Giờ trong ngày.* Không có giờ tuyệt đối, nên sin và cos của giờ trong ngày (SAP mục 3.3) không
   thêm được; biến thời gian chỉ là số ngày danh định.
4. *Đơn vị và tần số thật của `DIFFERENTIAL_TIME`.* Kiểm bước thời gian trên dữ liệu (1 ms ở 1 000 Hz)
   trước khi tính PAT; ECG và PPG chung một file nên cùng một trục thời gian.
5. *Điện cực ECG bấm bằng ngón cái.* ECG chỉ có khi người tham gia giữ ngón cái; đoạn mất tiếp xúc làm
   mất R. Báo tỷ lệ thời gian ECG đọc được, không chỉ tỷ lệ trên các R đã dò thấy, và tỷ lệ người còn
   cặp mốc–ngày sau theo từng ngày (SAP bài 1 mục 3.3).

## 8. Thư nhắc (soạn 2026-12-24, thầy gửi từ email cơ quan)

> **Trạng thái:** chưa gửi. Ngày gửi: [điền]. Người nhận: `fenmiao@uestc.edu.cn`.
>
> - Trước khi gửi, thầy xác nhận hộp thư cơ quan chưa có trả lời của phía CAS-BP.
> - Trả lời ngay trong thư đã gửi 07/12/2026 để giữ cả ba file đính kèm. Gửi thư mới thì đính kèm lại
>   mẫu đơn đã ký, đề cương và CV.
> - Nhóm 2 của thư là năm điểm ở [SAP bài 1](../protocol/sap_paper1_v0.md) mục 1. Chưa có trả lời cho
>   điểm nào thì điểm đó không chạy trên CAS-BP, làm theo nhánh ghi trong SAP.
> - Nhóm 3 quyết định CAS-BP có ở trong bài 1 không (đơn vị gắn nhãn, SAP mục 3.3) và cách khai lần cuff
>   dùng chung.
> - Có trả lời thì ghi ngày và ý chính vào bảng cuối mục này, không chép nguyên văn thư và tên người.

> Subject: Re: CAS-BP Dataset-1 data access request – [institution]
>
> Dear Dr. Miao,
>
> I am writing to follow up on our request for access to CAS-BP Dataset-1, which I sent on 7 December 2026
> with the signed form, the research protocol and my curriculum vitae. Could you let me know whether the
> documents reached you, and whether you need anything else for the review?
>
> A few points would also help us prepare the analysis. None of them asks for blood pressure values. If it is
> easier, they can be answered together with the decision.
>
> 1. Reporting. As described in section 4.6 of the protocol, we would analyse CAS-BP and Aurora-BP separately,
> never merge or link the data, and report the summary results of the two analyses side by side in one
> article. Is this acceptable to the Data Access Committee?
>
> 2. Details that go beyond the wording of the protocol. Could you tell us, for each one, whether it is
> allowed? We will not run any of them on CAS-BP without your confirmation.
>
> (a) If the first session of day D has no valid cuff reading or no usable signal, the next valid session of
> that day is used for calibration.
>
> (b) One sensitivity analysis leaves out cuff readings outside 60–260 mmHg (systolic) or 30–160 mmHg
> (diastolic).
>
> (c) A statement on replication uses only the two final p-values, one from each dataset. No data are combined.
>
> (d) One sensitivity analysis uses eight PPG features instead of four.
>
> (e) For the same-day comparison, the models are trained again on the same-day sessions.
>
> 3. Structure of the files.
>
> (a) Does every session have its own pair of cuff readings (SBPpre, DBPpre, SBPpost and DBPpost in desc.csv), or
> is there one pair per participant or per day?
>
> (b) When two sessions follow each other on the same day, is the cuff reading after the first session also the
> reading before the second one?
>
> (c) What is the unit of the column DIFFERENTIAL_TIME?
>
> We are registering our statistical analysis plan publicly (OSF) at the end of December 2026, before any
> blood pressure value is opened. The schedule of this study lets us include CAS-BP if the data arrive by
> 20 February 2027.
>
> Thank you again for making the dataset available, and for your time.
>
> Kind regards,
> [PI name, title, institution, contact]

| Câu hỏi | Ngày trả lời | Ý chính | Việc phải làm theo SAP |
| --- | --- | --- | --- |
| Tình trạng đơn | [điền] | [điền] | Được cấp quyền: phụ lục CAS-BP (mục 2) |
| 1. Báo hai bộ cạnh nhau | [điền] | [điền] | Từ chối: CAS-BP ra khỏi bài 1, mã `side_by_side_refused` |
| 2a. Thay mốc | [điền] | [điền] | Không được: loại người có lượt 1 không hợp lệ |
| 2b. Bỏ cuff ngoài khoảng | [điền] | [điền] | Không được: không chạy trên CAS-BP |
| 2c. Phép lặp lại p_lặp | [điền] | [điền] | Không được: không có tuyên bố lặp lại |
| 2d. Tám đặc trưng PPG | [điền] | [điền] | Không được: không chạy endpoint 14 trên CAS-BP |
| 2e. Học lại trên hàng cùng ngày | [điền] | [điền] | Không được: dùng mô hình của phân tích chính, ghi là ngoại suy |
| 3a. Đơn vị gắn nhãn | [điền] | [điền] | Một cặp cho cả người hay cả ngày: CAS-BP ra khỏi bài 1, mã `label_unit` |
| 3b. Cuff dùng chung | [điền] | [điền] | Không rõ: giả định hai lượt kề nhau dùng chung khi kiểm sai lầm loại I |
| 3c. Đơn vị thời gian | [điền] | [điền] | Kiểm lại bằng bước thời gian trên dữ liệu |
