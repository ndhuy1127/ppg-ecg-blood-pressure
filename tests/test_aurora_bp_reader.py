"""Tests for the blinded Aurora-BP reader, SHA-256 inventory, and Paper 1 guard.

Covers SAP paper 1 sections 2, 3.1, 3.2, 5, 6 and 7 (updated 2026-12-20):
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
- Gate B / Gate C raw-byte manifest hashing (no LF normalisation), mandatory
  expected hashes, internal repo/Python/package resolution;
- ``paper1-release-v1`` (CAS-BP waiting rule) before both Phase 1 & Phase 2;
- Phase-1 full-pipeline ``run_aurora_unblinded_count`` across both protocols
  using ``paper1_models.outer_folds`` (seed 20261209) writing ONLY the combined
  ``paper1-unmask-counts-v1`` file and audit log (zero cuff-failure summaries);
- ``verify_decision_level`` recomputing Clopper-Pearson upper bounds, criteria
  (a)/(b), alpha' grid search, confirmation, and ``status`` from 192 size_runs;
- process-level single-source guard blocking a second dataset in one process.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import zipfile

import numpy as np
import pytest

from software._provenance import text_file_sha256
import software.data_io.aurora_bp as aurora_mod
from software.data_io.aurora_bp import (
    SEED_OUTER,
    AuroraBPFormatError,
    AuroraBPReader,
    InventoryError,
    MeasurementRecord,
    _split_checked_row,
    draw_dev_pids,
    format_dev_pid_list,
    inspect_features_header_file,
    inventory_aurora_bp,
    is_extreme_cuff,
    is_valid_cuff,
    load_dev_pid_list,
    run_aurora_unblinded_count,
)
import software.data_io.paper1_guard as guard_mod
from software.data_io.paper1_guard import (
    DECISION_LEVEL_SCHEMA,
    ENV_LOCK_SCHEMA,
    EXPECTED_OUTCOMES,
    EXPECTED_RHOS,
    EXPECTED_SCENARIOS,
    EXPECTED_SEED_SETS,
    EXPECTED_SEEDS,
    EXPECTED_SIZE_A_VALUES,
    GATE_B_SCHEMA,
    GATE_C_SCHEMA,
    RELEASE_RECORD_SCHEMA,
    SIZE_N_RUNS,
    UNMASK_COUNTS_SCHEMA,
    AccessStage,
    BlindingViolationError,
    DatasetSourceConflictError,
    LockManifestError,
    active_dataset_source,
    claim_dataset_source,
    clopper_pearson_upper_95,
    reset_dataset_source,
    sha256_bytes_file,
    verify_decision_level,
    verify_gate_b_manifest,
    verify_release_record,
    write_canonical_json,
)
from software.evaluation.paper1_models import outer_folds as model_outer_folds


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


def _build_synthetic_aurora_dir(
    root: Path,
    monkeypatch,
    *,
    numeric_bp: bool = False,
    protocol: str = "oscillometric",
    full_waveforms: bool = False,
) -> dict:
    """Create a synthetic Aurora-BP directory with forbidden sentinels embedded."""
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

    sbp_dev = "118.0" if numeric_bp else "FORBIDDEN_SBP_991"
    dbp_dev = "76.0" if numeric_bp else "FORBIDDEN_DBP_882"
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
        f"{a_dev}\tinitial\tSeated calibration 1\t2018-01-01 08:00:00\t{a_sbp}\t{a_dbp}\tFORBIDDEN_OBS_773\t40.0\tFORBIDDEN_PQ_664\t0.9\t\t0\n"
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


def _git(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=repo, text=True).strip()


def _make_size_runs(
    *,
    check_reject_by_a: Mapping[str, int] | None = None,
    confirm_reject_by_a: Mapping[str, int] | None = None,
) -> list[dict]:
    """Build a complete 192-entry ``size_runs`` list with exact Clopper-Pearson bounds."""
    default_check = {a: 20 for a in EXPECTED_SIZE_A_VALUES}
    default_confirm = {a: 20 for a in EXPECTED_SIZE_A_VALUES}
    if check_reject_by_a:
        default_check.update(check_reject_by_a)
    if confirm_reject_by_a:
        default_confirm.update(confirm_reject_by_a)

    entries = []
    for seed_set in EXPECTED_SEED_SETS:
        mapping = default_check if seed_set == "check" else default_confirm
        for rho in EXPECTED_RHOS:
            for outcome in EXPECTED_OUTCOMES:
                for scenario in EXPECTED_SCENARIOS:
                    for a_str in sorted(EXPECTED_SIZE_A_VALUES):
                        x = int(mapping[a_str])
                        entries.append(
                            {
                                "seed_set": seed_set,
                                "rho": rho,
                                "outcome": outcome,
                                "scenario": scenario,
                                "a": a_str,
                                "n_runs": SIZE_N_RUNS,
                                "n_reject": x,
                                "cp_upper": clopper_pearson_upper_95(x, SIZE_N_RUNS),
                            }
                        )
    return entries


def _create_locked_git_repo(tmp_path: Path, monkeypatch) -> dict:
    """Create a real temporary git repo with Gate B, Gate C, env lock & release record."""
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
    gate_b_sha = write_canonical_json(
        gate_b_path,
        {
            "schema_version": GATE_B_SCHEMA,
            "sap_commit": sap_commit,
            "sap_path": "docs/protocol/sap_paper1_v0.md",
            "sap_sha256": text_file_sha256(sap),
            "config_path": "configs/analysis/paper1_v1.json",
            "config_sha256": text_file_sha256(cfg),
            "osf_registration": "https://osf.io/synthetic-test",
        },
    )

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

    sig_cfg = manifests_dir / "selected_signal_config.json"
    sig_cfg_sha = write_canonical_json(sig_cfg, {"config_id": "C0"})

    gate_c_path = manifests_dir / "gate_c_manifest.json"
    gate_c_sha = write_canonical_json(
        gate_c_path,
        {
            "schema_version": GATE_C_SCHEMA,
            "gate_b_manifest_path": str(gate_b_path),
            "gate_b_manifest_sha256": gate_b_sha,
            "code_commit": code_commit,
            "code_files": {
                "software/data_io/aurora_bp.py": text_file_sha256(code_file),
            },
            "signal_config_path": str(sig_cfg),
            "signal_config_sha256": sig_cfg_sha,
            "env_lock_path": "configs/analysis/paper1_env_lock.json",
            "env_lock_sha256": text_file_sha256(env_lock),
        },
    )

    release_path = manifests_dir / "release_record.json"
    release_sha = write_canonical_json(
        release_path,
        {
            "schema_version": RELEASE_RECORD_SCHEMA,
            "created_date": "2027-02-21",
            "aurora_gate_c_manifest_sha256": gate_c_sha,
            "cas_bp_state": "gate_c_passed",
            "cas_bp_gate_c_manifest_sha256": "a" * 64,
        },
    )

    # Point guard's internal repo resolver to the temporary git repo.
    monkeypatch.setattr(guard_mod, "_repo_root", lambda: repo)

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
        "gate_b_sha256": gate_b_sha,
        "gate_c_path": gate_c_path,
        "gate_c_sha256": gate_c_sha,
        "release_path": release_path,
        "release_sha256": release_sha,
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
# 2. All three access stages, fixed dry-run vocabulary, release & decision gates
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
        reader.run_gate_c_dry_run(lambda r, w, y: {"status": "ok"}, seed=1)


def test_stage2_gate_b_to_c_fixed_dry_run_vocab_and_byte_hash(tmp_path, monkeypatch):
    ds = tmp_path / "aurora_s2"
    info = _build_synthetic_aurora_dir(ds, monkeypatch, numeric_bp=False)
    locks = _create_locked_git_repo(tmp_path, monkeypatch)

    # Gate B manifest hash is raw-byte (CRLF vs LF differs!).
    crlf_manifest = tmp_path / "gate_b_crlf.json"
    lf_bytes = locks["gate_b_path"].read_bytes()
    crlf_manifest.write_bytes(lf_bytes.replace(b"\n", b"\r\n"))
    with pytest.raises(LockManifestError):
        verify_gate_b_manifest(
            crlf_manifest, expected_manifest_sha256=locks["gate_b_sha256"]
        )

    reader = AuroraBPReader(
        ds,
        "oscillometric",
        dev_list_path=info["dev_list"],
        stage=AccessStage.GATE_B_TO_GATE_C,
        gate_b_manifest_path=locks["gate_b_path"],
        expected_gate_b_manifest_sha256=locks["gate_b_sha256"],
    )
    catalog = reader.load_catalog()
    nondev_rec = (
        catalog.participants[info["pid_eval_1"]].get_visit("initial").measurements[0]
    )
    with pytest.raises(BlindingViolationError):
        reader.read_waveform(nondev_rec)

    summary = reader.run_gate_c_dry_run(
        lambda r, w, y: {"status": "ok", "flags": ["ppg_ok", "pat_ok"]},
        seed=20261217,
    )
    assert summary.subjects_processed == 2
    assert summary.rows_processed == 4
    assert summary.status_counts == {"ok": 4}
    assert summary.flag_counts == {"pat_ok": 4, "ppg_ok": 4}

    # Free-form status or flag outside fixed vocabulary is rejected!
    with pytest.raises(BlindingViolationError):
        reader.run_gate_c_dry_run(
            lambda r, w, y: {"status": "pat=195.2"},
            seed=1,
        )
    with pytest.raises(BlindingViolationError):
        reader.run_gate_c_dry_run(
            lambda r, w, y: {"status": "ok", "flags": ["sbp=142"]},
            seed=1,
        )

    # Processor exceptions record ONLY exception type name.
    err_summary = reader.run_gate_c_dry_run(
        lambda r, w, y: (_ for _ in ()).throw(ValueError("SECRET_SIGNAL_12345")),
        seed=1,
    )
    assert err_summary.error_type_counts == {"ValueError": 4}
    assert "SECRET_SIGNAL_12345" not in json.dumps(err_summary.to_dict())


def test_release_record_enforces_cas_bp_cutoff_and_gate_c(tmp_path, monkeypatch):
    locks = _create_locked_git_repo(tmp_path, monkeypatch)

    # not_received_by_cutoff BEFORE 2027-02-21 VN time -> rejected!
    cutoff_rel = tmp_path / "release_cutoff.json"
    cutoff_sha = write_canonical_json(
        cutoff_rel,
        {
            "schema_version": RELEASE_RECORD_SCHEMA,
            "created_date": "2027-02-20",
            "aurora_gate_c_manifest_sha256": locks["gate_c_sha256"],
            "cas_bp_state": "not_received_by_cutoff",
        },
    )
    monkeypatch.setattr(guard_mod, "_current_vn_date", lambda: date(2027, 2, 20))
    with pytest.raises(LockManifestError):
        verify_release_record(
            cutoff_rel,
            expected_release_sha256=cutoff_sha,
            expected_aurora_gate_c_sha256=locks["gate_c_sha256"],
        )

    # On 2027-02-21 VN time -> accepted!
    monkeypatch.setattr(guard_mod, "_current_vn_date", lambda: date(2027, 2, 21))
    verified = verify_release_record(
        cutoff_rel,
        expected_release_sha256=cutoff_sha,
        expected_aurora_gate_c_sha256=locks["gate_c_sha256"],
    )
    assert verified.cas_bp_state == "not_received_by_cutoff"

    # gate_c_passed missing cas_bp_gate_c_manifest_sha256 -> rejected!
    bad_rel = tmp_path / "release_bad.json"
    bad_sha = write_canonical_json(
        bad_rel,
        {
            "schema_version": RELEASE_RECORD_SCHEMA,
            "created_date": "2027-01-30",
            "aurora_gate_c_manifest_sha256": locks["gate_c_sha256"],
            "cas_bp_state": "gate_c_passed",
        },
    )
    with pytest.raises(LockManifestError):
        verify_release_record(
            bad_rel,
            expected_release_sha256=bad_sha,
            expected_aurora_gate_c_sha256=locks["gate_c_sha256"],
        )


def test_stage3_full_unblinded_count_decision_recomputation_and_analysis(
    tmp_path, monkeypatch
):
    ds = tmp_path / "aurora_s3"
    info = _build_synthetic_aurora_dir(
        ds, monkeypatch, numeric_bp=True, full_waveforms=True
    )
    locks = _create_locked_git_repo(tmp_path, monkeypatch)

    # Phase 1: full pipeline across BOTH protocols, seed_outer = 20261209!
    counts_file = tmp_path / "unmask_counts.json"
    audit_log_file = tmp_path / "unblind_count_audit.json"
    out = run_aurora_unblinded_count(
        ds,
        dev_list_auscultatory=info["dev_list_ausc"],
        dev_list_oscillometric=info["dev_list"],
        gate_c_manifest_path=locks["gate_c_path"],
        expected_gate_c_manifest_sha256=locks["gate_c_sha256"],
        release_record_path=locks["release_path"],
        expected_release_sha256=locks["release_sha256"],
        counts_output_path=counts_file,
        audit_log_output_path=audit_log_file,
        fixed_ppg_polarity=1,
        seed_outer=SEED_OUTER,
    )
    assert SEED_OUTER == 20261209
    raw_counts_text = counts_file.read_text(encoding="utf-8")
    assert b"\r\n" not in counts_file.read_bytes()
    counts_payload = json.loads(raw_counts_text)
    assert counts_payload["schema_version"] == UNMASK_COUNTS_SCHEMA
    assert counts_payload["dataset"] == "aurora_bp"
    assert counts_payload["gate_c_manifest_sha256"] == locks["gate_c_sha256"]
    assert counts_payload["git_commit"] == locks["code_commit"]
    assert set(counts_payload["protocols"].keys()) == {"auscultatory", "oscillometric"}

    # Verify outer_fold matches paper1_models.outer_folds(..., 20261209) AND exact scored counts:
    # pid_eval_1 has valid baseline+return -> [1]; pid_eval_2 has invalid baseline cuff -> [0].
    expected_osc_folds = model_outer_folds(
        [info["pid_eval_1"], info["pid_eval_2"]], SEED_OUTER
    )
    osc_rows = counts_payload["protocols"]["oscillometric"]
    assert osc_rows == [
        {
            "outer_fold": expected_osc_folds[info["pid_eval_1"]],
            "pid": info["pid_eval_1"],
            "scored_rows_by_day": [1],
        },
        {
            "outer_fold": expected_osc_folds[info["pid_eval_2"]],
            "pid": info["pid_eval_2"],
            "scored_rows_by_day": [0],
        },
    ]
    ausc_rows = counts_payload["protocols"]["auscultatory"]
    assert ausc_rows == [
        {"outer_fold": 0, "pid": info["a_eval"], "scored_rows_by_day": [1]}
    ]
    # Phase 1 outputs NO cuff failure counts or BP values!
    assert "invalid_cuff" not in raw_counts_text
    assert "out_of_range" not in raw_counts_text
    assert "124.5" not in raw_counts_text
    assert audit_log_file.is_file()

    # Decision-level file (nominal pass, 192 size_runs).
    decision_path = locks["manifests_dir"] / "decision_nominal.json"
    decision_sha = write_canonical_json(
        decision_path,
        {
            "schema_version": DECISION_LEVEL_SCHEMA,
            "dataset": "aurora_bp",
            "protocol": "oscillometric",
            "counts_file_sha256": out.counts_file_sha256,
            "gate_c_manifest_sha256": locks["gate_c_sha256"],
            "git_commit": locks["code_commit"],
            "seeds": EXPECTED_SEEDS,
            "size_runs": _make_size_runs(),
            "status": "nominal",
            "reason_code": None,
            "alpha_one_sided": "0.025",
            "holm_levels": ["0.0125", "0.025"],
        },
    )

    # Phase 2 succeeds with verified release record + counts file + decision file.
    analysis_reader = AuroraBPReader(
        ds,
        "oscillometric",
        dev_list_path=info["dev_list"],
        stage=AccessStage.UNBLINDED_ANALYSIS,
        gate_c_manifest_path=locks["gate_c_path"],
        expected_gate_c_manifest_sha256=locks["gate_c_sha256"],
        release_record_path=locks["release_path"],
        expected_release_sha256=locks["release_sha256"],
        counts_file_path=counts_file,
        decision_level_path=decision_path,
        expected_decision_level_sha256=decision_sha,
    )
    assert analysis_reader.decision_level is not None
    assert analysis_reader.decision_level.allows_confirmatory_tests
    assert analysis_reader.decision_level.holm_levels == ("0.0125", "0.025")
    a_cat = analysis_reader.load_catalog()
    e1_init = (
        a_cat.participants[info["pid_eval_1"]].get_visit("initial").measurements[0]
    )
    assert e1_init.sbp == pytest.approx(124.5)
    assert e1_init.dbp == pytest.approx(81.0)
    assert not hasattr(analysis_reader.read_waveform(e1_init), "pressure")

    # Tampered status in decision file (claims alpha_prime when size_runs pass nominal) -> refused!
    tampered_dec = locks["manifests_dir"] / "decision_tampered.json"
    tampered_sha = write_canonical_json(
        tampered_dec,
        {
            "schema_version": DECISION_LEVEL_SCHEMA,
            "dataset": "aurora_bp",
            "protocol": "oscillometric",
            "counts_file_sha256": out.counts_file_sha256,
            "gate_c_manifest_sha256": locks["gate_c_sha256"],
            "git_commit": locks["code_commit"],
            "seeds": EXPECTED_SEEDS,
            "size_runs": _make_size_runs(),
            "status": "alpha_prime",
            "reason_code": "nominal_failed",
            "alpha_one_sided": "0.02",
            "holm_levels": ["0.01", "0.02"],
        },
    )
    with pytest.raises(LockManifestError):
        verify_decision_level(
            tampered_dec,
            expected_sha256=tampered_sha,
            expected_dataset="aurora_bp",
            expected_protocol="oscillometric",
            expected_gate_c_sha256=locks["gate_c_sha256"],
            expected_git_commit=locks["code_commit"],
            counts_file_path=counts_file,
        )

    # Valid alpha_prime selection (nominal fails check: 70 rejects at 0.025;
    # 0.0225 fails point: 60 rejects > 2.5%; 0.02 passes point & confirm!).
    ap_runs = _make_size_runs(
        check_reject_by_a={"0.025": 70, "0.0225": 60, "0.02": 40, "0.01": 15},
        confirm_reject_by_a={"0.02": 40, "0.01": 15},
    )
    ap_dec = locks["manifests_dir"] / "decision_ap.json"
    ap_sha = write_canonical_json(
        ap_dec,
        {
            "schema_version": DECISION_LEVEL_SCHEMA,
            "dataset": "aurora_bp",
            "protocol": "oscillometric",
            "counts_file_sha256": out.counts_file_sha256,
            "gate_c_manifest_sha256": locks["gate_c_sha256"],
            "git_commit": locks["code_commit"],
            "seeds": EXPECTED_SEEDS,
            "size_runs": ap_runs,
            "status": "alpha_prime",
            "reason_code": "nominal_failed",
            "alpha_one_sided": "0.02",
            "holm_levels": ["0.01", "0.02"],
        },
    )
    verified_ap = verify_decision_level(
        ap_dec,
        expected_sha256=ap_sha,
        expected_dataset="aurora_bp",
        expected_protocol="oscillometric",
        expected_gate_c_sha256=locks["gate_c_sha256"],
        expected_git_commit=locks["code_commit"],
        counts_file_path=counts_file,
    )
    assert verified_ap.status == "alpha_prime"
    assert verified_ap.alpha_one_sided == "0.02"

    # Confirmation fails on confirm seed set -> descriptive_only!
    fail_conf_runs = _make_size_runs(
        check_reject_by_a={"0.025": 70, "0.0225": 60, "0.02": 40, "0.01": 15},
        confirm_reject_by_a={"0.02": 80, "0.01": 15},
    )
    fc_dec = locks["manifests_dir"] / "decision_fc.json"
    fc_sha = write_canonical_json(
        fc_dec,
        {
            "schema_version": DECISION_LEVEL_SCHEMA,
            "dataset": "aurora_bp",
            "protocol": "oscillometric",
            "counts_file_sha256": out.counts_file_sha256,
            "gate_c_manifest_sha256": locks["gate_c_sha256"],
            "git_commit": locks["code_commit"],
            "seeds": EXPECTED_SEEDS,
            "size_runs": fail_conf_runs,
            "status": "descriptive_only",
            "reason_code": "alpha_prime_confirmation_failed",
            "alpha_one_sided": None,
            "holm_levels": None,
        },
    )
    verified_fc = verify_decision_level(
        fc_dec,
        expected_sha256=fc_sha,
        expected_dataset="aurora_bp",
        expected_protocol="oscillometric",
        expected_gate_c_sha256=locks["gate_c_sha256"],
        expected_git_commit=locks["code_commit"],
        counts_file_path=counts_file,
    )
    assert not verified_fc.allows_confirmatory_tests

    # Negative environment & git lock checks (via monkeypatch, never caller kwargs!).
    monkeypatch.setattr(guard_mod, "_current_python_version", lambda: "3.10.0")
    with pytest.raises(LockManifestError):
        AuroraBPReader(
            ds,
            "oscillometric",
            dev_list_path=info["dev_list"],
            stage=AccessStage.UNBLINDED_COUNT,
            gate_c_manifest_path=locks["gate_c_path"],
            expected_gate_c_manifest_sha256=locks["gate_c_sha256"],
            release_record_path=locks["release_path"],
            expected_release_sha256=locks["release_sha256"],
        )
    monkeypatch.setattr(guard_mod, "_current_python_version", platform.python_version)

    # Ancestor commit (HEAD moved past code_commit) -> rejected!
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
            expected_gate_c_manifest_sha256=locks["gate_c_sha256"],
            release_record_path=locks["release_path"],
            expected_release_sha256=locks["release_sha256"],
        )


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
    assert not is_valid_cuff(float("nan"), 80.0)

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
