# Bảng so sánh và đề xuất chọn máy đo huyết áp (Tuần 14)

> Ngày lập: 2026-12-23 · Người lập: Đức Anh · Người duyệt/chốt: Huy (Linh review chéo nếu cần)
>
> Theo kế hoạch Tuần 14 (`docs/plans/WEEK_14.md` trên `origin/develop`) và [SAP v1](../protocol/sap_v1.md) mục 13 điểm 14, 18. **Không chuyển tuần nữa**; chốt model để mua/mượn và kiểm vận hành cùng ứng dụng buổi đo ở Tuần 15.

## 1. Mục tiêu và tiêu chí chọn

Theo [SAP v1](../protocol/sap_v1.md) mục 13 điểm 14 và 18:

1. **Thẩm định lâm sàng đã công bố:** ưu tiên các model đạt chuẩn quốc tế **ISO 81060-2:2018 / 2019** (hoặc **AAMI/ESH/ISO Universal Standard**) và có mặt trên danh sách độc lập như **STRIDE BP**.
2. **Độ lệch chuẩn sai số / độ lặp lại nhỏ:** nhiễu cuff làm giảm khả năng đạt kết luận chính nhiều hơn hầu hết các lựa chọn thiết kế khác ngoài M6.
3. **Đủ cỡ vòng bít cho người trưởng thành:** ưu tiên vòng bít dải rộng **22–42 cm**, và có khả năng mua thêm vòng bít cỡ nhỏ **S (17–22 cm)** nếu có người tham gia bắp tay nhỏ.
4. **Hỗ trợ chế độ đo đơn chuẩn:** tắt các chế độ tự động đo lặp 3 lần liên tiếp (ví dụ *SmartMAM*) để khớp đúng lịch bơm cuff `M0 × 2, M1 × 1, M2 × 1` trong `session_app.py`.

## 2. Bảng so sánh 3 model đạt ISO 81060-2

| Tiêu chí | **Omron HEM-7156** | **Omron HEM-7361T** | **Microlife BP B3 AFIB (`BP3KT1-3N`)** |
| --- | --- | --- | --- |
| **Tiêu chuẩn & nghiên cứu validation** | **ISO 81060-2:2018** (bài dẫn cả bản :2013, xem nguồn) — Balmores et al., *Philippine Journal of Cardiology* 2025 | **ISO 81060-2:2018 + Amd.1:2020** — Zhou et al., *Blood Pressure Monitoring* 2025 | **ANSI/AAMI/ISO 81060-2:2019** — Beime et al., *Blood Pressure Monitoring* 2021 |
| **Tiêu chí 1 (Mean ± SD so với chuẩn nghe tim, mmHg)** | SBP: `3,4 ± 7,4`<br>DBP: `2,0 ± 8,0` (SD đúng bằng giới hạn 8 của tiêu chí 1) | SBP: `−2,56 ± 6,35`<br>DBP: `−3,18 ± 5,67` | SBP: `0,70 ± 7,05`<br>DBP: `−0,85 ± 4,70` |
| **Tiêu chí 2 (SD trung bình theo người, mmHg)** | SBP: `3,3 ± 5,3`<br>DBP: `1,9 ± 6,6` | SBP: SD `5,33`<br>DBP: SD `5,32` | SBP: SD `5,87` (`0,70 ± 5,87`)<br>DBP: SD `4,19` (`−0,85 ± 4,19`) |
| **Cỡ vòng bít** | IntelliWrap 360° **22–42 cm**, bài validation 2025 cũng nhận bắp tay `22–42 cm`; kiểm tra thêm phụ kiện S (`17–22 cm`) nếu cần | IntelliWrap 360° **22–42 cm** (bản thương mại VN); lưu ý bài validation 2025 thử nghiệm trên vòng bít `17–36 cm` | M–L **22–42 cm**; có bán rời cỡ S (`17–22 cm`) |
| **Lưu ý vận hành với buổi đo** | Đo đơn chuẩn, có đèn báo quấn đúng vòng bít và báo lỗi cử động | Đo đơn chuẩn; có Bluetooth (*OMRON connect*) + cảnh báo AFib (không bắt buộc dùng app khi thu) | Có chế độ *SmartMAM* (tự đo 2–3 lần); **phải tắt SmartMAM**, dùng chế độ đo đơn chuẩn để khớp lịch `M0×2, M1×1, M2×1` |
| **Giá tham khảo (VN)** | **1,25 – 1,50 triệu VND** | **2,50 – 2,95 triệu VND** | **1,78 – 2,40 triệu VND** |
| **Nơi mua / mượn** | Nhà thuốc Long Châu, Phương Chính, Minh Châu, đại lý Omron VN (hoặc mượn phòng thí nghiệm / bộ môn / người quen) | Nhà thuốc Long Châu, Phương Chính, Minh Châu, Aeon (hoặc mượn phòng thí nghiệm / bộ môn) | Nhà thuốc Long Châu, An Khang, Pharmart, đại lý Microlife VN (hoặc mượn phòng thí nghiệm / bộ môn) |

> **Nguồn số liệu:**
> - **Omron HEM-7156:** Balmores, B. A., Oliva, R. V., David-Ona, D. I., et al. (2025), *Philippine Journal of Cardiology* 53(2):52–57, [DOI 10.69944/pjc.2ccc1e7fb5](https://doi.org/10.69944/pjc.2ccc1e7fb5); 85 người, bắp tay 22–42 cm. Đã đối chiếu số liệu với bài gốc 2026-12-24. Tên bài và phần quy trình ghi ISO 81060-2:2018, phần kết luận ghi bản :2013. Omron Philippines tài trợ không ràng buộc.
> - **Omron HEM-7361T:** Zhou, Y., Wang, X.-Y., Zhou, Y., Li, Y., & Wang, J.-G. (2025), *Blood Pressure Monitoring* 30(5):236–242, [DOI 10.1097/MBP.0000000000000756](https://doi.org/10.1097/MBP.0000000000000756), ISO 81060-2:2018 + Amd.1:2020. Đã đối chiếu số liệu với tóm tắt trên [PubMed](https://pubmed.ncbi.nlm.nih.gov/40439697/) 2026-12-24.
> - **Microlife BP B3 AFIB (`BP3KT1-3N`):** Beime, B., et al. (2021), *Blood Pressure Monitoring*, [PubMed 33734119](https://pubmed.ncbi.nlm.nih.gov/33734119/), ANSI/AAMI/ISO 81060-2:2019. Đã đối chiếu số liệu với [trang của Microlife](https://www.microlife.com/professional-products/validations-clinical-studies/validation-of-the-microlife-bp-b3-afib-in-adults-and-adolescents-according-to-the-ansi-aami-iso-81060-22019-protocol) 2026-12-24; trang này không ghi cỡ vòng bít dùng trong nghiên cứu.
> - Giá thị trường Việt Nam tham khảo ngày 2026-12-23 tại các chuỗi nhà thuốc và đại lý chính hãng; có thể thay đổi theo chương trình khuyến mãi.

## 3. Lưu ý khoa học về độ lặp lại (`σ_rep` vs `SD` validation)

- `SD` công bố trong các nghiên cứu **ISO 81060-2** là độ lệch chuẩn của hiệu số **máy − chuẩn nghe tim** (`σ_err`), **không phải** trực tiếp độ lặp lại nội người (`σ_rep`).
- `σ_rep` thực tế dùng để tính `δ` sẽ được nhóm ước lượng từ các **cặp M0 trong pilot** theo [SAP v1](../protocol/sap_v1.md) mục 13 điểm 18 (`σ_rep = SD(M0₂ − M0₁) / √2`, tính riêng SBP và DBP).

## 4. Đề xuất và phương án mua/mượn

- **Nếu ưu tiên SD thấp nhất theo SAP v1 mục 13 điểm 14:**
  - Chọn **Omron HEM-7361T** (SBP SD Tiêu chí 1 thấp nhất `6,35 mmHg`; Tiêu chí 2 cân bằng `5,33 / 5,32 mmHg`) — lưu ý kiểm tra kỹ mã vòng bít đi kèm bản VN (`22–42 cm`) khác với cỡ thử nghiệm `17–36 cm` trong bài validation 2025.
  - Hoặc chọn **Microlife BP B3 AFIB (`BP3KT1-3N`)** (DBP SD Tiêu chí 1 thấp nhất `4,70 mmHg`, Tiêu chí 2 `4,19 mmHg`, giá mềm hơn; **nhớ tắt SmartMAM** trước khi đo).
- **Nếu ưu tiên tiết kiệm ngân sách:** chọn **Omron HEM-7156** (`1,25–1,50 triệu VND`), vẫn có vòng bít 360° rộng `22–42 cm`, đạt ISO 81060-2:2018 và có báo quấn đúng vòng bít.
- **Phương án mượn trước khi mua:** kiểm tra phòng thí nghiệm / bộ môn / người quen có sẵn một trong 3 model trên (đúng mã, vòng bít còn nguyên vẹn và còn hạn kiểm tra cơ khí) trước khi đặt mua mới.

## 5. Quyết định chốt (điền ngày 24/12/2026)

| Hạng mục | Giá trị chốt |
| --- | --- |
| Model máy đo huyết áp chốt | **Microlife BP B3 AFIB (`BP3KT1-3N`)** |
| Cỡ vòng bít kèm theo (và cỡ mua thêm nếu có) | M–L 22–42 cm kèm máy; không mua cỡ S (17–22 cm) vì không nằm trong cỡ đã thẩm định của máy |
| Hình thức (Mua mới / Mượn) & nguồn | Mượn nếu có đúng mã, vòng bít còn tốt và còn hạn kiểm tra; không có thì mua mới (1,78–2,40 triệu VND). Nguồn ghi khi nhận máy |
| Ngày chốt & người duyệt | 2026-12-24; Huy xác nhận trước khi mua |
| Kiểm khi nhận máy | Mã `BP3KT1-3N` trên nhãn máy và cỡ vòng bít 22–42 cm in trên vòng bít; khác thì quay lại mục 2 |
| Ghi chú kiểm vận hành Tuần 15 | Tắt SmartMAM; thử 1 buổi cùng `session_app.py`, kiểm mỗi lần bấm chỉ bơm một lần |

**Lý do chọn.** SAP v1 mục 13 điểm 14 ưu tiên SD lặp lại nhỏ. Các bài không công bố số này, nhưng tách được
gần đúng từ hai tiêu chí: tiêu chí 1 lấy SD của từng hiệu (3 hiệu mỗi người), tiêu chí 2 lấy SD của trung bình
3 hiệu. Nếu hiệu gồm phần lệch cố định của mỗi người và phần dao động từng lần đo thì
`σ_lần đo = √(1,5 × (SD₁² − SD₂²))`. Phần lệch cố định triệt tiêu khi tính ΔBP so với `BP₀` của chính người đó;
phần dao động thì không.

| Model | Dao động từng lần đo (SBP; DBP), mmHg | Lệch cố định giữa người (SBP; DBP), mmHg | Vòng bít đã thẩm định |
| --- | --- | --- | --- |
| Omron HEM-7156 | 6,3; 5,5 | 3,8; 5,8 | 22–42 cm (bài gốc) |
| Omron HEM-7361T | 4,2; 2,4 | 4,7; 5,1 | **17–36 cm** (bài gốc và STRIDE BP); bản bán ở VN kèm loại 22–42 cm |
| Microlife BP B3 AFIB | 4,8; 2,6 | 5,2; 3,9 | **22–42 cm** (STRIDE BP), đúng loại kèm máy |

1. HEM-7156 dao động nhiều hơn rõ nên loại, dù rẻ nhất.
2. HEM-7361T thấp hơn Microlife 0,6 (SBP) và 0,2 mmHg (DBP), nhỏ hơn độ bất định của phép tách với 85 người ×
   3 lần (±0,7 và ±0,4 mmHg, mức 95 %). Số liệu này không phân biệt được hai máy.
3. Vòng bít quyết định giữa hai máy này. HEM-7361T được thẩm định với vòng bít 17–36 cm, không phải loại
   22–42 cm sẽ mua, nên kết quả đã công bố không áp dụng trực tiếp. Microlife được thẩm định đúng loại sẽ
   dùng ([danh sách STRIDE BP](https://www.stridebp.org/bp-monitors/), xem ngày 2026-12-24).
4. Microlife lệch trung bình ít nhất (0,70 / −0,85 mmHg, so với −2,56 / −3,18 của HEM-7361T). Lệch này triệt
   tiêu trong ΔBP nhưng ảnh hưởng ngưỡng an toàn 140/90. Giá cũng thấp hơn HEM-7361T.

Việc kèm theo khi xác nhận máy: protocol mục 5.1 để dải vòng bít quyết định tiêu chí loại theo chu vi bắp tay,
nên phải ghi khoảng 22–42 cm vào tiêu chí chọn mẫu (người gầy dưới 22 cm không đo được bằng máy này) và điền
`cuff_device_model` trong config của ứng dụng buổi đo.

Giới hạn: phép tách coi dao động như nhau ở mọi người và gồm cả sai số của ống nghe; ba nghiên cứu khác người đo
và khác mẫu. Số này chỉ để chọn máy; `σ_rep` của máy đã chọn vẫn đo ở pilot (mục 3).
