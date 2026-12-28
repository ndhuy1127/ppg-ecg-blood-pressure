# Evaluation — chỉ số sai số huyết áp

Ngoài `bp_metrics.py` (dưới đây) và `subject_bootstrap.py`, thư mục có
[fiducial_agreement.py](fiducial_agreement.py) (Tuần 5): so mốc R/foot tự động với
đánh dấu tay; chỉ nhận bản ghi train/val, mốc tay trên dữ liệu thật chỉ ở train. Mô tả đầu vào/đầu ra ở
[week05_fiducials_pat_validity.md](../../docs/protocol/week05_fiducials_pat_validity.md),
mục 4.

[run_registry.py](run_registry.py) (Tuần 6, 2026-11-07): đọc `report.json` của runner
B2/B3 thành dòng truy vết được và so độ lệch giữa các seed; dùng bởi
`scripts/collect_runs.py` và `scripts/run_b3_multiseed.py`
([experiment_tracking.md](../../docs/protocol/experiment_tracking.md)).

[fiducial_gate.py](fiducial_gate.py) (Tuần 5): cổng nghiệm thu mốc đăng ký trước.
`gate` chấm mọi phương án trên nhóm chọn, giữ phương án đạt mọi ngưỡng có MAE trung
bình theo người thấp nhất, rồi chỉ chấm phương án đó một lần trên nhóm xác nhận;
`repeatability` so hai lượt đánh dấu của cùng người cách nhau ít nhất `min_days`.
Ngưỡng nằm trong khối `acceptance` của `configs/data/week05_fiducials.json`; mô tả ở
[week05_fiducials_pat_validity.md](../../docs/protocol/week05_fiducials_pat_validity.md),
mục 9.

## Bài 1 (Aurora-BP, CAS-BP)

Theo [SAP bài 1](../../docs/protocol/sap_paper1_v0.md); thêm và sửa 2026-12-24.

| File | Vai trò |
| --- | --- |
| [paper1_config.py](paper1_config.py) | So config phân tích với hằng số của code, từng giá trị một |
| [paper1_tuning.py](paper1_tuning.py) | Quy trình chỉnh trên nhóm phát triển (mục 5): năm bước, mỗi bước ghi một file có SHA-256 của file trước nó |
| [paper1_marking_page.py](paper1_marking_page.py), [paper1_marking_page.html](paper1_marking_page.html) | Trang đánh dấu cho từng người và trang xem lại chung |
| [paper1_models.py](paper1_models.py) | Chia fold, Ridge, dự đoán ngoài fold (mục 3.1, 6) |
| [paper1_inference.py](paper1_inference.py) | MAE theo người, trọng số, giá trị p, Holm (mục 4.1, 7, 8) |
| [paper1_simulation.py](paper1_simulation.py) | Kiểm sai lầm loại I và bảng khả năng phát hiện trên huyết áp mô phỏng (mục 7), chia ra nhiều tiến trình |
| [paper1_boundary.py](paper1_boundary.py) | Các bước tìm biên của c và k; bộ đọc dùng lại để kiểm file mức quyết định |
| [paper1_size_runs.py](paper1_size_runs.py) | Tập nguồn, báo cáo Cổng C, file mức quyết định (mục 2, 7) |
| [paper1_rows.py](paper1_rows.py) | Nhãn ΔBP và hàng chấm của phân tích chính và của từng endpoint tự chọn hàng (mục 3, 4.3, 4.4) |
| [paper1_analysis.py](paper1_analysis.py) | Phân tích chính, quyết định, endpoint 2, 3, 5, 7–14 của Aurora-BP (mục 4, 8, 9); phần của CAS-BP chờ bộ đọc |
| [paper1_flow.py](paper1_flow.py) | Mất mẫu từng bước, kiểm tín hiệu, bảng mô tả người, σ_rep (mục 5, 9–11) |
| [paper1_analysis_runs.py](paper1_analysis_runs.py) | Lần chạy pha phân tích, lần chạy thử, bảng sai lệch, provenance (mục 2, 11) |
| [paper1_report.py](paper1_report.py) | Bảng và hình vẽ từ `report.json` (mục 11) |
| [paper1_trial.py](paper1_trial.py) | Người SYNTHETIC sinh từ seed, có sẵn các lỗi hay gặp để thử từng bước mất mẫu |

Thứ tự của quy trình chỉnh, làm trên phần chỉnh trước rồi phần giữ lại:

1. Lập mẫu đánh dấu từ cấu trúc file (`write_sample_file`), trước khi chạy bộ tìm.
2. Mỗi người mở trang của mình, đánh mọi R và sườn PPG, lưu một file nhãn. Trang không lưu gì trong
   trình duyệt: phải bấm lưu nháp trước khi đóng.
3. Hai người cùng xem lại, chỉ trên ECG, các R chưa ghép được hay cách nhau dưới 0,4 s.
4. Khóa R chuẩn và sườn đồng thuận (`write_reference_file`), rồi mới chạy bộ tìm trên phần đó.
5. Chọn cấu hình (`run_tuning_selection`): cấu hình đầu tiên đạt trên phần chỉnh được kiểm đúng một
   lần trên phần giữ lại; file `paper1_holdout_checked.json` cạnh danh sách người của phần giữ lại ghi
   lại lần kiểm đó, nên một lần kiểm khác bị từ chối, kể cả ở thư mục khác. File cấu hình tín hiệu
   luôn được ghi, kể cả khi trượt.

Thử cả năm bước bằng tín hiệu tổng hợp:
`python scripts/paper1_tuning_tool.py synthetic-demo --output-dir tmp/marking_demo`. Trang đánh dấu
của bản ghi thật chứa dạng sóng của người tham gia: để cùng chỗ với dữ liệu, ngoài Git.

## Chỉ số huyết áp

[bp_metrics.py](bp_metrics.py) chứa hàm đánh giá và các lớp chứa kết quả.
Demo/pipeline gọi hàm với nhãn và dự đoán; chạy riêng file không tự tạo dữ liệu
hay in báo cáo.

## Đầu vào

Hàm chính: `evaluate_bp(reference, predictions, subject_ids)`.

| Đối số | Dữ liệu cần cung cấp |
| --- | --- |
| `reference` | Nhãn tham chiếu, số thực hữu hạn `(n, 2)` |
| `predictions` | Dự đoán, cùng shape `(n, 2)` với reference |
| `subject_ids` | Chuỗi mã người giả danh `(n,)` để tổng hợp theo người |

Cột theo thứ tự **[SBP, DBP]**, đơn vị **mmHg**, `n >= 1`. Sai số là
`prediction - reference`. Đầu vào thiếu, sai shape hoặc NaN/Inf gây
`ValueError`; hàm không tự bỏ dòng. Caller phải kiểm tra đơn vị quan sát và
trùng cuff event trước khi gọi; hàm không nhận event ID hay thông tin split.

## Nội dung và kết quả trả về

| Thành phần trong file | Vai trò |
| --- | --- |
| `TARGETS` | Thứ tự hai đầu ra `SBP`, `DBP` |
| `ErrorMetrics` | Chứa `n`, `mae`, `bias`, `sd` cho một nhóm mẫu và một đầu ra |
| `SubjectBalancedMetrics` | Chứa `n_subjects`, MAE và bias trung bình đều theo người |
| `BPEvaluation` | Gom các cách tổng hợp vào một đối tượng kết quả |
| `_summarize(errors)` | Hàm phụ tính MAE/bias/SD cho một nhóm sai số |
| `evaluate_bp(...)` | Kiểm tra input, tính sai số, nhóm theo người và trả `BPEvaluation` |

MAE là trung bình độ lớn sai số; bias là trung bình sai số có dấu. SD là độ
lệch chuẩn mẫu của sai số (`ddof=1`). Tính riêng SBP/DBP. Với một mẫu,
`sd=None` (JSON `null`); không thay bằng 0.

| Trường trong `BPEvaluation` | Ý nghĩa |
| --- | --- |
| `sample_weighted` | Metrics từ tất cả dòng; người có nhiều dòng ảnh hưởng nhiều hơn |
| `by_subject` | Metrics riêng cho mỗi ID, kèm số mẫu của người đó |
| `subject_balanced` | Trung bình đều MAE/bias của từng người; không có SD macro |

## Ví dụ sử dụng với dữ liệu giả lập

Chạy trong Python từ Git root:

```python
from software.evaluation.bp_metrics import evaluate_bp

result = evaluate_bp(
    reference=[[120, 80], [120, 80], [120, 80]],
    predictions=[[118, 81], [120, 79], [122, 83]],
    subject_ids=["SYN_A", "SYN_A", "SYN_A"],
)
print(result.sample_weighted["SBP"])
# ErrorMetrics(n=3, mae=1.3333333333333333, bias=0.0, sd=2.0)
```

Để xem toàn bộ JSON bằng nút VSCode, chạy
[demo_week_03_baselines.py](../../scripts/demo_week_03_baselines.py).
File metrics không chứa dataset, không tự đọc/ghi dữ liệu hay lưu báo cáo;
dữ liệu tham chiếu, dự đoán và kết quả chỉ được xử lý trong bộ nhớ.

Công thức đầy đủ và cách xử lý đo lặp nằm trong
[quy ước phương pháp](../../docs/protocol/week_03_baselines_metrics.md).
SD mô tả không phải CI; module này không tính bootstrap (xem
[subject_bootstrap.py](subject_bootstrap.py)), beta, Pearson ΔBP,
Bland–Altman (cho đo lặp: [repeated_agreement.py](repeated_agreement.py)) hay coverage.
