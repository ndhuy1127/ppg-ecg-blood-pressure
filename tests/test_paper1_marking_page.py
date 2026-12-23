"""Marking and review pages of paper 1 (SAP paper 1 section 5), on synthetic recordings.

The rules of the page (what may be marked, decided and saved) are run in Node from the
page itself; the files they produce must pass the Python loaders. How the page draws and
reacts to clicks is not covered here, but for the save button with nothing to review.
"""

from __future__ import annotations

import base64
from dataclasses import replace
import json
import re
import shutil
import subprocess

import numpy as np
import pytest

from software.evaluation import paper1_marking_page as page
from software.evaluation.paper1_tuning import (
    BeatMark,
    MarkingFileError,
    RecordingMarks,
    ReviewDecision,
    load_label_file,
    load_review_file,
    make_synthetic_tuning_recording,
    write_label_file,
    write_sample_file,
)
from software.feature_extraction.paper1_aurora import (
    PAPER1_CONFIGS,
    filter_window_zero_phase,
)

SIGNAL_KEYS = {
    "number",
    "recording_key",
    "t_start_s",
    "t_first_s",
    "t_us",
    "ecg",
    "ppg",
}
RULES = {
    "window_end_s": 110.0,
    "beats": 10,
    "max_ms_per_pixel": 1.0,
    "review_gap_s": 0.4,
    "same_beat_s": 0.015,
}


@pytest.fixture(scope="module")
def recordings():
    return [
        make_synthetic_tuning_recording(pid=pid, phase="initial", hr_bpm=hr)[0]
        for pid, hr in (("o_1", 70.0), ("o_2", 84.0))
    ]


@pytest.fixture
def sample(tmp_path, recordings):
    return write_sample_file(tmp_path / "sample.json", recordings, {}, split="tuning")


def _payload(html):
    text = re.search(
        r'<script type="application/json" id="payload">(.*?)</script>', html, re.S
    )
    return json.loads(text.group(1))


def _decode(encoded):
    steps = np.frombuffer(base64.b64decode(encoded["data"]), "<i2").astype(float)
    return encoded["low"] + (steps + 32768.0) / 65535.0 * encoded["span"]


def test_marking_page_holds_the_filtered_signals_and_nothing_else(recordings, sample):
    payload = _payload(
        page.build_marking_page(recordings, sample, annotator_id="annotator_a")
    )
    assert set(payload) == {
        "mode",
        "output_schema",
        "annotator_id",
        "split",
        "sample_sha256",
        "rules",
        "recordings",
    }
    assert payload["rules"] == RULES
    c0 = PAPER1_CONFIGS[0]
    by_key = {recording.recording_key: recording for recording in recordings}
    by_t0 = sorted(sample.entries, key=lambda entry: entry.t_start_s)
    for number, (item, entry) in enumerate(zip(payload["recordings"], by_t0), start=1):
        assert set(item) == SIGNAL_KEYS
        assert (item["number"], item["recording_key"]) == (number, entry.recording_key)
        recording = by_key[entry.recording_key]
        t = (
            item["t_first_s"]
            + np.frombuffer(base64.b64decode(item["t_us"]), "<i4") / 1e6
        )
        # Full 500 Hz, from at most 1 s before t0 up to 110 s.
        assert np.allclose(np.diff(t), 0.002, atol=1.1e-6)
        assert max(50.0, entry.t_start_s - 1.0) <= t[0] < entry.t_start_s
        assert 110.0 - 0.0021 <= t[-1] < 110.0
        for name, raw, band in (
            ("ecg", recording.ekg, c0.ecg_band_hz),
            ("ppg", recording.optical, c0.ppg_band_hz),
        ):
            times, filtered = filter_window_zero_phase(
                recording.t,
                raw,
                band_hz=band,
                order=c0.filter_order,
                fs_hz=500.0,
                window_start_s=50.0,
                window_end_s=110.0,
                prepad_s=5.0,
            )
            shown = _decode(item[name])
            expected = filtered[times >= item["t_first_s"] - 1e-9]
            assert shown.shape == t.shape == expected.shape
            assert np.abs(shown - expected).max() <= item[name]["span"] / 65535.0


def test_page_is_one_offline_file_that_stores_nothing(tmp_path, recordings, sample):
    template = page.TEMPLATE.read_text(encoding="utf-8")
    assert "default-src 'none'" in template
    assert not re.search(r"https?:|<link|<img|src=|@import|url\(", template)
    assert not re.search(
        r"fetch\(|XMLHttpRequest|localStorage|sessionStorage|indexedDB", template
    )
    path = tmp_path / "page.html"
    html = page.build_marking_page(
        recordings, sample, annotator_id="annotator_a", output_path=path
    )
    assert path.read_bytes() == html.encode("utf-8") and b"\r" not in path.read_bytes()
    with pytest.raises(FileExistsError):
        page.build_marking_page(
            recordings, sample, annotator_id="annotator_a", output_path=path
        )


def test_a_name_from_the_data_cannot_leave_the_payload(recordings, sample):
    name = '</script><script>alert("x")</script>'
    html = page.build_marking_page(recordings, sample, annotator_id=name)
    assert name not in html
    assert _payload(html)["annotator_id"] == name


def test_a_signal_that_cannot_be_filtered_is_left_out_and_the_recording_stays(
    recordings, sample
):
    optical = recordings[0].optical.copy()
    optical[30_000] = np.nan
    broken = [replace(recordings[0], optical=optical), recordings[1]]
    payload = _payload(
        page.build_marking_page(broken, sample, annotator_id="annotator_a")
    )
    shown = {item["recording_key"]: item for item in payload["recordings"]}
    first, second = (shown[recording.recording_key] for recording in broken)
    assert first["ppg"] is None and first["ecg"] is not None
    assert second["ppg"] is not None


def test_pages_refuse_recordings_other_than_the_sample(recordings, sample):
    with pytest.raises(MarkingFileError, match="differ"):
        page.build_marking_page(recordings[:1], sample, annotator_id="annotator_a")
    broken = recordings[0].t.copy()
    broken[100:] += 0.5
    with pytest.raises(MarkingFileError, match="P12"):
        page.build_marking_page(
            [replace(recordings[0], t=broken), recordings[1]],
            sample,
            annotator_id="annotator_a",
        )


@pytest.fixture
def labels(tmp_path, sample):
    """The second person misses the second R and marks the fourth twice, on the first
    recording only."""

    def beats(entry, offsets):
        start = entry.t_start_s + 0.1
        return tuple(
            BeatMark(round(start + s, 4), (start + s + 0.2, start + s + 0.3))
            for s in offsets
        )

    first, second = sample.entries
    files = []
    for person, offsets in (
        ("annotator_a", (0.0, 0.8, 1.6, 2.4)),
        ("annotator_b", (0.0, 1.6, 2.4, 2.44)),
    ):
        marks = {
            first.recording_key: RecordingMarks(beats(first, offsets)),
            second.recording_key: RecordingMarks(beats(second, (0.0, 0.8))),
        }
        files.append(
            write_label_file(
                tmp_path / f"{person}.json",
                sample,
                annotator_id=person,
                recordings=marks,
            )
        )
    return files


def test_review_page_shows_the_ecg_and_only_what_is_under_review(
    recordings, sample, labels
):
    payload = _payload(page.build_review_page(recordings, sample, *labels))
    assert payload["annotators"] == ["annotator_a", "annotator_b"]
    (item,) = payload["recordings"]
    # Rises are not reviewed: no PPG and no marked rise on the page.
    assert set(item) == SIGNAL_KEYS | {"marks", "settled", "flagged"}
    assert item["ppg"] is None and item["ecg"] is not None
    start = sample.entries[0].t_start_s + 0.1
    assert item["marks"] == [
        [round(start + s, 4) for s in offsets]
        for offsets in ((0.0, 0.8, 1.6, 2.4), (0.0, 1.6, 2.4, 2.44))
    ]
    assert item["settled"] == [round(start, 4), round(start + 1.6, 4)]
    assert item["flagged"] == [
        {"r_time_s": round(start + s, 4), "marked_by": by, "reason": reason}
        for s, by, reason in (
            (0.8, [True, False], "one_person"),
            (2.4, [True, True], "too_close"),
            (2.44, [False, True], "one_person"),
        )
    ]


# ---------------------------------------------------------------------------
# Rules of the page, run in Node
# ---------------------------------------------------------------------------

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node is not installed")


def _run_rules(payload, script):
    """Run ``script`` after the rules block of the page; it returns the result."""
    rules = re.search(
        r'<script id="rules">(.*?)</script>', page.TEMPLATE.read_text("utf-8"), re.S
    )
    slim = {
        **payload,
        "recordings": [
            {k: v for k, v in item.items() if k not in ("t_us", "ecg", "ppg")}
            for item in payload["recordings"]
        ],
    }
    source = (
        f"{rules.group(1)}\nconst payload = {json.dumps(slim)}, rules = payload.rules;\n"
        f"console.log(JSON.stringify((() => {{ {script} }})()));"
    )
    done = subprocess.run(
        [NODE, "-"], input=source, capture_output=True, encoding="utf-8", timeout=60
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@needs_node
def test_page_rules_for_marking_give_a_valid_label_file(tmp_path, recordings, sample):
    payload = _payload(
        page.build_marking_page(recordings, sample, annotator_id="annotator_a")
    )
    out = _run_rules(
        payload,
        """
        const [one, two] = payload.recordings, works = newWork(payload), w = works[0];
        const t0 = one.t_start_s, errors = [];
        const refused = result => errors.push(Boolean(result.error));
        refused(addR(w, one, rules, t0 - 0.001));        // before t0
        refused(addR(w, one, rules, 110));               // at 110 s
        refused(setRise(w, 0, rules, t0, t0 + 1));       // no R chosen yet
        for (let k = 9; k >= 0; k--) addR(w, one, rules, t0 + 0.123456 + 0.8 * k);
        refused(addR(w, one, rules, t0 + 9));            // an eleventh R
        refused(setDone(w, true));                       // rises still open
        const r = w.beats.map(b => b.r_time_s);
        refused(setRise(w, 3, rules, r[3] - 0.01, r[3] + 0.2));  // starts before its R
        refused(setRise(w, 3, rules, r[3] + 0.2, 110.01));       // ends after 110 s
        refused(setRise(w, 3, rules, r[3] + 0.2, r[3] + 0.2));   // no length
        w.beats.forEach((b, k) => setRise(w, k, rules, b.r_time_s + 0.3, b.r_time_s + 0.2));
        setUndetermined(w, 4);
        refused(setDone(w, true));                       // accepted
        refused(resultFile(payload, works, "now"));      // second recording not done
        removeR(w, 0);
        const reopened = !w.done;                        // an edit takes the tick away
        setDone(w, true);
        works[1].ppg_flipped = true;
        setDone(works[1], true);                         // no R found: an answer too
        const draft = JSON.parse(JSON.stringify(draftFile(payload, works)));
        const other = { ...payload, annotator_id: "annotator_b" };
        refused(readDraft(other, draft));
        refused(readDraft(payload, null));
        return { errors, reopened, same: readDraft(payload, draft).works,
                 works, file: resultFile(payload, works, "now").file };
        """,
    )
    assert out["errors"] == [True] * 8 + [False, True, True, True]
    assert out["reopened"] and out["same"] == out["works"]

    path = tmp_path / "labels.json"
    path.write_text(json.dumps(out["file"]), encoding="utf-8")
    first, second = (
        load_label_file(path, sample).recordings[item["recording_key"]]
        for item in payload["recordings"]
    )
    t0 = payload["recordings"][0]["t_start_s"]
    times = [beat.r_time_s for beat in first.beats]
    # 0.1 ms steps, in order whatever the order of the clicks, the first one removed.
    assert times == pytest.approx(
        [t0 + 0.123456 + 0.8 * k for k in range(1, 10)], abs=5.1e-5
    )
    assert first.beats[3].rise_s is None
    # Clicked end first: still start before end.
    assert first.beats[0].rise_s == pytest.approx((times[0] + 0.2, times[0] + 0.3))
    assert second == RecordingMarks((), ppg_flipped=True)


@needs_node
def test_page_rules_for_the_review_give_a_valid_review_file(
    tmp_path, recordings, sample, labels
):
    payload = _payload(page.build_review_page(recordings, sample, *labels))
    out = _run_rules(
        payload,
        """
        const [rec] = payload.recordings, works = newWork(payload), { items } = works[0];
        const errors = [], refused = result => errors.push(Boolean(result.error));
        const [alone, pair, twin] = items.map(i => i.r_time_s);
        refused(resultFile(payload, works, "now"));                     // nothing decided
        refused(mergeWithPrevious(items, 0, rules));                    // nothing before it
        refused(decide(items, 0, rec, rules, "r", rec.settled[0]));     // on a settled R
        refused(decide(items, 0, rec, rules, "r", rec.settled[0] + 0.399));
        refused(decide(items, 0, rec, rules, "r", rec.t_start_s - 0.01));
        refused(decide(items, 0, rec, rules, "r", alone + 0.4));        // another beat
        decide(items, 0, rec, rules, "r");
        refused(mergeWithPrevious(items, 1, rules));                    // another beat
        decide(items, 0, rec, rules, "undecidable");
        refused(mergeWithPrevious(items, 1, rules));                    // no true R before
        // The same beat clicked twice, 12 ms apart, is not a finished review.
        decide(items, 1, rec, rules, "r", pair + 0.01);
        decide(items, 2, rec, rules, "r", pair + 0.022);
        const twice = closeTogether(items, rules.same_beat_s);
        refused(resultFile(payload, works, "now"));
        refused(mergeWithPrevious(items, 2, rules));                    // accepted
        const first = resultFile(payload, works, "now").file;
        // Changing the first of the two opens the second again.
        decide(items, 1, rec, rules, "not_r");
        const open = unfinished(payload, works);
        decide(items, 1, rec, rules, "r");                              // where it was
        return { errors, twice, open, first, last: resultFile(payload, works, "now").file };
        """,
    )
    assert out["errors"] == [True] * 9 + [False]
    assert out["twice"] == [1, 2]
    assert out["open"] == [payload["recordings"][0]["number"]]

    alone, pair, twin = (
        item["r_time_s"] for item in payload["recordings"][0]["flagged"]
    )
    for name, agreed in (("first", round(pair + 0.01, 4)), ("last", pair)):
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps(out[name]), encoding="utf-8")
        review = load_review_file(path, sample, *labels)
        assert review.decisions == {
            sample.entries[0].recording_key: (
                ReviewDecision(alone, "undecidable"),
                ReviewDecision(pair, "r", agreed),
                ReviewDecision(twin, "r", agreed),
            )
        }


# A page without a browser: every element keeps what is written to it, anything else
# reads as an object that takes every call; what the page saves is collected.
NO_BROWSER = """
const nothing = new Proxy(function () {}, { get: () => nothing, apply: () => nothing });
const keeps = () => new Proxy({}, { get: (own, key) => (key in own ? own[key] : nothing) });
const elements = {}, saved = [];
globalThis.window = nothing;
globalThis.document = {
  getElementById: id => (elements[id] ??= keeps()),
  createElement: keeps,
  addEventListener: nothing,
};
globalThis.Blob = class { constructor(parts) { saved.push(parts.join("")); } };
globalThis.setTimeout = nothing;
URL.createObjectURL = () => "blob:";
"""


@needs_node
def test_with_nothing_to_review_the_empty_review_is_saved(tmp_path, recordings, sample):
    marks = {
        entry.recording_key: RecordingMarks((BeatMark(entry.t_start_s + 1.0),))
        for entry in sample.entries
    }
    labels = [
        write_label_file(
            tmp_path / f"{person}.json", sample, annotator_id=person, recordings=marks
        )
        for person in ("annotator_a", "annotator_b")
    ]
    html = page.build_review_page(recordings, sample, *labels)
    assert _payload(html)["recordings"] == []
    rules, view = (
        re.search(rf'<script id="{name}">(.*?)</script>', html, re.S).group(1)
        for name in ("rules", "view")
    )
    data = json.dumps(json.dumps(_payload(html)))
    source = (
        f"{NO_BROWSER}\nelements.payload = {{ textContent: {data} }};\n{rules}\n{view}\n"
        "elements.export.onclick();\nconsole.log(JSON.stringify(saved));"
    )
    done = subprocess.run(
        [NODE, "-"], input=source, capture_output=True, encoding="utf-8", timeout=60
    )
    assert done.returncode == 0, done.stderr
    (text,) = json.loads(done.stdout)
    path = tmp_path / "review.json"
    path.write_text(text, encoding="utf-8")
    assert load_review_file(path, sample, *labels).decisions == {}
