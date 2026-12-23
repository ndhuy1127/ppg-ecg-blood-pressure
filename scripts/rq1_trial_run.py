"""Label-blind trial run of the RQ1 analysis: would the real run work on the data so
far?

For the trial runs during the data collection (SAP v1 section 12). The cuff readings
are replaced by made-up numbers as soon as the feature tables are read, so nothing after
that sees a blood pressure. The script then takes the steps of
scripts/run_rq1_analysis.py: it notes each check that would stop the real run and goes
on, and it runs the whole analysis on the made-up numbers, tables and figures included,
in a temporary folder that is deleted. Planned visits still to come are accepted.

Output, to a NEW directory outside Git (it holds subject codes): ``trial_report.json``
and ``trial_summary.md`` with the checks, the people, visits and cuffs, how often the
PPG features and PAT could be computed, the R waves without a PPG foot, the time axis,
the lost packets and the flags. No error of a model is written: it would come from
made-up numbers. This run is not the outer loop that SAP section 1 allows once.
"""

import csv
import json
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from scripts import run_rq1_analysis as real_run  # noqa: E402
from software._provenance import strict_json, text_file_sha256  # noqa: E402
from software.evaluation.rq1_analysis import (  # noqa: E402
    LABELS,
    _finite,
    data_report,
    prepare,
)

VERSION = "rq1-trial-run-v1"
SEED = 20261223
# Made-up SBP and DBP (mmHg); they only have to be plausible and to differ.
LEVEL = np.array([115.0, 72.0])
STEP = {"M1": -3.0, "M2": 6.0}
# What an R wave can come to: a PPG foot, or one of the reasons for having none. An R
# too close to the end of the window ("edge") is not judged and not counted.
FOOT_COLUMNS = {
    "ok": "With a foot",
    "no_rise": "No rise",
    "ambiguous": "Ambiguous",
    "out_of_range": "Out of range",
}
NOTE = (
    "The cuff readings were replaced by made-up numbers when the tables were read; of "
    "a reading only whether there is one was kept. Statuses, safety stops and the "
    "reasons for missed visits are as the logs have them."
)


class Checks:
    """The ``check`` of ``load_inputs`` that notes what failed and goes on."""

    def __init__(self):
        self.results = []

    def __call__(self, name, step):
        value, problem = None, None
        try:
            value = step()
        except Exception as error:  # whatever would stop the real run
            problem = f"{type(error).__name__}: {error}"
        self.results.append(
            {"check": name, "passed": problem is None, "problem": problem}
        )
        return value


def made_up_readings(by_table):
    """The rows of every table with another SBP and DBP: a level per person, a step per
    phase and noise, from a fixed seed. A cell that is not a number becomes empty, which
    the analysis treats alike; a missing column stays missing."""
    rng, levels, out = np.random.default_rng(SEED), {}, {}
    for table, rows in by_table.items():
        out[table] = []
        for row in rows:
            level = levels.setdefault(row["subject_id"], LEVEL + rng.normal(0, 8, 2))
            values = level + STEP.get(row["phase"], 0.0) + rng.normal(0, 3, 2)
            made_up = {
                column: f"{value:.1f}" if _finite(row[column]) else ""
                for column, value in zip(LABELS.values(), values)
                if column in row
            }
            out[table].append({**row, **made_up})
    return out


def describe(got):
    """People, slots, cuffs, flags and planned visits as the real report gives them, and
    how many cuffs with a reading have the features of the main comparison."""
    config, prep = got["config"], prepare(got["rows"], got["config"])
    features = config["models"][config["comparison"]["base"]]["features"]
    computed = {}
    for c in prep["cuffs"]:
        if c["valid"] and c["subject"] not in prep["pilots"]:
            entry = computed.setdefault(
                f"S{c['session']:03d}|{c['phase']}",
                {"cuffs": 0, "ppg": 0, "pat": 0, "both": 0},
            )
            ppg = all(c["raw"][name] is not None for name in features)
            pat = bool(c["pat_ok"])
            entry["cuffs"] += 1
            entry["ppg"] += ppg
            entry["pat"] += pat
            entry["both"] += ppg and pat
    visits = {}
    for (_, session), row in sorted((got["planned"] or {}).items()):
        if not row["pilot"]:
            visits.setdefault(session, Counter())[row["outcome"] or "open"] += 1
    return {
        **data_report(prep, got["planned"]),
        "computed": dict(sorted(computed.items())),
        "planned_visits": visits,
    }


def signal_health(tables):
    """What the ingest wrote beside the feature tables: lost packets, sampling rate and
    anchor residual per channel, R waves with and without a foot per PPG colour, the
    motion status of the windows, and the recordings with a flag, without a gyro bias or
    off the setup the latencies L were measured on. An interrupted recording has none of
    this and is only counted."""
    channels, colours, motion = {}, {}, Counter()
    recordings, flags, no_bias, setup = 0, Counter(), Counter(), Counter()
    for table in tables:
        folder = Path(table).parent
        if not (folder / "session_summary.json").is_file():
            continue
        recordings += 1
        summary = json.loads((folder / "session_summary.json").read_text("utf-8"))
        name = "/".join(
            str(summary[k])
            for k in ("subject_id", "session_id", "recording", "device_session_id")
        )
        residual = {}
        with open(folder / "timebase.csv", newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                if _finite(row["residual_block_max_us"]):
                    residual[row["channel"]] = max(
                        residual.get(row["channel"], 0.0),
                        float(row["residual_block_max_us"]),
                    )
        for key, c in summary["channels"].items():
            entry = channels.setdefault(
                key,
                {"name": c["name"], "received": 0, "missing": 0, "worst": {}},
            )
            entry["received"] += c["packets_received"]
            entry["missing"] += c["packets_missing"]
            for what, value in (
                ("loss", c["packet_loss_fraction"]),
                ("rate_ppm", c["fs_deviation_ppm"]),
                ("anchor_us", residual.get(key)),
            ):
                worst = entry["worst"].get(what)
                if value is not None and (worst is None or abs(value) > abs(worst[0])):
                    entry["worst"][what] = [value, name]
        # Without the chain number, a flag of several chains counts once.
        flags.update(
            {
                ":".join(p for p in flag.split(":") if not p.startswith("chain"))
                for flag in summary["flags"]
            }
        )
        no_bias.update(summary["gyro_bias"]["reasons"])
        setup.update(summary.get("latency_setup_problems", []))
        for window in json.loads((folder / "cuff_features.json").read_text("utf-8")):
            motion[window["motion"]["status"]] += 1
            for colour, result in window["by_color"].items():
                counts = colours.setdefault(colour, Counter())
                counts["windows"] += 1
                if result["pat_validity"] is None:
                    counts["windows_without_pat_search"] += 1
                else:
                    counts.update(result["pat_validity"]["foot_status"])
    return {
        "recordings": recordings,
        "tables_without_signals": len(tables) - recordings,
        "channels": channels,
        "colours": colours,
        "motion": motion,
        "recording_flags": flags,
        "no_gyro_bias": no_bias,
        "latency_setup_problems": setup,
    }


def rehearse(got):
    """The whole analysis on the made-up readings, with its files in a temporary folder.
    Returns what does not depend on a reading: the folds, and in how many of them a
    model could not be fitted."""
    with tempfile.TemporaryDirectory() as folder:
        report = real_run.analyze_and_write(got, Path(folder) / "out", {}, True)
    failures = report["main"]["model_fit_failures"]
    return {
        "folds": report["main"]["n_folds"],
        "models_not_fitted": {name: len(folds) for name, folds in failures.items()},
    }


def _share(part, whole):
    return f"{100 * part / whole:.1f} %" if whole else "-"


def _table(header, rows):
    lines = [f"| {' | '.join(header)} |", f"|{' --- |' * len(header)}"]
    lines += [f"| {' | '.join(str(v) for v in row)} |" for row in rows]
    return [*lines, ""]


def _people_md(counts):
    people = counts["subjects"]
    lines = ["## People", ""]
    lines += [f"{people['eligible']} eligible of {people['total']}. Left out:", ""]
    reasons = Counter(people["excluded"].values())
    lines += [f"- {reason}: {n}" for reason, n in sorted(reasons.items())] or ["- none"]
    lines += ["", "## Cuffs with a reading, pilots left out", ""]
    lines += _table(
        ("Cuffs", "With a reading", "PPG features", "PAT", "Both"),
        [
            (
                key.replace("|", " "),
                c["cuffs"],
                *(_share(c[k], c["cuffs"]) for k in ("ppg", "pat", "both")),
            )
            for key, c in counts["computed"].items()
        ],
    )
    if counts["planned_visits"]:
        lines += ["## Planned visits, pilots left out", ""]
        lines += _table(
            ("Session", "Done", "Missed", "Open"),
            [
                (key, *(visits.get(k, 0) for k in ("done", "missed", "open")))
                for key, visits in counts["planned_visits"].items()
            ],
        )
    flags = Counter()
    for entry in counts["counts"]["flags"]["by_phase"].values():
        flags.update(entry["flags"])
    lines += ["## Flags of those cuffs", ""]
    return lines + _table(("Flag", "Cuffs"), sorted(flags.items()))


def _signals_md(signals):
    def worst(channel, what, text):
        value, name = channel["worst"].get(what, (None, None))
        return "-" if value is None else f"{text(value)} ({name})"

    lines = ["## Signals", ""]
    lines += [
        f"{signals['recordings']} recordings, pilots included; "
        f"{signals['tables_without_signals']} tables without signals (interrupted "
        "recordings).",
        "",
    ]
    lines += _table(
        ("Channel", "Packets lost", "Largest loss", "Rate furthest from nominal",
         "Largest anchor residual, 10 s medians"),
        [
            (
                f"{key} {c['name']}",
                f"{c['missing']} of {c['received'] + c['missing']}",
                worst(c, "loss", lambda v: f"{100 * v:.2f} %"),
                worst(c, "rate_ppm", lambda v: f"{v:+.0f} ppm"),
                worst(c, "anchor_us", lambda v: f"{v:.0f} us"),
            )
            for key, c in sorted(signals["channels"].items())
        ],
    )  # fmt: skip
    judged = {
        colour: sum(c.get(k, 0) for k in FOOT_COLUMNS)
        for colour, c in signals["colours"].items()
    }
    lines += _table(
        ("PPG colour", "Windows", "Without a PAT search", "R waves",
         *FOOT_COLUMNS.values()),
        [
            (
                colour,
                c["windows"],
                c.get("windows_without_pat_search", 0),
                judged[colour],
                *(_share(c.get(k, 0), judged[colour]) for k in FOOT_COLUMNS),
            )
            for colour, c in signals["colours"].items()
        ],
    )  # fmt: skip
    for title, key in (
        ("Motion status of the windows", "motion"),
        ("Recordings with a flag", "recording_flags"),
        ("Recordings without a gyro bias", "no_gyro_bias"),
        ("Recordings off the setup of L", "latency_setup_problems"),
    ):
        found = ", ".join(f"{k} {n}" for k, n in sorted(signals[key].items()))
        lines += [f"- {title}: {found or 'none'}"]
    return lines


def summary_md(report):
    """The tables a person reads after a trial run."""
    results = {}
    for c in report["checks"]:
        results.setdefault(c["check"], []).append(c["problem"])
    problems = [(name, p) for name, found in results.items() for p in found if p]
    lines = [f"# Trial run of the RQ1 analysis ({report['version']})", "", NOTE, ""]
    lines += [
        f"{len(problems)} of {len(report['checks'])} checks would stop the real run"
        f"{':' if problems else '.'}",
        "",
    ]
    lines += [f"- {name}: {' '.join(p.split())}" for name, p in problems]
    lines += [""] if problems else []
    lines += _table(
        ("Check, in order", "Times", "Failed"),
        [
            (name, len(found), sum(p is not None for p in found))
            for name, found in results.items()
        ],
    )
    lines += ["A check that needs the result of a failed one is not in the table.", ""]
    if report["analysis"]:
        lost = ", ".join(
            f"{k} {n}" for k, n in report["analysis"]["models_not_fitted"].items()
        )
        lines += [
            "The whole analysis ran on made-up readings: "
            f"{report['analysis']['folds']} folds; models without a fit in some folds: "
            f"{lost or 'none'}.",
            "",
        ]
    if report["counts"]:
        lines += _people_md(report["counts"])
    return "\n".join([*lines, *_signals_md(report["signals"])]) + "\n"


def run(
    tables,
    config_path,
    output,
    adjudication=None,
    adjudication_lock=None,
    session_indexes=None,
    planned_visits=None,
):
    """One trial run; returns the report it writes."""
    output, checks = Path(output), Checks()
    if output.exists():
        raise ValueError(f"Output {output} exists; choose a new directory")
    got = real_run.load_inputs(
        tables,
        config_path,
        adjudication,
        adjudication_lock,
        session_indexes,
        planned_visits,
        check=checks,
        relabel=made_up_readings,
        open_visits=True,
    )
    counts = checks("labels, slots and people", lambda: describe(got))
    analysis = checks("whole analysis, tables and figures", lambda: rehearse(got))
    report = strict_json(
        {
            "version": VERSION,
            "created_utc": datetime.now(timezone.utc).isoformat(),
            "git_commit": real_run._git("rev-parse", "HEAD"),
            "git_dirty": bool(real_run._git("status", "--porcelain")),
            "config_sha256": text_file_sha256(config_path),
            "note": NOTE,
            "checks": checks.results,
            "counts": counts,
            "signals": signal_health(tables),
            "analysis": analysis,
        }
    )
    output.mkdir(parents=True)
    for name, text in (
        (
            "trial_report.json",
            json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n",
        ),
        ("trial_summary.md", summary_md(report)),
    ):
        with open(output / name, "x", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
    return report


def main(argv=None):
    args = real_run.arguments(__doc__).parse_args(argv)
    report = run(
        args.features,
        args.config,
        args.output,
        args.adjudication,
        args.adjudication_lock,
        args.session_indexes,
        args.planned_visits,
    )
    failed = [c["check"] for c in report["checks"] if not c["passed"]]
    print(
        json.dumps(
            {
                "summary": str(args.output / "trial_summary.md"),
                "checks_that_would_stop_the_real_run": failed,
            },
            indent=2,
        )
    )
    return report


if __name__ == "__main__":
    main()
