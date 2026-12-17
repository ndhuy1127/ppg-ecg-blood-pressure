# Bài 1: bản nháp Related Work v0

> **Ngày lập:** 2026-12-17. Bản nháp đầu, viết bằng tiếng Anh để đưa thẳng vào bản thảo; sửa cùng
> ngày sau một vòng rà soát từng câu với ghi chép nguồn.
>
> **Nguồn:** chỉ các bài đã có trong [tổng quan 2026-10-29](../literature/literature_update_2026-10-29.md)
> (bảng 3, mục 3.3, 3.4), [tổng quan 2026-10-14](../literature/literature_update_2026-10-14.md) (S4,
> S6) và [câu hỏi nghiên cứu bài 1](../research_questions_paper1.md) mục 4, 5, 7. Mã trong ngoặc
> vuông ([N6], [S4], …) là mã của tổng quan; danh mục tham khảo ở cuối. Mọi con số chép từ các tài
> liệu đó, không lấy từ trí nhớ. Tài liệu lệch với bài gốc thì sửa ở tổng quan trước, rồi sửa ở đây.
>
> **Phạm vi:** chưa có số liệu nào của bài 1; câu về bài 1 chỉ nói thiết kế trong
> [SAP bài 1](../protocol/sap_paper1_v0.md) (khóa ở Cổng B). Câu định vị theo câu hỏi nghiên cứu bài
> 1 mục 7, không viết "first". Chỗ đánh dấu `[citation needed: …]` hoặc `[to confirm: …]` phải xử lý
> trước bản thảo v1 (mục cuối). Tên gọi PTT, PAT giữ theo cách gọi của từng bài; quy ước của dự án
> là PAT = PEP + PTT.

## Text

### 2. Related work

**Calibrated estimators over time.** Pulse arrival time (PAT), measured from the ECG R peak to the
arrival of the pulse at a peripheral site, is the sum of the pre-ejection period (PEP) and the
pulse transit time (PTT) [citation needed: review defining PAT as PEP plus PTT]. PEP changes with
mental and physical stress [N11] and contributes to PAT changes during pharmacologically induced
BP rises [N9], so whether PAT adds BP information is an empirical question. For calibrated cuffless
estimators in general, several studies report that error grows with time since calibration. The
accuracy of an algorithm based on what its authors term PTT declined from 15 min to 2 weeks and
1 month after calibration in healthy participants and patients with heart disease [N45], and in a
study that extended PTT with an additional PPG feature, errors of every method increased
in participants re-measured the next day [N4]. On CAS-BP, a teacher–student model calibrated with
a cuff only at the first recording had an MAE about 2.1 mmHg higher at D+21 than at D [N59]. Not all
follow-ups show drift: a wearable PPG device showed no drift over six weeks in 30 patients with
hypertension [N34], and in a 28-day smartwatch study the drift within a calibration cycle was small
(−0.19/1.02 mmHg, SBP/DBP), whereas the mean difference reached 3.4/5.1 mmHg when the reference BP
was 10 mmHg away from the calibration point [N33]. The longest follow-up we found re-assessed
person-specific calibration models after one year in 10 participants: after outlier removal, a toe
PAT model had a lower SBP RMSE than a naïve baseline from the person's initial cuff readings (9.6 vs
12.7 mmHg), whereas a PPG-only DBP model was worse than that baseline (7.3 vs 4.8 mmHg) [N18]. These
studies used per-person calibration over several interventions, small samples or non-wrist sites,
and none compared a PPG model with the same model plus PAT, so whether the added value of PAT
changes with time since calibration remains open.

**Calibration-anchored baselines.** Once a cuff value is available, predictions anchored to it are
hard to improve on. In the study that introduced Aurora-BP, ridge models predicted the change from a
supine calibration to resting BP at the return visit. With an auscultatory reference across all
participants, the SD of SBP error was 10.0 mmHg for the "optical" feature group and 10.1 mmHg for the
PPG-only "smart watch" group, against 10.2 mmHg for a "static" baseline using the calibration BP and
time of day and 10.3 mmHg for a "zero" baseline that keeps the calibration value; the authors
described the benefit of the optical group as marginal [S4]. A recent review concluded that there is
no convincing evidence that waveform analysis or PAT adds substantial value beyond the calibration
cuff or demographic information, and called for rigorous comparisons with baseline models [N8].
Device outputs can also stay close to the calibration value. For a 24-h device using the interval
from the ECG to the finger PPG (termed PTT by its authors), the error was nearly linearly related to
the BP change from calibration [N22], and a wrist PPG device substantially underestimated the
reductions in home BP after medication escalation in three participants [N23]. In one deep model on
Aurora-BP, baseline BP was the largest contributor: removing it raised the MAE from 7.08/4.90 to
12.38/8.66 mmHg (SBP/DBP) [N54]. In an exploratory comparison on Aurora-BP, calibrated on the mean of the
first three auscultatory cuff readings and scored on same-session and return-visit readings together, a calibration
arm with elapsed time had an SBP MAE of 8.426 mmHg against 10.021 mmHg without it [N44]; both are
preprints. For these reasons, the present study reports every signal model next to zero-change and
a calibration-plus-time baseline.

**Studies on Aurora-BP and CAS-BP.** Both datasets pair wearable ECG and PPG with cuff references on
separate days [S4, N6]. On CAS-BP (finger PPG at four wavelengths, wrist–thumb ECG, auscultatory
reference at D, D+7, D+14 and D+21), models calibrated with day-D data were compared with a
calibrated AdaBoost baseline learned from initial BP and demographics (SBP MAE 8.46 mmHg). The best
calibrated learning model reached 7.38 mmHg (AdaBoost), whereas three per-person "PTT" models, two
of which use PAT, had 9.20–9.26 mmHg. Signal combinations were compared only for uncalibrated
AdaBoost (infrared PPG 9.99 vs ECG plus infrared PPG 9.90 mmHg, SBP), without a direct test between
the two [N6], so the calibrated results do not isolate the contribution of PAT. On Aurora-BP, six
per-person PAT models were calibrated on up to 11 first-session readings and scored on ambulatory
and return-visit readings together. Models could be fitted in 102 of 307 eligible participants, and
the scored set varied with the pulse-foot definition. The best PAT model had a numerically higher
SBP MAE than a resting-BP baseline (14.23 vs 13.04 mmHg, p = 0.118) and a lower DBP MAE (9.67 vs
10.91 mmHg, p = 0.0018); no PPG model was included [N19]. The closest design is a preprint that
compared feature blocks paired by participant after calibration on Aurora-BP, in which PAT was
missing and omitted [N44]. The released code of one deep model evaluated on both datasets takes
baseline BP as an input in its CAS-BP example [N20], and the abstract of another reports a
calibration mode [BP-LLaMA]; without the full texts we could not determine whether either isolates
PAT after calibration [to confirm: full text of N20 and BP-LLaMA]. Possible data leakage has been
raised for several large studies that report gains over baselines, including [N6] and [N20] [N8].

**Isolating the contribution of PAT.** Within our search, few studies add PAT alone to an otherwise
fixed set of PPG features. On surgical recordings from VitalDB, adding PAT to 14 PPG features
lowered the SBP MAE from 10.25 to 9.32 mmHg in patients with diabetes and from 9.06 to 8.30 mmHg in
those without. The paired test reported in that study compared PPG plus PAT with PPG plus heart
rate, and the per-person calibration means were computed over the whole recording within a single
operation, so the task differs from prediction at a later visit [N43]. In Aurora-BP, the "optical"
and "smart watch" groups differ in rPAT, 1/rPAT, beat length, an additional ECG-derived heart rate and
the source of heart rate variability (ECG instead of PPG), so their difference in the SD of SBP error does not isolate PAT [S4]. An
information analysis on Aurora-BP included rPAT and its change between postures but did not evaluate
calibrated prediction at a later visit [S6]. In surgical patients, two PPG morphology features were
more informative than PAT [N55], and in haemodynamically unstable patients with an invasive
reference, accuracy differed significantly between algorithms but not between feature sets
[N56]; neither
abstract reports a calibrated PAT ablation on a later day.

**Gap.** In summary, error increased with time since calibration in several studies but not in all
[N45, N59, N34], calibration-anchored baselines were hard to beat on Aurora-BP, at least for SBP
[S4, N19] (see also [N8]), and adding PAT to PPG features reduced error when calibration and test
data came from the same recording [N43]. Within the sources we searched (PubMed, Europe PMC and
OpenAlex, and web searches of PMC, arXiv, medRxiv and publisher sites up to 1 December 2026; on
11 December 2026, articles citing [N6] from June 2025 and articles citing [S4] from September 2026
on OpenAlex, and four queries on IEEE Xplore; Scopus and Web of Science were not searched, and
several studies on CAS-BP were available to us only as abstracts), we did not find a study that
estimates, paired by participant and on the same readings, the change in MAE from adding ΔPAT alone
to a fixed PPG input, with calibration taken from a single initial measurement and scoring
restricted to later visits. We address this question on Aurora-BP and CAS-BP separately, with
zero-change and static baselines and an analysis plan that will be fixed before the blood-pressure labels
are unmasked [to confirm: OSF registration and its date after Gate B]. The estimate applies to a ridge
model with four prespecified PPG features.

### References (draft)

- [N4] Ding X, Yan BP, Zhang YT, Liu J, Zhao N, Tsang HK. Pulse transit time based continuous
  cuffless blood pressure estimation: a new extension and a comprehensive evaluation. *Sci Rep*
  2017. doi:10.1038/s41598-017-11507-3
- [N6] Liu ZD, Li Y, Zhang YT, Zeng J, Chen ZX, Cui ZW, Liu JK, Miao F. Cuffless blood pressure
  measurement using smartwatches: a large-scale validation study. *IEEE J Biomed Health Inform*
  2023;27(9):4216–4227. doi:10.1109/jbhi.2023.3278168
- [N8] Mukkamala R, Shroff SG, Kyriakoulis KG, Avolio AP, Stergiou GS. Cuffless blood pressure
  measurement: where do we actually stand? *Hypertension* 2025.
  doi:10.1161/hypertensionaha.125.24822
- [N9] Finnegan E et al. Pulse arrival time as a surrogate of blood pressure. *Sci Rep* 2021.
  doi:10.1038/s41598-021-01358-4
- [N11] Pilz N, Patzak A, Bothe TL. The pre-ejection period is a highly stress dependent parameter
  of paramount importance for pulse-wave-velocity based applications. *Front Cardiovasc Med* 2023.
  doi:10.3389/fcvm.2023.1138356
- [N18] Yavarimanesh M, Block RC, Natarajan K, … Mukkamala R. Assessment of calibration models for
  cuff-less blood pressure measurement after one year of aging. *IEEE Trans Biomed Eng*
  2022;69(6):2087–2093. doi:10.1109/tbme.2021.3136492
- [N19] Cisnal A, Paez-Granados D, Pérez Turiel J, Fraile JC. Are PAT-based models suitable for
  continuous blood pressure monitoring in ambulatory settings? *Proc IEEE CBMS* 2025:1–6.
  doi:10.1109/cbms65348.2025.00046
- [N20] Liu ZD, Li Y, Zhang YT, … Miao F. HGCTNet: handcrafted feature-guided CNN and transformer
  network for wearable cuffless blood pressure measurement. *IEEE J Biomed Health Inform*
  2024;28(7):3882–3894. doi:10.1109/jbhi.2024.3395445
- [N22] Derendinger FC et al. Ability of a 24-h ambulatory cuffless blood pressure monitoring device
  to track blood pressure changes in clinical practice. *J Hypertens* 2024;42(4):662–671.
  doi:10.1097/hjh.0000000000003667
- [N23] Tan I et al. Evaluation of the ability of a commercially available cuffless wearable device
  to track blood pressure changes. *J Hypertens* 2023;41(6):1003–1010.
  doi:10.1097/hjh.0000000000003428
- [N33] Walzel S et al. Long-term accuracy and stability of blood pressure measurements from a
  smartwatch: prospective validation study. *Digit Health* 2026;12:20552076261415923.
  doi:10.1177/20552076261415923
- [N34] Proença M et al. Long-term stability and blood pressure change tracking with a cuffless
  wearable device in hypertensive patients. *Blood Press* 2026;35(1):2707794.
  doi:10.1080/08037051.2026.2707794
- [N43] Park S, Lee S, Park E, Lee J, Kim IY. Quantitative analysis of pulse arrival time and PPG
  morphological features based cuffless blood pressure estimation: a comparative study between
  diabetic and non-diabetic groups. *Biomed Eng Lett* 2023;13(4):625–636.
  doi:10.1007/s13534-023-00284-w
- [N44] Adewumi FG, Oladunni T. Context-augmented, session-calibrated blood pressure tracking from
  photoplethysmography. arXiv:2610.29091, 2026 (preprint).
- [N45] Ding XR, Zhang YT, Tsang HK. Impact of heart disease and calibration interval on accuracy
  of pulse transit time–based blood pressure estimation. *Physiol Meas* 2016;37(2):227.
  doi:10.1088/0967-3334/37/2/227
- [N54] Huang H, Peng X, Li X, Tang S, Zhu G, Yang X, Li H, Li Y, Zheng Y. Evaluating
  generalization and long-term stability of smartwatch-based cuffless blood pressure monitoring.
  arXiv:2610.39394, 2026 (preprint).
- [N55] Yang SM, Sohn J, Lee S, Lee J, Kim HC. Estimation and validation of arterial blood pressure
  using photoplethysmogram morphology features in conjunction with pulse arrival time in large open
  databases. *IEEE J Biomed Health Inform* 2021;25(4):1018–1030. doi:10.1109/jbhi.2020.3009658
- [N56] Kasbekar et al. Optimizing the input feature sets and machine learning algorithms for
  reliable and accurate estimation of continuous, cuffless blood pressure. *Sci Rep* 2023;13.
  doi:10.1038/s41598-023-34677-9
- [N59] Chen H, Zeng Z, Zhang Y, Lyu L, Chan RHM, Zhang YT. Multi-wavelength photoplethysmographic
  assessment of fingertip vasculature for auto-calibrated cuffless blood pressure monitoring.
  *IEEE J Biomed Health Inform* 2026;30(1):303–314. doi:10.1109/JBHI.2025.3587042
- [BP-LLaMA] Liu et al. *IEEE Trans Comput Biol Bioinform*, early access 2026.
  doi:10.1109/tcbbio.2026.3748973 (tổng quan chưa đặt mã N)
- [S4] Mieloszyk R et al. A comparison of wearable tonometry, photoplethysmography, and
  electrocardiography for cuffless measurement of BP in an ambulatory setting. *IEEE J Biomed
  Health Inform* 2022;26(7):2864–2875. doi:10.1109/JBHI.2022.3153259
- [S6] Mehta S et al. Examining the challenges of BP estimation via photoplethysmogram. *Sci Rep*
  2024;14:18318. doi:10.1038/s41598-024-68862-1

## Bảng kiểm nguồn

### Nguồn đã dùng và mức đọc

| Mã | Dùng cho | Mức đọc (theo tổng quan) |
| --- | --- | --- |
| N4 | Sai số tăng ở người đo lại hôm sau | Toàn văn, đọc 100 000/137 802 ký tự; số người đo lại chưa đối chiếu nên không ghi |
| N6 | Baseline có hiệu chuẩn, mô hình tốt nhất, mô hình "PTT"; so tổ hợp tín hiệu ở AdaBoost không hiệu chuẩn | Toàn văn; kiểm lại Bảng IV, A2 ngày 2026-12-11 |
| N8 | Kết luận tổng quan; nguy cơ rò rỉ ở N6, N20 | Toàn văn trừ phụ lục và hình |
| N9 | PEP góp vào thay đổi PAT khi truyền phenylephrine | **Chỉ abstract** |
| N11 | PEP đổi theo stress tinh thần và gắng sức | **Chỉ abstract** |
| N18 | Mô hình hiệu chuẩn sau 1 năm, 10 người | Toàn văn |
| N19 | Mô hình PAT so với baseline lúc nghỉ trên Aurora-BP | Toàn văn bản tác giả |
| N20 | Ví dụ CAS-BP trong code nhận BP nền | **Abstract và kho code**; toàn văn đóng |
| N22 | Sai số gần tuyến tính theo ΔBP | **Abstract** và đoạn Methods |
| N23 | Thiết bị PPG đánh giá thấp mức giảm BP do tăng thuốc | **Chỉ abstract** |
| N33 | Trôi nhỏ, sai số theo khoảng cách tới điểm hiệu chuẩn | **Chỉ abstract** |
| N34 | Không thấy trôi trong 6 tuần | **Chỉ abstract** |
| N43 | Thêm riêng PAT vào 14 đặc trưng PPG; kiểm định ghép cặp so với PPG + HR | Toàn văn tới phần Kết quả |
| N44 | Thiết kế gần nhất trên Aurora-BP; biến thời gian | Toàn bộ phần chính; **preprint**; Bảng S10 chưa xem |
| N45 | Sai số tăng theo khoảng hiệu chuẩn | **Chỉ abstract** |
| N54 | BP nền đóng góp lớn nhất | Abstract và bản HTML, **chưa đối chiếu bảng**; **preprint** |
| N55 | Hai đặc trưng hình thái PPG vượt PAT | **Chỉ abstract** |
| N56 | Khác có ý nghĩa giữa thuật toán, không có ý nghĩa giữa bộ đặc trưng | **Chỉ abstract** |
| N59 | MAE tăng khoảng 2,1 mmHg từ D tới D+21 trên CAS-BP | Toàn văn; số chép từ lời văn |
| BP-LLaMA | Có chế độ hiệu chuẩn trên hai bộ | **Chỉ abstract** |
| S4 | Baseline zero và static; nhóm "optical" khác "smart watch" ở nhiều đặc trưng | Toàn văn |
| S6 | Phân tích thông tin có rPAT trên Aurora-BP | Toàn văn (PMC) |

### Nguồn chưa dùng và lý do

- N46, N47, N48, N52 (bước sóng), N49, N50 (độ lặp lại qua ngày): thuộc phân tích phụ; đưa vào
  Methods hoặc Discussion, không vào phần định vị chính.
- N60, SO-MoE, BpBLS, bài few-shot trên CAS-BP: mới đọc abstract; abstract không nói rõ mốc hiệu
  chuẩn và ngày chấm (N60 còn không nói tới ECG, PAT); nhắc chung ở câu phạm vi tra cứu, không đưa vào lập luận.
- N21, N31, N32 và các bài PPG theo dõi nhiều ngày ở mục 3.2: chỉ có PPG; N23, N33, N34, N54 đã đủ
  cho hai ý "đầu ra bám mốc hiệu chuẩn" và "không phải nghiên cứu nào cũng thấy trôi". Có thể thêm
  nếu tạp chí muốn phần này dài hơn.
- N1–N3, N25–N29 (PAT khi làm nghiệm pháp): thuộc bài 2.

### Chỗ còn thiếu

| Chỗ | Cần gì | Cụm từ tìm |
| --- | --- | --- |
| Câu đầu đoạn 1 | Tổng quan định nghĩa PAT = PEP + PTT; không trích S4 cho câu này (tổng quan mục 3.3) | "pulse arrival time pre-ejection period pulse transit time review" |
| N20, BP-LLaMA | Toàn văn để xác nhận có hay không phép bỏ riêng PAT sau hiệu chuẩn | Qua thư viện trường hoặc xin tác giả |
| Câu đăng ký trước | Đường dẫn OSF và ngày đăng ký | Có sau Cổng B (27/12/2026) |
| Câu phạm vi tra ở đoạn Gap | Tra lại ngay trước khi nộp; Scopus, Web of Science nếu trường có quyền | Như mục 2 của tổng quan |

### Câu dựa trên abstract hoặc preprint

- Đoạn 1: N9, N11, N33, N34, N45 chỉ abstract.
- Đoạn 2: N22, N23 chủ yếu theo abstract; N54, N44 là preprint, N54 chưa đối chiếu bảng.
- Đoạn 3: N20, BP-LLaMA không có toàn văn.
- Đoạn 4: N55, N56 chỉ abstract.

Trước bản thảo v1 phải đọc toàn văn các bài này hoặc bỏ câu tương ứng.
