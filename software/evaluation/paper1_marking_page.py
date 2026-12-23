"""Offline pages for the two marking steps of SAP paper 1 section 5.

- ``build_marking_page``: one person, alone, marks every R from t0 to the tenth (or
  to 110 s) and the systolic rise after each, or "không xác định".
- ``build_review_page``: both people settle, on the ECG only, each R that
  ``paper1_tuning.flagged_for_review`` lists.

Both are ``paper1_marking_page.html`` with the data put in. The page shows the ECG
filtered by P1 and the PPG filtered by P2 at the full 500 Hz, and nothing computed
from them: no detector output, PAT, foot or blood pressure. It never moves a mark to
a peak. It makes no network request and stores nothing in the browser, so work that
is not saved to a file is lost when the page closes.

A page of real recordings holds waveforms of participants: keep it with the data,
outside Git.
"""

from __future__ import annotations

import base64
from collections.abc import Mapping, Sequence
import json
import os
from pathlib import Path

import numpy as np

from software.evaluation.paper1_tuning import (
    LABELS_SCHEMA,
    REVIEW_R_GAP_S,
    REVIEW_SCHEMA,
    WINDOW_END_S,
    LabelFile,
    MarkingFileError,
    MarkingSample,
    SampleEntry,
    TuningRecording,
    flagged_for_review,
    pair_r_marks,
)
from software.feature_extraction.paper1_aurora import (
    ANNOTATION_BEATS,
    PAPER1_CONFIGS,
    R_MATCH_MAX_ERROR_S,
    check_timebase_p12,
    filter_window_zero_phase,
    seconds_from_start,
)

# SAP section 5: the display is never coarser than this.
MAX_MS_PER_PIXEL = 1.0
# Signal shown before t0, so the first beat is not cut.
CONTEXT_S = 1.0
TEMPLATE = Path(__file__).with_suffix(".html")
_PLACEHOLDER = "/*PAYLOAD*/"


def _base64(values: np.ndarray, dtype: str) -> str:
    return base64.b64encode(values.astype(dtype).tobytes()).decode("ascii")


def _encode_signal(values: np.ndarray) -> dict[str, object]:
    """Little-endian int16 over the range of the segment (finer than any display);
    ``view`` is the range drawn at gain 1, so one artefact does not flatten all."""
    low, high = float(values.min()), float(values.max())
    span = high - low if high > low else 1.0
    steps = np.round((values - low) / span * 65535.0) - 32768.0
    return {
        "low": low,
        "span": span,
        "data": _base64(steps, "<i2"),
        "view": [float(v) for v in np.percentile(values, [0.1, 99.9])],
    }


def _numbered(sample: MarkingSample) -> list[tuple[int, SampleEntry]]:
    """The recordings by t0 and numbered. t0 depends on nothing but the seed and the
    name, so the visits of one person do not follow each other; the number is all the
    page shows of a recording, and the same on every page of the sample."""
    return list(enumerate(sorted(sample.entries, key=lambda e: e.t_start_s), start=1))


def _recording_payload(
    recording: TuningRecording, entry: SampleEntry, number: int, *, with_ppg: bool
) -> dict[str, object]:
    """Filtered signals from just before t0 to 110 s, on the time axis of the file.

    A signal with missing values where it is filtered cannot be drawn and is null:
    the recording stays in the sample (SAP section 5 drops none for that).
    """
    config = PAPER1_CONFIGS[0]  # P1 and P2 are the same in C0 to C5.
    timebase = check_timebase_p12(recording.t, config)
    if not timebase.ok or timebase.fs_hz is None:
        raise MarkingFileError(
            f"{entry.recording_key}: P12 drops this recording, so it cannot be in the "
            "marking sample"
        )
    signals: dict[str, object] = {"ecg": None, "ppg": None}
    times = seconds_from_start(recording.t)
    first = max(config.window_start_s, entry.t_start_s - CONTEXT_S)
    shown = (times >= first) & (times < WINDOW_END_S)
    wanted = [("ecg", recording.ekg, config.ecg_band_hz)]
    if with_ppg:
        wanted.append(("ppg", recording.optical, config.ppg_band_hz))
    for name, values, band_hz in wanted:
        filtered = filter_window_zero_phase(
            recording.t,
            values,
            band_hz=band_hz,
            order=config.filter_order,
            fs_hz=timebase.fs_hz,
            window_start_s=config.window_start_s,
            window_end_s=config.window_end_s,
            prepad_s=config.filter_prepad_s,
        )
        if filtered is not None:
            signals[name] = _encode_signal(filtered[1][filtered[0] >= first])
    t = times[shown]
    return {
        "number": number,
        "recording_key": entry.recording_key,
        "t_start_s": entry.t_start_s,
        "t_first_s": float(t[0]),
        "t_us": _base64(np.round((t - t[0]) * 1e6), "<i4"),
        **signals,
    }


def _page(
    payload: Mapping[str, object], output_path: str | os.PathLike[str] | None
) -> str:
    template = TEMPLATE.read_bytes().decode("utf-8").replace("\r\n", "\n")
    if template.count(_PLACEHOLDER) != 1:
        raise RuntimeError(f"{TEMPLATE.name} must hold {_PLACEHOLDER} exactly once")
    # "<" escaped: a name from the dataset can never close the script element.
    text = json.dumps(payload, ensure_ascii=False, allow_nan=False)
    html = template.replace(_PLACEHOLDER, text.replace("<", "\\u003c"))
    if output_path is not None:
        target = Path(output_path)
        if target.exists():
            raise FileExistsError(f"Refusing to overwrite existing file: {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(html.encode("utf-8"))
    return html


def _by_key(
    recordings: Sequence[TuningRecording], sample: MarkingSample
) -> dict[str, TuningRecording]:
    found = {recording.recording_key: recording for recording in recordings}
    if set(found) != {entry.recording_key for entry in sample.entries}:
        raise MarkingFileError("Recordings and sample list differ")
    return found


def _rules() -> dict[str, object]:
    return {
        "window_end_s": WINDOW_END_S,
        "beats": ANNOTATION_BEATS,
        "max_ms_per_pixel": MAX_MS_PER_PIXEL,
        "review_gap_s": REVIEW_R_GAP_S,
        "same_beat_s": R_MATCH_MAX_ERROR_S,
    }


def build_marking_page(
    recordings: Sequence[TuningRecording],
    sample: MarkingSample,
    *,
    annotator_id: str,
    output_path: str | os.PathLike[str] | None = None,
) -> str:
    """Page on which one person marks the whole sample; it saves one label file
    (``paper1-annotator-labels-v2``). Refuses to overwrite ``output_path``."""
    if not isinstance(annotator_id, str) or not annotator_id.strip():
        raise ValueError("annotator_id must be a non-empty string")
    found = _by_key(recordings, sample)
    return _page(
        {
            "mode": "mark",
            "output_schema": LABELS_SCHEMA,
            "annotator_id": annotator_id,
            "split": sample.split,
            "sample_sha256": sample.sha256,
            "rules": _rules(),
            "recordings": [
                _recording_payload(
                    found[entry.recording_key], entry, number, with_ppg=True
                )
                for number, entry in _numbered(sample)
            ],
        },
        output_path,
    )


def build_review_page(
    recordings: Sequence[TuningRecording],
    sample: MarkingSample,
    labels_a: LabelFile,
    labels_b: LabelFile,
    *,
    output_path: str | os.PathLike[str] | None = None,
) -> str:
    """Page on which both people decide every flagged R together; it saves one review
    file (``paper1-r-review-v1``). The PPG and the marked rises are left out: rises
    are not reviewed. Refuses to overwrite ``output_path``."""
    found = _by_key(recordings, sample)
    flagged = flagged_for_review(sample, labels_a, labels_b)
    people = (labels_a, labels_b)
    items = []
    for number, entry in _numbered(sample):
        key = entry.recording_key
        if key not in flagged:
            continue
        items.append(
            {
                **_recording_payload(found[key], entry, number, with_ppg=False),
                "marks": [
                    [beat.r_time_s for beat in labels.recordings[key].beats]
                    for labels in people
                ],
                # Pairs accepted as they are: no agreed R may come near one.
                "settled": [
                    item.r_time_s
                    for item in pair_r_marks(*(p.recordings[key] for p in people))
                    if item.review is None
                ],
                "flagged": [
                    {
                        "r_time_s": item.r_time_s,
                        "marked_by": [
                            mark is not None for mark in (item.mark_a, item.mark_b)
                        ],
                        "reason": item.review,
                    }
                    for item in flagged[key]
                ],
            }
        )
    return _page(
        {
            "mode": "review",
            "output_schema": REVIEW_SCHEMA,
            "annotators": [labels.annotator_id for labels in people],
            "split": sample.split,
            "sample_sha256": sample.sha256,
            "labels_sha256": {labels.annotator_id: labels.sha256 for labels in people},
            "rules": _rules(),
            "recordings": items,
        },
        output_path,
    )
