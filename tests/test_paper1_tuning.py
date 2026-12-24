"""Tests for the Week 15-16 Paper 1 blinded signal-tuning & dual-annotator tool
(SAP paper 1 section 5; strictly synthetic waveforms, zero real data)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from software.data_io.aurora_bp import locked_signal_config
from software.data_io.paper1_guard import sha256_bytes_file
from software.evaluation.paper1_tuning import (
    ANNOTATION_MANIFEST_SCHEMA,
    ANNOTATOR_LABELS_SCHEMA,
    SEED_TUNE,
    SIGNAL_CONFIG_SCHEMA,
    TUNING_LOG_SCHEMA,
    AnnotatedBeat,
    RecordingAnnotation,
    build_annotation_manifest,
    build_blind_annotator_html,
    compute_recording_consensus,
    evaluate_config_on_split,
    intervals_consensus,
    load_annotator_file,
    make_synthetic_tuning_recording,
    run_tuning_selection,
    save_annotator_file,
)
from software.feature_extraction.paper1_aurora import PAPER1_CONFIGS


def _annotate_from_truth(
    entries,
    truth_by_key,
    *,
    annotator_id: str,
    shift_r_s: float = 0.0,
    shift_rise_s: float = 0.0,
    undetermined_beat_indices: set[int] | None = None,
) -> dict[str, RecordingAnnotation]:
    undet = undetermined_beat_indices or set()
    out: dict[str, RecordingAnnotation] = {}
    for entry in entries:
        r_peaks, rise_ints = truth_by_key[entry.recording_key]
        beats: list[AnnotatedBeat] = []
        beat_idx = 0
        for r_t, (lo, hi) in zip(r_peaks, rise_ints):
            if r_t < entry.t_start_s or r_t >= entry.window_end_s:
                continue
            if beat_idx in undet:
                beats.append(
                    AnnotatedBeat(
                        r_time_s=float(r_t + shift_r_s),
                        rise_start_s=None,
                        rise_end_s=None,
                    )
                )
            else:
                beats.append(
                    AnnotatedBeat(
                        r_time_s=float(r_t + shift_r_s),
                        rise_start_s=float(lo + shift_rise_s),
                        rise_end_s=float(hi + shift_rise_s),
                    )
                )
            beat_idx += 1
            if len(beats) >= entry.target_beats:
                break
        out[entry.recording_key] = RecordingAnnotation(
            annotator_id=annotator_id,
            pid=entry.pid,
            recording_key=entry.recording_key,
            t_start_s=entry.t_start_s,
            beats=tuple(beats),
        )
    return out


def test_annotation_manifest_sampling_determinism_and_no_overwrite(tmp_path):
    recs = [
        make_synthetic_tuning_recording(pid=f"syn_{i}", phase="initial")[0]
        for i in range(4)
    ]
    out_file = tmp_path / "manifest.json"
    entries_1, sha_1 = build_annotation_manifest(
        recs, seed_tune=SEED_TUNE, output_path=out_file
    )
    entries_2, _ = build_annotation_manifest(recs, seed_tune=SEED_TUNE)
    assert entries_1 == entries_2
    assert all(50.0 <= e.t_start_s < 95.0 for e in entries_1)
    assert sha_1 == sha256_bytes_file(out_file)
    assert b"\r\n" not in out_file.read_bytes()
    data = json.loads(out_file.read_text(encoding="utf-8"))
    assert data["schema_version"] == ANNOTATION_MANIFEST_SCHEMA

    with pytest.raises(FileExistsError):
        build_annotation_manifest(recs, seed_tune=SEED_TUNE, output_path=out_file)


def test_two_annotator_consensus_overlap_50pct_and_categories(tmp_path):
    # Exact 50% overlap of shorter interval -> consensus (intersection).
    assert intervals_consensus(10.00, 10.20, 10.15, 10.25) == pytest.approx(
        (10.15, 10.20)
    )
    # 40% overlap of shorter interval -> no consensus.
    assert intervals_consensus(10.00, 10.20, 10.16, 10.26) is None

    ann_huy = RecordingAnnotation(
        annotator_id="huy",
        pid="syn_1",
        recording_key="syn_1.initial.Sitting arm lap",
        t_start_s=60.0,
        beats=(
            # Beat 0: consensus
            AnnotatedBeat(60.500, 60.700, 60.820),
            # Beat 1: both undetermined
            AnnotatedBeat(61.400, None, None),
            # Beat 2: one undetermined -> disagreed
            AnnotatedBeat(62.300, 62.500, 62.620),
            # Beat 3: non-overlapping intervals -> disagreed
            AnnotatedBeat(63.200, 63.400, 63.500),
            # Beat 4: unmatched R -> disagreed
            AnnotatedBeat(64.100, 64.300, 64.420),
        ),
    )
    ann_linh = RecordingAnnotation(
        annotator_id="linh",
        pid="syn_1",
        recording_key="syn_1.initial.Sitting arm lap",
        t_start_s=60.0,
        beats=(
            AnnotatedBeat(60.502, 60.710, 60.830),
            AnnotatedBeat(61.401, None, None),
            AnnotatedBeat(62.301, None, None),
            AnnotatedBeat(63.200, 63.550, 63.650),
        ),
    )

    # Round-trip save/load JSON for both annotators.
    f_huy = tmp_path / "huy.json"
    f_linh = tmp_path / "linh.json"
    save_annotator_file(
        f_huy,
        annotator_id="huy",
        split_name="tuning",
        seed_tune=SEED_TUNE,
        recordings=[ann_huy],
    )
    save_annotator_file(
        f_linh,
        annotator_id="linh",
        split_name="tuning",
        seed_tune=SEED_TUNE,
        recordings=[ann_linh],
    )
    id_a, map_a, _ = load_annotator_file(f_huy)
    id_b, map_b, _ = load_annotator_file(f_linh)
    assert id_a == "huy" and id_b == "linh"
    assert json.loads(f_huy.read_text(encoding="utf-8"))["schema_version"] == (
        ANNOTATOR_LABELS_SCHEMA
    )

    cons = compute_recording_consensus(
        map_a["syn_1.initial.Sitting arm lap"], map_b["syn_1.initial.Sitting arm lap"]
    )
    assert cons.n_consensus == 1
    assert cons.n_both_undetermined == 1
    assert cons.n_disagreed == 3
    assert cons.beats[0].consensus_interval_s == pytest.approx((60.710, 60.820))

    # Same annotator_id cannot reconcile with itself.
    with pytest.raises(ValueError):
        compute_recording_consensus(ann_huy, ann_huy)


def test_tuning_selection_c0_pass_and_single_holdout_stop_rule(tmp_path):
    # 6 tuning subjects x 2 visits = 12 recordings (>= 10 clear for P11 lock!).
    tune_recs = []
    hold_recs = []
    truth = {}
    for i in range(6):
        pid = f"syn_t{i:02d}"
        for phase in ("initial", "return"):
            rec, r_p, r_i = make_synthetic_tuning_recording(
                pid=pid,
                phase=phase,
                hr_bpm=65.0 + i,
                pat_s=0.195,
                ecg_polarity=(1 if i % 2 == 0 else -1),
                ppg_polarity=1,
            )
            tune_recs.append(rec)
            truth[rec.recording_key] = (r_p, r_i)

    for i in range(4):
        pid = f"syn_h{i:02d}"
        for phase in ("initial", "return"):
            rec, r_p, r_i = make_synthetic_tuning_recording(
                pid=pid,
                phase=phase,
                hr_bpm=68.0 + i,
                pat_s=0.200,
                ecg_polarity=1,
                ppg_polarity=1,
            )
            hold_recs.append(rec)
            truth[rec.recording_key] = (r_p, r_i)

    tune_entries, _ = build_annotation_manifest(tune_recs, seed_tune=SEED_TUNE)
    hold_entries, _ = build_annotation_manifest(hold_recs, seed_tune=SEED_TUNE)

    tune_a = _annotate_from_truth(tune_entries, truth, annotator_id="huy")
    tune_b = _annotate_from_truth(
        tune_entries, truth, annotator_id="linh", shift_r_s=0.001, shift_rise_s=0.002
    )
    tune_cons = {k: compute_recording_consensus(tune_a[k], tune_b[k]) for k in tune_a}

    hold_a = _annotate_from_truth(hold_entries, truth, annotator_id="huy")
    hold_b = _annotate_from_truth(
        hold_entries, truth, annotator_id="linh", shift_r_s=0.001, shift_rise_s=0.002
    )
    hold_cons = {k: compute_recording_consensus(hold_a[k], hold_b[k]) for k in hold_a}

    # Case 1: C0 passes on tuning AND passes on holdout -> stops at C0, writes files!
    log_path = tmp_path / "tuning_log.json"
    cfg_path = tmp_path / "selected_cfg.json"
    res = run_tuning_selection(
        tune_recs,
        tune_cons,
        hold_recs,
        hold_cons,
        n_boot=200,
        tuning_log_output_path=log_path,
        selected_config_output_path=cfg_path,
    )
    assert res.status == "selected"
    assert res.selected_config_id == "C0"
    assert len(res.tuning_trials) == 1  # Stopped immediately at first passing config!
    assert res.ppg_polarity_decision.locked_polarity == 1
    assert res.ppg_polarity_decision.n_clear_r_aligned == 12
    assert res.holdout_evaluation is not None
    assert res.holdout_evaluation.passed_all_criteria
    assert res.holdout_evaluation.rise_correct_rate.point_estimate == pytest.approx(1.0)
    assert res.holdout_evaluation.coverage_rate.point_estimate == pytest.approx(1.0)
    assert res.holdout_evaluation.r_median_abs_error_ms is not None
    assert res.holdout_evaluation.r_median_abs_error_ms <= 4.0
    assert res.holdout_evaluation.n_subjects_both_visits_ge_n_min == 4
    assert res.selected_config_sha256 == sha256_bytes_file(cfg_path)
    assert res.tuning_log_sha256 == sha256_bytes_file(log_path)
    cfg_payload = json.loads(cfg_path.read_text(encoding="utf-8"))
    assert cfg_payload["schema_version"] == SIGNAL_CONFIG_SCHEMA
    # The unblinded stages read this very file through the Gate C manifest.
    assert locked_signal_config(cfg_payload) == (PAPER1_CONFIGS[0], 1)
    assert json.loads(log_path.read_text(encoding="utf-8"))["schema_version"] == (
        TUNING_LOG_SCHEMA
    )

    # Case 2: C0 passes tuning, FAILS holdout (bad manual rise window) -> descriptive_only!
    bad_hold_a = _annotate_from_truth(
        hold_entries, truth, annotator_id="huy", shift_rise_s=0.350
    )
    bad_hold_b = _annotate_from_truth(
        hold_entries, truth, annotator_id="linh", shift_rise_s=0.352
    )
    bad_hold_cons = {
        k: compute_recording_consensus(bad_hold_a[k], bad_hold_b[k]) for k in bad_hold_a
    }
    fail_cfg_path = tmp_path / "should_not_exist.json"
    res_fail = run_tuning_selection(
        tune_recs,
        tune_cons,
        hold_recs,
        bad_hold_cons,
        n_boot=100,
        selected_config_output_path=fail_cfg_path,
    )
    assert res_fail.status == "descriptive_only"
    assert res_fail.reason == "holdout_check_failed"
    assert res_fail.selected_config_id is None
    assert len(res_fail.tuning_trials) == 1  # Never tried C1..C5 after holdout failed!
    assert not fail_cfg_path.exists()

    # Case 3: Overlapping subjects between tuning and holdout -> refused!
    with pytest.raises(ValueError):
        run_tuning_selection(tune_recs, tune_cons, tune_recs, tune_cons, n_boot=50)


def test_tuning_selection_priority_order_logs_failed_configs_until_first_pass():
    # A ~16% pre-systolic bump causes C0/C1 (ambig=15%) and C2 (ambig=12.5%) to
    # mark beats "ambiguous", whereas C3 (ambig=17.5%) ignores the bump and passes!
    tune_recs = []
    hold_recs = []
    truth = {}
    for i in range(6):
        pid = f"syn_b{i:02d}"
        for phase in ("initial", "return"):
            rec, r_p, r_i = make_synthetic_tuning_recording(
                pid=pid,
                phase=phase,
                hr_bpm=66.0 + i,
                pat_s=0.240,
                pre_bump_fraction=0.28,
            )
            tune_recs.append(rec)
            truth[rec.recording_key] = (r_p, r_i)

    for i in range(3):
        pid = f"syn_bh{i:02d}"
        for phase in ("initial", "return"):
            rec, r_p, r_i = make_synthetic_tuning_recording(
                pid=pid,
                phase=phase,
                hr_bpm=68.0 + i,
                pat_s=0.240,
                pre_bump_fraction=0.28,
            )
            hold_recs.append(rec)
            truth[rec.recording_key] = (r_p, r_i)

    tune_entries, _ = build_annotation_manifest(tune_recs, seed_tune=SEED_TUNE)
    hold_entries, _ = build_annotation_manifest(hold_recs, seed_tune=SEED_TUNE)
    tune_a = _annotate_from_truth(tune_entries, truth, annotator_id="huy")
    tune_b = _annotate_from_truth(tune_entries, truth, annotator_id="linh")
    tune_cons = {k: compute_recording_consensus(tune_a[k], tune_b[k]) for k in tune_a}
    hold_a = _annotate_from_truth(hold_entries, truth, annotator_id="huy")
    hold_b = _annotate_from_truth(hold_entries, truth, annotator_id="linh")
    hold_cons = {k: compute_recording_consensus(hold_a[k], hold_b[k]) for k in hold_a}

    res = run_tuning_selection(tune_recs, tune_cons, hold_recs, hold_cons, n_boot=50)
    assert res.status == "selected"
    assert res.selected_config_id == "C3"
    assert [t.config_id for t in res.tuning_trials] == ["C0", "C1", "C2", "C3"]
    assert [t.passed_all_criteria for t in res.tuning_trials] == [
        False,
        False,
        False,
        True,
    ]
    assert res.holdout_evaluation is not None
    assert res.holdout_evaluation.config_id == "C3"
    assert res.holdout_evaluation.passed_all_criteria


def test_worst_case_bound_and_m_zero_handling():
    rec, r_p, r_i = make_synthetic_tuning_recording(pid="syn_z", phase="initial")
    entries, _ = build_annotation_manifest([rec], seed_tune=SEED_TUNE)
    entry = entries[0]

    # Recording with m == 0 manual R peaks must count as correct_polarity=False!
    empty_a = RecordingAnnotation(
        "huy", rec.pid, rec.recording_key, entry.t_start_s, ()
    )
    empty_b = RecordingAnnotation(
        "linh", rec.pid, rec.recording_key, entry.t_start_s, ()
    )
    cons_empty = compute_recording_consensus(empty_a, empty_b)
    ev_empty = evaluate_config_on_split(
        [rec],
        {rec.recording_key: cons_empty},
        PAPER1_CONFIGS[0],
        fixed_ppg_polarity=1,
        n_boot=0,
    )
    assert ev_empty.n_recordings_m_zero == 1
    assert ev_empty.polarity_rate_recording_mean == 0.0
    assert not ev_empty.criterion_1_polarity_pass

    # Recording with 1 disagreed beat and 1 both_undetermined beat updates item 4 metrics.
    truth = {rec.recording_key: (r_p, r_i)}
    ann_a = _annotate_from_truth(
        entries, truth, annotator_id="huy", undetermined_beat_indices={1}
    )[rec.recording_key]
    ann_b = _annotate_from_truth(
        entries, truth, annotator_id="linh", undetermined_beat_indices={1, 2}
    )[rec.recording_key]
    cons_mixed = compute_recording_consensus(ann_a, ann_b)
    assert cons_mixed.n_both_undetermined == 1
    assert cons_mixed.n_disagreed == 1
    ev_mixed = evaluate_config_on_split(
        [rec],
        {rec.recording_key: cons_mixed},
        PAPER1_CONFIGS[0],
        fixed_ppg_polarity=1,
        n_boot=0,
    )
    assert ev_mixed.ok_rate_on_both_undetermined.point_estimate == pytest.approx(1.0)
    assert ev_mixed.ok_rate_on_disagreed.point_estimate == pytest.approx(1.0)
    # Worst-case rise rate is strictly lower than consensus rise rate because ok on
    # disagreed/undetermined beats are counted as wrong in the denominator!
    assert ev_mixed.rise_correct_rate.point_estimate == pytest.approx(1.0)
    assert ev_mixed.worst_case_rise_correct_rate.point_estimate == pytest.approx(0.8)


def test_blind_annotator_html_contains_no_detector_or_bp_fields(tmp_path):
    rec, _, _ = make_synthetic_tuning_recording(pid="syn_html", phase="initial")
    entries, _ = build_annotation_manifest([rec], seed_tune=SEED_TUNE)
    html_path = tmp_path / "annotator_linh.html"
    html = build_blind_annotator_html(
        [rec],
        entries,
        annotator_id="linh",
        output_path=html_path,
    )
    assert html_path.is_file()
    assert b"\r\n" not in html_path.read_bytes()
    assert "Paper 1 Blind Annotator" in html
    assert "syn_html.initial.Sitting arm lap" in html
    # Zero detector or BP outputs leaked into annotator page.
    for forbidden in ("pat_median_ms", "feet_after_r", "sbp", "dbp"):
        assert forbidden not in html.lower()

    with pytest.raises(FileExistsError):
        build_blind_annotator_html(
            [rec], entries, annotator_id="linh", output_path=html_path
        )


def test_cli_synthetic_demo_end_to_end_and_refuses_overwrite(tmp_path):
    out_dir = tmp_path / "demo_run"
    proc = subprocess.run(
        [
            sys.executable,
            "scripts/paper1_tuning_tool.py",
            "synthetic-demo",
            "--output-dir",
            str(out_dir),
            "--n-tune-subjects",
            "6",
            "--n-holdout-subjects",
            "4",
            "--n-boot",
            "100",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    summary = json.loads(proc.stdout)
    assert summary["status"] == "selected"
    assert summary["selected_config_id"] == "C0"
    assert (out_dir / "manifest_tuning.json").is_file()
    assert (out_dir / "manifest_holdout.json").is_file()
    assert (out_dir / "annotator_tuning_huy.html").is_file()
    assert (out_dir / "annotator_tuning_linh.html").is_file()
    assert (out_dir / "tuning_log.json").is_file()
    assert (out_dir / "selected_signal_config.json").is_file()
    assert summary["selected_config_sha256"] == sha256_bytes_file(
        out_dir / "selected_signal_config.json"
    )

    # Re-running into the same non-empty directory must fail (no overwrite).
    proc_again = subprocess.run(
        [
            sys.executable,
            "scripts/paper1_tuning_tool.py",
            "synthetic-demo",
            "--output-dir",
            str(out_dir),
        ],
        capture_output=True,
        text=True,
    )
    assert proc_again.returncode != 0
