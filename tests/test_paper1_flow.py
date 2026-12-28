"""Losses, signal checks, description of the people and cuff repeatability of paper 1
(SAP paper 1 sections 3, 9, 10 and 11), on SYNTHETIC people."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from software.data_io.aurora_bp import AnalysisInput, ParticipantInfo
from software.evaluation.paper1_flow import (
    NO_ROW,
    STEPS,
    cuff_repeat_report,
    loss_report,
    mean_sd,
    people_report,
    quartiles,
    signal_report,
)
from software.evaluation.paper1_rows import main_sets
from tests.paper1_people import (
    LAP,
    UP,
    analysis_input,
    features,
    made_up,
    person,
    row,
)

CALIBRATION = [f"Seated calibration {i}" for i in (1, 2, 3)]
RETURN = [f"Temporal seated challenge {i}" for i in (1, 2, 3)]
START = "Calibration start 1"


def losses(people, **kwargs):
    data = analysis_input(people, **kwargs)
    return loss_report(data, main_sets(data))


def lap(pid, *back, before=()):
    """A person of the oscillometric protocol with a good baseline and given rows."""
    first = before or [row(LAP, 9.0)]
    return person(pid, [*first, *back])


def test_a_row_counts_at_the_first_check_it_fails():
    later = {"phase": "return"}
    wrong = {
        "no_waveform": row(LAP, 33, (80, 90), None, waveforms_generated=False, **later),
        "no_date_time": row(LAP, None, (80, 90), None, **later),
        "not_after_baseline": row(LAP, 8, (80, 90), None, **later),
        "invalid_cuff": row(LAP, 33, (80, 90), None, **later),
        "unreadable_file": row(LAP, 33, signal=None, **later),
        "short_file": row(LAP, 33, signal=features(status="short_file"), **later),
        "no_ppg_features": row(LAP, 33, signal=features(None, rise=None), **later),
        "no_pat": row(LAP, 33, signal=features(None, polarity=-1), **later),
        "ecg_orientation_differs": row(LAP, 33, signal=features(polarity=-1), **later),
    }
    report = losses(
        [
            *(lap(f"o1{i:04d}", bad) for i, bad in enumerate(wrong.values())),
            lap("o20000", row(LAP, 33, **later)),
            lap("o20001"),
            lap("o20002", row(LAP, 33, **later), before=[row(LAP, 9, (80, 90))]),
        ],
        n_development=5,
    )
    once = {"rows": 1, "people": 1}
    assert report["return_rows"] == dict.fromkeys([*wrong, "kept"], once)
    assert list(report["return_rows"]) == [
        s for s in (*STEPS, "kept") if s in report["return_rows"]
    ]
    assert report["no_scored_row"] == {NO_ROW: 1, **dict.fromkeys(wrong, 1)}
    assert report["no_baseline"] == {"invalid_cuff": 1}
    assert report["return_rows_without_baseline"] == 1
    assert report["people"] == {
        "published": 17,
        "development_group": 5,
        "outside_development_group": 12,
        "with_baseline": 11,
        "scored": 1,
    }
    # The file structure alone, over every seated row.
    assert report["seated_rows_left_out"] == {
        "no_waveform": once,
        "no_date_time": once,
    }


def test_a_person_is_lost_at_the_furthest_step_of_their_rows():
    report = losses(
        [
            person(
                "a00001",
                [
                    row(START, 9.0),
                    row(CALIBRATION[0], 8.9),  # posture not known
                    row(CALIBRATION[1], 9.1, signal=features(None)),
                    row(CALIBRATION[2], 9.2, (90.0, 95.0)),
                    row(RETURN[0], 33.0, phase="return"),
                ],
            ),
            person(
                "a00002",
                [
                    row(START, 9.0),
                    row(CALIBRATION[0], 9.1, signal=None),
                    row(CALIBRATION[1], 9.2),
                    row(CALIBRATION[2], 9.3, (300.0, 20.0)),
                    row(RETURN[0], 33.0, (90.0, 95.0), phase="return"),
                    row(RETURN[1], 33.1, signal=features(None), phase="return"),
                    row(RETURN[2], 33.2, signal=None, phase="return"),
                ],
            ),
        ]
    )
    assert report["no_baseline"] == {"no_pat": 1}
    assert report["no_scored_row"] == {"no_pat": 1}
    assert report["baseline_replaced"] == 1
    assert report["return_rows_without_baseline"] == 1
    assert {k: v["rows"] for k, v in report["baseline_rows"].items()} == {
        "not_after_supine": 1,
        "invalid_cuff": 1,
        "unreadable_file": 1,
        "no_pat": 1,
        "kept": 1,
    }
    # The file structure leaves in 2 + 1 and 3 + 3 cuffs of candidates and return rows;
    # two of them are invalid, and only a valid one can be outside the range.
    assert report["cuffs"] == {"valid": 7, "outside_range": 1}


@pytest.mark.parametrize("protocol", ["oscillometric", "auscultatory"])
def test_the_flow_ends_at_the_main_scored_set(protocol):
    data = made_up(protocol, n_development=28)
    main = main_sets(data)
    report = loss_report(data, main)
    people = report["people"]
    assert people["scored"] == sum(bool(chosen.rows) for chosen in main.values())
    assert people["with_baseline"] == sum(
        chosen.baseline is not None for chosen in main.values()
    )
    lost = sum(report["no_baseline"].values()), sum(report["no_scored_row"].values())
    assert people["outside_development_group"] - lost[0] == people["with_baseline"]
    assert people["with_baseline"] - lost[1] == people["scored"]
    kept = sum(len(chosen.rows) for chosen in main.values())
    assert report["return_rows"]["kept"]["rows"] == kept
    assert people["published"] == 90 + 28


def test_a_selection_that_does_not_match_the_table_is_refused():
    data = made_up("oscillometric")
    main = main_sets(data)
    pid = next(pid for pid, chosen in main.items() if chosen.rows)
    broken = AnalysisInput(
        data.dataset,
        data.protocol,
        True,
        0,
        data.people,
        {**data.features, main[pid].rows[0].record.row_index: None},
        {},
    )
    with pytest.raises(ValueError, match="disagree on the rows"):
        loss_report(broken, main)
    broken.features[main[pid].baseline.row_index] = None
    with pytest.raises(ValueError, match="disagree on a baseline"):
        loss_report(broken, main)


def test_signal_checks_count_every_seated_recording_once():
    data = analysis_input(
        [
            lap(
                "o00001",
                row(UP, 9.1, signal=features(status="posture_changed")),
                row(LAP, 33.0, phase="return"),
                row(UP, 33.1, signal=features(None), phase="return"),
            ),
            lap("o00002", row(LAP, 33.0, signal=None, phase="return")),
        ]
    )
    report = signal_report(data, main_sets(data))
    seated, scored = report["all_seated"], report["main_scored_set"]
    assert (seated["recordings"], scored["recordings"]) == (6, 2)
    assert (seated["unreadable_file"], seated["posture_changed"]) == (1, 1)
    assert (seated["ok"], seated["pat_usable"], seated["pat_jump"]) == (4, 3, 1)
    assert (seated["ppg_four_features"], seated["ecg_no_signal"]) == (4, 0)
    assert (seated["beats"], scored["beats"]) == (240, 120)
    assert seated["beats_changed_by_other_bounds"] == 8
    assert seated["recordings_changed_by_other_bounds"] == 4
    assert seated["ecg_orientation_by_wave_order"] == 0
    assert seated["ecg_orientation_downward"] == 0
    assert scored["drift_ms_per_min"] == {"n": 2, "median": 0.5, "q1": 0.5, "q3": 0.5}


def test_directions_from_the_order_of_two_waves_are_counted():
    def ecg(status, order_share, polarity=1):
        made = features(polarity=polarity)
        found = replace(made.ecg_polarity, status=status, order_share=order_share)
        return replace(made, ecg_polarity=found)

    data = analysis_input(
        [
            lap(
                "o00001",
                row(LAP, 33.0, signal=ecg("ok", 0.95), phase="return"),
                row(UP, 33.1, signal=ecg("ok", None, -1), phase="return"),
            ),
            lap(
                "o00002",
                row(LAP, 33.0, signal=ecg("ambiguous_polarity", 0.6, 0), phase="return"),
            ),
        ]
    )
    seated = signal_report(data, main_sets(data))["all_seated"]
    assert seated["recordings"] == 5
    assert seated["ecg_orientation_by_wave_order"] == 1
    assert seated["ecg_orientation_downward"] == 1
    assert seated["ecg_orientation_unclear"] == 1


def test_people_are_described_by_group_and_missing_answers_counted():
    data = analysis_input(
        [
            person(
                "a00001",
                [
                    row(CALIBRATION[0], 9.0, (120.0, 80.0), features(200.0)),
                    row(
                        RETURN[0], 33.0, (126.0, 82.0), features(210.0), phase="return"
                    ),
                    row(
                        RETURN[1], 45.0, (130.0, 84.0), features(230.0), phase="return"
                    ),
                ],
            ),
            person(
                "a00002",
                [
                    row(CALIBRATION[0], 9.0, (100.0, 60.0), features(240.0)),
                    row(RETURN[0], 57.0, (96.0, 60.0), features(230.0), phase="return"),
                ],
            ),
            person("a00003", [row(CALIBRATION[0], 9.0)]),
            person("a00004", [row(CALIBRATION[0], 9.0)]),
        ],
        participants={
            "a00001": ParticipantInfo(30.0, 22.0, "F", "norm", False),
            "a00002": ParticipantInfo(50.0, None, None, "managed", True),
            "a00003": ParticipantInfo(None, 30.0, "M", None, None),
        },
    )
    report = people_report(data, main_sets(data))
    scored, others = report["scored"], report["not_scored"]
    assert (scored["n"], others["n"]) == (2, 2)
    assert scored["age_years"] == {"n": 2, "mean": 40.0, "sd": pytest.approx(200**0.5)}
    assert scored["bmi"] == {"n": 1, "mean": 22.0, "sd": None}
    assert scored["gender"] == {"F": 1, "M": 0, "missing": 1}
    assert scored["hypertension"] == {
        "norm": 1,
        "managed": 1,
        "unmanaged": 0,
        "missing": 0,
    }
    assert scored["cvd_meds"] == {"yes": 1, "no": 1, "missing": 0}
    # One mean per person first: 8 and -4 for SBP, 20 and -10 ms for PAT.
    assert scored["baseline_sbp"]["mean"] == 110.0
    assert scored["delta_sbp"]["mean"] == 2.0
    assert scored["delta_dbp"]["mean"] == 1.5
    assert scored["delta_pat_ms"]["mean"] == 5.0
    assert scored["days_between"]["median"] == pytest.approx((1.25 + 2.0) / 2)
    # Somebody without a row in the file is not known in anything.
    assert others["age_years"]["n"] == 0
    assert others["gender"] == {"F": 0, "M": 1, "missing": 1}
    assert others["cvd_meds"]["missing"] == 2
    assert "delta_sbp" not in others


def test_cuff_repeatability_takes_neighbours_in_one_posture_only():
    first, second = CALIBRATION[:2]
    good = {"a00001": (120.0, 80.0, 123.0, 80.0), "a00002": (110.0, 70.0, 109.0, 74.0)}
    people = [
        person(pid, [row(START, 8.9), row(first, 9.0, a[:2]), row(second, 9.05, a[2:])])
        for pid, a in good.items()
    ]
    out = {
        "between": [row(first, 9.0), row(CALIBRATION[2], 9.02), row(second, 9.05)],
        "unknown time": [row(first, 9.0), row(second, 9.05), row(START, None)],
        "wrong order": [row(first, 9.05), row(second, 9.0)],
        "same time": [row(first, 9.0), row(second, 9.0)],
        "before supine": [row(first, 9.0), row(second, 9.05), row(START, 9.1)],
    }
    people += [person(f"a1000{i}", rows) for i, rows in enumerate(out.values())]
    people += [
        person("a20000", [row(first, 9.0), row(second, 9.05, (90.0, 95.0))]),
        person("a20001", [row(second, 9.05)]),
    ]
    report = cuff_repeat_report(analysis_input(people))
    assert report["measurements"] == [first, second]
    assert (report["pairs"], report["not_adjacent"], report["invalid_cuff"]) == (
        2,
        5,
        1,
    )
    assert report["minutes_apart"]["median"] == pytest.approx(3.0)
    # SD of (3, -1) over the root of 2, and of (0, 4).
    assert report["sbp"]["sigma_rep"] == pytest.approx(2.0)
    assert report["sbp"]["mean_difference"] == 1.0
    assert report["dbp"]["sigma_rep"] == pytest.approx(2.0)

    lying = [row("Supine 1", 9.0, (120, 80)), row("Supine 2", 9.05, (118, 82))]
    report = cuff_repeat_report(analysis_input([person("o00001", lying)]))
    assert report["pairs"] == 1 and report["sbp"]["sigma_rep"] is None


def test_summaries_of_nothing_are_none():
    assert mean_sd([]) == {"n": 0, "mean": None, "sd": None}
    assert quartiles([]) == {"n": 0, "median": None, "q1": None, "q3": None}
    values = [1.0, 2.0, 4.0, 8.0]
    assert quartiles(values)["q3"] == np.quantile(values, 0.75)
    data = analysis_input([person("o00001", [row(UP, 9.0)])])
    main = main_sets(data)
    assert loss_report(data, main)["no_baseline"] == {NO_ROW: 1}
    assert people_report(data, main)["scored"]["delta_sbp"]["mean"] is None
    assert signal_report(data, main)["main_scored_set"]["recordings"] == 0
