"""RQ1 analysis (SAP v1) on SYNTHETIC per-cuff tables with known answers."""

import copy
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pytest

from scripts import run_rq1_analysis
from software.evaluation import rq1_analysis as ra
from software.evaluation import rq1_holm_loso as rh
from software.evaluation.mean_intervals import interval
from software.evaluation.rq1_sensitivity import CUFFS, draw_counts

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / "configs/analysis/rq1_analysis_v2.json").read_text())
FAST = {**CONFIG, "bootstrap": {**CONFIG["bootstrap"], "draws": 2000}}
PPG = CONFIG["models"]["ppg"]["features"]


def table(seed, n=20, sessions=2, sbp_pat=0.0, dbp_pat=0.0, drop=(), day_coupling=None):
    """Cuffs M0, M0, M1, M2 per session. True change: day effect (0 in session 1)
    plus M1 -4 / M2 +8 (SBP; DBP 0.6 x with its own day effect). PAT falls by
    ``sbp_pat`` ms per mmHg of the true SBP change and ``dbp_pat`` per mmHg of
    DBP; PPG features are weak and HR marks M2. ``drop``: (subject, session)
    removed. ``day_coupling``: the DBP day effect becomes ``day_coupling`` x the
    SBP one plus a quarter of its own draw (same random stream, so the other
    columns do not move)."""
    rng = np.random.default_rng(seed)
    rows = []
    for s in range(n):
        m2_s, m2_d = rng.normal(8, 3), rng.normal(5, 2)
        for k in range(1, sessions + 1):
            if (s, k) in drop:
                continue
            day_s = 0 if k == 1 else rng.normal(0, 5)
            day_d = 0 if k == 1 else rng.normal(0, 4)
            if day_coupling is not None and k > 1:
                day_d = day_coupling * day_s + 0.25 * day_d
            for c, phase in enumerate(CUFFS):
                ts = day_s + {"M0": 0, "M1": -4, "M2": m2_s}[phase]
                td = day_d + {"M0": 0, "M1": -2, "M2": m2_d}[phase]
                rows.append({
                    "subject_id": f"SYN_{s:02d}", "session_id": f"S{k:03d}",
                    "event_id": f"E{c + 1:02d}", "phase": phase, "status": "valid",
                    "safety_stop": 0, "source_type": "SYNTHETIC",
                    "sbp_mmhg": 120 + ts + rng.normal(0, 1.5),
                    "dbp_mmhg": 75 + td + rng.normal(0, 1.5),
                    "ppg_rise_time_ms": 150 + rng.normal(0, 5),
                    "ppg_width50_ms": 300 + rng.normal(0, 8),
                    "ppg_amplitude": 1000 + rng.normal(0, 30),
                    "ppg_hr_bpm": 70 + 10 * (phase == "M2") + rng.normal(0, 2),
                    "pat_ms": 220 - sbp_pat * ts - dbp_pat * td + rng.normal(0, 1.0),
                    "ecg_hr_bpm": 70 + rng.normal(0, 2), "ecg_rmssd_ms": 40 + rng.normal(0, 3),
                    "flags": ""})
    return rows


def conclusion(report, target):
    return report["main"]["targets"][target]["main_conclusion"]


def test_pat_helps_both_outputs():
    # Positive control, one seed: not a power estimate (SAP section 9 holds those).
    # With one evaluated session per subject (protocol section 3, 2026-11-19) the
    # DBP gain was not detected on this seed with independent day effects; coupling
    # the DBP day change to SBP makes the injected signal easier to detect.
    report = ra.analyze(table(1, sbp_pat=2.0, dbp_pat=1.0, day_coupling=0.6), FAST)
    for target in ("SBP", "DBP"):
        assert conclusion(report, target)["declared"]
        assert conclusion(report, target)["passes_at_975"]
        d = report["main"]["targets"][target]["contrasts"]["d"]
        # PAT carries SBP 2 ms/mmHg and DBP 1 ms/mmHg, so DBP gains less.
        assert d["ci_975"][1] < 0 and d["mean"] < (-1 if target == "SBP" else 0)
        # PAT tracks each person's change, so it also beats the phase baseline.
        assert report["main"]["targets"][target]["contrasts"]["d_phase"]["ci_95"][1] < 0


def test_pat_adds_nothing():
    report = ra.analyze(table(2), FAST)
    for target in ("SBP", "DBP"):
        assert not conclusion(report, target)["declared"]
        low, high = report["main"]["targets"][target]["contrasts"]["d"]["ci_975"]
        assert low <= 0 <= high  # the CI contains zero
    assert conclusion(report, "SBP")["reading"] == "delta_not_set"
    assert conclusion(report, "SBP")["within_delta"] is None


def test_subject_balanced_me_weighs_each_subject_once():
    # Two subjects: one with 1 cuff (error +4), one with 3 cuffs (error 0 each).
    # Pooled ME 1.0; subject-balanced ME (mean of per-subject MEs) 2.0.
    cuffs = [{"subject": s, "phase": "M0", "in_main": True, "delta_bp": (0.0, 0.0)}
             for s in ("SYN_A", "SYN_B", "SYN_B", "SYN_B")]
    preds = {("SBP", "m"): {id(c): (4.0 if c["subject"] == "SYN_A" else 0.0)
                            for c in cuffs}}
    entry = ra._model_table({"cuffs": cuffs}, preds, "SBP", ["m"])["m"]
    assert entry["all"]["me"] == pytest.approx(1.0)
    assert entry["all"]["me_subject_balanced"] == pytest.approx(2.0)
    assert entry["mae"] == pytest.approx(2.0)  # mean of MAE_s, the same weighting
    assert entry["M1"]["me_subject_balanced"] is None


def test_only_one_output_has_an_effect_holm():
    report = ra.analyze(table(3, sbp_pat=2.0), FAST)
    assert conclusion(report, "SBP")["declared"]
    assert not conclusion(report, "DBP")["declared"]
    # SBP passed step 1, so DBP was judged at 95 % (SAP section 6 step 2).
    assert conclusion(report, "DBP")["level_used"] == 0.95
    assert conclusion(report, "SBP")["level_used"] == 0.975


def test_holm_steps_and_delta_reading():
    assert ra.reading(-5, -3, 2) == "benefit_at_delta"
    assert ra.reading(-5, -1, 2) == "benefit_delta_uncertain"
    assert ra.reading(-1.5, -0.5, 2) == "benefit_within_delta"
    assert ra.reading(-1, 1, 2) == "equivalent"
    assert ra.reading(0.5, 1.5, 2) == "harm_within_delta"
    assert ra.reading(1, 3, 2) == "harm"
    assert ra.reading(-3, 3, 2) == "inconclusive"
    sbp, dbp = rh.holm(np.array([True]), np.array([False]), np.array([True]),
                       np.array([True]))
    assert sbp[0] and dbp[0]


def test_missing_cuffs_and_sessions_follow_sap_section_10():
    rows = table(4, sbp_pat=2.0, drop={(0, 2)})
    # Subject 1: session 1 has one valid computable cuff left -> session 1 fails.
    rows = [r for r in rows if not (r["subject_id"] == "SYN_01" and r["session_id"] == "S001"
                                    and r["event_id"] in ("E02", "E03", "E04"))]
    # Subject 2: ECG lost (no PAT, no ECG HR) on M1 and M2 of session 2; its two M0
    # cuffs still compute, so session 2 passes and half its cuffs lost ECG.
    for r in rows:
        if (r["subject_id"] == "SYN_02" and r["session_id"] == "S002"
                and r["event_id"] in ("E03", "E04")):
            r.update(pat_ms="", ecg_hr_bpm="")
    # Subject 5: PAT missing with ECG present (pairing failed): not an ECG loss.
    for r in rows:
        if (r["subject_id"], r["session_id"], r["event_id"]) == ("SYN_05", "S002", "E03"):
            r["pat_ms"] = ""
    # Subject 3: one cuff without a cuff result; it is dropped, not filled.
    for r in rows:
        if (r["subject_id"], r["session_id"], r["event_id"]) == ("SYN_03", "S002", "E01"):
            r.update(status="no_result", sbp_mmhg="", dbp_mmhg="")
    report = ra.analyze(rows, FAST)
    assert report["subjects"]["excluded"] == {"SYN_00": "session2_not_passing",
                                              "SYN_01": "session1_not_passing"}
    assert report["subjects"]["eligible"] == 18
    assert report["counts"]["ecg_loss_share"]["SYN_02"] == pytest.approx(0.5)
    assert report["counts"]["ecg_loss_share"]["SYN_05"] == 0
    assert report["counts"]["main_cuffs"] == 18 * 4 - 2 - 1 - 1
    skipped = report["counts"]["skipped_by_phase"]
    assert skipped["M0"]["not_valid"] == 1 and skipped["M1"]["valid_not_computable"] == 2
    # Endpoint 3 keeps the cuffs without PAT for PPG-only.
    assert report["secondary"]["3_ppg_only_all_cuffs"]["SBP"]["n_cuffs"] == 18 * 4 - 1


def test_safety_stops_are_kept_in_main_and_dropped_in_endpoint_7():
    rows = table(5, sbp_pat=2.0)
    for r in rows:
        if r["subject_id"] == "SYN_04" and r["phase"] == "M2" and r["session_id"] != "S001":
            r["safety_stop"] = 1
    report = ra.analyze(rows, FAST)
    assert report["counts"]["safety_stop_in_main"] == 1
    assert report["counts"]["main_cuffs"] == 20 * 4
    endpoint = report["secondary"]["7_without_safety_stops"]
    assert endpoint["rows_dropped"] == 1
    assert endpoint["main_cuffs"] == 20 * 4 - 1 and endpoint["main_cuffs_change"] == -1
    # Any 0/1 spelling counts; one reader for every 0/1 column.
    for r in rows:
        if r["safety_stop"] == 1:
            r["safety_stop"] = "true"
    again = ra.analyze(rows, FAST)["secondary"]["7_without_safety_stops"]
    assert again["rows_dropped"] == 1


def test_held_out_subject_never_enters_its_fold(monkeypatch):
    prep = ra.prepare(table(6, n=6, sbp_pat=1.0), FAST)
    seen = []
    ridge, phase = ra.loso_ridge, ra.phase_mean

    def spy_ridge(train, test, *args, **kwargs):
        seen.append(({c["subject"] for c in train}, {c["subject"] for c in test}))
        return ridge(train, test, *args, **kwargs)

    def spy_phase(train, test, *args, **kwargs):
        seen.append(({c["subject"] for c in train}, {c["subject"] for c in test}))
        return phase(train, test, *args, **kwargs)

    monkeypatch.setattr(ra, "loso_ridge", spy_ridge)
    monkeypatch.setattr(ra, "phase_mean", spy_phase)
    ra._fold_predictions(prep, FAST)
    assert seen and all(len(test) == 1 and not test & train for train, test in seen)


def test_held_out_labels_do_not_change_its_predictions():
    rows = table(7, n=6, sbp_pat=1.0)
    prep = ra.prepare(rows, FAST)
    preds, _, _ = ra._fold_predictions(prep, FAST)
    changed = copy.deepcopy(rows)
    for r in changed:
        if r["subject_id"] == "SYN_00" and r["session_id"] != "S001":
            r["sbp_mmhg"] += 30
    prep2 = ra.prepare(changed, FAST)
    preds2, _, _ = ra._fold_predictions(prep2, FAST)
    for model in ("ppg", "ppg_pat", "phase_mean", "constant", "phase_ppg_pat"):
        a = [preds[("SBP", model)][id(c)] for c in prep["cuffs"]
             if c["subject"] == "SYN_00" and c["in_main"]]
        b = [preds2[("SBP", model)][id(c)] for c in prep2["cuffs"]
             if c["subject"] == "SYN_00" and c["in_main"]]
        assert np.allclose(a, b)


def test_matches_rq1_holm_loso_on_the_same_data():
    sim = json.loads((ROOT / "configs/analysis/rq1_holm_loso_v1.json").read_text())["loso"]
    features = {**sim["features"], "pat": {**sim["features"]["pat"], "a": 0.15}}
    target = {"tau_day": 4.0, "m1_mean": -3.0, "m1_sd": 2.0, "sigma_cuff": 4.0}
    effect = {"m2_mean": 8.0, "m2_sd": 4.0}
    n, sessions = 10, 2
    reference, x = rh.simulate_loso_data(np.random.default_rng(11), 1, n, sessions,
                                         target, effect, features)
    expected = rh.loso_d(np.random.default_rng(11), 1, n, sessions, target, effect,
                         features, sim["base_features"], 1.0)
    names = list(features)
    rows = []
    for s in range(n):
        for k in range(sessions):
            for c, phase in enumerate(CUFFS):
                row = {"subject_id": f"SYN_{s:02d}", "session_id": f"S{k + 1:03d}",
                       "event_id": f"E{c + 1:02d}", "phase": phase, "status": "valid",
                       "safety_stop": 0, "source_type": "SYNTHETIC",
                       "sbp_mmhg": 120 + reference[0, s, k, c],
                       "dbp_mmhg": 80 + reference[0, s, k, c]}
                row.update({name: x[0, s, k, c, i] for i, name in enumerate(names)})
                rows.append(row)
    base = sim["base_features"]
    config = {**FAST, "models": {
        "ppg": {"features": base}, "ppg_pat": {"features": names},
        "phase_ppg": {"features": base, "phase_indicators": True},
        "phase_ppg_pat": {"features": names, "phase_indicators": True}}}
    report = ra.analyze(rows, config)
    contrasts = report["main"]["targets"]["SBP"]["contrasts"]
    for key in ("d", "d0", "d_phase"):
        got = np.array(list(contrasts[key]["per_subject"].values()))
        assert np.allclose(got, expected[key][0], atol=1e-9)
    assert report["secondary"]["SBP"]["10_pat_given_phase"]["mean_d"] == pytest.approx(
        expected["d_with_phase"][0].mean(), abs=1e-9)


def test_script_writes_report(tmp_path):
    rows = table(8, n=8, sbp_pat=2.0)
    path = tmp_path / "cuff_features.csv"
    columns = list(rows[0])
    with open(path, "w", encoding="utf-8", newline="") as handle:
        import csv

        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(FAST))
    report = run_rq1_analysis.run([path], config_path, tmp_path / "out")
    assert (tmp_path / "out" / "report.json").is_file()
    summary = (tmp_path / "out" / "summary.md").read_text()
    assert "SYNTHETIC input" in summary
    # SAP section 11: the per-subject ME is printed next to the pooled ME and SD.
    row = report["main"]["targets"]["SBP"]["models"]["ppg_pat"]
    assert ("| ME per subject | ME pooled cuffs | SD pooled cuffs | Subjects | Cuffs |"
            in summary)
    assert (f"| ppg_pat | {row['mae']:.2f} | {row['all']['me_subject_balanced']:.2f} | "
            f"{row['all']['me']:.2f} | {row['all']['sd']:.2f} | {row['n_subjects']} | "
            f"{row['all']['n']} |") in summary
    assert report["source_types"] == ["SYNTHETIC"]
    with pytest.raises(ValueError, match="exists"):
        run_rq1_analysis.run([path], config_path, tmp_path / "out")
    # Endpoint 8 and the limits of agreement (SAP section 11) are in the summary too.
    e = report["secondary"]["8_rq2b"]["SBP"]["ppg_pat"]["by_maneuver"]
    cells = [f"{e[k]:.2f} [{e[ci][0]:.2f}; {e[ci][1]:.2f}]" for k, ci in (
        ("mae_same_session", "ci_95_same_session"),
        ("mae_other_session", "ci_95_other_session"), ("mean_e", "ci_95"))]
    assert f"| SBP | ppg_pat | 8 | {' | '.join(cells)} |" in summary
    assert "Cuffs: session 1 M1 8, M2 8; later sessions M1 8, M2 8." in summary
    a = report["bland_altman"]["DBP"]["ppg"]
    low, high = a["ci_95"]["loa_low"]
    assert f"| {a['loa_low']:.2f} [{low:.2f}; {high:.2f}] |" in summary
    assert f"- DBP, ppg: lower {a['zou']['loa_low']:.2f} [" in summary
    # One row per cuff and outcome in the CSV: 32 main-set cuffs and 16 maneuver cuffs of
    # session 1; the MAE of the report comes back from it.
    csv_path = tmp_path / "out" / "cuff_predictions.csv"
    with open(csv_path, newline="", encoding="utf-8") as handle:
        written = list(csv.DictReader(handle))
    assert [sum(r["cuff_set"] == s for r in written) for s in (
        "main", "session1_maneuver")] == [2 * 32, 2 * 16]
    per = {}
    for r in written:
        if r["target"] == "SBP" and r["cuff_set"] == "main":
            per.setdefault(r["subject_id"], []).append(
                abs(float(r["ppg_pat"]) - float(r["delta_bp_mmhg"])))
    assert np.mean([np.mean(v) for v in per.values()]) == pytest.approx(row["mae"])
    assert "cuff_predictions" not in report
    assert report["provenance"]["cuff_predictions_sha256"] == run_rq1_analysis.sha256_file(
        csv_path)
    for name in ("d_by_subject", "delta_bp_by_phase", "bland_altman"):
        assert (tmp_path / "out" / f"{name}.png").read_bytes()[:4] == b"\x89PNG"
        assert (tmp_path / "out" / f"{name}.pdf").read_bytes()[:4] == b"%PDF"


def test_device_feature_table_has_every_model_column():
    from scripts.device_session import FEATURE_COLUMNS

    needed = {f for spec in CONFIG["models"].values() for f in spec["features"]}
    assert {ra.DERIVED.get(f, f) for f in needed} <= set(FEATURE_COLUMNS)
    for column in ("subject_id", "session_id", "event_id", "phase", "status",
                   "safety_stop", "led_readjusted", "pilot", "sbp_mmhg", "dbp_mmhg",
                   "flags", "source_type"):
        assert column in FEATURE_COLUMNS


def _real(rows):
    """Rows as the device feature table gives them: cuff-log-v2 columns, session 2
    14 days after session 1 (inside the 7-28 days of SAP section 2), and the recording
    names of the app, the same in every visit."""
    return [{**r, "source_type": "DEVICE", "led_readjusted": 0, "pilot": 0,
             "repeat_of_event_id": "", "repeat_reason": "",
             "recording": "meas1",
             "session_start_utc": ("2026-12-01T08:00:00+00:00" if r["session_id"] == "S001"
                                   else "2026-12-15T08:00:00+00:00")}
            for r in rows]


def _adjudication(rows, override=None):
    """One ``keep`` entry per recording of ``rows`` (two reviewers, one date);
    ``override`` maps (subject, raw session, recording) to changed fields."""
    out = {}
    for r in rows:
        key = (r["subject_id"], r["session_id"], r["recording"])
        # The local date at the site (UTC+07:00) of the recording start.
        local = (datetime.fromisoformat(r["session_start_utc"])
                 .astimezone(timezone(timedelta(hours=7))).date().isoformat())
        out.setdefault(key, {
            "subject_id": key[0], "recording": key[2], "raw_session_id": key[1],
            "adjudicated_session_id": key[1], "visit_date_local": local,
            "disposition": "keep",
            "reason": "", "evidence": "appointment log", "reviewer_1": "R1",
            "reviewer_2": "R2", "decided_date": "2027-05-20",
            **(override or {}).get(key, {})})
    return list(out.values())


def _adjudication_file(path, rows, override=None):
    import csv

    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=ra.ADJUDICATION_COLUMNS,
                                lineterminator="\n")
        writer.writeheader()
        writer.writerows(_adjudication(rows, override))
    return path


def _planned_visits(path, rows, extra=()):
    """The planned-visit log of ``rows``: both sessions of everyone, 2/1/1 cuffs."""
    from software.device.session_index import PLANNED_COLUMNS

    done = {(r["subject_id"], r["session_id"]) for r in rows}
    lines = [f"{s},{n},0,2026-12-01,2,1,1,{'done' if (s, n) in done else 'missed'},"
             f"{'' if (s, n) in done else 'withdrew'}"
             for s in sorted({s for s, _ in done}) for n in ("S001", "S002")]
    path.write_text("\n".join([",".join(PLANNED_COLUMNS), *lines, *extra, ""]),
                    encoding="utf-8")
    return path


def _visits(folder, rows):
    """The visit folders of ``rows`` as the finalizer leaves them: an empty table of the
    calibration recording ``cal1`` and the table of ``meas1``, each with its provenance,
    the locked cuff log, and the session index. Returns (tables, indexes)."""
    from software.device.session_ingest import sha256_file

    visits, tables, indexes = {}, [], []
    for r in rows:
        visits.setdefault((r["subject_id"], r["session_id"]), []).append(r)
    for (subject, session), own in sorted(visits.items()):
        visit, ingests = folder / subject / session, []
        for name, part in (("cal1", []), ("meas1", own)):
            path = visit / "ingest" / name / "cuff_features.csv"
            path.parent.mkdir(parents=True)
            _write(path, part or [dict.fromkeys(own[0], "")])
            if not part:               # the header alone: every such file is the same
                path.write_text(path.read_text().splitlines()[0] + "\n")
            _provenance(path, recording=name, session_index=0, subject_id=subject,
                        session_id=session)
            tables.append(path)
            ingests.append({"recording": name, "session_index": 0,
                            "table_sha256": sha256_file(path)})
        log = visit / "cuff_log.csv"
        log.write_text(f"{subject},{session}\n")
        (visit / "session_journal.jsonl").write_text(json.dumps(
            {"type": "cuff_log_locked", "sha256": sha256_file(log)}) + "\n")
        for name in ("cal1", "meas1"):
            (visit / name).mkdir()
            (visit / name / "session_manifest.json").write_text("{}")
        n = int(subject[-2:])
        person = {} if session != "S001" else {
            "participant": {"age_years": 20 + n, "sex": ("male", "female")[n % 2],
                            "handedness": "right", "arm_circumference_cm": 25.0 + n,
                            "cuff_size": "M"},
            "interarm": None if n == 2 else {"interarm_diff": n == 5},
            "left_arm_skipped": "declined" if n == 2 else None}
        indexes.append(visit / "session_index.json")
        indexes[-1].write_text(json.dumps({
            "version": "session-index-v2", "subject_id": subject, "session_id": session,
            "event_ids": sorted(r["event_id"] for r in own), "ingests": ingests,
            "led_locks": [[18, 36, 36]],
            "cuff_log_sha256": sha256_file(log), "pilot": False, "corrections": [],
            "interrupted_recordings": [], **person}))
    return tables, indexes


def _write(path, rows):
    import csv

    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return path


def test_real_data_gate_needs_locked_config_and_committed_files(tmp_path, monkeypatch):
    for name in ("software/evaluation/rq1_sensitivity.py", "software/_provenance.py",
                 "software/device/session_ingest.py", "software/device/features.py"):
        assert name in run_rq1_analysis.LOCKED
    path = _write(tmp_path / "cuff_features.csv", _real(table(8, n=8)))
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(FAST))
    with pytest.raises(ValueError, match="status must be LOCKED"):
        run_rq1_analysis.run([path], config_path, tmp_path / "a")
    # A LOCKED copy outside the repository is not the committed config.
    config_path.write_text(json.dumps({**FAST, "status": "LOCKED"}))
    with pytest.raises(ValueError, match="'config'"):
        run_rq1_analysis.run([path], config_path, tmp_path / "b")
    # Config accepted, one changed code file: refused, and the file is named.
    import scripts.run_b2_pulsedb as b2

    monkeypatch.setattr(b2, "committed_unchanged",
                        lambda repo, p: not str(p).endswith("features.py"))
    with pytest.raises(ValueError, match="software/device/features.py"):
        run_rq1_analysis.run([path], config_path, tmp_path / "c")
    assert not any((tmp_path / n).exists() for n in "abc")


def test_main_decision_needs_d_and_d0_and_follows_holm():
    def upper(sbp, dbp):
        return {t: {level: dict(zip(("d", "d0"), values[level]))
                    for level in (0.975, 0.95)}
                for t, values in (("SBP", sbp), ("DBP", dbp))}

    no = {0.975: (1.0, 1.0), 0.95: (1.0, 1.0)}
    # d below 0 at both levels, d0 not: nothing is declared.
    d_only = {0.975: (-1.0, 0.5), 0.95: (-1.0, 0.5)}
    out = ra.main_decision(upper(d_only, no))
    assert not out["SBP"]["declared"] and not out["SBP"]["passes_at_975"]
    # Both outcomes pass only at 95 %: Holm stops at step 1.
    at95 = {0.975: (-1.0, 0.2), 0.95: (-1.0, -0.1)}
    out = ra.main_decision(upper(at95, at95))
    assert not out["SBP"]["declared"] and not out["DBP"]["declared"]
    assert out["SBP"]["passes_at_95"] and out["SBP"]["level_used"] == 0.975
    # SBP passes at 97.5 %, DBP only at 95 %: both declared, DBP at 95 %.
    first = {0.975: (-1.0, -1.0), 0.95: (-1.0, -1.0)}
    out = ra.main_decision(upper(first, at95))
    assert out["SBP"]["declared"] and out["DBP"]["declared"]
    assert out["DBP"]["level_used"] == 0.95 and out["SBP"]["level_used"] == 0.975


def test_led_readjusted_on_one_cuff_removes_the_whole_session():
    rows = table(9, n=6, sbp_pat=1.0)
    for r in rows:
        if (r["subject_id"], r["session_id"], r["event_id"]) == ("SYN_01", "S002", "E03"):
            r["led_readjusted"] = 1
    prep = ra.prepare(rows, FAST)
    session = [c for c in prep["cuffs"] if c["subject"] == "SYN_01" and c["session"] == 2]
    assert len(session) == 4
    assert not any(c["in_main"] or c["trainable"] for c in session)
    assert prep["led_readjusted_sessions"] == ["SYN_01|S002"]
    # A readjusted session 2 is not a passing session (SAP section 2): the subject
    # is out, its session-1 cuffs too.
    assert prep["excluded"] == {"SYN_01": "session2_not_passing"}
    assert not any(c["trainable"] for c in prep["cuffs"] if c["subject"] == "SYN_01")


def test_session2_must_pass_and_session3_is_refused():
    """SAP section 2 (amended 2026-11-21): session 1 and session 2 must pass, a
    session passing with >= 2 computable cuffs. Protocol section 3 (2026-11-19):
    no session 3, so such a row is a log error and is refused."""
    rows = table(11, n=6, sbp_pat=1.0)
    for r in rows:
        # SYN_01: ECG lost on every session-2 cuff -> session 2 fails.
        if r["subject_id"] == "SYN_01" and r["session_id"] == "S002":
            r.update(pat_ms="", ecg_hr_bpm="")
        # SYN_02: ECG lost on 3 of 4 session-2 cuffs -> 1 computable, fails.
        if (r["subject_id"] == "SYN_02" and r["session_id"] == "S002"
                and r["event_id"] != "E01"):
            r.update(pat_ms="", ecg_hr_bpm="")
        # SYN_03: ECG lost on 2 of 4 -> 2 computable, passes (the boundary).
        if (r["subject_id"] == "SYN_03" and r["session_id"] == "S002"
                and r["event_id"] in ("E03", "E04")):
            r.update(pat_ms="", ecg_hr_bpm="")
    prep = ra.prepare(rows, FAST)
    assert prep["excluded"] == {"SYN_01": "session2_not_passing",
                                "SYN_02": "session2_not_passing"}
    assert prep["eligible"] == ["SYN_00", "SYN_03", "SYN_04", "SYN_05"]
    assert not any(c["in_main"] or c["trainable"] for c in prep["cuffs"]
                   if c["subject"] in ("SYN_01", "SYN_02"))
    third = copy.deepcopy(rows[-1])
    third.update(session_id="S003", event_id="E01")
    with pytest.raises(ValueError, match="'S003' of subject 'SYN_05'.*only S001 and S002"):
        ra.prepare(rows + [third], FAST)
    # Finding 1 of the review: int() reads non-ASCII digits, so a full-width copy of
    # one S002 cuff passed the duplicate check and counted twice toward the
    # 2-cuff threshold. Other spellings of a session are refused as well.
    for spelling in ("S００２", "S2", "s002", "S000", " S002"):
        copied = copy.deepcopy(rows[-1])
        copied["session_id"] = spelling
        with pytest.raises(ValueError, match="only S001 and S002"):
            ra.prepare(rows + [copied], FAST)


def test_pilot_subject_is_excluded_and_real_rows_need_the_columns():
    rows = table(10, n=6)
    for r in rows:
        if (r["subject_id"], r["session_id"], r["event_id"]) == ("SYN_02", "S002", "E04"):
            r["pilot"] = 1
    prep = ra.prepare(rows, FAST)
    assert prep["excluded"] == {"SYN_02": "pilot"}
    assert not any(c["trainable"] for c in prep["cuffs"] if c["subject"] == "SYN_02")
    real = _real(table(10, n=6))
    ra.prepare(real, FAST)
    for column in ("pilot", "led_readjusted", "safety_stop"):
        broken = copy.deepcopy(real)
        del broken[5][column]
        with pytest.raises(ValueError, match=f"{column}.*required"):
            ra.prepare(broken, FAST)
    broken = copy.deepcopy(real)
    broken[0]["pilot"] = "yes"
    with pytest.raises(ValueError, match="must be 0 or 1"):
        ra.prepare(broken, FAST)


def test_ragged_cuff_counts_match_a_hand_computation():
    def cuff(subject, phase, x, y, session=2):
        return {"subject": subject, "session": session, "phase": phase,
                "x": {"f": x}, "delta_bp": np.array([y, 0.0]), "in_main": True}

    # Subject A has three cuffs, B one: weights 1/3, 1/3, 1/3 and 1.
    train = [cuff("A", "M1", 1.0, 2.0), cuff("A", "M1", 2.0, 3.0),
             cuff("A", "M2", 3.0, 7.0), cuff("B", "M1", 4.0, 10.0)]
    x = np.array([1.0, 2.0, 3.0, 4.0])
    y = np.array([2.0, 3.0, 7.0, 10.0])
    w = np.array([1, 1, 1, 3]) / 3
    sd = x.std(ddof=1)
    beta = (w * x / sd * y).sum() / ((w * (x / sd) ** 2).sum() + 1.0) / sd
    got = ra.loso_ridge(train, [cuff("C", "M1", 2.5, 0.0)], ["f"], 1.0, 0)
    assert got[0] == pytest.approx(2.5 * beta, rel=1e-12)
    # Phase mean: per subject first (M1: A 2.5, B 10), then equal weight -> 6.25,
    # not the pooled (2 + 3 + 10) / 3; M2 has only A; M0 has nobody -> 0.
    test = [cuff("C", p, 0.0, 0.0) for p in ("M1", "M2", "M0")]
    pred, empty = ra.phase_mean(train, test, 0)
    assert pred.tolist() == pytest.approx([6.25, 7.0, 0.0]) and empty == ["M0"]
    # Constant: A mean 4.0, B 10 -> 7.0.
    pred, _ = ra.phase_mean(train, test, 0, by_phase=False)
    assert pred.tolist() == pytest.approx([7.0, 7.0, 7.0])


def test_main_ci_is_the_t_envelope_on_the_configured_draws():
    report = ra.analyze(table(11, n=12, sbp_pat=1.5), FAST)
    boot = FAST["bootstrap"]
    for target in ("SBP", "DBP"):
        for name in ("d", "d0", "d_phase"):
            c = report["main"]["targets"][target]["contrasts"][name]
            d = np.array(list(c["per_subject"].values()))
            counts = draw_counts(boot["draws"], len(d), np.random.default_rng(boot["seed"]))
            for level, key in ((0.975, "ci_975"), (0.95, "ci_95")):
                low, high = interval(d[None, :], counts, level, "t_envelope")
                assert c[key] == pytest.approx([low[0], high[0]], abs=1e-12)
    sens = report["main"]["ci_sensitivity"]
    assert set(sens["methods"]) == set(ra.SENSITIVITY_METHODS)
    for method, out in sens["methods"].items():
        differs = any(out[t]["declared"] != conclusion(report, t)["declared"]
                      for t in ("SBP", "DBP"))
        assert (method in sens["changed"]) == differs
    assert report["secondary"]["SBP"]["11_phase_median_baseline"]["ci_95"] is not None
    # 12 eligible subjects: below the SAP minimum of 15, so the report warns.
    assert report["subjects"]["below_min_eligible"] and report["warnings"]
    full = ra.analyze(table(11, n=15, sbp_pat=1.5), FAST)
    assert not full["subjects"]["below_min_eligible"] and not full["warnings"]


def test_empty_phase_folds_are_counted():
    rows = [r for r in table(12, n=6) if not (r["phase"] == "M2"
                                              and r["session_id"] != "S001"
                                              and r["subject_id"] != "SYN_00")]
    report = ra.analyze(rows, FAST)
    # Only SYN_00 has later M2 cuffs: its own fold has no training M2.
    assert report["main"]["phase_baseline_empty_phase_folds"]["SBP"] == {
        "M0": 0, "M1": 0, "M2": 1}
    skipped = report["counts"]["skipped_by_phase"]["M2"]
    assert skipped["later_sessions_without_main_cuff"] == 5


def test_endpoints_5_and_7_keep_the_main_calibration():
    """SAP section 3 (rule of 2026-11-14): a flagged session-1 M0 cuff leaves the
    training set but not BP0 or the feature baseline, so the labels of every other
    cuff stay those of the main analysis and no subject is lost."""
    rows = table(6, sbp_pat=2.0)
    for r in rows:
        if r["subject_id"] == "SYN_03" and r["session_id"] == "S001" and r["event_id"] == "E01":
            r["flags"] = "motion"
            r["safety_stop"] = 1
    report = ra.analyze(rows, FAST)
    for name in ("5_sqi_filtered", "7_without_safety_stops"):
        endpoint = report["secondary"][name]
        assert endpoint["rows_dropped"] == 1 and endpoint["main_cuffs_change"] == 0
        assert endpoint["subjects_without_evaluated_cuffs"] == []
        assert endpoint["calibration"] == "main_analysis"
        for target in ("SBP", "DBP"):
            # Zero-change depends only on the labels of the evaluated cuffs: a new BP0
            # for SYN_03 (recalibration without E01) would change it.
            assert (endpoint["targets"][target]["models"]["zero_change"]["mae"]
                    == pytest.approx(report["main"]["targets"][target]["models"]
                                     ["zero_change"]["mae"], abs=1e-12))


def test_endpoint_5_reports_a_subject_left_without_evaluated_cuffs():
    rows = table(7, sbp_pat=2.0)
    for r in rows:
        if r["subject_id"] == "SYN_05" and r["session_id"] != "S001":
            r["flags"] = "stream:gap"
    report = ra.analyze(rows, FAST)
    endpoint = report["secondary"]["5_sqi_filtered"]
    assert endpoint["subjects_without_evaluated_cuffs"] == ["SYN_05"]
    assert endpoint["evaluated_cuffs_by_subject"]["SYN_05"] == [0, 4]
    assert endpoint["n_folds"] == 19 and endpoint["main_cuffs_change"] == -4
    # Eligibility is not re-examined: the main analysis keeps all 20 subjects.
    assert report["main"]["n_folds"] == 20


def _local_imports(start, leaves=("scripts/run_b2_pulsedb.py",)):
    """Local modules reachable from ``start`` by import (``leaves`` not expanded)."""
    import ast

    seen, todo = set(), list(start)
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        if name in leaves:
            continue
        for node in ast.walk(ast.parse((ROOT / name).read_text(encoding="utf-8"))):
            mods = []
            if isinstance(node, ast.ImportFrom) and node.module:
                mods = [node.module] + [f"{node.module}.{a.name}" for a in node.names]
            elif isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            for mod in mods:
                if mod.split(".")[0] not in ("software", "scripts"):
                    continue
                parts = mod.split(".")
                # Importing a.b.c also runs a/__init__.py and a/b/__init__.py.
                parents = ["/".join(parts[:i]) + "/__init__.py" for i in range(1, len(parts))]
                for candidate in (mod.replace(".", "/") + ".py",
                                  mod.replace(".", "/") + "/__init__.py", *parents):
                    if (ROOT / candidate).is_file():
                        todo.append(candidate)
    return seen


def test_lock_covers_every_module_of_the_analysis_and_the_feature_step():
    from scripts import device_session

    feature = _local_imports(["scripts/device_session.py"])
    assert feature <= set(device_session.CODE)
    every = _local_imports(["scripts/run_rq1_analysis.py", "scripts/device_session.py"])
    # The graph includes the parent packages, so dropping one from the lock fails here.
    assert {"software/__init__.py", "software/evaluation/__init__.py",
            "software/signal_processing/__init__.py"} <= every
    assert every <= set(run_rq1_analysis.LOCKED)
    assert device_session.CONFIG in run_rq1_analysis.LOCKED


def _provenance(path, **override):
    from scripts import device_session
    from software._provenance import text_file_sha256
    from software.device.session_ingest import sha256_file

    prov = {"source_type": "DEVICE", "git_commit": "abc", "git_dirty": False,
            "code_sha256": {c: text_file_sha256(ROOT / c) for c in device_session.CODE},
            "config_sha256": text_file_sha256(ROOT / device_session.CONFIG),
            "outputs_sha256": {"cuff_features.csv": sha256_file(path)}, **override}
    (path.parent / "provenance.json").write_text(json.dumps(prov))


def _commit_holds_current_files(commit, path):
    """Stand-in for ``commit_text_sha256``: commit "abc" holds today's files."""
    from software._provenance import text_file_sha256

    return text_file_sha256(ROOT / path) if commit == "abc" else None


def test_feature_provenance_gate(tmp_path, monkeypatch):
    import scripts.run_b2_pulsedb as b2

    monkeypatch.setattr(b2, "committed_unchanged", lambda repo, p: True)
    monkeypatch.setattr(run_rq1_analysis, "commit_text_sha256", _commit_holds_current_files)
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps({**FAST, "status": "LOCKED"}))
    cases = {
        "none": None,
        "dirty": {"git_dirty": True},
        "code": {"code_sha256": {}},
        "config": {"config_sha256": "0" * 64},
        "source": {"source_type": "SYNTHETIC"},
        # Another table placed next to this provenance, or an edited table.
        "swapped": {"outputs_sha256": {"cuff_features.csv": "0" * 64}},
        "unlisted": {"outputs_sha256": {}},
        # A commit that does not hold the recorded code (or does not exist).
        "commit": {"git_commit": "not-a-commit"},
    }
    messages = {"none": "no provenance.json", "dirty": "uncommitted workspace",
                "code": "feature code differs", "config": "feature config differs",
                "source": "provenance.json says", "swapped": "not the one",
                "unlisted": "not the one", "commit": "does not hold"}
    for name, override in cases.items():
        folder = tmp_path / name
        folder.mkdir()
        path = _write(folder / "cuff_features.csv", _real(table(8, n=8)))
        if override is not None:
            _provenance(path, **override)
        with pytest.raises(ValueError, match=messages[name]):
            run_rq1_analysis.run([path], config_path, folder / "out")
        assert not (folder / "out").exists()
    good = tmp_path / "good"
    rows = _real(table(8, n=8))
    tables, indexes = _visits(good, rows)
    adjudication = _adjudication_file(good / "adjudication.csv", rows)
    # Real data also need the session adjudication table (SAP section 2).
    with pytest.raises(ValueError, match="adjudication table"):
        run_rq1_analysis.run(tables, config_path, good / "out", session_indexes=indexes)
    from software.device.session_ingest import sha256_file as digest

    # Real data need the session indexes, then the adjudication table.
    with pytest.raises(ValueError, match="session index of every session"):
        run_rq1_analysis.run(tables, config_path, good / "out", adjudication)
    # And the planned-visit log (SAP section 13).
    with pytest.raises(ValueError, match="planned-visit log"):
        run_rq1_analysis.run(tables, config_path, good / "out", adjudication,
                             session_indexes=indexes)
    # SYN_09 never came: only the log can tell.
    planned = _planned_visits(good / "planned.csv", rows, [
        f"SYN_09,{n},0,2026-12-0{d},2,1,1,missed,moved away" for n, d in (("S001", 2),
                                                                         ("S002", 9))])
    lock = good / "lock.json"
    lock.write_text(json.dumps({"version": "session-adjudication-lock-v1",
                                "sha256": "0" * 64, "locked_date": "2027-05-20"}))
    # The table must match the SHA-256 of the committed lock.
    with pytest.raises(ValueError, match="differs from the locked"):
        run_rq1_analysis.run(tables, config_path, good / "out", adjudication, lock, indexes,
                             planned)
    lock.write_text(json.dumps({"version": "session-adjudication-lock-v1",
                                "sha256": digest(adjudication),
                                "locked_date": "2027-05-20"}))
    # A missing cuff in one session index stops the run.
    whole = indexes[0].read_text()
    broken = json.loads(whole)
    broken["event_ids"].append("E09")
    indexes[0].write_text(json.dumps(broken))
    with pytest.raises(ValueError, match="missing \\['E09'\\]"):
        run_rq1_analysis.run(tables, config_path, good / "out", adjudication, lock, indexes,
                             planned)
    indexes[0].write_text(whole)
    # So does the missing table of a calibration recording without a cuff, although
    # fifteen other visits have the same empty file (added 2026-12-23).
    with pytest.raises(ValueError, match="run cal1#0 given 0 times"):
        run_rq1_analysis.run(tables[1:], config_path, good / "out", adjudication, lock,
                             indexes, planned)
    # And a table whose rows are of another visit than its provenance says.
    text = (tables[1].parent / "provenance.json").read_text()
    _provenance(tables[1], recording="meas1", session_index=0, subject_id="SYN_00",
                session_id="S002")
    with pytest.raises(ValueError, match="provenance.json says"):
        run_rq1_analysis.run(tables, config_path, good / "out", adjudication, lock, indexes,
                             planned)
    (tables[1].parent / "provenance.json").write_text(text)
    # A cuff log corrected after the ingest.
    log = indexes[3].parent / "cuff_log.csv"
    kept = log.read_text()
    log.write_text(kept + "corrected\n")
    with pytest.raises(ValueError, match="ingest the visit again"):
        run_rq1_analysis.run(tables, config_path, good / "out", adjudication, lock, indexes,
                             planned)
    log.write_text(kept)
    # A visit that was measured but written down as missed.
    wrong = _planned_visits(good / "wrong.csv", [r for r in rows if (
        r["subject_id"], r["session_id"]) != ("SYN_03", "S002")])
    with pytest.raises(ValueError, match="not planned as done \\[\\('SYN_03', 'S002'\\)\\]"):
        run_rq1_analysis.run(tables, config_path, good / "out", adjudication, lock, indexes,
                             wrong)
    # A visit corrected after its first ingest, and ingested again: counted in the report.
    signed = {"reason": "phiếu ghi máy không ra số", "by": "NV1", "checked_by": "NV2",
              "after_ingest": True, "index_revision": 1, "t_utc": "2027-05-20T02:00:00+00:00"}
    changes = [{"event_id": "E09", "column": "status", "old": "valid", "new": "no_result"}]
    moved = [{"slot": "E09", "old": "E09", "new": "E01"}]
    journal = indexes[3].parent / "session_journal.jsonl"
    journal.write_text(json.dumps({"type": "cuff_log_corrected", **signed, "changes": changes,
                                   "label_changes": moved}) + "\n" + journal.read_text())
    with pytest.raises(ValueError, match="corrected after this index"):
        run_rq1_analysis.run(tables, config_path, good / "out", adjudication, lock, indexes,
                             planned)
    stamp = {k: signed[k] for k in ("after_ingest", "index_revision", "t_utc")}
    indexes[3].write_text(json.dumps({
        **json.loads(indexes[3].read_text()), "corrections": [{**changes[0], **signed}],
        "label_changes": [{**moved[0], **stamp}]}))
    report = run_rq1_analysis.run(tables, config_path, good / "out", adjudication, lock,
                                  indexes, planned)
    assert report["session_indexes"]["corrections"] == [
        {"subject_id": "SYN_01", "session_id": "S002", "columns": ["status"], "values": 1,
         "after_an_ingest": 1, "label_changes": [{**moved[0], **stamp}]}]
    assert ("1 values in 1 visits, 1 of them once the visit had been ingested. Scheduled "
            "cuffs whose label now comes from another attempt: SYN_01 S002 E09."
            ) in (good / "out" / "summary.md").read_text(encoding="utf-8")
    assert report["provenance"]["planned_visits_sha256"] == digest(planned)
    measured = report["counts"]["planned"]
    assert measured["visits"] == {n: {"planned": 9, "missed": 1} for n in ("S001", "S002")}
    assert [m["subject_id"] for m in measured["missed_visits"]] == ["SYN_09"] * 2
    assert measured["cuffs"]["S002|M0"] == {"planned": 18, "planned_in_missed_visits": 2,
                                            "pressed": 16, "labelled": 16}
    assert report["session_indexes"]["n"] == 16
    assert report["session_adjudication"]["rows_by_disposition"]["keep"] == len(rows)
    assert len(report["session_adjudication"]["sha256"]) == 64
    entry = report["provenance"]["feature_provenance"][str(tables[1])]
    assert entry["git_dirty"] is False and len(entry["provenance_sha256"]) == 64
    # Who the subjects are, from the session-1 indexes, and endpoint 16.
    people = report["participants"]
    assert people["all"] == people["eligible"]
    assert people["all"]["age_years"] == {"n": 8, "min": 20.0, "median": 23.5, "max": 27.0,
                                          "mean": 23.5, "sd": pytest.approx(6 ** 0.5)}
    assert people["all"]["sex"] == {"female": 4, "male": 4}
    assert people["all"]["cuff_size"] == {"M": 8} and people["all"]["without_record"] == []
    assert (people["all"]["interarm_diff"], people["all"]["interarm_not_known"]) == (1, 1)
    sixteen = report["secondary"]["16_without_interarm_diff"]
    assert (sixteen["subjects_left_out"], sixteen["eligible_left_out"],
            sixteen["eligible_not_known"], sixteen["eligible_subjects"]) == (1, 1, 1, 7)
    # The same as the analysis of a study those people were never in.
    alone = ra.analyze([r for r in rows if r["subject_id"] != "SYN_05"], {**FAST})
    assert sixteen["targets"]["SBP"]["contrasts"] == \
        alone["main"]["targets"]["SBP"]["contrasts"]


def test_visits_are_compared_under_the_session_of_the_adjudication(tmp_path, monkeypatch):
    """The visit SYN_01 recorded as S003 is its session 2: held against session 1 (LED
    codes) and against the plan under that number (added 2026-12-23)."""
    import scripts.run_b2_pulsedb as b2
    from software.device.session_ingest import sha256_file

    monkeypatch.setattr(b2, "committed_unchanged", lambda repo, p: True)
    monkeypatch.setattr(run_rq1_analysis, "commit_text_sha256", _commit_holds_current_files)
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps({**FAST, "status": "LOCKED"}))
    right = _real(table(8, n=3))
    typed = [{**r, "session_id": "S003"} if (r["subject_id"], r["session_id"])
             == ("SYN_01", "S002") else r for r in right]
    tables, indexes = _visits(tmp_path, typed)
    # SYN_09 was stopped at the screening of its first visit: an index without a table.
    stopped = tmp_path / "SYN_09" / "S001"
    stopped.mkdir(parents=True)
    (stopped / "cuff_log.csv").write_text("event_id\n")
    log_sha = sha256_file(stopped / "cuff_log.csv")
    (stopped / "session_journal.jsonl").write_text(json.dumps(
        {"type": "cuff_log_locked", "sha256": log_sha}) + "\n")
    (stopped / "session_index.json").write_text(json.dumps({
        "version": "session-index-v2", "subject_id": "SYN_09", "session_id": "S001",
        "event_ids": [], "ingests": [], "led_locks": [], "cuff_log_sha256": log_sha,
        "pilot": False, "corrections": [], "interrupted_recordings": [],
        "slots_pressed": {"M0": 0, "M1": 0, "M2": 0}}))
    indexes.append(stopped / "session_index.json")
    planned = _planned_visits(tmp_path / "planned.csv", right, [
        "SYN_09,S001,0,2026-12-02,2,1,1,done,",
        "SYN_09,S002,0,2026-12-12,2,1,1,missed,high reading at the screening"])

    def load(**said):
        table_path = _adjudication_file(tmp_path / "adjudication.csv", typed, {
            ("SYN_01", "S003", "meas1"): {"reason": "typed S003", **said}})
        lock = tmp_path / "lock.json"
        lock.write_text(json.dumps({"version": "session-adjudication-lock-v1",
                                    "sha256": sha256_file(table_path),
                                    "locked_date": "2027-05-20"}))
        return run_rq1_analysis.load_inputs(tables, config_path, table_path, lock, indexes,
                                            planned)
    remap = {"disposition": "remap", "adjudicated_session_id": "S002"}
    got = load(**remap)
    assert {(r["subject_id"], r["session_id"]) for r in got["rows"]} == {
        (f"SYN_0{k}", n) for k in range(3) for n in ("S001", "S002")}
    assert got["planned"]["SYN_01", "S002"]["pressed"] == {"M0": 2, "M1": 1, "M2": 1}
    assert got["planned"]["SYN_09", "S001"]["pressed"] == {"M0": 0, "M1": 0, "M2": 0}
    # Its LED codes are not those of session 1.
    path = indexes[[p.parent.name for p in indexes].index("S003")]
    whole = path.read_text()
    path.write_text(json.dumps({**json.loads(whole), "led_locks": [[22, 36, 36]]}))
    with pytest.raises(ValueError, match="SYN_01: LED codes"):
        load(**remap)
    path.write_text(whole)
    # Dropped by the reviewers, it is no session 2 any more, but the plan says it is.
    with pytest.raises(ValueError, match="done but not measured \\[\\('SYN_01', 'S002'\\)\\]"):
        load(disposition="quarantine", adjudicated_session_id="")


def test_description_of_the_people_leaves_pilots_out_and_keeps_those_without_a_cuff():
    rows = table(2, n=8)
    for r in rows:
        r["pilot"] = int(r["subject_id"] == "SYN_03")
    person = {"age_years": 21, "sex": "female", "handedness": "left", "cuff_size": "M",
              "arm_circumference_cm": 26.0, "interarm_diff": False, "pilot": False}
    people = {s: dict(person) for s in {r["subject_id"] for r in rows}}
    people["SYN_03"].update(age_years=35, interarm_diff=True)       # pilot by its cuffs
    people["SYN_90"] = {**person, "age_years": 30, "interarm_diff": True}   # no cuff
    people["SYN_91"] = {**person, "age_years": 34, "pilot": True, "interarm_diff": True}
    # The participant fields of SYN_04 were lost, its screening was not; of SYN_05 there is
    # nothing at all.
    people["SYN_04"] = {"pilot": False, "interarm_diff": True, "left_arm_skipped": None}
    del people["SYN_05"]
    report = ra.analyze(rows, FAST, people)
    everyone, eligible = (report["participants"][k] for k in ("all", "eligible"))
    assert (everyone["n"], everyone["age_years"]["max"], everyone["interarm_diff"]) == (8, 30, 2)
    assert (eligible["n"], eligible["age_years"]["max"], eligible["interarm_diff"]) == (7, 21, 1)
    assert everyone["without_record"] == eligible["without_record"] == ["SYN_04", "SYN_05"]
    assert everyone["age_years"]["n"] == 6 and everyone["sex"] == {"female": 6}
    sixteen = report["secondary"]["16_without_interarm_diff"]
    assert (sixteen["subjects_left_out"], sixteen["eligible_left_out"]) == (2, 1)
    # One count of the people whose arms were not compared, wherever it is printed.
    assert eligible["interarm_not_known"] == sixteen["eligible_not_known"] == 1


def test_commit_text_sha256_reads_the_committed_file():
    import subprocess

    from software._provenance import text_sha256

    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    blob = subprocess.check_output(["git", "show", f"{head}:pyproject.toml"], cwd=ROOT)
    assert run_rq1_analysis.commit_text_sha256(head, "pyproject.toml") == text_sha256(blob)
    assert run_rq1_analysis.commit_text_sha256("0" * 40, "pyproject.toml") is None
    assert run_rq1_analysis.commit_text_sha256("not-a-commit", "pyproject.toml") is None
    assert run_rq1_analysis.commit_text_sha256(head, "no/such/file.py") is None
    # A tree id reads the same files but is not a commit: refused.
    tree = subprocess.check_output(["git", "rev-parse", "HEAD^{tree}"], cwd=ROOT,
                                   text=True).strip()
    assert run_rq1_analysis.commit_text_sha256(tree, "pyproject.toml") is None


def test_filtered_endpoint_keeps_labels_features_and_drops_flagged_cuffs(monkeypatch):
    """Endpoints 5/7 against the main preparation, cuff by cuff: same delta BP and
    delta features; a flagged cuff leaves both the training and the evaluated set;
    nothing else moves."""
    rows = table(9, sbp_pat=2.0)
    for r in rows:
        if r["subject_id"] == "SYN_02" and r["event_id"] == "E01":
            r["flags"] = "motion"  # session 1 (calibration) and session 2
    prep = ra.prepare(rows, FAST)
    snapshot = copy.deepcopy(prep)
    seen = {}
    monkeypatch.setattr(ra, "_core", lambda sub, config: seen.setdefault("sub", sub) and {})
    exclusion = set(FAST["sqi_exclusion_flags"])
    out = ra._filtered(prep, FAST, lambda c: bool(exclusion & c["flags"]),
                       sum(c["in_main"] for c in prep["cuffs"]))
    sub = seen["sub"]
    assert len(sub["cuffs"]) == len(snapshot["cuffs"])
    # The main preparation itself is untouched (no in-place edit leaks back).
    for kept, now in zip(snapshot["cuffs"], prep["cuffs"]):
        assert np.array_equal(kept["delta_bp"], now["delta_bp"]) and kept["x"] == now["x"]
        assert (kept["in_main"], kept["trainable"]) == (now["in_main"], now["trainable"])
    for before, after in zip(snapshot["cuffs"], sub["cuffs"]):
        assert np.array_equal(before["delta_bp"], after["delta_bp"])
        assert before["x"] == after["x"]
        flagged = before["subject"] == "SYN_02" and before["event_id"] == "E01"
        assert after["trainable"] == (before["trainable"] and not flagged)
        assert after["in_main"] == (before["in_main"] and not flagged)
    assert out["rows_dropped"] == 2
    assert out["dropped_from_training"] == 2 and out["dropped_from_evaluation"] == 1
    assert out["confirmatory"] is False and out["n_evaluated_subjects"] == 20
    assert out["below_min_eligible"] is False


def test_endpoint_5_a_second_time_without_the_cuffs_of_unknown_motion():
    rows = table(12, sbp_pat=2.0)
    for r in rows:
        if r["session_id"] == "S002" and r["event_id"] == "E01":
            r["flags"] = {"SYN_01": "motion", "SYN_02": "motion:not_evaluable"}.get(
                r["subject_id"], "")
    secondary = ra.analyze(rows, FAST)["secondary"]
    first, second = (secondary[k] for k in ("5_sqi_filtered", "5_sqi_filtered_motion_known"))
    assert (first["rows_dropped"], second["rows_dropped"]) == (1, 2)
    assert first["evaluated_cuffs_by_subject"]["SYN_02"] == [4, 4]
    assert second["evaluated_cuffs_by_subject"]["SYN_02"] == [3, 4]
    # Which changes the filter takes away (SQI v1 section 7).
    for endpoint, left in ((first, 1), (second, 2)):
        parts = endpoint["abs_delta_bp"]
        assert parts["left"]["SBP"]["cuffs"] == left
        assert parts["stayed"]["SBP"]["cuffs"] == 80 - left
    cuff, = [r for r in rows if (r["subject_id"], r["session_id"], r["event_id"])
             == ("SYN_01", "S002", "E01")]
    base = [r for r in rows if (r["subject_id"], r["session_id"], r["phase"])
            == ("SYN_01", "S001", "M0")]
    change = abs(cuff["sbp_mmhg"] - np.mean([r["sbp_mmhg"] for r in base]))
    assert first["abs_delta_bp"]["left"]["SBP"]["quartiles"] == pytest.approx([change] * 3)


def _change(rows, subject, phase):
    """|delta BP| of one subject straight from the table, no model: {session: (SBP, DBP)}
    for one maneuver cuff per session."""
    mine = [r for r in rows if r["subject_id"] == subject]
    columns = ("sbp_mmhg", "dbp_mmhg")
    base = [np.mean([r[c] for r in mine if (r["session_id"], r["phase"]) == ("S001", "M0")])
            for c in columns]
    return {r["session_id"]: [abs(r[c] - b) for c, b in zip(columns, base)]
            for r in mine if r["phase"] == phase}


def _close(a, b):
    """Two nested results, equal up to rounding."""
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_close(a[k], b[k]) for k in a)
    if isinstance(a, (list, tuple)):
        return len(a) == len(b) and all(map(_close, a, b))
    return a == (pytest.approx(b, abs=1e-9) if isinstance(b, float) else b)


def test_endpoint_8_compares_the_sessions_maneuver_by_maneuver():
    rows = table(31, n=6, sbp_pat=1.0)
    report = ra.analyze(rows, FAST)
    prep = ra.prepare(rows, FAST)
    main, _, _ = ra._fold_predictions(prep, FAST)
    # The main analysis is what it is without the endpoint, whose cuffs go through the
    # same folds.
    assert _close(report["main"], ra._core(ra.prepare(rows, FAST), FAST))
    entry = report["secondary"]["8_rq2b"]
    assert entry["confirmatory"] is False
    assert entry["cuffs"] == entry["cuffs_of_shared_maneuvers"] == {
        k: {"M1": 6, "M2": 6} for k in ("same", "other")}
    for ti, target in enumerate(ra.TARGETS):
        # Zero change by hand: the error is |delta BP|.
        by_hand = {s: np.mean([np.subtract(*(_change(rows, s, p)[k][ti]
                                             for k in ("S002", "S001")))
                               for p in ("M1", "M2")]) for s in prep["eligible"]}
        got = entry[target]["zero_change"]["by_maneuver"]
        assert got["per_subject"] == pytest.approx(by_hand)
        assert got["mean_e"] == pytest.approx(np.mean(list(by_hand.values())))
        # The CI of SAP section 5 for the difference and for both MAEs.
        same, other = (np.array([np.mean([_change(rows, s, p)[k][ti] for p in ("M1", "M2")])
                                 for s in prep["eligible"]]) for k in ("S001", "S002"))
        counts = draw_counts(2000, 6, np.random.default_rng(FAST["bootstrap"]["seed"]))
        for key, values in (("ci_95", other - same), ("ci_95_same_session", same),
                            ("ci_95_other_session", other)):
            assert got[key] == pytest.approx(list(np.ravel(interval(
                values[None, :], counts, 0.95, "t_envelope"))))
        for model in ("ppg", "ppg_pat"):
            features = FAST["models"][model]["features"]
            for held in prep["eligible"]:
                # The fold of the main analysis, applied to the session-1 maneuvers too.
                train = [c for c in prep["cuffs"] if c["subject"] != held]
                mine = [c for c in prep["cuffs"] if c["subject"] == held
                        and c["phase"] != "M0"]
                first = [c for c in mine if c["session"] == 1]
                guess = ra.loso_ridge(train, first, features, 1.0, ti)
                same = np.mean([abs(g - c["delta_bp"][ti]) for g, c in zip(guess, first)])
                other = np.mean([abs(main[(target, model)][id(c)] - c["delta_bp"][ti])
                                 for c in mine if c["session"] == 2])
                assert entry[target][model]["by_maneuver"]["per_subject"][
                    held] == pytest.approx(other - same)
            # The other session is the main set: its MAE by maneuver is the known one.
            assert entry[target][model]["phase_M2"]["mae_other_session"] == pytest.approx(
                np.mean(list(ra.subject_mae(prep, main, target, model, lambda c: (
                    c["in_main"] and c["phase"] == "M2")).values())))


def test_endpoint_8_counts_only_maneuvers_done_in_both_sessions():
    rows = table(32, n=6)
    gone = {("SYN_00", "S002", "M2"), ("SYN_01", "S001", "M2"), ("SYN_01", "S002", "M1")}
    rows = [r for r in rows
            if (r["subject_id"], r["session_id"], r["phase"]) not in gone]
    report = ra.analyze(rows, FAST)
    assert report["subjects"]["eligible"] == 6
    entry = report["secondary"]["8_rq2b"]
    assert entry["subjects_without_shared_maneuver"] == ["SYN_01"]
    assert entry["cuffs"] == {"same": {"M1": 6, "M2": 5}, "other": {"M1": 5, "M2": 5}}
    assert entry["cuffs_of_shared_maneuvers"] == {
        "same": {"M1": 5, "M2": 4}, "other": {"M1": 5, "M2": 4}}
    zero = entry["SBP"]["zero_change"]
    assert {k: v["n_subjects"] for k, v in zero.items()} == {
        "by_maneuver": 5, "both_maneuvers": 4, "phase_M1": 5, "phase_M2": 4,
        "pooled_cuffs": 6}
    # SYN_00 is judged on M1 alone; pooling its cuffs takes M2 of session 1 in.
    m1, m2 = (_change(rows, "SYN_00", p) for p in ("M1", "M2"))
    assert zero["by_maneuver"]["per_subject"]["SYN_00"] == pytest.approx(
        m1["S002"][0] - m1["S001"][0])
    assert zero["pooled_cuffs"]["per_subject"]["SYN_00"] == pytest.approx(
        m1["S002"][0] - (m1["S001"][0] + m2["S001"][0]) / 2)


def test_the_folds_run_once_for_every_result_of_the_main_set(monkeypatch):
    """Endpoint 8 comes from the folds of the main analysis, not from a second training
    (docs/research_questions_v0.1.md section 5.B)."""
    calls, real = [], ra._fold_predictions

    def spy(prep, config, eval_key="in_main"):
        calls.append((prep, eval_key))
        return real(prep, config, eval_key)
    monkeypatch.setattr(ra, "_fold_predictions", spy)
    rows = table(36, n=6)
    # A person without an M2 in the later session: no fold is without one for lack of it
    # in session 1.
    rows = [r for r in rows if (r["subject_id"], r["session_id"], r["phase"])
            != ("SYN_00", "S002", "M2")]
    monkeypatch.setattr(ra, "_rerun", lambda *a, **k: {"excluded": {}})
    report = ra.analyze(rows, FAST)
    # The other calls are of endpoints with their own set of cuffs.
    main = [key for prep, key in calls if prep is calls[0][0]]
    assert main == ["predicted", "ppg_eval"]
    assert _close(report["main"], ra._core(ra.prepare(rows, FAST), FAST))


def test_endpoint_8_without_any_maneuver():
    rows = [r for r in table(33, n=6) if r["phase"] == "M0"]
    entry = ra.analyze(rows, FAST)["secondary"]["8_rq2b"]
    assert len(entry["subjects_without_shared_maneuver"]) == 6
    assert entry["SBP"]["ppg_pat"] == {k: {"n_subjects": 0} for k in (
        "by_maneuver", "both_maneuvers", "phase_M1", "phase_M2", "pooled_cuffs")}


def test_bland_altman_describes_the_errors_of_the_main_table():
    from software.evaluation.repeated_agreement import agreement

    rows = [r for r in table(34, n=8, sbp_pat=1.0)
            if (r["subject_id"], r["session_id"], r["event_id"]) != ("SYN_02", "S002", "E02")]
    report = ra.analyze(rows, FAST)
    counts = draw_counts(2000, 8, np.random.default_rng(FAST["bootstrap"]["seed"]))
    for target in ra.TARGETS:
        assert set(report["bland_altman"][target]) == {"ppg", "ppg_pat"}
        for model, got in report["bland_altman"][target].items():
            known = report["main"]["targets"][target]["models"][model]["all"]
            assert got["n_cuffs"] == known["n"] == 8 * 4 - 1
            assert got["bias"] == pytest.approx(known["me_subject_balanced"])
            assert got["bias_pooled_cuffs"] == pytest.approx(known["me"])
            errors = {}
            for r in report["cuff_predictions"]:
                if (r["target"], r["cuff_set"]) == (target, "main"):
                    errors.setdefault(r["subject_id"], []).append(
                        r[model] - r["delta_bp_mmhg"])
            assert got == agreement([errors[s] for s in sorted(errors)], counts)


def test_figures_show_every_cuff_and_the_reported_numbers():
    from software.evaluation import rq1_figures as rf

    config = {**FAST, "delta_mmhg": {"SBP": 2.0, "DBP": 1.5},
              "delta_source": {"SBP": "pilot", "DBP": "pilot"}}
    report = ra.analyze(table(35, n=7, sbp_pat=2.0), config)
    cuffs = report["cuff_predictions"]
    known = report["main"]["targets"]

    def marks(ax):
        return np.vstack([c.get_offsets() for c in ax.collections if len(c.get_offsets())
                          and c.get_sizes().size])

    def lines(ax):
        return [np.asarray(line.get_xydata(), float) for line in ax.lines]

    figure = rf.d_by_subject(report)
    rows = [text.get_text() for text in figure.axes[0].get_yticklabels()]
    for ax, target in zip(figure.axes, ra.TARGETS):
        d = known[target]["contrasts"]["d"]
        # The rows are the same people in both panels, then the mean.
        assert marks(ax)[:, 0].tolist() == pytest.approx(
            [d["per_subject"][s] for s in rows[1:]] + [d["mean"]])
        level = "ci_975" if known[target]["main_conclusion"]["level_used"] == 0.975 else "ci_95"
        assert lines(ax)[-1][:, 0].tolist() == pytest.approx(d[level])
        assert f"δ = {config['delta_mmhg'][target]:g} mmHg" in ax.get_xlabel()

    main = [c for c in cuffs if c["cuff_set"] == "main"]
    figure = rf.delta_by_phase(cuffs)
    for ax, target in zip(figure.axes, ra.TARGETS):
        values = [c["delta_bp_mmhg"] for c in main if c["target"] == target]
        assert sorted(marks(ax)[:, 1]) == pytest.approx(sorted(values))
        assert [t.get_text().split("\n")[-1] for t in ax.get_xticklabels()] == [
            "14 cuffs", "7 cuffs", "7 cuffs"]

    figure = rf.bland_altman(cuffs, report["bland_altman"], ("ppg", "ppg_pat"), True)
    panels = [(t, m) for t in ra.TARGETS for m in ("ppg", "ppg_pat")]
    for ax, (target, model) in zip(figure.axes, panels):
        points = [((c[model] + c["delta_bp_mmhg"]) / 2, c[model] - c["delta_bp_mmhg"])
                  for c in main if c["target"] == target]
        np.testing.assert_allclose(sorted(marks(ax).tolist()), sorted(points))
        drawn = [xy[0, 1] for xy in lines(ax)[-3:]]
        limits = report["bland_altman"][target][model]
        assert drawn == pytest.approx([limits[k] for k in ("loa_low", "bias", "loa_high")])
    assert "SYNTHETIC" in figure.get_supxlabel()
    assert rf.bland_altman(cuffs, report["bland_altman"],
                           ("ppg", "ppg_pat")).get_supxlabel() == ""


def test_marks_of_the_phase_figure_stay_apart():
    from software.evaluation.rq1_figures import _swarm

    values = [0.0, 0.1, 0.2, 5.0, 0.15]
    offsets = _swarm(values, near=1.0)
    assert offsets[0] == offsets[3] == 0
    assert len(set(offsets[[0, 1, 2, 4]])) == 4
    # Nine marks stand a mark's width apart; with more of the same value they move closer
    # together, and none hides another.
    assert np.diff(np.sort(_swarm(np.zeros(9), near=1.0))).min() == pytest.approx(0.09)
    for n in (10, 30, 70):
        offsets = _swarm(np.zeros(n), near=1.0)
        assert len(set(offsets)) == n and np.abs(offsets).max() <= 0.36 + 1e-12
    assert len(_swarm([], near=1.0)) == 0


def test_the_phase_figure_with_one_value_everywhere():
    from software.evaluation import rq1_figures as rf

    rows = table(37, n=6)
    for r in rows:
        r.update(sbp_mmhg=120.0, dbp_mmhg=80.0)
    figure = rf.delta_by_phase(ra.analyze(rows, FAST)["cuff_predictions"])
    for ax in figure.axes:
        marks = np.vstack([c.get_offsets() for c in ax.collections if c.get_sizes().size])
        assert len(marks) == 6 * 4 and (marks[:, 1] == 0).all()
        assert len(set(marks[:, 0])) == len(marks)


def test_endpoint_15_keeps_only_the_checked_time_span():
    """SAP section 3, endpoint 15 (decided 2026-12-10): a flagged calibration window takes
    its person out; any other flagged cuff leaves training and evaluation; people and BP0
    are otherwise those of the main analysis."""
    rows, flag = table(13, sbp_pat=2.0), "time:outside_checked_span"
    where = {("SYN_01", "S001", "E02"), ("SYN_02", "S001", "E03"), ("SYN_03", "S002", "E01")}
    where |= {("SYN_04", "S002", f"E0{k}") for k in range(1, 5)}
    for r in rows:
        if (r["subject_id"], r["session_id"], r["event_id"]) in where:
            r["flags"] = flag
    phases = {(r["session_id"], r["event_id"]): r["phase"] for r in rows}
    assert (phases["S001", "E02"], phases["S001", "E03"]) == ("M0", "M1")
    report = ra.analyze(rows, FAST)
    out = report["secondary"]["15_checked_time_span"]
    assert out["subjects_left_out"] == ["SYN_01"]
    assert out["subjects_without_evaluated_cuffs"] == ["SYN_04"]
    assert out["n_evaluated_subjects"] == 18 and out["n_folds"] == 18
    per = out["evaluated_cuffs_by_subject"]
    assert [per[f"SYN_0{k}"] for k in (1, 2, 3, 4)] == [[0, 4], [4, 4], [3, 4], [0, 4]]
    # Out of training: 8 cuffs of SYN_01, M1 of SYN_02, 1 of SYN_03, 4 of SYN_04.
    assert (out["dropped_from_training"], out["dropped_from_evaluation"]) == (14, 9)
    # The same as the main analysis of a study without SYN_01 for the cuffs that stay.
    alone = [r for r in rows if r["subject_id"] != "SYN_01"]
    again = ra.analyze(alone, FAST)["secondary"]["15_checked_time_span"]
    assert again["subjects_left_out"] == []
    assert again["targets"]["SBP"]["contrasts"] == out["targets"]["SBP"]["contrasts"]
    assert report["main"]["n_folds"] == 20                 # the main analysis is untouched
    # A calibration cuff that does not calibrate (LED not locked) takes nobody out.
    for r in rows:
        if (r["subject_id"], r["session_id"], r["event_id"]) == ("SYN_01", "S001", "E02"):
            r["flags"] = f"{flag};ppg:led_not_locked"
    prep = ra.prepare(rows, FAST)
    cuff, = [c for c in prep["cuffs"] if (c["subject"], c["session"], c["event_id"])
             == ("SYN_01", 1, "E02")]
    assert not cuff["calibrates"]


def test_flags_and_lost_cuffs_are_counted_for_everyone_but_the_pilots():
    rows = table(14, n=6, sbp_pat=1.0)
    for r in rows:
        r["pilot"] = int(r["subject_id"] == "SYN_00")
        if r["subject_id"] == "SYN_01" and r["session_id"] == "S002":
            r.update(pat_ms="", ecg_hr_bpm="", flags="ecg:lead_off;motion")
    # SYN_02 stopped before M2 of session 2: no row at all.
    rows = [r for r in rows if (r["subject_id"], r["session_id"], r["phase"])
            != ("SYN_02", "S002", "M2")]
    prep = ra.prepare(rows, FAST)
    assert prep["excluded"]["SYN_01"] == "session2_not_passing"      # and counted below
    flags = ra._flag_counts(prep)
    assert "SYN_00" not in flags["by_subject"]
    assert flags["by_subject"]["SYN_01"] == {
        "cuffs": 8, "without_pat": 4, "flags": {"ecg:lead_off": 4, "motion": 4}}
    assert flags["by_phase"]["S002|M0"] == {
        "cuffs": 10, "without_pat": 2, "flags": {"ecg:lead_off": 2, "motion": 2}}
    assert flags["by_phase"]["S001|M0"] == {"cuffs": 10, "without_pat": 0, "flags": {}}
    # SYN_02: the M2 of session 2 was stopped while the cuff was inflating.
    plan = {(f"SYN_0{k}", s): {"pilot": int(k == 0), "m0": 2, "m1": 1, "m2": 1,
                               "outcome": "missed" if k == 6 else "done", "reason": "ill",
                               "pressed": dict.fromkeys(("M0", "M1", "M2"), 0) if k == 6
                               else {"M0": 2, "M1": 1, "M2": 1}}
            for k in range(7) for s in ("S001", "S002")}
    counts = ra._planned(prep, plan)
    assert counts["visits"] == {s: {"planned": 6, "missed": 1} for s in ("S001", "S002")}
    assert counts["cuffs"]["S002|M2"] == {"planned": 6, "planned_in_missed_visits": 1,
                                          "pressed": 5, "labelled": 4}
    assert counts["cuffs"]["S001|M0"] == {"planned": 12, "planned_in_missed_visits": 2,
                                          "pressed": 10, "labelled": 10}
    assert counts["missed_visits"] == [
        {"subject_id": "SYN_06", "session_id": s, "reason": "ill"} for s in ("S001", "S002")]


@pytest.mark.parametrize("lost, below", [(1, False), (2, True)])
def test_filtered_endpoint_flags_too_few_evaluated_subjects(monkeypatch, lost, below):
    """16 eligible subjects; losing every evaluated cuff of 1 leaves 15 (the SAP
    minimum, no flag), of 2 leaves 14 (flagged)."""
    rows = table(10, n=16, sbp_pat=2.0)
    gone = {f"SYN_{i:02d}" for i in range(lost)}
    for r in rows:
        if r["subject_id"] in gone and r["session_id"] != "S001":
            r["safety_stop"] = 1
    prep = ra.prepare(rows, FAST)
    monkeypatch.setattr(ra, "_core", lambda sub, config: {})
    out = ra._filtered(prep, FAST, lambda c: c["safety_stop"],
                       sum(c["in_main"] for c in prep["cuffs"]))
    assert out["n_evaluated_subjects"] == 16 - lost
    assert out["below_min_eligible"] is below
    assert out["subjects_without_evaluated_cuffs"] == sorted(gone)


def test_rows_labelled_synthetic_with_device_provenance_are_refused(tmp_path):
    path = _write(tmp_path / "cuff_features.csv", table(8, n=8))
    _provenance(path)  # the logger says DEVICE, the rows say SYNTHETIC
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(FAST))
    with pytest.raises(ValueError, match="provenance.json says 'DEVICE'"):
        run_rq1_analysis.run([path], config_path, tmp_path / "out")


def test_session_numbers_must_follow_time():
    # BP0 comes from session 1, so a misnumbered session would calibrate on a
    # later visit: refused, on SYNTHETIC rows too when the column is given.
    rows = _real(table(13, n=4))
    ra.prepare(rows, FAST)
    swapped = copy.deepcopy(rows)
    for r in swapped:
        if r["subject_id"] == "SYN_02" and r["session_id"] in ("S001", "S002"):
            r["session_start_utc"] = ("2026-12-05T08:00:00+00:00" if r["session_id"] == "S001"
                                      else "2026-12-01T08:00:00+00:00")
    with pytest.raises(ValueError, match="SYN_02.*S002.*must follow time"):
        ra.prepare(swapped, FAST)
    same = copy.deepcopy(rows)
    for r in same:
        if r["subject_id"] == "SYN_01" and r["session_id"] == "S002":
            r["session_start_utc"] = "2026-12-01T08:00:00+00:00"
    with pytest.raises(ValueError, match="SYN_01.*S002"):
        ra.prepare(same, FAST)
    # A late recording filed under session 1 (its earliest start still first):
    # BP0 would use a visit after session 2, so it is refused too.
    late = copy.deepcopy(rows)
    for r in late:
        if (r["subject_id"], r["session_id"], r["event_id"]) == ("SYN_03", "S001", "E02"):
            r["session_start_utc"] = "2026-12-15T12:00:00+00:00"
    with pytest.raises(ValueError, match="SYN_03.*last recording of S001"):
        ra.prepare(late, FAST)
    for value, message in (("", "session_start_utc.*required"),
                           ("2026-12-01T08:00:00", "UTC offset"),
                           ("yesterday", "ISO 8601")):
        broken = copy.deepcopy(rows)
        broken[3]["session_start_utc"] = value
        with pytest.raises(ValueError, match=message):
            ra.prepare(broken, FAST)
    synthetic = table(13, n=4)
    synthetic[0]["session_start_utc"] = "2026-12-09T08:00:00+00:00"
    synthetic[5]["session_start_utc"] = "2026-12-01T08:00:00+00:00"  # SYN_00 S002
    with pytest.raises(ValueError, match="SYN_00"):
        ra.prepare(synthetic, FAST)


def test_led_readjusted_on_session_1_is_refused():
    rows = table(14, n=4)
    rows[1]["led_readjusted"] = 1  # SYN_00, S001
    with pytest.raises(ValueError, match=r"SYN_00\|S001.*sessions >= 2"):
        ra.prepare(rows, FAST)


def test_secondary_model_contrasts_use_the_same_cuffs():
    rows = table(15, n=8, sbp_pat=1.0)
    # No HRV on two main-set cuffs: the ablation has no prediction there.
    holes = {("SYN_03", "S002", "E03"), ("SYN_05", "S002", "E04")}
    for r in rows:
        if (r["subject_id"], r["session_id"], r["event_id"]) in holes:
            r["ecg_rmssd_ms"] = ""
    prep = ra.prepare(rows, FAST)
    folds = ra._fold_predictions(prep, FAST)
    preds, report = folds[0], ra._secondary(rows, prep, FAST, folds)
    main_set = sum(c["in_main"] for c in prep["cuffs"])
    for ti, target in enumerate(ra.TARGETS):
        entry = report[target]["model_ablation_ecg"]
        assert entry["main_set_cuffs"] == main_set
        assert entry["paired_cuffs"] == main_set - len(holes)
        by = {}
        for c in prep["cuffs"]:
            a = preds[(target, "ablation_ecg")].get(id(c), np.nan)
            if c["in_main"] and np.isfinite(a):
                b = preds[(target, "ppg")][id(c)]
                truth = c["delta_bp"][ti]
                by.setdefault(c["subject"], []).append(abs(a - truth) - abs(b - truth))
        # The per-subject difference is over the shared cuffs only.
        assert entry["mean_minus_ppg"] == pytest.approx(
            np.mean([np.mean(v) for v in by.values()]))
        # Endpoint 10 reports its own pairing; both phase models use the main
        # features, so every main-set cuff is shared.
        ten = report[target]["10_pat_given_phase"]
        assert ten["paired_cuffs"] == ten["main_set_cuffs"] == main_set
        assert ten["paired_subjects"] == len(prep["eligible"])


def test_counts_split_ecg_loss_and_calibration():
    rows = table(16, n=6, sbp_pat=1.0)
    marks = {("SYN_01", "S002", "E02"): "absent", ("SYN_01", "S002", "E03"): "unusable",
             ("SYN_02", "S002", "E04"): "pat", ("SYN_04", "S001", "E01"): "cal"}
    for r in rows:
        mark = marks.get((r["subject_id"], r["session_id"], r["event_id"]))
        if mark in ("absent", "unusable"):
            r["ecg_hr_bpm"], r["ecg_rmssd_ms"], r["pat_ms"] = "", "", ""
            r["flags"] = "ecg:absent" if mark == "absent" else "ecg:too_few_peaks"
        elif mark == "pat":
            r["pat_ms"] = ""
        elif mark == "cal":
            r["ppg_amplitude"] = ""
    counts = ra._counts(ra.prepare(rows, FAST))
    assert counts["ecg_pat_by_subject"]["SYN_01"] == {
        "ecg_absent": 1, "ecg_unusable": 1, "pat_failed": 0, "pat_available": 2}
    assert counts["ecg_pat_by_subject"]["SYN_02"]["pat_failed"] == 1
    assert counts["ecg_pat_by_phase"]["M0"]["ecg_absent"] == 1
    assert counts["ecg_pat_by_phase"]["M1"]["ecg_unusable"] == 1
    assert counts["ecg_pat_by_phase"]["M2"]["pat_failed"] == 1
    cal = counts["calibration_counts"]["SYN_04"]
    assert cal["bp0"] == 2 and cal["ppg_log_amplitude"] == 1 and cal["pat_ms"] == 2


def test_config_v2_differs_from_v1_only_in_the_amplitude_feature():
    """Config rq1-analysis-v2 (decided 2026-12-10): the amplitude enters every
    model as ln A, and the source of delta is recorded (SAP section 8); everything
    else is the v1 config, which is kept."""
    v1 = json.loads((ROOT / "configs/analysis/rq1_analysis_v1.json").read_text())

    def plain(config):
        text = json.dumps(config).replace("ppg_log_amplitude", "ppg_amplitude")
        out = json.loads(text.replace("log amplitude", "amplitude"))
        for key in ("version", "status", "note", "note_v2", "delta_source",
                    "delta_floor_mmhg", "delta_source_sap"):
            out.pop(key, None)
        return out

    assert CONFIG["version"] == "rq1-analysis-v2" and plain(CONFIG) == plain(v1)
    assert all("ppg_amplitude" not in spec["features"]
               for spec in CONFIG["models"].values())
    assert sum("ppg_log_amplitude" in spec["features"]
               for spec in CONFIG["models"].values()) == 5


def test_log_amplitude_is_a_log_ratio_to_the_m0_geometric_mean():
    """SAP section 4 (decided 2026-12-10): the baseline of ln A is its median over
    the session-1 M0 windows. M0 amplitudes 800 and 1250 give ln 1000 (their
    geometric mean), so a cuff of 2000 has delta ln 2, not ln(2000 / 1025) from
    the raw median."""
    rows = table(21, n=6)
    for r in rows:
        if r["subject_id"] == "SYN_00":
            r["ppg_amplitude"] = {("S001", "E01"): 800.0, ("S001", "E02"): 1250.0}.get(
                (r["session_id"], r["event_id"]), 2000.0)
    prep = ra.prepare(rows, FAST)
    cuffs = {(c["subject"], c["session"], c["event_id"]): c for c in prep["cuffs"]}
    delta = cuffs[("SYN_00", 2, "E03")]["x"]["ppg_log_amplitude"]
    assert delta == pytest.approx(np.log(2.0), abs=1e-12)
    assert abs(delta - np.log(2000 / 1025)) > 0.02
    assert prep["calibration_counts"]["SYN_00"]["ppg_log_amplitude"] == 2
    assert "SYN_00" in prep["eligible"]


def test_amplitude_not_above_zero_leaves_the_log_feature_missing():
    """ln A is missing when A <= 0 or empty: such an M0 window leaves the baseline
    median, a scored cuff gets no delta (so it is not in the main set), and a
    subject without a positive session-1 M0 amplitude has no baseline (count 0,
    reported) and cannot pass session 1."""
    rows = table(22, n=6)
    for r in rows:
        key = (r["subject_id"], r["session_id"], r["event_id"])
        if key in {("SYN_01", "S001", "E01"), ("SYN_01", "S002", "E03")}:
            r["ppg_amplitude"] = 0.0
        if key in {("SYN_02", "S001", "E01"), ("SYN_02", "S001", "E02")}:
            r["ppg_amplitude"] = -5.0 if key[2] == "E01" else ""
    amplitude = {(r["subject_id"], r["session_id"], r["event_id"]): r["ppg_amplitude"]
                 for r in rows}
    prep = ra.prepare(rows, FAST)
    cuffs = {(c["subject"], c["session"], c["event_id"]): c for c in prep["cuffs"]}
    assert prep["calibration_counts"]["SYN_01"]["ppg_log_amplitude"] == 1
    assert cuffs[("SYN_01", 2, "E04")]["x"]["ppg_log_amplitude"] == pytest.approx(
        np.log(amplitude[("SYN_01", "S002", "E04")] / amplitude[("SYN_01", "S001", "E02")]))
    assert "ppg_log_amplitude" not in cuffs[("SYN_01", 2, "E03")]["x"]
    assert not cuffs[("SYN_01", 2, "E03")]["main_ok"]
    assert prep["calibration_counts"]["SYN_02"]["ppg_log_amplitude"] == 0
    assert prep["excluded"]["SYN_02"] == "session1_not_passing"


def test_session2_ecg_counts_cover_subjects_excluded_for_it():
    """Finding 3 of the review: a subject who lost ECG on every session-2 cuff fails
    session 2 and leaves the eligible-only summaries; the all-subject block keeps
    it (4/4), skips pilots, and counts a readjusted session 2."""
    rows = table(17, n=6, sbp_pat=1.0)
    for r in rows:
        key = (r["subject_id"], r["session_id"], r["event_id"])
        if r["subject_id"] == "SYN_01" and r["session_id"] == "S002":
            r.update(ecg_hr_bpm="", ecg_rmssd_ms="", pat_ms="")
            r["flags"] = ("ecg:absent" if r["event_id"] in ("E01", "E02")
                          else "ecg:too_few_peaks")
        if r["subject_id"] == "SYN_02":
            r["pilot"] = 1
        if key == ("SYN_03", "S002", "E01"):
            r.update(status="no_result", sbp_mmhg="", dbp_mmhg="")
        if key == ("SYN_04", "S002", "E02"):
            r["led_readjusted"] = 1
    counts = ra._counts(ra.prepare(rows, FAST))
    assert "SYN_01" not in counts["ecg_loss_share"]  # the gap this block closes
    block = counts["session2_all_subjects"]
    subjects = block["by_subject"]
    assert sorted(subjects) == ["SYN_00", "SYN_01", "SYN_03", "SYN_04", "SYN_05"]
    assert subjects["SYN_01"] == {
        "rows": 4, "valid_cuffs": 4, "ecg_lost": 4, "ecg_absent": 2, "ecg_unusable": 2,
        "pat_failed": 0, "pat_available": 0, "ecg_loss_share": 1.0,
        "led_readjusted": False, "eligible": False,
        "excluded_reason": "session2_not_passing"}
    # A cuff without a result leaves the denominator, not the row count.
    assert subjects["SYN_03"]["rows"] == 4 and subjects["SYN_03"]["valid_cuffs"] == 3
    assert subjects["SYN_03"]["ecg_loss_share"] == 0.0 and subjects["SYN_03"]["eligible"]
    assert subjects["SYN_04"]["led_readjusted"] and not subjects["SYN_04"]["eligible"]
    phase = block["ecg_pat_by_phase"]
    assert phase["M0"]["ecg_absent"] == 2
    assert phase["M1"]["ecg_unusable"] == 1 and phase["M2"]["ecg_unusable"] == 1
    # M0 with PAT: two each for SYN_00, SYN_04, SYN_05, one for SYN_03.
    assert phase["M0"]["pat_available"] == 7


def test_committed_unchanged_sees_through_assume_unchanged(tmp_path):
    import subprocess

    from scripts.run_b2_pulsedb import committed_unchanged

    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                       cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q")
    path = tmp_path / "code.py"
    path.write_text("ALPHA = 1\n", encoding="utf-8")
    git("add", "code.py")
    git("commit", "-q", "-m", "x")
    assert committed_unchanged(tmp_path, path)
    git("update-index", "--assume-unchanged", "code.py")
    path.write_text("ALPHA = 37\n", encoding="utf-8")
    assert not committed_unchanged(tmp_path, path)


def test_a_secondary_model_that_cannot_be_fitted_does_not_stop_the_main_result():
    # Only SYN_00 keeps its M1 cuffs: in the fold that holds SYN_00 out, the M1
    # indicator of the endpoint 10 models is 0 on every training cuff, so they
    # cannot be fitted there. Before 2026-11-15 this stopped the whole analysis.
    rows = table(1, n=16)
    for r in rows:
        if r["phase"] == "M1" and r["subject_id"] != "SYN_00":
            r["status"], r["sbp_mmhg"], r["dbp_mmhg"] = "no_result", "", ""
    report = ra.analyze(rows, FAST)
    failures = report["main"]["model_fit_failures"]
    assert set(failures) == {f"{t}|{m}" for t in ra.TARGETS
                             for m in ("phase_ppg", "phase_ppg_pat")}
    assert all(f["held_out"] == "SYN_00" for v in failures.values() for f in v)
    for t in ra.TARGETS:
        assert "not_computed" in report["secondary"][t]["10_pat_given_phase"]
        assert report["secondary"][t]["model_phase_ppg"]["fit_failures"]
    # The main result is that of the same analysis without the endpoint 10 models.
    lean = copy.deepcopy(FAST)
    for m in ("phase_ppg", "phase_ppg_pat"):
        del lean["models"][m]
    del lean["comparison"]["with_phase"]
    other = ra.analyze(rows, lean)
    assert other["main"]["model_fit_failures"] == {}
    for t in ra.TARGETS:
        assert (report["main"]["targets"][t]["contrasts"]
                == other["main"]["targets"][t]["contrasts"])
        assert (report["main"]["targets"][t]["main_conclusion"]
                == other["main"]["targets"][t]["main_conclusion"])


def test_a_main_model_that_cannot_be_fitted_still_stops(monkeypatch):
    ridge = ra.loso_ridge
    full = FAST["models"][FAST["comparison"]["full"]]["features"]

    def broken(train, test, features, alpha, target, with_phase=False):
        if list(features) == full and not with_phase:
            raise ValueError("A feature is constant over the training cuffs of a fold")
        return ridge(train, test, features, alpha, target, with_phase)

    monkeypatch.setattr(ra, "loso_ridge", broken)
    with pytest.raises(ValueError, match="constant"):
        ra.analyze(table(2, n=6), FAST)


def test_cuffs_without_the_locked_led_codes_leave_main_training_and_calibration():
    # SAP sections 2-4, amended 2026-11-15: a cuff measured without the locked LED
    # codes (ppg:led_not_locked) leaves the calibration, the main set and the
    # training set on its own; endpoint 6 takes it back, calibration included.
    rows = table(11, n=6, sbp_pat=1.0)
    flagged = {("SYN_01", "S002", "E03"), ("SYN_02", "S001", "E01"),
               ("SYN_03", "S001", "E01"), ("SYN_03", "S001", "E02")}
    for r in rows:
        if (r["subject_id"], r["session_id"], r["event_id"]) in flagged:
            r["flags"] = "ppg:led_not_locked"
    prep = ra.prepare(rows, FAST)
    cuff = {(c["subject"], c["session"], c["event_id"]): c for c in prep["cuffs"]}
    assert not cuff[("SYN_01", 2, "E03")]["in_main"]
    assert not cuff[("SYN_01", 2, "E03")]["trainable"]
    assert all(cuff[("SYN_01", 2, e)]["in_main"] for e in ("E01", "E02", "E04"))
    # SYN_02 calibrates on its other session-1 M0 cuff only.
    assert prep["calibration_counts"]["SYN_02"]["bp0"] == 1
    assert cuff[("SYN_02", 1, "E02")]["delta_bp"] == pytest.approx([0.0, 0.0])
    assert prep["excluded"] == {"SYN_03": "session1_m0_led_not_locked"}
    report = ra.analyze(rows, FAST)
    counts = report["counts"]
    assert counts["led_not_locked_by_subject"] == {
        "SYN_00": 0, "SYN_01": 1, "SYN_02": 1, "SYN_03": 2, "SYN_04": 0, "SYN_05": 0}
    assert counts["skipped_by_phase"]["M1"]["led_not_locked"] == 1
    assert counts["skipped_by_phase"]["M1"]["valid_not_computable"] == 0
    # Endpoint 6: SYN_01's cuff and the 4 session-2 cuffs of SYN_03 come back.
    assert report["secondary"]["6_with_led_readjusted"]["main_cuffs_change"] == 5


def test_endpoint_6_never_takes_back_an_interrupted_recording():
    """Such a cuff has a label without a signal: back in the calibration it would move BP0
    and with it every delta of the person (SAP section 3, 2026-12-23)."""
    cut, readjusted = ("SYN_01", "S001", "E01"), ("SYN_02", "S002")
    rows = table(12, n=6, sbp_pat=1.0)
    for r in rows:
        if (r["subject_id"], r["session_id"], r["event_id"]) == cut:
            r.update(sbp_mmhg=float(r["sbp_mmhg"]) + 40, pat_ms="", ecg_hr_bpm="",
                     flags="ppg:led_not_locked;recording:interrupted")
            r.update({k: "" for k in r if k.startswith("ppg_")})
        if (r["subject_id"], r["session_id"]) == readjusted:
            r["led_readjusted"] = 1
    report = ra.analyze(rows, FAST)
    six = report["secondary"]["6_with_led_readjusted"]
    assert six["main_cuffs_change"] == 4                    # session 2 of SYN_02
    # The same as the main analysis of a study where nothing was readjusted.
    alone = ra.analyze([{**r, "led_readjusted": 0} for r in rows], FAST)
    assert _close(six["targets"], alone["main"]["targets"])


def _repeat(rows, subject, session, parent, event_id, reason, **change):
    """A repeat of ``parent`` appended as a new attempt (cuff-log-v2 link)."""
    base = next(r for r in rows if (r["subject_id"], r["session_id"], r["event_id"])
                == (subject, session, parent))
    row = {**copy.deepcopy(base), "event_id": event_id, "repeat_of_event_id": parent,
           "repeat_reason": reason, "sbp_mmhg": base["sbp_mmhg"] or 121.0,
           "dbp_mmhg": base["dbp_mmhg"] or 76.0, "status": "valid", **change}
    rows.append(row)
    return row


def _slot_table():
    rows = table(18, n=6, sbp_pat=1.0)
    for r in rows:
        if (r["subject_id"], r["session_id"], r["event_id"]) == ("SYN_00", "S002", "E01"):
            r.update(status="no_result", sbp_mmhg="", dbp_mmhg="")
    # SYN_00: the M0 without a result is repeated; the repeat labels the slot.
    _repeat(rows, "SYN_00", "S002", "E01", "E05", "no_result")
    # SYN_01: a valid M0 repeated for an observed motion; the original keeps the slot.
    _repeat(rows, "SYN_01", "S002", "E01", "E05", "observed_motion", sbp_mmhg=150.0)
    # SYN_02: the same in session 1; BP0 stays the mean of the two scheduled M0.
    _repeat(rows, "SYN_02", "S001", "E02", "E05", "observed_motion", sbp_mmhg=170.0)
    return rows


def test_one_label_per_slot_and_repeat_endpoints():
    """SAP sections 2-3 (decided 2026-11-27): the first valid attempt of a slot is
    its only label, in calibration, eligibility, training and evaluation."""
    rows = _slot_table()
    prep = ra.prepare(rows, FAST)
    cuff = {(c["subject"], c["session"], c["event_id"]): c for c in prep["cuffs"]}
    assert cuff[("SYN_00", 2, "E05")]["in_main"] and not cuff[("SYN_00", 2, "E01")]["valid"]
    assert cuff[("SYN_01", 2, "E01")]["in_main"]
    for key in (("SYN_01", 2, "E05"), ("SYN_02", 1, "E05")):
        assert cuff[key]["raw_valid"] and not cuff[key]["valid"]
        assert not cuff[key]["in_main"] and not cuff[key]["trainable"]
    # BP0 of SYN_02 uses its two scheduled M0, not the 170 mmHg repeat.
    assert prep["calibration_counts"]["SYN_02"]["bp0"] == 2
    expected = np.mean([float(r["sbp_mmhg"]) for r in rows
                        if (r["subject_id"], r["session_id"]) == ("SYN_02", "S001")
                        and r["event_id"] in ("E01", "E02")])
    assert cuff[("SYN_02", 1, "E01")]["bp"][0] - cuff[("SYN_02", 1, "E01")]["delta_bp"][0] \
        == pytest.approx(expected)
    counts = ra._counts(prep)["repeats"]
    assert counts == {"by_reason": {"no_result": 1, "observed_motion": 2}, "slots": 48,
                      "slots_without_label_by_phase": {"M0": 0, "M1": 0, "M2": 0},
                      "valid_not_chosen": 2}
    # Endpoint 13: the motion repeat replaces the valid original.
    motion = ra.prepare(rows, FAST, selection="motion_repeat")
    cuff = {(c["subject"], c["session"], c["event_id"]): c for c in motion["cuffs"]}
    assert cuff[("SYN_01", 2, "E05")]["in_main"] and not cuff[("SYN_01", 2, "E01")]["in_main"]
    assert motion["calibration_counts"]["SYN_02"]["bp0"] == 2  # E01 and the E05 repeat
    report = ra.analyze(rows, FAST)
    assert report["counts"]["main_cuffs"] == 6 * 4
    # Endpoint 12: without repeats SYN_00's first M0 of session 2 has no label.
    twelve = report["secondary"]["12_originals_only"]
    assert twelve["rows_dropped"] == 3 and twelve["main_cuffs_change"] == -1
    # One slot changed: SYN_00's first M0 of session 2 (E05 -> no label).
    assert twelve["slots_changed"] == 1 and twelve["subjects_with_changed_slots"] == ["SYN_00"]
    assert twelve["slots_without_label_by_phase"] == {"M0": 1, "M1": 0, "M2": 0}
    thirteen = report["secondary"]["13_motion_repeat"]
    assert thirteen["rows_dropped"] == 0 and thirteen["main_cuffs_change"] == 0
    # Two slots take the motion repeat: SYN_01 S002 and SYN_02 S001 (E05 each).
    assert thirteen["slots_changed"] == 2
    assert thirteen["subjects_with_changed_slots"] == ["SYN_01", "SYN_02"]
    # A valid repeat that was not chosen is not counted as invalid.
    skipped = report["counts"]["skipped_by_phase"]["M0"]
    assert skipped["valid_not_chosen"] == 1 and skipped["not_valid"] == 1


@pytest.mark.parametrize("change, message", [
    (dict(phase="M1"), "only at M0"),
    (dict(repeat_of_event_id="E09"), "not a cuff of the same subject"),
    (dict(repeat_reason="bad_signal"), "repeat_reason must be"),
])
def test_repeat_links_are_checked_in_the_analysis_too(change, message):
    rows = table(19, n=4)
    _repeat(rows, "SYN_00", "S002", "E01", "E05", "no_result", **change)
    with pytest.raises(ValueError, match=message):
        ra.prepare(rows, FAST)


def test_repeat_chains_are_limited():
    rows = table(19, n=4)
    _repeat(rows, "SYN_00", "S002", "E01", "E05", "observed_motion")
    _repeat(rows, "SYN_00", "S002", "E01", "E06", "observed_motion")
    with pytest.raises(ValueError, match="already repeated"):
        ra.prepare(rows, FAST)
    rows = table(19, n=4)
    _repeat(rows, "SYN_00", "S002", "E01", "E05", "observed_motion")
    _repeat(rows, "SYN_00", "S002", "E05", "E06", "observed_motion")
    _repeat(rows, "SYN_00", "S002", "E06", "E07", "observed_motion")
    with pytest.raises(ValueError, match="more than 2 repeats"):
        ra.prepare(rows, FAST)
    # Real rows need the two columns of cuff-log-v2.
    real = _real(table(19, n=4))
    del real[0]["repeat_reason"]
    with pytest.raises(ValueError, match="repeat_reason.*cuff-log-v2"):
        ra.prepare(real, FAST)


def test_session2_window_uses_local_dates_and_endpoint_14():
    """SAP section 2 (decided 2026-11-27): 7 to 28 days inclusive between the local
    dates (UTC+07:00) of the two sessions; outside, the subject leaves the main
    analysis and comes back in endpoint 14."""
    rows = _real(table(20, n=6, sbp_pat=1.0))
    starts = {"SYN_01": "2026-12-30T08:00:00+00:00",   # 29 days: late
              "SYN_02": "2026-12-29T08:00:00+00:00",   # 28 days: inside
              "SYN_03": "2026-12-08T08:00:00+00:00",   # 7 days: inside
              # 6 days in UTC, but 2026-12-08 03:00 at the site: 7 days, inside.
              "SYN_04": "2026-12-07T20:00:00+00:00",
              "SYN_05": "2026-12-07T08:00:00+00:00"}   # 6 days: early
    for r in rows:
        if r["session_id"] == "S002" and r["subject_id"] in starts:
            r["session_start_utc"] = starts[r["subject_id"]]
    prep = ra.prepare(rows, FAST)
    assert {s: w["days"] for s, w in prep["session_windows"].items()} == {
        "SYN_00": 14, "SYN_01": 29, "SYN_02": 28, "SYN_03": 7, "SYN_04": 7, "SYN_05": 6}
    assert prep["excluded"] == {"SYN_01": "session2_outside_window",
                                "SYN_05": "session2_outside_window"}
    report = ra.analyze(rows, FAST)
    fourteen = report["secondary"]["14_with_session2_outside_window"]
    assert fourteen["timing_deviations"] == {"SYN_01": 29, "SYN_05": 6}
    assert fourteen["readmitted"] == ["SYN_01", "SYN_05"]
    assert fourteen["readmitted_early"] == ["SYN_05"]
    assert fourteen["readmitted_late"] == ["SYN_01"]
    assert fourteen["eligible_subjects"] == 6 and fourteen["main_cuffs_change"] == 8
    assert fourteen["slots_changed"] == 0
    # A pilot outside the window is a timing deviation but is not taken back.
    for r in rows:
        if r["subject_id"] == "SYN_01":
            r["pilot"] = 1
    fourteen = ra.analyze(rows, FAST)["secondary"]["14_with_session2_outside_window"]
    assert fourteen["timing_deviations"] == {"SYN_01": 29, "SYN_05": 6}
    assert fourteen["readmitted"] == ["SYN_05"]
    assert fourteen["excluded"] == {"SYN_01": "pilot"}
    # Nor is somebody who fails session 2 whatever its date.
    for r in rows:
        if (r["subject_id"], r["session_id"]) == ("SYN_05", "S002"):
            r["pat_ms"] = ""
    fourteen = ra.analyze(rows, FAST)["secondary"]["14_with_session2_outside_window"]
    assert fourteen["timing_deviations"] == {"SYN_01": 29, "SYN_05": 6}
    assert fourteen["readmitted"] == fourteen["readmitted_early"] == []
    assert fourteen["excluded"] == {"SYN_01": "pilot", "SYN_05": "session2_not_passing"}


def test_session_adjudication_maps_and_drops_recordings():
    """SAP section 2 (decided 2026-11-27): the reviewed table fixes session identity
    before the analysis; raw rows are not changed."""
    rows = _real(table(21, n=6, sbp_pat=1.0))
    for r in rows:
        if (r["subject_id"], r["session_id"]) == ("SYN_01", "S002"):
            r["session_id"] = "S003"  # a typo in the session metadata
    extra = [{**r, "session_id": "S003",
              "session_start_utc": "2026-12-20T08:00:00+00:00"}
             for r in rows if (r["subject_id"], r["session_id"]) == ("SYN_02", "S002")]
    rows += extra
    with pytest.raises(ValueError, match="only S001 and S002"):
        ra.prepare(rows, FAST)
    table_rows = _adjudication(rows, {
        ("SYN_01", "S003", "meas1"): {"adjudicated_session_id": "S002",
                                      "disposition": "remap", "reason": "typo"},
        ("SYN_02", "S003", "meas1"): {"adjudicated_session_id": "",
                                      "disposition": "extra_visit",
                                      "reason": "visit after an aborted S002"},
        ("SYN_03", "S002", "meas1"): {"adjudicated_session_id": "",
                                      "disposition": "quarantine",
                                      "reason": "identity unclear"}})
    table_rows.append({**table_rows[0], "recording": "unused_rec"})
    kept, info = ra.apply_adjudication(rows, table_rows, "+07:00")
    assert info["rows_by_disposition"] == {"keep": 6 * 8 - 4 - 4, "remap": 4,
                                           "extra_visit": 4, "quarantine": 4}
    assert info["recordings"]["remap"] == ["SYN_01|S003|meas1"]
    assert info["entries_without_rows"] == ["SYN_00|S001|unused_rec"]
    assert len(kept) == 6 * 8 - 4
    assert rows[8]["session_id"] in ("S001", "S002", "S003")  # inputs untouched
    assert sum(r["session_id"] == "S003" for r in rows) == 8
    prep = ra.prepare(kept, FAST)
    # The remapped S002 counts; the quarantined one is gone, so SYN_03 has no S002.
    assert "SYN_01" in prep["eligible"]
    assert prep["excluded"] == {"SYN_03": "session2_not_passing"}


@pytest.mark.parametrize("override, message", [
    ({"reviewer_2": "R1"}, "two different reviewers"),
    ({"reviewer_1": ""}, "two different reviewers"),
    ({"adjudicated_session_id": "S002"}, "keep needs the same session"),
    ({"disposition": "remap", "reason": "x"}, "remap needs the other"),
    ({"disposition": "quarantine"}, "has no adjudicated session"),
    ({"disposition": "quarantine", "adjudicated_session_id": ""}, "needs a reason"),
    ({"disposition": "drop"}, "disposition must be"),
    ({"decided_date": "20/05/2027"}, "YYYY-MM-DD"),
    ({"raw_session_id": "S002", "adjudicated_session_id": "S002"}, "appears twice"),
    ({"raw_session_id": "S003", "adjudicated_session_id": "S003"},
     "Cuff SYN_00/S001/E01: recording 'meas1' is not in the session adjudication table"),
    ({"raw_session_id": ""}, "raw_session_id is empty"),
    ({"evidence": " "}, "evidence is empty"),
    ({"visit_date_local": "2026-12-02"}, "the adjudication table says 2026-12-02"),
    ({"visit_date_local": ""}, "visit_date_local must be"),
])
def test_session_adjudication_is_strict(override, message):
    rows = _real(table(22, n=2))
    entries = _adjudication(rows, {("SYN_00", "S001", "meas1"): override})
    with pytest.raises(ValueError, match=message):
        ra.apply_adjudication(rows, entries, "+07:00")


def test_session_adjudication_needs_every_real_recording():
    rows = _real(table(22, n=2))
    entries = [e for e in _adjudication(rows)
               if (e["subject_id"], e["raw_session_id"]) != ("SYN_01", "S002")]
    with pytest.raises(ValueError, match="not in the session adjudication table"):
        ra.apply_adjudication(rows, entries, "+07:00")
    with pytest.raises(ValueError, match="appears twice"):
        ra.apply_adjudication(rows, _adjudication(rows) + _adjudication(rows)[:1],
                              "+07:00")
    # SYNTHETIC rows may stay out of the table.
    synthetic = table(22, n=2)
    kept, info = ra.apply_adjudication(synthetic, [], "+07:00")
    assert kept == synthetic and info["rows_by_disposition"]["keep"] == 0


def test_pilot_on_a_dropped_visit_still_marks_the_subject():
    """Review 2026-11-27: pilot status is per subject, so it survives when the
    recording that carries it is an extra visit taken out of the analysis."""
    rows = _real(table(23, n=4, sbp_pat=1.0))
    extra = [{**r, "session_id": "S003", "pilot": 1,
              "session_start_utc": "2026-12-20T08:00:00+00:00"}
             for r in rows if (r["subject_id"], r["session_id"]) == ("SYN_01", "S002")]
    entries = _adjudication(rows + extra, {
        ("SYN_01", "S003", "meas1"): {"adjudicated_session_id": "",
                                      "disposition": "extra_visit", "reason": "x"}})
    kept, _ = ra.apply_adjudication(rows + extra, entries, "+07:00")
    assert ra.prepare(kept, FAST)["excluded"] == {"SYN_01": "pilot"}


def test_real_and_synthetic_tables_are_not_mixed(tmp_path):
    real = _write(tmp_path / "real.csv", _real(table(8, n=4)))
    synthetic = _write(tmp_path / "syn.csv", table(9, n=4))
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(FAST))
    with pytest.raises(ValueError, match="cannot be analysed together"):
        run_rq1_analysis.run([real, synthetic], config_path, tmp_path / "out")


@pytest.mark.parametrize("parent_status, reason, message", [
    ("device_error", "observed_motion", "never repeated"),
    ("valid", "no_result", "has status valid"),
])
def test_repeat_reason_must_fit_the_repeated_attempt(parent_status, reason, message):
    rows = table(24, n=4)
    for r in rows:
        if (r["subject_id"], r["session_id"], r["event_id"]) == ("SYN_00", "S002", "E01"):
            r["status"] = parent_status
            if parent_status != "valid":
                r.update(sbp_mmhg="", dbp_mmhg="")
    _repeat(rows, "SYN_00", "S002", "E01", "E05", reason)
    with pytest.raises(ValueError, match=message):
        ra.prepare(rows, FAST)


def test_an_unlinked_repeat_is_not_a_slot_of_its_own():
    rows = table(24, n=4)
    extra = _repeat(rows, "SYN_00", "S002", "E01", "E05", "observed_motion")
    extra.update(repeat_of_event_id="", repeat_reason="")  # the link was left out
    with pytest.raises(ValueError, match="more than 2 scheduled M0"):
        ra.prepare(rows, FAST)


def test_the_label_never_looks_at_the_signal_and_chains_cross_tables():
    rows = table(25, n=4, sbp_pat=1.0)
    for r in rows:
        key = (r["subject_id"], r["session_id"], r["event_id"])
        if key == ("SYN_00", "S002", "E01"):
            r["pat_ms"] = ""  # valid but not computable
        if key == ("SYN_01", "S002", "E01"):
            r.update(status="no_result", sbp_mmhg="", dbp_mmhg="")
    # SYN_00: the valid original keeps the slot although its repeat has PAT.
    _repeat(rows, "SYN_00", "S002", "E01", "E05", "observed_motion", pat_ms=200.0)
    # SYN_01: two links, the rows of the chain shuffled as if from other tables.
    _repeat(rows, "SYN_01", "S002", "E01", "E05", "no_result", status="no_result",
            sbp_mmhg="", dbp_mmhg="")
    _repeat(rows, "SYN_01", "S002", "E05", "E06", "no_result")
    rows = rows[-1:] + rows[:-1]
    prep = ra.prepare(rows, FAST)
    cuff = {(c["subject"], c["session"], c["event_id"]): c for c in prep["cuffs"]}
    assert cuff[("SYN_00", 2, "E01")]["selected"]
    assert not cuff[("SYN_00", 2, "E01")]["in_main"]  # no PAT: out, not replaced
    assert not cuff[("SYN_00", 2, "E05")]["selected"]
    assert cuff[("SYN_01", 2, "E06")]["selected"] and cuff[("SYN_01", 2, "E06")]["in_main"]


def test_delta_by_convention_also_reads_at_the_floor():
    # SAP section 8 (decided 2026-12-10): when the pilot cannot estimate delta for an
    # outcome, delta is the cap by convention and the reading at the 1 mmHg floor is
    # reported as well; a delta from the pilot gives one reading.
    config = {**FAST, "delta_mmhg": {"SBP": 2.0, "DBP": 1.5},
              "delta_source": {"SBP": "cap_convention", "DBP": "pilot"}}
    report = ra.analyze(table(2), config)
    sbp, dbp = conclusion(report, "SBP"), conclusion(report, "DBP")
    key = "ci_975" if sbp["level_used"] == 0.975 else "ci_95"
    low, high = report["main"]["targets"]["SBP"]["contrasts"]["d"][key]
    assert sbp["delta_source"] == "cap_convention" and sbp["delta_mmhg"] == 2.0
    assert sbp["reading"] == ra.reading(low, high, 2.0)
    assert sbp["reading_at_floor"] == ra.reading(low, high, 1.0)
    assert dbp["delta_source"] == "pilot" and "reading_at_floor" not in dbp
    with pytest.raises(ValueError, match="delta_source"):
        ra.analyze(table(2), {**FAST, "delta_source": {"SBP": "guess"}})


@pytest.mark.parametrize("delta, source, floor, message", [
    ({"SBP": None}, {"SBP": "cap_convention"}, 1.0, "delta_mmhg is null"),
    ({"SBP": 1.5}, {"SBP": "cap_convention"}, 1.0, "the cap"),
    ({"SBP": 2.0}, {"SBP": "cap_convention"}, 2.0, "delta_floor_mmhg"),
    ({"SBP": 2.0}, {}, 1.0, "without its delta_source"),
    ({"SBP": 2.5}, {"SBP": "pilot"}, 1.0, "multiple of"),
    ({"DBP": 1.2}, {"DBP": "pilot"}, 1.0, "multiple of"),
    ({"DBP": 0.5}, {"DBP": "pilot"}, 1.0, "multiple of"),
    ({"DBP": True}, {"DBP": "pilot"}, 1.0, "multiple of"),
])
def test_delta_settings_are_those_sap_section_8_can_give(delta, source, floor, message):
    # Checked before any computation (2026-12-10): a source needs a delta, a delta
    # needs a source (config v2), delta is a multiple of 0.5 mmHg from the 1 mmHg
    # floor to the cap (2 / 1.5 mmHg), the convention is the cap itself, and the
    # floor is that of the rule.
    config = {**FAST, "delta_mmhg": {"SBP": None, "DBP": None, **delta},
              "delta_source": {"SBP": None, "DBP": None, **source},
              "delta_floor_mmhg": floor}
    with pytest.raises(ValueError, match=message):
        ra.analyze(table(2), config)


def test_delta_settings_that_pass():
    ra.check_delta_settings({**FAST, "delta_mmhg": {"SBP": 1.5, "DBP": 1.5},
                             "delta_source": {"SBP": "pilot", "DBP": "cap_convention"}})
    # Config v1 has no source: delta alone, as before.
    v1 = json.loads((ROOT / "configs/analysis/rq1_analysis_v1.json").read_text())
    ra.check_delta_settings({**v1, "delta_mmhg": {"SBP": 2.0, "DBP": 1.0}})
