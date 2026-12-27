"""The analysis config of paper 1 against the SAP it copies and the code that runs.

Gate B locks the SAP and the config together, so a wrong copy would be locked too.
``SAP`` below puts every value of the config next to the words of the SAP it comes
from; the second-person check of the config before the lock can read that table.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
import re

import pytest

from software.data_io import aurora_bp
from software.data_io.paper1_guard import LockManifestError
from software.evaluation.paper1_config import (
    ANALYSIS_CONFIG_PATH,
    BLOCKS,
    check_analysis_config,
    code_values,
)
from software.feature_extraction.paper1_aurora import (
    PAPER1_CONFIGS,
    signal_config_parameters,
)

REPO = Path(__file__).resolve().parents[1]
CONFIG = json.loads((REPO / ANALYSIS_CONFIG_PATH).read_text(encoding="utf-8"))
SAP_TEXT = " ".join(
    (REPO / "docs/protocol/sap_paper1_v0.md").read_text(encoding="utf-8").split()
)

CALIBRATIONS = [f"Seated calibration {k}" for k in (1, 2, 3)]
CHALLENGES = [f"Static seated challenge {k}" for k in (1, 2, 3)]
RETURNS = [f"Temporal seated challenge {k}" for k in (1, 2, 3)]
R_60_MS, FOOT_LOW, FOOT_HIGH = (
    {"r_energy_window_s": 0.06},
    {"foot_rise_min_fraction": 0.25, "foot_ambiguous_fraction": 0.125},
    {"foot_rise_min_fraction": 0.35, "foot_ambiguous_fraction": 0.175},
)

# path in the config: (value, words of the SAP that say it, ...)
SAP = {
    "seeds.dev": (20261208, "seed_dev = 20261208"),
    "seeds.outer": (20261209, "seed_outer = 20261209"),
    "seeds.inner": (20261210, "seed_inner = 20261210"),
    "seeds.boot": (20261211, "seed_boot = 20261211"),
    "seeds.tune": (20261213, "seed_tune = 20261213"),
    "seeds.size_boundary": (20261214, "seed: tìm biên 20261214"),
    "seeds.size_check": (20261215, "kiểm 20261215"),
    "seeds.size_confirm": (20261216, "xác nhận 20261216"),
    "seeds.power": (20261217, "seed_power = 20261217"),
    "unblinding.cas_bp_cutoff_date": ("2027-02-20", "20/02/2027"),
    "unblinding.cas_bp_gate_c_deadline": ("2027-03-14", "14/03/2027"),
    "labels.sensitivity_range_mmhg": (
        {"sbp": [60, 260], "dbp": [30, 160]},
        "ngoài 60–260 mmHg (SBP) hoặc 30–160 mmHg (DBP)",
    ),
    "development_group.fraction": (0.05, "⌈0,05 × N⌉ người đầu"),
    "aurora_bp.confirmatory_protocol": (
        "oscillometric",
        "θ của giao thức dao động kế là estimand xác nhận",
    ),
    "aurora_bp.descriptive_protocol": (
        "auscultatory",
        "θ của giao thức nghe tim là ước lượng mô tả",
    ),
    "aurora_bp.baseline_candidates": (
        {
            "oscillometric": ["Sitting arm lap"],
            "auscultatory": CALIBRATIONS + CHALLENGES,
        },
        "lần đầu `Seated calibration 1–3`, `Static seated challenge 1–3`",
        "Dao động kế: `Sitting arm lap` ở cả hai lần khám",
    ),
    "aurora_bp.scored_measurements": (
        {"oscillometric": ["Sitting arm lap"], "auscultatory": RETURNS},
        "lần quay lại `Temporal seated challenge 1–3`",
    ),
    "aurora_bp.time_variable": (
        "days from date_time of the baseline to date_time of the scored row",
        "số ngày thực",
    ),
    "cas_bp.scored_days": ([7, 14, 21], "mọi lượt hợp lệ ở D+7, D+14, D+21"),
    "cas_bp.time_variable": ("nominal number of days", "số ngày danh định (7, 14, 21)"),
    "signal.dataset": ("aurora_bp", "Áp cho Aurora-BP; CAS-BP có phụ lục riêng"),
    "signal.order": (
        ["C0", "C1", "C2", "C3", "C4", "C5"],
        "Cấu hình đầu tiên theo thứ tự đó đạt mọi tiêu chí",
    ),
    "signal.C0.P1": (
        {"ecg_band_hz": [0.5, 40.0], "filter_order": 2, "filter_prepad_s": 5.0},
        "Butterworth bậc 2 zero-phase 0,5–40 Hz, không notch; lọc trên [45; 110) s",
    ),
    "signal.C0.P2": (
        {"ppg_band_hz": [0.5, 8.0], "filter_order": 2, "filter_prepad_s": 5.0},
        "| P2 | Băng lọc PPG | 0,5–8 Hz, như trên, cùng đoạn đệm",
    ),
    "signal.C0.P3": (
        {
            "r_method": "derivative_energy",
            "r_energy_threshold": "quantile",
            "r_energy_window_s": 0.1,
            "r_refractory_s": 0.4,
            "r_prominence_fraction": 0.2,
        },
        '`r_method` "derivative_energy"',
        'ngưỡng "quantile", trơ 0,4 s, độ nổi 0,2; cửa sổ đường bao 100 ms',
    ),
    "signal.C0.P4": (
        {
            "ecg_baseline_window_s": [-0.2, -0.12],
            "ecg_beat_half_window_s": 0.06,
            "ecg_polarity_min_beats": 10,
            "ecg_polarity_ratio_max": 0.6,
            "ecg_polarity_order_min_share": 0.8,
        },
        "đoạn nền [−200; −120] ms trước ứng viên QRS; m_pol 10; r_pol 0,6; q_pol 0,8",
        "ở từng ứng viên QRS có đủ cả đoạn nền lẫn ±60 ms trong cửa sổ, trừ mức nền",
        "Ít hơn m_pol nhịp như vậy thì bản ghi không có mốc R",
    ),
    "signal.C0.P5": (
        {
            "foot_rule": "rise-after-r-v1",
            "foot_rise_min_fraction": 0.3,
            "foot_ambiguous_fraction": 0.15,
            "foot_search_s": 0.9,
            "run_bridge_s": 0.01,
            "run_bridge_drop": 0.02,
        },
        "| 30 %, 15 % thang |",
        "nối 10 ms / 2 %, khoảng tìm 0,9 s cố định",
    ),
    "signal.C0.P6": (
        {
            "pat_min_ms": 80.0,
            "pat_max_ms": 400.0,
            "pat_sensitivity_bounds_ms": [100.0, 450.0],
        },
        "| P6 | Khoảng PAT hợp lệ | [80; 400] ms | cố định | báo số nhịp đổi trạng thái "
        "nếu dùng [100; 450] ms",
    ),
    "signal.C0.P7": (
        {"mad_k": 3.0, "mad_floor_ms": 10.0, "m_mad": 5},
        "| P7 | MAD | k = 3, sàn 10 ms, m_MAD = 5 |",
    ),
    "signal.C0.P8": (
        {
            "jump_block_beats": 10,
            "jump_threshold_ms": 20.0,
            "jump_steady_beats": 7,
            "jump_tolerance_ms": 1e-6,
        },
        "k = 10 nhịp mỗi khối, s = 20 ms; bước nhảy khi hiệu > s + 10⁻⁶ ms (dung sai số "
        "học, không đổi s; sửa 2026-12-20). Xét sau MAD; xét thêm trước MAD, chỉ tính khi "
        "mỗi khối có ≥ 7 nhịp trong ±s",
    ),
    "signal.C0.P9": ({"n_min": 10}, "| P9 | N_min | 10 |"),
    "signal.C0.P10": (
        {
            "window_start_s": 50.0,
            "window_end_s": 110.0,
            "accel_posture_max_deg": 20.0,
            "accel_min_valid_seconds": 50,
        },
        "| P10 | Cửa sổ Aurora-BP | [50; 110) s tính từ đầu file |",
        "phân vị 95 của góc > 20°",
        "cột rỗng hay dưới 50 giây có giá trị",
    ),
    "signal.C0.P11": (
        {
            "beat_window_s": [-0.1, 0.7],
            "slope_window_s": [0.08, 0.5],
            "ppg_polarity_ratio_max": 0.8,
            "ppg_dataset_consensus_min": 0.9,
            "ppg_dataset_min_clear": 10,
            "ppg_only_percentiles": [99.0, 1.0],
        },
        "trên [R − 100; R + 700] ms",
        "trong [R + 80; R + 500] ms",
        "min(U, D)/max(U, D) > 0,8",
        "Có ít nhất 10 bản ghi rõ hướng và ≥ 90 % số đó cùng một s",
        "U = max(0; phân vị 99), D = max(0; −phân vị 1)",
    ),
    "signal.C0.P12": (
        {"t_step_min_s": 0.00198, "t_step_max_s": 0.00202, "t_step_tol_s": 1e-9},
        "trong [1,98; 2,02] ms, kể cả hai đầu",
        "dung sai tuyệt đối 10⁻⁹ s",
    ),
    "signal.C0.P13": ({"edge_s": 0.1}, "| P13 | Mép cửa sổ | `edge_s` = 0,1 s"),
    "signal.changes_from_C0": (
        {
            "C1": {"P3": R_60_MS},
            "C2": {"P5": FOOT_LOW},
            "C3": {"P5": FOOT_HIGH},
            "C4": {"P3": R_60_MS, "P5": FOOT_LOW},
            "C5": {"P3": R_60_MS, "P5": FOOT_HIGH},
        },
        "C1: P3 sang 60 ms. C2, C3: P5 sang (25 %; 12,5 %) rồi (35 %; 17,5 %). C4, C5: P3 "
        "60 ms cùng P5 (25 %) rồi (35 %).",
    ),
    "annotation.start_range_s": ([50.0, 95.0], "t₀ chọn đều trong [50; 95) s"),
    "annotation.beats_per_recording": (
        10,
        "**mọi** R từ t₀ tới R thứ 10 (hay tới 110 s)",
    ),
    "annotation.r_match_max_error_s": (0.015, "các R của hai người cách nhau ≤ 15 ms"),
    "annotation.r_match_min_fraction": (0.8, "thì cần ≥ ⌈0,8 m⌉ nhịp cùng sóng"),
    "annotation.review_r_gap_s": (0.4, "mọi hai R liền nhau cách dưới 0,4 s"),
    "annotation.rise_overlap_min_fraction": (
        0.5,
        "chồng nhau ít nhất 50 % độ dài khoảng ngắn hơn",
    ),
    "annotation.display_max_ms_per_pixel": (1.0, "không thô hơn 1 ms mỗi điểm ảnh"),
    "technical_acceptance.protocol": (
        "oscillometric",
        "chỉ trên mẫu của giao thức dao động kế (xác nhận)",
    ),
    "technical_acceptance.polarity_rate_min": (
        0.95,
        "tỷ lệ bản ghi đúng hướng, đều theo người như trên, ≥ 95 %",
    ),
    "technical_acceptance.r_median_abs_error_max_ms": (
        4.0,
        "trung vị sai số tuyệt đối trên các nhịp cùng sóng ≤ 4 ms",
    ),
    "technical_acceptance.rise_correct_rate_min": (
        0.95,
        "mà bộ tìm cho `ok`, ≥ 95 % có **điểm dốc nhất",
    ),
    "technical_acceptance.coverage_rate_min": (
        0.8,
        "≥ 80 % nhịp có sườn đồng thuận nhận trạng thái `ok`",
    ),
    "technical_acceptance.min_subjects": (10, "ít nhất 10 người có từ 5 nhịp"),
    "technical_acceptance.min_agreed_beats_per_subject": (
        5,
        "từ 5 nhịp có sườn đồng thuận trở lên",
    ),
    "technical_acceptance.bootstrap_draws": (10_000, "(10 000 lần, seed_tune)"),
    "models.ppg_features": (
        [
            "delta_rise_time_ms",
            "delta_width_50_ms",
            "log_amplitude_ratio",
            "delta_ppg_hr_bpm",
        ],
        "PPG: Δ thời gian lên (chân sóng → đỉnh), Δ độ rộng tại 50 % biên độ, log(biên độ / "
        "biên độ mốc), Δ nhịp tim từ PPG",
    ),
    "models.inputs": (
        {
            "static": ["bp_baseline", "time_variable"],
            "ppg": ["bp_baseline", "time_variable", "ppg_features"],
            "ppg_pat": ["bp_baseline", "time_variable", "ppg_features", "delta_pat_ms"],
            "pat_only": ["delta_pat_inv_sq"],
            "zero_change": [],
        },
        "**static:** BP₀ của đầu ra đó + biến thời gian (mục 3)",
        "**PPG:** static + bốn đặc trưng PPG",
        "**PPG + ΔPAT:** PPG + ΔPAT",
        "ΔPAT (ms)",
        "ΔBP̂ = β × Δ(1/PAT²), không hệ số chặn",
        "**Zero-change:** dự đoán ΔBP = 0",
    ),
    "models.comparisons": (
        {
            "theta": ["ppg_pat", "ppg"],
            "theta_zero": ["ppg_pat", "zero_change"],
            "theta_static": ["ppg_pat", "static"],
        },
        "d_s = MAE_s(PPG + ΔPAT) − MAE_s(PPG)",
        "d⁰_s = MAE_s(PPG + ΔPAT) − MAE_s(zero-change)",
        "dˢ_s = MAE_s(PPG + ΔPAT) − MAE_s(static)",
    ),
    "ridge.alpha_log10": (
        [-3.0, -2.5, -2.0, -1.5, -1.0, -0.5, 0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0],
        "lưới 10^k, k ∈ {−3; −2,5; …; 3} (13 giá trị)",
    ),
    "ridge.alpha_tie_tolerance": (1e-12, "không quá 10⁻¹² × max(1; m) mmHg"),
    "cross_validation.outer_folds": (5, "5 fold ngoài theo người"),
    "cross_validation.inner_folds": (5, "bằng 5 fold trong theo người"),
    "cross_validation.inner_folds_needed": (5, "cần đủ năm fold trong dùng được"),
    "cross_validation.n_train_min": (20, "N_train = 20 (chốt 2026-12-13)"),
    "xgboost_sensitivity.source": (
        "configs/models/b3_pulsedb_v0.json",
        "`configs/models/b3_pulsedb_v0.json`",
    ),
    "xgboost_sensitivity.seed": (42, "tốc độ học 0,05, seed 42"),
    "xgboost_sensitivity.params": (
        {
            "n_estimators": 300,
            "max_depth": 4,
            "learning_rate": 0.05,
            "objective": "reg:squarederror",
            "tree_method": "hist",
            "n_jobs": 1,
        },
        "300 cây, độ sâu 4, tốc độ học 0,05, seed 42, `n_jobs` 1), không chỉnh",
    ),
    "xgboost_sensitivity.models": (
        ["ppg", "ppg_pat", "zero_change"],
        "Chỉ cho PPG, PPG + ΔPAT và zero-change",
    ),
    "inference.bootstrap_draws": (10_000, "`integers(0, n, size=(10000, n))`"),
    "inference.alpha_one_sided": ("0.025", "mức một phía chung 2,5 %"),
    "inference.holm_levels": (
        ["0.0125", "0.025"],
        "p nhỏ hơn ≤ 1,25 % thì tuyên bố đầu ra đó rồi xét đầu ra kia ở 2,5 %",
    ),
    "inference.ci_method": (
        "t_envelope",
        "khoảng bao của bootstrap-t theo người và Student t",
    ),
    "inference.ci_sensitivity": (
        ["percentile", "bca", "bootstrap_t", "student_t"],
        "**Độ nhạy:** CI percentile, BCa, bootstrap-t riêng, Student t riêng.",
    ),
    "inference.descriptive_ci_level": (0.95, "CI mô tả vẫn là 95 %"),
    "delta_mmhg.sbp": (2.0, "δ_SBP = 2 mmHg"),
    "delta_mmhg.dbp": (1.5, "δ_DBP = 1,5 mmHg"),
    "type_one_error.rho": ([0.0, 0.6], "SBP và DBP tương quan ρ ∈ {0; 0,6}"),
    "type_one_error.runs_per_grid_point": (2000, "Mỗi điểm lưới chạy 2 000 lượt"),
    "type_one_error.runs_per_check": (
        2000,
        "tiêu chí: 2 000 lượt cho mỗi kịch bản, ρ và n",
    ),
    "type_one_error.z_one_sided": (1.645, "hai cận là θ̂ ± 1,645 × SE"),
    "type_one_error.grid": (
        {
            "c": {"coarse_max": 3.0, "coarse_step": 0.5, "fine_step": 0.1},
            "k": {"coarse_max": 1.5, "coarse_step": 0.25, "fine_step": 0.05},
        },
        "*lưới thô:* c ∈ {0; 0,5; …; 3}, k ∈ {0; 0,25; …; 1,5}",
        "kể cả hai đầu, bước 0,1 (c) hay 0,05 (k)",
    ),
    "type_one_error.grid_extensions": (
        1,
        "mở rộng lưới một lần (nhân đôi đầu trên, cùng bước)",
    ),
    "type_one_error.ceiling_upper_bound": (0.0375, "cận trên của s_j(α) ≤ 3,75 %"),
    "type_one_error.ceiling_point_estimate": (
        0.025,
        "theo ước lượng điểm s_j(α′) ≤ 2,5 % với từng đầu ra",
    ),
    "type_one_error.alpha_prime_grid": (
        ["0.0225", "0.02", "0.0175", "0.015", "0.0125", "0.01"],
        "trên lưới {2,25; 2,0; 1,75; 1,5; 1,25; 1,0} %",
    ),
    "type_one_error.gate_c_second_size_fraction": (0.6, "và ở ⌈0,6 n_C⌉"),
    "type_one_error.spawn_key": (
        {
            "order": ["dataset", "rho", "n_subjects", "run"],
            "dataset": {"aurora_bp": 0, "cas_bp": 1},
            "rho": {"0.0": 0, "0.6": 1},
        },
        "spawn_key=(d, i, n, r)",
        "d = 0 cho Aurora-BP dao động kế, 1 cho CAS-BP; i = 0 khi ρ = 0, 1 khi ρ = 0,6",
    ),
    "type_one_error.generator": (
        {
            "bp_baseline_mean": {"sbp": 125.0, "dbp": 78.0},
            "bp_baseline_sd": {"sbp": 15.0, "dbp": 10.0},
            "person_sd": {"sbp": 4.0, "dbp": 3.0},
            "day_sd_cas_bp": {"sbp": 3.0, "dbp": 2.0},
            "cuff_error_sd": {"sbp": 5.0, "dbp": 4.0},
            "coefficient_mmhg_per_sd": 1.0,
        },
        "BP₀ thật SBP ~ N(125; 15²), DBP ~ N(78; 10²)",
        "phần riêng của người N(0; 4²) cho SBP, N(0; 3²) cho DBP (CAS-BP thêm phần riêng của "
        "ngày N(0; 3²), N(0; 2²))",
        "có sai số đo N(0; 5²), N(0; 4²)",
        "Mỗi hệ số của từng đặc trưng là 1 mmHg trên một SD",
    ),
    "power.dataset": ("aurora_bp", "bộ và tập: Aurora-BP, giao thức dao động kế"),
    "power.protocol": (
        "oscillometric",
        "Aurora-BP, giao thức dao động kế, tập chấm chính",
    ),
    "power.retention": (
        [0.5, 0.6, 0.7, 0.8, 0.9],
        "f ∈ {0,5; 0,6; 0,7; 0,8; 0,9}, n = ⌊f × mẫu số⌋",
    ),
    "power.denominators": (
        {"file_structure": 501, "optical_quality": 224},
        "Mẫu số chính: 501 người",
        "Kịch bản phụ: 224 người",
    ),
    "power.rho": ([0.0, 0.6], "(người mô phỏng theo cách của Cổng C); ρ ∈ {0; 0,6}"),
    "power.runs_per_cell": (500, "500 lượt mỗi ô"),
    "power.targets_in_delta": ([-1.0, -2.0], "tại θ = −δ và θ = −2δ"),
    "secondary_endpoints.e4_wavelength": (
        {
            "channels": ["red", "yellow", "blue"],
            "alpha_one_sided": "0.025",
            "tests_in_holm": 6,
        },
        "λ ∈ {đỏ, vàng, xanh lam}",
        "6 phép kiểm một phía, mức chung 2,5 %",
    ),
    "secondary_endpoints.e6_cuff_difference_max_mmhg": (
        {"sbp": 12, "dbp": 8},
        "> 12 mmHg (SBP) hoặc > 8 mmHg (DBP)",
    ),
    "secondary_endpoints.e10_abs_error_mmhg": ([5, 10], "tỷ lệ |e| ≤ 5 và ≤ 10 mmHg"),
    "secondary_endpoints.e11_pair_difference_max_mmhg": (
        {"sbp": 5, "dbp": 5},
        "|chênh SBP| ≤ 5 mmHg và |chênh DBP| ≤ 5 mmHg",
    ),
    "secondary_endpoints.e12_measurement": (
        "Sitting arm up",
        "mốc và hàng chấm đều là `Sitting arm up`",
    ),
    "secondary_endpoints.e13_optical_quality_min": (0.65, "`optical_quality` ≥ 0,65"),
    "secondary_endpoints.e14_extra_ppg_features": (
        [
            "delta_width_25_ms",
            "delta_width_75_ms",
            "delta_norm_max_upslope_per_s",
            "delta_time_to_max_upslope_ms",
        ],
        "Δ độ rộng ở 25 % và ở 75 % biên độ; Δ độ dốc lên lớn nhất chia biên độ; Δ thời gian "
        "từ chân sóng tới điểm dốc nhất",
    ),
}


def _leaves(value, path=()):
    if isinstance(value, dict) and value:
        for key, item in value.items():
            yield from _leaves(item, (*path, key))
    else:
        yield path, value


def _at(config, path):
    for key in path:
        config = config[key]
    return config


@pytest.mark.parametrize("path", SAP)
def test_each_value_is_the_one_the_sap_registers(path):
    value, *words = SAP[path]
    assert json.dumps(_at(CONFIG, path.split("."))) == json.dumps(value)
    for text in words:
        assert text in SAP_TEXT


def test_no_value_of_the_config_is_left_unchecked():
    covered = tuple(tuple(path.split(".")) for path in SAP)
    unchecked = [
        ".".join(path)
        for path, _ in _leaves(CONFIG)
        if path[-1] != "sap"
        and path not in {("version",), ("note",)}
        and not any(path[: len(known)] == known for known in covered)
    ]
    assert unchecked == []


def test_every_block_names_its_section():
    assert set(CONFIG) == BLOCKS
    for name, block in CONFIG.items():
        if name not in ("version", "note"):
            assert re.match(r"sections? \d", block["sap"]), name


def test_config_agrees_with_the_code():
    check_analysis_config(CONFIG)


def _other(value):
    if isinstance(value, list):
        return [*value, 0]
    return f"{value}x" if isinstance(value, str) else value + 1


@pytest.mark.parametrize(
    "path",
    [path for path, _ in _leaves(code_values())],
    ids=lambda path: ".".join(path),
)
def test_any_value_that_differs_from_the_code_is_refused(path):
    config = copy.deepcopy(CONFIG)
    _at(config, path[:-1])[path[-1]] = _other(_at(config, path))
    with pytest.raises(LockManifestError, match=re.escape(".".join(path))):
        check_analysis_config(config)
    del _at(config, path[:-1])[path[-1]]
    with pytest.raises(LockManifestError, match="missing"):
        check_analysis_config(config)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda c: c.pop("power"), "missing \\['power'\\]"),
        (lambda c: c.update(status="locked"), "unknown \\['status'\\]"),
        (lambda c: c.update(version="paper1-analysis-v0"), "version"),
        # True == 1 in Python; a config that says true is not one that says 1.
        (lambda c: c["annotation"].update(display_max_ms_per_pixel=True), "True"),
        # An extra parameter would look locked and change nothing.
        (lambda c: c["signal"]["C0"]["P3"].update(r_notch_hz=50), "not a parameter"),
        (lambda c: c["signal"]["changes_from_C0"].update(C6={}), "not a parameter"),
        (lambda c: c["models"]["ppg_features"].append("delta_sqi"), "delta_sqi"),
        (lambda c: c["inference"].update(ci_method="normal"), "normal"),
        (lambda c: c.update(models=None), "incomplete"),
    ],
)
def test_other_wrong_configs_are_refused(change, message):
    config = copy.deepcopy(CONFIG)
    change(config)
    with pytest.raises(LockManifestError, match=message):
        check_analysis_config(config)


@pytest.mark.parametrize("config", PAPER1_CONFIGS, ids=lambda config: config.config_id)
def test_c0_and_its_changes_give_every_configuration(config):
    parameters = copy.deepcopy(CONFIG["signal"]["C0"])
    for block, values in (
        CONFIG["signal"]["changes_from_C0"].get(config.config_id, {}).items()
    ):
        parameters[block].update(values)
    assert parameters == signal_config_parameters(config)


def test_xgboost_parameters_are_those_of_b3():
    b3 = json.loads(
        (REPO / CONFIG["xgboost_sensitivity"]["source"]).read_text("utf-8")
    )["b3"]
    assert {key: CONFIG["xgboost_sensitivity"][key] for key in ("seed", "params")} == b3


def test_registered_lists_are_those_of_the_sap():
    for protocol, digests in aurora_bp.REGISTERED_DEV_LIST_SHA256.items():
        assert len(set(digests.values())) == 3, protocol
        for digest in digests.values():
            assert digest in SAP_TEXT
        # The three lists in the order of the text: whole group, tuning, held out.
        in_text = sorted(digests, key=lambda part: SAP_TEXT.index(digests[part]))
        assert in_text == ["full", "tuning", "holdout"]
