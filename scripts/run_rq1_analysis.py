"""RQ1 analysis of SAP v1 from per-cuff feature tables: one command, one run.

Input: one or more ``cuff_features.csv`` (scripts/device_session.py,
docs/data_convention.md 4.6); ``led_readjusted`` and ``pilot`` are required on every
non-SYNTHETIC row. Output, to a NEW directory: ``report.json`` (every number, with the
provenance), ``summary.md`` (main tables), ``cuff_predictions.csv`` (one row per cuff and
outcome; it holds subject codes, so the directory stays outside Git) and the figures of
SAP section 11 as PNG and PDF.

For any non-SYNTHETIC row the run is refused unless the config status is
``LOCKED`` and docs/protocol/sap_v1.md, the config and every file of ``LOCKED`` are
tracked by Git and unchanged against HEAD (SAP section 12), so the outer LOSO loop
of G5 runs once on committed choices. "Unchanged" compares file contents with the
blobs of HEAD (added 2026-11-14). The gate guards against running real data by
mistake through this script; it does not stop a deliberate bypass (calling
``analyze`` directly, or editing a provenance file), so RQ1 results are reported
only from a ``report.json`` this script wrote.
"""

import argparse
import csv
import json
import platform
import sys
from datetime import datetime, timezone
from functools import partial
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from software._provenance import strict_json, text_file_sha256  # noqa: E402
from software.device.session_index import (  # noqa: E402
    check_led_codes,
    check_planned_visits,
    check_session_indexes,
    check_visit_folder,
    correction_counts,
    measured_visits,
    participants,
    read_planned_visits,
)
from software.device.session_ingest import sha256_file  # noqa: E402
from software.evaluation.rq1_analysis import (  # noqa: E402
    ADJUDICATION_COLUMNS,
    TARGETS,
    analyze,
    apply_adjudication,
)
from software.evaluation.rq1_figures import write_figures  # noqa: E402
from scripts.device_session import CODE as FEATURE_CODE  # noqa: E402
from scripts.device_session import CONFIG as FEATURE_CONFIG  # noqa: E402

ANALYSIS_CODE = ("software/__init__.py", "software/evaluation/__init__.py",
                 "software/evaluation/rq1_analysis.py",
                 "software/evaluation/mean_intervals.py",
                 "software/evaluation/repeated_agreement.py",
                 "software/evaluation/rq1_figures.py",
                 "software/evaluation/rq1_holm_loso.py",
                 "software/evaluation/rq1_sensitivity.py", "software/_provenance.py",
                 "software/device/session_index.py",
                 "scripts/run_rq1_analysis.py", "scripts/run_b2_pulsedb.py")
# The analysis, the feature step that made the tables and its config (added 2026-11-14).
LOCKED = tuple(dict.fromkeys(("docs/protocol/sap_v1.md", *ANALYSIS_CODE, *FEATURE_CODE,
                              FEATURE_CONFIG)))
# Config status set by the SAP locking commit (proposed 2026-11-13, approved 2026-11-14).
LOCKED_STATUS = "LOCKED"
# SHA-256 of the reviewed session adjudication table, committed before the run (session
# app spec section 10.1, point 13, decided 2026-11-27); it holds no subject code.
ADJUDICATION_LOCK = REPO / "configs/data/session_adjudication_lock.json"
ADJUDICATION_LOCK_VERSION = "session-adjudication-lock-v1"


def _git(*args):
    import subprocess

    try:
        return subprocess.check_output(["git", *args], cwd=REPO, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def read_tables(paths, allow_empty=False):
    """Rows of the tables. One table may be empty (an MCU session or a visit
    without a cuff, added 2026-11-29); the tables together must not be."""
    rows = []
    for path in paths:
        with open(path, newline="", encoding="utf-8") as handle:
            rows.extend(csv.DictReader(handle))
    if not rows and not allow_empty:
        raise ValueError("No cuff rows in the feature tables")
    return rows


def table_runs(tables, rows_by_table):
    """Whose table each one is (subject, session, recording, MCU session index) and
    its hash, from the provenance.json beside it. The rows must say the same. Tables
    without a provenance and SYNTHETIC ones are left out."""
    out = []
    for path in tables:
        prov_path = Path(path).with_name("provenance.json")
        if not prov_path.is_file():
            continue
        prov = json.loads(prov_path.read_text(encoding="utf-8"))
        if prov.get("source_type") == "SYNTHETIC":
            continue
        name = (prov.get("recording") or "").replace("\\", "/").rstrip("/").split("/")[-1]
        run = {"subject_id": prov.get("subject_id"), "session_id": prov.get("session_id"),
               "recording": name}
        other = {tuple(r.get(k) for k in run) for r in rows_by_table[str(path)]} - {
            tuple(run.values())}
        if other:
            raise ValueError(f"{path}: rows of {sorted(other, key=str)}, provenance.json "
                             f"says {tuple(run.values())}")
        out.append({**run, "session_index": prov.get("session_index"),
                    "table_sha256": sha256_file(path)})
    return out


def check_committed(config, config_path):
    """Gate for non-SYNTHETIC data (SAP section 12): the config must be LOCKED and
    the config file itself, the SAP and the code must be tracked and equal HEAD
    (``committed_unchanged``: no symlink, no copy outside the repository)."""
    from scripts.run_b2_pulsedb import committed_unchanged

    if config.get("status") != LOCKED_STATUS:
        raise ValueError(f"Real data: the config status must be {LOCKED_STATUS} (SAP "
                         f"section 12), got {config.get('status')!r}")
    files = {"config": committed_unchanged(REPO, config_path),
             **{name: committed_unchanged(REPO, REPO / name) for name in LOCKED}}
    bad = sorted(name for name, ok in files.items() if not ok)
    if bad:
        raise ValueError("Real data: commit the SAP, the config and the analysis code "
                         f"first (SAP section 12); not committed or changed: {bad}")
    return files


def commit_text_sha256(commit, path):
    """LF-normalised SHA-256 of ``path`` as stored in ``commit``; None when the
    object is not a commit of this repository (a tree id is refused) or the file
    does not exist in it."""
    import subprocess

    from software._provenance import text_sha256

    if not commit or not all(ch in "0123456789abcdef" for ch in str(commit).lower()):
        return None
    try:
        kind = subprocess.check_output(["git", "cat-file", "-t", str(commit)], cwd=REPO,
                                       text=True, stderr=subprocess.DEVNULL).strip()
        if kind != "commit":
            return None
        blob = subprocess.check_output(["git", "show", f"{commit}:{path}"], cwd=REPO,
                                       stderr=subprocess.DEVNULL)
    except (OSError, subprocess.CalledProcessError):
        return None
    return text_sha256(blob)


def check_feature_provenance(tables, rows_by_table):
    """Each feature table must come with the provenance.json that
    scripts/device_session.py wrote next to it. Its source type must match the
    rows and, when it lists the table, the table hash must match (any table).
    For non-SYNTHETIC rows it must also list the table, show a clean workspace,
    name a commit of this repository that holds exactly the recorded feature code
    and config, and those hashes must equal the files locked now (added
    2026-11-14; binding and commit check after review the same day). Returns
    {table: provenance summary} for the report."""
    out = {}
    for path in tables:
        rows = rows_by_table[str(path)]
        row_sources = sorted({r.get("source_type") or "UNKNOWN" for r in rows})
        prov_path = Path(path).with_name("provenance.json")
        if not rows:
            # An empty table says nothing about its source: its provenance does.
            if not prov_path.is_file():
                raise ValueError(f"{path}: an empty table needs its provenance.json")
            row_sources = [json.loads(prov_path.read_text(encoding="utf-8")).get(
                "source_type") or "UNKNOWN"]
        if not prov_path.is_file():
            if row_sources != ["SYNTHETIC"]:
                raise ValueError(f"Real data: no provenance.json next to {path}")
            out[str(path)] = None
            continue
        prov = json.loads(prov_path.read_text(encoding="utf-8"))
        if [prov.get("source_type")] != row_sources:
            raise ValueError(f"{path}: rows say {row_sources}, provenance.json says "
                             f"{prov.get('source_type')!r}")
        listed = (prov.get("outputs_sha256") or {}).get(Path(path).name)
        real = row_sources != ["SYNTHETIC"]
        if (listed is not None or real) and listed != sha256_file(path):
            raise ValueError(f"{path}: table is not the one provenance.json describes "
                             "(hash differs or not listed)")
        if real:
            commit = prov.get("git_commit")
            if prov.get("git_dirty") is not False or not commit:
                raise ValueError(f"{path}: features made from an uncommitted workspace")
            code = prov.get("code_sha256") or {}
            wrong = sorted(c for c in FEATURE_CODE
                           if code.get(c) != text_file_sha256(REPO / c))
            if wrong:
                raise ValueError(f"{path}: feature code differs from the locked code: {wrong}")
            if prov.get("config_sha256") != text_file_sha256(REPO / FEATURE_CONFIG):
                raise ValueError(f"{path}: feature config differs from {FEATURE_CONFIG}")
            recorded = {**{c: code.get(c) for c in FEATURE_CODE},
                        FEATURE_CONFIG: prov.get("config_sha256")}
            at_commit = sorted(c for c, value in recorded.items()
                               if commit_text_sha256(commit, c) != value)
            if at_commit:
                raise ValueError(f"{path}: commit {commit!r} does not hold the recorded "
                                 f"feature code and config: {at_commit}")
        out[str(path)] = {"provenance_sha256": sha256_file(prov_path),
                          **{k: prov.get(k) for k in ("git_commit", "git_dirty",
                                                      "source_type", "config_sha256")}}
    return out


def fmt(value):
    return "-" if value is None else f"{value:.2f}"


def rq2b_md(rq2b):
    """Endpoint 8 in the summary: the version by maneuver; the rest is in the report."""
    lines = ["## Same session against the other session (RQ2b, endpoint 8, descriptive)", "",
             "MAE on the maneuver cuffs (M1, M2) of session 1 and of the later sessions: "
             "each maneuver first, then the equal-weight mean over the maneuvers a person "
             "has in both sets. e = MAE other session - MAE same session.", "",
             "| Outcome | Model | Subjects | MAE same session [CI 95 %] "
             "| MAE other session [CI 95 %] | Mean e [CI 95 %] |",
             "| --- | --- | --- | --- | --- | --- |"]
    for target in TARGETS:
        for model, versions in rq2b[target].items():
            row, cells = versions["by_maneuver"], []
            for value, ci in (("mae_same_session", "ci_95_same_session"),
                              ("mae_other_session", "ci_95_other_session"),
                              ("mean_e", "ci_95")):
                low, high = row.get(ci) or (None, None)
                cells.append(f"{fmt(row.get(value))} [{fmt(low)}; {fmt(high)}]")
            lines.append(f"| {target} | {model} | {row['n_subjects']} | "
                         + " | ".join(cells) + " |")
    cuffs = "; ".join(f"{name} " + ", ".join(f"{p} {n}" for p, n in rq2b["cuffs"][k].items())
                      for k, name in (("same", "session 1"), ("other", "later sessions")))
    return lines + ["", f"Cuffs: {cuffs}. Subjects without a maneuver in both sets: "
                    f"{len(rq2b['subjects_without_shared_maneuver'])}.",
                    "The difference is not only the drift of the calibration: wearing the "
                    "device again, the BP level of the day, PEP and getting used to the "
                    "maneuvers are in it too. Each maneuver, the people with both and the "
                    "cuffs pooled as they are: report.json.", ""]


def bland_altman_md(agreement):
    lines = ["## Bland-Altman for repeated measurements (SAP 11, descriptive)", "",
             "e = predicted - reference delta BP. Limits of agreement = bias +/- 1.96 x "
             "sqrt(between-person + within-person variance), one-way ANOVA by person "
             "(Bland and Altman 2007). Bias: equal-weight mean of the persons' means; the "
             "paper pools the cuffs, last column.", "",
             "| Outcome | Model | Bias [CI 95 %] | Lower limit [CI 95 %] "
             "| Upper limit [CI 95 %] | SD between | SD within | Bias of pooled cuffs |",
             "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    zou = []
    for target in TARGETS:
        for model, a in agreement[target].items():
            cells = [f"{fmt(a[k])} [{fmt(a['ci_95'][k][0])}; {fmt(a['ci_95'][k][1])}]"
                     for k in ("bias", "loa_low", "loa_high")]
            lines.append(f"| {target} | {model} | " + " | ".join(cells)
                         + f" | {fmt(a['between_variance'] ** 0.5)}"
                         f"{' (negative, set to 0)' if a['between_set_to_zero'] else ''}"
                         f" | {fmt(a['within_variance'] ** 0.5)} | "
                         f"{fmt(a['bias_pooled_cuffs'])} |")
            z = a["zou"]
            zou.append(f"- {target}, {model}: " + "; ".join(
                f"{name} {fmt(z[k])} [{fmt(z['ci_95'][k][0])}; {fmt(z['ci_95'][k][1])}]"
                for k, name in (("loa_low", "lower"), ("loa_high", "upper"))))
    return lines + ["", "Limits with the method of Zou (2013), as the sensitivity. With 15 "
                    "to 35 people its CIs hold about 95 % in simulation, the bootstrap CIs "
                    "above only 85 to 93 %:", "", *zou,
                    "", "Assumed: the same within-person variance for everyone; independent "
                    "errors within a person (session and phase ignored); a number of cuffs "
                    "that does not depend on the values. The bootstrap keeps the LOSO "
                    "predictions fixed (SAP 5). Figures: d_by_subject, delta_bp_by_phase, "
                    "bland_altman (PNG, PDF).", ""]


def write_predictions(rows, path):
    """``cuff_predictions`` of the report as CSV; empty where a model has none."""
    with open(path, "x", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def summary_md(report):
    lines = [f"# RQ1 ({report['version']})", "",
             f"Subjects: {report['subjects']['eligible']} eligible of "
             f"{report['subjects']['total']}; main-set cuffs "
             f"{report['counts']['main_cuffs']}. Source: {report['source_types']}.", ""]
    if report["session_indexes"]:
        visits = report["session_indexes"]["corrections"]
        moved = [f"{v['subject_id']} {v['session_id']} {c['slot']}" for v in visits
                 for c in v["label_changes"]]
        lines += [f"Corrected after the visit (SAP 2): {sum(v['values'] for v in visits)} "
                  f"values in {len(visits)} visits, "
                  f"{sum(v['after_an_ingest'] for v in visits)} of them once the visit had "
                  "been ingested. Scheduled cuffs whose label now comes from another "
                  f"attempt: {', '.join(moved) or 'none'}.", ""]
    for target in TARGETS:
        t = report["main"]["targets"][target]
        # SAP section 11 (2026-12-10): ME per subject next to the pooled ME and SD.
        lines += [f"## {target}", "",
                  "| Model | MAE (mmHg) | ME per subject | ME pooled cuffs | SD pooled cuffs "
                  "| Subjects | Cuffs |", "| --- | --- | --- | --- | --- | --- | --- |"]
        for name, row in t["models"].items():
            if name == "reference_delta":
                continue
            lines.append(f"| {name} | {fmt(row['mae'])} | "
                         f"{fmt(row['all']['me_subject_balanced'])} | "
                         f"{fmt(row['all']['me'])} | {fmt(row['all']['sd'])} | "
                         f"{row['n_subjects']} | {row['all']['n']} |")
        lines.append("")
        for name, c in t["contrasts"].items():
            lines.append(f"- {name} (vs {c['reference']}): mean {c['mean']:.2f}, "
                         f"CI 97.5 % [{c['ci_975'][0]:.2f}; {c['ci_975'][1]:.2f}], "
                         f"CI 95 % [{c['ci_95'][0]:.2f}; {c['ci_95'][1]:.2f}]")
        m = t["main_conclusion"]
        floor = (f"; delta {m['delta_mmhg']} mmHg by convention (SAP 8), reading at the "
                 f"floor: {m['reading_at_floor']}" if "reading_at_floor" in m else "")
        lines += [f"- Main conclusion (Holm, SAP 6): {'declared' if m['declared'] else 'not declared'}"
                  f" at {m['level_used'] * 100:.1f} %; reading: {m['reading']}{floor}", ""]
    changed = report["main"]["ci_sensitivity"]["changed"]
    lines += [("Main conclusion changes with the CI method: " + ", ".join(changed)
               + " (SAP 5: not robust)") if changed
              else "Main conclusion is the same with every sensitivity CI (SAP 5).", ""]
    lines += rq2b_md(report["secondary"]["8_rq2b"])
    lines += bland_altman_md(report["bland_altman"])
    lines += [f"WARNING: {w}" for w in report["warnings"]]
    if report["warnings"]:
        lines.append("")
    if any(s != "SYNTHETIC" for s in report["source_types"]):
        lines.append("Secondary endpoints are not confirmatory (SAP section 11).")
    else:
        lines.append("SYNTHETIC input: these numbers only verify code.")
    return "\n".join(lines) + "\n"


def read_adjudication(path):
    """The session adjudication table (SAP section 2, decided 2026-11-27): a CSV
    with exactly ``ADJUDICATION_COLUMNS``."""
    with open(path, newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != ADJUDICATION_COLUMNS:
            raise ValueError(f"{path}: columns must be {ADJUDICATION_COLUMNS}")
        return list(reader)


def read_index(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def read_lock(path, real, adjudication, digest):
    """The adjudication lock: version, ``sha256``, ``locked_date``. For real data it
    must be tracked by Git and equal HEAD, like the config. ``digest``, the SHA-256 of
    the table ``adjudication``, must be the locked one."""
    lock = json.loads(Path(path).read_text(encoding="utf-8"))
    if lock.get("version") != ADJUDICATION_LOCK_VERSION:
        raise ValueError(f"{path}: version must be {ADJUDICATION_LOCK_VERSION}")
    if real:
        from scripts.run_b2_pulsedb import committed_unchanged

        if not committed_unchanged(REPO, Path(path)):
            raise ValueError(f"{path}: the adjudication lock must be committed and "
                             "unchanged (session app spec 10.1, point 13)")
    if str(lock.get("sha256", "")).lower() != digest:
        raise ValueError(f"{adjudication}: SHA-256 {digest} differs from the locked "
                         f"value in {path}")
    return lock


def _must(_name, step):
    """A check of the real run: what it raises stops the run."""
    return step()


def _given(value, what):
    if not value:
        raise ValueError(f"Real data need {what}")


def load_inputs(tables, config_path, adjudication=None, adjudication_lock=None,
                session_indexes=None, planned_visits=None, check=_must, relabel=None,
                open_visits=False):
    """What ``analyze`` needs, after every check of a real run, in order.

    The label-blind trial run (scripts/rq1_trial_run.py) takes the same steps: its
    ``check`` notes what a step raised and goes on with None, its ``relabel`` replaces
    the readings as soon as the tables are read, and ``open_visits`` lets planned visits
    still to come through."""
    config = json.loads(Path(config_path).read_text(encoding="utf-8"))
    by_table = {str(p): read_tables([p], allow_empty=True) for p in tables}
    if relabel is not None:
        by_table = relabel(by_table)
    rows = [r for p in tables for r in by_table[str(p)]]
    if not rows:
        raise ValueError("No cuff rows in the feature tables")
    sources = sorted({r.get("source_type") or "UNKNOWN" for r in rows})
    # A SYNTHETIC table next to real ones would pass the adjudication table and
    # the window check unseen (review 2026-11-27): one kind per run.
    if "SYNTHETIC" in sources and len(sources) > 1:
        raise ValueError(f"Real and SYNTHETIC tables cannot be analysed together: {sources}")
    real, committed, feature_provenance = sources != ["SYNTHETIC"], None, {}
    if real:
        committed = check("locked config, SAP and code",
                          lambda: check_committed(config, config_path))
    for path in tables:
        feature_provenance.update(check(
            "provenance of a feature table",
            partial(check_feature_provenance, [path], by_table)) or {})
    if real:
        check("session indexes given", lambda: _given(
            session_indexes, "the session index of every session (--session-indexes; "
            "session app spec 10.1, point 12)"))
        check("session adjudication given", lambda: _given(
            adjudication, "the session adjudication table (--adjudication; SAP section 2)"))
        check("planned-visit log given", lambda: _given(
            planned_visits, "the planned-visit log (--planned-visits; SAP section 13, "
            "docs/data_convention.md section 4.7)"))
    indexed = people = planned = adjudicated = None
    indexes, table = [], ()
    if session_indexes:
        # On the raw session_id, before the adjudication: a missing or repeated
        # table of one session stops the run, and so does an index older than the
        # last correction of its cuff log.
        read = check_visit_folder if real else read_index
        found = [check("session index of a visit", partial(read, p)) for p in session_indexes]
        indexes = [i for i in found if i is not None]
        n = check("feature tables against the session indexes",
                  lambda: check_session_indexes(rows, indexes, table_runs(tables, by_table)
                                                if real else None))
        indexed = {"n": n, "sha256": {str(p): sha256_file(p) for p in session_indexes},
                   "corrections": correction_counts(indexes)}
        people = check("participant fields", lambda: participants(indexes))
    if adjudication is not None:
        # The table is reviewed and frozen before results are released (SAP section
        # 2): its SHA-256 sits in a committed lock file and must match the file read.
        lock_path, digest = adjudication_lock or ADJUDICATION_LOCK, sha256_file(adjudication)
        lock = check("lock of the session adjudication",
                     lambda: read_lock(lock_path, real, adjudication, digest))
        done = check("session adjudication", lambda: apply_adjudication(
            rows, read_adjudication(adjudication), config["site_utc_offset"]))
        if done is not None:
            table, (rows, adjudicated) = read_adjudication(adjudication), done
            adjudicated.update(sha256=digest, lock=str(lock_path),
                               locked_date=(lock or {}).get("locked_date"))
    # From here on every visit has the session the adjudication gives it.
    held = {(r["subject_id"], r["session_id"]) for r in rows}
    visits = dict.fromkeys(held)
    if indexes:
        visits = check("one visit per person and session",
                       lambda: measured_visits(indexes, table))
    if indexes and visits is not None:
        check("LED codes of both sessions", lambda: check_led_codes(rows, visits))
    if planned_visits is not None:
        planned = check("planned-visit log",
                        lambda: read_planned_visits(planned_visits, open_visits))
    if planned is not None and visits is not None:
        planned = check("planned visits against the measured ones",
                        lambda: check_planned_visits(planned, visits, rows))
    return {"config": config, "rows": rows, "people": people, "planned": planned,
            "sources": sources, "synthetic": not real, "committed": committed,
            "feature_provenance": feature_provenance, "session_indexes": indexed,
            "session_adjudication": adjudicated}


def run(tables, config_path, output, adjudication=None, adjudication_lock=None,
        session_indexes=None, planned_visits=None):
    output = Path(output)
    if output.exists():
        raise ValueError(f"Output {output} exists; choose a new directory")
    got = load_inputs(tables, config_path, adjudication, adjudication_lock, session_indexes,
                      planned_visits)
    return analyze_and_write(got, output, {
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "tables_sha256": {str(p): sha256_file(p) for p in tables},
        "config_sha256": text_file_sha256(config_path),
        "code_sha256": {p: text_file_sha256(REPO / p) for p in LOCKED},
        "git_commit": _git("rev-parse", "HEAD"),
        "approval_committed": got["committed"],
        "planned_visits_sha256": planned_visits and sha256_file(planned_visits),
        "feature_provenance": got["feature_provenance"],
        "git_dirty": bool(_git("status", "--porcelain")),
        "python": platform.python_version()}, got["synthetic"])


def analyze_and_write(got, output, provenance, synthetic):
    """The analysis of what ``load_inputs`` gave, and the files of the run in the new
    directory ``output``. The label-blind trial run takes this step too."""
    config = got["config"]
    report = analyze(got["rows"], config, got["people"], got["planned"])
    predictions = report.pop("cuff_predictions")
    report["session_adjudication"] = got["session_adjudication"]
    report["session_indexes"] = got["session_indexes"]
    report["source_types"] = got["sources"]
    report["provenance"] = provenance
    output.mkdir(parents=True)
    write_predictions(predictions, output / "cuff_predictions.csv")
    report["provenance"]["cuff_predictions_sha256"] = sha256_file(
        output / "cuff_predictions.csv")
    with open(output / "report.json", "x", encoding="utf-8") as handle:
        # An undefined CI (NaN) is written as null: strict JSON (2026-12-10).
        json.dump(strict_json(report), handle, indent=2, sort_keys=True,
                  allow_nan=False)
        handle.write("\n")
    with open(output / "summary.md", "x", encoding="utf-8") as handle:
        handle.write(summary_md(report))
    # Last, so that a drawing problem cannot lose the numbers of the single run.
    comparison = config["comparison"]
    write_figures(report, predictions, (comparison["base"], comparison["full"]), output,
                  synthetic=synthetic)
    return report


def arguments(description):
    """The command line of this script and of the trial run."""
    parser = argparse.ArgumentParser(description=description,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--features", required=True, nargs="+", type=Path)
    parser.add_argument("--config", type=Path,
                        default=REPO / "configs/analysis/rq1_analysis_v2.json")
    parser.add_argument("--output", required=True, type=Path, help="New directory")
    parser.add_argument("--adjudication", type=Path,
                        help="Session adjudication CSV (required for real data)")
    parser.add_argument("--adjudication-lock", type=Path, default=ADJUDICATION_LOCK,
                        help="Committed lock file with the SHA-256 of the adjudication CSV")
    parser.add_argument("--session-indexes", nargs="+", type=Path,
                        help="The newest session_index*.json of every visit folder "
                             "(required for real data)")
    parser.add_argument("--planned-visits", type=Path,
                        help="The planned-visit log, docs/data_convention.md section 4.7 "
                             "(required for real data)")
    return parser


def main():
    args = arguments(__doc__).parse_args()
    report = run(args.features, args.config, args.output, args.adjudication,
                 args.adjudication_lock, args.session_indexes, args.planned_visits)
    print(json.dumps({t: report["main"]["targets"][t]["main_conclusion"]
                      for t in TARGETS}, indent=2))


if __name__ == "__main__":
    main()
