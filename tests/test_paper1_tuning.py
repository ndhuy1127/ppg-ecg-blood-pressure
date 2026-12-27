"""Blinded tuning procedure of paper 1 (SAP paper 1 section 5), on synthetic recordings
only."""

from __future__ import annotations

from collections import Counter
from dataclasses import replace
from datetime import datetime, timedelta
import hashlib
import json

import numpy as np
import pytest

from software.data_io.aurora_bp import (
    MeasurementRecord,
    ParticipantRecord,
    VisitRecord,
    WaveformData,
)
from software.data_io.paper1_guard import sha256_bytes_file
from software.evaluation import paper1_tuning as tuning
from software.evaluation.paper1_tuning import (
    BeatMark,
    MarkingFileError,
    RecordingMarks,
    RecordingReference,
    RecordingScore,
    ReferenceBeat,
    ReferenceFile,
    ReviewDecision,
    SampleEntry,
    SplitData,
    build_recording_reference,
    evaluate_config,
    load_label_file,
    load_reference_file,
    load_sample_file,
    make_synthetic_tuning_recording,
    pair_r_marks,
    run_tuning_selection,
    score_recording,
    write_label_file,
    write_reference_file,
    write_review_file,
    write_sample_file,
)
from software.feature_extraction.paper1_aurora import (
    PAPER1_CONFIGS,
    parse_signal_config,
    sample_annotation_start_s,
)

C0 = PAPER1_CONFIGS[0]
LAP = "Sitting arm lap"
VISITS = ("initial", "return")
# A bump before the foot that C0 to C2 call ambiguous and C3 ignores (P5).
BUMP = {"pat_s": 0.240, "pre_bump_fraction": 0.28}


def _edit_json(path, change):
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


# ---------------------------------------------------------------------------
# 1. Sample
# ---------------------------------------------------------------------------


def _person(protocol, pid, rows):
    """``rows``: (visit, measurement, minutes after 9:00, waveform file or None)."""
    visits: dict[str, list[MeasurementRecord]] = {}
    for index, (phase, measurement, minutes, member) in enumerate(rows):
        when = datetime(2020, 1, 1, 9) + timedelta(minutes=minutes)
        visits.setdefault(phase, []).append(
            MeasurementRecord(
                pid=pid,
                protocol=protocol,
                phase=phase,
                measurement=measurement,
                date_time=when,
                date_time_raw=when.isoformat(),
                optical_quality=None,
                waveforms_generated=member is not None,
                waveform_file_path=member or "",
                row_index=index,
                is_dev=True,
            )
        )
    return ParticipantRecord(
        pid,
        protocol,
        True,
        {phase: VisitRecord(pid, phase, tuple(rows)) for phase, rows in visits.items()},
    )


def _waveform(record):
    """The waveform that the file path of the record names."""
    kind = record.waveform_file_path
    if kind == "unreadable":
        raise OSError("cannot read")
    t = np.arange(0.0, 100.0 if kind == "short" else 115.0, 0.002)
    if kind == "bad_t":
        t[30_000:] += 0.5
    zeros = np.zeros_like(t)
    turned = np.where(t > 80.0, 1.0, 0.0) if kind == "turned" else zeros
    if kind == "no_accel":
        turned = np.full_like(t, np.nan)
    names = (record.pid, record.protocol, record.phase, record.measurement, kind)
    signals = (t, zeros, zeros, turned, zeros, 1.0 - turned)
    return WaveformData(*names, *signals, len(t), 500.0)


def test_sample_comes_from_the_file_structure_and_drops_only_p10_and_p12():
    later = 9000
    people = [
        _person(
            "oscillometric",
            "o_1",
            [("initial", LAP, 0, "ok"), ("return", LAP, later, "ok")],
        ),
        # Seen once, and without acceleration: stays in the sample.
        _person("oscillometric", "o_2", [("return", LAP, 0, "no_accel")]),
        # A dropped return row leaves the baseline in.
        _person(
            "oscillometric",
            "o_3",
            [("initial", LAP, 0, "ok"), ("return", LAP, later, "bad_t")],
        ),
        _person(
            "auscultatory",
            "a_1",
            [
                # Not after the last supine measurement: not a candidate at all.
                ("initial", "Seated calibration 1", 5, "ok"),
                ("initial", "Supine start 1", 10, "ok"),
                ("initial", "Seated calibration 2", 20, "short"),
                ("initial", "Seated calibration 3", 30, "turned"),
                ("initial", "Static seated challenge 1", 40, "ok"),
                ("initial", "Static seated challenge 2", 50, "ok"),
                ("return", "Temporal seated challenge 2", later, "ok"),
                ("return", "Temporal seated challenge 1", later + 10, "ok"),
                ("return", "Temporal seated challenge 3", later + 20, None),
            ],
        ),
    ]
    recordings, found = tuning.collect_marking_recordings(people, _waveform)
    assert [rec.recording_key for rec in recordings] == [
        f"o_1.initial.{LAP}",
        f"o_1.return.{LAP}",
        f"o_2.return.{LAP}",
        f"o_3.initial.{LAP}",
        "a_1.initial.Static seated challenge 1",
        "a_1.return.Temporal seated challenge 2",
        "a_1.return.Temporal seated challenge 1",
    ]
    whole = 114.998  # s, last sample of a file of 115 s
    assert found == {
        "oscillometric": {
            "read": 5,
            "dropped": {"bad_timebase": 1, "short_file": 0, "posture_changed": 0},
            "accel_missing": 1,
            "duration_s": dict.fromkeys(("min", "p25", "median", "p75", "max"), whole),
        },
        "auscultatory": {
            "read": 5,
            "dropped": {"bad_timebase": 0, "short_file": 1, "posture_changed": 1},
            "accel_missing": 0,
            "duration_s": {
                "min": 99.998,
                **dict.fromkeys(("p25", "median", "p75", "max"), whole),
            },
        },
    }
    nobody = tuning.collect_marking_recordings([], _waveform)[1]["auscultatory"]
    assert nobody["read"] == 0 and nobody["duration_s"] is None


def test_an_unreadable_file_is_no_reason_to_drop_a_recording():
    person = _person("oscillometric", "o_1", [("initial", LAP, 0, "unreadable")])
    with pytest.raises(OSError):
        tuning.collect_marking_recordings([person], _waveform)


def _blank(pid, phase="initial"):
    return tuning.TuningRecording("oscillometric", pid, phase, LAP, *[np.empty(0)] * 6)


def test_start_times_follow_the_written_rule_and_not_the_other_recordings(tmp_path):
    recordings = [_blank("o_2"), _blank("o_1", "return"), _blank("o_1")]
    sample = write_sample_file(tmp_path / "s.json", recordings, {}, split="tuning")
    assert [entry.recording_key for entry in sample.entries] == sorted(
        rec.recording_key for rec in recordings
    )
    for entry in sample.entries:
        text = f"20261213:{entry.pid}.{entry.phase}.{entry.measurement}"
        seed = int.from_bytes(hashlib.sha256(text.encode()).digest()[:8], "little")
        rng = np.random.Generator(np.random.PCG64(seed))
        assert entry.t_start_s == rng.uniform(50, 95)
    alone = write_sample_file(
        tmp_path / "one.json", [_blank("o_2")], {}, split="tuning"
    )
    assert alone.entries[0] in sample.entries

    with pytest.raises(FileExistsError):
        write_sample_file(tmp_path / "s.json", recordings, {}, split="tuning")
    _edit_json(
        tmp_path / "s.json", lambda data: data["recordings"][0].update(t_start_s=60.0)
    )
    with pytest.raises(MarkingFileError, match="t0"):
        load_sample_file(tmp_path / "s.json")


# ---------------------------------------------------------------------------
# 2. Label files
# ---------------------------------------------------------------------------


@pytest.fixture
def sample(tmp_path):
    return write_sample_file(
        tmp_path / "sample.json", [_blank("o_1")], {}, split="tuning"
    )


def _marks(*beats):
    return RecordingMarks(tuple(beats))


def _regular(sample):
    """Ten marks at a constant rate from t0 of the only recording."""
    t0 = sample.entries[0].t_start_s
    times = [round(t0 + 0.1 + 0.8 * k, 4) for k in range(10)]
    return [BeatMark(t, (t + 0.20, t + 0.32)) for t in times]


def _write_labels(path, sample, beats, annotator_id="annotator_a"):
    key = sample.entries[0].recording_key
    return write_label_file(
        path, sample, annotator_id=annotator_id, recordings={key: _marks(*beats)}
    )


def test_labels_round_trip(tmp_path, sample):
    beats = _regular(sample)
    beats[4] = BeatMark(beats[4].r_time_s)  # "không xác định"
    labels = _write_labels(tmp_path / "a.json", sample, beats)
    assert labels.recordings == {sample.entries[0].recording_key: _marks(*beats)}
    assert labels.sha256 == sha256_bytes_file(tmp_path / "a.json")
    # No R at all is an answer too.
    empty = _write_labels(tmp_path / "none.json", sample, [])
    assert empty.recordings[sample.entries[0].recording_key].beats == ()


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda b, t0: b + [BeatMark(b[-1].r_time_s + 0.5)], "more than 10 R"),
        (lambda b, t0: [b[1], b[0]], "increasing order"),
        (lambda b, t0: [b[0], b[0]], "increasing order"),
        (lambda b, t0: [BeatMark(t0 - 0.001)], "outside"),
        (lambda b, t0: [BeatMark(110.0)], "outside"),
        (lambda b, t0: [BeatMark(t0 + 0.5, (t0 + 0.4, t0 + 0.6))], "after its R"),
        (lambda b, t0: [BeatMark(t0 + 0.5, (t0 + 0.6, t0 + 0.6))], "after its start"),
        (lambda b, t0: [BeatMark(109.9, (109.95, 110.01))], "110 s"),
    ],
)
def test_marks_that_break_a_rule_are_refused(tmp_path, sample, change, message):
    beats = change(_regular(sample), sample.entries[0].t_start_s)
    with pytest.raises(MarkingFileError, match=message):
        _write_labels(tmp_path / "a.json", sample, beats)


def _first_beat(data):
    return data["recordings"][0]["beats"][0]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        # A beat nobody looked at is not "undetermined".
        (lambda d: _first_beat(d).update(rise="unmarked"), "undetermined"),
        (lambda d: _first_beat(d).update(rise="undetermined"), "undetermined"),
        (lambda d: _first_beat(d).update(rise_end_s=None), "finite"),
        (lambda d: _first_beat(d).pop("rise"), "exactly the keys"),
        (lambda d: d["recordings"].clear(), "missing"),
        (lambda d: d["recordings"].append(d["recordings"][0]), "twice"),
        (lambda d: d["recordings"][0].update(recording_key="o_9.initial.x"), "unknown"),
        (lambda d: d.update(sample_sha256="0" * 64), "another sample"),
        (lambda d: d.update(split="holdout"), "another sample"),
        (lambda d: d.update(schema_version="paper1-annotator-labels-v1"), "schema"),
        (lambda d: d.update(annotator_id=" "), "annotator_id"),
        (lambda d: d.update(note="x"), "exactly the keys"),
    ],
)
def test_a_changed_label_file_is_refused(tmp_path, sample, change, message):
    path = tmp_path / "a.json"
    _write_labels(path, sample, _regular(sample))
    _edit_json(path, change)
    with pytest.raises(MarkingFileError, match=message):
        load_label_file(path, sample)


# ---------------------------------------------------------------------------
# 3 and 4. Pairs, joint review, reference R
# ---------------------------------------------------------------------------


def _r(*times):
    return _marks(*(BeatMark(t) for t in times))


def test_r_are_paired_one_to_one_within_15_ms():
    found = pair_r_marks(_r(60.0, 61.0, 62.0), _r(60.015, 61.0151, 62.0))
    assert [(item.r_time_s, item.review) for item in found] == [
        (pytest.approx(60.0075), None),
        (61.0, "one_person"),
        (61.0151, "one_person"),
        (62.0, None),
    ]
    # Two pairs beat one closer pair.
    found = pair_r_marks(_r(60.0, 60.02), _r(60.01, 60.034))
    assert len(found) == 2 and all(item.mark_a and item.mark_b for item in found)


def test_r_closer_than_the_refractory_time_are_reviewed():
    both = _r(60.0, 60.4, 60.799, 62.0)
    reasons = [item.review for item in pair_r_marks(both, both)]
    assert reasons == [None, "too_close", "too_close", None]
    # The pair next to a mark only one person made comes along.
    reasons = [item.review for item in pair_r_marks(_r(60.0, 60.3), _r(60.0))]
    assert reasons == ["too_close", "one_person"]


def _beat(r, rise=(0.20, 0.32)):
    return BeatMark(r, rise and (r + rise[0], r + rise[1]))


def _reference(a, b, *decisions):
    entry = SampleEntry("oscillometric", "o_1", "initial", LAP, 60.0)
    return build_recording_reference(entry, _marks(*a), _marks(*b), decisions)


def test_reference_r_after_the_joint_review():
    a = [_beat(61.0), _beat(62.0), _beat(63.0), _beat(64.0), _beat(65.0)]
    b = [_beat(61.004), _beat(62.030), _beat(65.0)]
    found = _reference(
        a,
        b,
        # Two marks of one beat, settled at one position.
        ReviewDecision(62.0, "r", 62.001),
        ReviewDecision(62.030, "r", 62.001),
        ReviewDecision(63.0, "not_r"),
        ReviewDecision(64.0, "undecidable"),
    )
    assert [beat.r_time_s for beat in found.beats] == [
        pytest.approx(61.002),
        62.001,
        65.0,
    ]
    assert [beat.rise for beat in found.beats] == ["agreed"] * 3
    assert found.undecidable_s == (64.0,)
    assert found.r_counts == {
        "paired": 2,
        "reviewed_r": 1,
        "merged": 1,
        "not_r": 1,
        "undecidable": 1,
    }


def test_an_r_only_one_person_marked_stays_but_its_rise_does_not_agree():
    found = _reference([_beat(61.0)], [], ReviewDecision(61.0, "r", 61.0))
    assert found.beats == (ReferenceBeat(61.0, "disagreed"),)


@pytest.mark.parametrize(
    ("agreed", "rise"),
    [(61.010, (61.20, 61.30)), (61.020, (61.20, 61.30)), (61.030, (61.54, 61.60))],
    ids=["nearer to the first mark", "a tie", "nearer to the second mark"],
)
def test_merged_marks_of_one_person_use_the_rise_nearest_the_agreed_time(agreed, rise):
    a = [_beat(61.000, (0.20, 0.30)), _beat(61.040, (0.50, 0.60))]
    b = [_beat(61.000, (0.20, 0.30)), _beat(61.040, (0.50, 0.56))]
    found = _reference(
        a, b, ReviewDecision(61.0, "r", agreed), ReviewDecision(61.04, "r", agreed)
    )
    assert found.beats == (ReferenceBeat(agreed, "agreed", pytest.approx(rise)),)


def test_reference_keeps_the_first_ten_r():
    a = [_beat(61.0 + k) for k in range(10)]
    b = [a[0], _beat(61.5), *a[1:9]]
    found = _reference(
        a, b, ReviewDecision(61.5, "r", 61.5), ReviewDecision(70.0, "r", 70.0)
    )
    assert [beat.r_time_s for beat in found.beats] == [
        61.0,
        61.5,
        *np.arange(62.0, 70.0),
    ]


@pytest.mark.parametrize(
    ("times", "agreed", "message"),
    [
        # Both people marked 62.0, so it was not under review.
        ((61.0,), (62.0,), "not under review"),
        ((61.0,), (61.7,), "not under review"),
        ((61.0,), (59.9,), "outside"),
        ((61.0,), (110.0,), "outside"),
        # Two marks of one beat, each clicked again 12 ms apart.
        ((61.0, 61.05), (61.0, 61.012), "same beat"),
        # Another beat, and a place inside the rise marked for this one.
        ((61.0,), (60.6,), "another beat"),
        ((61.0,), (61.25,), "after the start of the rise"),
    ],
)
def test_agreed_times_that_break_a_rule_are_refused(times, agreed, message):
    decisions = [ReviewDecision(t, "r", new) for t, new in zip(times, agreed)]
    with pytest.raises(MarkingFileError, match=message):
        _reference([*map(_beat, times), _beat(62.0)], [_beat(62.0)], *decisions)


@pytest.mark.parametrize(
    ("rise_a", "rise_b", "category", "common"),
    [
        ((0.20, 0.30), (0.25, 0.45), "agreed", (0.25, 0.30)),  # exactly half
        ((0.20, 0.30), (0.2501, 0.45), "disagreed", None),
        ((0.20, 0.30), (0.40, 0.50), "disagreed", None),
        ((0.20, 0.30), None, "disagreed", None),
        (None, None, "undetermined", None),
    ],
)
def test_agreed_rise_is_the_overlap_of_at_least_half(rise_a, rise_b, category, common):
    found = _reference([_beat(61.0, rise_a)], [_beat(61.0, rise_b)]).beats[0]
    assert found.rise == category
    assert found.rise_s == (common and pytest.approx([61.0 + v for v in common]))


def _two_label_files(tmp_path, sample):
    """The second person misses the third R."""
    beats = _regular(sample)
    return (
        _write_labels(tmp_path / "a.json", sample, beats),
        _write_labels(
            tmp_path / "b.json", sample, beats[:2] + beats[3:], "annotator_b"
        ),
        beats[2].r_time_s,
    )


def test_review_must_decide_every_flagged_r_and_nothing_else(tmp_path, sample):
    a, b, missed = _two_label_files(tmp_path, sample)
    key = sample.entries[0].recording_key

    def write(name, decisions):
        return write_review_file(tmp_path / name, sample, a, b, decisions)

    good = ReviewDecision(missed, "not_r")
    assert write("review.json", {key: [good]}).decisions == {key: (good,)}
    for name, decisions in (
        ("none.json", {}),
        ("other.json", {key: [ReviewDecision(missed + 0.01, "not_r")]}),
        ("more.json", {key: [good, ReviewDecision(missed + 0.8, "not_r")]}),
    ):
        with pytest.raises(MarkingFileError, match="every flagged R"):
            write(name, decisions)
    for name, decision in (
        ("no_time.json", ReviewDecision(missed, "r")),
        ("time.json", ReviewDecision(missed, "not_r", missed)),
        ("word.json", ReviewDecision(missed, "maybe")),
    ):
        with pytest.raises(MarkingFileError, match="a decision is one of"):
            write(name, {key: [decision]})
    # One person cannot be both annotators.
    with pytest.raises(MarkingFileError, match="two people"):
        write_review_file(tmp_path / "same.json", sample, a, a, {})


def test_every_file_names_the_files_it_came_from(tmp_path, sample):
    a, b, missed = _two_label_files(tmp_path, sample)
    key = sample.entries[0].recording_key
    decisions = {key: [ReviewDecision(missed, "not_r")]}
    review = write_review_file(tmp_path / "review.json", sample, a, b, decisions)
    path = tmp_path / "reference.json"
    reference = write_reference_file(path, sample, a, b, review)
    assert reference.inputs == {
        "sample_sha256": sample.sha256,
        "labels_sha256": {"annotator_a": a.sha256, "annotator_b": b.sha256},
        "review_sha256": review.sha256,
    }
    made_from = (sample, a, b, review)
    assert (
        load_reference_file(path, *made_from, expected_sha256=reference.sha256)
        == reference
    )
    with pytest.raises(FileExistsError):
        write_reference_file(path, *made_from)

    # Labels saved again after the review: the review no longer belongs to them.
    a_again = _write_labels(tmp_path / "a2.json", sample, _regular(sample)[:9])
    with pytest.raises(MarkingFileError, match="other label files"):
        tuning.load_review_file(tmp_path / "review.json", sample, a_again, b)
    with pytest.raises(MarkingFileError, match="other label files"):
        write_reference_file(tmp_path / "again.json", sample, a_again, b, review)
    with pytest.raises(MarkingFileError, match="two people"):
        write_reference_file(tmp_path / "one.json", sample, a, a, review)
    _edit_json(path, lambda data: data["recordings"][key]["beats"].pop())
    with pytest.raises(MarkingFileError, match="not the locked one"):
        load_reference_file(path, *made_from, expected_sha256=reference.sha256)
    # An edited reference stays out, also with its new hash.
    with pytest.raises(MarkingFileError, match="label and review files give"):
        load_reference_file(path, *made_from, expected_sha256=sha256_bytes_file(path))


# ---------------------------------------------------------------------------
# 5. Detector against reference
# ---------------------------------------------------------------------------


def _true_reference(recording, r_times, rises):
    """The first ten true beats from t0, both people right."""
    t0 = sample_annotation_start_s(tuning.SEED_TUNE, recording.recording_key)
    beats = [
        ReferenceBeat(float(r), "agreed", rise)
        for r, rise in zip(r_times, rises)
        if r >= t0 and rise[1] <= 110.0
    ][:10]
    counts = dict.fromkeys(tuning.R_CONCLUSIONS, 0) | {"paired": len(beats)}
    return RecordingReference(tuple(beats), (), counts)


@pytest.fixture(scope="module")
def scored():
    """One recording with its reference."""
    recording, *truth = make_synthetic_tuning_recording(pid="o_1", phase="initial")
    return recording, _true_reference(recording, *truth)


def _score(recording, reference):
    return score_recording(recording, reference, C0, fixed_ppg_polarity=1)


def test_a_clean_recording_scores_full_marks(scored):
    score = _score(*scored)
    assert (score.reference_r, score.correct_polarity) == (10, True)
    assert score.median_abs_error_ms < 1.0
    assert (score.rises["agreed"], score.ok["agreed"], score.ok_inside) == (10, 10, 10)
    assert score.extra_auto_r == 0 and score.enough_beats
    # Times count from the first sample, whatever the clock of the file says.
    recording, reference = scored
    moved = _score(replace(recording, t=recording.t + 37.5), reference)
    assert replace(moved, median_abs_error_ms=None) == replace(
        score, median_abs_error_ms=None
    )
    assert moved.median_abs_error_ms == pytest.approx(score.median_abs_error_ms)


def test_point_a_outside_the_agreed_rise_is_a_wrong_rise(scored):
    recording, reference = scored
    beats = tuple(
        replace(beat, rise_s=(beat.rise_s[1], beat.rise_s[1] + 0.05))
        for beat in reference.beats
    )
    score = _score(recording, replace(reference, beats=beats))
    assert (score.ok["agreed"], score.ok_inside) == (10, 0)


def test_detector_failures_count_against_coverage_and_not_as_missing(scored):
    recording, reference = scored
    # No usable PPG: R are still judged, no beat is "ok".
    optical = recording.optical.copy()
    optical[30_000] = np.nan
    score = _score(replace(recording, optical=optical), reference)
    assert score.correct_polarity and score.ok.total() == 0 and not score.enough_beats
    # No usable ECG: every reference R stays in the denominators.
    score = _score(replace(recording, ekg=np.zeros_like(recording.ekg)), reference)
    assert not score.correct_polarity and score.median_abs_error_ms is None
    assert score.ecg_direction == "none"
    assert (score.rises["agreed"], score.ok.total()) == (10, 0)


def test_an_rs_complex_is_scored_at_its_r_and_says_what_gave_the_direction(scored):
    recording, reference = scored
    assert _score(recording, reference).ecg_direction == "up"
    # The S of the file is a quarter of the R at most; make it a little larger than R.
    t, deep = recording.t, np.zeros_like(recording.ekg)
    for r_time in np.arange(0.8, 114.2, 60.0 / 70.0):
        deep -= 1.3 * np.exp(-0.5 * ((t - r_time - 0.035) / 0.010) ** 2)
    like_waves = recording.ekg + deep
    for sign, direction in ((1, "up_by_order"), (-1, "down_by_order")):
        score = _score(replace(recording, ekg=sign * like_waves), reference)
        assert (score.ecg_direction, score.correct_polarity) == (direction, True)
        assert score.median_abs_error_ms <= 4.0
    assert _score(replace(recording, ekg=-recording.ekg), reference).ecg_direction == "down"


def test_a_recording_without_reference_r_is_not_of_correct_polarity(scored):
    recording, reference = scored
    score = _score(recording, replace(reference, beats=()))
    assert (score.reference_r, score.correct_polarity) == (0, False)
    assert score.rises.total() == score.extra_auto_r == 0


def test_extra_automatic_r_are_counted_between_the_reference_r_only(scored):
    recording, reference = scored
    removed = reference.beats[4]
    kept = reference.beats[:4] + reference.beats[5:]
    # The file holds some 130 beats; those outside the marked ones are not "extra".
    assert _score(recording, replace(reference, beats=kept)).extra_auto_r == 1
    unsettled = replace(
        reference, beats=kept, undecidable_s=(removed.r_time_s + 0.005,)
    )
    assert _score(recording, unsettled).extra_auto_r == 0


def test_a_recording_dropped_by_p10_or_p12_cannot_be_scored(scored):
    recording, reference = scored
    t = recording.t.copy()
    t[1000:] += 0.5
    with pytest.raises(MarkingFileError, match="bad_timebase"):
        _score(replace(recording, t=t), reference)


# --- criteria, from given counts ---


def _made_score(pid, phase, **changes):
    values = {
        "protocol": "oscillometric",
        "pid": pid,
        "phase": phase,
        "reference_r": 10,
        "correct_polarity": True,
        "ecg_direction": "up",
        "median_abs_error_ms": 1.0,
        "rises": {"agreed": 10},
        "ok": {"agreed": 10},
        "ok_inside": 10,
        "extra_auto_r": 0,
        "enough_beats": True,
        "pat_status": "ok",
        "beats_changed_by_wider_range": 0,
    } | changes
    values["rises"], values["ok"] = Counter(values["rises"]), Counter(values["ok"])
    return RecordingScore(**values)


def _everyone(people=14, **changes):
    return {(f"o_{i:02d}", phase): changes for i in range(people) for phase in VISITS}


@pytest.fixture
def judge(monkeypatch):
    """Evaluate given scores: ``judge({(pid, visit): changes}, people=14)``; the
    recordings ``absent`` are not in the sample."""

    def run(changes=None, people=14, n_boot=50, absent=()):
        changes = changes or {}
        assert set(changes) | set(absent) <= set(_everyone(people))
        recordings = [
            _blank(pid, phase)
            for pid, phase in _everyone(people)
            if (pid, phase) not in absent
        ]
        monkeypatch.setattr(
            tuning,
            "score_recording",
            lambda rec, *args, **kwargs: _made_score(
                rec.pid, rec.phase, **changes.get((rec.pid, rec.phase), {})
            ),
        )
        nothing = RecordingReference((), (), dict.fromkeys(tuning.R_CONCLUSIONS, 0))
        reference = ReferenceFile(
            "holdout", {rec.recording_key: nothing for rec in recordings}, {}, "0" * 64
        )
        return evaluate_config(
            recordings,
            reference,
            C0,
            protocol="oscillometric",
            fixed_ppg_polarity=1,
            n_boot=n_boot,
        )

    return run


def _failed(evaluation):
    assert evaluation.passed == all(evaluation.criteria.values())
    return [name for name, met in evaluation.criteria.items() if not met]


WRONG_WAY = {"correct_polarity": False}


def test_polarity_rate_weighs_people_equally(judge):
    # The two examples of the SAP: 14 people, two recordings each.
    one = judge({("o_00", "initial"): WRONG_WAY})
    assert one.metrics["polarity_rate"].value == pytest.approx(27 / 28)
    assert _failed(one) == []
    two = judge({("o_00", "initial"): WRONG_WAY, ("o_01", "return"): WRONG_WAY})
    assert two.metrics["polarity_rate"].value == pytest.approx(26 / 28)
    assert _failed(two) == ["1_polarity_rate"]
    # One wrong recording against two right ones is half, not a third.
    uneven = judge(
        {("o_00", "initial"): WRONG_WAY}, people=2, absent=[("o_00", "return")]
    )
    assert uneven.metrics["polarity_rate"].value == 0.5


def test_r_error_is_the_median_over_recordings_not_over_people(judge):
    assert _failed(judge(_everyone(median_abs_error_ms=4.0))) == []
    # 15 of 28 recordings above 4 ms, but only one person with both.
    changes = {
        key: {"median_abs_error_ms": 5.0} for key in _everyone() if key[1] == "return"
    }
    changes["o_00", "initial"] = {"median_abs_error_ms": 5.0}
    assert _failed(judge(changes)) == ["1_r_error"]
    # A recording without any same-wave beat has no error; it is counted.
    error = judge({("o_00", "initial"): {"median_abs_error_ms": None}}).metrics[
        "r_median_abs_error_ms"
    ]
    assert (error.recordings, error.recordings_without_value) == (27, 1)


def test_rise_rate_and_coverage_thresholds(judge):
    def with_rises(agreed, ok, inside):
        counts = {
            "rises": {"agreed": agreed},
            "ok": {"agreed": ok},
            "ok_inside": inside,
        }
        return _failed(judge(_everyone(**counts)))

    assert with_rises(20, 20, 19) == []
    assert with_rises(20, 20, 18) == ["2_rise_correct_rate"]
    assert with_rises(10, 8, 8) == []
    assert with_rises(10, 7, 7) == ["3_coverage_rate"]


def test_criteria_2_and_3_need_ten_people_with_five_agreed_rises(judge):
    both = ["2_rise_correct_rate", "3_coverage_rate"]
    assert _failed(judge(people=10)) == []
    assert _failed(judge(people=9)) == both

    def one_person_with(first, second):
        return {
            ("o_00", phase): {
                "rises": {"agreed": n},
                "ok": {"agreed": n},
                "ok_inside": n,
            }
            for phase, n in zip(VISITS, (first, second))
        }

    assert _failed(judge(one_person_with(2, 2), people=10)) == both
    assert _failed(judge(one_person_with(2, 2), people=11)) == []
    assert _failed(judge(one_person_with(2, 3), people=10)) == []


def test_a_zero_denominator_is_left_out_and_counted(judge):
    empty = {"rises": {}, "ok": {}, "ok_inside": 0, "reference_r": 0}
    found = judge(
        dict.fromkeys(
            [("o_00", "initial"), ("o_01", "initial"), ("o_01", "return")], empty
        )
    )
    rate = found.metrics["rise_correct_rate"]
    assert (rate.value, rate.recordings, rate.subjects) == (1.0, 25, 13)
    assert (rate.recordings_without_value, rate.subjects_without_value) == (3, 1)
    assert found.counts["recordings_by_number_of_reference_r"] == {"0": 3, "10": 25}
    # No value at all: not met.
    nobody = judge(_everyone(**empty, median_abs_error_ms=None))
    assert nobody.metrics["rise_correct_rate"].value is None
    assert _failed(nobody) == ["1_r_error", "2_rise_correct_rate", "3_coverage_rate"]


def test_reported_quantities(judge):
    mixed = {
        "rises": {"agreed": 5, "disagreed": 3, "undetermined": 2},
        "ok": {"agreed": 4, "disagreed": 2, "undetermined": 1},
        "ok_inside": 4,
        "extra_auto_r": 2,
        "beats_changed_by_wider_range": 3,
    }
    few = {"enough_beats": False, "pat_status": "between_n_min_and_2k"}
    like_waves = {"ecg_direction": "up_by_order"}
    found = judge(
        {
            ("o_00", "initial"): mixed,
            ("o_01", "return"): few,
            ("o_02", "initial"): like_waves,
            ("o_02", "return"): like_waves | {"correct_polarity": False},
            ("o_03", "return"): {"ecg_direction": "none", "correct_polarity": False},
        },
        people=12,
    )
    assert found.counts["recordings_by_ecg_direction"] == {
        "up": {"recordings": 21, "correct": 21},
        "down": {"recordings": 0, "correct": 0},
        "up_by_order": {"recordings": 2, "correct": 1},
        "down_by_order": {"recordings": 0, "correct": 0},
        "none": {"recordings": 1, "correct": 0},
    }
    metrics = found.metrics
    assert metrics["agreed_beat_rate"].value == pytest.approx((11 + 0.75) / 12)
    assert metrics["ok_rate_disagreed"].value == pytest.approx(2 / 3)
    assert metrics["ok_rate_undetermined"].value == pytest.approx(1 / 2)
    # Every "ok" where the two people did not agree counts as a wrong rise: 4 of 7.
    worst = metrics["rise_correct_rate_worst_case"].value
    assert worst == pytest.approx((11 + (4 / 7 + 1) / 2) / 12)
    assert found.counts["extra_automatic_r"] == 2
    assert found.counts["beats_changed_by_wider_pat_range"] == 3
    assert found.counts["recordings_by_pat_status"] == {
        "ok": 23,
        "pat_jump": 0,
        "between_n_min_and_2k": 1,
        "below_n_min": 0,
        "no_usable_ecg_or_ppg": 0,
    }


def test_both_visits_right_are_told_from_one_visit_right_in_everybody(judge):
    def shares(changes, **kwargs):
        found = judge(changes, people=4, **kwargs)
        return [
            (found.metrics[name].value, found.metrics[name].subjects)
            for name in (
                "polarity_rate",
                "both_visits_correct_polarity_rate",
                "both_visits_enough_beats_rate",
            )
        ]

    bad = {"correct_polarity": False, "enough_beats": False}
    two_people = {(p, visit): bad for p in ("o_00", "o_01") for visit in VISITS}
    one_visit = {(f"o_{i:02d}", "return"): bad for i in range(4)}
    assert shares(two_people) == [(0.5, 4), (0.5, 4), (0.5, 4)]
    assert shares(one_visit) == [(0.5, 4), (0.0, 4), (0.0, 4)]
    # Seen once: no pair of visits to compare, but still somebody without a scored row.
    assert shares({}, absent=[("o_03", "return")]) == [(1.0, 4), (1.0, 3), (0.75, 4)]


def test_bootstrap_resamples_people_with_the_registered_seed(judge):
    wrong = {(f"o_{i:02d}", "initial"): WRONG_WAY for i in (3, 7, 8)}
    found = judge(wrong, n_boot=2000).metrics["polarity_rate"]
    rate = np.array([0.5 if i in (3, 7, 8) else 1.0 for i in range(14)])
    rng = np.random.Generator(np.random.PCG64(20261213))
    draws = rate[rng.integers(0, 14, size=(2000, 14))].mean(axis=1)
    assert (found.ci_low, found.ci_high) == pytest.approx(
        np.percentile(draws, [2.5, 97.5])
    )


# ---------------------------------------------------------------------------
# 6. Choice of the configuration
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def people():
    """Ten people for each part, one recording each; and the same with a bump."""

    def make(prefix, **changes):
        return [
            make_synthetic_tuning_recording(
                pid=f"o_{prefix}{i}", phase="initial", hr_bpm=62.0 + 2.0 * i, **changes
            )
            for i in range(10)
        ]

    return {
        ("tuning", "clean"): make("t"),
        ("holdout", "clean"): make("h"),
        ("tuning", "bump"): make("t", **BUMP),
        ("holdout", "bump"): make("h", **BUMP),
    }


def _split(folder, split, made):
    """Write every file of one part from true marks and read it back."""
    folder.mkdir()
    recordings = tuple(item[0] for item in made)
    sample = write_sample_file(folder / "sample.json", recordings, {}, split=split)
    marks = {
        item[0].recording_key: _marks(
            *(BeatMark(b.r_time_s, b.rise_s) for b in _true_reference(*item).beats)
        )
        for item in made
    }
    labels = [
        write_label_file(
            folder / f"{person}.json", sample, annotator_id=person, recordings=marks
        )
        for person in ("annotator_a", "annotator_b")
    ]
    review = write_review_file(folder / "review.json", sample, *labels, {})
    reference = write_reference_file(folder / "reference.json", sample, *labels, review)
    return SplitData(sample, recordings, reference)


def _select(tmp_path, *parts, trace=None):
    """Run the selection; what it returns, wrote and logged must agree."""
    config_path, log_path = tmp_path / "signal_config.json", tmp_path / "log.json"
    result = run_tuning_selection(
        *parts,
        signal_config_path=config_path,
        log_path=log_path,
        holdout_trace_path=trace or tmp_path / "trace.json",
        n_boot=20,
    )
    payload = json.loads(config_path.read_text(encoding="utf-8"))
    locked = parse_signal_config(payload, dataset="aurora_bp")
    assert locked.config.config_id == result.config_id
    assert locked.technical_acceptance == result.technical_acceptance
    assert result.signal_config_sha256 == sha256_bytes_file(config_path)
    assert result.log_sha256 == sha256_bytes_file(log_path)
    log = json.loads(log_path.read_text(encoding="utf-8"))
    assert log["signal_config_sha256"] == result.signal_config_sha256
    return result, log


def test_default_passes_and_is_checked_once(tmp_path, people):
    parts = [
        _split(tmp_path / split, split, people[split, "clean"])
        for split in tuning.SPLITS
    ]
    result, log = _select(tmp_path, *parts)
    assert (result.config_id, result.technical_acceptance) == ("C0", "passed")
    assert result.fixed_ppg_polarity == 1
    assert [trial.config_id for trial in result.tuning_trials] == ["C0"]
    assert result.holdout_check.split == "holdout" and result.holdout_check.passed
    for part in parts:
        assert log["inputs"][part.sample.split] == {
            **part.reference.inputs,
            "reference_sha256": part.reference.sha256,
            "signals_sha256": tuning._signals_sha256(part.recordings),
            "file_checks": {},
        }
    assert log["ppg_polarity_decision"] == {
        "locked_polarity": 1,
        "cases": {
            "positive": {"recordings": 10, "subjects": 10},
            "negative": {"recordings": 0, "subjects": 0},
            "unclear": {"recordings": 0, "subjects": 0},
        },
        "recordings_where_ppg_alone_disagrees": 0,
    }
    # A second run is refused and leaves the first result alone.
    before = (tmp_path / "log.json").read_bytes()
    with pytest.raises(FileExistsError):
        _select(tmp_path, *parts)
    assert (tmp_path / "log.json").read_bytes() == before


def test_the_holdout_part_is_not_checked_again_with_anything_changed(
    tmp_path, people, monkeypatch
):
    clean, bump = (
        _split(tmp_path / kind, "tuning", people["tuning", kind])
        for kind in ("clean", "bump")
    )
    holdout = _split(tmp_path / "holdout", "holdout", people["holdout", "clean"])
    trace = tmp_path / "trace.json"
    outputs = [tmp_path / name for name in ("first", "again", "other", "signals")]
    for folder in outputs:
        folder.mkdir()

    # The trace is on disk before the holdout part is scored: a crash there leaves it.
    whole = tuning.evaluate_config

    def crash_on_holdout(recordings, reference, *args, **kwargs):
        if reference.split == "holdout":
            raise MemoryError
        return whole(recordings, reference, *args, **kwargs)

    monkeypatch.setattr(tuning, "evaluate_config", crash_on_holdout)
    with pytest.raises(MemoryError):
        _select(outputs[0], clean, holdout, trace=trace)
    written = trace.read_bytes()
    claim = json.loads(written)["claim"]
    assert (claim["config_id"], claim["ppg_polarity"]) == ("C0", 1)
    assert set(claim["code_sha256"]) == set(tuning._CODE_FILES)
    monkeypatch.undo()

    # The same check again, then one that would take C3 there after C0, then one on
    # other signals under the same names.
    again, _ = _select(outputs[1], clean, holdout, trace=trace)
    assert again.technical_acceptance == "passed"
    first, *others = holdout.recordings
    louder = replace(holdout, recordings=(replace(first, ekg=2 * first.ekg), *others))
    for folder, parts in ((outputs[2], (bump, holdout)), (outputs[3], (clean, louder))):
        with pytest.raises(MarkingFileError, match="checked once"):
            _select(folder, *parts, trace=trace)
        assert not any(folder.iterdir())
    assert trace.read_bytes() == written


def test_first_configuration_in_order_that_passes_is_taken(tmp_path, people):
    result, log = _select(
        tmp_path,
        *(
            _split(tmp_path / split, split, people[split, "bump"])
            for split in tuning.SPLITS
        ),
    )
    assert (result.config_id, result.technical_acceptance) == ("C3", "passed")
    assert [
        (trial["config_id"], trial["passed"]) for trial in log["tuning_trials"]
    ] == [
        ("C0", False),
        ("C1", False),
        ("C2", False),
        ("C3", True),
    ]
    assert log["holdout_check"]["config_id"] == "C3"


def test_failing_the_holdout_check_keeps_the_configuration_and_tries_no_other(
    tmp_path, people
):
    # C3 would pass on both parts; C0 passes on the tuning part only.
    result, log = _select(
        tmp_path,
        _split(tmp_path / "tuning", "tuning", people["tuning", "clean"]),
        _split(tmp_path / "holdout", "holdout", people["holdout", "bump"]),
    )
    assert (result.config_id, result.technical_acceptance) == (
        "C0",
        "holdout_check_failed",
    )
    assert len(log["tuning_trials"]) == 1
    assert log["holdout_check"]["criteria"]["3_coverage_rate"] is False


def test_when_no_configuration_passes_c0_is_reported_and_the_holdout_part_untouched(
    tmp_path, people
):
    # Nine people are not enough for criteria 2 and 3, whatever the configuration.
    result, log = _select(
        tmp_path,
        _split(tmp_path / "tuning", "tuning", people["tuning", "clean"][:9]),
        _split(tmp_path / "holdout", "holdout", people["holdout", "clean"]),
    )
    assert result.config_id == "C0"
    assert result.technical_acceptance == "no_tuning_candidate_passed"
    assert [trial["config_id"] for trial in log["tuning_trials"]] == [
        config.config_id for config in PAPER1_CONFIGS
    ]
    assert log["holdout_check"] is None
    assert not (tmp_path / "trace.json").exists()
    # Nine clear recordings do not settle the PPG sign of the dataset either (P11).
    assert result.fixed_ppg_polarity is None


def test_the_auscultatory_sample_is_reported_and_decides_nothing(tmp_path, people):
    other = make_synthetic_tuning_recording(
        pid="a_t0",
        phase="initial",
        protocol="auscultatory",
        measurement="Seated calibration 1",
        **BUMP,
    )
    result, _ = _select(
        tmp_path,
        _split(tmp_path / "tuning", "tuning", [*people["tuning", "clean"], other]),
        _split(tmp_path / "holdout", "holdout", people["holdout", "clean"]),
    )
    assert (result.config_id, result.technical_acceptance) == ("C0", "passed")
    assert [(e.protocol, e.split, e.passed) for e in result.reported_only] == [
        ("auscultatory", "tuning", False)
    ]
    # Same device, same sign: P11 counts the recordings of both protocols.
    assert result.ppg_polarity_decision.n_total_recordings == 11


def test_selection_refuses_parts_that_do_not_fit(tmp_path, people):
    tuning_part = _split(tmp_path / "tuning", "tuning", people["tuning", "clean"])
    holdout_part = _split(tmp_path / "holdout", "holdout", people["holdout", "clean"])
    same_people = _split(tmp_path / "again", "holdout", people["tuning", "clean"])
    one_missing = replace(tuning_part, recordings=tuning_part.recordings[1:])
    other_reference = replace(tuning_part, reference=same_people.reference)
    for parts, message in (
        ((holdout_part, tuning_part), "not the tuning part"),
        ((other_reference, holdout_part), "not the tuning part"),
        ((one_missing, holdout_part), "differ"),
        ((tuning_part, same_people), "both parts"),
    ):
        with pytest.raises(MarkingFileError, match=message):
            _select(tmp_path, *parts)
    assert not (tmp_path / "signal_config.json").exists()
