# Bản nháp đăng ký OSF của bài 1

> **Trạng thái:** bản nháp 2026-12-24, cập nhật 2026-12-27, chờ duyệt, chưa nộp. Nộp ngay sau commit khóa
> SAP. Cổng B chỉ đạt khi bản đăng ký đã công khai
> ([kế hoạch bài 1](../plans/PAPER1_PUBLIC_DATA_16W.md) mục 5).
>
> - Mục 4 tóm tắt [SAP bài 1](../protocol/sap_paper1_v0.md) để dán vào các ô của mẫu. Lệch nhau thì
>   SAP ở commit khóa là đúng, và sửa bản nháp này trước khi nộp.
> - Chép từ trang đã hiển thị trên GitHub, không chép từ file thô, để không dính ngắt dòng.
> - Chỗ trong ngoặc vuông điền lúc nộp. Tên người chỉ điền trên OSF, không ghi vào file này.
> - Nguồn về cách hoạt động của OSF: trang trợ giúp
>   [Registrations](https://help.osf.io/article/330-welcome-to-registrations) và câu hỏi của mẫu lấy
>   từ [API của OSF](https://api.osf.io/v2/schemas/registrations/64775783798e08000a70407e/), đọc
>   2026-12-24.

## 1. Chốt cho bản đăng ký (2026-12-24)

| Mục | Chốt | Lý do |
| --- | --- | --- |
| Mẫu | "Secondary Data Preregistration" bản 3 | Mẫu cho dữ liệu đã có; có ô khai những gì đã biết về dữ liệu |
| Cách tạo | Từ một dự án OSF đã có đủ file ở mục 2, không tạo bản đăng ký rời | File của dự án tự lưu kèm bản đăng ký. Sau khi nộp thì không thêm, bớt hay sửa file được nữa |
| Ngôn ngữ | Các ô viết tiếng Anh; SAP đính kèm là bản tiếng Việt đã khóa | Người đọc bài là quốc tế; bản khóa phải là đúng file có SHA-256 trong bản kê Cổng B |
| Công khai | Công khai ngay, không đặt embargo | Cổng B chỉ đạt khi bản đăng ký đã công khai; DOI chỉ cấp cho bản công khai |
| Quản trị viên | Hai người, cùng trực được ngày nộp; người khác là người đóng góp quyền đọc–ghi | Quản trị viên duyệt qua email; không ai bấm thì 48 giờ sau mới tự duyệt |
| Người duyệt thứ hai | Đối chiếu các hash trong bản đã nộp với kết quả của `scripts/paper1_gate_b.py build` rồi mới bấm duyệt | Còn từ chối được trước khi công khai; công khai rồi thì chỉ rút lại được, không sửa được bản gốc |
| "Data availability" | "The dataset is available through protected access" | Mẫu chỉ cho một lựa chọn chung cho hai bộ: CAS-BP phải xin quyền, Aurora-BP tải mở nhưng ràng buộc DUA |
| Giấy phép của bản đăng ký | CC-By Attribution 4.0 International | Chỉ áp cho phần chữ của nhóm; không có dữ liệu nào được đăng |
| Hash đăng sau Cổng B | Bản cập nhật (update) của chính bản đăng ký, ghi SHA-256 bằng chữ. File phải đăng nguyên (phụ lục CAS-BP, file đếm, file mức quyết định) để ở dự án OSF công khai và dẫn liên kết | Bản cập nhật bắt buộc có lý do nhưng không nhận file. Bản cập nhật cũng cần quản trị viên duyệt, nên mỗi mốc đăng hash phải có cả hai người trực |

Kiểm ở bản cập nhật đầu tiên (hash cấu hình tín hiệu, trước lần chạy thử Tuần 17) rằng OSF hiện ngày giờ
của bản cập nhật. Không hiện thì mỗi mốc là một bản đăng ký mới tạo từ cùng dự án, vì SAP mục 2 dùng dấu
thời gian trên OSF làm bằng chứng về thứ tự.

## 2. File đặt trong dự án OSF trước khi tạo bản đăng ký

| File | Lấy ở đâu | Kiểm |
| --- | --- | --- |
| `sap_paper1_v0.md` | Nút tải bản thô (Raw) trên GitHub, đúng commit khóa trên `develop` | SHA-256 bằng `sap_sha256` của bản kê Cổng B |
| `sap_paper1_v0.pdf` | Mở file ở đúng commit khóa trên GitHub rồi in ra PDF, để người ngoài đọc (thử 2026-12-24 với bản trên `develop`: 44 trang) | Mở lại, xem đủ mục 1 tới 14 |
| `paper1_analysis_v1.json` | Như dòng đầu, `configs/analysis/` | SHA-256 bằng `config_sha256` của bản kê Cổng B |

Không đưa lên OSF: bản kê Cổng B (chỉ đăng SHA-256), danh sách mã nhóm phát triển, mọi file dữ liệu, tài
liệu DUA. Không sửa gì trong dự án khi OSF đang lưu bản đăng ký, vì sửa lúc đó làm hỏng lần lưu.

## 3. Trình tự ngày khóa

1. Người thứ hai xác nhận SAP, config và foot v1 trong biên bản Tuần 14 mục 3.3, 5.4 và 5.5 (hướng ECG).
2. Có xác nhận ở mục 5.5 thì sửa đầu SAP: dòng trạng thái thành
   `> **Trạng thái: khóa, nội dung chốt 2026-12-28.**` (không ghi ngày đăng ký, vì lúc khóa chưa biết), dòng
   "Sửa 2026-12-27 (chờ xem lại)" thành "(chốt 2026-12-28)". `python scripts/paper1_gate_b.py check` không
   còn báo điểm nào mở.
3. Đưa vào `develop` qua pull request, CI xanh rồi merge. Merge kiểu nào (squash hay merge commit) thì
   commit khóa cũng là hash đầy đủ trên `develop` **sau** merge.
4. `git fetch origin`, đưa bản làm việc về đúng nội dung đã merge (SAP và config trong bản làm việc phải
   giống commit khóa), rồi chạy
   `python scripts/paper1_gate_b.py build --sap-commit <hash> --output <file ngoài Git>`. Script tự kiểm bản
   kê rồi in SHA-256 của bản kê, SAP và config. File đặt cùng chỗ với dữ liệu.
5. Đặt file ở mục 2 vào dự án OSF, tạo bản đăng ký, dán mục 4, điền các hash, nộp, chọn công khai ngay.
   Cả hai quản trị viên duyệt trong ngày.
6. Mở bản đăng ký bằng cửa sổ ẩn danh để kiểm đã công khai và có DOI.
7. Ghi đường dẫn OSF, commit khóa và các hash vào kế hoạch bài 1 mục 5 và báo cáo Tuần 14 bằng một commit
   riêng, không sửa SAP hay config.

## 4. Nội dung các ô

Thứ tự và tên ô theo mẫu. **(bắt buộc)** là ô OSF đòi phải điền.

### Metadata

**Title:** Does pulse arrival time add to PPG features for cuffless blood pressure tracking on later days
after a single cuff calibration? A preregistered secondary analysis

**Description:** Cuffless blood pressure (BP) devices are usually calibrated once against a cuff and then
track change. We ask whether the change in pulse arrival time (ΔPAT, from the ECG R-peak to the foot of the
PPG pulse) lowers the error of the tracked change in systolic and diastolic BP on a later day, when it is the
only input added to a model that already has the calibration BP, the time since calibration and four PPG
features. One locked analysis is run separately on two existing datasets: Aurora-BP (wrist PPG, return visit
about one day later) and CAS-BP Dataset-1 (finger PPG, 7, 14 and 21 days later; access requested, not yet
granted). The datasets are never merged. This plan was fixed before any BP value of either dataset was read.

**Contributors:** [điền trên OSF]

**License:** CC-By Attribution 4.0 International

**Subjects:** Medicine and Health Sciences; Engineering (Biomedical Engineering and Bioengineering)

**Tags:** blood pressure; cuffless; photoplethysmography; pulse arrival time; electrocardiography;
calibration; secondary data analysis

### Study Information

#### Research questions (bắt buộc)

RQ-A (primary). With calibration fixed to the cuff reading and the signals of the first measurement, how much
does adding ΔPAT to a model of four PPG features change the per-person mean absolute error (MAE) of ΔSBP and
ΔDBP on a later day, compared with the same model without ΔPAT? The question is answered separately for
Aurora-BP and CAS-BP, and separately for SBP and DBP.

RQ-B (secondary, CAS-BP only). Is the difference in error between these two models at day 21 different from
the difference at day 7?

#### Hypotheses (bắt buộc)

For person s, d_s = MAE_s(PPG + ΔPAT) − MAE_s(PPG) and d0_s = MAE_s(PPG + ΔPAT) − MAE_s(zero change), where
"zero change" predicts that BP stays at the calibration value. θ and θ0 are the means of d_s and d0_s over
people.

RQ-A, for each dataset and each outcome (directional). H1: θ < 0 and θ0 < 0, that is, the model with ΔPAT has a
lower error than the model without it and a lower error than predicting no change. H0: θ ≥ 0 or θ0 ≥ 0. Both
parts are needed for a claim (intersection–union test).

RQ-B (no direction). θ_B is the mean over people of d_s(day 21) − d_s(day 7). It is reported with a 95 %
confidence interval and is not part of the confirmatory tests.

Rationale. PAT contains the pulse transit time, which depends on arterial stiffness and pressure, but also the
pre-ejection period, which changes for other reasons. Whether it adds to PPG features after one calibration is
therefore an empirical question.

### Data Description

#### Datasets used (bắt buộc)

1. Aurora-BP (Microsoft Research; Mieloszyk et al., IEEE J Biomed Health Inform 2022;26(7):2864–2875).
Longitudinal: an initial laboratory visit and a return visit, 0.8 to 1.4 days apart in the released files.
Signals: lead I ECG, green PPG at the wrist, wrist tonometry and accelerometers, resampled to 500 samples per
second, with a cuff reading for each measurement. The release has 1,221 people in two protocols that are never
pooled here. The oscillometric protocol (548 people) is confirmatory: calibration and scored measurement are
both "Sitting arm lap" (seated, both arms resting on the thighs). The auscultatory protocol (673 people) is
descriptive: seated measurements, up to three scored rows per person. Ambulatory, post-exercise, supine and
standing measurements are not used, apart from two supine readings that describe the short-term repeatability
of the cuff.

2. CAS-BP Dataset-1 (Liu et al., IEEE J Biomed Health Inform 2023;27(9):4216–4227). Longitudinal: four days one
week apart (days 0, 7, 14 and 21), up to three sessions per day. Signals: ECG and four PPG wavelengths at the
finger (infrared, red, yellow, blue), about two minutes per session at 1,000 samples per second according to
the public documentation, with cuff readings by two observers before and after each session. The documentation
gives 1,272 people. Calibration is the first session of day 0, or the next valid one if the first is unusable;
every valid session of days 7, 14 and 21 is scored.

CAS-BP had not been received when this was registered. The values that need its files (number of sessions,
trimming of the recordings, shared cuff readings, PPG polarity, list of the development group) will be fixed in
a dated addendum, posted on OSF while the CAS-BP labels are still masked. The addendum fills in values and
changes no rule. If the data have not arrived by 20 February 2027, or if CAS-BP leaves this study for one of
the four reasons listed under "Assumption Violation", the paper uses Aurora-BP only and says so.

A development group of about 5 % of the people of each dataset (Aurora-BP: 28 oscillometric and 34 auscultatory
people, drawn with a fixed seed before any signal was opened) is used only to tune the signal processing
without BP. These people are in no model and no result.

#### Data availability (bắt buộc)

The dataset is available through protected access

#### Data access

Aurora-BP: open download on Zenodo; downloading means accepting a data use agreement (research only, no
redistribution, no joining with other data, no re-identification). CAS-BP: signed request with a protocol,
reviewed by the data access committee; use is limited to that protocol.

#### Data identifiers

Aurora-BP: https://doi.org/10.5281/zenodo.19099166 (version v1). CAS-BP: https://github.com/zdzdliu/CAS-BP and
https://doi.org/10.1109/JBHI.2023.3278168

#### Access date (bắt buộc)

Aurora-BP: 8 December 2026. CAS-BP: requested on 7 December 2026; not accessed at the time of registration.

#### Data collection procedures (bắt buộc)

Aurora-BP is described in Mieloszyk et al. 2022 (https://doi.org/10.1109/JBHI.2022.3153259) and at
https://github.com/microsoft/aurorabp-sample-data/blob/main/docs/README.md. Volunteers wore a tonometry device
and a watch-like optical device on the arm opposite the cuff. In the oscillometric protocol the reference was
an automatic ambulatory monitor; in the auscultatory protocol it was the mean of two observers. The article
reports 1,315 people recruited and 1,125 who completed the protocol with enough usable data, aged 21 to 85;
the release has 1,221 identifiers and the article does not explain the difference. People under 18, pregnant
women, prisoners and people who could not consent in English were excluded. The volunteers are not a probability
sample, and people who stopped because the devices were uncomfortable are missing.

CAS-BP is described in Liu et al. 2023 and in the documentation of the repository above. A prototype smartwatch
recorded ECG (which needs the thumb of the other hand on an electrode) and PPG at the index finger. The
reference was auscultation by two independent observers with a mercury sphygmomanometer. Some people miss
sessions because they dropped out or the signal was poor.

Limits that matter here. Aurora-BP recordings start about two minutes before the cuff measurement according to
the documentation, but no permitted column gives the time of cuff inflation, so we cannot verify that the
analysis window lies before it. The ECG and PPG are assumed to keep the same relative delay in both visits; the
files have no independent synchronisation mark. The files also carry no sign of repeated cuff measurements, so
these cannot be recognised.

#### Codebook

Aurora-BP: https://github.com/microsoft/aurorabp-sample-data/blob/main/docs/README.md (tables of the files
"measurements" and "participants"; protocol tables). CAS-BP: README.md and docs/README.md in
https://github.com/zdzdliu/CAS-BP (files ppg_ecg.csv and desc.csv).

### Variables

#### Manipulated variables

None. Both datasets are observational and no variable was manipulated by us.

#### Measured variables (bắt buộc)

Outcomes. ΔSBP and ΔDBP in mmHg: cuff value of the scored measurement minus cuff value of the person's
calibration measurement. Aurora-BP: the released columns "sbp" and "dbp". CAS-BP: the mean of the cuff readings
before and after the session, each the mean of the two observers.

Inputs shared by all models except "zero change" and "ΔPAT only". Calibration BP of the same outcome, and time
since calibration (Aurora-BP: actual number of days; CAS-BP: nominal 7, 14 or 21 days).

PPG features, each compared with the calibration recording: change in rise time from foot to peak (ms); change in
pulse width at 50 % of the amplitude (ms); log ratio of the pulse amplitudes; change in heart rate derived from
the PPG (beats per minute). They are computed from the PPG alone, so the model without ΔPAT uses no ECG.

ΔPAT (ms): change in PAT compared with the calibration recording. PAT of a beat is the time from the ECG R-peak to
the PPG foot. The foot is where the tangent at the steepest point of the systolic rise meets the horizontal line
through the start of that rise. PAT includes the pre-ejection period and is not called pulse transit time. The
electrodes are not in a standard lead, so "R-peak" is a conventional QRS timing point: the peak of the largest QRS
wave, upward or downward, or of the first of two waves about as tall. A pair of recordings timed on waves of opposite
direction gives no ΔPAT. When that wave is not the clinical R wave, a change in its delay after R between visits would
enter ΔPAT; this is not checked and will be reported as a limitation.

Value of a recording. Median over its valid beats, in a window from 50 s to 110 s after the start of the file for
Aurora-BP, and between the two cuff readings for CAS-BP. Filters: second-order zero-phase Butterworth, 0.5–40 Hz
for ECG and 0.5–8 Hz for PPG. A beat counts for PAT when it has an unambiguous foot and its PAT is between 80 and
400 ms; outlying beats are dropped by a median absolute deviation rule. Each quantity needs at least 10 valid
beats. A recording in which the median PAT of two neighbouring blocks of 10 beats differs by more than 20 ms gives
no PAT, so PAT needs at least 20 beats. This is checked on the beats left by the outlier rule, and once more on the
beats before that rule, where only a change to a new level that lasts counts.

Two detector settings can be tuned on the development group from a grid of six configurations that is fixed in
the plan (R-peak window; thresholds for an accepted and an ambiguous rise). The rule that picks one configuration,
its acceptance criteria and the single check on held-out development people are fixed too. They use beats marked
by two people and no BP value, ΔPAT or model error. The SHA-256 of the chosen configuration is posted on OSF
before the first dry run on scored people.

Descriptive variables, used only in the table of participants: age, sex, body mass index, hypertension status and
cardiovascular medication where the dataset has them.

#### Missing data

No value is imputed. All models of a comparison are scored on the same people, calibration measurements and rows;
a row without ΔPAT is left out of every model. The number of people and rows lost is reported for each step, in a
fixed order: file structure, time order, cuff, waveform file, signal window, PPG features, PAT, ECG polarity.
Losing ΔPAT may depend on BP (for example through poor perfusion), so the share of rows with PPG features but no
ΔPAT is reported together with the error of the PPG model on those rows.

What is known now, from file structure only: of the 548 oscillometric people, 501 outside the development group
have a recording for both measurements. This is an upper limit, because cuff validity and signal quality have
not been applied. For 224 of them both recordings have "optical_quality" of at least 0.65, a column that the main
analysis does not use. In the auscultatory protocol, 434 people have at least one scored measurement. For CAS-BP
nothing is known beyond the public documentation.

#### Unit of analysis

The person. A person is included when they are outside the development group, have a calibration measurement with a
valid cuff reading and usable signals, and have at least one scored measurement on a later day with both. A cuff
reading is valid when both values are present and finite, SBP is higher than DBP, and it carries no documented
error code. Usable signals means that PAT and all four PPG features can be computed.

Aurora-BP rows also need a readable time stamp, and return-visit rows must be later than the calibration
measurement. There is one calibration measurement per person, chosen only from the first visit or day 0, in a
fixed order. The sample size is whatever the datasets provide: at most 501 people for the confirmatory protocol of
Aurora-BP, and not yet known for CAS-BP.

#### Statistical outliers

No row is removed because of its BP value, except impossible readings as defined above. Cuff readings outside
60–260 mmHg (SBP) or 30–160 mmHg (DBP) are counted, and if there are any, one sensitivity analysis leaves them out.
No person is removed because of a large d_s. Outlying beats are handled inside the signal processing, before BP is
known.

#### Sampling weights

Neither dataset has sampling weights and none are used. When a model is trained, each person has a total weight of
1, divided equally over days and then over the rows of a day. In the results each person counts equally.

### Knowledge of Data

#### Prior Publication/Dissemination

None of the contributors has published, posted or presented work based on Aurora-BP or CAS-BP. [mỗi người đóng góp
xác nhận]

#### Prior knowledge (bắt buộc)

From publications (all contributors). We have read papers that use the same data and know their main results.
Aurora-BP: Mieloszyk et al. 2022 (SD of the SBP error 10.0 mmHg for a feature group with ECG timing and 10.1 mmHg
for a PPG-only group, auscultatory reference; a static model without signals was about as good); Cisnal et al. 2025
(best PAT model: SBP MAE 14.23 versus 13.04 mmHg when holding the resting value, p = 0.118; DBP MAE 9.67 versus
10.91 mmHg, p = 0.0018); Mehta et al. 2024; and two preprints from 2026 on calibrated PPG models without PAT
(Adewumi and Oladunni; Huang et al.). CAS-BP: Liu et al. 2023 (three calibrated "PTT" models: SBP MAE 9.20–9.26 mmHg
versus 8.46 mmHg for a calibrated baseline); Chen et al. 2026 (error grows from day 0 to day 21 after one
calibration). None of the papers that we could read in full reports a paired comparison in which ΔPAT is the only
added input and later days are scored after one calibration. Liu et al. 2024 uses both datasets, but we could read
only its abstract.

From the files of Aurora-BP (downloaded on 8 December 2026). What was read: table headers; for all people the
columns "pid", "phase", "measurement", "date_time", "duration", "optical_quality", "pressure_quality",
"waveform_file_path" and "waveforms_generated"; the names of the files in the two archives; and the number of rows
of "participants.tsv". What was not read: any BP column or observer column, the tonometry pressure signal, any value
of "features.tsv" or "participants.tsv". No waveform had been processed when this was registered. [mỗi người đóng
góp xác nhận]

Seen before the plan was locked. (1) "duration" and "pressure_quality" of all people were loaded together with the
other permitted columns on 8 December 2026. They were used for no decision. Since 10 December "pressure_quality" is
no longer read, and "duration" may be read only for the development group. (2) Counts of people by
"optical_quality" were seen before the arm position of the main analysis was chosen and before the threshold of
200 people for going on with the study was set. That threshold is a feasibility decision made after seeing the
counts, not a sample size calculation.

From the files of CAS-BP: nothing. Only the public documentation was read; the sample notebook in the repository was
not opened.

How the labels stay masked. The reading software only splits out permitted columns, refuses waveforms of people
outside the development group before this registration, and never writes BP values to logs or error messages. The
whole analysis is first run with synthetic labels. Code and software environment are then locked and the SHA-256 of
the lock file is posted on OSF. Labels are opened once per dataset, in two steps: a counting step that outputs only
the number of people and scored rows, used to fix the final significance level (posted on OSF), and then the
analysis. Aurora-BP labels are not opened while CAS-BP is still being prepared, so that the CAS-BP processing cannot
be influenced by Aurora-BP results.

### Analyses

#### Statistical models (bắt buộc)

The full plan (SAP) is attached in Vietnamese together with its configuration file. The text here is a summary; if
they differ, the locked SAP holds.

SAP: https://github.com/ndhuy1127/ppg-ecg-blood-pressure/blob/[sap_commit]/docs/protocol/sap_paper1_v0.md
Commit: [sap_commit]
SHA-256 of the SAP: [sap_sha256]
SHA-256 of configs/analysis/paper1_analysis_v1.json: [config_sha256]
SHA-256 of the Gate B lock manifest: [gate_b_manifest_sha256]

Models. For each dataset, protocol and outcome, ridge regression predicts ΔBP with these inputs. (a) Static:
calibration BP and time since calibration. (b) PPG: static plus the four PPG features. (c) PPG + ΔPAT: model (b)
plus ΔPAT. Models (b) and (c) differ only by ΔPAT. Two references: zero change (ΔBP = 0), and ΔPAT only
(ΔBP = β · Δ(1/PAT²), no intercept).

Training. Inputs are standardised on the training rows; the intercept is not penalised. The penalty is chosen from
13 values between 10^−3 and 10^3 by five inner folds, using the same per-person MAE as the results; ties go to the
largest penalty. Five outer folds are drawn by person, with fixed seeds, over everyone outside the development group
before any filter is applied. Every person is scored once, by a model that was not trained on them.

Error of a person. MAE_s is the mean absolute error over the rows of a day, then the mean over days. θ, θ0 and the
difference from the static model (θS) are means over people.

Test of RQ-A. For θ and for θ0, the one-sided p-value is the larger of a Student t p-value and a bootstrap-t p-value
(10,000 resamples of people). The p-value of an outcome is the larger of the two p-values (θ and θ0). Holm's method
is applied over SBP and DBP. Confirmatory: the oscillometric protocol of Aurora-BP, and CAS-BP. The auscultatory
protocol of Aurora-BP is reported next to it with 95 % intervals and no test.

Replication. An outcome is called replicated when the larger of its two dataset p-values passes Holm's method over
SBP and DBP. Only the two summary p-values are combined, never the data. This is done only if the CAS-BP data access
committee agrees to it in writing; otherwise the two results are only shown side by side.

RQ-B. θ_B is computed on people with valid rows on both day 7 and day 21, with a 95 % interval.

#### Effect size

Smallest differences in MAE that we consider relevant: 2 mmHg for SBP and 1.5 mmHg for DBP (δ). They are used to
read the confidence interval of θ in seven predefined groups (for example "improvement of at least δ", "equivalent
within δ", "inconclusive"). They are not test thresholds. No effect size is predicted.

#### Statistical power

The sample is fixed by the existing datasets, so no sample size was calculated. Before the labels are opened, the
probability of a claim will be simulated with the locked code for the oscillometric protocol of Aurora-BP: 50 %, 60 %,
70 %, 80 % and 90 % of 501 people (250 to 450) and of 224 people (112 to 201), correlations between outcomes of 0 and
0.6, and true effects of −δ and −2δ; 500 runs per setting. The results are posted on OSF before unblinding. They are
only reported and change no rule.

#### Inference criteria

One-sided tests with a familywise level of 2.5 % in each dataset. The smaller outcome p-value must be at most 1.25 %;
if it passes, the other must be at most 2.5 %. Confidence intervals are two-sided at the matching level (97.5 %, then
95 %) and are the envelope of a bootstrap-t and a Student t interval; the p-value decides.

Check of the type I error. Because the procedure has nested cross-validation, its error rate is checked by simulation
before the analysis step, with synthetic labels, at the real number of people: 2,000 runs for each scenario and each
correlation. The nominal level is kept when the one-sided 95 % upper limit of the rejection rate of each outcome is
at most 3.75 %, and the sum of these limits at half the level is at most 3.75 %. Otherwise the level becomes the
largest value of 2.25, 2.0, 1.75, 1.5, 1.25 and 1.0 % that brings the estimated error to 2.5 % or less, and this value
is confirmed once on an independent set of seeds. If that fails, the dataset is only described.

A statement that a model follows BP changes better than calibration BP and time alone is made only when the interval of
θS lies below 0. There is no error control across datasets or for secondary analyses, and the paper will say so.

#### Assumption Violation/Model Non-Convergence

Ridge regression has a closed-form solution, so convergence is not an issue. A training set with fewer than 20 people,
or without five usable inner folds, gives no prediction for the people of that outer fold; their number is reported.
If all d_s are equal or fewer than three people remain, there is no inference (p = 1, "inconclusive").

If the signal processing misses its acceptance criteria on the development group, or if the type I error check fails,
the dataset is described with 95 % intervals and no claim is made. This status cannot be changed later. The criteria
are: the QRS wave marked by two people found in at least 95 % of recordings and a median absolute R-peak error of at
most 4 ms; among the beats on which both people agree, a foot accepted by the detector in at least 80 %; and among
those accepted beats, the correct systolic rise in at least 95 %.

CAS-BP leaves this study only for one of four reasons, none of which uses BP values or results: access is denied; the
cuff readings turn out to belong to a person or a day and not to a session; the committee does not accept reporting the
two datasets side by side; or CAS-BP has not completed its masked dry run and code lock by 14 March 2027. The reason is
posted on OSF before the Aurora-BP labels are opened.

After this registration the SAP and its configuration are not edited. A change made before the labels are opened is a
numbered amendment posted on OSF before it is used. After the first label is opened nothing changes; unavoidable
deviations are listed, with results under both the old and the new rule where both can be run.

#### Reliability and Robustness Testing

Prespecified, reported next to the main result and outside the confirmatory tests (numbers as in SAP section 4.3):

- (2) the ΔPAT-only model against zero change and against PPG + ΔPAT;
- (3) same-day against later-day error, with models trained again on same-day rows;
- (5) another calibration: mean of the three sessions of day 0 (CAS-BP); one calibration per arm position (Aurora-BP);
- (6) CAS-BP sessions without a large difference between the cuff readings before and after (over 12 mmHg SBP or
  8 mmHg DBP);
- (7) gradient-boosted trees (XGBoost, fixed parameters) in place of ridge regression;
- (8) other types of confidence interval;
- (9) coverage of ΔPAT;
- (10) absolute MAE of every model, correlation, and share of errors within 5 and 10 mmHg;
- (12) Aurora-BP with the arm raised to heart level at both visits;
- (13) Aurora-BP recordings with "optical_quality" of at least 0.65;
- (14) a larger PPG set of eight features, with and without ΔPAT;
- valid cuff readings outside the ranges given under "Statistical outliers" left out, if there are any.

The second dataset is an independent replication with the same code. Points (3), (14), the cuff-range analysis, the
replacement of an invalid first session by the next valid one, and the replication p-value go beyond the wording of
the CAS-BP request. Each of them is run on CAS-BP only if the data access committee confirms it; the SAP states what
is done otherwise.

#### Exploratory analysis

- CAS-BP only: ΔPAT from the red, yellow or blue PPG in place of infrared, added to the same PPG model, on rows where
  all four can be computed; Holm's method over six tests.
- Appendix: within-person variability of PAT and of the PPG features between days with similar cuff readings.

Anything else will be labelled as exploratory in the paper. On CAS-BP it also needs approval from the data access
committee first.

## 5. Kiểm trước khi bấm nộp

- [ ] Không còn ngoặc vuông nào trong các ô; năm dòng SAP, commit và SHA-256 khớp kết quả của `build`.
- [ ] Đường dẫn SAP mở được bằng cửa sổ ẩn danh và là bản ghi "khóa, nội dung chốt 2026-12-28".
- [ ] SHA-256 của `sap_paper1_v0.md` và `paper1_analysis_v1.json` trong dự án OSF khớp bản kê.
- [ ] Từng người đóng góp xác nhận hai câu ở "Prior Publication" và "Prior knowledge" đúng với mình. Ai đã
      mở dạng sóng của nhóm phát triển thì sửa câu "No waveform had been processed" cho đúng.
- [ ] CAS-BP vẫn chưa nhận. Đã được cấp quyền thì sửa "Access date", "Datasets used" và "Prior knowledge",
      không đổi quy tắc nào (SAP mục 2, "Phụ lục CAS-BP").
- [ ] Dự án OSF không có danh sách mã người, dữ liệu, tài liệu DUA hay bản kê Cổng B.
- [ ] Danh sách người đóng góp và quyền đúng mục 1; chọn công khai ngay.
