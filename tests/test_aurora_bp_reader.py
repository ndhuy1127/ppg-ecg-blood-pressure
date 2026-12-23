"""Tests for the blinded Aurora-BP reader and its SHA-256 inventory.

Covers SAP paper 1 sections 2, 3.1, 3.2, 5 and 6 (updated 2026-12-23):
- synthetic forbidden values (BP, observer columns, pressure_quality, non-dev
  duration, waveform pressure, features.tsv rows, participants.tsv rows),
  including malformed rows, tab-scan allowlist extraction (never slicing
  forbidden columns), and clean exception messages/chains/logs;
- registered dev-list SHA-256 enforcement (no raw dev_pids, no unregistered
  file even with self-matching hash) and immutable ``stage`` attribute;
- subject-ID blocking for out-of-dev participants across all three access stages;
- non-dev structural waveform integrity check (never parses signal values to
  floats) and ``features.tsv`` missing-header rejection;
- direct streaming from ZIP archives with zero disk extraction;
- the Gate B -> C dry run: the locked pipeline itself, counts by fixed words only;
- the count phase and the analysis phase on complete synthetic recordings: log
  entry on disk before the first label, labels of the development group never
  parsed, one selection of rows shared with the dry run;
- process-level single-source guard blocking a second dataset in one process.

The locks themselves (manifests, amendments, release record, decision file) are
tested in ``test_paper1_guard.py``.
"""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import zipfile

import numpy as np
import pytest

import software.data_io.aurora_bp as aurora_mod
from software.data_io.aurora_bp import (
    SEED_OUTER,
    AuroraBPFormatError,
    AuroraBPReader,
    InventoryError,
    MeasurementRecord,
    ParticipantRecord,
    VisitRecord,
    _split_checked_row,
    draw_dev_pids,
    format_dev_pid_list,
    inspect_features_header_file,
    inventory_aurora_bp,
    is_extreme_cuff,
    is_valid_cuff,
    load_dev_pid_list,
    primary_candidates,
    row_exclusion,
    run_aurora_unblinded_count,
    select_scored_rows,
)
import software.data_io.paper1_guard as guard_mod
from software.data_io.paper1_guard import (
    UNBLIND_LOG_SCHEMA,
    UNMASK_COUNTS_SCHEMA,
    AccessStage,
    BlindingViolationError,
    DatasetSourceConflictError,
    LockManifestError,
    active_dataset_source,
    claim_dataset_source,
    reset_dataset_source,
    sha256_bytes_file,
)
from software.evaluation.paper1_models import outer_folds as model_outer_folds
from tests.paper1_lock_fixture import CONFIG_PATH, LockedRepo


FORBIDDEN_SENTINELS = (
    "FORBIDDEN_SBP_991",
    "FORBIDDEN_DBP_882",
    "FORBIDDEN_OBS_773",
    "FORBIDDEN_PQ_664",
    "FORBIDDEN_DUR_NONDEV_555",
    "FORBIDDEN_PRESSURE_444",
    "FORBIDDEN_FEAT_333",
    "FORBIDDEN_PARTICIPANT_222",
)


@pytest.fixture(autouse=True)
def _reset_single_source_guard():
    reset_dataset_source()
    yield
    reset_dataset_source()


def _waveform_tsv(
    n_samples: int = 20,
    fs_hz: float = 500.0,
    *,
    pressure_token: str = "FORBIDDEN_PRESSURE_444",
    ekg_offset: float = 0.0,
) -> str:
    header = "t\tekg\toptical\tpressure\taccel_x\taccel_y\taccel_z"
    lines = [header]
    for i in range(n_samples):
        t = i / fs_hz
        lines.append(
            f"{t:.6f}\t{0.5 + ekg_offset + 0.01 * i:.5f}\t{100.0 + i:.3f}\t"
            f"{pressure_token}\t0.01\t-0.02\t0.98"
        )
    return "\n".join(lines) + "\n"


def _full_physiological_waveform_tsv(
    *,
    duration_s: float = 112.0,
    fs_hz: float = 500.0,
    hr_bpm: float = 75.0,
    pat_ms: float = 200.0,
    pressure_token: str = "FORBIDDEN_PRESSURE_444",
) -> str:
    """Realistic 112 s synthetic 500 Hz waveform that passes P1-P13 full pipeline."""
    n = int(round(duration_s * fs_hz))
    t = np.arange(n, dtype=np.float64) / fs_hz
    rr_s = 60.0 / hr_bpm
    r_times = np.arange(0.5, duration_s - 0.5, rr_s)
    ecg = np.zeros(n, dtype=np.float64)
    ppg = np.zeros(n, dtype=np.float64)
    rise_s, fall_s = 0.120, 0.420
    for r_t in r_times:
        dt = t - r_t
        m = np.abs(dt) < 0.08
        d = dt[m]
        ecg[m] += 1.2 * np.exp(-0.5 * (d / 0.008) ** 2) - 0.2 * np.exp(
            -0.5 * ((d - 0.022) / 0.010) ** 2
        )
        u = t - (r_t + pat_ms / 1000.0)
        up = (u >= 0.0) & (u <= rise_s)
        dn = (u > rise_s) & (u <= rise_s + fall_s)
        ppg[up] += 0.5 * (1.0 - np.cos(np.pi * u[up] / rise_s))
        ppg[dn] += 0.5 * (1.0 + np.cos(np.pi * (u[dn] - rise_s) / fall_s))
    header = "t\tekg\toptical\tpressure\taccel_x\taccel_y\taccel_z"
    rows = [header]
    for i in range(n):
        rows.append(
            f"{t[i]:.6f}\t{ecg[i]:.5f}\t{ppg[i]:.5f}\t{pressure_token}\t0.0\t0.0\t1.0"
        )
    return "\n".join(rows) + "\n"


def _register_dev_lists(monkeypatch, osc_sha: str, ausc_sha: str) -> None:
    monkeypatch.setattr(
        aurora_mod,
        "REGISTERED_DEV_LIST_SHA256",
        {
            "oscillometric": frozenset({osc_sha}),
            "auscultatory": frozenset({ausc_sha}),
        },
    )
    monkeypatch.setattr(
        aurora_mod,
        "FULL_DEV_LIST_SHA256",
        {"oscillometric": osc_sha, "auscultatory": ausc_sha},
    )


def _build_synthetic_aurora_dir(
    root: Path,
    monkeypatch,
    *,
    numeric_bp: bool = False,
    protocol: str = "oscillometric",
    full_waveforms: bool = False,
) -> dict:
    """Create a synthetic Aurora-BP directory with forbidden sentinels embedded.

    The cuffs of the development group are never read, so they are sentinels even
    with ``numeric_bp``. ``full_waveforms`` gives 112 s recordings and a fourth person
    whose return file holds text where a number belongs.
    """
    root.mkdir(parents=True, exist_ok=True)
    prefix = "o" if protocol == "oscillometric" else "a"
    pid_dev = f"{prefix}00001"
    pid_eval_1 = f"{prefix}00002"
    pid_eval_2 = f"{prefix}00003"

    (root / "DataUseAgreement_AuroraBPStudyData.pdf").write_bytes(
        b"%PDF-1.4 synthetic\n"
    )
    (root / "README.md").write_text("# Synthetic Aurora-BP fixture\n", encoding="utf-8")
    (root / "participants.tsv").write_text(
        "pid\tage\tgender\n"
        f"{pid_dev}\tFORBIDDEN_PARTICIPANT_222\tF\n"
        f"{pid_eval_1}\tFORBIDDEN_PARTICIPANT_222\tM\n"
        f"{pid_eval_2}\tFORBIDDEN_PARTICIPANT_222\tF\n",
        encoding="utf-8",
    )
    (root / "features.tsv").write_text(
        "pid\tphase\tmeasurement\trPAT\tdelta_sbp\n"
        f"{pid_eval_1}\treturn\tSitting arm lap\tFORBIDDEN_FEAT_333\tFORBIDDEN_FEAT_333\n",
        encoding="utf-8",
    )

    sbp_dev, dbp_dev = "FORBIDDEN_SBP_991", "FORBIDDEN_DBP_882"
    sbp_1 = "124.5" if numeric_bp else "FORBIDDEN_SBP_991"
    dbp_1 = "81.0" if numeric_bp else "FORBIDDEN_DBP_882"
    sbp_2_bad = "70.0" if numeric_bp else "FORBIDDEN_SBP_991"
    dbp_2_bad = "90.0" if numeric_bp else "FORBIDDEN_DBP_882"  # SBP < DBP invalid
    sbp_2_ext = "270.0" if numeric_bp else "FORBIDDEN_SBP_991"
    dbp_2_ext = "110.0" if numeric_bp else "FORBIDDEN_DBP_882"

    wf_dev_init = (
        f"measurements_{protocol}/{pid_dev}/{pid_dev}.initial.Sitting arm lap.tsv"
    )
    wf_dev_ret = (
        f"measurements_{protocol}/{pid_dev}/{pid_dev}.return.Sitting arm lap.tsv"
    )
    wf_e1_init = (
        f"measurements_{protocol}/{pid_eval_1}/{pid_eval_1}.initial.Sitting arm lap.tsv"
    )
    wf_e1_ret = (
        f"measurements_{protocol}/{pid_eval_1}/{pid_eval_1}.return.Sitting arm lap.tsv"
    )
    wf_e2_init = (
        f"measurements_{protocol}/{pid_eval_2}/{pid_eval_2}.initial.Sitting arm lap.tsv"
    )
    wf_e2_ret = (
        f"measurements_{protocol}/{pid_eval_2}/{pid_eval_2}.return.Sitting arm lap.tsv"
    )

    header = (
        "pid\tphase\tmeasurement\tdate_time\tsbp\tdbp\tobserver1_sbp\t"
        "duration\tpressure_quality\toptical_quality\twaveform_file_path\twaveforms_generated"
    )
    e1_ret_dt = "2018-01-02 10:00:00" if full_waveforms else ""
    rows = [
        header,
        f"{pid_eval_2}\tinitial\tSitting arm lap\t2018-01-01 09:00:00\t{sbp_2_bad}\t{dbp_2_bad}\tFORBIDDEN_OBS_773\tFORBIDDEN_DUR_NONDEV_555\tFORBIDDEN_PQ_664\t0.82\t{wf_e2_init}\t1",
        f"{pid_eval_2}\treturn\tSitting arm lap\t2018-01-02 10:30:00\t{sbp_2_ext}\t{dbp_2_ext}\tFORBIDDEN_OBS_773\tFORBIDDEN_DUR_NONDEV_555\tFORBIDDEN_PQ_664\t0.91\t{wf_e2_ret}\t1",
        f"{pid_dev}\tinitial\tSitting arm lap\t2018-01-01 08:00:00\t{sbp_dev}\t{dbp_dev}\tFORBIDDEN_OBS_773\t42.5\tFORBIDDEN_PQ_664\t0.88\t{wf_dev_init}\t1",
        f"{pid_dev}\treturn\tSitting arm lap\t2018-01-02 09:15:00\t{sbp_dev}\t{dbp_dev}\tFORBIDDEN_OBS_773\t44.0\tFORBIDDEN_PQ_664\t0.90\t{wf_dev_ret}\t1",
        f"{pid_eval_1}\tinitial\tSitting arm lap\t2018-01-01 10:00:00\t{sbp_1}\t{dbp_1}\tFORBIDDEN_OBS_773\tFORBIDDEN_DUR_NONDEV_555\tFORBIDDEN_PQ_664\t0.77\t{wf_e1_init}\t1",
        f"{pid_eval_1}\treturn\tSitting arm lap\t{e1_ret_dt}\t{sbp_1}\t{dbp_1}\tFORBIDDEN_OBS_773\tFORBIDDEN_DUR_NONDEV_555\tFORBIDDEN_PQ_664\t0.85\t{wf_e1_ret}\t1",
        f"{pid_eval_1}\treturn\tSitting arm down\t2018-01-02 11:05:00\t{sbp_1}\t{dbp_1}\tFORBIDDEN_OBS_773\tFORBIDDEN_DUR_NONDEV_555\tFORBIDDEN_PQ_664\t-1\t\t0",
    ]
    broken = {
        phase: f"measurements_{protocol}/{prefix}00004/{prefix}00004.{phase}.Sitting arm lap.tsv"
        for phase in ("initial", "return")
    }
    if full_waveforms:
        rows += [
            f"{prefix}00004\t{phase}\tSitting arm lap\t2018-01-0{day} 08:30:00\t{sbp_1}\t{dbp_1}\tFORBIDDEN_OBS_773\tFORBIDDEN_DUR_NONDEV_555\tFORBIDDEN_PQ_664\t0.80\t{broken[phase]}\t1"
            for day, phase in enumerate(("initial", "return"), start=1)
        ]
    (root / f"measurements_{protocol}.tsv").write_text(
        "\n".join(rows) + "\n", encoding="utf-8"
    )

    wf_text = (
        _full_physiological_waveform_tsv()
        if full_waveforms
        else _waveform_tsv(25, 500.0)
    )
    zip_path = root / f"measurements_{protocol}.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for member in (
            wf_dev_init,
            wf_dev_ret,
            wf_e1_init,
            wf_e1_ret,
            wf_e2_init,
            wf_e2_ret,
        ):
            zf.writestr(member, wf_text)
        if full_waveforms:
            zf.writestr(broken["initial"], wf_text)
            zf.writestr(
                broken["return"],
                "t\tekg\toptical\tpressure\taccel_x\taccel_y\taccel_z\n"
                "0.000\tSECRET_SIGNAL_12345\t1.0\tFORBIDDEN_PRESSURE_444\t0\t0\t1\n",
            )

    # Counterpart auscultatory protocol (with a valid seated pair when full_waveforms=True).
    other = "auscultatory" if protocol == "oscillometric" else "oscillometric"
    a_dev = "a00001"
    a_eval = "a00002"
    a_init_wf = (
        f"measurements_{other}/{a_eval}/{a_eval}.initial.Seated calibration 1.tsv"
    )
    a_ret_wf = (
        f"measurements_{other}/{a_eval}/{a_eval}.return.Temporal seated challenge 1.tsv"
    )
    a_sbp = "122.0" if numeric_bp else "FORBIDDEN_SBP_991"
    a_dbp = "78.0" if numeric_bp else "FORBIDDEN_DBP_882"
    (root / f"measurements_{other}.tsv").write_text(
        f"{header}\n"
        f"{a_dev}\tinitial\tSeated calibration 1\t2018-01-01 08:00:00\t{sbp_dev}\t{dbp_dev}\tFORBIDDEN_OBS_773\t40.0\tFORBIDDEN_PQ_664\t0.9\t\t0\n"
        f"{a_eval}\tinitial\tCalibration start 1\t2018-01-01 08:05:00\t{a_sbp}\t{a_dbp}\tFORBIDDEN_OBS_773\t40.0\tFORBIDDEN_PQ_664\t0.9\t\t0\n"
        f"{a_eval}\tinitial\tSeated calibration 1\t2018-01-01 08:20:00\t{a_sbp}\t{a_dbp}\tFORBIDDEN_OBS_773\t40.0\tFORBIDDEN_PQ_664\t0.9\t{a_init_wf}\t1\n"
        f"{a_eval}\treturn\tTemporal seated challenge 1\t2018-01-02 09:20:00\t{a_sbp}\t{a_dbp}\tFORBIDDEN_OBS_773\t40.0\tFORBIDDEN_PQ_664\t0.9\t{a_ret_wf}\t1\n",
        encoding="utf-8",
    )
    with zipfile.ZipFile(
        root / f"measurements_{other}.zip", "w", compression=zipfile.ZIP_DEFLATED
    ) as zf:
        zf.writestr(a_init_wf, wf_text)
        zf.writestr(a_ret_wf, wf_text)

    dev_list_osc = root.parent / f"dev_{protocol}.txt"
    dev_list_osc.write_bytes(format_dev_pid_list([pid_dev]))
    dev_list_ausc = root.parent / f"dev_{other}.txt"
    dev_list_ausc.write_bytes(format_dev_pid_list([a_dev]))

    osc_sha = sha256_bytes_file(dev_list_osc)
    ausc_sha = sha256_bytes_file(dev_list_ausc)
    _register_dev_lists(monkeypatch, osc_sha=osc_sha, ausc_sha=ausc_sha)

    return {
        "protocol": protocol,
        "pid_dev": pid_dev,
        "pid_eval_1": pid_eval_1,
        "pid_eval_2": pid_eval_2,
        "a_eval": a_eval,
        "dev_list": dev_list_osc,
        "dev_list_sha256": osc_sha,
        "dev_list_ausc": dev_list_ausc,
        "dev_list_ausc_sha256": ausc_sha,
    }


def _assert_no_forbidden_text(blob: str, sentinels=FORBIDDEN_SENTINELS) -> None:
    for token in sentinels:
        assert token not in blob, f"Leaked forbidden sentinel {token!r}"


# ---------------------------------------------------------------------------
# 1. Blinding, allowlist tab-scanner, registered dev list, immutable stage
# ---------------------------------------------------------------------------


def test_split_checked_row_only_extracts_allowlisted_columns():
    line = "o00001\tinitial\tFORBIDDEN_SBP_991\tFORBIDDEN_DBP_882\t0.9\n"
    extracted = _split_checked_row(
        line,
        expected_cols=5,
        index_map={"pid": 0, "optical_quality": 4},
        context_name="test.tsv",
        line_no=2,
    )
    assert extracted == {"pid": "o00001", "optical_quality": "0.9"}
    _assert_no_forbidden_text(repr(extracted))


def test_registered_dev_list_only_and_immutable_stage(tmp_path, monkeypatch):
    ds = tmp_path / "aurora_reg"
    info = _build_synthetic_aurora_dir(ds, monkeypatch, numeric_bp=False)

    # Raw dev_pids kwarg is no longer accepted.
    with pytest.raises(TypeError):
        AuroraBPReader(ds, "oscillometric", dev_pids=[info["pid_dev"]])  # type: ignore[call-arg]

    # Unregistered dev file is refused EVEN IF expected_dev_list_sha256 matches itself!
    rogue = tmp_path / "rogue_dev.txt"
    rogue.write_bytes(format_dev_pid_list([info["pid_eval_1"]]))
    rogue_sha = sha256_bytes_file(rogue)
    with pytest.raises(BlindingViolationError):
        AuroraBPReader(
            ds,
            "oscillometric",
            dev_list_path=rogue,
            expected_dev_list_sha256=rogue_sha,
        )

    # Registered dev file succeeds; stage cannot be mutated afterwards.
    reader = AuroraBPReader(ds, "oscillometric", dev_list_path=info["dev_list"])
    assert reader.stage == AccessStage.PRE_GATE_B
    with pytest.raises(AttributeError):
        reader.stage = AccessStage.UNBLINDED_ANALYSIS  # type: ignore[misc]
    with pytest.raises(AttributeError):
        reader._stage = AccessStage.UNBLINDED_ANALYSIS
    with pytest.raises(AttributeError):
        setattr(reader, "dev_pids", frozenset({info["pid_eval_1"]}))
    with pytest.raises(AttributeError):
        del reader.stage  # type: ignore[misc]
    # Setting it up again must not unlock it, even when that fails half way.
    with pytest.raises(AttributeError, match="set up once"):
        reader.__init__(ds, "invalid", dev_list_path=info["dev_list"])
    with pytest.raises(AttributeError):
        reader._stage = AccessStage.UNBLINDED_ANALYSIS
    assert reader.stage == AccessStage.PRE_GATE_B


def test_pre_gate_b_never_reads_or_leaks_forbidden_values(
    tmp_path, monkeypatch, caplog
):
    ds = tmp_path / "aurora_bp"
    info = _build_synthetic_aurora_dir(ds, monkeypatch, numeric_bp=False)

    inv = inventory_aurora_bp(ds, require_all_zenodo_files=True)
    _assert_no_forbidden_text(json.dumps(inv.to_dict()))

    reader = AuroraBPReader(
        ds,
        "oscillometric",
        dev_list_path=info["dev_list"],
        expected_dev_list_sha256=info["dev_list_sha256"],
    )
    assert reader.count_participants() == 3
    assert reader.inspect_features_header() == (
        "pid",
        "phase",
        "measurement",
        "rPAT",
        "delta_sbp",
    )

    catalog = reader.load_catalog(include_dev_duration=True)
    assert list(catalog.participants.keys()) == [
        info["pid_dev"],
        info["pid_eval_1"],
        info["pid_eval_2"],
    ]
    for m in catalog.iter_measurements():
        assert m.sbp is None
        assert m.dbp is None
        if m.is_dev:
            assert m.duration in (42.5, 44.0)
        else:
            assert m.duration is None

    dev_rec = catalog.participants[info["pid_dev"]].get_visit("initial").measurements[0]
    wf = reader.read_waveform(dev_rec)
    assert not hasattr(wf, "pressure")
    assert wf.n_samples == 25
    assert wf.estimated_fs_hz == pytest.approx(500.0)

    integrity = reader.check_waveform_integrity(step_bounds_s=(0.00198, 0.00202))
    assert integrity.total_checked == 6
    assert integrity.passed == 6
    assert integrity.failed == 0

    _assert_no_forbidden_text(repr(catalog))
    _assert_no_forbidden_text(repr(wf))
    _assert_no_forbidden_text(json.dumps(integrity.to_dict()))
    _assert_no_forbidden_text(caplog.text)


def test_features_tsv_missing_header_is_rejected(tmp_path):
    empty_feat = tmp_path / "features.tsv"
    empty_feat.write_text("", encoding="utf-8")
    with pytest.raises(AuroraBPFormatError):
        inspect_features_header_file(empty_feat)

    blank_col_feat = tmp_path / "features_blank.tsv"
    blank_col_feat.write_text("pid\t\tphase\n", encoding="utf-8")
    with pytest.raises(AuroraBPFormatError):
        inspect_features_header_file(blank_col_feat)

    # Without a header the first line is a row of values: refused, and not shown.
    values = tmp_path / "features_values.tsv"
    values.write_text("o00002\treturn\t124.5\t81.0\n", encoding="utf-8")
    with pytest.raises(AuroraBPFormatError, match="not a header") as refused:
        inspect_features_header_file(values)
    assert "124.5" not in str(refused.value) and "81.0" not in str(refused.value)


def test_non_dev_integrity_check_is_structural_only_and_never_parses_signals(
    tmp_path, monkeypatch
):
    ds = tmp_path / "aurora_struct"
    info = _build_synthetic_aurora_dir(ds, monkeypatch, numeric_bp=False)
    zip_path = ds / "measurements_oscillometric.zip"
    nondev_member = (
        f"measurements_oscillometric/{info['pid_eval_1']}/"
        f"{info['pid_eval_1']}.initial.Sitting arm lap.tsv"
    )
    # Put non-numeric sentinels in ALL signal columns of a non-dev file (valid t).
    # Structural integrity check MUST pass without converting signal columns to float!
    with zipfile.ZipFile(zip_path, "w") as zf:
        lines = ["t\tekg\toptical\tpressure\taccel_x\taccel_y\taccel_z"]
        for i in range(10):
            lines.append(
                f"{i * 0.002:.6f}\tNONDEV_SIG_1\tNONDEV_SIG_2\t"
                "FORBIDDEN_PRESSURE_444\tNONDEV_SIG_3\tNONDEV_SIG_4\tNONDEV_SIG_5"
            )
        zf.writestr(nondev_member, "\n".join(lines) + "\n")

    reader = AuroraBPReader(ds, "oscillometric", dev_list_path=info["dev_list"])
    catalog = reader.load_catalog()
    nondev_rec = (
        catalog.participants[info["pid_eval_1"]].get_visit("initial").measurements[0]
    )
    integrity = reader.check_waveform_integrity([nondev_rec])
    assert integrity.total_checked == 1
    assert integrity.passed == 1
    assert integrity.failed == 0
    blob = json.dumps(integrity.to_dict())
    assert "NONDEV_SIG" not in blob
    _assert_no_forbidden_text(blob)


def test_malformed_rows_never_leak_forbidden_values_in_exceptions(
    tmp_path, monkeypatch
):
    ds = tmp_path / "aurora_malformed"
    info = _build_synthetic_aurora_dir(ds, monkeypatch, numeric_bp=False)
    tsv_path = ds / "measurements_oscillometric.tsv"
    original = tsv_path.read_text(encoding="utf-8")

    # Wrong column count with forbidden sentinels.
    tsv_path.write_text(
        original
        + "o00099\tinitial\tSitting arm lap\tFORBIDDEN_SBP_991\tFORBIDDEN_DBP_882\n",
        encoding="utf-8",
    )
    reader = AuroraBPReader(ds, "oscillometric", dev_list_path=info["dev_list"])
    with pytest.raises(AuroraBPFormatError) as exc_info:
        reader.load_catalog()
    assert exc_info.value.__cause__ is None
    assert exc_info.value.__context__ is None
    _assert_no_forbidden_text(str(exc_info.value))

    # Forbidden sentinel shifted into allowlisted float column.
    bad_row = (
        "o00099\tinitial\tSitting arm lap\t2018-01-01 09:00:00\tFORBIDDEN_SBP_991\t"
        "FORBIDDEN_DBP_882\tFORBIDDEN_OBS_773\t40.0\tFORBIDDEN_PQ_664\t"
        "FORBIDDEN_SBP_991\t\t0\n"
    )
    tsv_path.write_text(original + bad_row, encoding="utf-8")
    with pytest.raises(AuroraBPFormatError) as exc_info:
        reader.load_catalog()
    assert exc_info.value.__cause__ is None
    assert exc_info.value.__context__ is None
    _assert_no_forbidden_text(str(exc_info.value))


def test_malformed_waveform_in_zip_never_leaks_pressure_or_signal_values(
    tmp_path, monkeypatch
):
    ds = tmp_path / "aurora_bad_wf"
    info = _build_synthetic_aurora_dir(ds, monkeypatch, numeric_bp=False)
    zip_path = ds / "measurements_oscillometric.zip"
    dev_member = (
        f"measurements_oscillometric/{info['pid_dev']}/"
        f"{info['pid_dev']}.initial.Sitting arm lap.tsv"
    )
    nondev_member = (
        f"measurements_oscillometric/{info['pid_eval_1']}/"
        f"{info['pid_eval_1']}.initial.Sitting arm lap.tsv"
    )

    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr(
            dev_member,
            "t\tekg\toptical\tpressure\taccel_x\taccel_y\taccel_z\n"
            "0.000\tFORBIDDEN_PRESSURE_444\t100.0\tFORBIDDEN_PRESSURE_444\t0\t0\t1\n",
        )
        zf.writestr(
            nondev_member,
            "t\tekg\toptical\tpressure\taccel_x\taccel_y\taccel_z\n"
            "0.000\t0.1\tFORBIDDEN_PRESSURE_444\n",
        )

    reader = AuroraBPReader(ds, "oscillometric", dev_list_path=info["dev_list"])
    catalog = reader.load_catalog()
    dev_rec = catalog.participants[info["pid_dev"]].get_visit("initial").measurements[0]

    with pytest.raises(AuroraBPFormatError) as exc_info:
        reader.read_waveform(dev_rec)
    assert exc_info.value.__cause__ is None
    assert exc_info.value.__context__ is None
    _assert_no_forbidden_text(str(exc_info.value))

    integrity = reader.check_waveform_integrity()
    assert integrity.failure_counts["malformed_row"] >= 1
    _assert_no_forbidden_text(json.dumps(integrity.to_dict()))


# ---------------------------------------------------------------------------
# 2. The access stages: before Gate B, dry run, count phase, analysis phase
# ---------------------------------------------------------------------------


def test_stage1_pre_gate_b_blocks_non_dev_waveforms_and_duration(tmp_path, monkeypatch):
    ds = tmp_path / "aurora_s1"
    info = _build_synthetic_aurora_dir(ds, monkeypatch, numeric_bp=True)

    reader = AuroraBPReader(ds, "oscillometric", dev_list_path=info["dev_list"])
    catalog = reader.load_catalog()
    nondev_rec = (
        catalog.participants[info["pid_eval_1"]].get_visit("initial").measurements[0]
    )

    with pytest.raises(BlindingViolationError):
        reader.read_waveform(nondev_rec)
    with pytest.raises(BlindingViolationError):
        reader.read_dev_duration(info["pid_eval_1"])

    assert reader.read_dev_duration(info["pid_dev"]) == (
        ("initial", "Sitting arm lap", 42.5),
        ("return", "Sitting arm lap", 44.0),
    )

    forged = MeasurementRecord(
        pid=info["pid_dev"],
        protocol="oscillometric",
        phase="initial",
        measurement="Sitting arm lap",
        date_time=None,
        date_time_raw="",
        optical_quality=0.9,
        waveforms_generated=True,
        waveform_file_path=nondev_rec.waveform_file_path,
        row_index=0,
        is_dev=True,
    )
    with pytest.raises(BlindingViolationError):
        reader.read_waveform(forged)

    with pytest.raises(BlindingViolationError):
        reader.run_gate_c_dry_run(seed=1)
    with pytest.raises(BlindingViolationError, match="Labels cannot be read"):
        reader._load_catalog_internal(read_labels=True)


@pytest.fixture(scope="module")
def unblinding(tmp_path_factory):
    """Complete recordings, a locked repository and its files outside Git.

    Oscillometric, outside the development group: o00002 has a valid baseline and
    return, the baseline cuff of o00003 is invalid (SBP < DBP), the return file of
    o00004 cannot be read. Auscultatory: a00002 is valid.
    """
    root = tmp_path_factory.mktemp("unblinding")
    with pytest.MonkeyPatch.context() as patch:
        info = _build_synthetic_aurora_dir(
            root / "aurora", patch, numeric_bp=True, full_waveforms=True
        )
        locks = LockedRepo(root / "locks")
        patch.setattr(guard_mod, "_repo_root", lambda: locks.repo)
        gate_c = locks.gate_c()
        yield SimpleNamespace(
            info=info,
            data=root / "aurora",
            locks=locks,
            gate_c=gate_c,
            gate_b_sha256=locks.gate_b()[1],
            release=locks.release(gate_c[1], created_date="2026-12-20"),
        )


def _dry_run_reader(case, **changes) -> AuroraBPReader:
    gate_b, gate_b_sha = case.locks.gate_b()
    signal, signal_sha = case.locks.signal_config()
    arguments = {
        "dev_list_path": case.info["dev_list"],
        "stage": AccessStage.GATE_B_TO_GATE_C,
        "gate_b_manifest_path": gate_b,
        "expected_gate_b_manifest_sha256": gate_b_sha,
        "signal_config_path": signal,
        "expected_signal_config_sha256": signal_sha,
        **changes,
    }
    return AuroraBPReader(case.data, "oscillometric", **arguments)


def _unblinding_arguments(case, log: Path) -> dict:
    return {
        "gate_c_manifest_path": case.gate_c[0],
        "expected_gate_c_manifest_sha256": case.gate_c[1],
        "expected_gate_b_manifest_sha256": case.gate_b_sha256,
        "release_record_path": case.release[0],
        "expected_release_sha256": case.release[1],
        "audit_log_path": log,
    }


def _log_entries(log: Path) -> list[dict]:
    return [json.loads(line) for line in log.read_text("utf-8").splitlines()]


def test_dry_run_reports_counts_by_fixed_words_only(unblinding):
    reader = _dry_run_reader(unblinding)
    summary = reader.run_gate_c_dry_run(seed=20261223)
    assert summary.subjects_total == summary.subjects_with_seated_row == 3
    assert summary.subjects_with_baseline == 3
    # n_C comes before the valid-cuff rule, so o00003 is in; o00004 has no return.
    assert (summary.subjects_scored, summary.rows_scored) == (2, 2)
    assert summary.rows_processed == 7
    assert summary.status_counts == {"error": 1, "no_waveform": 1, "ok": 5}
    assert summary.flag_counts == {"pat_ok": 5, "ppg_ok": 5}
    assert summary.error_type_counts == {"AuroraBPFormatError": 1}
    assert summary.signal_config_id == "C0"
    blob = json.dumps(summary.to_dict())
    _assert_no_forbidden_text(blob, (*FORBIDDEN_SENTINELS, "SECRET_SIGNAL", "o0000"))

    # Nothing else is open in this stage.
    catalog = reader.load_catalog()
    assert all(m.sbp is None and m.dbp is None for m in catalog.iter_measurements())
    other = catalog.participants[unblinding.info["pid_eval_1"]].get_visit("initial")
    with pytest.raises(BlindingViolationError):
        reader.read_waveform(other.measurements[0])
    with pytest.raises(BlindingViolationError, match="Labels cannot be read"):
        reader._load_catalog_internal(read_labels=True)


def test_dry_run_needs_the_signal_config_whose_hash_is_posted(unblinding):
    no_signal = {"signal_config_path": None, "expected_signal_config_sha256": None}
    reader = _dry_run_reader(unblinding, **no_signal)
    with pytest.raises(LockManifestError, match="posted on OSF"):
        reader.run_gate_c_dry_run(seed=1)
    with pytest.raises(LockManifestError, match="Signal config SHA-256 mismatch"):
        _dry_run_reader(unblinding, expected_signal_config_sha256="0" * 64)
    with pytest.raises(LockManifestError, match="needs its path"):
        _dry_run_reader(unblinding, expected_signal_config_sha256=None)


def test_a_config_that_is_not_what_the_code_runs_is_refused(
    unblinding, tmp_path, monkeypatch
):
    locks = LockedRepo(tmp_path)
    config = json.loads((locks.repo / CONFIG_PATH).read_text("utf-8"))
    config["seeds"]["outer"] += 1
    locks.write(CONFIG_PATH, json.dumps(config, ensure_ascii=False))
    locks.sap_commit = locks.commit("lock a config with another seed")
    monkeypatch.setattr(guard_mod, "_repo_root", lambda: locks.repo)
    changed = SimpleNamespace(**{**vars(unblinding), "locks": locks})
    with pytest.raises(LockManifestError, match="seeds.outer: config 20261210"):
        _dry_run_reader(changed)


def test_half_of_the_development_group_opens_nothing_but_its_own_signals(
    unblinding, tmp_path, monkeypatch
):
    # o00002 stands for the half that the list leaves out.
    half = tmp_path / "tuning_half.txt"
    half.write_bytes(format_dev_pid_list([unblinding.info["pid_dev"]]) + b"o00009\n")
    registered = {
        "oscillometric": frozenset(
            {unblinding.info["dev_list_sha256"], sha256_bytes_file(half)}
        ),
        "auscultatory": frozenset({unblinding.info["dev_list_ausc_sha256"]}),
    }
    monkeypatch.setattr(aurora_mod, "REGISTERED_DEV_LIST_SHA256", registered)
    reader = AuroraBPReader(unblinding.data, "oscillometric", dev_list_path=half)
    person = reader.load_catalog().participants[unblinding.info["pid_eval_1"]]
    with pytest.raises(BlindingViolationError, match="non-dev"):
        reader.read_waveform(person.get_visit("initial").measurements[0])

    log = tmp_path / "log.jsonl"
    with pytest.raises(BlindingViolationError, match="whole development group"):
        _dry_run_reader(unblinding, dev_list_path=half)
    for stage in (AccessStage.UNBLINDED_COUNT, AccessStage.UNBLINDED_ANALYSIS):
        with pytest.raises(BlindingViolationError, match="whole development group"):
            AuroraBPReader(
                unblinding.data,
                "oscillometric",
                dev_list_path=half,
                stage=stage,
                **_unblinding_arguments(unblinding, log),
            )
    assert not log.exists()


@pytest.fixture(scope="module")
def counted(unblinding, tmp_path_factory):
    """The count phase, run once; what the log held when labels were first read."""
    folder = tmp_path_factory.mktemp("counted")
    log = folder / "unblinding_log.jsonl"
    log_at_first_label = []
    load = AuroraBPReader._load_catalog_internal

    def spy(self, **kwargs):
        if kwargs.get("read_labels"):
            log_at_first_label.append(_log_entries(log))
        return load(self, **kwargs)

    reset_dataset_source()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(AuroraBPReader, "_load_catalog_internal", spy)
        output = run_aurora_unblinded_count(
            unblinding.data,
            dev_list_auscultatory=unblinding.info["dev_list_ausc"],
            dev_list_oscillometric=unblinding.info["dev_list"],
            gate_c_manifest_path=unblinding.gate_c[0],
            expected_gate_c_manifest_sha256=unblinding.gate_c[1],
            expected_gate_b_manifest_sha256=unblinding.gate_b_sha256,
            release_record_path=unblinding.release[0],
            expected_release_sha256=unblinding.release[1],
            counts_output_path=folder / "counts.json",
            audit_log_output_path=log,
        )
    return SimpleNamespace(
        path=folder / "counts.json",
        log=log,
        output=output,
        log_at_first_label=log_at_first_label[0],
    )


def test_count_phase_writes_only_people_folds_and_row_numbers(unblinding, counted):
    raw = counted.path.read_bytes()
    assert b"\r\n" not in raw
    payload = json.loads(raw)
    protocols = payload.pop("protocols")
    assert payload == {
        "schema_version": UNMASK_COUNTS_SCHEMA,
        "dataset": "aurora_bp",
        "gate_c_manifest_sha256": unblinding.gate_c[1],
        "git_commit": unblinding.locks.head(),
    }
    folds = model_outer_folds(["o00002", "o00003", "o00004"], 20261209)
    assert SEED_OUTER == 20261209
    assert protocols == {
        "oscillometric": [
            {"pid": pid, "outer_fold": folds[pid], "scored_rows_by_day": [n_rows]}
            for pid, n_rows in (("o00002", 1), ("o00003", 0), ("o00004", 0))
        ],
        "auscultatory": [{"pid": "a00002", "outer_fold": 0, "scored_rows_by_day": [1]}],
    }


def test_log_entry_is_on_disk_before_the_first_label(unblinding, counted):
    opened = counted.log_at_first_label
    assert [entry["event"] for entry in opened] == ["labels_opened"] * 2
    assert {entry["protocol"] for entry in opened} == {"auscultatory", "oscillometric"}
    for entry in opened:
        assert entry["schema_version"] == UNBLIND_LOG_SCHEMA
        assert entry["unblind_phase"] == "unblinded_count"
        assert entry["git_commit"] == unblinding.locks.head()
        assert entry["typed_sha256"] == {
            "gate_b_manifest": unblinding.gate_b_sha256,
            "gate_c_manifest": unblinding.gate_c[1],
            "release_record": unblinding.release[1],
            "decision_level": None,
        }
        assert entry["signal_config"]["config_id"] == "C0"
        assert entry["config_sha256"] == unblinding.locks.sha(CONFIG_PATH)
        table = f"measurements_{entry['protocol']}.tsv"
        assert entry["input_sha256"][table] == sha256_bytes_file(
            unblinding.data / table
        )
    entries = _log_entries(counted.log)
    assert entries[:2] == opened
    assert entries[2]["event"] == "counts_written"
    assert entries[2]["counts_file_sha256"] == sha256_bytes_file(counted.path)
    assert counted.output.audit_log_sha256 == sha256_bytes_file(counted.log)
    _assert_no_forbidden_text(counted.log.read_text("utf-8"))


def test_count_phase_does_not_open_labels_twice_for_one_file(unblinding, counted):
    before = counted.log.read_bytes()
    with pytest.raises(FileExistsError):
        run_aurora_unblinded_count(
            unblinding.data,
            dev_list_auscultatory=unblinding.info["dev_list_ausc"],
            dev_list_oscillometric=unblinding.info["dev_list"],
            gate_c_manifest_path=unblinding.gate_c[0],
            expected_gate_c_manifest_sha256=unblinding.gate_c[1],
            expected_gate_b_manifest_sha256=unblinding.gate_b_sha256,
            release_record_path=unblinding.release[0],
            expected_release_sha256=unblinding.release[1],
            counts_output_path=counted.path,
            audit_log_output_path=counted.log,
        )
    assert counted.log.read_bytes() == before


def test_analysis_phase_opens_labels_of_the_scored_people_only(
    unblinding, counted, tmp_path
):
    log = tmp_path / "log.jsonl"
    count_stage = AuroraBPReader(
        unblinding.data,
        "oscillometric",
        dev_list_path=unblinding.info["dev_list"],
        stage=AccessStage.UNBLINDED_COUNT,
        **_unblinding_arguments(unblinding, log),
    )
    # In the count phase labels and waveforms stay inside the count itself.
    assert all(m.sbp is None for m in count_stage.load_catalog().iter_measurements())
    decision = unblinding.locks.decision(
        count_stage.gate_c, (counted.path, counted.output.counts_file_sha256)
    )
    arguments = {
        "dev_list_path": unblinding.info["dev_list"],
        "stage": AccessStage.UNBLINDED_ANALYSIS,
        **_unblinding_arguments(unblinding, log),
        "counts_file_path": counted.path,
        "decision_level_path": decision[0],
        "expected_decision_level_sha256": decision[1],
        "decision_osf_check": {
            "checked_by": "annotator_a",
            "checked_on": "2026-12-23",
            "osf_sha256": decision[1],
        },
    }
    entries = len(_log_entries(log))
    for missing, message in (
        ("decision_osf_check", "decision_osf_check"),
        ("counts_file_path", "counts_file_path"),
        ("audit_log_path", "audit_log_path"),
        ("release_record_path", "release_record_path"),
        ("expected_gate_b_manifest_sha256", "expected_gate_b_manifest_sha256"),
    ):
        with pytest.raises(LockManifestError, match=message):
            AuroraBPReader(
                unblinding.data, "oscillometric", **{**arguments, missing: None}
            )
    for changes, message in (
        ({"signal_config_path": "x.json"}, "from the Gate C manifest"),
        ({"gate_b_manifest_path": "b.json"}, "through the Gate C one"),
        ({"expected_gate_b_manifest_sha256": "0" * 64}, "another Gate B manifest"),
        (
            {
                "decision_osf_check": {
                    **arguments["decision_osf_check"],
                    "checked_on": "2026-12-19",
                }
            },
            "before the release record",
        ),
    ):
        with pytest.raises(LockManifestError, match=message):
            AuroraBPReader(unblinding.data, "oscillometric", **{**arguments, **changes})
    assert len(_log_entries(log)) == entries

    reader = AuroraBPReader(unblinding.data, "oscillometric", **arguments)
    assert reader.decision_level.holm_levels == ("0.0125", "0.025")
    last = _log_entries(log)[-1]
    assert last["unblind_phase"] == "unblinded_analysis"
    assert last["decision_level_status"] == "nominal"
    assert last["typed_sha256"]["decision_level"] == decision[1]
    assert last["decision_osf_check"]["checked_by"] == "annotator_a"

    people = reader.load_catalog().participants
    scored = people["o00002"].get_visit("initial").measurements[0]
    assert (scored.sbp, scored.dbp) == (124.5, 81.0)
    assert not hasattr(reader.read_waveform(scored), "pressure")
    for record in people[unblinding.info["pid_dev"]].all_measurements():
        assert record.sbp is None and record.dbp is None


def _record(name, hour, *, phase="initial", protocol="auscultatory", index=0, **given):
    return MeasurementRecord(
        pid=f"{protocol[0]}00009",
        protocol=protocol,
        phase=phase,
        measurement=name,
        date_time=None if hour is None else datetime(2018, 1, 1, hour),
        date_time_raw="",
        optical_quality=0.9,
        waveforms_generated=given.get("generated", True),
        waveform_file_path=given.get("path", "file.tsv"),
        row_index=index,
        is_dev=False,
    )


def _person(*records) -> ParticipantRecord:
    visits = {
        phase: VisitRecord(
            pid=records[0].pid,
            phase=phase,
            measurements=tuple(r for r in records if r.phase == phase),
        )
        for phase in ("initial", "return")
    }
    return ParticipantRecord(
        pid=records[0].pid, protocol=records[0].protocol, is_dev=False, visits=visits
    )


def test_candidates_follow_the_locked_order_not_the_file():
    supine = _record("Calibration start 2", 9, index=0)
    records = [
        supine,
        _record("Static seated challenge 1", 12, index=1),
        _record("Seated calibration 2", 11, index=2),
        _record("Seated calibration 1", 9, index=3),  # not after the supine one
        _record("Seated calibration 3", 10, index=4, generated=False),
        _record("Static seated challenge 2", None, index=5),
        _record("Temporal seated challenge 2", 14, phase="return", index=6),
        _record("Temporal seated challenge 1", 15, phase="return", index=7),
        _record("Seated calibration 1", 13, phase="return", index=8),
    ]
    person = _person(*records)
    visit = person.get_visit("initial")
    assert [row_exclusion(visit, r) for r in visit.measurements[1:]] == [
        None,
        None,
        "not_after_supine",
        "no_waveform",
        "no_date_time",
    ]
    baselines, returns = primary_candidates(person)
    assert [r.row_index for r in baselines] == [2, 1]
    assert [r.row_index for r in returns] == [6, 7]


def test_scored_rows_come_after_the_first_usable_baseline(monkeypatch):
    lap = "Sitting arm lap"
    records = [
        _record(lap, 8, protocol="oscillometric", index=0),  # invalid cuff
        _record(lap, 9, protocol="oscillometric", index=1),  # no usable features
        _record(lap, 10, protocol="oscillometric", index=2),  # the baseline
        _record(lap, 11, protocol="oscillometric", index=3),  # never looked at
        _record(lap, 10, protocol="oscillometric", phase="return", index=4),
        _record(lap, 12, protocol="oscillometric", phase="return", index=5),
        _record(lap, 13, protocol="oscillometric", phase="return", index=6),
        _record(lap, 14, protocol="oscillometric", phase="return", index=7),
        _record(lap, 15, protocol="oscillometric", phase="return", index=8),
    ]
    cuffs = {0: (80.0, 90.0), 6: (None, None)}
    looked_at = []

    def features_of(record):
        looked_at.append(record.row_index)
        if record.row_index == 7:
            return None  # a file that cannot be read
        return SimpleNamespace(
            has_absolute_features=record.row_index != 1, index=record.row_index
        )

    monkeypatch.setattr(
        aurora_mod,
        "compute_delta_features",
        lambda baseline, row: SimpleNamespace(
            has_primary_features=(baseline.index, row.index) != (2, 8)
        ),
    )
    selected = select_scored_rows(
        _person(*records),
        features_of=features_of,
        cuff_of=lambda record: cuffs.get(record.row_index, (120.0, 80.0)),
    )
    assert selected.baseline.row_index == 2
    assert [row.record.row_index for row in selected.rows] == [5]
    assert looked_at == [1, 2, 5, 7, 8]


# ---------------------------------------------------------------------------
# 3. Direct ZIP reading, hierarchy, dev draw, inventory, single-source, cuff, CLI
# ---------------------------------------------------------------------------


def test_direct_zip_reading_extracts_nothing_to_disk(tmp_path, monkeypatch):
    ds = tmp_path / "aurora_zip"
    info = _build_synthetic_aurora_dir(ds, monkeypatch, numeric_bp=False)
    before = sorted(p.relative_to(ds).as_posix() for p in ds.rglob("*"))

    reader = AuroraBPReader(ds, "oscillometric", dev_list_path=info["dev_list"])
    catalog = reader.load_catalog()
    dev_rec = catalog.participants[info["pid_dev"]].get_visit("initial").measurements[0]
    assert reader.read_waveform(dev_rec).n_samples == 25
    reader.check_waveform_integrity()

    after = sorted(p.relative_to(ds).as_posix() for p in ds.rglob("*"))
    assert before == after


def test_dev_pid_draw_determinism_and_list_sha256(tmp_path):
    pids = [f"o{i:05d}" for i in range(548)]
    drawn_1 = draw_dev_pids(pids, seed=20261208)
    drawn_2 = draw_dev_pids(reversed(pids), seed=20261208)
    assert drawn_1 == drawn_2
    assert len(drawn_1) == 28
    order = np.random.Generator(np.random.PCG64(20261208)).permutation(548)
    assert drawn_1 == tuple(pids[i] for i in order[:28])

    path = tmp_path / "dev_osc.txt"
    payload = format_dev_pid_list(drawn_1)
    path.write_bytes(payload)
    expected_sha = hashlib.sha256(payload).hexdigest()

    loaded, actual_sha = load_dev_pid_list(path, expected_sha256=expected_sha)
    assert loaded == frozenset(drawn_1)
    assert actual_sha == expected_sha

    with pytest.raises(InventoryError):
        load_dev_pid_list(path, expected_sha256="0" * 64)


def test_inventory_hashes_and_single_source_guard(tmp_path, monkeypatch):
    ds = tmp_path / "aurora_inv"
    info = _build_synthetic_aurora_dir(ds, monkeypatch, numeric_bp=False)

    inv = inventory_aurora_bp(ds, require_all_zenodo_files=True)
    assert inv.missing_expected_files == ()
    assert active_dataset_source() == "aurora_bp"

    by_path = inv.by_path()
    for fname in ("measurements_oscillometric.tsv", "measurements_oscillometric.zip"):
        raw = (ds / fname).read_bytes()
        assert by_path[fname].sha256 == hashlib.sha256(raw).hexdigest()
        assert by_path[fname].md5 == hashlib.md5(raw).hexdigest()

    with pytest.raises(DatasetSourceConflictError):
        claim_dataset_source("cas_bp")

    reset_dataset_source()
    claim_dataset_source("cas_bp")
    with pytest.raises(DatasetSourceConflictError):
        AuroraBPReader(ds, "oscillometric", dev_list_path=info["dev_list"])


def test_valid_and_extreme_cuff_rules_no_dbp_gt_zero():
    assert is_valid_cuff(120.0, 80.0)
    assert is_valid_cuff(270.0, 110.0)
    # SAP 3.1 (2026-12-20): no DBP > 0 condition; only finite and SBP > DBP.
    assert is_valid_cuff(100.0, 0.0)
    assert is_valid_cuff(10.0, -5.0)
    assert not is_valid_cuff(80.0, 80.0)
    assert not is_valid_cuff(70.0, 90.0)
    assert not is_valid_cuff(None, 80.0)
    for value in (float("nan"), float("inf"), float("-inf")):
        assert not is_valid_cuff(value, 80.0)
        assert not is_valid_cuff(120.0, value)

    assert not is_extreme_cuff(120.0, 80.0)
    assert is_extreme_cuff(265.0, 80.0)
    assert is_extreme_cuff(100.0, 0.0)


def test_inventory_cli_script_writes_lf_json_and_refuses_overwrite(
    tmp_path, monkeypatch
):
    from scripts.inventory_aurora_bp import main as cli_main

    ds = tmp_path / "aurora_cli"
    info = _build_synthetic_aurora_dir(ds, monkeypatch, numeric_bp=False)
    out = tmp_path / "inv_report.json"

    rc = cli_main(
        [
            "--dataset-dir",
            str(ds),
            "--require-all-zenodo-files",
            "--check-integrity",
            "oscillometric",
            "--dev-list",
            str(info["dev_list"]),
            "--expected-dev-list-sha256",
            info["dev_list_sha256"],
            "--output",
            str(out),
        ]
    )
    assert rc == 0
    raw_bytes = out.read_bytes()
    assert b"\r\n" not in raw_bytes
    raw = raw_bytes.decode("utf-8")
    _assert_no_forbidden_text(raw)
    report = json.loads(raw)
    assert report["schema_version"] == "aurora-bp-inventory-v1"
    assert report["waveform_integrity"]["passed"] == 6

    with pytest.raises(SystemExit):
        cli_main(["--dataset-dir", str(ds), "--output", str(out)])
