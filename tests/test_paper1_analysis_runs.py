"""The runs of paper 1 on Aurora-BP, from the command line to the files (SAP paper 1
sections 2 and 11), on SYNTHETIC people written out like the dataset.

No waveform is written: the signal features of a recording are those of ``made_up``,
found by person, visit and measurement name.
"""

from __future__ import annotations

from contextlib import redirect_stdout
import csv
from dataclasses import replace
import io
import json
from pathlib import Path
import re
import shutil
from types import SimpleNamespace
import zipfile

import numpy as np
import pytest

from scripts import paper1_analysis as commands
from software.data_io import paper1_guard as guard_mod
from software.data_io.aurora_bp import (
    AnalysisInput,
    AuroraBPFormatError,
    AuroraBPReader,
    CountsMismatchError,
    format_dev_pid_list,
)
from software.data_io.paper1_guard import (
    EARLY_STOP_REASON_CODES,
    POST_SIZE_DESCRIPTIVE_REASONS,
    BlindingViolationError,
    LockManifestError,
    reset_dataset_source,
    sha256_bytes_file,
    verify_gate_c_manifest,
)
from software.evaluation import paper1_analysis_runs as runs
from software.evaluation.paper1_analysis import AURORA_PROTOCOLS, Judgement, analyse
from software.evaluation.paper1_analysis_runs import (
    DESCRIBED_ONLY,
    load_deviations,
    logged_deviations,
    names_a_person,
    rehearse_analysis,
)
from software.evaluation.paper1_flow import loss_report
from software.evaluation.paper1_rows import main_sets
from software.evaluation.paper1_trial import PROBLEMS, synthetic_input
from tests.aurora_bp_fixture import register_dev_lists
from tests.paper1_lock_fixture import CONFIG_PATH, LockedRepo, make_size_runs
from tests.paper1_people import features, made_up

HEADER = (
    "pid phase measurement date_time sbp dbp observer1_sbp duration pressure_quality "
    "optical_quality waveform_file_path waveforms_generated"
).split()
ABOUT = (
    "pid n_meas_inlab age height weight gender self_report_htn high_blood_pressure "
    "cvd_meds"
).split()
SECRET = "FORBIDDEN_CELL_991"
PEOPLE, DEVELOPMENT = 65, 20
RESULTS = {
    "report.json",
    "tables.md",
    "figure_flow.png",
    "figure_flow.pdf",
    "figure_differences.png",
    "figure_differences.pdf",
}


# ---------------------------------------------------------------------------
# The dataset on disk, its locks, and the two commands
# ---------------------------------------------------------------------------


def write_dataset(root: Path, inputs: dict) -> dict[str, Path]:
    """Both protocols as files, with development people whose cells would stop the
    reader; the development lists by protocol."""
    root.mkdir()
    about, dev_lists = [ABOUT], {}
    for protocol, data in inputs.items():
        development = [f"{protocol[0]}9{i:04d}" for i in range(DEVELOPMENT)]
        lines = [HEADER]
        for pid in development:
            about.append([pid, *[SECRET] * (len(ABOUT) - 1)])
            cells = [pid, "initial", "x", "2018-01-01 09:00:00", *[SECRET] * 5]
            lines.append([*cells, "0.9", "a.tsv", "1"])
        for someone in data.people:
            for r in someone.all_measurements():
                quality = "" if r.optical_quality is None else repr(r.optical_quality)
                cells = [r.pid, r.phase, r.measurement, r.date_time.isoformat(" ")]
                cells += [repr(r.sbp), repr(r.dbp), *[SECRET] * 3, quality, "b.tsv"]
                lines.append([*cells, "1"])
            info = data.participants[someone.pid]
            inches = 65.0
            pounds = info.bmi * (inches * 0.0254) ** 2 / 0.45359237
            about.append(
                [
                    someone.pid,
                    *(SECRET, repr(info.age_years), repr(inches), repr(pounds)),
                    *(info.gender, info.hypertension, SECRET, str(int(info.cvd_meds))),
                ]
            )
        (root / f"measurements_{protocol}.tsv").write_text(
            "".join("\t".join(line) + "\n" for line in lines), encoding="utf-8"
        )
        with zipfile.ZipFile(root / f"measurements_{protocol}.zip", "w") as archive:
            archive.writestr("b.tsv", "not read in these tests\n")
        dev_lists[protocol] = root.parent / f"dev_{protocol}.txt"
        dev_lists[protocol].write_bytes(format_dev_pid_list(development))
    (root / "participants.tsv").write_text(
        "".join("\t".join(line) + "\n" for line in about), encoding="utf-8"
    )
    return dev_lists


def give_signals(patch: pytest.MonkeyPatch, inputs: dict, changes=None) -> None:
    """What the reader finds in the recordings; ``changes`` replaces some, by person,
    visit and measurement name. A recording of the development group is not there."""
    known = {
        (r.pid, r.phase, r.measurement): data.features.get(r.row_index)
        for data in inputs.values()
        for someone in data.people
        for r in someone.all_measurements()
    } | (changes or {})

    def window(self, archive, names, record):
        signal = known[record.pid, record.phase, record.measurement]
        if signal is None:
            raise AuroraBPFormatError("an unreadable file")
        return signal

    patch.setattr(AuroraBPReader, "_window_features", window)


def command(*arguments) -> dict[str, str]:
    """Run one command in what would be a process of its own; the SHA-256 it prints
    by file name."""
    reset_dataset_source()
    printed = io.StringIO()
    with redirect_stdout(printed):
        assert commands.main([str(argument) for argument in arguments]) == 0
    reset_dataset_source()
    found = re.findall(r"^(.+)\n  SHA-256 ([0-9a-f]{64})$", printed.getvalue(), re.M)
    return dict(found)


def entries_of(log: Path) -> list[dict]:
    return [json.loads(line) for line in log.read_text("utf-8").splitlines()]


def events_of(log: Path) -> list[str]:
    return [entry["event"] for entry in entries_of(log)]


class World:
    """A dataset that has been counted, and everything the analysis phase needs."""

    def __init__(self, root: Path, patch: pytest.MonkeyPatch) -> None:
        self.inputs = {
            protocol: made_up(protocol, PEOPLE, n_development=DEVELOPMENT)
            for protocol in AURORA_PROTOCOLS
        }
        dev_lists = write_dataset(root / "aurora", self.inputs)
        register_dev_lists(patch, *(sha256_bytes_file(dev_lists[p]) for p in dev_lists))
        self.repo = LockedRepo(root / "locks")
        patch.setattr(guard_mod, "_repo_root", lambda: self.repo.repo)
        give_signals(patch, self.inputs)
        gate_b_sha256 = self.repo.gate_b()[1]
        gate_c = self.repo.gate_c()
        release = self.repo.release(gate_c[1], created_date="2026-12-20")
        self.locks = [
            *("--dataset-dir", root / "aurora"),
            *("--dev-list-oscillometric", dev_lists["oscillometric"]),
            *("--dev-list-auscultatory", dev_lists["auscultatory"]),
            *("--gate-c-manifest", gate_c[0], "--gate-c-sha256", gate_c[1]),
            *("--gate-b-sha256", gate_b_sha256),
            *("--release", release[0], "--release-sha256", release[1]),
        ]
        self.gate_c = verify_gate_c_manifest(
            gate_c[0],
            expected_manifest_sha256=gate_c[1],
            expected_gate_b_manifest_sha256=gate_b_sha256,
            dataset="aurora_bp",
        )
        self.config = self.gate_c.rules.config
        self.log = root / "unblinding.jsonl"
        self.counts = root / "counts.json"
        self.printed = command(
            "count", *self.locks, "--output", self.counts, "--log", self.log
        )
        self.decision = self.decide()

    def decide(self, **how) -> tuple[Path, str]:
        counts = self.counts, sha256_bytes_file(self.counts)
        return self.repo.decision(self.gate_c, counts, **how)

    def analyze(self, folder: Path, *more, decision=None, **replaced) -> dict[str, str]:
        """Results in ``folder / "results"``; the log is a copy of the one the count
        phase left, or the one ``folder`` has."""
        folder.mkdir(exist_ok=True)
        log = folder / "log.jsonl"
        if not log.exists():
            shutil.copyfile(self.log, log)
        path, sha256 = decision or self.decision
        given = {
            "--counts": self.counts,
            "--decision-level": path,
            "--decision-level-sha256": sha256,
            "--osf-checked-by": "annotator_a",
            "--osf-checked-on": "2026-12-23",
            "--osf-sha256": sha256,
            "--output-dir": folder / "results",
            "--rows-output": folder / "with_data" / "rows.csv",
            "--log": log,
            **{f"--{name}".replace("_", "-"): v for name, v in replaced.items()},
        }
        flags = [part for pair in given.items() for part in pair]
        return command("analyze", *self.locks, *flags, *more)


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        yield World(tmp_path_factory.mktemp("paper1"), patch)


@pytest.fixture(scope="module")
def analysed(world, tmp_path_factory):
    """One undisturbed run at the nominal level."""
    folder = tmp_path_factory.mktemp("analysed")
    printed = world.analyze(folder)
    return SimpleNamespace(
        folder=folder,
        printed=printed,
        results=folder / "results",
        rows=folder / "with_data" / "rows.csv",
        report=json.loads((folder / "results" / "report.json").read_text("utf-8")),
    )


def ids_of(world) -> set[str]:
    scored = {p.pid for data in world.inputs.values() for p in data.people}
    return scored | {f"{p}9{i:04d}" for p in "oa" for i in range(DEVELOPMENT)}


def close(found, expected, where="report"):
    """The same nested values, numbers up to the rounding of a text file."""
    if isinstance(expected, dict):
        assert found.keys() == expected.keys(), where
        for key in expected:
            close(found[key], expected[key], f"{where}.{key}")
    elif isinstance(expected, list):
        assert len(found) == len(expected), where
        for i, pair in enumerate(zip(found, expected)):
            close(*pair, f"{where}[{i}]")
    elif isinstance(expected, float):
        assert found == pytest.approx(expected, rel=1e-9, abs=1e-12), where
    else:
        assert found == expected, where


# ---------------------------------------------------------------------------
# From the files to the results
# ---------------------------------------------------------------------------


def test_the_files_give_the_analysis_of_the_people_written_into_them(world, analysed):
    judgements = {
        "oscillometric": Judgement(0.025),
        "auscultatory": Judgement(None, "descriptive_protocol"),
    }
    expected = analyse(list(world.inputs.values()), world.config, judgements)
    expected = {name: made.report for name, made in expected.items()}
    close(analysed.report["protocols"], json.loads(json.dumps(expected)))
    assert analysed.report["protocols"]["oscillometric"]["main"]["decision"]
    assert analysed.report["synthetic"] is False and analysed.report["deviations"] == []


def test_every_file_is_there_with_the_hash_printed(analysed):
    assert {path.name for path in analysed.results.iterdir()} == RESULTS
    files = {path.name: path for path in (*analysed.results.iterdir(), analysed.rows)}
    assert analysed.printed == {n: sha256_bytes_file(p) for n, p in files.items()}
    for path in files.values():
        assert path.stat().st_size > 500
        if path.suffix in (".json", ".md", ".csv"):
            assert b"\r" not in path.read_bytes()


def test_only_the_file_that_stays_with_the_data_names_people(world, analysed):
    for path in analysed.results.iterdir():
        text = path.read_bytes().decode("latin-1").lower()
        assert not names_a_person(text, ids_of(world)), path.name
        assert SECRET.lower() not in text
    with analysed.rows.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert {row["pid"][1] for row in rows} == {"0"}  # nobody of the development group
    for protocol in AURORA_PROTOCOLS:
        main = analysed.report["protocols"][protocol]["main"]
        mine = [row for row in rows if row["protocol"] == protocol]
        assert len(mine) == main["rows"] > 0
        # The main estimate can be made again from the rows alone.
        error = {"ppg": {}, "ppg_pat": {}}
        for row in mine:
            for model, people in error.items():
                miss = float(row[f"{model}_delta_sbp"]) - float(row["delta_sbp"])
                people.setdefault(row["pid"], []).append(abs(miss))
        d = [
            sum(b) / len(b) - sum(a) / len(a)
            for a, b in zip(error["ppg"].values(), error["ppg_pat"].values())
        ]
        theta = main["estimates"]["sbp"]["theta"]["mean"]
        assert sum(d) / len(d) == pytest.approx(theta, rel=1e-9)


def test_the_log_tells_the_run_from_opening_the_labels_to_the_numbers(world, analysed):
    log = analysed.folder / "log.jsonl"
    events = ["labels_opened", "labels_opened", "counts_written"]
    assert events_of(log) == [
        *events,
        "labels_opened",
        "labels_opened",
        "analysis_written",
    ]
    assert log.read_bytes().startswith(world.log.read_bytes())
    last = entries_of(log)[-1]
    assert last["counts_file_sha256"] == sha256_bytes_file(world.counts)
    assert last["decision_level_sha256"] == world.decision[1]
    assert last["files_sha256"] == {
        name: analysed.printed[name] for name in ("report.json", "rows.csv")
    }


def test_the_report_says_what_it_was_made_of(world, analysed):
    made_of = analysed.report["provenance"]
    assert made_of["git_commit"] == world.repo.head()
    seeds = world.config["seeds"]
    assert made_of["seeds"] == {
        **{name: seeds[name] for name in ("outer", "inner", "boot")},
        "xgboost": world.config["xgboost_sensitivity"]["seed"],
    }
    sha256 = made_of["sha256"]
    data = world.locks[1]
    for name in ("participants.tsv", "measurements_oscillometric.tsv"):
        assert sha256[name] == sha256_bytes_file(data / name)
    assert sha256["counts_file"] == sha256_bytes_file(world.counts)
    assert sha256["decision_level"] == world.decision[1]
    assert sha256["analysis_config"] == world.repo.sha(CONFIG_PATH)
    assert {"sap", "signal_config", "gate_b_manifest", "gate_c_manifest"} <= set(sha256)
    assert {"python", "numpy", "scipy", "xgboost", "matplotlib"} <= set(made_of)
    text = (analysed.results / "tables.md").read_text("utf-8")
    for value in (world.repo.head(), *sha256.values()):
        assert value in text
    assert "SYNTHETIC" not in text


def test_a_saved_report_is_drawn_again_to_the_byte(analysed, tmp_path):
    folder = tmp_path / "again"
    log = (analysed.folder / "log.jsonl").read_bytes()
    printed = command(
        "render", "--report", analysed.results / "report.json", "--output-dir", folder
    )
    assert set(printed) == RESULTS - {"report.json"}
    for name, sha256 in printed.items():
        assert sha256 == analysed.printed[name] == sha256_bytes_file(folder / name)
    assert (analysed.folder / "log.jsonl").read_bytes() == log
    with pytest.raises(FileExistsError, match="folder in use"):
        command(
            "render",
            "--report",
            analysed.results / "report.json",
            "--output-dir",
            folder,
        )
    other = tmp_path / "other.json"
    other.write_text('{"schema_version": "another-report-v1"}', encoding="utf-8")
    with pytest.raises(ValueError, match="not a report of schema"):
        command("render", "--report", other, "--output-dir", tmp_path / "new")


# ---------------------------------------------------------------------------
# The second count
# ---------------------------------------------------------------------------


def lost(world, tmp_path, monkeypatch, changes) -> tuple[dict, str, Path]:
    """(record, error text, folder) of a run stopped by its second count."""

    def not_reached(*args, **kwargs):
        raise AssertionError("a model was learnt")

    with monkeypatch.context() as patch:
        give_signals(patch, world.inputs, changes)
        patch.setattr(runs, "analyse", not_reached)
        with pytest.raises(CountsMismatchError) as error:
            world.analyze(tmp_path)
    results = tmp_path / "results"
    assert [path.name for path in results.iterdir()] == ["recount_mismatch.json"]
    assert not (tmp_path / "with_data" / "rows.csv").exists()
    text = (results / "recount_mismatch.json").read_text("utf-8")
    assert not names_a_person(text + str(error.value), ids_of(world))
    return json.loads(text), str(error.value), tmp_path


def test_a_row_lost_since_the_count_stops_the_run_before_any_model(
    world, tmp_path, monkeypatch
):
    changes = {("o00000", "return", "Sitting arm lap"): features(None)}
    record, error, folder = lost(world, tmp_path, monkeypatch, changes)
    assert "oscillometric" in error and "auscultatory" not in error
    counted = json.loads(world.counts.read_text("utf-8"))["protocols"]["oscillometric"]
    rows = sum(sum(entry["scored_rows_by_day"]) for entry in counted)
    assert record["protocols"] == {
        "oscillometric": {
            "people_in_counts_file": PEOPLE,
            "people_now": PEOPLE,
            "people_only_in_counts_file": 0,
            "people_only_now": 0,
            "people_with_other_rows_or_fold": 1,
            "rows_in_counts_file": rows,
            "rows_now": rows - 1,
        }
    }
    last = entries_of(folder / "log.jsonl")[-1]
    assert last["event"] == "recount_mismatch"
    record_sha256 = sha256_bytes_file(folder / "results" / "recount_mismatch.json")
    assert last["record_sha256"] == record_sha256

    # What stopped it is told by the run that gets through, the cause by hand.
    cause = {
        "date": "2027-03-20",
        "section": "2",
        "what": "one recording was damaged on disk",
        "reason": "copied again from the archive | same SHA-256 as at the count",
    }
    by_hand = folder / "by_hand.json"
    by_hand.write_text(
        json.dumps({"schema_version": "paper1-deviations-v1", "deviations": [cause]}),
        encoding="utf-8",
    )
    later = {"output_dir": folder / "second", "rows_output": folder / "second.csv"}
    world.analyze(folder, "--deviations", by_hand, **later)
    report = json.loads((folder / "second" / "report.json").read_text("utf-8"))
    assert [row["what"] for row in report["deviations"]] == [
        "an earlier analysis run opened the labels",
        "an earlier analysis run did not find the rows counted",
        cause["what"],
    ]
    assert report["deviations"][-1] == cause
    sha256 = report["provenance"]["sha256"]
    assert sha256["deviations"] == sha256_bytes_file(by_hand)
    table = (folder / "second" / "tables.md").read_text("utf-8")
    assert all(row["what"] in table for row in report["deviations"])


def test_rows_that_change_places_are_not_the_rows_counted(world, tmp_path, monkeypatch):
    """One person loses a row and another gains one: the totals stay the same."""
    assert world.inputs["oscillometric"].people[3].pid == "o00003"  # no PAT later
    changes = {
        ("o00000", "return", "Sitting arm lap"): features(None),
        ("o00003", "return", "Sitting arm lap"): features(),
    }
    record, _, _ = lost(world, tmp_path, monkeypatch, changes)
    found = record["protocols"]["oscillometric"]
    assert found["rows_now"] == found["rows_in_counts_file"]
    assert found["people_with_other_rows_or_fold"] == 2


def test_other_labels_than_those_counted_stop_the_run(world, tmp_path, monkeypatch):
    """A cuff that is not valid any more; its recording is as it was."""

    def changed(record):
        hit = (record.pid, record.phase) == ("a00001", "return")
        return (80.0, 80.0) if hit else (record.sbp, record.dbp)

    monkeypatch.setattr(AnalysisInput, "cuff_of", staticmethod(changed))
    record, _, _ = lost(world, tmp_path, monkeypatch, None)
    assert set(record["protocols"]) == {"auscultatory"}


# ---------------------------------------------------------------------------
# What the decision file allows
# ---------------------------------------------------------------------------


def test_a_lower_level_reaches_the_tests_and_the_intervals(world, tmp_path):
    rejections = {"0.005": 10, "0.01": 25, "0.02": 45, "0.0225": 60}
    size_runs = make_size_runs({**rejections, "0.025": 80}, rejections)
    decision = world.decide(size_runs=size_runs)
    alpha = float(json.loads(decision[0].read_text("utf-8"))["alpha_one_sided"])
    assert alpha < 0.025
    world.analyze(tmp_path, decision=decision)
    report = json.loads((tmp_path / "results" / "report.json").read_text("utf-8"))
    main = report["protocols"]["oscillometric"]["main"]
    assert main["decision"]["alpha_one_sided"] == alpha
    levels = {main["estimates"][o]["theta"]["level"] for o in ("sbp", "dbp")}
    assert levels <= {1 - alpha, 1 - 2 * alpha}


def test_without_a_level_nothing_is_tested_and_the_reason_is_given(world, tmp_path):
    decision = world.decide(stopped="boundary_not_bracketed")
    world.analyze(tmp_path, decision=decision)
    report = json.loads((tmp_path / "results" / "report.json").read_text("utf-8"))
    for result in report["protocols"].values():
        assert result["main"]["decision"] is None
        assert {
            estimate["level"]
            for outcome in result["main"]["estimates"].values()
            for estimate in outcome.values()
        } == {0.95}
    [row] = report["deviations"]
    assert row["what"] == "oscillometric: estimates only, no test and no claim"
    assert row["reason"] == DESCRIBED_ONLY["boundary_not_bracketed"]
    assert row["reason"] in (tmp_path / "results" / "tables.md").read_text("utf-8")


def test_every_reason_of_the_decision_file_has_words():
    assert set(DESCRIBED_ONLY) == {
        *EARLY_STOP_REASON_CODES,
        *POST_SIZE_DESCRIPTIVE_REASONS,
    }


# ---------------------------------------------------------------------------
# Refused before a label is opened
# ---------------------------------------------------------------------------


def test_a_run_that_cannot_end_well_opens_no_label(world, tmp_path):
    """Its files would be overwritten, mixed or name a person; the log says nothing."""
    used = tmp_path / "used"
    used.mkdir()
    (used / "something.txt").write_text("here before", encoding="utf-8")
    rows = tmp_path / "rows.csv"
    rows.write_text("an earlier run", encoding="utf-8")
    named = []
    for who in ("o00007 left", "the file x_a90003_return.tsv of the development group"):
        named.append(tmp_path / f"by_hand_{len(named)}.json")
        row = {"date": "2027-03-20", "section": "2", "what": who, "reason": "x"}
        named[-1].write_text(
            json.dumps({"schema_version": "paper1-deviations-v1", "deviations": [row]}),
            encoding="utf-8",
        )
    results = tmp_path / "results"
    for changes, error, message in (
        ({"output_dir": used}, FileExistsError, "folder in use"),
        ({"rows_output": rows}, FileExistsError, "overwrite"),
        ({"rows_output": results / "rows.csv"}, ValueError, "stay with the data"),
        ({"rows_output": tmp_path / "with_data/report.json"}, ValueError, "a .csv"),
        ({"counts": named[0]}, LockManifestError, "not a counts file"),
        ({"deviations": named[0]}, ValueError, "id of a person"),
        ({"deviations": named[1]}, ValueError, "id of a person"),
        ({"osf_sha256": "0" * 64}, LockManifestError, "OSF"),
        ({"decision_level_sha256": "0" * 64}, LockManifestError, "SHA-256"),
    ):
        with pytest.raises(error, match=message):
            world.analyze(tmp_path, **changes)
        reset_dataset_source()
        assert (tmp_path / "log.jsonl").read_bytes() == world.log.read_bytes()
    assert not list(results.iterdir())  # left empty, so the next run can use it
    assert [path.name for path in used.iterdir()] == ["something.txt"]
    assert rows.read_text("utf-8") == "an earlier run"


@pytest.mark.parametrize(
    "arguments",
    [
        ("count", "--output"),
        ("count", "--log"),
        ("analyze", "--output-dir"),
        ("analyze", "--rows-output"),
        ("analyze", "--log"),
    ],
)
def test_what_holds_labels_or_ids_never_goes_into_the_repository(arguments, capsys):
    name, flag = arguments
    inside = commands.REPO / "tmp" / "new.json"
    with pytest.raises(SystemExit):
        commands.main([name, flag, str(inside)])
    assert "inside a Git repository" in " ".join(capsys.readouterr().err.split())
    assert not inside.exists()


def test_a_report_that_names_a_person_is_not_written(world, tmp_path, monkeypatch):
    one = SimpleNamespace(synthetic=False, report={}, differences=np.zeros((3, 2)))
    monkeypatch.setattr(runs, "analyse", lambda *args: {"oscillometric": one})
    build = runs.build_report

    def leaking(*args, **kwargs):
        return build(*args, **kwargs) | {"note": "largest error: O00010"}

    monkeypatch.setattr(runs, "build_report", leaking)
    with pytest.raises(ValueError, match="nothing was written"):
        world.analyze(tmp_path)
    assert not list((tmp_path / "results").iterdir())
    assert not (tmp_path / "with_data" / "rows.csv").exists()


@pytest.mark.parametrize(
    ("text", "named"),
    [
        ("o00012", True),
        ('{"who": "O00012"}', True),
        ("rows/o00012.initial.tsv", True),
        ("window_o00012_return.tsv", True),
        ("SHA-256 a0o000120f", False),  # inside a longer word
        ("o00013", False),
        ("", False),
    ],
)
def test_an_id_is_found_as_a_word_in_any_case(text, named):
    assert names_a_person(text, {"o00012", "a00012"}) is named


# ---------------------------------------------------------------------------
# Deviations
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "payload",
    [
        {"deviations": []},
        {"schema_version": "paper1-deviations-v2", "deviations": []},
        {"schema_version": "paper1-deviations-v1", "deviations": {}},
        {"schema_version": "paper1-deviations-v1", "deviations": [], "note": "x"},
        *(
            {"schema_version": "paper1-deviations-v1", "deviations": [row]}
            for row in (
                "a text",
                {"date": "2027-03-20", "section": "2", "what": "x"},
                {"date": "20/03/2027", "section": "2", "what": "x", "reason": "y"},
                {"date": "2027-03-20", "section": "2", "what": " ", "reason": "y"},
                {"date": "2027-03-20", "section": 2, "what": "x", "reason": "y"},
                {"date": "2027-03-20", "section": "2", "what": "x\ny", "reason": "z"},
            )
        ),
    ],
)
def test_a_deviations_file_with_anything_else_is_refused(payload, tmp_path):
    path = tmp_path / "deviations.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="paper1-deviations-v1"):
        load_deviations(path)


def test_the_log_gives_one_row_for_each_earlier_run(tmp_path):
    def entry(event, day, phase=None, protocol=None, source="aurora_bp"):
        return {
            "event": event,
            "timestamp_utc": f"2027-03-{day:02d}T03:00:00+00:00",
            "source": source,
            **({"unblind_phase": phase, "protocol": protocol} if phase else {}),
        }

    def opened(day, phase, source="aurora_bp"):
        protocols = ("auscultatory", "oscillometric")
        names = protocols if source == "aurora_bp" else ("cas_bp",)
        return [entry("labels_opened", day, phase, p, source) for p in names]

    log = tmp_path / "log.jsonl"
    assert logged_deviations(log, "aurora_bp") == []  # no log yet

    def rows(*entries):
        lines = [json.dumps(e) + "\n" for e in entries]
        log.write_text("".join(lines), encoding="utf-8")
        return [(r["date"], r["what"]) for r in logged_deviations(log, "aurora_bp")]

    count = opened(1, "unblinded_count")
    assert rows(*count, entry("counts_written", 1)) == []  # as it should be
    analysis = opened(3, "unblinded_analysis")
    assert rows(
        *count,
        *opened(2, "unblinded_count"),
        entry("counts_written", 2),
        *analysis,
        entry("recount_mismatch", 3),
        *opened(4, "unblinded_analysis"),
        entry("analysis_written", 4),
    ) == [
        ("2027-03-01", "an earlier count phase"),
        ("2027-03-03", "an earlier analysis run opened the labels"),
        ("2027-03-04", "an earlier analysis run opened the labels"),
        ("2027-03-03", "an earlier analysis run did not find the rows counted"),
    ]
    # The other dataset has rows of its own.
    assert rows(*count, *opened(5, "unblinded_analysis", "cas_bp")) == []


# ---------------------------------------------------------------------------
# Trial and rehearsal
# ---------------------------------------------------------------------------


def test_trial_makes_every_file_and_says_synthetic(tmp_path):
    """From the signals on, no data file given. So few people get no prediction: the
    tables and figures hold for that as well."""
    folder = tmp_path / "trial"
    printed = command(
        *("trial", "--people", 4, "--seed", 3, "--processes", 1),
        *("--output-dir", folder),
    )
    names = {f"synthetic_{name}" for name in RESULTS | {"rows.csv"}}
    assert set(printed) == {path.name for path in folder.iterdir()} == names
    report = json.loads((folder / "synthetic_report.json").read_text("utf-8"))
    assert report["synthetic"] is True
    assert report["provenance"]["seeds"]["synthetic_people"] == 3
    assert re.match(r"[0-9a-f]{40}", report["provenance"]["git_commit"])
    assert "SYNTHETIC" in (folder / "synthetic_tables.md").read_text("utf-8")
    for protocol, result in report["protocols"].items():
        assert result["flow"]["people"]["outside_development_group"] == 4, protocol
        assert result["main"]["estimates"]["sbp"]["theta"]["n"] == 0


def test_trial_with_enough_people_has_every_estimate(world, tmp_path, monkeypatch):
    """Drawn people stand in for the slow signals."""
    monkeypatch.setattr(runs, "synthetic_input", lambda p, n, seed, _: made_up(p, n))
    runs.run_trial(
        tmp_path / "trial",
        world.config,
        people=60,
        seed=0,
        git_commit="0" * 40,
        config_sha256="1" * 64,
    )
    report = json.loads((tmp_path / "trial/synthetic_report.json").read_text("utf-8"))
    osc, ausc = (report["protocols"][p] for p in AURORA_PROTOCOLS)
    assert osc["main"]["decision"]["alpha_one_sided"] == 0.025
    assert ausc["main"]["decision"] is None
    for result in (osc, ausc):
        for outcome in ("sbp", "dbp"):
            theta = result["main"]["estimates"][outcome]["theta"]
            assert theta["low"] < theta["mean"] < theta["high"]


def test_made_up_people_do_not_depend_on_the_number_of_processes():
    one, two = (synthetic_input("auscultatory", 3, 5, n) for n in (1, 2))
    assert one.people == two.people and one.participants == two.participants
    assert repr(one.features) == repr(two.features)
    # Nor on how many people come after them.
    assert synthetic_input("auscultatory", 2, 5).people == one.people[:2]


# The step of ``paper1_flow`` that stops a person with each planted problem; with the
# others a person is scored all the same.
STOPS = {
    "no_waveform": "no_waveform",
    "no_date_time": "no_date_time",
    "before_baseline": "not_after_baseline",
    "invalid_cuff": "invalid_cuff",
    "unreadable_file": "unreadable_file",
    "broken_time": "bad_timebase",
    "short_file": "short_file",
    "posture_change": "posture_changed",
    "missing_ppg": "bad_ppg_signal",
    "flat_ppg": "no_ppg_features",
    "missing_ecg": "no_pat",
    "noisy_ecg": "no_pat",
    "noisy_ppg": "no_pat",
    "pat_jump": "no_pat",
    "reversed_ecg": "ecg_orientation_differs",
    "no_visit": "no_such_measurement",
    "before_supine": "not_after_supine",
}


@pytest.mark.parametrize("protocol", AURORA_PROTOCOLS)
def test_each_planted_problem_is_counted_at_its_own_step(protocol):
    data = synthetic_input(protocol, len(PROBLEMS), 7)
    for someone, (where, problem) in zip(data.people, PROBLEMS, strict=True):
        alone = replace(data, people=(someone,))
        report = loss_report(alone, main_sets(alone))
        stop = STOPS.get(problem)
        if protocol == "auscultatory" and where == "first":
            stop = None  # the next candidate takes its place
        elif protocol == "oscillometric" and problem == "before_supine":
            stop = None  # a rule of the other protocol
        before = {} if where == "return" or stop is None else {stop: 1}
        after = {} if before or stop is None else {stop: 1}
        assert report["no_baseline"] == before, (where, problem)
        assert report["no_scored_row"] == after, (where, problem)


def test_rehearsal_keeps_nothing_but_the_name_of_an_error(world, monkeypatch, tmp_path):
    data = world.inputs["oscillometric"]
    monkeypatch.chdir(tmp_path)
    assert rehearse_analysis(data, world.config) is None
    assert not list(tmp_path.iterdir())

    def broken(*args):
        raise ZeroDivisionError("the row of o00012, SBP 131")

    monkeypatch.setitem(runs.FIGURES, "flow", broken)
    assert rehearse_analysis(data, world.config) == "ZeroDivisionError"


def test_labels_that_are_not_made_up_are_not_rehearsed(world):
    real = replace(world.inputs["oscillometric"], synthetic=False)
    with pytest.raises(BlindingViolationError, match="synthetic"):
        rehearse_analysis(real, world.config)
