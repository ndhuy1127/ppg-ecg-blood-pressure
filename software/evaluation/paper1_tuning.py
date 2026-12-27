"""Tuning of the signal processing on the development group (SAP paper 1 section 5).

Nothing here reads a blood pressure value or a model error. Each part of the
development group (tuning part, then holdout part) goes through the same steps:

1. ``collect_marking_recordings`` takes the baseline and return recordings of each
   person from the file structure, without those P10 or P12 drop, and
   ``write_sample_file`` writes the list with the start times t0.
2. Two people mark R and the systolic rise alone, on the page of
   ``paper1_marking_page.build_marking_page``; each saves one label file.
3. ``pair_r_marks`` pairs their R one to one. An R only one of them marked, and R
   closer than 0.4 s, go to ``build_review_page``: both decide together, on the ECG.
4. ``write_reference_file`` locks the reference R and the agreed rises before any
   detector runs on that part.
5. ``run_tuning_selection``: PPG sign (P11), C0 to C5 in order on the tuning part,
   one check of the chosen configuration on the holdout part. The signal
   configuration file is written whatever the result, then the log.

Every file is strict JSON and names the files it was made from by SHA-256 of their
bytes, so a list, a label or a decision changed later does not pass unnoticed.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import math
import os
from pathlib import Path

import numpy as np

from software._provenance import strict_json, text_file_sha256
from software.data_io.aurora_bp import (
    PROTOCOLS,
    MeasurementRecord,
    ParticipantRecord,
    WaveformData,
    primary_candidates,
)
from software.data_io.paper1_guard import (
    DECISION_PROTOCOL,
    REPO_ROOT,
    load_external_json,
    write_canonical_json,
)
from software.feature_extraction.paper1_aurora import (
    ANNOTATION_BEATS,
    ANNOTATION_START_RANGE_S,
    PAPER1_CONFIGS,
    R_MATCH_MAX_ERROR_S,
    RECORDING_EXCLUSIONS,
    SEED_TUNE,
    DatasetPpgPolarityDecision,
    Paper1SignalConfig,
    check_recording,
    decide_dataset_ppg_polarity_p11,
    detect_window_beats,
    extract_aurora_window_features,
    match_r_peaks_one_to_one,
    match_times_one_to_one,
    sample_annotation_start_s,
    seconds_from_start,
    signal_config_payload,
)

VERSION = "paper1-tuning-v2"
SAMPLE_SCHEMA = "paper1-marking-sample-v1"
LABELS_SCHEMA = "paper1-annotator-labels-v2"
REVIEW_SCHEMA = "paper1-r-review-v1"
REFERENCE_SCHEMA = "paper1-reference-r-v1"
TUNING_LOG_SCHEMA = "paper1-tuning-log-v2"
HOLDOUT_TRACE_SCHEMA = "paper1-holdout-check-v1"
SPLITS = ("tuning", "holdout")

# Technical acceptance (SAP section 5): judged on the point estimates.
POLARITY_RATE_MIN = 0.95
R_MEDIAN_ABS_ERR_MAX_MS = 4.0
RISE_CORRECT_RATE_MIN = 0.95
COVERAGE_RATE_MIN = 0.80
# Criteria 2 and 3 also need this many people with this many agreed rises each.
MIN_SUBJECTS = 10
MIN_AGREED_BEATS_PER_SUBJECT = 5
BOOTSTRAP_DRAWS = 10_000

# Two consecutive R closer than the P3 refractory time are looked at again.
REVIEW_R_GAP_S = PAPER1_CONFIGS[0].r_refractory_s
OVERLAP_FRACTION_MIN = 0.50
WINDOW_END_S = PAPER1_CONFIGS[0].window_end_s

REVIEW_DECISIONS = ("r", "not_r", "undecidable")
RISE_CATEGORIES = ("agreed", "disagreed", "undetermined")
# What became of every R of the two label files: paired and accepted as it is;
# reviewed and kept; merged into another R of the same beat; not an R; undecidable.
R_CONCLUSIONS = ("paired", "reviewed_r", "merged", "not_r", "undecidable")

# What became of the PAT of a recording (P8, P9): the words of ``jump_status``, and one
# for a recording without a usable ECG or PPG.
PAT_STATUSES = (
    "ok",
    "pat_jump",
    "between_n_min_and_2k",
    "below_n_min",
    "no_usable_ecg_or_ppg",
)
# ECG direction of a recording and what gave it (P4): the larger wave, or the order of
# two waves about as tall. "none" is a recording without a direction.
ECG_DIRECTIONS = ("up", "down", "up_by_order", "down_by_order", "none")

# Absorbs float rounding in times (s), rates and ms; no threshold depends on it.
_TOL = 1e-9
_CODE_FILES = (
    "scripts/paper1_tuning_tool.py",
    "software/data_io/aurora_bp.py",
    "software/evaluation/paper1_tuning.py",
    "software/feature_extraction/paper1_aurora.py",
    "software/signal_processing/fiducials.py",
    "software/signal_processing/pat_validity.py",
)


class MarkingFileError(ValueError):
    """A sample, label, review or reference file breaks a rule of SAP section 5."""


def _refuse(condition: bool, message: str) -> None:
    if condition:
        raise MarkingFileError(message)


def _number(value: object, label: str) -> float:
    _refuse(
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value),
        f"{label} must be a finite number",
    )
    return float(value)


def _keys(value: object, expected: set[str], label: str) -> Mapping:
    _refuse(
        not isinstance(value, Mapping) or set(value) != expected,
        f"{label} must be an object with exactly the keys {sorted(expected)}",
    )
    return value


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# 1. Sample: which recordings, and where marking starts
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TuningRecording:
    """Signals of one recording of the development group, without any cuff value."""

    protocol: str
    pid: str
    phase: str  # "initial" (baseline) or "return" (scored row)
    measurement: str
    t: np.ndarray
    ekg: np.ndarray
    optical: np.ndarray
    accel_x: np.ndarray
    accel_y: np.ndarray
    accel_z: np.ndarray

    @property
    def recording_key(self) -> str:
        return f"{self.pid}.{self.phase}.{self.measurement}"


def collect_marking_recordings(
    participants: Iterable[ParticipantRecord],
    read_waveform: Callable[[MeasurementRecord], WaveformData],
) -> tuple[tuple[TuningRecording, ...], dict[str, dict[str, object]]]:
    """``(recordings to mark, what the checks of the files found by protocol)``.

    Baseline and return rows come from the file structure alone, in the order of
    SAP section 3.2; no detector runs here. Only P12, a file shorter than the
    window and P10 drop a recording, as in the analysis; a dropped baseline is
    replaced by the next candidate. Somebody seen at one visit only stays. A file
    that cannot be read stops the run: that is no reason to drop a recording.

    The findings are those P10 asks for: the files read, those dropped by reason,
    those kept without enough acceleration, and how long the files with a sound time
    column are.
    """
    kept: list[TuningRecording] = []
    dropped = {
        protocol: dict.fromkeys(RECORDING_EXCLUSIONS, 0) for protocol in PROTOCOLS
    }
    accel_missing = dict.fromkeys(PROTOCOLS, 0)
    read = dict.fromkeys(PROTOCOLS, 0)
    durations: dict[str, list[float]] = {protocol: [] for protocol in PROTOCOLS}

    def keep(record: MeasurementRecord) -> bool:
        wave = read_waveform(record)
        # P10 and P12 are the same in C0 to C5.
        check = check_recording(
            wave.t, wave.accel_x, wave.accel_y, wave.accel_z, PAPER1_CONFIGS[0]
        )
        read[record.protocol] += 1
        if check.timebase.ok:
            durations[record.protocol].append(float(seconds_from_start(wave.t)[-1]))
        if check.exclusion is not None:
            dropped[record.protocol][check.exclusion] += 1
            return False
        accel_missing[record.protocol] += check.posture.accel_missing
        kept.append(
            TuningRecording(
                record.protocol,
                record.pid,
                record.phase,
                record.measurement,
                wave.t,
                wave.ekg,
                wave.optical,
                wave.accel_x,
                wave.accel_y,
                wave.accel_z,
            )
        )
        return True

    for person in participants:
        candidates, returns = primary_candidates(person)
        baseline = next((record for record in candidates if keep(record)), None)
        for record in returns:
            if baseline is None or record.date_time > baseline.date_time:
                keep(record)
    return tuple(kept), {
        protocol: {
            "read": read[protocol],
            "dropped": dropped[protocol],
            "accel_missing": accel_missing[protocol],
            "duration_s": _quantiles(durations[protocol]),
        }
        for protocol in PROTOCOLS
    }


def _quantiles(values: Sequence[float]) -> dict[str, float] | None:
    if not values:
        return None
    found = np.percentile(values, [0, 25, 50, 75, 100])
    return dict(zip(("min", "p25", "median", "p75", "max"), found.round(3).tolist()))


@dataclass(frozen=True)
class SampleEntry:
    """One recording of the locked list and its start time t0."""

    protocol: str
    pid: str
    phase: str
    measurement: str
    t_start_s: float

    @property
    def recording_key(self) -> str:
        return f"{self.pid}.{self.phase}.{self.measurement}"


@dataclass(frozen=True)
class MarkingSample:
    """The list of recordings of one split, as written before anybody marks."""

    split: str
    entries: tuple[SampleEntry, ...]  # by recording key
    file_checks: Mapping[str, Mapping[str, object]]
    sha256: str


def write_sample_file(
    path: str | os.PathLike[str],
    recordings: Sequence[TuningRecording],
    file_checks: Mapping[str, Mapping[str, object]],
    *,
    split: str,
) -> MarkingSample:
    """Draw t0 of every recording and write the list. Refuses to overwrite."""
    write_canonical_json(
        path,
        {
            "schema_version": SAMPLE_SCHEMA,
            "split": split,
            "seed_tune": SEED_TUNE,
            "start_range_s": list(ANNOTATION_START_RANGE_S),
            "file_checks": file_checks,
            "recordings": [
                {
                    "protocol": rec.protocol,
                    "pid": rec.pid,
                    "phase": rec.phase,
                    "measurement": rec.measurement,
                    "t_start_s": sample_annotation_start_s(
                        SEED_TUNE, rec.recording_key
                    ),
                }
                for rec in sorted(recordings, key=lambda rec: rec.recording_key)
            ],
        },
    )
    return load_sample_file(path)


def load_sample_file(path: str | os.PathLike[str]) -> MarkingSample:
    """Read a list back; every t0 must be the one the seed gives."""
    data, sha256 = load_external_json(Path(path), "marking sample")
    _keys(
        data,
        {
            "schema_version",
            "split",
            "seed_tune",
            "start_range_s",
            "file_checks",
            "recordings",
        },
        "Marking sample",
    )
    _refuse(
        data["schema_version"] != SAMPLE_SCHEMA, f"schema must be {SAMPLE_SCHEMA!r}"
    )
    _refuse(data["split"] not in SPLITS, f"split must be one of {list(SPLITS)}")
    _refuse(
        data["seed_tune"] != SEED_TUNE
        or data["start_range_s"] != list(ANNOTATION_START_RANGE_S),
        "The sample was drawn with another seed or range",
    )
    _refuse(not isinstance(data["recordings"], list), "'recordings' must be a list")
    fields = {"protocol", "pid", "phase", "measurement", "t_start_s"}
    entries = tuple(
        SampleEntry(**_keys(item, fields, "Sample recording"))
        for item in data["recordings"]
    )
    keys = [entry.recording_key for entry in entries]
    _refuse(
        keys != sorted(set(keys)), "Recordings must be unique and sorted by their key"
    )
    for entry in entries:
        _refuse(
            entry.protocol not in PROTOCOLS
            or entry.t_start_s
            != sample_annotation_start_s(SEED_TUNE, entry.recording_key),
            f"{entry.recording_key}: unknown protocol, or t0 is not the drawn one",
        )
    return MarkingSample(data["split"], entries, data["file_checks"], sha256)


# ---------------------------------------------------------------------------
# 2. Label files of the two people
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BeatMark:
    """One R marked by one person, and the systolic rise after it (None: "không xác
    định"). Times are seconds from the first sample of the file."""

    r_time_s: float
    rise_s: tuple[float, float] | None = None


@dataclass(frozen=True)
class RecordingMarks:
    """Marks of one person on one recording. ``ppg_flipped`` tells whether the page
    drew the PPG upside down; the marks are times, so it changes no value."""

    beats: tuple[BeatMark, ...]
    ppg_flipped: bool = False


@dataclass(frozen=True)
class LabelFile:
    annotator_id: str
    recordings: Mapping[str, RecordingMarks]
    sha256: str


def _check_marks(marks: RecordingMarks, entry: SampleEntry) -> None:
    label = entry.recording_key
    times = [beat.r_time_s for beat in marks.beats]
    _refuse(len(times) > ANNOTATION_BEATS, f"{label}: more than {ANNOTATION_BEATS} R")
    _refuse(
        any(later <= earlier for earlier, later in zip(times, times[1:])),
        f"{label}: R must be in increasing order, without repeats",
    )
    for beat in marks.beats:
        _refuse(
            not entry.t_start_s <= beat.r_time_s < WINDOW_END_S,
            f"{label}: an R lies outside [t0; {WINDOW_END_S:g}) s",
        )
        if beat.rise_s is not None:
            start, end = beat.rise_s
            _refuse(
                not beat.r_time_s <= start < end <= WINDOW_END_S,
                f"{label}: a rise must start after its R, end after its start and by "
                f"{WINDOW_END_S:g} s",
            )


def write_label_file(
    path: str | os.PathLike[str],
    sample: MarkingSample,
    *,
    annotator_id: str,
    recordings: Mapping[str, RecordingMarks],
) -> LabelFile:
    """What the marking page saves, written from Python (demo and tests)."""
    write_canonical_json(
        path,
        {
            "schema_version": LABELS_SCHEMA,
            "annotator_id": annotator_id,
            "split": sample.split,
            "sample_sha256": sample.sha256,
            "created_utc": _utc_now(),
            "recordings": [
                {
                    "recording_key": key,
                    "ppg_flipped": marks.ppg_flipped,
                    "beats": [
                        {
                            "r_time_s": beat.r_time_s,
                            "rise": "undetermined" if beat.rise_s is None else "marked",
                            "rise_start_s": beat.rise_s and beat.rise_s[0],
                            "rise_end_s": beat.rise_s and beat.rise_s[1],
                        }
                        for beat in marks.beats
                    ],
                }
                for key, marks in recordings.items()
            ],
        },
    )
    return load_label_file(path, sample)


def _load_beat(item: object, label: str) -> BeatMark:
    _keys(item, {"r_time_s", "rise", "rise_start_s", "rise_end_s"}, f"{label}: beat")
    r_time = _number(item["r_time_s"], f"{label}: r_time_s")
    if item["rise"] == "marked":
        return BeatMark(
            r_time,
            (
                _number(item["rise_start_s"], f"{label}: rise_start_s"),
                _number(item["rise_end_s"], f"{label}: rise_end_s"),
            ),
        )
    # A beat nobody looked at must never count as "undetermined" (2026-12-22).
    _refuse(
        item["rise"] != "undetermined"
        or item["rise_start_s"] is not None
        or item["rise_end_s"] is not None,
        f"{label}: a rise is 'marked' with two times, or 'undetermined' with none",
    )
    return BeatMark(r_time)


def load_label_file(path: str | os.PathLike[str], sample: MarkingSample) -> LabelFile:
    """Read the labels of one person: every recording of the sample, nothing else."""
    data, sha256 = load_external_json(Path(path), "label file")
    _keys(
        data,
        {
            "schema_version",
            "annotator_id",
            "split",
            "sample_sha256",
            "created_utc",
            "recordings",
        },
        "Label file",
    )
    _refuse(
        data["schema_version"] != LABELS_SCHEMA, f"schema must be {LABELS_SCHEMA!r}"
    )
    _refuse(
        data["split"] != sample.split or data["sample_sha256"] != sample.sha256,
        "The labels were made from another sample list",
    )
    annotator_id = data["annotator_id"]
    _refuse(
        not isinstance(annotator_id, str) or not annotator_id.strip(),
        "annotator_id must be a non-empty string",
    )
    _refuse(not isinstance(data["recordings"], list), "'recordings' must be a list")
    recordings: dict[str, RecordingMarks] = {}
    for item in data["recordings"]:
        _keys(item, {"recording_key", "ppg_flipped", "beats"}, "Label recording")
        key = item["recording_key"]
        _refuse(key in recordings, f"{key}: recording listed twice")
        _refuse(
            not isinstance(item["ppg_flipped"], bool)
            or not isinstance(item["beats"], list),
            f"{key}: 'ppg_flipped' must be true or false and 'beats' a list",
        )
        recordings[key] = RecordingMarks(
            tuple(_load_beat(beat, key) for beat in item["beats"]), item["ppg_flipped"]
        )
    expected = {entry.recording_key for entry in sample.entries}
    _refuse(
        set(recordings) != expected,
        f"Labels and sample differ: missing {sorted(expected - set(recordings))}, "
        f"unknown {sorted(set(recordings) - expected)}",
    )
    for entry in sample.entries:
        _check_marks(recordings[entry.recording_key], entry)
    return LabelFile(annotator_id, recordings, sha256)


# ---------------------------------------------------------------------------
# 3. Pairing the R of the two people, and the joint review
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PairedR:
    """A pair of marks at its midpoint, or a mark only one person made. ``review``
    tells why both people look at it again: "one_person", "too_close" or None."""

    r_time_s: float
    mark_a: BeatMark | None
    mark_b: BeatMark | None
    review: str | None


def _gap_ns(a_s: float, b_s: float) -> int:
    """Distance of two times in whole ns, free of float rounding at a threshold."""
    return round(abs(a_s - b_s) * 1e9)


def _closer_than_review_gap(a_s: float, b_s: float) -> bool:
    return _gap_ns(a_s, b_s) < round(REVIEW_R_GAP_S * 1e9)


def pair_r_marks(
    marks_a: RecordingMarks, marks_b: RecordingMarks
) -> tuple[PairedR, ...]:
    """Every R of the two people in time order, paired one to one within 15 ms (most
    pairs, then smallest total deviation, then earliest), with what to review."""
    a, b = marks_a.beats, marks_b.beats
    pairs = match_times_one_to_one(
        [beat.r_time_s for beat in a], [beat.r_time_s for beat in b]
    )
    found = [((a[i].r_time_s + b[j].r_time_s) / 2, a[i], b[j]) for i, j in pairs]
    paired_a, paired_b = {i for i, _ in pairs}, {j for _, j in pairs}
    found += [(m.r_time_s, m, None) for i, m in enumerate(a) if i not in paired_a]
    found += [(m.r_time_s, None, m) for j, m in enumerate(b) if j not in paired_b]
    found.sort(key=lambda item: item[0])
    out = []
    for k, (time, mark_a, mark_b) in enumerate(found):
        neighbours = [
            item[0] for item in (*found[max(k - 1, 0) : k], *found[k + 1 : k + 2])
        ]
        if mark_a is None or mark_b is None:
            review = "one_person"
        elif any(_closer_than_review_gap(time, other) for other in neighbours):
            review = "too_close"
        else:
            review = None
        out.append(PairedR(time, mark_a, mark_b, review))
    return tuple(out)


@dataclass(frozen=True)
class ReviewDecision:
    """Joint decision on one R of ``pair_r_marks``. Several R given the same
    ``agreed_time_s`` are marks of one beat and become one reference R."""

    r_time_s: float
    decision: str  # one of REVIEW_DECISIONS
    agreed_time_s: float | None = None  # for "r" only


@dataclass(frozen=True)
class ReviewFile:
    decisions: Mapping[str, tuple[ReviewDecision, ...]]
    labels_sha256: Mapping[str, str]  # by person, the two files reviewed
    sha256: str


def flagged_for_review(
    sample: MarkingSample, labels_a: LabelFile, labels_b: LabelFile
) -> dict[str, tuple[PairedR, ...]]:
    """The R both people have to review, by recording; recordings without any are
    left out."""
    _labels_sha256(labels_a, labels_b)  # refuses one person twice
    flagged = {}
    for entry in sample.entries:
        key = entry.recording_key
        paired = pair_r_marks(labels_a.recordings[key], labels_b.recordings[key])
        again = tuple(item for item in paired if item.review is not None)
        if again:
            flagged[key] = again
    return flagged


def _labels_sha256(labels_a: LabelFile, labels_b: LabelFile) -> dict[str, str]:
    """SHA-256 of the label file of each person; there must be two of them."""
    _refuse(
        labels_a.annotator_id == labels_b.annotator_id
        or labels_a.sha256 == labels_b.sha256,
        "The two label files must come from two people",
    )
    return {labels.annotator_id: labels.sha256 for labels in (labels_a, labels_b)}


def write_review_file(
    path: str | os.PathLike[str],
    sample: MarkingSample,
    labels_a: LabelFile,
    labels_b: LabelFile,
    decisions: Mapping[str, Sequence[ReviewDecision]],
) -> ReviewFile:
    """What the review page saves, written from Python (demo and tests)."""
    write_canonical_json(
        path,
        {
            "schema_version": REVIEW_SCHEMA,
            "split": sample.split,
            "sample_sha256": sample.sha256,
            "labels_sha256": _labels_sha256(labels_a, labels_b),
            "created_utc": _utc_now(),
            "recordings": [
                {"recording_key": key, "decisions": [asdict(item) for item in items]}
                for key, items in decisions.items()
            ],
        },
    )
    return load_review_file(path, sample, labels_a, labels_b)


def load_review_file(
    path: str | os.PathLike[str],
    sample: MarkingSample,
    labels_a: LabelFile,
    labels_b: LabelFile,
) -> ReviewFile:
    """Read the joint review: one decision for each flagged R, and no other."""
    data, sha256 = load_external_json(Path(path), "review file")
    _keys(
        data,
        {
            "schema_version",
            "split",
            "sample_sha256",
            "labels_sha256",
            "created_utc",
            "recordings",
        },
        "Review file",
    )
    _refuse(
        data["schema_version"] != REVIEW_SCHEMA, f"schema must be {REVIEW_SCHEMA!r}"
    )
    _refuse(
        data["split"] != sample.split
        or data["sample_sha256"] != sample.sha256
        or data["labels_sha256"] != _labels_sha256(labels_a, labels_b),
        "The review was made from another sample list or other label files",
    )
    _refuse(not isinstance(data["recordings"], list), "'recordings' must be a list")
    decisions: dict[str, tuple[ReviewDecision, ...]] = {}
    for item in data["recordings"]:
        _keys(item, {"recording_key", "decisions"}, "Review recording")
        key = item["recording_key"]
        _refuse(key in decisions, f"{key}: recording listed twice")
        _refuse(not isinstance(item["decisions"], list), f"{key}: no list of decisions")
        read = []
        for entry in item["decisions"]:
            _keys(entry, {"r_time_s", "decision", "agreed_time_s"}, f"{key}: decision")
            _refuse(
                entry["decision"] not in REVIEW_DECISIONS
                or (entry["decision"] == "r") != (entry["agreed_time_s"] is not None),
                f"{key}: a decision is one of {list(REVIEW_DECISIONS)}, with an agreed "
                "time for 'r' only",
            )
            read.append(
                ReviewDecision(
                    _number(entry["r_time_s"], f"{key}: r_time_s"),
                    entry["decision"],
                    None
                    if entry["agreed_time_s"] is None
                    else _number(entry["agreed_time_s"], f"{key}: agreed_time_s"),
                )
            )
        decisions[key] = tuple(read)
    flagged = flagged_for_review(sample, labels_a, labels_b)
    _refuse(
        {key: [item.r_time_s for item in items] for key, items in decisions.items()}
        != {key: [item.r_time_s for item in items] for key, items in flagged.items()},
        "The review must decide every flagged R, in time order, and nothing else",
    )
    return ReviewFile(decisions, data["labels_sha256"], sha256)


# ---------------------------------------------------------------------------
# 4. Reference R and agreed rises, locked before the detector runs
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ReferenceBeat:
    r_time_s: float
    rise: str  # one of RISE_CATEGORIES
    rise_s: tuple[float, float] | None = None  # for "agreed" only


@dataclass(frozen=True)
class RecordingReference:
    beats: tuple[ReferenceBeat, ...]  # at most ten, from t0
    undecidable_s: tuple[float, ...]  # marks where no R could be settled
    r_counts: Mapping[str, int]  # by R_CONCLUSIONS


@dataclass(frozen=True)
class ReferenceFile:
    split: str
    recordings: Mapping[str, RecordingReference]
    inputs: Mapping[str, object]  # SHA-256 of the sample, label and review files
    sha256: str


def agreed_rise(
    a: tuple[float, float], b: tuple[float, float]
) -> tuple[float, float] | None:
    """The common part of two marked rises when it covers at least half of the
    shorter one, else None."""
    start, end = max(a[0], b[0]), min(a[1], b[1])
    shorter = min(a[1] - a[0], b[1] - b[0])
    if end <= start or end - start < OVERLAP_FRACTION_MIN * shorter - _TOL:
        return None
    return (start, end)


def _reference_beat(r_time_s: float, items: Sequence[PairedR]) -> ReferenceBeat:
    """The rise after one reference R. A person with several marks merged into it
    counts with the mark nearest to the agreed time, the earlier one on a tie."""
    rises = []
    for person in ("mark_a", "mark_b"):
        marks = [mark for item in items if (mark := getattr(item, person)) is not None]
        if not marks:
            return ReferenceBeat(r_time_s, "disagreed")
        nearest = min(
            marks,
            key=lambda mark: (_gap_ns(mark.r_time_s, r_time_s), mark.r_time_s),
        )
        rises.append(nearest.rise_s)
    if rises == [None, None]:
        return ReferenceBeat(r_time_s, "undetermined")
    common = None if None in rises else agreed_rise(*rises)
    if common is None:
        return ReferenceBeat(r_time_s, "disagreed")
    return ReferenceBeat(r_time_s, "agreed", common)


def build_recording_reference(
    entry: SampleEntry,
    marks_a: RecordingMarks,
    marks_b: RecordingMarks,
    decisions: Sequence[ReviewDecision],
) -> RecordingReference:
    """Reference R of one recording, from the pairs and the joint review."""
    label = entry.recording_key
    paired = pair_r_marks(marks_a, marks_b)
    decided = {item.r_time_s: item for item in decisions}
    counts = dict.fromkeys(R_CONCLUSIONS, 0)
    undecidable: list[float] = []
    beats = {item.r_time_s: [item] for item in paired if item.review is None}
    accepted = frozenset(beats)
    counts["paired"] = len(accepted)
    for item in paired:
        if item.review is None:
            continue
        verdict = decided[item.r_time_s]
        marks = [mark for mark in (item.mark_a, item.mark_b) if mark is not None]
        if verdict.decision == "r":
            time = verdict.agreed_time_s
            _refuse(
                not entry.t_start_s <= time < WINDOW_END_S
                or time in accepted
                or not _closer_than_review_gap(time, item.r_time_s),
                f"{label}: agreed time {time} lies outside the marked segment, on an R "
                f"that was not under review, or {REVIEW_R_GAP_S:g} s or more from the "
                f"mark at {item.r_time_s} s, which is another beat",
            )
            # The review page hides the rises, so this shows only here.
            _refuse(
                any(mark.rise_s and mark.rise_s[0] < time for mark in marks),
                f"{label}: agreed time {time} comes after the start of the rise marked "
                f"for the R at {item.r_time_s} s",
            )
            counts["merged" if time in beats else "reviewed_r"] += 1
            beats.setdefault(time, []).append(item)
        else:
            counts[verdict.decision] += 1
            if verdict.decision == "undecidable":
                undecidable += [mark.r_time_s for mark in marks]
    times = sorted(beats)
    for earlier, later in zip(times, times[1:]):
        # Two real beats this close are possible, but only if both were looked at.
        _refuse(
            _closer_than_review_gap(earlier, later)
            and bool({earlier, later} & accepted),
            f"{label}: the agreed time next to {earlier} s puts an R that was not "
            f"under review within {REVIEW_R_GAP_S:g} s of another",
        )
        # One beat, one reference R: marks of one beat take one agreed time.
        _refuse(
            _gap_ns(earlier, later) <= round(R_MATCH_MAX_ERROR_S * 1e9),
            f"{label}: two agreed R at {earlier} and {later} s are the same beat; "
            "merge them into one agreed time",
        )
    return RecordingReference(
        beats=tuple(_reference_beat(t, beats[t]) for t in times[:ANNOTATION_BEATS]),
        undecidable_s=tuple(sorted(undecidable)),
        r_counts=counts,
    )


def _references(
    sample: MarkingSample, labels_a: LabelFile, labels_b: LabelFile, review: ReviewFile
) -> tuple[dict[str, RecordingReference], dict[str, object]]:
    """``(reference of every recording, content of the file but its date)``."""
    labels_sha256 = _labels_sha256(labels_a, labels_b)
    _refuse(
        review.labels_sha256 != labels_sha256,
        "The review was made from other label files",
    )
    references = {
        entry.recording_key: build_recording_reference(
            entry,
            labels_a.recordings[entry.recording_key],
            labels_b.recordings[entry.recording_key],
            review.decisions.get(entry.recording_key, ()),
        )
        for entry in sample.entries
    }
    return references, {
        "schema_version": REFERENCE_SCHEMA,
        "split": sample.split,
        "inputs": {
            "sample_sha256": sample.sha256,
            "labels_sha256": labels_sha256,
            "review_sha256": review.sha256,
        },
        "recordings": {key: asdict(item) for key, item in references.items()},
    }


def write_reference_file(
    path: str | os.PathLike[str],
    sample: MarkingSample,
    labels_a: LabelFile,
    labels_b: LabelFile,
    review: ReviewFile,
) -> ReferenceFile:
    """Lock the reference R and the agreed rises of one split. Refuses to
    overwrite."""
    _, content = _references(sample, labels_a, labels_b, review)
    write_canonical_json(path, {**content, "created_utc": _utc_now()})
    return load_reference_file(path, sample, labels_a, labels_b, review)


def load_reference_file(
    path: str | os.PathLike[str],
    sample: MarkingSample,
    labels_a: LabelFile,
    labels_b: LabelFile,
    review: ReviewFile,
    *,
    expected_sha256: str | None = None,
) -> ReferenceFile:
    """Read a locked reference. It must hold what the files it was made from give, so
    an edited one is refused whatever hash is typed; ``expected_sha256`` is the value
    noted when it was written."""
    data, sha256 = load_external_json(Path(path), "reference file")
    _refuse(
        expected_sha256 is not None and sha256 != expected_sha256,
        "The reference file is not the locked one (SHA-256 differs)",
    )
    recordings, content = _references(sample, labels_a, labels_b, review)
    _refuse(
        set(data) != {*content, "created_utc"}
        or any(data[key] != strict_json(content[key]) for key in content),
        "The reference file is not what its sample, label and review files give",
    )
    return ReferenceFile(sample.split, recordings, content["inputs"], sha256)


# ---------------------------------------------------------------------------
# 5. Technical acceptance of one configuration
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RecordingScore:
    """Counts of one recording under one configuration."""

    protocol: str
    pid: str
    phase: str
    reference_r: int
    correct_polarity: bool
    ecg_direction: str  # one of ECG_DIRECTIONS
    median_abs_error_ms: float | None
    rises: Mapping[str, int]  # by RISE_CATEGORIES
    ok: Mapping[str, int]  # of those, beats the detector gives "ok"
    ok_inside: int  # "ok" on an agreed rise, with point A inside it
    extra_auto_r: int
    enough_beats: bool  # P9 for PAT and for each of the four PPG features
    pat_status: str  # one of PAT_STATUSES
    beats_changed_by_wider_range: int  # P6: other status with [100; 450] ms


def score_recording(
    recording: TuningRecording,
    reference: RecordingReference,
    config: Paper1SignalConfig,
    *,
    fixed_ppg_polarity: int | None,
) -> RecordingScore:
    """Detector against reference on one recording (SAP section 5, criteria 1-3)."""
    signals = (
        recording.t,
        recording.ekg,
        recording.optical,
        recording.accel_x,
        recording.accel_y,
        recording.accel_z,
    )
    found = detect_window_beats(*signals, config, fixed_ppg_polarity=fixed_ppg_polarity)
    _refuse(
        found.window_status in RECORDING_EXCLUSIONS,
        f"{recording.recording_key}: P10 or P12 drops this recording "
        f"({found.window_status}), so it cannot be in the marking sample",
    )
    ecg = found.ecg_polarity
    auto = ecg.r_times if ecg is not None and ecg.status == "ok" else np.empty(0)
    times = [beat.r_time_s for beat in reference.beats]
    match = match_r_peaks_one_to_one(times, auto)
    auto_of = {i: j for i, j, _ in match.matched_pairs}

    rises: Counter[str] = Counter()
    ok: Counter[str] = Counter()
    ok_inside = 0
    for i, beat in enumerate(reference.beats):
        rises[beat.rise] += 1
        j = auto_of.get(i)
        # No matched R, or no usable ECG or PPG sign: no status, so not "ok".
        if j is None or not found.foot_status or found.foot_status[j] != "ok":
            continue
        ok[beat.rise] += 1
        if beat.rise == "agreed":
            start, end = beat.rise_s
            ok_inside += start - _TOL <= found.steepest_per_r[j] <= end + _TOL

    matched = set(auto_of.values())
    extra = sum(
        1
        for j, time in enumerate(auto)
        if j not in matched
        and times
        and times[0] <= time <= times[-1]
        and not any(
            abs(time - other) <= R_MATCH_MAX_ERROR_S + _TOL
            for other in reference.undecidable_s
        )
    )
    window = extract_aurora_window_features(
        *signals, config, fixed_ppg_polarity=fixed_ppg_polarity
    )
    return RecordingScore(
        protocol=recording.protocol,
        pid=recording.pid,
        phase=recording.phase,
        reference_r=match.m_manual,
        correct_polarity=match.correct_polarity,
        ecg_direction=(
            "none"
            if ecg is None or ecg.status != "ok"
            else ("up" if ecg.polarity > 0 else "down")
            + ("_by_order" if ecg.by_wave_order else "")
        ),
        median_abs_error_ms=match.median_abs_error_ms,
        rises=rises,
        ok=ok,
        ok_inside=ok_inside,
        extra_auto_r=extra,
        enough_beats=(
            window.pat is not None
            and window.pat.n_valid_after_mad >= config.n_min
            and window.ppg is not None
            and window.ppg.has_core_four
        ),
        pat_status=(
            "no_usable_ecg_or_ppg" if window.pat is None else window.pat.jump_status
        ),
        beats_changed_by_wider_range=(
            0 if window.pat is None else window.pat.n_sensitivity_status_changed
        ),
    )


@dataclass(frozen=True)
class MetricSummary:
    """One metric with its bootstrap 95 % interval (people resampled; reported
    only). Recordings and people without a value are left out and counted."""

    value: float | None
    ci_low: float | None
    ci_high: float | None
    recordings: int
    subjects: int
    recordings_without_value: int
    subjects_without_value: int


def _summarize(
    by_person: Mapping[str, Sequence[float | None]],
    *,
    n_boot: int,
    median_over_recordings: bool = False,
) -> MetricSummary:
    """Mean over the recordings of a person, then over people; or, for the R error,
    the median over recordings, each counting once. ``by_person`` holds one value per
    recording, None when it has none."""
    found = {
        pid: [value for value in values if value is not None]
        for pid, values in sorted(by_person.items())
    }
    people = [values for values in found.values() if values]
    used = sum(map(len, people))
    counts = {
        "recordings": used,
        "subjects": len(people),
        "recordings_without_value": sum(map(len, by_person.values())) - used,
        "subjects_without_value": len(by_person) - len(people),
    }
    if not people:
        return MetricSummary(None, None, None, **counts)

    # Same people, same draws: one fresh generator for each metric.
    rng = np.random.Generator(np.random.PCG64(SEED_TUNE))
    draws = rng.integers(0, len(people), size=(n_boot, len(people)))
    if median_over_recordings:
        values = np.full((len(people), max(map(len, people))), np.nan)
        for row, person in zip(values, people):
            row[: len(person)] = person
        point = float(np.nanmedian(values))
        boot = np.nanmedian(values[draws].reshape(n_boot, -1), axis=1)
    else:
        means = np.array([float(np.mean(person)) for person in people])
        point = float(means.mean())
        boot = means[draws].mean(axis=1)
    low, high = np.percentile(boot, [2.5, 97.5])
    return MetricSummary(point, float(low), float(high), **counts)


@dataclass(frozen=True)
class SplitEvaluation:
    """Technical acceptance of one configuration on one split of one protocol."""

    config_id: str
    split: str
    protocol: str
    passed: bool
    criteria: Mapping[str, bool]
    metrics: Mapping[str, MetricSummary]
    counts: Mapping[str, object]


def _share(part: int, whole: int) -> float | None:
    return part / whole if whole else None


def evaluate_config(
    recordings: Sequence[TuningRecording],
    reference: ReferenceFile,
    config: Paper1SignalConfig,
    *,
    protocol: str,
    fixed_ppg_polarity: int | None,
    n_boot: int = BOOTSTRAP_DRAWS,
) -> SplitEvaluation:
    """Criteria 1 to 3 and the reported quantities on the recordings of one
    protocol. A criterion without a value is not met."""
    chosen = [rec for rec in recordings if rec.protocol == protocol]
    scores = [
        score_recording(
            rec,
            reference.recordings[rec.recording_key],
            config,
            fixed_ppg_polarity=fixed_ppg_polarity,
        )
        for rec in sorted(chosen, key=lambda rec: rec.recording_key)
    ]

    def by_person(
        value_of: Callable[[RecordingScore], float | None],
    ) -> dict[str, list[float | None]]:
        values: dict[str, list[float | None]] = {}
        for score in scores:
            values.setdefault(score.pid, []).append(value_of(score))
        return values

    rates: dict[str, Callable[[RecordingScore], float | None]] = {
        "polarity_rate": lambda s: float(s.correct_polarity),
        "rise_correct_rate": lambda s: _share(s.ok_inside, s.ok["agreed"]),
        "coverage_rate": lambda s: _share(s.ok["agreed"], s.rises["agreed"]),
        "agreed_beat_rate": lambda s: _share(s.rises["agreed"], s.reference_r),
        "ok_rate_disagreed": lambda s: _share(s.ok["disagreed"], s.rises["disagreed"]),
        "ok_rate_undetermined": lambda s: _share(
            s.ok["undetermined"], s.rises["undetermined"]
        ),
        # Every "ok" where the two people did not agree on a rise counts as wrong.
        "rise_correct_rate_worst_case": lambda s: _share(s.ok_inside, s.ok.total()),
    }
    metrics = {
        name: _summarize(by_person(value_of), n_boot=n_boot)
        for name, value_of in rates.items()
    }
    metrics["r_median_abs_error_ms"] = _summarize(
        by_person(lambda s: s.median_abs_error_ms),
        n_boot=n_boot,
        median_over_recordings=True,
    )

    # Shares of people: one value each, a visit counting through any recording of it.
    visits: dict[str, set[str]] = {}
    enough_beats: dict[str, set[str]] = {}
    correct_polarity: dict[str, set[str]] = {}
    for score in scores:
        for phases, holds in (
            (visits, True),
            (enough_beats, score.enough_beats),
            (correct_polarity, score.correct_polarity),
        ):
            phases.setdefault(score.pid, set()).update({score.phase} if holds else ())
    both = {"initial", "return"}
    metrics["both_visits_enough_beats_rate"] = _summarize(
        {pid: [float(phases >= both)] for pid, phases in enough_beats.items()},
        n_boot=n_boot,
    )
    metrics["both_visits_correct_polarity_rate"] = _summarize(
        {
            pid: [float(phases >= both) if visits[pid] >= both else None]
            for pid, phases in correct_polarity.items()
        },
        n_boot=n_boot,
    )
    with_agreed = sum(
        sum(values) >= MIN_AGREED_BEATS_PER_SUBJECT
        for values in by_person(lambda s: s.rises["agreed"]).values()
    )

    def reaches(name: str, minimum: float) -> bool:
        value = metrics[name].value
        return value is not None and value >= minimum - _TOL

    error = metrics["r_median_abs_error_ms"].value
    enough = with_agreed >= MIN_SUBJECTS
    criteria = {
        "1_polarity_rate": reaches("polarity_rate", POLARITY_RATE_MIN),
        "1_r_error": error is not None and error <= R_MEDIAN_ABS_ERR_MAX_MS + _TOL,
        "2_rise_correct_rate": enough
        and reaches("rise_correct_rate", RISE_CORRECT_RATE_MIN),
        "3_coverage_rate": enough and reaches("coverage_rate", COVERAGE_RATE_MIN),
    }
    conclusions: Counter[str] = Counter()
    for rec in chosen:
        conclusions.update(reference.recordings[rec.recording_key].r_counts)
    by_reference_r = Counter(score.reference_r for score in scores)
    by_pat_status = Counter(score.pat_status for score in scores)
    return SplitEvaluation(
        config_id=config.config_id,
        split=reference.split,
        protocol=protocol,
        passed=all(criteria.values()),
        criteria=criteria,
        metrics=metrics,
        counts={
            "recordings": len(scores),
            "subjects": len(visits),
            "subjects_with_both_visits": sum(v >= both for v in visits.values()),
            "subjects_with_enough_agreed_rises": with_agreed,
            "recordings_by_number_of_reference_r": {
                str(m): by_reference_r[m] for m in sorted(by_reference_r)
            },
            "rises": {
                name: sum(score.rises[name] for score in scores)
                for name in RISE_CATEGORIES
            },
            "r_by_conclusion": {name: conclusions[name] for name in R_CONCLUSIONS},
            "extra_automatic_r": sum(score.extra_auto_r for score in scores),
            "recordings_by_ecg_direction": {
                name: {
                    "recordings": sum(s.ecg_direction == name for s in scores),
                    "correct": sum(
                        s.ecg_direction == name and s.correct_polarity for s in scores
                    ),
                }
                for name in ECG_DIRECTIONS
            },
            "recordings_by_pat_status": {
                name: by_pat_status[name] for name in PAT_STATUSES
            },
            "beats_changed_by_wider_pat_range": sum(
                score.beats_changed_by_wider_range for score in scores
            ),
        },
    )


# ---------------------------------------------------------------------------
# 6. Choice of the configuration, one check on the holdout part
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SplitData:
    """One part of the development group, ready to score."""

    sample: MarkingSample
    recordings: tuple[TuningRecording, ...]
    reference: ReferenceFile


@dataclass(frozen=True)
class SelectionResult:
    config_id: str  # what runs from now on, also when the acceptance failed
    technical_acceptance: str
    fixed_ppg_polarity: int | None
    ppg_polarity_decision: DatasetPpgPolarityDecision
    tuning_trials: tuple[SplitEvaluation, ...]
    holdout_check: SplitEvaluation | None
    reported_only: tuple[SplitEvaluation, ...]  # the protocol that decides nothing
    signal_config_sha256: str
    log_sha256: str


def _check_split(data: SplitData, split: str) -> None:
    keys = [rec.recording_key for rec in data.recordings]
    listed = [entry.recording_key for entry in data.sample.entries]
    _refuse(
        data.sample.split != split or data.reference.split != split,
        f"This is not the {split} part",
    )
    _refuse(
        data.reference.inputs["sample_sha256"] != data.sample.sha256,
        f"{split}: the reference was made from another sample list",
    )
    _refuse(
        sorted(keys) != listed,
        f"{split}: recordings and sample list differ: "
        f"{sorted(set(keys) ^ set(listed)) or 'a recording is given twice'}",
    )


def _signals_sha256(recordings: Sequence[TuningRecording]) -> str:
    """One hash over every value that is scored, by recording key."""
    digest = hashlib.sha256()
    for rec in sorted(recordings, key=lambda rec: rec.recording_key):
        digest.update(f"{rec.recording_key}\t{len(rec.t)}\n".encode())
        for values in (
            *(rec.t, rec.ekg, rec.optical),
            *(rec.accel_x, rec.accel_y, rec.accel_z),
        ):
            digest.update(np.asarray(values, dtype="<f8").tobytes())
    return digest.hexdigest()


def _leave_holdout_trace(path: Path, claim: Mapping[str, object]) -> None:
    """Before the holdout part is scored, write what is being checked. The same check
    may run again, as after a crash: it gives the same result. Another configuration
    or PPG sign, other signals, marks or code may not."""
    if path.exists():
        earlier, _ = load_external_json(path, "trace of the holdout check")
        _refuse(
            earlier.get("claim") != claim,
            f"The holdout part is checked once, and {path.name} tells it was: with "
            "another configuration, other files or other code",
        )
        return
    write_canonical_json(
        path,
        {
            "schema_version": HOLDOUT_TRACE_SCHEMA,
            "created_utc": _utc_now(),
            "claim": claim,
        },
    )


def _polarity_cases(
    decision: DatasetPpgPolarityDecision, recordings: Sequence[TuningRecording]
) -> dict[str, dict[str, int]]:
    """Recordings and people by sign of the rule that uses the R (P11)."""
    cases = {}
    for name, sign in (("positive", 1), ("negative", -1), ("unclear", 0)):
        people = [r.pid for r, s in zip(recordings, decision.signs) if s == sign]
        cases[name] = {"recordings": len(people), "subjects": len(set(people))}
    return cases


def run_tuning_selection(
    tuning: SplitData,
    holdout: SplitData,
    *,
    signal_config_path: str | os.PathLike[str],
    log_path: str | os.PathLike[str],
    holdout_trace_path: str | os.PathLike[str],
    n_boot: int = BOOTSTRAP_DRAWS,
) -> SelectionResult:
    """Steps 3 to 5 of the tuning procedure of Aurora-BP (SAP section 5).

    The PPG sign is decided once with C0, on the tuning recordings of both
    protocols. The configuration is chosen and checked on the oscillometric sample
    only; the auscultatory one is reported with the configuration that results. The
    first configuration of C0 to C5 that meets every criterion is checked once on
    the holdout part; a failure there tries no other one. When none passes, C0 is
    reported. Both output files must be new. ``holdout_trace_path`` is one place for
    the dataset, not one for each run: what stands there makes a second, different
    check fail.
    """
    for path in (signal_config_path, log_path):
        if Path(path).exists():
            raise FileExistsError(f"Refusing to overwrite existing file: {path}")
    _check_split(tuning, "tuning")
    _check_split(holdout, "holdout")
    shared = {r.pid for r in tuning.recordings} & {r.pid for r in holdout.recordings}
    _refuse(bool(shared), f"People in both parts: {sorted(shared)}")

    code_sha256 = {path: text_file_sha256(REPO_ROOT / path) for path in _CODE_FILES}
    inputs = {
        data.sample.split: {
            **data.reference.inputs,
            "reference_sha256": data.reference.sha256,
            "signals_sha256": _signals_sha256(data.recordings),
            "file_checks": data.sample.file_checks,
        }
        for data in (tuning, holdout)
    }
    in_order = sorted(tuning.recordings, key=lambda rec: rec.recording_key)
    decision = decide_dataset_ppg_polarity_p11(
        [(rec.t, rec.ekg, rec.optical) for rec in in_order]
    )

    def evaluate(
        data: SplitData, config: Paper1SignalConfig, protocol: str
    ) -> SplitEvaluation:
        return evaluate_config(
            data.recordings,
            data.reference,
            config,
            protocol=protocol,
            fixed_ppg_polarity=decision.locked_polarity,
            n_boot=n_boot,
        )

    deciding = DECISION_PROTOCOL["aurora_bp"]
    trials: list[SplitEvaluation] = []
    config = PAPER1_CONFIGS[0]
    acceptance = "no_tuning_candidate_passed"
    holdout_check: SplitEvaluation | None = None
    for candidate in PAPER1_CONFIGS:
        trials.append(evaluate(tuning, candidate, deciding))
        if trials[-1].passed:
            config = candidate
            _leave_holdout_trace(
                Path(holdout_trace_path),
                {
                    "config_id": candidate.config_id,
                    "ppg_polarity": decision.locked_polarity,
                    "inputs": inputs,
                    "code_sha256": code_sha256,
                },
            )
            holdout_check = evaluate(holdout, candidate, deciding)
            acceptance = "passed" if holdout_check.passed else "holdout_check_failed"
            break
    reported_only = tuple(
        evaluate(data, config, protocol)
        for protocol in PROTOCOLS
        if protocol != deciding
        for data in (tuning, holdout)
        if any(rec.protocol == protocol for rec in data.recordings)
    )

    config_sha256 = write_canonical_json(
        signal_config_path,
        signal_config_payload(
            config,
            dataset="aurora_bp",
            fixed_ppg_polarity=decision.locked_polarity,
            technical_acceptance=acceptance,
        ),
    )
    log_sha256 = write_canonical_json(
        log_path,
        {
            "schema_version": TUNING_LOG_SCHEMA,
            "version": VERSION,
            "created_utc": _utc_now(),
            "code_sha256": code_sha256,
            "seed_tune": SEED_TUNE,
            "bootstrap_draws": n_boot,
            "inputs": inputs,
            "ppg_polarity_decision": {
                "locked_polarity": decision.locked_polarity,
                "cases": _polarity_cases(decision, in_order),
                "recordings_where_ppg_alone_disagrees": (
                    decision.n_disagree_r_vs_ppg_only
                ),
            },
            "tuning_trials": [asdict(trial) for trial in trials],
            "holdout_check": None if holdout_check is None else asdict(holdout_check),
            "reported_only": [asdict(item) for item in reported_only],
            "config_id": config.config_id,
            "technical_acceptance": acceptance,
            "signal_config_sha256": config_sha256,
        },
    )
    return SelectionResult(
        config_id=config.config_id,
        technical_acceptance=acceptance,
        fixed_ppg_polarity=decision.locked_polarity,
        ppg_polarity_decision=decision,
        tuning_trials=tuple(trials),
        holdout_check=holdout_check,
        reported_only=reported_only,
        signal_config_sha256=config_sha256,
        log_sha256=log_sha256,
    )


# ---------------------------------------------------------------------------
# 7. Synthetic recordings (demo and tests only)
# ---------------------------------------------------------------------------


def make_synthetic_tuning_recording(
    *,
    pid: str,
    phase: str,
    protocol: str = "oscillometric",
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
    """A synthetic ECG and PPG with its R times and systolic rises."""
    n = int(round(duration_s * fs_hz))
    t = np.arange(n, dtype=np.float64) / fs_hz
    rr_s = 60.0 / hr_bpm
    r_peaks = np.arange(0.8, duration_s - 0.8, rr_s, dtype=np.float64)
    ecg = np.zeros(n, dtype=np.float64)
    ppg = np.zeros(n, dtype=np.float64)
    rises: list[tuple[float, float]] = []

    def add_bump(signal: np.ndarray, height: float, center: float, sd_s: float) -> None:
        near = slice(*np.searchsorted(t, [center - 8 * sd_s, center + 8 * sd_s]))
        signal[near] += height * np.exp(-0.5 * ((t[near] - center) / sd_s) ** 2)

    for r_t in r_peaks:
        add_bump(ecg, ecg_polarity * 1.2, r_t, 0.010)
        add_bump(ecg, ecg_polarity * -0.25, r_t + 0.025, 0.012)
        # Cosine rise, then a slower fall.
        foot_t = r_t + pat_s
        peak_t = foot_t + rise_duration_s
        end_t = min(duration_s, peak_t + 0.45 * rr_s)
        rises.append((float(foot_t), float(peak_t)))
        add_bump(ppg, ppg_polarity * pre_bump_fraction, foot_t - 0.070, 0.015)
        foot, peak, end = np.searchsorted(t, [foot_t, peak_t, end_t])
        up = (t[foot:peak] - foot_t) / rise_duration_s
        down = (t[peak:end] - peak_t) / (end_t - peak_t)
        ppg[foot:peak] += ppg_polarity * 0.5 * (1.0 - np.cos(np.pi * up))
        ppg[peak:end] += ppg_polarity * 0.5 * (1.0 + np.cos(np.pi * down))

    recording = TuningRecording(
        protocol=protocol,
        pid=pid,
        phase=phase,
        measurement=measurement,
        t=t,
        ekg=ecg,
        optical=ppg,
        accel_x=np.zeros(n, dtype=np.float64),
        accel_y=np.zeros(n, dtype=np.float64),
        accel_z=np.ones(n, dtype=np.float64),
    )
    return recording, r_peaks, rises
