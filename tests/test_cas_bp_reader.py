"""Frame of the CAS-BP reader: folders, blinding, signals of the development group.

The folder is made up from the public description of the format. Cuff cells hold words,
so any of them that gets out is seen.
"""

from __future__ import annotations

import hashlib
import itertools
import json

import numpy as np
import pytest

from software.data_io import cas_bp
from software.data_io.aurora_bp import draw_dev_pids, format_dev_pid_list
from software.data_io.cas_bp import (
    LABEL_FILE,
    PRESSURE_WAVE_FILE,
    SIGNAL_FILE,
    CasBPFormatError,
    CasBPReader,
    SessionRecord,
    inventory_cas_bp,
    label_file_shapes,
    scan_structure,
    shared_cuff_pairs,
    time_step_summary,
)
from software.data_io.paper1_guard import (
    AccessStage,
    BlindingViolationError,
    DatasetSourceConflictError,
    claim_dataset_source,
    cuff_pairs_ok,
    reset_dataset_source,
)

DESC_HEADER = "AGE,HEIGHT,WEIGHT,GENDER,HYPERTENSION,SBPpre,DBPpre,SBPpost,DBPpost"
DESC_ROW = "31,170,60,M,0,FORBIDDEN_A,FORBIDDEN_B,FORBIDDEN_C,FORBIDDEN_D"
SIGNAL_HEADER = "DIFFERENTIAL_TIME,ECG,PPGCIR,PPGCR,PPGCY,PPGCB"
DEV = "BA2001"
OTHER = "BA2002"


@pytest.fixture(autouse=True)
def one_source():
    reset_dataset_source()
    yield
    reset_dataset_source()


def signal_text(offset=0.0, n=5):
    rows = (
        ",".join(str(value) for value in (i / 1000, offset + i, 10 + i, 20, 30, 40))
        for i in range(n)
    )
    return "\n".join([SIGNAL_HEADER, *rows]) + "\n"


def add_session(root, pid, day, session, signal=None, desc=None):
    folder = root / pid / f"{pid}_{day}_{session}"
    folder.mkdir(parents=True)
    (folder / SIGNAL_FILE).write_text(signal or signal_text(day * 10 + session))
    (folder / LABEL_FILE).write_text(desc or f"{DESC_HEADER}\n{DESC_ROW}\n")
    # Not text at all: whoever parses the pressure wave fails.
    (folder / PRESSURE_WAVE_FILE).write_bytes(b"\xff\xfeFORBIDDEN_WAVE")
    return folder


@pytest.fixture
def dataset(tmp_path):
    root = tmp_path / "cas_bp"
    for pid in (DEV, OTHER):
        for day, session in itertools.product((1, 2, 3, 4), (1, 2, 3)):
            if (pid, day, session) != (OTHER, 3, 2):  # one session never took place
                add_session(root, pid, day, session)
    return root


@pytest.fixture
def dev_list(tmp_path, monkeypatch):
    path = tmp_path / "dev.txt"
    path.write_bytes(format_dev_pid_list([DEV]))
    sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
    monkeypatch.setitem(cas_bp.REGISTERED_DEV_LIST_SHA256, "full", sha256)
    return path


def refused(error, call, *args, match=None):
    with pytest.raises(error, match=match) as caught:
        call(*args)
    exc = caught.value
    assert "FORBIDDEN" not in str(exc)
    # The text of a cell must not travel with the exception either.
    assert exc.__context__ is None and exc.__cause__ is None
    return exc


def test_people_days_and_sessions_come_from_the_folders(dataset):
    catalog = scan_structure(dataset)
    assert catalog.pids == (DEV, OTHER)
    assert len(catalog.sessions) == 23
    assert catalog.sessions == tuple(sorted(catalog.sessions))
    assert SessionRecord(OTHER, 3, 2) not in catalog.sessions
    assert [SessionRecord(DEV, d, 1).day for d in (1, 2, 3, 4)] == [0, 7, 14, 21]
    assert dict(catalog.label_files) == {"dataset": 0, "person": 0, "session": 23}
    assert dict(catalog.issues) == {}
    # The list of the development group can be drawn from the folders alone.
    assert set(draw_dev_pids(catalog.pids, seed=20261208)) <= set(catalog.pids)


def test_what_does_not_fit_the_description_is_counted(dataset):
    (dataset / "README.txt").write_text("x")
    (dataset / DEV / f"{DEV}_5_1").mkdir()
    (dataset / DEV / f"{OTHER}_1_1").mkdir()
    (dataset / DEV / LABEL_FILE).write_text(f"{DESC_HEADER}\n")
    (dataset / "BA2003").mkdir()
    (dataset / OTHER / f"{OTHER}_1_1" / SIGNAL_FILE).unlink()
    (dataset / OTHER / f"{OTHER}_1_2" / "extra.csv").write_text("x")
    catalog = scan_structure(dataset)
    assert dict(catalog.issues) == {
        "no_signal_file": 1,
        "person_without_session": 1,
        "session_of_another_person": 1,
        "unexpected_name": 3,
    }
    assert dict(catalog.label_files) == {"dataset": 0, "person": 1, "session": 23}
    assert "BA2003" in catalog.pids
    assert SessionRecord(OTHER, 1, 1) not in catalog.sessions


def test_only_header_and_row_number_leave_a_label_file(dataset):
    add_session(dataset, "BA2003", 1, 1, desc=f"{DESC_HEADER}\n{DESC_ROW}\n\n" * 1)
    shapes = label_file_shapes(dataset)
    assert shapes == {(tuple(DESC_HEADER.split(",")), 1): 24}
    assert "FORBIDDEN" not in repr(shapes) + repr(scan_structure(dataset))


@pytest.mark.parametrize(
    "first_line", ("31,170,120.5", "AGE,120/80", "AGE,nan", "AGE,", "AGE,AGE")
)
def test_a_label_file_without_header_does_not_show_its_values(dataset, first_line):
    path = dataset / DEV / f"{DEV}_1_1" / LABEL_FILE
    path.write_text(f"{first_line}\n{DESC_ROW}\n")
    exc = refused(CasBPFormatError, label_file_shapes, dataset)
    assert not any(cell in str(exc) for cell in ("120", "nan", "31"))
    path.write_bytes(b"FORBIDDEN\xff\n")
    refused(CasBPFormatError, label_file_shapes, dataset, match="not UTF-8")


def test_the_inventory_cannot_tell_two_label_files_apart(dataset):
    first = inventory_cas_bp(dataset)
    text = json.dumps(first)
    assert LABEL_FILE not in text and "FORBIDDEN" not in text
    assert first["label_files"]["count"] == 23
    signal = dataset / DEV / f"{DEV}_1_1" / SIGNAL_FILE
    entry = first["files"][signal.relative_to(dataset).as_posix()]
    assert entry["sha256"] == hashlib.sha256(signal.read_bytes()).hexdigest()

    # One reading changes: seen in the common digest, and nowhere else.
    path = dataset / OTHER / f"{OTHER}_2_1" / LABEL_FILE
    path.write_text(f"{DESC_HEADER}\n{DESC_ROW}0\n")
    second = inventory_cas_bp(dataset)
    assert second["files"] == first["files"]
    assert second["label_files"] != first["label_files"]


def test_signals_open_for_the_development_group_only(dataset, dev_list):
    reader = CasBPReader(dataset, dev_list_path=dev_list)
    signals = reader.read_signals(SessionRecord(DEV, 4, 2))
    np.testing.assert_array_equal(signals.ecg, 42 + np.arange(5))
    np.testing.assert_array_equal(signals.ppg["infrared"], 10 + np.arange(5))
    assert [signals.ppg[c][0] for c in ("red", "yellow", "blue")] == [20, 30, 40]
    assert time_step_summary(signals.t)["median"] == pytest.approx(0.001)
    assert "FORBIDDEN" not in repr(signals) + repr(vars(reader))

    refused(BlindingViolationError, reader.read_signals, SessionRecord(OTHER, 1, 1))
    refused(ValueError, reader.read_signals, SessionRecord(DEV, 1, 4))
    # The structure alone needs no list, and opens no signal.
    blind = CasBPReader(dataset)
    refused(BlindingViolationError, blind.read_signals, SessionRecord(DEV, 1, 1))


def test_no_signal_opens_before_a_list_is_registered(dataset, tmp_path):
    assert cas_bp.REGISTERED_DEV_LIST_SHA256 == {}
    path = tmp_path / "own_list.txt"
    path.write_bytes(format_dev_pid_list([DEV]))
    with pytest.raises(BlindingViolationError, match="not a registered one"):
        CasBPReader(dataset, dev_list_path=path)


def test_a_registered_list_that_names_nobody_here_is_refused(dataset, dev_list):
    for session in (dataset / DEV).iterdir():
        for file in session.iterdir():
            file.unlink()
        session.rmdir()
    (dataset / DEV).rmdir()
    with pytest.raises(BlindingViolationError, match="not in the folder"):
        CasBPReader(dataset, dev_list_path=dev_list)


@pytest.mark.parametrize(
    "stage", [stage for stage in AccessStage if stage != AccessStage.PRE_GATE_B]
)
def test_no_later_stage_exists_yet(dataset, stage):
    with pytest.raises(BlindingViolationError, match="labels stay closed"):
        CasBPReader(dataset, stage=stage)


def test_the_reader_cannot_be_changed_after_its_setup(dataset, dev_list):
    reader = CasBPReader(dataset)
    for change in (
        lambda: setattr(reader, "dev_pids", frozenset({OTHER})),
        lambda: setattr(reader, "stage", AccessStage.UNBLINDED_ANALYSIS),
        lambda: delattr(reader, "stage"),
        lambda: reader.__init__(dataset, dev_list_path=dev_list),
    ):
        with pytest.raises(AttributeError):
            change()
    assert reader.dev_pids == frozenset()
    assert reader.stage is AccessStage.PRE_GATE_B


def test_one_process_reads_one_dataset(dataset):
    claim_dataset_source("aurora_bp")
    with pytest.raises(DatasetSourceConflictError):
        CasBPReader(dataset)


@pytest.mark.parametrize(
    ("text", "match"),
    (
        (signal_text().replace("PPGCB", "OTHER"), "missing columns"),
        (signal_text() + "0.005,FORBIDDEN,1,2,3,4\n", "not a number"),
        (signal_text() + "0.005,,1,2,3,4\n", "not a number"),
        (signal_text() + "0.005,nan,1,2,3,4\n", "ECG has a value not finite"),
        (signal_text() + "0.005,1,2,3,4,5,FORBIDDEN\n", "another number of cells"),
        (SIGNAL_HEADER + "\n", "no sample"),
        ("0.0,1,2,3,4,5\n", "not a header"),
    ),
)
def test_a_broken_signal_file_is_refused_without_its_values(
    dataset, dev_list, text, match
):
    path = dataset / DEV / f"{DEV}_1_1" / SIGNAL_FILE
    path.write_text(text)
    reader = CasBPReader(dataset, dev_list_path=dev_list)
    record = SessionRecord(DEV, 1, 1)
    refused(CasBPFormatError, reader.read_signals, record, match=match)


def test_shared_cuffs_join_sessions_that_follow_each_other():
    # Session 2 dropped: 1 and 3 have no reading in common. Sessions 2, 3 left: rows 1, 2.
    assert shared_cuff_pairs([[1, 2, 3], [1, 3], [2, 3]]) == [
        [0, 1, 2],
        [0, 2, 3],
        [2, 1, 2],
    ]
    subsets = [
        list(chosen)
        for n in range(4)
        for chosen in itertools.combinations((1, 2, 3), n)
    ]
    for days in itertools.product(subsets, repeat=3):
        pairs = shared_cuff_pairs(days)
        assert cuff_pairs_ok(pairs, [len(day) for day in days])
        # Back to the session numbers: exactly the neighbours that are both left.
        assert [(d, days[d][i - 1], days[d][j - 1]) for d, i, j in pairs] == [
            (d, k, k + 1) for d in range(3) for k in (1, 2) if {k, k + 1} <= {*days[d]}
        ]
    for wrong in ([[1], [2]], [[2, 1], [], []], [[1, 1], [], []], [[4], [], []]):
        with pytest.raises(ValueError):
            shared_cuff_pairs(wrong)


def test_time_steps_show_the_unit_and_the_faults():
    summary = time_step_summary(np.array([0.0, 1.0, 2.0, 2.0, 4.0]))
    assert summary == {"median": 1.0, "min": 0.0, "max": 2.0, "n_not_increasing": 1}
    for wrong in ([0.0], [0.0, np.nan]):
        with pytest.raises(ValueError):
            time_step_summary(np.array(wrong))
