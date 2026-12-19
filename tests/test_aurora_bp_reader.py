"""Tests for the blinded Aurora-BP reader, SHA-256 inventory, and Paper 1 guard.

Covers SAP paper 1 sections 2, 3.1 and 3.2:
- synthetic forbidden values (BP, observer columns, pressure_quality, non-dev
  duration, waveform pressure, features.tsv rows, participants.tsv rows),
  including malformed rows and exception messages/chains/logs;
- subject-ID blocking for out-of-dev participants across all three access stages
  (PRE_GATE_B, GATE_B_TO_GATE_C, UNBLINDED_COUNT / UNBLINDED_ANALYSIS);
- direct streaming from ZIP archives with zero disk extraction;
- participant -> visit (phase) -> measurement hierarchy and dev-set drawing;
- SHA-256 inventory and CLI script;
- Gate B / Gate C / decision-level lock-manifest verification (exact HEAD,
  clean tree, ancestor rejection, tampering, symlinks, environment lock);
- process-level single-source guard blocking a second dataset in one process.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import platform
import subprocess
import zipfile

import numpy as np
import pytest

from software._provenance import text_file_sha256
from software.data_io.aurora_bp import (
    AuroraBPFormatError,
    AuroraBPReader,
    InventoryError,
    MeasurementRecord,
    draw_dev_pids,
    format_dev_pid_list,
    inventory_aurora_bp,
    is_extreme_cuff,
    is_valid_cuff,
    load_dev_pid_list,
)
from software.data_io.paper1_guard import (
    DECISION_LEVEL_SCHEMA,
    ENV_LOCK_SCHEMA,
    GATE_B_SCHEMA,
    GATE_C_SCHEMA,
    UNMASK_COUNTS_SCHEMA,
    AccessStage,
    BlindingViolationError,
    DatasetSourceConflictError,
    LockManifestError,
    active_dataset_source,
    claim_dataset_source,
    reset_dataset_source,
    sha256_bytes_file,
    write_canonical_json,
)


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


def _build_synthetic_aurora_dir(
    root: Path,
    *,
    numeric_bp: bool = False,
    protocol: str = "oscillometric",
) -> dict:
    """Create a synthetic Aurora-BP directory with forbidden sentinels embedded."""
    root.mkdir(parents=True, exist_ok=True)
    prefix = "o" if protocol == "oscillometric" else "a"
    pid_dev = f"{prefix}00001"
    pid_eval_1 = f"{prefix}00002"
    pid_eval_2 = f"{prefix}00003"

    (root / "DataUseAgreement_AuroraBPStudyData.pdf").write_bytes(b"%PDF-1.4 synthetic\n")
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

    # Measurement rows for the requested protocol.
    sbp_dev = "118.0" if numeric_bp else "FORBIDDEN_SBP_991"
    dbp_dev = "76.0" if numeric_bp else "FORBIDDEN_DBP_882"
    sbp_1 = "124.5" if numeric_bp else "FORBIDDEN_SBP_991"
    dbp_1 = "81.0" if numeric_bp else "FORBIDDEN_DBP_882"
    sbp_2_bad = "70.0" if numeric_bp else "FORBIDDEN_SBP_991"
    dbp_2_bad = "90.0" if numeric_bp else "FORBIDDEN_DBP_882"  # SBP < DBP invalid
    sbp_2_ext = "270.0" if numeric_bp else "FORBIDDEN_SBP_991"  # extreme > 260, still valid
    dbp_2_ext = "110.0" if numeric_bp else "FORBIDDEN_DBP_882"

    wf_dev_init = f"measurements_{protocol}/{pid_dev}/{pid_dev}.initial.Sitting arm lap.tsv"
    wf_dev_ret = f"measurements_{protocol}/{pid_dev}/{pid_dev}.return.Sitting arm lap.tsv"
    wf_e1_init = f"measurements_{protocol}/{pid_eval_1}/{pid_eval_1}.initial.Sitting arm lap.tsv"
    wf_e1_ret = f"measurements_{protocol}/{pid_eval_1}/{pid_eval_1}.return.Sitting arm lap.tsv"
    wf_e2_init = f"measurements_{protocol}/{pid_eval_2}/{pid_eval_2}.initial.Sitting arm lap.tsv"
    wf_e2_ret = f"measurements_{protocol}/{pid_eval_2}/{pid_eval_2}.return.Sitting arm lap.tsv"

    header = (
        "pid\tphase\tmeasurement\tdate_time\tsbp\tdbp\tobserver1_sbp\t"
        "duration\tpressure_quality\toptical_quality\twaveform_file_path\twaveforms_generated"
    )
    rows = [
        header,
        # Intentionally out of pid order to test Unicode sorting.
        f"{pid_eval_2}\tinitial\tSitting arm lap\t2018-01-01 09:00:00\t{sbp_2_bad}\t{dbp_2_bad}\tFORBIDDEN_OBS_773\tFORBIDDEN_DUR_NONDEV_555\tFORBIDDEN_PQ_664\t0.82\t{wf_e2_init}\t1",
        f"{pid_eval_2}\treturn\tSitting arm lap\t2018-01-02 10:30:00\t{sbp_2_ext}\t{dbp_2_ext}\tFORBIDDEN_OBS_773\tFORBIDDEN_DUR_NONDEV_555\tFORBIDDEN_PQ_664\t0.91\t{wf_e2_ret}\t1",
        f"{pid_dev}\tinitial\tSitting arm lap\t2018-01-01 08:00:00\t{sbp_dev}\t{dbp_dev}\tFORBIDDEN_OBS_773\t42.5\tFORBIDDEN_PQ_664\t0.88\t{wf_dev_init}\t1",
        f"{pid_dev}\treturn\tSitting arm lap\t2018-01-02 09:15:00\t{sbp_dev}\t{dbp_dev}\tFORBIDDEN_OBS_773\t44.0\tFORBIDDEN_PQ_664\t0.90\t{wf_dev_ret}\t1",
        f"{pid_eval_1}\tinitial\tSitting arm lap\t2018-01-01 10:00:00\t{sbp_1}\t{dbp_1}\tFORBIDDEN_OBS_773\tFORBIDDEN_DUR_NONDEV_555\tFORBIDDEN_PQ_664\t0.77\t{wf_e1_init}\t1",
        # Empty date_time (matches the 5 oscillometric rows without date_time).
        f"{pid_eval_1}\treturn\tSitting arm lap\t\t{sbp_1}\t{dbp_1}\tFORBIDDEN_OBS_773\tFORBIDDEN_DUR_NONDEV_555\tFORBIDDEN_PQ_664\t0.85\t{wf_e1_ret}\t1",
        # Row with waveforms_generated = 0 and optical_quality = -1.
        f"{pid_eval_1}\treturn\tSitting arm down\t2018-01-02 11:05:00\t{sbp_1}\t{dbp_1}\tFORBIDDEN_OBS_773\tFORBIDDEN_DUR_NONDEV_555\tFORBIDDEN_PQ_664\t-1\t\t0",
    ]
    (root / f"measurements_{protocol}.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")

    # Write ZIP directly with all 6 waveform members.
    zip_path = root / f"measurements_{protocol}.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(wf_dev_init, _waveform_tsv(25, 500.0, ekg_offset=0.1))
        zf.writestr(wf_dev_ret, _waveform_tsv(25, 500.0, ekg_offset=0.2))
        zf.writestr(wf_e1_init, _waveform_tsv(25, 500.0, ekg_offset=0.3))
        zf.writestr(wf_e1_ret, _waveform_tsv(25, 500.0, ekg_offset=0.4))
        zf.writestr(wf_e2_init, _waveform_tsv(25, 500.0, ekg_offset=0.5))
        zf.writestr(wf_e2_ret, _waveform_tsv(25, 500.0, ekg_offset=0.6))

    # Minimal counterpart protocol files so all 8 Zenodo files exist.
    other = "auscultatory" if protocol == "oscillometric" else "oscillometric"
    other_pid = "a00001" if other == "auscultatory" else "o00001"
    (root / f"measurements_{other}.tsv").write_text(
        f"{header}\n"
        f"{other_pid}\tinitial\tSeated calibration 1\t2018-01-01 08:00:00\t"
        f"FORBIDDEN_SBP_991\tFORBIDDEN_DBP_882\tFORBIDDEN_OBS_773\t40.0\t"
        f"FORBIDDEN_PQ_664\t0.9\t\t0\n",
        encoding="utf-8",
    )
    with zipfile.ZipFile(root / f"measurements_{other}.zip", "w") as zf:
        pass

    dev_list = root.parent / f"dev_{protocol}.txt"
    dev_list.write_bytes(format_dev_pid_list([pid_dev]))

    return {
        "protocol": protocol,
        "pid_dev": pid_dev,
        "pid_eval_1": pid_eval_1,
        "pid_eval_2": pid_eval_2,
        "dev_list": dev_list,
        "dev_list_sha256": sha256_bytes_file(dev_list),
    }


def _git(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=repo, text=True).strip()


def _create_locked_git_repo(tmp_path: Path) -> dict:
    """Create a real temporary git repo with Gate B, Gate C, env lock & decision files."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test User")

    sap = repo / "docs/protocol/sap_paper1_v0.md"
    sap.parent.mkdir(parents=True)
    sap.write_text("# SAP Paper 1 locked\n", encoding="utf-8")

    cfg = repo / "configs/analysis/paper1_v1.json"
    cfg.parent.mkdir(parents=True)
    cfg.write_text('{"version": "paper1-v1"}\n', encoding="utf-8")

    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "chore: lock gate b sap and config")
    sap_commit = _git(repo, "rev-parse", "HEAD")

    manifests_dir = tmp_path / "osf_manifests"
    manifests_dir.mkdir()
    gate_b_path = manifests_dir / "gate_b_manifest.json"
    gate_b_payload = {
        "schema_version": GATE_B_SCHEMA,
        "sap_commit": sap_commit,
        "sap_path": "docs/protocol/sap_paper1_v0.md",
        "sap_sha256": text_file_sha256(sap),
        "config_path": "configs/analysis/paper1_v1.json",
        "config_sha256": text_file_sha256(cfg),
        "osf_registration": "https://osf.io/synthetic-test",
    }
    gate_b_path.write_text(json.dumps(gate_b_payload, indent=2) + "\n", encoding="utf-8")

    # Commit analysis code + env lock for Gate C.
    code_file = repo / "software/data_io/aurora_bp.py"
    code_file.parent.mkdir(parents=True)
    code_file.write_text("# locked analysis code stub\n", encoding="utf-8")

    env_lock = repo / "configs/analysis/paper1_env_lock.json"
    env_lock.write_text(
        json.dumps(
            {
                "schema_version": ENV_LOCK_SCHEMA,
                "python": platform.python_version(),
                "packages": {"numpy": np.__version__},
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "chore: lock gate c code and env")
    code_commit = _git(repo, "rev-parse", "HEAD")

    gate_c_path = manifests_dir / "gate_c_manifest.json"
    gate_c_payload = {
        "schema_version": GATE_C_SCHEMA,
        "gate_b_manifest_path": str(gate_b_path),
        "gate_b_manifest_sha256": text_file_sha256(gate_b_path),
        "code_commit": code_commit,
        "code_files": {
            "software/data_io/aurora_bp.py": text_file_sha256(code_file),
        },
        "env_lock_path": "configs/analysis/paper1_env_lock.json",
        "env_lock_sha256": text_file_sha256(env_lock),
    }
    gate_c_path.write_text(json.dumps(gate_c_payload, indent=2) + "\n", encoding="utf-8")

    return {
        "repo": repo,
        "manifests_dir": manifests_dir,
        "sap": sap,
        "cfg": cfg,
        "code_file": code_file,
        "env_lock": env_lock,
        "sap_commit": sap_commit,
        "code_commit": code_commit,
        "gate_b_path": gate_b_path,
        "gate_c_path": gate_c_path,
        "gate_c_sha256": text_file_sha256(gate_c_path),
    }


def _assert_no_forbidden_text(blob: str, sentinels=FORBIDDEN_SENTINELS) -> None:
    for token in sentinels:
        assert token not in blob, f"Leaked forbidden sentinel {token!r}"


# ---------------------------------------------------------------------------
# 1. Blinding, forbidden sentinels, malformed rows, and exception sanitization
# ---------------------------------------------------------------------------


def test_pre_gate_b_never_reads_or_leaks_forbidden_values(tmp_path, caplog):
    ds = tmp_path / "aurora_bp"
    info = _build_synthetic_aurora_dir(ds, numeric_bp=False)

    inv = inventory_aurora_bp(ds, require_all_zenodo_files=True)
    _assert_no_forbidden_text(json.dumps(inv.to_dict()))

    reader = AuroraBPReader(
        ds,
        "oscillometric",
        dev_list_path=info["dev_list"],
        expected_dev_list_sha256=info["dev_list_sha256"],
    )
    assert reader.stage == AccessStage.PRE_GATE_B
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
    # Non-dev duration, and ALL sbp/dbp, must remain None (never parsed).
    for m in catalog.iter_measurements():
        assert m.sbp is None
        assert m.dbp is None
        if m.is_dev:
            assert m.duration in (42.5, 44.0)
        else:
            assert m.duration is None

    # Dev waveform reads directly from zip without loading ``pressure``.
    dev_rec = catalog.participants[info["pid_dev"]].get_visit("initial").measurements[0]
    wf = reader.read_waveform(dev_rec)
    assert not hasattr(wf, "pressure")
    assert wf.n_samples == 25
    assert wf.estimated_fs_hz == pytest.approx(500.0)
    assert np.all(np.isfinite(wf.ekg))
    assert np.all(np.isfinite(wf.optical))

    # Aggregate integrity check across all rows (including non-dev) leaks nothing,
    # including strict P12 step bounds [1.98, 2.02] ms.
    integrity = reader.check_waveform_integrity(step_bounds_s=(0.00198, 0.00202))
    assert integrity.total_checked == 6
    assert integrity.passed == 6
    assert integrity.failed == 0

    _assert_no_forbidden_text(repr(catalog))
    _assert_no_forbidden_text(repr(wf))
    _assert_no_forbidden_text(json.dumps(integrity.to_dict()))
    _assert_no_forbidden_text(caplog.text)


def test_malformed_measurement_rows_never_leak_forbidden_values_in_exceptions(tmp_path):
    ds = tmp_path / "aurora_malformed"
    info = _build_synthetic_aurora_dir(ds, numeric_bp=False)
    tsv_path = ds / "measurements_oscillometric.tsv"

    # Case A: wrong column count on a row containing forbidden BP values.
    original = tsv_path.read_text(encoding="utf-8")
    tsv_path.write_text(
        original + "o00099\tinitial\tSitting arm lap\tFORBIDDEN_SBP_991\tFORBIDDEN_DBP_882\n",
        encoding="utf-8",
    )
    reader = AuroraBPReader(ds, "oscillometric", dev_list_path=info["dev_list"])
    with pytest.raises(AuroraBPFormatError) as exc_info:
        reader.load_catalog()
    assert exc_info.value.__cause__ is None
    assert exc_info.value.__context__ is None
    _assert_no_forbidden_text(str(exc_info.value))
    _assert_no_forbidden_text(repr(exc_info.value))

    # Case B: forbidden sentinel shifted into an allowlisted float column (optical_quality).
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

    # Case C: forbidden sentinel shifted into date_time column.
    bad_dt_row = (
        "o00099\tinitial\tSitting arm lap\tFORBIDDEN_DBP_882\tFORBIDDEN_SBP_991\t"
        "FORBIDDEN_DBP_882\tFORBIDDEN_OBS_773\t40.0\tFORBIDDEN_PQ_664\t"
        "0.8\t\t0\n"
    )
    tsv_path.write_text(original + bad_dt_row, encoding="utf-8")
    with pytest.raises(AuroraBPFormatError) as exc_info:
        reader.load_catalog()
    assert exc_info.value.__cause__ is None
    assert exc_info.value.__context__ is None
    _assert_no_forbidden_text(str(exc_info.value))


def test_malformed_waveform_in_zip_never_leaks_pressure_or_signal_values(tmp_path):
    ds = tmp_path / "aurora_bad_wf"
    info = _build_synthetic_aurora_dir(ds, numeric_bp=False)
    zip_path = ds / "measurements_oscillometric.zip"
    dev_member = (
        f"measurements_oscillometric/{info['pid_dev']}/"
        f"{info['pid_dev']}.initial.Sitting arm lap.tsv"
    )
    nondev_member = (
        f"measurements_oscillometric/{info['pid_eval_1']}/"
        f"{info['pid_eval_1']}.initial.Sitting arm lap.tsv"
    )

    # Corrupt dev waveform with forbidden text in ekg column AND corrupt non-dev with wrong cols.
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

    # Integrity check reports counts only, never leaks values.
    integrity = reader.check_waveform_integrity()
    assert integrity.failed == 6  # 2 malformed + 4 missing in rewritten zip
    assert integrity.failure_counts["malformed_row"] == 2
    assert integrity.failure_counts["missing_member"] == 4
    _assert_no_forbidden_text(json.dumps(integrity.to_dict()))


# ---------------------------------------------------------------------------
# 2. Subject-ID blocking across ALL THREE access stages
# ---------------------------------------------------------------------------


def test_stage1_pre_gate_b_blocks_non_dev_waveforms_and_duration(tmp_path):
    ds = tmp_path / "aurora_s1"
    info = _build_synthetic_aurora_dir(ds, numeric_bp=True)

    # Refuses construction without dev list.
    with pytest.raises(BlindingViolationError):
        AuroraBPReader(ds, "oscillometric")

    reader = AuroraBPReader(ds, "oscillometric", dev_list_path=info["dev_list"])
    catalog = reader.load_catalog()

    # Non-dev waveform and duration are blocked.
    nondev_rec = catalog.participants[info["pid_eval_1"]].get_visit("initial").measurements[0]
    with pytest.raises(BlindingViolationError):
        reader.read_waveform(nondev_rec)
    with pytest.raises(BlindingViolationError):
        reader.read_dev_duration(info["pid_eval_1"])

    # Dev duration works.
    dev_durations = reader.read_dev_duration(info["pid_dev"])
    assert dev_durations == (
        ("initial", "Sitting arm lap", 42.5),
        ("return", "Sitting arm lap", 44.0),
    )

    # Forged MeasurementRecord: dev PID pointing to non-dev zip member must be refused.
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

    # Path traversal in waveform_file_path is refused.
    traversal = MeasurementRecord(
        pid=info["pid_dev"],
        protocol="oscillometric",
        phase="initial",
        measurement="Sitting arm lap",
        date_time=None,
        date_time_raw="",
        optical_quality=0.9,
        waveforms_generated=True,
        waveform_file_path="../participants.tsv",
        row_index=0,
        is_dev=True,
    )
    with pytest.raises(AuroraBPFormatError):
        reader.read_waveform(traversal)

    # Stage 2 & 3 operations refused in Stage 1.
    with pytest.raises(BlindingViolationError):
        reader.run_gate_c_dry_run(lambda r, w, y: {"status": "ok"}, seed=1)
    with pytest.raises(BlindingViolationError):
        reader.run_unblinded_count()


def test_stage2_gate_b_to_c_blocks_direct_non_dev_and_runs_synthetic_dry_run(tmp_path):
    ds = tmp_path / "aurora_s2"
    info = _build_synthetic_aurora_dir(ds, numeric_bp=False)
    locks = _create_locked_git_repo(tmp_path)

    reader = AuroraBPReader(
        ds,
        "oscillometric",
        dev_list_path=info["dev_list"],
        stage=AccessStage.GATE_B_TO_GATE_C,
        gate_b_manifest_path=locks["gate_b_path"],
        repo_root=locks["repo"],
    )
    catalog = reader.load_catalog()

    # Still blinded to BP labels and direct non-dev waveforms!
    for m in catalog.iter_measurements():
        assert m.sbp is None and m.dbp is None
    nondev_rec = catalog.participants[info["pid_eval_1"]].get_visit("initial").measurements[0]
    with pytest.raises(BlindingViolationError):
        reader.read_waveform(nondev_rec)
    with pytest.raises(BlindingViolationError):
        reader.read_dev_duration(info["pid_eval_1"])
    with pytest.raises(BlindingViolationError):
        reader.run_unblinded_count()

    # Dev waveform still readable in Stage 2.
    dev_rec = catalog.participants[info["pid_dev"]].get_visit("initial").measurements[0]
    assert reader.read_waveform(dev_rec).n_samples == 25

    # Gate C dry-run streams non-dev waveforms with seed-generated synthetic BP labels.
    seen_labels_1: list[tuple[float, float]] = []

    def ok_processor(rec, wf, synth_bp):
        assert not rec.is_dev
        assert wf.n_samples == 25
        assert synth_bp[0] > synth_bp[1]
        seen_labels_1.append(synth_bp)
        return {"status": "ok", "flags": ["ppg_ok"]}

    summary_1 = reader.run_gate_c_dry_run(ok_processor, seed=20261217)
    assert summary_1.subjects_processed == 2
    assert summary_1.rows_processed == 4
    assert summary_1.status_counts == {"ok": 4}
    assert summary_1.flag_counts == {"ppg_ok": 4}
    assert summary_1.error_type_counts == {}

    # Different seed -> different synthetic labels (not real BP!).
    seen_labels_2: list[tuple[float, float]] = []
    reader.run_gate_c_dry_run(
        lambda r, w, y: (seen_labels_2.append(y), {"status": "ok"})[1],
        seed=20261218,
    )
    assert seen_labels_1 != seen_labels_2

    # Processor trying to smuggle per-subject data is refused.
    with pytest.raises(BlindingViolationError):
        reader.run_gate_c_dry_run(
            lambda r, w, y: {"status": "ok", "pat_ms": 185.0},
            seed=1,
        )

    # Processor exceptions are counted by exception type ONLY (no message leaked).
    def failing_processor(rec, wf, synth_bp):
        raise ValueError("SECRET_SIGNAL_VALUE_12345")

    err_summary = reader.run_gate_c_dry_run(failing_processor, seed=1)
    assert err_summary.status_counts == {"error": 4}
    assert err_summary.error_type_counts == {"ValueError": 4}
    assert "SECRET_SIGNAL_VALUE_12345" not in json.dumps(err_summary.to_dict())


def test_stage3_unblinded_two_phases_and_all_lock_manifest_rejections(tmp_path):
    ds = tmp_path / "aurora_s3"
    info = _build_synthetic_aurora_dir(ds, numeric_bp=True)
    locks = _create_locked_git_repo(tmp_path)

    # Phase 1: UNBLINDED_COUNT succeeds with valid Gate C manifest.
    count_reader = AuroraBPReader(
        ds,
        "oscillometric",
        dev_list_path=info["dev_list"],
        stage=AccessStage.UNBLINDED_COUNT,
        gate_c_manifest_path=locks["gate_c_path"],
        expected_gate_c_manifest_sha256=locks["gate_c_sha256"],
        repo_root=locks["repo"],
    )
    # Direct waveform and BP labels in load_catalog are still blocked in Phase 1.
    c_cat = count_reader.load_catalog()
    for m in c_cat.iter_measurements():
        assert m.sbp is None and m.dbp is None
    nondev_rec = c_cat.participants[info["pid_eval_1"]].get_visit("initial").measurements[0]
    with pytest.raises(BlindingViolationError):
        count_reader.read_waveform(nondev_rec)

    # run_unblinded_count applies SAP 3.1 valid-cuff rule on non-dev only.
    # pid_eval_1 has 3 valid rows; pid_eval_2 has 1 invalid (70 < 90) and 1 valid extreme (270/110).
    counts = count_reader.run_unblinded_count(seed_outer=20261213)
    assert counts.n_subjects_non_dev == 2
    assert counts.n_subjects_with_valid_cuff == 2
    assert counts.rows_per_subject == (1, 3)
    assert counts.valid_cuff_rows == 4
    assert counts.invalid_cuff_rows == 1
    assert counts.out_of_range_cuff_rows == 1
    assert counts.audit_record["git_commit"] == locks["code_commit"]
    assert counts.audit_record["unblind_phase"] == "unblinded_count"
    # Verify NO PIDs or BP numbers leak in the aggregate to_dict() JSON.
    counts_json = json.dumps(counts.to_dict())
    assert info["pid_eval_1"] not in counts_json
    assert info["pid_eval_2"] not in counts_json
    assert "124.5" not in counts_json
    assert "270.0" not in counts_json

    # Write canonical paper1-unmask-counts-v1 file (stored alongside data, outside Git/OSF).
    counts_file = tmp_path / "unmask_counts.json"
    counts_file_sha = counts.write_unmask_counts_file(counts_file)
    counts_payload = json.loads(counts_file.read_text(encoding="utf-8"))
    assert counts_payload["schema_version"] == UNMASK_COUNTS_SCHEMA
    assert counts_payload["dataset"] == "aurora_bp"
    assert counts_payload["gate_c_manifest_sha256"] == locks["gate_c_sha256"]
    assert len(counts_payload["protocols"]["oscillometric"]) == 2
    # Must contain NO BP numbers or loss reasons.
    assert "124.5" not in counts_file.read_text(encoding="utf-8")
    assert "invalid_cuff" not in counts_file.read_text(encoding="utf-8")

    # Write canonical paper1-decision-level-v1 file linked to counts_file and gate_c.
    decision_path = locks["manifests_dir"] / "decision_level.json"
    decision_sha = write_canonical_json(
        decision_path,
        {
            "schema_version": DECISION_LEVEL_SCHEMA,
            "dataset": "aurora_bp",
            "counts_file_sha256": counts_file_sha,
            "gate_c_manifest_sha256": locks["gate_c_sha256"],
            "git_commit": locks["code_commit"],
            "status": "nominal",
            "alpha_one_sided": 0.025,
            "holm_levels": [0.0125, 0.025],
        },
    )

    # Phase 2: UNBLINDED_ANALYSIS refused without decision-level file.
    with pytest.raises(LockManifestError):
        AuroraBPReader(
            ds,
            "oscillometric",
            dev_list_path=info["dev_list"],
            stage=AccessStage.UNBLINDED_ANALYSIS,
            gate_c_manifest_path=locks["gate_c_path"],
            repo_root=locks["repo"],
        )

    # Phase 2 refused if decision-level SHA-256 mismatches.
    with pytest.raises(LockManifestError):
        AuroraBPReader(
            ds,
            "oscillometric",
            dev_list_path=info["dev_list"],
            stage=AccessStage.UNBLINDED_ANALYSIS,
            gate_c_manifest_path=locks["gate_c_path"],
            counts_file_path=counts_file,
            decision_level_path=decision_path,
            expected_decision_level_sha256="0" * 64,
            repo_root=locks["repo"],
        )

    # Phase 2 refused if counts file on disk mismatches counts_file_sha256.
    bad_counts = tmp_path / "wrong_counts.json"
    bad_counts.write_text("{}\n", encoding="utf-8")
    with pytest.raises(LockManifestError):
        AuroraBPReader(
            ds,
            "oscillometric",
            dev_list_path=info["dev_list"],
            stage=AccessStage.UNBLINDED_ANALYSIS,
            gate_c_manifest_path=locks["gate_c_path"],
            counts_file_path=bad_counts,
            decision_level_path=decision_path,
            expected_decision_level_sha256=decision_sha,
            repo_root=locks["repo"],
        )

    # Phase 2 succeeds with verified decision-level file (nominal).
    analysis_reader = AuroraBPReader(
        ds,
        "oscillometric",
        dev_list_path=info["dev_list"],
        stage=AccessStage.UNBLINDED_ANALYSIS,
        gate_c_manifest_path=locks["gate_c_path"],
        expected_gate_c_manifest_sha256=locks["gate_c_sha256"],
        counts_file_path=counts_file,
        decision_level_path=decision_path,
        expected_decision_level_sha256=decision_sha,
        repo_root=locks["repo"],
    )
    assert analysis_reader.decision_level is not None
    assert analysis_reader.decision_level.allows_confirmatory_tests
    assert analysis_reader.decision_level.holm_levels == (0.0125, 0.025)
    a_cat = analysis_reader.load_catalog()
    e1_init = a_cat.participants[info["pid_eval_1"]].get_visit("initial").measurements[0]
    assert e1_init.sbp == pytest.approx(124.5)
    assert e1_init.dbp == pytest.approx(81.0)
    assert e1_init.duration is None  # non-dev duration still never read
    wf_e1 = analysis_reader.read_waveform(e1_init)
    assert wf_e1.n_samples == 25
    assert not hasattr(wf_e1, "pressure")
    audit = analysis_reader.build_audit_record()
    assert audit["decision_level_sha256"] == decision_sha
    assert audit["decision_level_status"] == "nominal"
    assert audit["counts_file_sha256"] == counts_file_sha

    # Also verify descriptive_only status is accepted and flags confirmatory tests off.
    desc_path = locks["manifests_dir"] / "decision_descriptive.json"
    desc_sha = write_canonical_json(
        desc_path,
        {
            "schema_version": DECISION_LEVEL_SCHEMA,
            "dataset": "aurora_bp",
            "counts_file_sha256": counts_file_sha,
            "gate_c_manifest_sha256": locks["gate_c_sha256"],
            "git_commit": locks["code_commit"],
            "status": "descriptive_only",
            "alpha_one_sided": None,
            "holm_levels": None,
        },
    )
    desc_reader = AuroraBPReader(
        ds,
        "oscillometric",
        dev_list_path=info["dev_list"],
        stage=AccessStage.UNBLINDED_ANALYSIS,
        gate_c_manifest_path=locks["gate_c_path"],
        counts_file_path=counts_file,
        decision_level_path=desc_path,
        expected_decision_level_sha256=desc_sha,
        repo_root=locks["repo"],
    )
    assert desc_reader.decision_level is not None
    assert not desc_reader.decision_level.allows_confirmatory_tests

    # Inconsistent status vs alpha_one_sided is rejected.
    bad_dec_path = locks["manifests_dir"] / "decision_bad.json"
    bad_dec_sha = write_canonical_json(
        bad_dec_path,
        {
            "schema_version": DECISION_LEVEL_SCHEMA,
            "dataset": "aurora_bp",
            "counts_file_sha256": counts_file_sha,
            "gate_c_manifest_sha256": locks["gate_c_sha256"],
            "git_commit": locks["code_commit"],
            "status": "nominal",
            "alpha_one_sided": 0.015,
            "holm_levels": [0.0075, 0.015],
        },
    )
    with pytest.raises(LockManifestError):
        AuroraBPReader(
            ds,
            "oscillometric",
            dev_list_path=info["dev_list"],
            stage=AccessStage.UNBLINDED_ANALYSIS,
            gate_c_manifest_path=locks["gate_c_path"],
            counts_file_path=counts_file,
            decision_level_path=bad_dec_path,
            expected_decision_level_sha256=bad_dec_sha,
            repo_root=locks["repo"],
        )

    # Negative lock tests:
    # 1. Wrong Python version in env lock check -> rejected.
    with pytest.raises(LockManifestError):
        AuroraBPReader(
            ds,
            "oscillometric",
            dev_list_path=info["dev_list"],
            stage=AccessStage.UNBLINDED_COUNT,
            gate_c_manifest_path=locks["gate_c_path"],
            repo_root=locks["repo"],
            python_version="3.10.0",
        )

    # 2. Wrong package version -> rejected.
    with pytest.raises(LockManifestError):
        AuroraBPReader(
            ds,
            "oscillometric",
            dev_list_path=info["dev_list"],
            stage=AccessStage.UNBLINDED_COUNT,
            gate_c_manifest_path=locks["gate_c_path"],
            repo_root=locks["repo"],
            package_version_getter=lambda name: "0.0.0",
        )

    # 3. Wrong OSF-expected Gate C manifest SHA-256 -> rejected.
    with pytest.raises(LockManifestError):
        AuroraBPReader(
            ds,
            "oscillometric",
            dev_list_path=info["dev_list"],
            stage=AccessStage.UNBLINDED_COUNT,
            gate_c_manifest_path=locks["gate_c_path"],
            expected_gate_c_manifest_sha256="f" * 64,
            repo_root=locks["repo"],
        )

    # 4. Dirty working tree (untracked file) -> rejected.
    stray = locks["repo"] / "untracked.txt"
    stray.write_text("dirty\n", encoding="utf-8")
    with pytest.raises(LockManifestError):
        AuroraBPReader(
            ds,
            "oscillometric",
            dev_list_path=info["dev_list"],
            stage=AccessStage.UNBLINDED_COUNT,
            gate_c_manifest_path=locks["gate_c_path"],
            repo_root=locks["repo"],
        )
    stray.unlink()

    # 5. Modified tracked code file -> rejected.
    orig_code = locks["code_file"].read_text(encoding="utf-8")
    locks["code_file"].write_text(orig_code + "# sneaky edit\n", encoding="utf-8")
    with pytest.raises(LockManifestError):
        AuroraBPReader(
            ds,
            "oscillometric",
            dev_list_path=info["dev_list"],
            stage=AccessStage.UNBLINDED_COUNT,
            gate_c_manifest_path=locks["gate_c_path"],
            repo_root=locks["repo"],
        )
    locks["code_file"].write_text(orig_code, encoding="utf-8")

    # 6. Ancestor commit (HEAD moved one commit past code_commit) -> rejected!
    extra = locks["repo"] / "notes.txt"
    extra.write_text("later commit\n", encoding="utf-8")
    _git(locks["repo"], "add", "notes.txt")
    _git(locks["repo"], "commit", "-m", "chore: move head past locked commit")
    with pytest.raises(LockManifestError):
        AuroraBPReader(
            ds,
            "oscillometric",
            dev_list_path=info["dev_list"],
            stage=AccessStage.UNBLINDED_COUNT,
            gate_c_manifest_path=locks["gate_c_path"],
            repo_root=locks["repo"],
        )


# ---------------------------------------------------------------------------
# 3. Direct ZIP reading (no disk extraction), hierarchy, dev draw, inventory, guard
# ---------------------------------------------------------------------------


def test_direct_zip_reading_extracts_nothing_to_disk(tmp_path):
    ds = tmp_path / "aurora_zip"
    info = _build_synthetic_aurora_dir(ds, numeric_bp=False)
    before = sorted(p.relative_to(ds).as_posix() for p in ds.rglob("*"))

    reader = AuroraBPReader(ds, "oscillometric", dev_list_path=info["dev_list"])
    catalog = reader.load_catalog()
    dev_rec = catalog.participants[info["pid_dev"]].get_visit("initial").measurements[0]
    wf = reader.read_waveform(dev_rec)
    assert wf.n_samples == 25
    reader.check_waveform_integrity()

    after = sorted(p.relative_to(ds).as_posix() for p in ds.rglob("*"))
    assert before == after


def test_hierarchy_sorting_visits_and_missing_datetime(tmp_path):
    ds = tmp_path / "aurora_hier"
    info = _build_synthetic_aurora_dir(ds, numeric_bp=False)
    reader = AuroraBPReader(ds, "oscillometric", dev_list_path=info["dev_list"])
    catalog = reader.load_catalog()

    assert catalog.n_participants == 3
    assert catalog.n_dev_participants == 1
    assert catalog.n_non_dev_participants == 2
    assert catalog.total_rows == 7

    e1 = catalog.participants[info["pid_eval_1"]]
    assert not e1.is_dev
    assert set(e1.visits.keys()) == {"initial", "return"}
    ret_visit = e1.get_visit("return")
    assert ret_visit is not None
    assert len(ret_visit.measurements) == 2
    lap = ret_visit.by_name("Sitting arm lap")[0]
    assert lap.date_time is None
    assert lap.date_time_raw == ""
    down = ret_visit.by_name("Sitting arm down")[0]
    assert not down.waveforms_generated
    assert down.optical_quality == pytest.approx(-1.0)


def test_dev_pid_draw_determinism_and_list_sha256(tmp_path):
    pids = [f"o{i:05d}" for i in range(548)]
    drawn_1 = draw_dev_pids(pids, seed=20261208)
    drawn_2 = draw_dev_pids(reversed(pids), seed=20261208)
    assert drawn_1 == drawn_2
    assert len(drawn_1) == 28  # ceil(0.05 * 548) == 28 (matches SAP section 3.1)

    path = tmp_path / "dev_osc.txt"
    payload = format_dev_pid_list(drawn_1)
    path.write_bytes(payload)
    expected_sha = hashlib.sha256(payload).hexdigest()

    loaded, actual_sha = load_dev_pid_list(path, expected_sha256=expected_sha)
    assert loaded == frozenset(drawn_1)
    assert actual_sha == expected_sha

    with pytest.raises(InventoryError):
        load_dev_pid_list(path, expected_sha256="0" * 64)


def test_inventory_hashes_and_mismatch_detection(tmp_path):
    ds = tmp_path / "aurora_inv"
    _build_synthetic_aurora_dir(ds, numeric_bp=False)

    inv = inventory_aurora_bp(ds, require_all_zenodo_files=True)
    assert inv.missing_expected_files == ()
    by_path = inv.by_path()

    # Independently verify SHA-256 & MD5 on measurements TSV and ZIP.
    for fname in ("measurements_oscillometric.tsv", "measurements_oscillometric.zip"):
        raw = (ds / fname).read_bytes()
        assert by_path[fname].size_bytes == len(raw)
        assert by_path[fname].sha256 == hashlib.sha256(raw).hexdigest()
        assert by_path[fname].md5 == hashlib.md5(raw).hexdigest()

    assert by_path["participants.tsv"].metadata == {"row_count": 3}
    assert by_path["features.tsv"].metadata == {
        "columns": ["pid", "phase", "measurement", "rPAT", "delta_sbp"]
    }
    assert by_path["measurements_oscillometric.zip"].metadata == {
        "member_count": 6,
        "tsv_member_count": 6,
    }
    assert by_path["measurements_oscillometric.tsv"].metadata["unique_pid_count"] == 3

    # Expected hash verification passes on exact match, fails on mismatch.
    expected = {fname: by_path[fname].sha256 for fname in by_path}
    inventory_aurora_bp(ds, expected_sha256=expected)

    expected["README.md"] = "0" * 64
    with pytest.raises(InventoryError):
        inventory_aurora_bp(ds, expected_sha256=expected)


def test_single_source_guard_blocks_two_datasets_in_one_process(tmp_path):
    ds = tmp_path / "aurora_guard"
    info = _build_synthetic_aurora_dir(ds, numeric_bp=False)

    # Loading Aurora-BP binds the process to "aurora_bp".
    AuroraBPReader(ds, "oscillometric", dev_list_path=info["dev_list"])
    assert active_dataset_source() == "aurora_bp"

    # Second Aurora-BP call (inventory or other protocol) is allowed.
    inventory_aurora_bp(ds)

    # Attempting to load CAS-BP in the same process is refused.
    with pytest.raises(DatasetSourceConflictError):
        claim_dataset_source("cas_bp")

    # Reverse order: if CAS-BP is active first, Aurora-BP reader & inventory are refused.
    reset_dataset_source()
    claim_dataset_source("cas_bp")
    with pytest.raises(DatasetSourceConflictError):
        AuroraBPReader(ds, "oscillometric", dev_list_path=info["dev_list"])
    with pytest.raises(DatasetSourceConflictError):
        inventory_aurora_bp(ds)


def test_valid_and_extreme_cuff_rules():
    assert is_valid_cuff(120.0, 80.0)
    assert is_valid_cuff(270.0, 110.0)  # extreme but physically valid (not dropped!)
    assert not is_valid_cuff(80.0, 80.0)
    assert not is_valid_cuff(70.0, 90.0)
    assert not is_valid_cuff(-1.0, -2.0)
    assert not is_valid_cuff(None, 80.0)
    assert not is_valid_cuff(float("nan"), 80.0)

    assert not is_extreme_cuff(120.0, 80.0)
    assert is_extreme_cuff(265.0, 80.0)
    assert is_extreme_cuff(55.0, 40.0)
    assert is_extreme_cuff(120.0, 165.0)
    assert is_extreme_cuff(120.0, 25.0)


def test_inventory_cli_script_writes_blinded_json_and_refuses_overwrite(tmp_path):
    from scripts.inventory_aurora_bp import main as cli_main

    ds = tmp_path / "aurora_cli"
    info = _build_synthetic_aurora_dir(ds, numeric_bp=False)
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
    raw = out.read_text(encoding="utf-8")
    _assert_no_forbidden_text(raw)
    report = json.loads(raw)
    assert report["schema_version"] == "aurora-bp-inventory-v1"
    assert report["waveform_integrity"]["passed"] == 6

    # Refuses to overwrite existing output.
    with pytest.raises(SystemExit):
        cli_main(["--dataset-dir", str(ds), "--output", str(out)])
