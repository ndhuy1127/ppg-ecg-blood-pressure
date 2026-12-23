# Thiết bị đeo cổ tay ước lượng biến thiên huyết áp từ PPG và ECG


[![CI](https://github.com/ndhuy1127/ppg-ecg-blood-pressure/actions/workflows/ci.yml/badge.svg?branch=develop)](https://github.com/ndhuy1127/ppg-ecg-blood-pressure/actions/workflows/ci.yml)

**Thành viên mới:** đọc [Quy trình làm việc GitHub](docs/WORKFLOW.md) trước khi tạo commit hoặc Pull Request.


## Mục tiêu

Dự án xây dựng nguyên mẫu thiết bị đeo cổ tay và pipeline phân tích nhằm nghiên
cứu khả năng ước lượng biến thiên huyết áp giữa các phiên đo từ tín hiệu PPG và
ECG. Sản phẩm hiện chỉ phục vụ nghiên cứu, không phải thiết bị y tế và không
được dùng để chẩn đoán hay đưa ra quyết định điều trị.

## Câu hỏi nghiên cứu

Chi tiết trong
[docs/research_questions_v0.1.md](docs/research_questions_v0.1.md) (bài 2, thiết bị của nhóm;
câu hỏi của bài 1 trên dữ liệu công khai Aurora-BP và CAS-BP ở
[docs/research_questions_paper1.md](docs/research_questions_paper1.md)):

1. **RQ1 (câu hỏi chính):** Sau khi hiệu chuẩn bằng một lần đo cuff, việc bổ
   sung ECG để tính PAT có làm giảm sai số dự đoán ΔSBP và ΔDBP ở các phiên đo
   sau so với mô hình chỉ dùng PPG hay không?
2. **RQ2:** Sai số thay đổi bao nhiêu khi chuyển từ chia ngẫu nhiên theo cửa sổ
   (có rò rỉ dữ liệu) sang chia theo người và chia theo phiên đo?
3. **RQ3:** Từ chối dự đoán dựa trên SQI và độ bất định có cho sai số thấp hơn
   so với từ chối ngẫu nhiên ở cùng tỷ lệ giữ lại (coverage) không?

Trong dự án này, **PAT (Pulse Arrival Time)** là thời gian từ đỉnh R của ECG đến
chân sóng PPG. PAT gồm cả thời gian tiền tống máu (PEP), `PAT = PEP + PTT`, nên
**không được gọi là PTT**.

## Thành viên và trách nhiệm

| Thành viên | Trách nhiệm |
| --- | --- |
| Linh | Phần mềm, dữ liệu, mô hình, kiểm thử và CI |
| Đức Anh | Phần cứng, firmware, BOM, PCB và kiểm thử thiết bị |
| Huy | Xử lý tín hiệu, PAT, thống kê, protocol, tài liệu và bài báo |

Phân công chi tiết xem [docs/TEAM.md](docs/TEAM.md).

## Cấu trúc repository

- **configs/**: cấu hình dữ liệu, phần cứng và mô hình.
- **data/**: hướng dẫn quản lý dữ liệu và dữ liệu mẫu nhỏ đã ẩn danh.
- **docs/**: quy trình, kế hoạch, tài liệu nghiên cứu, protocol và đạo đức.
- **hardware/**: BOM, datasheet, sơ đồ nguyên lý, PCB, cơ khí và báo cáo thử.
- **firmware/**: ứng dụng nhúng, driver, board, header và kiểm thử.
- **software/**: nhập dữ liệu, tiền xử lý, xử lý tín hiệu, đặc trưng, mô hình,
  đánh giá và triển khai.
- **notebooks/**: khám phá dữ liệu và thí nghiệm có thể tái lập.
- **scripts/**: công cụ kiểm tra và tác vụ hỗ trợ.
- **tests/**: kiểm thử tự động.
- **reports/**: báo cáo tuần, hình và bản thảo bài báo.

## Cài đặt môi trường

Bắt buộc dùng **Python 3.11**: `pyproject.toml` khai báo
`requires-python = ">=3.11,<3.12"` và CI chạy Python 3.11. Có thể dùng một
trong hai cách:

### pip

Windows PowerShell (`py -3.11` chọn đúng Python 3.11 khi máy có nhiều bản):

~~~powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
~~~

Linux/macOS:

~~~bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
~~~

### Conda

~~~text
conda env create -f environment.yml
conda activate ppg-ecg-env
~~~

`requirements.txt`, `pyproject.toml` và `environment.yml` cố định phiên bản
`mat73==0.65` (reader PulseDB), `h5py==3.16.0` (đọc từng phần file `.mat` v7.3, thêm
2026-10-24), `pyserial==3.5` (logger đọc cổng serial, thêm 2026-10-24) và
`xgboost==3.2.0` (baseline B3). PyTorch chỉ cần cho B5 nên nằm riêng ở
`requirements-dl.txt`; không cài thì pytest bỏ qua `tests/test_b5_pipeline.py`.

## Chạy kiểm tra

Từ thư mục gốc của repository, sau khi kích hoạt môi trường:

~~~text
ruff check .
pytest -q
python scripts/check_environment.py
python -m pip check
~~~

Test firmware C (`tests/test_firmware_*.py`) cần một trình biên dịch C trên máy chạy test. Không có thì pytest **bỏ qua** các test này mà vẫn báo đạt (gần 190 test bị bỏ qua khi thử 2026-11-15); CI trên Ubuntu có sẵn `cc`. Trên Windows, đặt `CC` trỏ tới ziglang trong `.venv` (gói `ziglang`, cài riêng, không nằm trong `requirements.txt`) trước khi chạy `pytest`:

~~~text
$env:CC = "$PWD\.venv\Scripts\python.exe -m ziglang cc"   # PowerShell, từ thư mục gốc
pytest -q
~~~

Đường dẫn có dấu cách thì đặt phần đường dẫn trong ngoặc kép bên trong giá trị của `CC`.

CI bỏ qua hai nhóm test: `tests/test_b5_pipeline.py` (cần PyTorch, không có trong `requirements.txt`) và
các test vẽ cửa sổ thật trong `tests/test_session_app_screen.py` (cần màn hình). Sửa B5 hay ứng dụng buổi
đo thì chạy hai file này trên máy trước khi mở PR.

## Quy trình nhánh

Luồng tích hợp:

~~~text
dev/thanh-vien → develop → main
~~~

Mỗi người đồng bộ từ **develop**, làm việc trên nhánh cá nhân, tạo pull request
vào **develop** và chờ CI thành công. Chỉ tích hợp **develop** vào
**main** tại một mốc ổn định. Không làm việc trực tiếp trên **main**.

## Dữ liệu và bảo mật

Không commit dữ liệu ECG/PPG thật, dữ liệu định danh, dữ liệu nghiên cứu dung
lượng lớn, bí mật, token hay tệp môi trường. Chỉ dữ liệu mẫu nhỏ và đã ẩn danh
được phép đặt trong **data/sample/**. Dữ liệu nghiên cứu phải dùng
**subject_id**, **session_id** và **event_id**. Xem
[docs/DATA_POLICY.md](docs/DATA_POLICY.md) trước khi thêm dữ liệu.

## Trạng thái dự án

Cập nhật 2026-12-24, đang ở Tuần 14 (bắt đầu 2026-09-17). Đề tài gồm hai bài: bài 1 trên dữ liệu công
khai Aurora-BP và CAS-BP ([kế hoạch](docs/plans/PAPER1_PUBLIC_DATA_16W.md)), bài 2 trên thiết bị của nhóm
([đề cương đo](docs/protocol/protocol_outline_v0.2.md)). Tóm tắt theo mức bằng chứng:

| Mức | Nội dung |
| --- | --- |
| Có code và test (dữ liệu giả lập) | **Bài 1:** bộ đọc Aurora-BP che nhãn, xử lý tín hiệu, quy trình chỉnh với hai người đánh dấu, kiểm sai lầm loại I, phân tích chính và phụ trên Aurora-BP tới đủ bảng và hình ([SAP bài 1](docs/protocol/sap_paper1_v0.md)). **Bài 2:** ứng dụng buổi đo ([đặc tả](docs/protocol/session_app_spec_v0.md)), logger, ingest, mốc và PAT theo lần cuff, phân tích RQ1 theo [SAP v1](docs/protocol/sap_v1.md) ([pipeline](docs/protocol/device_session_pipeline.md)). **PulseDB:** reader, split theo người, baseline B0–B3, B5 và RQ2a |
| Đã chạy trên bo V1, không có huyết áp | Firmware ESP32-S3 với ba chip thật trên bo cổ tay từ 2026-11-26, bản nghiên cứu đóng băng ở `d4da796`; phép đo đồng bộ ECG–PPG trên bàn đạt, chốt 2026-12-10 (A8 không đánh giá được); vài lượt ghi thử trên thành viên nhóm ([báo cáo bring-up](hardware/test_reports/2026-11-20_v1_bringup.md)) |
| Đã chạy trên dữ liệu công khai | PulseDB, nhãn ABP xâm lấn, không phải cuff, chỉ chấm trên train và val: B0/B3 ([Tuần 5](reports/weekly/week_05/pulsedb_b3_v1/README.md)), B2 ([Tuần 6](reports/weekly/week_06/pulsedb_b2_v1/README.md)), B5 ([Tuần 7](reports/weekly/week_07/pulsedb_b5_v0/README.md)), RQ2a ([Tuần 8](reports/weekly/week_08/pulsedb_rq2a_v0/README.md)). Chưa chấm test. Aurora-BP: mới đếm số cặp từ các cột không phải huyết áp, Cổng A đạt ([Tuần 12](reports/weekly/week_12/README.md)) |
| Bản thảo | SAP bài 1 (khóa ở Cổng B, 27/12/2026); SAP v1 và [SQI v1](docs/protocol/sqi_specification_v1.md) của bài 2 (khóa trước buổi pilot đầu tiên); protocol v0.3; hồ sơ đạo đức; tổng quan tài liệu |
| Chưa có | Số đo huyết áp của nhóm, người tham gia, mô hình ΔBP đã học trên dữ liệu thật và mọi kết quả trả lời câu hỏi nghiên cứu của hai bài |

Kết quả trên dữ liệu giả lập chỉ kiểm tra code, không phải hiệu năng ước lượng
huyết áp. Kế hoạch từng tuần nằm trong [docs/plans/](docs/plans/README.md); trạng
thái và bằng chứng nằm trong báo cáo tuần tại [reports/weekly/](reports/weekly/).
