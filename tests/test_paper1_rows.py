"""Which rows each analysis of paper 1 takes and their labels (SAP paper 1 sections 3
and 4.3), on SYNTHETIC people."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from software.data_io.aurora_bp import scored_row_counts, select_scored_rows
from software.evaluation.paper1_rows import (
    CHANGES,
    extended_ppg_sets,
    main_sets,
    optical_quality_sets,
    position_sets,
    ppg_sets,
    repeat_pairs,
    row_table,
    same_day_sets,
)
from tests.paper1_people import (
    DOWN,
    EXTRA,
    LAP,
    UP,
    analysis_input,
    features,
    made_up,
    person,
    row,
)

CONFIG = json.loads(
    (Path(__file__).parents[1] / "configs/analysis/paper1_analysis_v1.json").read_text(
        "utf-8"
    )
)
PPG = CONFIG["models"]["ppg_features"]
CALIBRATION = [f"Seated calibration {i}" for i in (1, 2, 3)]
RETURN = [f"Temporal seated challenge {i}" for i in (1, 2, 3)]


def names_of(chosen):
    """(baseline, scored rows) of a ``ScoredSet`` by measurement name."""
    baseline = chosen.baseline and chosen.baseline.measurement
    return baseline, [scored.record.measurement for scored in chosen.rows]


def test_the_label_of_a_row_is_the_change_from_the_cuff_of_the_baseline():
    data = analysis_input(
        [
            person(
                "a00002",
                [
                    row(CALIBRATION[0], 9.0, (130.0, 80.0), features(200.0)),
                    row(
                        RETURN[1], 33.5, (118.0, 81.0), features(230.0), phase="return"
                    ),
                    row(
                        RETURN[0], 33.0, (121.0, 70.0), features(210.0), phase="return"
                    ),
                ],
            ),
            person(
                "a00001",
                [
                    row(CALIBRATION[0], 10.0, (110.0, 60.0), features(240.0, hr=60.0)),
                    row(
                        RETURN[2],
                        40.0,
                        (115.0, 58.0),
                        features(228.0, hr=70.0, amplitude=2.0),
                        phase="return",
                    ),
                ],
            ),
        ]
    )
    table = row_table(main_sets(data).values())
    assert table.subject.tolist() == ["a00001", "a00002", "a00002"]
    assert table.day.tolist() == ["return"] * 3
    assert (np.diff(table.row_index[1:]) > 0).all()  # the order of the file
    assert table.bp_baseline.tolist() == [[110, 60], [130, 80], [130, 80]]
    assert table.delta_bp.tolist() == [[5, -2], [-12, 1], [-9, -10]]
    np.testing.assert_allclose(table.time_variable, [30 / 24, 24.5 / 24, 24 / 24])
    np.testing.assert_allclose(table.changes["delta_pat_ms"], [-12, 30, 10])
    assert set(table.changes) == set(CHANGES)

    x = table.inputs(["bp_baseline", "time_variable", "delta_ppg_hr_bpm"], 1)
    np.testing.assert_allclose(x[0], [60.0, 1.25, 10.0])
    assert table.inputs(["bp_baseline"], 0)[0, 0] == 110.0
    assert table.inputs(["log_amplitude_ratio"], 0)[0, 0] == pytest.approx(np.log(2))
    one = table.take(table.subject == "a00001")
    assert len(one) == 1 and one.changes["delta_ppg_hr_bpm"].tolist() == [10.0]

    table.changes["delta_pat_ms"][1] = np.nan
    with pytest.raises(ValueError, match="a model input is missing"):
        table.inputs(["delta_pat_ms"], 0)


def test_the_main_rows_are_those_of_the_counts_file():
    for protocol in ("oscillometric", "auscultatory"):
        data = made_up(protocol)
        chosen = main_sets(data)
        counted = scored_row_counts(
            data.people, features_of=data.features_of, cuff_of=data.cuff_of
        )
        assert [entry.pid for entry in counted] == sorted(chosen)
        assert [sum(entry.scored_rows_by_day) for entry in counted] == [
            len(chosen[entry.pid].rows) for entry in counted
        ]
        assert 0 < sum(not c.rows for c in chosen.values()) < 12


def test_no_later_row_decides_the_baseline():
    """Looked at after the first usable one, a better row would choose by outcome."""
    rows = [
        row(CALIBRATION[0], 9.0, signal=features(None)),
        row(CALIBRATION[1], 9.1, (150.0, 90.0)),
        row(CALIBRATION[2], 9.2, (110.0, 70.0)),
        row(RETURN[0], 33.0, (112.0, 71.0), phase="return"),
    ]
    data = analysis_input([person("a00001", rows)])
    seen = []

    def features_of(record):
        seen.append(record.measurement)
        return data.features_of(record)

    chosen = select_scored_rows(
        data.people[0], features_of=features_of, cuff_of=data.cuff_of
    )
    assert names_of(chosen) == (CALIBRATION[1], [RETURN[0]])
    assert seen == [CALIBRATION[0], CALIBRATION[1], RETURN[0]]


def test_same_day_rows_come_after_the_baseline_at_the_first_visit():
    challenge = "Static seated challenge 1"
    data = analysis_input(
        [
            person(
                "a00001",  # nobody has to come back for this endpoint
                [
                    row(CALIBRATION[0], 9.1, signal=features(None)),
                    row(CALIBRATION[1], 9.2, (120.0, 70.0)),
                    row(CALIBRATION[2], 9.0, (125.0, 75.0)),  # before the baseline
                    row(challenge, 9.4, (131.0, 76.0)),
                ],
            ),
            person("a00002", [row(CALIBRATION[0], 9.0, (80.0, 80.0))]),
        ]
    )
    [chosen] = same_day_sets(data, main_sets(data))
    assert names_of(chosen) == (CALIBRATION[1], [challenge])
    assert row_table([chosen]).delta_bp.tolist() == [[11, 6]]
    assert row_table([chosen]).day.tolist() == ["initial"]


def test_a_position_is_compared_with_itself():
    data = analysis_input(
        [
            person(
                "o00001",
                [
                    row(LAP, 9.0, (120.0, 80.0), features(None)),
                    row(UP, 9.1, (124.0, 82.0)),
                    row(DOWN, 9.2, (118.0, 78.0)),
                    row(LAP, 33.0, (121.0, 81.0), phase="return"),
                    row(UP, 33.1, (130.0, 85.0), phase="return"),
                    row(DOWN, 33.2, (119.0, 79.0), features(None), phase="return"),
                ],
            )
        ]
    )
    chosen = position_sets(data, [LAP, UP, DOWN])
    assert [names_of(c) for c in chosen] == [(None, []), (UP, [UP]), (DOWN, [])]
    assert row_table(chosen).delta_bp.tolist() == [[6, 3]]
    # The main analysis has no baseline here: another position never stands in.
    assert main_sets(data)["o00001"].baseline is None


def test_ppg_rows_keep_the_main_baseline_or_take_one_without_pat():
    data = analysis_input(
        [
            person(
                "a00001",
                [
                    row(CALIBRATION[0], 9.0, signal=features(None)),
                    row(CALIBRATION[1], 9.1),
                    row(RETURN[0], 33.0, signal=features(None), phase="return"),
                    row(RETURN[1], 33.1, phase="return"),
                    row(RETURN[2], 33.2, signal=features(rise=None), phase="return"),
                ],
            ),
            person(
                "a00002",
                [
                    row(CALIBRATION[0], 9.0, (70.0, 90.0), features(None)),
                    row(CALIBRATION[1], 9.1, signal=features(None)),
                    row(RETURN[0], 33.0, phase="return"),
                ],
            ),
        ]
    )
    first, second = ppg_sets(data, main_sets(data), PPG)
    assert names_of(first) == (CALIBRATION[1], RETURN[:2])
    assert names_of(second) == (CALIBRATION[1], RETURN[:1])
    pat = row_table([first, second]).changes["delta_pat_ms"]
    assert np.isnan(pat).tolist() == [True, False, True]


def test_optical_quality_takes_people_out_and_never_moves_a_baseline():
    def someone(pid, *quality):
        times = zip((CALIBRATION[0], CALIBRATION[1], RETURN[0], RETURN[1]), quality)
        return person(
            pid,
            [
                row(
                    name,
                    9.0 + i / 10 if i < 2 else 33.0 + i / 10,
                    phase="initial" if i < 2 else "return",
                    optical_quality=value,
                )
                for i, (name, value) in enumerate(times)
            ],
        )

    data = analysis_input(
        [
            someone("a00001", 0.65, 0.9, 0.64, 0.65),
            someone("a00002", 0.64, 0.9, 0.9, 0.9),
            someone("a00003", None, 0.9, 0.9, 0.9),
            someone("a00004", 0.9, 0.9, None, 0.2),
        ]
    )
    chosen = optical_quality_sets(main_sets(data), 0.65)
    assert [names_of(c) for c in chosen] == [
        (CALIBRATION[0], [RETURN[1]]),
        (CALIBRATION[0], []),
    ]
    assert {c.baseline.pid for c in chosen} == {"a00001", "a00004"}


def test_eight_features_choose_their_own_baseline():
    data = analysis_input(
        [
            person(
                "a00001",
                [
                    row(CALIBRATION[0], 9.0, signal=features(extra=None)),
                    row(CALIBRATION[1], 9.1, signal=features(None)),
                    row(CALIBRATION[2], 9.2, (126.0, 84.0)),
                    row(RETURN[0], 33.0, signal=features(extra=None), phase="return"),
                    row(RETURN[1], 33.1, signal=features(None), phase="return"),
                    row(RETURN[2], 33.2, (128.0, 86.0), phase="return"),
                ],
            )
        ]
    )
    extra = CONFIG["secondary_endpoints"]["e14_extra_ppg_features"]
    assert len(extra) == len(EXTRA)
    [chosen] = extended_ppg_sets(data, extra)
    assert names_of(chosen) == (CALIBRATION[2], [RETURN[2]])
    assert row_table([chosen]).delta_bp.tolist() == [[2, 2]]
    assert names_of(main_sets(data)["a00001"]) == (
        CALIBRATION[0],
        [RETURN[0], RETURN[2]],
    )


def test_repeat_pairs_are_all_pairs_of_the_two_days():
    data = analysis_input(
        [
            person(
                "a00001",
                [
                    row(CALIBRATION[0], 9.0, (120.0, 80.0), features(200.0)),
                    row(CALIBRATION[1], 9.1, (122.0, 80.0), features(204.0)),
                    row(CALIBRATION[2], 9.2, (90.0, 95.0), features(300.0)),
                    row(
                        RETURN[0], 33.0, (121.0, 82.0), features(210.0), phase="return"
                    ),
                    row(RETURN[1], 33.1, signal=features(None), phase="return"),
                    row(RETURN[2], 33.2, signal=features(polarity=-1), phase="return"),
                ],
            ),
            person(
                "a00002",
                [
                    row(CALIBRATION[0], 9.0),
                    row(RETURN[0], 23.9, phase="return"),  # the same calendar day
                    row(RETURN[1], 24.1, signal=None, phase="return"),
                ],
            ),
        ]
    )
    pairs = repeat_pairs(data, [*PPG, "delta_pat_ms"])
    assert pairs.subject.tolist() == ["a00001", "a00001"]
    assert pairs.bp_difference.tolist() == [[1, 2], [-1, 2]]
    assert pairs.change[:, -1].tolist() == [10.0, 6.0]
    assert pairs.change[:, :-1].tolist() == [[0.0] * 4] * 2


def test_selections_without_anybody_are_empty_tables():
    data = analysis_input([person("o00001", [row(LAP, 9.0, (80.0, 90.0))])])
    table = row_table(main_sets(data).values())
    assert len(table) == 0 and table.subjects.size == 0
    assert table.inputs(["bp_baseline", "delta_pat_ms"], 0).shape == (0, 2)
    assert table.delta_bp.shape == (0, 2)
    pairs = repeat_pairs(data, PPG)
    assert pairs.bp_difference.shape == (0, 2) and pairs.change.shape == (0, 4)
