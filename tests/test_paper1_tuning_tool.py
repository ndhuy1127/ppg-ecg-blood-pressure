"""Commands of the tuning procedure (scripts/paper1_tuning_tool.py; SAP paper 1
section 5).

SYNTHETIC: a made-up folder laid out like Aurora-BP with one person of each protocol in
the tuning half, in the holdout half and among the scored people. The marks and the
joint review are simulated from the known beats.
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
from types import SimpleNamespace
import zipfile

import pytest

import software.data_io.aurora_bp as aurora_mod
from software.data_io.aurora_bp import format_dev_pid_list
import software.data_io.paper1_guard as guard_mod
from software.data_io.paper1_guard import (
    BlindingViolationError,
    LockManifestError,
    load_signal_config,
    sha256_bytes_file,
)
from software.evaluation import paper1_tuning as tuning
from scripts import paper1_tuning_tool as tool
from tests.aurora_bp_fixture import assert_no_forbidden_text
from tests.paper1_lock_fixture import CONFIG_PATH, LockedRepo

PAIRS = {
    "oscillometric": ("Sitting arm lap", "Sitting arm lap"),
    "auscultatory": ("Seated calibration 1", "Temporal seated challenge 1"),
}
GROUPS = ("tuning", "holdout", "scored")


def _waveform_text(recording) -> str:
    columns = zip(
        recording.t.tolist(),
        recording.ekg.tolist(),
        recording.optical.tolist(),
        strict=True,
    )
    return "t\tekg\toptical\tpressure\taccel_x\taccel_y\taccel_z\n" + "".join(
        f"{t:.3f}\t{ekg:.6f}\t{ppg:.6f}\tFORBIDDEN_PRESSURE_444\t0\t0\t1\n"
        for t, ekg, ppg in columns
    )


@pytest.fixture(scope="module")
def aurora(tmp_path_factory):
    root = tmp_path_factory.mktemp("tuning")
    data = root / "aurora"
    data.mkdir()
    truth, registered, lists = {}, {}, {}
    for protocol, names in PAIRS.items():
        rows = [
            "pid\tphase\tmeasurement\tdate_time\tsbp\tdbp\tduration\toptical_quality"
            "\twaveform_file_path\twaveforms_generated"
        ]
        with zipfile.ZipFile(data / f"measurements_{protocol}.zip", "w") as archive:
            for i, group in enumerate(GROUPS, start=1):
                pid = f"{protocol[0]}0000{i}"
                for day, (phase, name) in enumerate(
                    zip(("initial", "return"), names), start=1
                ):
                    recording, r_times, rises = tuning.make_synthetic_tuning_recording(
                        pid=pid,
                        phase=phase,
                        protocol=protocol,
                        measurement=name,
                        duration_s=111.0,
                        hr_bpm=60.0 + 4.0 * i,
                    )
                    truth[recording.recording_key] = (r_times, rises)
                    member = f"measurements_{protocol}/{pid}/{pid}.{phase}.{name}.tsv"
                    archive.writestr(
                        member,
                        "SCORED_PERSON_SIGNAL"
                        if group == "scored"
                        else _waveform_text(recording),
                    )
                    rows.append(
                        f"{pid}\t{phase}\t{name}\t2018-01-0{day} 09:00:00"
                        "\tFORBIDDEN_SBP_991\tFORBIDDEN_DBP_882"
                        f"\tFORBIDDEN_DUR_NONDEV_555\t0.9\t{member}\t1"
                    )
        (data / f"measurements_{protocol}.tsv").write_text(
            "\n".join(rows) + "\n", encoding="utf-8"
        )
        registered[protocol] = {}
        for part, people in (("full", (1, 2)), ("tuning", (1,)), ("holdout", (2,))):
            path = root / f"{protocol}_{part}.txt"
            path.write_bytes(
                format_dev_pid_list(f"{protocol[0]}0000{i}" for i in people)
            )
            registered[protocol][part] = sha256_bytes_file(path)
            lists[protocol, part] = str(path)

    repo = LockedRepo(root / "locks")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(aurora_mod, "REGISTERED_DEV_LIST_SHA256", registered)
        patch.setattr(tool, "REGISTERED_DEV_LIST_SHA256", registered)
        patch.setattr(guard_mod, "_repo_root", lambda: repo.repo)
        yield SimpleNamespace(
            data=data, lists=lists, truth=truth, gate_b=repo.gate_b(), root=root
        )


def _arguments(aurora, folder, *, lists=None, gate_b=None):
    path, sha256 = gate_b or aurora.gate_b
    return [
        *("--folder", str(folder), "--dataset-dir", str(aurora.data)),
        *("--gate-b-manifest", str(path), "--gate-b-sha256", sha256),
        *("--dev-lists", *(lists or aurora.lists.values())),
    ]


def _no_signals(*args):
    raise AssertionError("a signal was about to be read")


def _refused_with_an_edited_reference(folder, signals, monkeypatch):
    """The holdout half stays shut while the tuning reference is not the one its label
    and review files give; every command that opens signals passes the same door."""
    path = folder / "reference_tuning.json"
    kept = path.read_bytes()
    data = json.loads(kept)
    data["recordings"]["o00001.initial.Sitting arm lap"]["beats"].pop()
    with monkeypatch.context() as patch:
        patch.setattr(tool, "AuroraBPReader", _no_signals)
        for text in (json.dumps(data), "{}"):
            path.write_text(text, encoding="utf-8")
            with pytest.raises(tuning.MarkingFileError, match="review files give"):
                tool.main(["mark", "--split", "holdout", *signals])
    path.write_bytes(kept)


def test_the_commands_go_from_the_dataset_to_the_signal_configuration(
    aurora, tmp_path, capsys, monkeypatch
):
    folder = tmp_path / "run"
    signals = _arguments(aurora, folder)

    def run(command, *arguments):
        assert tool.main([command, *arguments]) == 0
        return json.loads(capsys.readouterr().out)

    with pytest.raises(tuning.MarkingFileError, match="tuning half comes first"):
        tool.main(["mark", "--split", "holdout", *signals])

    references = []
    for i, split in enumerate(tuning.SPLITS, start=1):
        part = ("--split", split)
        marked = run("mark", *part, *signals)
        assert marked["recordings"] == {"auscultatory": 2, "oscillometric": 2}
        sample = tuning.load_sample_file(folder / f"sample_{split}.json")
        assert marked["sample_sha256"] == sample.sha256
        assert {entry.pid for entry in sample.entries} == {f"a0000{i}", f"o0000{i}"}

        tool.simulate_marking(folder, sample, aurora.truth)
        review = run("review", *part, *signals)
        assert set(review["labels_sha256"]) == set(tool.ANNOTATORS)
        assert review["r_to_review"] == 1  # the R the second person missed
        tool.simulate_review(folder, split)
        locked = run("reference", *part, "--folder", str(folder))
        references.append(locked["reference_sha256"])
        with pytest.raises(FileExistsError):
            tool.main(["reference", *part, "--folder", str(folder)])
        if split == "tuning":
            _refused_with_an_edited_reference(folder, signals, monkeypatch)
    with pytest.raises(FileExistsError):
        tool.main(["mark", "--split", "tuning", *signals])

    with monkeypatch.context() as patch:
        patch.setattr(tool, "read_part", _no_signals)
        with pytest.raises(tuning.MarkingFileError, match="not the locked one"):
            tool.main(["select", *signals, "--reference-sha256", *reversed(references)])
    selected = run("select", *signals, "--reference-sha256", *references)
    # One person cannot meet criteria 2 and 3; the files are written all the same.
    assert selected["technical_acceptance"] == "no_tuning_candidate_passed"
    _, config = load_signal_config(
        folder / "signal_config.json",
        expected_sha256=selected["signal_config_sha256"],
        dataset="aurora_bp",
    )
    assert config.technical_acceptance == selected["technical_acceptance"]

    written = {path.name: path.read_text("utf-8") for path in folder.iterdir()}
    assert len(written) == 2 * 8 + 2
    for text in written.values():
        assert_no_forbidden_text(text)
        assert "00003" not in text and "SCORED" not in text


def test_another_folder_does_not_give_a_second_check_of_the_holdout_half(
    aurora, tmp_path, capsys, monkeypatch
):
    # With one person in each half, one is enough here; the locked config says ten.
    monkeypatch.setattr(tuning, "MIN_SUBJECTS", 1)
    monkeypatch.setattr(tool, "check_analysis_config", lambda config: None)
    lists = [shutil.copy(path, tmp_path) for path in aurora.lists.values()]

    def run(folder, careless):
        signals = _arguments(aurora, folder, lists=lists)
        references = []
        for split in tuning.SPLITS:
            tool.main(["mark", "--split", split, *signals])
            sample = tuning.load_sample_file(folder / f"sample_{split}.json")
            tool.simulate_marking(folder, sample, aurora.truth)
            decision = "not_r" if careless and split == "tuning" else "r"
            _review_all(folder, split, decision)
            references.append(tool.lock_reference(folder, split).sha256)
        capsys.readouterr()
        tool.main(["select", *signals, "--reference-sha256", *references])
        return json.loads(capsys.readouterr().out)

    first = run(tmp_path / "first", careless=False)
    assert first["technical_acceptance"] == "passed"
    trace = tmp_path / tool.HOLDOUT_TRACE
    assert trace.parent == Path(lists[0]).parent and trace.is_file()
    with pytest.raises(tuning.MarkingFileError, match="checked once"):
        run(tmp_path / "second", careless=True)


def _review_all(folder, split, decision):
    marks = tool.load_marks(folder, split)
    tuning.write_review_file(
        folder / tool.REVIEW.format(split=split),
        *marks,
        {
            key: [
                tuning.ReviewDecision(
                    r.r_time_s, decision, r.r_time_s if decision == "r" else None
                )
                for r in items
            ]
            for key, items in tuning.flagged_for_review(*marks).items()
        },
    )


def test_a_half_is_found_by_its_registered_hash_only(aurora, tmp_path):
    lists = [
        path for (_, part), path in aurora.lists.items() if part in ("full", "holdout")
    ]
    with pytest.raises(BlindingViolationError, match="registered tuning list"):
        tool.main(
            ["mark", "--split", "tuning", *_arguments(aurora, tmp_path, lists=lists)]
        )


def test_signals_open_only_under_the_locked_rules(aurora, tmp_path, monkeypatch):
    path, sha256 = aurora.gate_b
    wrong = _arguments(aurora, tmp_path / "run", gate_b=(path, "0" * 64))
    with pytest.raises(LockManifestError):
        tool.main(["mark", "--split", "tuning", *wrong])

    repo = LockedRepo(tmp_path / "locks")
    config = json.loads((repo.repo / CONFIG_PATH).read_text("utf-8"))
    config["seeds"]["tune"] += 1
    repo.write(CONFIG_PATH, json.dumps(config, ensure_ascii=False))
    repo.sap_commit = repo.commit("lock a config with another seed")
    monkeypatch.setattr(guard_mod, "_repo_root", lambda: repo.repo)
    other = _arguments(aurora, tmp_path / "run", gate_b=repo.gate_b())
    with pytest.raises(LockManifestError, match="seeds.tune"):
        tool.main(["mark", "--split", "tuning", *other])
    assert not (tmp_path / "run").exists()


def test_the_folder_of_a_real_run_lies_outside_git(capsys):
    inside = tool.REPO / "tmp" / "run"
    with pytest.raises(SystemExit):
        tool.main(["reference", "--split", "tuning", "--folder", str(inside)])
    assert "inside a Git repository" in " ".join(capsys.readouterr().err.split())


def test_synthetic_demo_writes_every_file_and_never_overwrites(tmp_path, capsys):
    out = tmp_path / "demo"
    argv = ["synthetic-demo", "--output-dir", str(out)]
    argv += ["--n-subjects", "1", "--n-boot", "5"]
    assert tool.main(argv) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["technical_acceptance"] == "no_tuning_candidate_passed"
    assert summary["flagged_r"] == {"tuning": 1, "holdout": 1}
    per_part = [
        "sample_{}.json",
        "marking_{}_annotator_a.html",
        "marking_{}_annotator_b.html",
        "paper1_nhan_{}_annotator_a.json",
        "paper1_nhan_{}_annotator_b.json",
        "review_{}.html",
        "paper1_xem_lai_{}_chung.json",
        "reference_{}.json",
    ]
    assert {path.name for path in out.iterdir()} == {
        "signal_config.json",
        "tuning_log.json",
        *(name.format(split) for name in per_part for split in tuning.SPLITS),
    }
    with pytest.raises(FileExistsError):
        tool.main(argv)
