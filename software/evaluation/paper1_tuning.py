"""Week 15-16 blinded signal-tuning and dual-annotator workflow (SAP paper 1 section 5).

Pure signal/annotation tooling — NEVER reads BP labels or non-dev evaluation data:
- Deterministic beat-window sampling ``t_start ~ Uniform[50, 95) s`` from
  ``seed_tune = 20261213`` locked BEFORE running any detector.
- Blind two-annotator schema (``paper1-annotator-labels-v1``) for independent
  R-peak and systolic-rise annotation (or ``undetermined``), strictly hiding
  detector outputs, PAT, BP, and the other annotator's labels.
- Consensus computation (SAP section 5): R peaks paired one-to-one within 15 ms;
  two systolic-rise intervals agree iff overlap >= 50% of the shorter interval,
  with consensus interval = intersection; single-annotator or non-overlapping
  beats are ``disagreed``; both-null beats are ``both_undetermined``.
- Technical acceptance evaluation (Criteria 1-3 + Item 4 descriptive metrics)
  using the exact steepest-point rule (point A of the detector's chosen systolic
  rise inside the consensus rise interval), subject-equal hierarchical
  aggregation, and cluster bootstrap 95% CIs (10,000 replicates, ``seed_tune``).
- Ordered candidate selection ``C0..C5`` on the tuning split (first passing
  config wins; P11 dataset PPG polarity decided once with C0), followed by a
  SINGLE verification pass on the holdout split. Writes canonical UTF-8/LF JSON
  logs (refusing overwrite) and selected signal-config file with raw-byte
  SHA-256 for OSF / Gate C manifest.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path

import numpy as np
from scipy.optimize import linear_sum_assignment

from software._provenance import strict_json
from software.data_io.paper1_guard import sha256_bytes_file, write_canonical_json
from software.feature_extraction.paper1_aurora import (
    PAPER1_CONFIGS,
    DatasetPpgPolarityDecision,
    Paper1SignalConfig,
    check_timebase_p12,
    decide_dataset_ppg_polarity_p11,
    detect_ecg_polarity_and_r_peaks,
    detect_ppg_polarity_ppg_only_p11,
    extract_aurora_window_features,
    filter_window_zero_phase,
    match_r_peaks_one_to_one,
    sample_annotation_start_s,
)
from software.signal_processing.fiducials import (
    RUN_BRIDGE_DROP,
    _rising_runs,
    bridge_steps,
    feet_after_r,
)

VERSION = "paper1-tuning-v1"
SEED_TUNE = 20261213
ANNOTATION_MANIFEST_SCHEMA = "paper1-annotation-manifest-v1"
ANNOTATOR_LABELS_SCHEMA = "paper1-annotator-labels-v1"
TUNING_LOG_SCHEMA = "paper1-tuning-log-v1"
SIGNAL_CONFIG_SCHEMA = "paper1-signal-config-v1"

# SAP paper 1 section 5 acceptance thresholds (point estimates).
R_MATCH_TOL_S = 0.015
POLARITY_RATE_MIN = 0.95
R_MEDIAN_ABS_ERR_MAX_MS = 4.0
RISE_CORRECT_RATE_MIN = 0.95
COVERAGE_RATE_MIN = 0.80
OVERLAP_FRACTION_MIN = 0.50
DEFAULT_BOOTSTRAP_REPS = 10_000


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TuningRecording:
    """One blinded waveform recording (tuning or holdout dev split, zero BP)."""

    pid: str
    recording_key: str
    phase: str  # "initial" or "return"
    measurement: str
    t: np.ndarray
    ekg: np.ndarray
    optical: np.ndarray
    accel_x: np.ndarray
    accel_y: np.ndarray
    accel_z: np.ndarray


@dataclass(frozen=True)
class SampledWindowEntry:
    """Locked pre-detector annotation window for one recording."""

    pid: str
    recording_key: str
    phase: str
    measurement: str
    t_start_s: float
    window_end_s: float = 110.0
    target_beats: int = 10

    def to_dict(self) -> dict[str, object]:
        return {
            "measurement": self.measurement,
            "phase": self.phase,
            "pid": self.pid,
            "recording_key": self.recording_key,
            "t_start_s": self.t_start_s,
            "target_beats": self.target_beats,
            "window_end_s": self.window_end_s,
        }


@dataclass(frozen=True)
class AnnotatedBeat:
    """One beat marked by a single blind annotator."""

    r_time_s: float
    rise_start_s: float | None  # None when marked "undetermined"
    rise_end_s: float | None

    def __post_init__(self) -> None:
        if not math.isfinite(self.r_time_s):
            raise ValueError("r_time_s must be finite")
        if (self.rise_start_s is None) != (self.rise_end_s is None):
            raise ValueError(
                "rise_start_s and rise_end_s must either both be None or both finite"
            )
        if self.rise_start_s is not None and self.rise_end_s is not None:
            if not (
                math.isfinite(self.rise_start_s) and math.isfinite(self.rise_end_s)
            ):
                raise ValueError("rise_start_s and rise_end_s must be finite")
            if not (self.rise_start_s < self.rise_end_s):
                raise ValueError(
                    f"rise_start_s ({self.rise_start_s}) must be < rise_end_s ({self.rise_end_s})"
                )

    @property
    def is_undetermined(self) -> bool:
        return self.rise_start_s is None

    def to_dict(self) -> dict[str, object]:
        return {
            "r_time_s": self.r_time_s,
            "rise_end_s": self.rise_end_s,
            "rise_start_s": self.rise_start_s,
        }


@dataclass(frozen=True)
class RecordingAnnotation:
    """One annotator's blind markings for one recording."""

    annotator_id: str
    pid: str
    recording_key: str
    t_start_s: float
    beats: tuple[AnnotatedBeat, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "annotator_id": self.annotator_id,
            "beats": [b.to_dict() for b in self.beats],
            "pid": self.pid,
            "recording_key": self.recording_key,
            "t_start_s": self.t_start_s,
        }


@dataclass(frozen=True)
class ConsensusBeat:
    """Reconciled beat across two independent blind annotators."""

    r_time_s: float
    category: str  # "consensus", "disagreed", "both_undetermined"
    consensus_interval_s: tuple[float, float] | None
    annotator_a_r_s: float | None
    annotator_b_r_s: float | None


@dataclass(frozen=True)
class RecordingConsensus:
    """Two-annotator consensus for one recording."""

    pid: str
    recording_key: str
    annotator_a_id: str
    annotator_b_id: str
    beats: tuple[ConsensusBeat, ...]
    n_consensus: int
    n_disagreed: int
    n_both_undetermined: int

    @property
    def consensus_r_times(self) -> np.ndarray:
        """Manual R times for criterion 1: all paired beats (or single-annotator
        R beats so missed beats remain in the sample)."""
        return np.asarray(sorted(b.r_time_s for b in self.beats), dtype=np.float64)


@dataclass(frozen=True)
class MetricSummary:
    """Subject-equal point estimate + cluster bootstrap 95% CI."""

    point_estimate: float | None
    ci_low_95: float | None
    ci_high_95: float | None
    n_subjects_used: int
    n_recordings_used: int
    n_recordings_zero_denom: int

    def to_dict(self) -> dict[str, object]:
        return {
            "ci_high_95": self.ci_high_95,
            "ci_low_95": self.ci_low_95,
            "n_recordings_used": self.n_recordings_used,
            "n_recordings_zero_denom": self.n_recordings_zero_denom,
            "n_subjects_used": self.n_subjects_used,
            "point_estimate": self.point_estimate,
        }


@dataclass(frozen=True)
class ConfigEvaluationResult:
    """Full SAP section 5 technical acceptance evaluation for one candidate config."""

    config_id: str
    split_name: str
    ppg_polarity_used: int | None
    passed_all_criteria: bool
    criterion_1_polarity_pass: bool
    criterion_1_error_pass: bool
    criterion_2_rise_pass: bool
    criterion_3_coverage_pass: bool
    # Criterion 1: R peaks and ECG polarity
    polarity_rate_subject_mean: MetricSummary
    polarity_rate_recording_mean: float | None
    r_median_abs_error_ms: float | None
    r_error_ci_low_95_ms: float | None
    r_error_ci_high_95_ms: float | None
    n_recordings_m_zero: int
    recordings_by_m: dict[int, int]
    # Criterion 2 & 3: systolic rise selection & coverage
    rise_correct_rate: MetricSummary
    coverage_rate: MetricSummary
    # Item 4: descriptive reporting (never used for selection)
    consensus_beat_rate: MetricSummary
    ok_rate_on_disagreed: MetricSummary
    ok_rate_on_both_undetermined: MetricSummary
    worst_case_rise_correct_rate: MetricSummary
    n_subjects_total: int
    n_subjects_both_visits_present: int
    n_subjects_both_visits_ge_n_min: int
    fraction_subjects_both_visits_ge_n_min: float | None

    def to_dict(self) -> dict[str, object]:
        return strict_json(
            {
                "config_id": self.config_id,
                "consensus_beat_rate": self.consensus_beat_rate.to_dict(),
                "coverage_rate": self.coverage_rate.to_dict(),
                "criterion_1_error_pass": self.criterion_1_error_pass,
                "criterion_1_polarity_pass": self.criterion_1_polarity_pass,
                "criterion_2_rise_pass": self.criterion_2_rise_pass,
                "criterion_3_coverage_pass": self.criterion_3_coverage_pass,
                "fraction_subjects_both_visits_ge_n_min": self.fraction_subjects_both_visits_ge_n_min,
                "n_recordings_m_zero": self.n_recordings_m_zero,
                "n_subjects_both_visits_ge_n_min": self.n_subjects_both_visits_ge_n_min,
                "n_subjects_both_visits_present": self.n_subjects_both_visits_present,
                "n_subjects_total": self.n_subjects_total,
                "ok_rate_on_both_undetermined": self.ok_rate_on_both_undetermined.to_dict(),
                "ok_rate_on_disagreed": self.ok_rate_on_disagreed.to_dict(),
                "passed_all_criteria": self.passed_all_criteria,
                "polarity_rate_recording_mean": self.polarity_rate_recording_mean,
                "polarity_rate_subject_mean": self.polarity_rate_subject_mean.to_dict(),
                "ppg_polarity_used": self.ppg_polarity_used,
                "r_error_ci_high_95_ms": self.r_error_ci_high_95_ms,
                "r_error_ci_low_95_ms": self.r_error_ci_low_95_ms,
                "r_median_abs_error_ms": self.r_median_abs_error_ms,
                "recordings_by_m": {
                    str(k): v for k, v in sorted(self.recordings_by_m.items())
                },
                "rise_correct_rate": self.rise_correct_rate.to_dict(),
                "split_name": self.split_name,
                "worst_case_rise_correct_rate": self.worst_case_rise_correct_rate.to_dict(),
            }
        )


@dataclass(frozen=True)
class TuningSelectionResult:
    """Outcome of the complete SAP section 5 tuning + single holdout pass."""

    status: str  # "selected" or "descriptive_only"
    reason: str | None
    seed_tune: int
    ppg_polarity_decision: DatasetPpgPolarityDecision
    selected_config_id: str | None
    tuning_trials: tuple[ConfigEvaluationResult, ...]
    holdout_evaluation: ConfigEvaluationResult | None
    selected_config_path: str | None = None
    selected_config_sha256: str | None = None
    tuning_log_path: str | None = None
    tuning_log_sha256: str | None = None


# ---------------------------------------------------------------------------
# 1. Pre-detector beat sampling (locked before running detector)
# ---------------------------------------------------------------------------


def build_annotation_manifest(
    recordings: Sequence[TuningRecording],
    *,
    seed_tune: int = SEED_TUNE,
    split_name: str = "tuning",
    output_path: str | os.PathLike[str] | None = None,
) -> tuple[tuple[SampledWindowEntry, ...], str | None]:
    """Deterministically sample ``t_start ~ Uniform[50, 95) s`` for every recording.

    Sorted by ``recording_key`` (Unicode code-point order). Refuses duplicate keys
    or overwriting an existing ``output_path``.
    """
    seen: set[str] = set()
    entries: list[SampledWindowEntry] = []
    for rec in sorted(recordings, key=lambda r: r.recording_key):
        if rec.recording_key in seen:
            raise ValueError(f"Duplicate recording_key: {rec.recording_key!r}")
        seen.add(rec.recording_key)
        t_start = sample_annotation_start_s(seed_tune, rec.recording_key)
        entries.append(
            SampledWindowEntry(
                pid=rec.pid,
                recording_key=rec.recording_key,
                phase=rec.phase,
                measurement=rec.measurement,
                t_start_s=t_start,
            )
        )

    sha: str | None = None
    if output_path is not None:
        payload = {
            "entries": [e.to_dict() for e in entries],
            "schema_version": ANNOTATION_MANIFEST_SCHEMA,
            "seed_tune": int(seed_tune),
            "split_name": split_name,
            "version": VERSION,
        }
        sha = write_canonical_json(output_path, payload)
    return tuple(entries), sha


# ---------------------------------------------------------------------------
# 2. Blind two-annotator JSON I/O and consensus reconciliation
# ---------------------------------------------------------------------------


def save_annotator_file(
    path: str | os.PathLike[str],
    *,
    annotator_id: str,
    split_name: str,
    seed_tune: int,
    recordings: Sequence[RecordingAnnotation],
) -> str:
    """Write one blind annotator's labels as canonical UTF-8/LF JSON (no overwrite)."""
    if not isinstance(annotator_id, str) or not annotator_id.strip():
        raise ValueError("annotator_id must be a non-empty string")
    for rec in recordings:
        if rec.annotator_id != annotator_id:
            raise ValueError(
                f"Recording {rec.recording_key!r} annotator_id {rec.annotator_id!r} "
                f"does not match file annotator_id {annotator_id!r}"
            )
    payload = {
        "annotator_id": annotator_id,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "recordings": [
            rec.to_dict() for rec in sorted(recordings, key=lambda r: r.recording_key)
        ],
        "schema_version": ANNOTATOR_LABELS_SCHEMA,
        "seed_tune": int(seed_tune),
        "split_name": split_name,
        "version": VERSION,
    }
    return write_canonical_json(path, payload)


def load_annotator_file(
    path: str | os.PathLike[str],
) -> tuple[str, dict[str, RecordingAnnotation], str]:
    """Load and validate one blind annotator JSON file; returns
    ``(annotator_id, {recording_key: RecordingAnnotation}, raw_sha256)``."""
    target = Path(path)
    raw_sha = sha256_bytes_file(target)
    data = json.loads(target.read_text(encoding="utf-8"))
    if (
        not isinstance(data, dict)
        or data.get("schema_version") != ANNOTATOR_LABELS_SCHEMA
    ):
        raise ValueError(
            f"Annotator file schema_version must be {ANNOTATOR_LABELS_SCHEMA!r}"
        )
    annotator_id = data.get("annotator_id")
    if not isinstance(annotator_id, str) or not annotator_id.strip():
        raise ValueError("Annotator file missing valid annotator_id")
    raw_recs = data.get("recordings")
    if not isinstance(raw_recs, list):
        raise ValueError("Annotator file missing 'recordings' list")

    by_key: dict[str, RecordingAnnotation] = {}
    for item in raw_recs:
        key = str(item["recording_key"])
        if key in by_key:
            raise ValueError(f"Duplicate recording_key {key!r} in annotator file")
        beats = tuple(
            AnnotatedBeat(
                r_time_s=float(b["r_time_s"]),
                rise_start_s=(
                    None if b["rise_start_s"] is None else float(b["rise_start_s"])
                ),
                rise_end_s=(
                    None if b["rise_end_s"] is None else float(b["rise_end_s"])
                ),
            )
            for b in item["beats"]
        )
        by_key[key] = RecordingAnnotation(
            annotator_id=annotator_id,
            pid=str(item["pid"]),
            recording_key=key,
            t_start_s=float(item["t_start_s"]),
            beats=beats,
        )
    return annotator_id, by_key, raw_sha


def intervals_consensus(
    a_start: float,
    a_end: float,
    b_start: float,
    b_end: float,
    *,
    min_overlap_fraction: float = OVERLAP_FRACTION_MIN,
) -> tuple[float, float] | None:
    """SAP section 5 consensus rule: two intervals agree iff their overlap is at
    least 50% of the shorter interval; consensus interval is the intersection."""
    len_a = a_end - a_start
    len_b = b_end - b_start
    if len_a <= 0.0 or len_b <= 0.0:
        return None
    inter_lo = max(a_start, b_start)
    inter_hi = min(a_end, b_end)
    overlap = inter_hi - inter_lo
    shorter = min(len_a, len_b)
    if overlap >= min_overlap_fraction * shorter - 1e-12 and inter_hi > inter_lo:
        return (float(inter_lo), float(inter_hi))
    return None


def compute_recording_consensus(
    ann_a: RecordingAnnotation,
    ann_b: RecordingAnnotation,
    *,
    r_match_tol_s: float = R_MATCH_TOL_S,
) -> RecordingConsensus:
    """Reconcile two independent annotators' markings on one recording."""
    if ann_a.annotator_id == ann_b.annotator_id:
        raise ValueError(
            "Two independent annotators must have distinct annotator_id values"
        )
    if ann_a.recording_key != ann_b.recording_key or ann_a.pid != ann_b.pid:
        raise ValueError("Cannot reconcile annotations from different recordings")

    beats_a = sorted(ann_a.beats, key=lambda b: b.r_time_s)
    beats_b = sorted(ann_b.beats, key=lambda b: b.r_time_s)
    na, nb = len(beats_a), len(beats_b)

    matched_a: set[int] = set()
    matched_b: set[int] = set()
    reconciled: list[ConsensusBeat] = []

    if na > 0 and nb > 0:
        ra = np.asarray([b.r_time_s for b in beats_a], dtype=np.float64)
        rb = np.asarray([b.r_time_s for b in beats_b], dtype=np.float64)
        diff = np.abs(ra[:, None] - rb[None, :])
        feasible = diff <= r_match_tol_s + 1e-12
        cost = np.where(feasible, diff, 1e6)
        row_ind, col_ind = linear_sum_assignment(cost)
        for i, j in zip(row_ind, col_ind):
            if not feasible[i, j]:
                continue
            matched_a.add(int(i))
            matched_b.add(int(j))
            ba, bb = beats_a[i], beats_b[j]
            r_mid = 0.5 * (ba.r_time_s + bb.r_time_s)
            if ba.is_undetermined and bb.is_undetermined:
                reconciled.append(
                    ConsensusBeat(
                        r_time_s=r_mid,
                        category="both_undetermined",
                        consensus_interval_s=None,
                        annotator_a_r_s=ba.r_time_s,
                        annotator_b_r_s=bb.r_time_s,
                    )
                )
            elif ba.is_undetermined or bb.is_undetermined:
                reconciled.append(
                    ConsensusBeat(
                        r_time_s=r_mid,
                        category="disagreed",
                        consensus_interval_s=None,
                        annotator_a_r_s=ba.r_time_s,
                        annotator_b_r_s=bb.r_time_s,
                    )
                )
            else:
                assert (
                    ba.rise_start_s is not None
                    and ba.rise_end_s is not None
                    and bb.rise_start_s is not None
                    and bb.rise_end_s is not None
                )
                inter = intervals_consensus(
                    ba.rise_start_s, ba.rise_end_s, bb.rise_start_s, bb.rise_end_s
                )
                if inter is not None:
                    reconciled.append(
                        ConsensusBeat(
                            r_time_s=r_mid,
                            category="consensus",
                            consensus_interval_s=inter,
                            annotator_a_r_s=ba.r_time_s,
                            annotator_b_r_s=bb.r_time_s,
                        )
                    )
                else:
                    reconciled.append(
                        ConsensusBeat(
                            r_time_s=r_mid,
                            category="disagreed",
                            consensus_interval_s=None,
                            annotator_a_r_s=ba.r_time_s,
                            annotator_b_r_s=bb.r_time_s,
                        )
                    )

    # Unmatched R beats (marked by only one annotator) count as "disagreed".
    for i, ba in enumerate(beats_a):
        if i not in matched_a:
            reconciled.append(
                ConsensusBeat(
                    r_time_s=ba.r_time_s,
                    category="disagreed",
                    consensus_interval_s=None,
                    annotator_a_r_s=ba.r_time_s,
                    annotator_b_r_s=None,
                )
            )
    for j, bb in enumerate(beats_b):
        if j not in matched_b:
            reconciled.append(
                ConsensusBeat(
                    r_time_s=bb.r_time_s,
                    category="disagreed",
                    consensus_interval_s=None,
                    annotator_a_r_s=None,
                    annotator_b_r_s=bb.r_time_s,
                )
            )

    reconciled.sort(key=lambda b: b.r_time_s)
    return RecordingConsensus(
        pid=ann_a.pid,
        recording_key=ann_a.recording_key,
        annotator_a_id=ann_a.annotator_id,
        annotator_b_id=ann_b.annotator_id,
        beats=tuple(reconciled),
        n_consensus=sum(1 for b in reconciled if b.category == "consensus"),
        n_disagreed=sum(1 for b in reconciled if b.category == "disagreed"),
        n_both_undetermined=sum(
            1 for b in reconciled if b.category == "both_undetermined"
        ),
    )


# ---------------------------------------------------------------------------
# 3. Detector steepest-point helper matching fiducials.feet_after_r exactly
# ---------------------------------------------------------------------------


def _detect_r_statuses_and_steepest(
    recording: TuningRecording,
    config: Paper1SignalConfig,
    *,
    fixed_ppg_polarity: int | None,
) -> tuple[np.ndarray, list[str], list[float | None], bool]:
    """Run P1-P5 on one recording and return ``(auto_r_times, statuses,
    steepest_t_per_r, has_ge_n_min_pat)``.

    ``steepest_t_per_r[i]`` is the timestamp (in seconds relative to ``t[0]``) of
    point A (the steepest forward step of the chosen rising run in
    ``fiducials.feet_after_r``) for ``auto_r_times[i]``, or ``None`` if no rise
    qualified.
    """
    tb = check_timebase_p12(recording.t, config)
    if not tb.ok or tb.fs_hz is None:
        return np.array([], dtype=float), [], [], False

    ppg_win = filter_window_zero_phase(
        recording.t,
        recording.optical,
        band_hz=config.ppg_band_hz,
        order=config.filter_order,
        fs_hz=tb.fs_hz,
        window_start_s=config.window_start_s,
        window_end_s=config.window_end_s,
        prepad_s=config.filter_prepad_s,
    )
    ecg_win = filter_window_zero_phase(
        recording.t,
        recording.ekg,
        band_hz=config.ecg_band_hz,
        order=config.filter_order,
        fs_hz=tb.fs_hz,
        window_start_s=config.window_start_s,
        window_end_s=config.window_end_s,
        prepad_s=config.filter_prepad_s,
    )
    if ppg_win is None or ecg_win is None:
        return np.array([], dtype=float), [], [], False

    t_win, ppg_filt = ppg_win
    ecg_res = detect_ecg_polarity_and_r_peaks(ecg_win[0], ecg_win[1], tb.fs_hz, config)
    if ecg_res.status != "ok" or ecg_res.r_times.size == 0:
        return np.array([], dtype=float), [], [], False

    if fixed_ppg_polarity in (-1, 1):
        ppg_pol = int(fixed_ppg_polarity)
    else:
        ppg_pol = detect_ppg_polarity_ppg_only_p11(ppg_filt, tb.fs_hz, config).polarity
    if ppg_pol not in (-1, 1):
        return (
            ecg_res.r_times,
            ["no_rise"] * int(ecg_res.r_times.size),
            [None] * int(ecg_res.r_times.size),
            False,
        )

    ppg_oriented = ppg_pol * ppg_filt
    sig_cfg = config.to_signal_config(
        ecg_polarity=ecg_res.polarity, ppg_polarity=ppg_pol
    )
    _, statuses, _ = feet_after_r(
        ppg_oriented,
        t_win,
        ecg_res.r_times,
        sig_cfg,
        rise_min_fraction=config.foot_rise_min_fraction,
        ambiguous_fraction=config.foot_ambiguous_fraction,
        search_s=config.foot_search_s,
    )

    # Reconstruct point A (steepest sample time of the exact chosen run).
    r_times = ecg_res.r_times
    n = len(r_times)
    ends = [
        min(r + config.foot_search_s, r_times[i + 1] if i + 1 < n else np.inf)
        for i, r in enumerate(r_times)
    ]
    local = []
    for r, end in zip(r_times, ends):
        inside = ppg_oriented[(t_win >= r) & (t_win < end)]
        if len(inside) > 1:
            local.append(float(np.ptp(inside)))
    scale = float(np.median(local)) if local else 0.0
    runs, _ = _rising_runs(
        ppg_oriented,
        t_win,
        bridge_steps(t_win),
        RUN_BRIDGE_DROP * scale,
    )

    steepest_per_r: list[float | None] = []
    for r, end in zip(r_times, ends):
        chosen_steep: float | None = None
        for start, stop, steep in runs:
            if not (r <= t_win[start] < end):
                continue
            rise = ppg_oriented[stop] - ppg_oriented[start]
            if scale > 0.0 and rise >= config.foot_rise_min_fraction * scale:
                chosen_steep = float(t_win[steep])
                break
        steepest_per_r.append(chosen_steep)

    # Also compute full window feature result to check N_min usable beats for item 4.
    win_feat = extract_aurora_window_features(
        recording.t,
        recording.ekg,
        recording.optical,
        recording.accel_x,
        recording.accel_y,
        recording.accel_z,
        config=config,
        fixed_ppg_polarity=fixed_ppg_polarity,
    )
    has_ge_n_min = (
        win_feat.window_status == "ok"
        and win_feat.pat is not None
        and win_feat.pat.n_valid_after_mad >= config.n_min
        and win_feat.ppg is not None
        and win_feat.ppg.has_core_four
    )
    return r_times, statuses, steepest_per_r, has_ge_n_min


# ---------------------------------------------------------------------------
# 4. Hierarchical subject-equal aggregation + cluster bootstrap 95% CI
# ---------------------------------------------------------------------------


def _aggregate_subject_metric(
    per_subject_rec_values: Mapping[str, list[float]],
    *,
    n_zero_denom: int,
    n_boot: int,
    seed_tune: int,
    salt: str,
) -> MetricSummary:
    """Average equally over recordings within each subject, then equally over
    subjects; compute cluster bootstrap 95% CI resampling subjects with
    replacement (SAP paper 1 section 5)."""
    valid_pids = sorted(pid for pid, vals in per_subject_rec_values.items() if vals)
    n_subj = len(valid_pids)
    n_recs = sum(len(per_subject_rec_values[pid]) for pid in valid_pids)
    if n_subj == 0:
        return MetricSummary(None, None, None, 0, 0, n_zero_denom)

    subj_means = np.asarray(
        [float(np.mean(per_subject_rec_values[pid])) for pid in valid_pids],
        dtype=np.float64,
    )
    point = float(np.mean(subj_means))
    if n_boot <= 0 or n_subj < 2:
        return MetricSummary(point, point, point, n_subj, n_recs, n_zero_denom)

    rng = np.random.Generator(
        np.random.PCG64([int(seed_tune), sum(ord(c) for c in salt)])
    )
    idx = rng.integers(0, n_subj, size=(int(n_boot), n_subj))
    boot_means = subj_means[idx].mean(axis=1)
    lo, hi = np.percentile(boot_means, [2.5, 97.5])
    return MetricSummary(point, float(lo), float(hi), n_subj, n_recs, n_zero_denom)


def _cluster_bootstrap_recording_median(
    per_subject_rec_values: Mapping[str, list[float]],
    *,
    n_boot: int,
    seed_tune: int,
) -> tuple[float | None, float | None, float | None]:
    """Median across recordings (equal weight per recording) with subject-cluster
    bootstrap 95% CI (SAP section 5 Criterion 1 error)."""
    valid_pids = sorted(pid for pid, vals in per_subject_rec_values.items() if vals)
    all_vals = [v for pid in valid_pids for v in per_subject_rec_values[pid]]
    if not all_vals:
        return None, None, None
    point = float(np.median(all_vals))
    n_subj = len(valid_pids)
    if n_boot <= 0 or n_subj < 2:
        return point, point, point

    rng = np.random.Generator(np.random.PCG64([int(seed_tune), 101]))
    boot_meds = np.empty(int(n_boot), dtype=np.float64)
    subj_arrays = [per_subject_rec_values[pid] for pid in valid_pids]
    for b in range(int(n_boot)):
        draw = rng.integers(0, n_subj, size=n_subj)
        pooled: list[float] = []
        for idx in draw:
            pooled.extend(subj_arrays[int(idx)])
        boot_meds[b] = float(np.median(pooled))
    lo, hi = np.percentile(boot_meds, [2.5, 97.5])
    return point, float(lo), float(hi)


# ---------------------------------------------------------------------------
# 5. Evaluate one candidate config & run ordered C0..C5 selection + holdout
# ---------------------------------------------------------------------------


def evaluate_config_on_split(
    recordings: Sequence[TuningRecording],
    consensus_by_key: Mapping[str, RecordingConsensus],
    config: Paper1SignalConfig,
    *,
    fixed_ppg_polarity: int | None,
    split_name: str = "tuning",
    seed_tune: int = SEED_TUNE,
    n_boot: int = DEFAULT_BOOTSTRAP_REPS,
) -> ConfigEvaluationResult:
    """Evaluate one ``Paper1SignalConfig`` against two-annotator consensus
    according to SAP paper 1 section 5 (Criteria 1-3 + Item 4)."""
    pol_by_subj: dict[str, list[float]] = {}
    pol_rec_values: list[float] = []
    r_err_by_subj: dict[str, list[float]] = {}
    rise_by_subj: dict[str, list[float]] = {}
    cov_by_subj: dict[str, list[float]] = {}
    cons_rate_by_subj: dict[str, list[float]] = {}
    ok_dis_by_subj: dict[str, list[float]] = {}
    ok_und_by_subj: dict[str, list[float]] = {}
    worst_rise_by_subj: dict[str, list[float]] = {}

    zero_rise = 0
    zero_cov = 0
    zero_cons = 0
    zero_dis = 0
    zero_und = 0
    zero_worst = 0
    n_m_zero = 0
    recs_by_m: dict[int, int] = {}

    subject_phases_present: dict[str, set[str]] = {}
    subject_phases_usable: dict[str, set[str]] = {}

    for rec in sorted(recordings, key=lambda r: r.recording_key):
        if rec.recording_key not in consensus_by_key:
            raise KeyError(
                f"Missing consensus annotation for recording_key {rec.recording_key!r}"
            )
        cons = consensus_by_key[rec.recording_key]
        subject_phases_present.setdefault(rec.pid, set()).add(rec.phase)

        auto_r, statuses, steepest_per_r, has_ge_n_min = (
            _detect_r_statuses_and_steepest(
                rec, config, fixed_ppg_polarity=fixed_ppg_polarity
            )
        )
        if has_ge_n_min:
            subject_phases_usable.setdefault(rec.pid, set()).add(rec.phase)

        # Criterion 1: one-to-one R matching (15 ms), m == 0 counts as False.
        manual_r = cons.consensus_r_times
        match_res = match_r_peaks_one_to_one(
            manual_r, auto_r, max_error_s=R_MATCH_TOL_S, target_beats=10
        )
        recs_by_m[match_res.m_manual] = recs_by_m.get(match_res.m_manual, 0) + 1
        if match_res.m_manual == 0:
            n_m_zero += 1
        pol_flag = 1.0 if match_res.correct_polarity else 0.0
        pol_by_subj.setdefault(rec.pid, []).append(pol_flag)
        pol_rec_values.append(pol_flag)
        if match_res.median_abs_error_ms is not None:
            r_err_by_subj.setdefault(rec.pid, []).append(match_res.median_abs_error_ms)

        # Map each manual beat (up to first 10) to matched auto R index (if any).
        beats_used = cons.beats[:10]
        manual_to_auto = {m_i: a_i for m_i, a_i, _ in match_res.matched_pairs}

        n_beats_total = len(beats_used)
        n_cons = 0
        n_cons_ok = 0
        n_cons_ok_correct = 0
        n_dis = 0
        n_dis_ok = 0
        n_und = 0
        n_und_ok = 0

        for idx_m, beat in enumerate(beats_used):
            a_i = manual_to_auto.get(idx_m)
            is_ok = a_i is not None and statuses[a_i] == "ok"
            if beat.category == "consensus":
                n_cons += 1
                if is_ok:
                    n_cons_ok += 1
                    assert a_i is not None and beat.consensus_interval_s is not None
                    st_t = steepest_per_r[a_i]
                    lo, hi = beat.consensus_interval_s
                    if st_t is not None and (lo - 1e-9 <= st_t <= hi + 1e-9):
                        n_cons_ok_correct += 1
            elif beat.category == "disagreed":
                n_dis += 1
                if is_ok:
                    n_dis_ok += 1
            elif beat.category == "both_undetermined":
                n_und += 1
                if is_ok:
                    n_und_ok += 1

        if n_cons_ok > 0:
            rise_by_subj.setdefault(rec.pid, []).append(n_cons_ok_correct / n_cons_ok)
        else:
            zero_rise += 1

        if n_cons > 0:
            cov_by_subj.setdefault(rec.pid, []).append(n_cons_ok / n_cons)
        else:
            zero_cov += 1

        if n_beats_total > 0:
            cons_rate_by_subj.setdefault(rec.pid, []).append(n_cons / n_beats_total)
        else:
            zero_cons += 1

        if n_dis > 0:
            ok_dis_by_subj.setdefault(rec.pid, []).append(n_dis_ok / n_dis)
        else:
            zero_dis += 1

        if n_und > 0:
            ok_und_by_subj.setdefault(rec.pid, []).append(n_und_ok / n_und)
        else:
            zero_und += 1

        worst_den = n_cons_ok + n_dis_ok + n_und_ok
        if worst_den > 0:
            worst_rise_by_subj.setdefault(rec.pid, []).append(
                n_cons_ok_correct / worst_den
            )
        else:
            zero_worst += 1

    pol_summary = _aggregate_subject_metric(
        pol_by_subj, n_zero_denom=0, n_boot=n_boot, seed_tune=seed_tune, salt="pol"
    )
    pol_rec_mean = float(np.mean(pol_rec_values)) if pol_rec_values else None
    r_err_med, r_err_lo, r_err_hi = _cluster_bootstrap_recording_median(
        r_err_by_subj, n_boot=n_boot, seed_tune=seed_tune
    )
    rise_summary = _aggregate_subject_metric(
        rise_by_subj,
        n_zero_denom=zero_rise,
        n_boot=n_boot,
        seed_tune=seed_tune,
        salt="rise",
    )
    cov_summary = _aggregate_subject_metric(
        cov_by_subj,
        n_zero_denom=zero_cov,
        n_boot=n_boot,
        seed_tune=seed_tune,
        salt="cov",
    )
    cons_summary = _aggregate_subject_metric(
        cons_rate_by_subj,
        n_zero_denom=zero_cons,
        n_boot=n_boot,
        seed_tune=seed_tune,
        salt="cons",
    )
    ok_dis_summary = _aggregate_subject_metric(
        ok_dis_by_subj,
        n_zero_denom=zero_dis,
        n_boot=n_boot,
        seed_tune=seed_tune,
        salt="dis",
    )
    ok_und_summary = _aggregate_subject_metric(
        ok_und_by_subj,
        n_zero_denom=zero_und,
        n_boot=n_boot,
        seed_tune=seed_tune,
        salt="und",
    )
    worst_summary = _aggregate_subject_metric(
        worst_rise_by_subj,
        n_zero_denom=zero_worst,
        n_boot=n_boot,
        seed_tune=seed_tune,
        salt="worst",
    )

    n_subj_total = len(subject_phases_present)
    n_both_present = sum(
        1
        for phases in subject_phases_present.values()
        if "initial" in phases and "return" in phases
    )
    n_both_usable = sum(
        1
        for phases in subject_phases_usable.values()
        if "initial" in phases and "return" in phases
    )
    frac_both_usable = n_both_usable / n_both_present if n_both_present > 0 else None

    # Criteria 1-3 point-estimate gates (SAP section 5).
    c1_pol = (
        pol_summary.point_estimate is not None
        and pol_summary.point_estimate >= POLARITY_RATE_MIN - 1e-12
    )
    c1_err = r_err_med is not None and r_err_med <= R_MEDIAN_ABS_ERR_MAX_MS + 1e-12
    c2_rise = (
        rise_summary.point_estimate is not None
        and rise_summary.point_estimate >= RISE_CORRECT_RATE_MIN - 1e-12
    )
    c3_cov = (
        cov_summary.point_estimate is not None
        and cov_summary.point_estimate >= COVERAGE_RATE_MIN - 1e-12
    )
    passed_all = c1_pol and c1_err and c2_rise and c3_cov

    return ConfigEvaluationResult(
        config_id=config.config_id,
        split_name=split_name,
        ppg_polarity_used=fixed_ppg_polarity,
        passed_all_criteria=passed_all,
        criterion_1_polarity_pass=c1_pol,
        criterion_1_error_pass=c1_err,
        criterion_2_rise_pass=c2_rise,
        criterion_3_coverage_pass=c3_cov,
        polarity_rate_subject_mean=pol_summary,
        polarity_rate_recording_mean=pol_rec_mean,
        r_median_abs_error_ms=r_err_med,
        r_error_ci_low_95_ms=r_err_lo,
        r_error_ci_high_95_ms=r_err_hi,
        n_recordings_m_zero=n_m_zero,
        recordings_by_m=recs_by_m,
        rise_correct_rate=rise_summary,
        coverage_rate=cov_summary,
        consensus_beat_rate=cons_summary,
        ok_rate_on_disagreed=ok_dis_summary,
        ok_rate_on_both_undetermined=ok_und_summary,
        worst_case_rise_correct_rate=worst_summary,
        n_subjects_total=n_subj_total,
        n_subjects_both_visits_present=n_both_present,
        n_subjects_both_visits_ge_n_min=n_both_usable,
        fraction_subjects_both_visits_ge_n_min=frac_both_usable,
    )


def run_tuning_selection(
    tuning_recordings: Sequence[TuningRecording],
    tuning_consensus: Mapping[str, RecordingConsensus],
    holdout_recordings: Sequence[TuningRecording],
    holdout_consensus: Mapping[str, RecordingConsensus],
    *,
    configs: Sequence[Paper1SignalConfig] = PAPER1_CONFIGS,
    seed_tune: int = SEED_TUNE,
    n_boot: int = DEFAULT_BOOTSTRAP_REPS,
    tuning_log_output_path: str | os.PathLike[str] | None = None,
    selected_config_output_path: str | os.PathLike[str] | None = None,
) -> TuningSelectionResult:
    """Run the full SAP paper 1 section 5 tuning & single-holdout procedure:

    1. Decide dataset PPG polarity ONCE on ``tuning_recordings`` using C0 (P11).
    2. Evaluate candidate configs in exact priority order (C0..C5); stop at the
       FIRST config passing Criteria 1-3 on tuning (log every tried config).
    3. Verify that single selected config ONCE on ``holdout_recordings``.
       If holdout fails, stop immediately as ``descriptive_only`` (never try a
       second config on holdout).
    4. Optionally write canonical UTF-8/LF JSON tuning log and selected signal
       config file (refusing overwrite), returning raw-byte SHA-256 digests.
    """
    if not configs or configs[0].config_id != "C0":
        raise ValueError("Candidate configs must start with C0 (SAP section 5)")

    # Ensure tuning and holdout subjects are strictly disjoint.
    tune_pids = {r.pid for r in tuning_recordings}
    hold_pids = {r.pid for r in holdout_recordings}
    overlap_pids = tune_pids & hold_pids
    if overlap_pids:
        raise ValueError(
            f"Tuning and holdout splits must be disjoint by subject; overlap: {sorted(overlap_pids)}"
        )

    # Step 1: P11 dataset PPG polarity decided ONCE with C0 on tuning split.
    pol_decision = decide_dataset_ppg_polarity_p11(
        [(r.t, r.ekg, r.optical) for r in tuning_recordings],
        config_c0=configs[0],
    )
    fixed_pol = pol_decision.locked_polarity

    # Step 2: Evaluate in exact priority order; select the FIRST passing config.
    trials: list[ConfigEvaluationResult] = []
    chosen_cfg: Paper1SignalConfig | None = None
    for cfg in configs:
        res = evaluate_config_on_split(
            tuning_recordings,
            tuning_consensus,
            cfg,
            fixed_ppg_polarity=fixed_pol,
            split_name="tuning",
            seed_tune=seed_tune,
            n_boot=n_boot,
        )
        trials.append(res)
        if res.passed_all_criteria:
            chosen_cfg = cfg
            break

    holdout_eval: ConfigEvaluationResult | None = None
    if chosen_cfg is None:
        status = "descriptive_only"
        reason: str | None = "no_tuning_candidate_passed"
        selected_id: str | None = None
    else:
        # Step 3: SINGLE check on holdout split — never retry on failure!
        holdout_eval = evaluate_config_on_split(
            holdout_recordings,
            holdout_consensus,
            chosen_cfg,
            fixed_ppg_polarity=fixed_pol,
            split_name="holdout",
            seed_tune=seed_tune,
            n_boot=n_boot,
        )
        if holdout_eval.passed_all_criteria:
            status = "selected"
            reason = None
            selected_id = chosen_cfg.config_id
        else:
            status = "descriptive_only"
            reason = "holdout_check_failed"
            selected_id = None

    sel_cfg_path_str: str | None = None
    sel_cfg_sha: str | None = None
    if (
        status == "selected"
        and chosen_cfg is not None
        and selected_config_output_path is not None
    ):
        cfg_payload = {
            "config_id": chosen_cfg.config_id,
            "ecg_band_hz": list(chosen_cfg.ecg_band_hz),
            "edge_s": chosen_cfg.edge_s,
            "filter_order": chosen_cfg.filter_order,
            "foot_ambiguous_fraction": chosen_cfg.foot_ambiguous_fraction,
            "foot_rise_min_fraction": chosen_cfg.foot_rise_min_fraction,
            "foot_search_s": chosen_cfg.foot_search_s,
            "locked_ppg_polarity": fixed_pol,
            "ppg_band_hz": list(chosen_cfg.ppg_band_hz),
            "r_energy_window_s": chosen_cfg.r_energy_window_s,
            "r_prominence_fraction": chosen_cfg.r_prominence_fraction,
            "r_refractory_s": chosen_cfg.r_refractory_s,
            "schema_version": SIGNAL_CONFIG_SCHEMA,
            "seed_tune": int(seed_tune),
            "version": VERSION,
        }
        sel_cfg_sha = write_canonical_json(selected_config_output_path, cfg_payload)
        sel_cfg_path_str = str(selected_config_output_path)

    log_path_str: str | None = None
    log_sha: str | None = None
    if tuning_log_output_path is not None:
        log_payload = {
            "created_utc": datetime.now(timezone.utc).isoformat(),
            "holdout_evaluation": (
                None if holdout_eval is None else holdout_eval.to_dict()
            ),
            "ppg_polarity_decision": {
                "locked_polarity": pol_decision.locked_polarity,
                "n_clear_r_aligned": pol_decision.n_clear_r_aligned,
                "n_disagree_r_vs_ppg_only": pol_decision.n_disagree_r_vs_ppg_only,
                "n_negative": pol_decision.n_negative,
                "n_positive": pol_decision.n_positive,
                "n_total_recordings": pol_decision.n_total_recordings,
            },
            "reason": reason,
            "schema_version": TUNING_LOG_SCHEMA,
            "seed_tune": int(seed_tune),
            "selected_config_id": selected_id,
            "selected_config_sha256": sel_cfg_sha,
            "status": status,
            "tuning_trials": [t.to_dict() for t in trials],
            "version": VERSION,
        }
        log_sha = write_canonical_json(tuning_log_output_path, log_payload)
        log_path_str = str(tuning_log_output_path)

    return TuningSelectionResult(
        status=status,
        reason=reason,
        seed_tune=int(seed_tune),
        ppg_polarity_decision=pol_decision,
        selected_config_id=selected_id,
        tuning_trials=tuple(trials),
        holdout_evaluation=holdout_eval,
        selected_config_path=sel_cfg_path_str,
        selected_config_sha256=sel_cfg_sha,
        tuning_log_path=log_path_str,
        tuning_log_sha256=log_sha,
    )


# ---------------------------------------------------------------------------
# 6. Offline blind dual-annotator HTML generator (zero algorithm outputs!)
# ---------------------------------------------------------------------------


def build_blind_annotator_html(
    recordings: Sequence[TuningRecording],
    manifest_entries: Sequence[SampledWindowEntry],
    *,
    annotator_id: str,
    split_name: str = "tuning",
    seed_tune: int = SEED_TUNE,
    config_for_filtering: Paper1SignalConfig = PAPER1_CONFIGS[0],
    fixed_ppg_polarity: int | None = None,
    output_path: str | os.PathLike[str] | None = None,
) -> str:
    """Build a self-contained offline HTML interface for ONE blind annotator.

    Displays ONLY P1-filtered ECG and P2-filtered PPG in ``[t_start, 110) s``
    (zero detector outputs, zero R guesses, zero PAT, zero BP, zero other
    annotator labels). Exports ``paper1-annotator-labels-v1`` JSON locally.
    """
    if not isinstance(annotator_id, str) or not annotator_id.strip():
        raise ValueError("annotator_id must be a non-empty string")
    rec_map = {r.recording_key: r for r in recordings}
    items_payload: list[dict[str, object]] = []
    for entry in sorted(manifest_entries, key=lambda e: e.recording_key):
        rec = rec_map[entry.recording_key]
        tb = check_timebase_p12(rec.t, config_for_filtering)
        if not tb.ok or tb.fs_hz is None:
            continue
        ecg_win = filter_window_zero_phase(
            rec.t,
            rec.ekg,
            band_hz=config_for_filtering.ecg_band_hz,
            order=config_for_filtering.filter_order,
            fs_hz=tb.fs_hz,
            window_start_s=config_for_filtering.window_start_s,
            window_end_s=config_for_filtering.window_end_s,
            prepad_s=config_for_filtering.filter_prepad_s,
        )
        ppg_win = filter_window_zero_phase(
            rec.t,
            rec.optical,
            band_hz=config_for_filtering.ppg_band_hz,
            order=config_for_filtering.filter_order,
            fs_hz=tb.fs_hz,
            window_start_s=config_for_filtering.window_start_s,
            window_end_s=config_for_filtering.window_end_s,
            prepad_s=config_for_filtering.filter_prepad_s,
        )
        if ecg_win is None or ppg_win is None:
            continue
        t_win, ecg_f = ecg_win
        _, ppg_f = ppg_win
        if fixed_ppg_polarity in (-1, 1):
            ppg_f = fixed_ppg_polarity * ppg_f
        lo_s = max(config_for_filtering.window_start_s, entry.t_start_s - 0.5)
        hi_s = min(config_for_filtering.window_end_s, entry.t_start_s + 15.0)
        mask = (t_win >= lo_s) & (t_win <= hi_s)
        # Downsample 2x (250 Hz) strictly for lightweight browser rendering.
        t_seg = np.round(t_win[mask][::2], 4).tolist()
        ecg_seg = np.round(ecg_f[mask][::2], 5).tolist()
        ppg_seg = np.round(ppg_f[mask][::2], 5).tolist()
        items_payload.append(
            {
                "ecg": ecg_seg,
                "pid": entry.pid,
                "ppg": ppg_seg,
                "recording_key": entry.recording_key,
                "t": t_seg,
                "t_start_s": entry.t_start_s,
            }
        )

    embedded = json.dumps(
        {
            "annotator_id": annotator_id,
            "recordings": items_payload,
            "schema_version": ANNOTATOR_LABELS_SCHEMA,
            "seed_tune": int(seed_tune),
            "split_name": split_name,
            "version": VERSION,
        },
        allow_nan=False,
    )
    html = f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8" />
<title>Paper 1 Blind Annotator — {annotator_id}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, sans-serif; margin: 16px; background: #fafafa; color: #222; }}
  .bar {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 12px; }}
  button {{ padding: 6px 12px; cursor: pointer; }}
  canvas {{ display: block; width: 100%; max-width: 1100px; height: 220px; border: 1px solid #ccc; background: #fff; margin-bottom: 8px; cursor: crosshair; }}
  .info {{ font-size: 13px; color: #444; margin-bottom: 8px; }}
  table {{ border-collapse: collapse; font-size: 13px; margin-top: 8px; }}
  th, td {{ border: 1px solid #ccc; padding: 4px 8px; text-align: left; }}
</style>
</head>
<body>
<h2>Đánh dấu độc lập R &amp; sườn lên tâm thu PPG (SAP bài 1 mục 5)</h2>
<div class="info">
  Người đánh dấu: <strong id="annotator"></strong> |
  Tập: <strong id="split"></strong> |
  Chế độ che: <em>chỉ hiển thị ECG lọc P1 và PPG lọc P2 (không có kết quả bộ tìm, PAT, hay huyết áp)</em>.
</div>
<div class="bar">
  <button id="prevBtn">&larr; Bản ghi trước</button>
  <span id="recLabel"></span>
  <button id="nextBtn">Bản ghi sau &rarr;</button>
  <button id="modeR">1. Chọn đỉnh R (click trên ECG)</button>
  <button id="modeRise">2. Chọn khoảng sườn lên (click đầu &amp; cuối trên PPG)</button>
  <button id="markUndet">Gắn "không xác định" cho R đang chọn</button>
  <button id="undoBtn">Xóa nhịp cuối</button>
  <button id="exportBtn">Tải JSON nhãn</button>
</div>
<canvas id="ecgCanvas" width="1100" height="220"></canvas>
<canvas id="ppgCanvas" width="1100" height="220"></canvas>
<table id="beatTable">
  <thead><tr><th>#</th><th>R (s)</th><th>Sườn bắt đầu (s)</th><th>Sườn kết thúc (s)</th><th>Trạng thái</th></tr></thead>
  <tbody></tbody>
</table>
<script>
const PAYLOAD = {embedded};
let idx = 0;
let mode = "R";
let pendingRiseStart = null;
const labels = {{}};
for (const r of PAYLOAD.recordings) labels[r.recording_key] = [];

document.getElementById("annotator").textContent = PAYLOAD.annotator_id;
document.getElementById("split").textContent = PAYLOAD.split_name;

function drawSignal(canvas, t, y, color, tStart, markers) {{
  const ctx = canvas.getContext("2d");
  const W = canvas.width, H = canvas.height, pad = 36;
  ctx.clearRect(0, 0, W, H);
  if (!t.length) return;
  const tMin = t[0], tMax = t[t.length - 1];
  let yMin = Infinity, yMax = -Infinity;
  for (const v of y) {{ if (v < yMin) yMin = v; if (v > yMax) yMax = v; }}
  if (yMax <= yMin) {{ yMin -= 1; yMax += 1; }}
  const xOf = tv => pad + (tv - tMin) / (tMax - tMin) * (W - 2 * pad);
  const yOf = yv => H - pad - (yv - yMin) / (yMax - yMin) * (H - 2 * pad);
  // t_start guide
  ctx.strokeStyle = "#888"; ctx.setLineDash([4, 4]);
  ctx.beginPath(); ctx.moveTo(xOf(tStart), 8); ctx.lineTo(xOf(tStart), H - pad); ctx.stroke();
  ctx.setLineDash([]);
  // signal
  ctx.strokeStyle = color; ctx.lineWidth = 1.4; ctx.beginPath();
  for (let i = 0; i < t.length; i++) {{
    const x = xOf(t[i]), yy = yOf(y[i]);
    if (i === 0) ctx.moveTo(x, yy); else ctx.lineTo(x, yy);
  }}
  ctx.stroke();
  // markers
  for (const m of markers) {{
    if (m.type === "r") {{
      ctx.strokeStyle = "#d93025"; ctx.beginPath();
      ctx.moveTo(xOf(m.t), 8); ctx.lineTo(xOf(m.t), H - pad); ctx.stroke();
    }} else if (m.type === "rise") {{
      ctx.fillStyle = "rgba(24, 128, 56, 0.22)";
      const x1 = xOf(m.start), x2 = xOf(m.end);
      ctx.fillRect(x1, 8, Math.max(2, x2 - x1), H - pad - 8);
    }}
  }}
}}

function render() {{
  const rec = PAYLOAD.recordings[idx];
  if (!rec) return;
  document.getElementById("recLabel").textContent =
    `${{idx + 1}}/${{PAYLOAD.recordings.length}} — ${{rec.recording_key}} (t_start=${{rec.t_start_s.toFixed(3)}}s, chế độ=${{mode}})`;
  const beats = labels[rec.recording_key];
  const ecgMarkers = beats.map(b => ({{ type: "r", t: b.r_time_s }}));
  const ppgMarkers = [];
  for (const b of beats) {{
    ppgMarkers.push({{ type: "r", t: b.r_time_s }});
    if (b.rise_start_s !== null && b.rise_end_s !== null) {{
      ppgMarkers.push({{ type: "rise", start: b.rise_start_s, end: b.rise_end_s }});
    }}
  }}
  drawSignal(document.getElementById("ecgCanvas"), rec.t, rec.ecg, "#1a73e8", rec.t_start_s, ecgMarkers);
  drawSignal(document.getElementById("ppgCanvas"), rec.t, rec.ppg, "#188038", rec.t_start_s, ppgMarkers);
  const tbody = document.querySelector("#beatTable tbody");
  tbody.innerHTML = "";
  beats.forEach((b, i) => {{
    const tr = document.createElement("tr");
    const st = b.rise_start_s === null ? "không xác định" : "đã đánh sườn";
    tr.innerHTML = `<td>${{i + 1}}</td><td>${{b.r_time_s.toFixed(4)}}</td><td>${{b.rise_start_s === null ? "—" : b.rise_start_s.toFixed(4)}}</td><td>${{b.rise_end_s === null ? "—" : b.rise_end_s.toFixed(4)}}</td><td>${{st}}</td>`;
    tbody.appendChild(tr);
  }});
}}

function clickTime(canvas, evt, t) {{
  const rect = canvas.getBoundingClientRect();
  const x = (evt.clientX - rect.left) * (canvas.width / rect.width);
  const pad = 36;
  const frac = Math.min(1, Math.max(0, (x - pad) / (canvas.width - 2 * pad)));
  return t[0] + frac * (t[t.length - 1] - t[0]);
}}

document.getElementById("ecgCanvas").addEventListener("click", evt => {{
  const rec = PAYLOAD.recordings[idx]; if (!rec) return;
  if (mode !== "R") return;
  const tv = clickTime(evt.target, evt, rec.t);
  labels[rec.recording_key].push({{ r_time_s: Number(tv.toFixed(4)), rise_start_s: null, rise_end_s: null }});
  labels[rec.recording_key].sort((a, b) => a.r_time_s - b.r_time_s);
  render();
}});

document.getElementById("ppgCanvas").addEventListener("click", evt => {{
  const rec = PAYLOAD.recordings[idx]; if (!rec) return;
  if (mode !== "RISE") return;
  const beats = labels[rec.recording_key];
  if (!beats.length) return;
  const tv = clickTime(evt.target, evt, rec.t);
  if (pendingRiseStart === null) {{
    pendingRiseStart = tv;
  }} else {{
    const lo = Math.min(pendingRiseStart, tv), hi = Math.max(pendingRiseStart, tv);
    pendingRiseStart = null;
    if (hi > lo) {{
      const target = beats.find(b => b.rise_start_s === null) || beats[beats.length - 1];
      target.rise_start_s = Number(lo.toFixed(4));
      target.rise_end_s = Number(hi.toFixed(4));
      render();
    }}
  }}
}});

document.getElementById("prevBtn").onclick = () => {{ if (idx > 0) {{ idx--; pendingRiseStart = null; render(); }} }};
document.getElementById("nextBtn").onclick = () => {{ if (idx + 1 < PAYLOAD.recordings.length) {{ idx++; pendingRiseStart = null; render(); }} }};
document.getElementById("modeR").onclick = () => {{ mode = "R"; pendingRiseStart = null; render(); }};
document.getElementById("modeRise").onclick = () => {{ mode = "RISE"; pendingRiseStart = null; render(); }};
document.getElementById("markUndet").onclick = () => {{
  const rec = PAYLOAD.recordings[idx]; if (!rec) return;
  const beats = labels[rec.recording_key];
  if (beats.length) {{ beats[beats.length - 1].rise_start_s = null; beats[beats.length - 1].rise_end_s = null; render(); }}
}};
document.getElementById("undoBtn").onclick = () => {{
  const rec = PAYLOAD.recordings[idx]; if (!rec) return;
  labels[rec.recording_key].pop(); pendingRiseStart = null; render();
}};
document.getElementById("exportBtn").onclick = () => {{
  const out = {{
    annotator_id: PAYLOAD.annotator_id,
    created_utc: new Date().toISOString(),
    recordings: PAYLOAD.recordings.map(r => ({{
      annotator_id: PAYLOAD.annotator_id,
      beats: labels[r.recording_key],
      pid: r.pid,
      recording_key: r.recording_key,
      t_start_s: r.t_start_s,
    }})),
    schema_version: PAYLOAD.schema_version,
    seed_tune: PAYLOAD.seed_tune,
    split_name: PAYLOAD.split_name,
    version: PAYLOAD.version,
  }};
  const blob = new Blob([JSON.stringify(out, null, 2) + "\\n"], {{ type: "application/json" }});
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `paper1_annotations_${{PAYLOAD.split_name}}_${{PAYLOAD.annotator_id}}.json`;
  a.click();
}};
render();
</script>
</body>
</html>
"""
    if output_path is not None:
        target = Path(output_path)
        if target.exists():
            raise FileExistsError(f"Refusing to overwrite existing file: {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(html, encoding="utf-8", newline="\n")
    return html


# ---------------------------------------------------------------------------
# 7. Synthetic tuning & holdout generator (for Week 14 dry-run & testing only)
# ---------------------------------------------------------------------------


def make_synthetic_tuning_recording(
    *,
    pid: str,
    phase: str,
    measurement: str = "Sitting arm lap",
    fs_hz: float = 500.0,
    duration_s: float = 115.0,
    hr_bpm: float = 70.0,
    pat_s: float = 0.200,
    rise_duration_s: float = 0.120,
    ecg_polarity: int = 1,
    ppg_polarity: int = 1,
    pre_bump_fraction: float = 0.0,
) -> tuple[TuningRecording, np.ndarray, list[tuple[float, float]]]:
    """Generate a synthetic 500 Hz ECG+PPG recording with known R peaks and
    systolic-rise intervals (strictly synthetic, zero real data)."""
    n = int(round(duration_s * fs_hz))
    t = np.arange(n, dtype=np.float64) / fs_hz
    rr_s = 60.0 / hr_bpm
    r_peaks = np.arange(0.8, duration_s - 0.8, rr_s, dtype=np.float64)

    ecg = np.zeros(n, dtype=np.float64)
    ppg = np.zeros(n, dtype=np.float64)
    rise_intervals: list[tuple[float, float]] = []

    for r_t in r_peaks:
        ecg += ecg_polarity * 1.2 * np.exp(-0.5 * ((t - r_t) / 0.010) ** 2)
        ecg -= ecg_polarity * 0.25 * np.exp(-0.5 * ((t - (r_t + 0.025)) / 0.012) ** 2)
        # Smooth asymmetric systolic upstroke (cosine rise) + slower diastolic decay.
        foot_t = r_t + pat_s
        peak_t = foot_t + rise_duration_s
        rise_intervals.append((float(foot_t), float(peak_t)))

        if pre_bump_fraction > 0.0:
            bump_center = foot_t - 0.070
            ppg += (
                ppg_polarity
                * pre_bump_fraction
                * np.exp(-0.5 * ((t - bump_center) / 0.015) ** 2)
            )

        up_mask = (t >= foot_t) & (t < peak_t)
        phase_up = (t[up_mask] - foot_t) / rise_duration_s
        ppg[up_mask] += ppg_polarity * 0.5 * (1.0 - np.cos(np.pi * phase_up))

        decay_end = min(duration_s, peak_t + 0.45 * rr_s)
        dn_mask = (t >= peak_t) & (t < decay_end)
        phase_dn = (t[dn_mask] - peak_t) / (decay_end - peak_t)
        ppg[dn_mask] += ppg_polarity * 0.5 * (1.0 + np.cos(np.pi * phase_dn))

    recording_key = f"{pid}.{phase}.{measurement}"
    rec = TuningRecording(
        pid=pid,
        recording_key=recording_key,
        phase=phase,
        measurement=measurement,
        t=t,
        ekg=ecg,
        optical=ppg,
        accel_x=np.zeros(n, dtype=np.float64),
        accel_y=np.zeros(n, dtype=np.float64),
        accel_z=np.ones(n, dtype=np.float64),
    )
    return rec, r_peaks, rise_intervals
