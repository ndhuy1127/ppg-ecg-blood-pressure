"""A small folder laid out like Aurora-BP (SYNTHETIC), for the tests of paper 1.

Every cell that must never be read holds a ``FORBIDDEN_...`` word, so a test can look
for it in whatever comes out. No file of the real dataset is involved.
"""

from __future__ import annotations

from pathlib import Path
import zipfile

import numpy as np

import software.data_io.aurora_bp as aurora_mod
from software.data_io.aurora_bp import format_dev_pid_list
from software.data_io.paper1_guard import sha256_bytes_file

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


def waveform_tsv(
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


def full_physiological_waveform_tsv(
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


def register_dev_lists(monkeypatch, osc_sha: str, ausc_sha: str) -> None:
    monkeypatch.setattr(
        aurora_mod,
        "REGISTERED_DEV_LIST_SHA256",
        {"oscillometric": {"full": osc_sha}, "auscultatory": {"full": ausc_sha}},
    )


def build_synthetic_aurora_dir(
    root: Path,
    monkeypatch,
    *,
    numeric_bp: bool = False,
    protocol: str = "oscillometric",
    full_waveforms: bool = False,
) -> dict:
    """Create a synthetic Aurora-BP directory with forbidden sentinels embedded.

    The cuffs of the development group are never read, so they are sentinels even
    with ``numeric_bp``, and so is what that group said about itself.
    ``full_waveforms`` gives 112 s recordings and a fourth person whose return file
    holds text where a number belongs.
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
    secret = "FORBIDDEN_PARTICIPANT_222"
    about = {pid: [secret] * 7 for pid in (pid_dev, pid_eval_1, pid_eval_2)}
    if numeric_bp:
        about[pid_eval_1] = ["58", secret, "70", "180.5", "M", "managed", "1"]
        about[pid_eval_2] = ["", secret, "0", "150", "X", "unknown", "maybe"]
    columns = "pid age aurora_size height weight gender self_report_htn cvd_meds"
    (root / "participants.tsv").write_text(
        "\t".join(columns.split())
        + "\n"
        + "".join("\t".join([pid, *cells]) + "\n" for pid, cells in about.items()),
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
        full_physiological_waveform_tsv() if full_waveforms else waveform_tsv(25, 500.0)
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
    register_dev_lists(monkeypatch, osc_sha=osc_sha, ausc_sha=ausc_sha)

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


def assert_no_forbidden_text(blob: str, sentinels=FORBIDDEN_SENTINELS) -> None:
    for token in sentinels:
        assert token not in blob, f"Leaked forbidden sentinel {token!r}"
