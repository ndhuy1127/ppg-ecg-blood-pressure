"""Label-blind trial run of the RQ1 analysis, on SYNTHETIC tables and recordings."""

import json

import pytest

from scripts import device_session, run_rq1_analysis
from scripts import rq1_trial_run as trial
from software.device.session_ingest import sha256_file
from software.device.synthetic_session import SessionSpec
from tests.device_fixtures import (
    DEVICE_CONFIG,
    cuff_row,
    make_recording,
    write_cuff_log,
)
from tests.test_rq1_analysis import (
    FAST,
    _adjudication_file,
    _commit_holds_current_files,
    _planned_visits,
    _real,
    _visits,
    table,
)


@pytest.fixture
def committed(monkeypatch):
    """The files of today pass for the committed ones, in commit "abc" too."""
    import scripts.run_b2_pulsedb as b2

    monkeypatch.setattr(b2, "committed_unchanged", lambda repo, path: True)
    monkeypatch.setattr(
        run_rq1_analysis, "commit_text_sha256", _commit_holds_current_files
    )


def _study(folder, rows, status="LOCKED", plan=None):
    """The data of ``rows`` in ``folder`` and the arguments of a run on them."""
    folder.mkdir()
    config = folder / "config.json"
    config.write_text(json.dumps({**FAST, "status": status}))
    tables, indexes = _visits(folder, rows)
    reviewed = _adjudication_file(folder / "adjudication.csv", rows)
    lock = folder / "lock.json"
    lock.write_text(
        json.dumps(
            {
                "version": "session-adjudication-lock-v1",
                "sha256": sha256_file(reviewed),
                "locked_date": "2027-05-20",
            }
        )
    )
    planned = _planned_visits(folder / "planned.csv", plan or rows)
    paths = [config, folder / "trial", reviewed, lock]
    relative = [p.relative_to(folder) for p in paths]
    return [
        [t.relative_to(folder) for t in tables],
        *relative,
        [i.relative_to(folder) for i in indexes],
        planned.relative_to(folder),
    ]


def _failed(report):
    return {c["check"]: c["problem"] for c in report["checks"] if not c["passed"]}


def _keys(value):
    if isinstance(value, dict):
        return set(value) | set().union(*map(_keys, value.values()), set())
    if isinstance(value, list):
        return set().union(*map(_keys, value), set())
    return set()


def test_made_up_readings_keep_only_whether_there_is_a_reading():
    rows = [
        {"subject_id": "A", "phase": "M0", "sbp_mmhg": x, "dbp_mmhg": "70"}
        for x in ("120", "", "abc", "nan")
    ]
    before = json.dumps(rows)
    out = trial.made_up_readings({"t": rows})["t"]
    assert [r["sbp_mmhg"] != "" for r in out] == [True, False, False, False]
    assert all(80 < float(r["dbp_mmhg"]) + 30 < 130 for r in out)
    others = [{**r, "dbp_mmhg": "111"} for r in rows]
    others[0]["sbp_mmhg"] = "190"
    assert trial.made_up_readings({"t": others})["t"] == out
    assert json.dumps(rows) == before
    # A column that is not there is still missing, so that the analysis stops as usual.
    short = [{k: v for k, v in rows[0].items() if k != "dbp_mmhg"}]
    assert "dbp_mmhg" not in trial.made_up_readings({"t": short})["t"][0]


def test_nothing_written_depends_on_a_reading(tmp_path, monkeypatch, committed, capsys):
    rows = _real(table(8, n=8))
    # One missing reading, one text in its place, one safety stop.
    rows[5].update(status="no_result", sbp_mmhg="", dbp_mmhg="")
    rows[13].update(sbp_mmhg="high")
    rows[22].update(safety_stop=1)
    changed = [dict(r) for r in rows]
    for n, r in enumerate(changed):
        for column in ("sbp_mmhg", "dbp_mmhg"):
            if isinstance(r[column], float):
                r[column] = 201.0 - 7.53 * (n % 11)
    written = []
    for name, own in (("a", rows), ("b", changed)):
        arguments = _study(tmp_path / name, own)
        monkeypatch.chdir(tmp_path / name)
        report = trial.run(*arguments)
        assert _failed(report) == {}
        del report["created_utc"]
        summary = (tmp_path / name / "trial/trial_summary.md").read_text("utf-8")
        written.append((report, summary))
    assert written[0] == written[1]
    report, summary = written[0]
    # The real run of the same study passes too and counts the same.
    tables, config, _, *rest = arguments
    real = run_rq1_analysis.run(tables, config, "real", *rest)
    assert real["subjects"] == report["counts"]["subjects"]
    assert real["counts"] == report["counts"]["counts"]
    assert sorted(p.name for p in (tmp_path / "a/trial").iterdir()) == [
        "trial_report.json",
        "trial_summary.md",
    ]
    assert report["analysis"] == {"folds": 8, "models_not_fitted": {}}
    # No reading and no error of a model, under any name.
    text = json.dumps(report) + summary
    for r in rows:
        assert isinstance(r["sbp_mmhg"], str) or str(r["sbp_mmhg"])[:8] not in text
    for word in ("mae", "ci_9", "mean", "predict", "mmhg", "delta", "loa", "contrast"):
        assert not [k for k in _keys(report) if word in k.lower()], word
    assert "mmHg" not in text
    computed = report["counts"]["computed"]["S002|M0"]
    assert computed == dict.fromkeys(("cuffs", "ppg", "pat", "both"), 14)
    assert "| S002 M0 | 14 | 100.0 % | 100.0 % | 100.0 % |" in summary
    assert f"0 of {len(report['checks'])} checks would stop the real run." in summary
    assert capsys.readouterr().out == ""


def test_what_would_stop_the_real_run_is_listed_and_the_rest_goes_on(
    tmp_path, monkeypatch, committed
):
    # Week 25: the second visit of SYN_02 is still to come, nobody has reviewed the
    # sessions yet, one table was ingested by older code, one cuff has no table.
    rows = [
        r
        for r in _real(table(8, n=5))
        if (r["subject_id"], r["session_id"]) != ("SYN_02", "S002")
    ]
    tables, config, output, _, _, indexes, planned = _study(
        tmp_path / "study", rows, status="PROPOSAL"
    )
    monkeypatch.chdir(tmp_path / "study")
    older = json.loads((tables[3].parent / "provenance.json").read_text())
    (tables[3].parent / "provenance.json").write_text(
        json.dumps({**older, "code_sha256": {}})
    )
    index = json.loads(indexes[0].read_text())
    indexes[0].write_text(
        json.dumps({**index, "event_ids": [*index["event_ids"], "E09"]})
    )
    planned.write_text(planned.read_text().replace("missed,withdrew", ","))
    with pytest.raises(ValueError, match="status must be LOCKED"):
        run_rq1_analysis.run(
            tables, config, output, session_indexes=indexes, planned_visits=planned
        )
    report = trial.run(
        tables, config, output, session_indexes=indexes, planned_visits=planned
    )
    failed = _failed(report)
    assert set(failed) == {
        "locked config, SAP and code",
        "provenance of a feature table",
        "session adjudication given",
        "feature tables against the session indexes",
    }
    assert "feature code differs" in failed["provenance of a feature table"]
    assert [c["check"] for c in report["checks"] if c["passed"]].count(
        "provenance of a feature table"
    ) == len(tables) - 1
    assert "missing ['E09']" in failed["feature tables against the session indexes"]
    assert report["analysis"]["folds"] == 4
    assert report["counts"]["subjects"]["excluded"] == {
        "SYN_02": "session2_not_passing"
    }
    assert report["counts"]["planned_visits"] == {
        "S001": {"done": 5},
        "S002": {"done": 4, "open": 1},
    }
    summary = (output / "trial_summary.md").read_text("utf-8")
    assert "| S002 | 4 | 0 | 1 |" in summary
    assert "- session adjudication given: ValueError: Real data need" in summary
    assert "| session adjudication given | 1 | 1 |" in summary
    assert "| planned-visit log | 1 | 0 |" in summary
    with pytest.raises(ValueError, match="exists"):
        trial.run(tables, config, output)


def test_too_few_people_for_the_analysis_still_give_the_counts(
    tmp_path, monkeypatch, committed
):
    arguments = _study(tmp_path / "study", _real(table(8, n=2)))
    monkeypatch.chdir(tmp_path / "study")
    report = trial.run(*arguments)
    problem = _failed(report)["whole analysis, tables and figures"]
    assert "At least three eligible subjects" in problem
    assert report["analysis"] is None
    assert report["counts"]["subjects"]["eligible"] == 2
    assert "2 eligible of 2" in (arguments[2] / "trial_summary.md").read_text("utf-8")


def test_signal_health_adds_up_what_the_ingest_wrote(tmp_path):
    events = ((1, 40.0), (2, 44.0), (1, 70.0), (2, 74.0))
    tables, summaries = [], []
    for name, lost in (("one", ()), ("two", (("0xE1", 100), ("0xE1", 101)))):
        directory, _ = make_recording(
            tmp_path / name,
            SessionSpec(duration_s=80, events=events, drop_packets=lost),
            name=name,
        )
        log = write_cuff_log(
            tmp_path / name / "cuff_log.csv",
            [
                cuff_row("E01", "M0", 0, end=1, recording=name, sbp=187, dbp=93),
                cuff_row("E02", "M0", 2, end=3, recording=name, sbp=188, dbp=94),
            ],
        )
        out = tmp_path / name / "ingest"
        summaries.append(device_session.run(directory, log, DEVICE_CONFIG, out)[0])
        tables.append(out / "cuff_features.csv")
        # The files it reads have no reading in them.
        for file in ("session_summary.json", "cuff_features.json"):
            keys = _keys(json.loads((out / file).read_text("utf-8")))
            assert not [k for k in keys if "bp_" in k or "mmhg" in k]
    # An interrupted recording has a table of labels only.
    interrupted = tmp_path / "three" / "cuff_features.csv"
    interrupted.parent.mkdir()
    interrupted.write_text("subject_id\n")
    found = trial.signal_health([*tables, interrupted])
    assert (found["recordings"], found["tables_without_signals"]) == (2, 1)
    ecg = found["channels"]["0xE1"]
    assert (ecg["name"], ecg["missing"]) == ("ecg", 2)
    assert ecg["received"] == sum(
        s["channels"]["0xE1"]["packets_received"] for s in summaries
    )
    share, where = ecg["worst"]["loss"]
    assert share == summaries[1]["channels"]["0xE1"]["packet_loss_fraction"] > 0
    assert "/two/" in where
    assert 0 < ecg["worst"]["anchor_us"][0] < 200
    # Every window is counted once per colour, every judged R in one column.
    windows = [
        w
        for t in tables
        for w in json.loads((t.parent / "cuff_features.json").read_text())
    ]
    assert found["motion"] == {"not_evaluable": 4}
    for colour, counts in found["colours"].items():
        feet = [w["by_color"][colour]["pat_validity"] for w in windows]
        assert counts["windows"] == 4
        assert counts["ok"] == sum(v["foot_status"]["ok"] for v in feet if v) > 0
        assert counts["windows_without_pat_search"] == sum(v is None for v in feet)
    text = "\n".join(trial._signals_md(found))
    assert "2 recordings, pilots included; 1 tables without signals" in text
    assert "| 0xE1 ecg | " in text and "/two/" in text
    assert "- Motion status of the windows: not_evaluable 4" in text


def test_command_line(tmp_path, monkeypatch, committed, capsys):
    tables, config, output, *_ = _study(tmp_path / "study", _real(table(8, n=3)))
    monkeypatch.chdir(tmp_path / "study")
    trial.main(
        ["--features", *map(str, tables), "--config", str(config)]
        + ["--output", str(output)]
    )
    said = json.loads(capsys.readouterr().out)
    assert said["summary"].endswith("trial_summary.md")
    assert "planned-visit log given" in said["checks_that_would_stop_the_real_run"]
