"""Tables and figures of paper 1 from its saved report (SAP paper 1 section 11).

Everything comes from the content of ``report.json``, which holds totals, estimates and
bin counts and no id. The same file therefore always gives the same tables and figures,
and drawing them again opens no label. The two protocols always stand side by side. A
report on SYNTHETIC input says so in every table heading and on every figure.
"""

from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

from matplotlib.figure import Figure
from matplotlib.patches import FancyBboxPatch
import numpy as np

from software.evaluation.paper1_analysis import ENDPOINTS, OUTCOMES
from software.evaluation.rq1_figures import (
    AXIS,
    BAND,
    FORMATS,
    GRID,
    INK,
    MUTED,
    ONE_SERIES,
)

MINUS, NONE = "\N{MINUS SIGN}", "\N{EN DASH}"
SYNTHETIC_NOTE = "SYNTHETIC input: this only checks the code."
MAX_BINS = 40
PAIR = ("theta", "theta_zero")  # what the decision is about
PROTOCOL_WORDS = {"oscillometric": "Oscillometric", "auscultatory": "Auscultatory"}
STEP_WORDS = {
    "no_such_measurement": "no such measurement",
    "no_waveform": "no waveform file",
    "no_date_time": "no date and time",
    "not_after_supine": "not after supine rest",
    "not_after_baseline": "not after the baseline",
    "invalid_cuff": "invalid cuff reading",
    "unreadable_file": "waveform not readable",
    "bad_timebase": "irregular time stamps",
    "short_file": "recording too short",
    "posture_changed": "posture changed",
    "bad_ppg_signal": "PPG samples missing",
    "bad_ppg_polarity": "PPG orientation unclear",
    "no_ppg_features": "PPG features missing",
    "no_pat": "no PAT",
    "ecg_orientation_differs": "ECG orientation changed",
    "kept": "usable",
}
READING_WORDS = {
    "benefit_at_delta": "error falls by at least δ",
    "benefit_delta_uncertain": "error falls, δ not certain",
    "benefit_within_delta": "error falls, by no more than δ",
    "equivalent": "equivalent within ±δ",
    "harm_within_delta": "error rises, by no more than δ",
    "harm": "error rises",
    "inconclusive": "inconclusive",
}
MODEL_WORDS = {
    "static": "Static",
    "ppg": "PPG",
    "ppg_pat": "PPG + ΔPAT",
    "pat_only": "ΔPAT alone",
    "zero_change": "Zero change",
}
COMPARISON_WORDS = {
    "theta": "θ: PPG + ΔPAT minus PPG",
    "theta_zero": "θ⁰: PPG + ΔPAT minus zero change",
    "theta_static": "θˢ: PPG + ΔPAT minus static",
    "ppg_vs_static": "PPG minus static",
    "pat_only_vs_zero": "ΔPAT alone minus zero change",
    "ppg_pat_vs_pat_only": "PPG + ΔPAT minus ΔPAT alone",
    "same_day": "θ on the same day, everybody scored there",
    "same_day_of_both": "θ on the same day, people with both days",
    "other_day_of_both": "θ on the other day, people with both days",
    "same_day_minus_other_day": "θ same day minus θ other day, people with both days",
    "theta_eight_features": "8 PPG features + ΔPAT minus 8 PPG features",
    "theta_four_features": "4 PPG features + ΔPAT minus 4 PPG features",
    "mae_with_delta_pat": "MAE of PPG, rows with ΔPAT",
    "mae_without_delta_pat": "MAE of PPG, rows without ΔPAT",
}
SIGNAL_WORDS = {
    "recordings": "Recordings",
    "unreadable_file": "File not readable",
    "bad_timebase": "Irregular time stamps",
    "short_file": "Recording too short",
    "posture_changed": "Posture changed",
    "bad_ppg_signal": "PPG samples missing",
    "bad_ppg_polarity": "PPG orientation unclear",
    "accelerometer_missing": "Used without accelerometer",
    "ecg_no_signal": "ECG samples missing",
    "ecg_too_few_beats": "Too few heartbeats in the ECG",
    "ecg_orientation_unclear": "ECG orientation unclear",
    "ecg_orientation_downward": "ECG timed on a downward wave",
    "ecg_orientation_by_wave_order": "ECG timed on the first of two waves about as tall",
    "ppg_four_features": "Four PPG features",
    "pat_usable": "Usable PAT",
    "pat_below_n_min": "No PAT: below the fewest beats",
    "pat_below_two_blocks": "No PAT: too few beats to check for a jump",
    "pat_jump": "No PAT: PAT jumps within the window",
    "beats": "Heartbeats searched for a foot",
    "beats_changed_by_other_bounds": "Heartbeats judged otherwise with PAT of 100 to "
    "450 ms",
    "recordings_changed_by_other_bounds": "Recordings with such a heartbeat",
}
FEATURE_WORDS = {
    "delta_pat_ms": "PAT (ms)",
    "delta_rise_time_ms": "Rise time (ms)",
    "delta_width_50_ms": "Width at half height (ms)",
    "log_amplitude_ratio": "Log amplitude",
    "delta_ppg_hr_bpm": "Heart rate (beats/min)",
}


# ---------------------------------------------------------------------------
# Words and numbers
# ---------------------------------------------------------------------------


def number(value: float | None, digits: int = 2) -> str:
    return NONE if value is None else f"{value:.{digits}f}".replace("-", MINUS)


def interval_text(result: Mapping, digits: int = 2) -> str:
    """``mean [low; high]``, or the status in words when there is no interval."""
    if result["mean"] is None:
        return "no people"
    mean = number(result["mean"], digits)
    if result["low"] is None:
        return f"{mean} (degenerate sample, no interval)"
    return f"{mean} [{number(result['low'], digits)}; {number(result['high'], digits)}]"


def _mean_sd(summary: Mapping, digits: int = 1) -> str:
    return f"{number(summary['mean'], digits)} ({number(summary['sd'], digits)})"


def _quartiles(summary: Mapping, digits: int = 2) -> str:
    return (
        f"{number(summary['median'], digits)} "
        f"[{number(summary['q1'], digits)}; {number(summary['q3'], digits)}]"
    )


def _p(value: float) -> str:
    return "< 0.0001" if value < 0.0001 else f"{value:.4f}"


def _percent(share: float) -> str:
    return f"{100 * share:g} %"


def _capital(text: str) -> str:
    return text[0].upper() + text[1:]


def _table(header: Sequence[str], rows: Iterable[Sequence]) -> str:
    lines = [header, ["---"] * len(header), *rows]
    return "\n".join("| " + " | ".join(map(str, line)) + " |" for line in lines)


# ---------------------------------------------------------------------------
# Tables
# ---------------------------------------------------------------------------


def tables(report: Mapping) -> str:
    """Every table in Markdown."""
    results = report["protocols"]
    note = f" ({SYNTHETIC_NOTE})" if report["synthetic"] else ""
    parts = [
        ("People", _people_table(results)),
        ("Main results", _main_table(results, report["delta_mmhg"])),
        ("Decision", _decision_table(results)),
        ("Model fitting", _fitting_table(results)),
        ("People and rows lost", _loss_table(results)),
        ("Signal checks", _signal_table(results)),
        ("Secondary endpoints: estimates", _endpoint_table(results)),
        ("Secondary endpoints: people and rows", _endpoint_people_table(results)),
        ("Endpoint 7: XGBoost against ridge", _xgboost_table(results)),
        ("Endpoint 8: other kinds of interval", _interval_table(results)),
        ("Endpoint 9: rows without ΔPAT", _coverage_table(results)),
        ("Endpoint 10: correlation and error limits", _description_table(results)),
        ("Endpoint 11 and cuff repeatability", _repeat_table(results)),
        ("Deviations from the SAP", _deviation_table(report["deviations"])),
        ("Provenance", _provenance_table(report["provenance"])),
    ]
    text = [f"# Paper 1, {report['dataset']}: tables{note}"]
    for i, (title, body) in enumerate(parts, start=1):
        text.append(f"## Table {i}. {title}{note}\n\n{body}")
    return "\n\n".join(text) + "\n"


def _names(results: Mapping) -> list[str]:
    return [PROTOCOL_WORDS[protocol] for protocol in results]


def _people_table(results: Mapping) -> str:
    groups = [
        (f"{PROTOCOL_WORDS[protocol]}, {words}", result["people"][group])
        for protocol, result in results.items()
        for group, words in (("scored", "scored"), ("not_scored", "not scored"))
    ]

    def row(label, cell):
        return [label, *(cell(group) for _, group in groups)]

    def optional(name, cell):
        return lambda group: cell(group[name]) if name in group else NONE

    counts = [
        ("gender", {"F": "Women", "M": "Men"}),
        (
            "hypertension",
            {
                "norm": "Hypertension: none or unknown",
                "managed": "Hypertension: managed",
                "unmanaged": "Hypertension: not managed",
            },
        ),
        ("cvd_meds", {"yes": "Cardiovascular drugs"}),
    ]
    rows = [
        row("People", lambda g: g["n"]),
        row("Age (years), mean (SD)", lambda g: _mean_sd(g["age_years"])),
        row("BMI (kg/m²), mean (SD)", lambda g: _mean_sd(g["bmi"])),
    ]
    for name, words in counts:
        for key, label in (words | {"missing": f"{name}: not known"}).items():
            label = {
                "gender: not known": "Gender not known",
                "hypertension: not known": "Hypertension: no answer",
                "cvd_meds: not known": "Cardiovascular drugs: no answer",
            }.get(label, label)
            rows.append(row(label, lambda g, n=name, k=key: g[n][k]))
    rows += [
        row(label, optional(name, cell))
        for name, label, cell in (
            ("baseline_sbp", "SBP at the baseline (mmHg), mean (SD)", _mean_sd),
            ("delta_sbp", "ΔSBP (mmHg), mean (SD)", _mean_sd),
            ("baseline_dbp", "DBP at the baseline (mmHg), mean (SD)", _mean_sd),
            ("delta_dbp", "ΔDBP (mmHg), mean (SD)", _mean_sd),
            ("baseline_pat_ms", "PAT at the baseline (ms), mean (SD)", _mean_sd),
            ("delta_pat_ms", "ΔPAT (ms), mean (SD)", _mean_sd),
            ("days_between", "Days from the baseline, median [quartiles]", _quartiles),
        )
    ]
    return _table(["", *(name for name, _ in groups)], rows)


def _role(result: Mapping) -> str:
    return "confirmatory" if result["main"]["decision"] else "descriptive"


def _main_table(results: Mapping, delta: Mapping[str, float]) -> str:
    columns = [
        (outcome, protocol, result["main"])
        for outcome in OUTCOMES
        for protocol, result in results.items()
    ]
    header = [
        "",
        *(
            f"{outcome.upper()}, {protocol} ({_role(results[protocol])})"
            for outcome, protocol, _ in columns
        ),
    ]

    def row(label, cell):
        return [label, *(cell(main, outcome) for outcome, _, main in columns)]

    def claim(main, outcome):
        if main["decision"] is None:
            return "not tested"
        return "yes" if main["decision"]["claimed"][outcome] else "no"

    rows = [
        row("People (rows)", lambda m, o: f"{m['people']} ({m['rows']})"),
        row("People not estimable", lambda m, o: m["people_not_estimable"]),
        *(
            row(f"MAE, {words} (mmHg)", lambda m, o, k=k: interval_text(m["mae"][k][o]))
            for k, words in MODEL_WORDS.items()
        ),
        row(
            "Level of the intervals below",
            lambda m, o: _percent(m["estimates"][o]["theta"]["level"]),
        ),
        *(
            row(
                COMPARISON_WORDS[name],
                lambda m, o, name=name: interval_text(m["estimates"][o][name]),
            )
            for name in ("theta", "theta_zero", "theta_static", "ppg_vs_static")
        ),
        row(
            "Reading of θ by δ",
            lambda m, o: READING_WORDS[m["estimates"][o]["theta"]["reading"]],
        ),
        row("ΔPAT helps (θ and θ⁰, after Holm)", claim),
        row(
            "Beats the static baseline",
            lambda m, o: "yes" if m["beats_static"][o] else "not shown",
        ),
        row(
            "People with a smaller error with ΔPAT",
            lambda m, o: NONE
            if (share := m["share_of_people_with_smaller_error"][o]) is None
            else f"{100 * share:.0f} %",
        ),
    ]
    reasons = [
        f"{PROTOCOL_WORDS[protocol]}: described only"
        + (
            ", as registered."
            if result["described_only"] == "descriptive_protocol"
            else f" ({result['described_only'].replace('_', ' ')})."
        )
        for protocol, result in results.items()
        if result["described_only"]
    ]
    notes = [
        "MAE and differences are means over people in mmHg; MAE has a 95 % interval.",
        f"δ = {delta['sbp']:g} mmHg (SBP) and {delta['dbp']:g} mmHg (DBP); it "
        "describes θ and is no test threshold.",
        *reasons,
    ]
    return _table(header, rows) + "\n\n" + " ".join(notes)


def _decision_table(results: Mapping) -> str:
    rows, notes = [], []
    for protocol, result in results.items():
        decision = result["main"]["decision"]
        if decision is None:
            continue
        notes.append(f"One-sided level {decision['alpha_one_sided']:g}.")
        disagree = decision["limits_disagree_with_p"]
        if disagree:
            notes.append(
                "The interval and p disagree near the threshold, p decides: "
                + ", ".join(disagree)
                + "."
            )
        for outcome in OUTCOMES:
            tests = decision["tests"][outcome]
            rows += [
                [
                    PROTOCOL_WORDS[protocol],
                    outcome.upper(),
                    COMPARISON_WORDS[name],
                    number(test["t"]),
                    _p(test["p_t"]),
                    _p(test["p_bt"]),
                    _p(test["p"]),
                    _p(decision["p_intersection_union"][outcome]),
                    _to_pass(decision["level_to_pass"][outcome]),
                    "yes" if decision["claimed"][outcome] else "no",
                ]
                for name, test in tests.items()
            ]
    if not rows:
        return "Nothing is tested: every protocol is described only."
    header = ["Protocol", "", "Comparison", "t", "p (Student)", "p (bootstrap-t)"]
    header += ["p", "p, both comparisons", "Level to pass", "Claimed after Holm"]
    return _table(header, rows) + "\n\n" + " ".join(notes)


def _to_pass(level: float | None) -> str:
    return "not reached" if level is None else f"{level:g}"


def _fitting_table(results: Mapping) -> str:
    """What section 6 asks to report of the cross-validation of the main analysis."""

    def row(label, cell):
        return [label, *(cell(result["main"]) for result in results.values())]

    fitted = [m for m in MODEL_WORDS if m != "zero_change"]
    rows = [
        row(
            f"α in outer folds 0 to 4, {MODEL_WORDS[model]}, {outcome.upper()}",
            lambda m, k=model, o=outcome: "; ".join(
                NONE if alpha is None else f"{alpha:.3g}"
                for alpha in m["alpha_by_outer_fold"][k][o]
            ),
        )
        for model in fitted
        for outcome in OUTCOMES
    ]
    rows += [
        row(
            "Outer folds without a prediction (reason)",
            lambda m: ", ".join(f"{k} ({why})" for k, why in m["folds_not_estimable"])
            or "none",
        ),
        row(
            "Inner folds that did not count",
            lambda m: "; ".join(
                f"outer {k}: {', '.join(map(str, folds))}"
                for k, folds in m["inner_folds_not_usable"].items()
            )
            or "none",
        ),
        row(
            "Input columns with SD 0, over all training sets",
            lambda m: sum(m["constant_columns"].values()),
        ),
    ]
    return _table(["", *_names(results)], rows)


def _loss_table(results: Mapping) -> str:
    flows = [result["flow"] for result in results.values()]

    def cells(block, step):
        return [
            f"{found['rows']} ({found['people']})"
            if (found := f[block].get(step))
            else 0
            for f in flows
        ]

    def lines(block):
        steps = [s for s in STEP_WORDS if any(s in f[block] for f in flows)]
        return [[_capital(STEP_WORDS[s]), *cells(block, s)] for s in steps]

    def total(label, cell):
        return [label, *(cell(f) for f in flows)]

    people = [
        total(label, lambda f, k=key: f["people"][k])
        for key, label in (
            ("published", "Published ids"),
            ("development_group", "Development group, left out"),
            ("outside_development_group", "People outside it"),
            ("with_baseline", "With a usable baseline"),
            ("scored", "With a scored row (main scored set)"),
        )
    ]
    people += [
        total("Baseline is not the first choice", lambda f: f["baseline_replaced"]),
        total(
            "Valid cuffs outside the range of SAP section 3.1",
            lambda f: f"{f['cuffs']['outside_range']} of {f['cuffs']['valid']}",
        ),
    ]
    names = _names(results)
    parts = [
        _table(["People", *names], people),
        _table(
            ["Baseline candidates tried: rows (people)", *names], lines("baseline_rows")
        ),
        _table(
            ["Return visit: rows (people)", *names],
            [
                total(
                    "Person without a baseline",
                    lambda f: f["return_rows_without_baseline"],
                ),
                *lines("return_rows"),
            ],
        ),
        _table(
            ["All seated rows left out by the file structure: rows (people)", *names],
            lines("seated_rows_left_out") or [["None", *[0] * len(names)]],
        ),
        "A row counts at the first check it fails, in the order shown.",
    ]
    return "\n\n".join(parts)


def _signal_table(results: Mapping) -> str:
    columns = [
        (f"{PROTOCOL_WORDS[protocol]}, {words}", result["signals"][key])
        for protocol, result in results.items()
        for key, words in (("all_seated", "all seated"), ("main_scored_set", "scored"))
    ]
    rows = [
        [label, *(counts[key] for _, counts in columns)]
        for key, label in SIGNAL_WORDS.items()
    ]
    drift = [_quartiles(counts["drift_ms_per_min"]) for _, counts in columns]
    rows.append(["PAT drift (ms/min), median [quartiles]", *drift])
    return _table(["", *(name for name, _ in columns)], rows)


def _of_endpoint(results: Mapping, key: str) -> list[tuple[str, Mapping]]:
    return [
        (PROTOCOL_WORDS[protocol], result["secondary"][key])
        for protocol, result in results.items()
        if key in result["secondary"]
    ]


def _label(key: str) -> str:
    title = ENDPOINTS[key].title
    return f"{key[1:]}. {title}" if key[1:].isdigit() else f"SAP 3.1. {title}"


def _endpoint_table(results: Mapping) -> str:
    rows = []
    for key in ENDPOINTS:
        for name, found in _of_endpoint(results, key):
            if "estimates" not in found:
                continue
            for comparison in found["estimates"]["sbp"]:
                cells = [found["estimates"][o][comparison] for o in OUTCOMES]
                rows.append(
                    [
                        _label(key),
                        COMPARISON_WORDS[comparison],
                        name,
                        cells[0]["n"],
                        *(f"{interval_text(c)}{_other_level(c)}" for c in cells),
                    ]
                )
    header = ["Endpoint", "Mean over people (mmHg)", "Protocol", "People", "SBP", "DBP"]
    note = "Intervals of 95 % unless another level is given. Nothing here is a claim."
    return _table(header, rows) + "\n\n" + note


def _other_level(result: Mapping) -> str:
    return "" if result["level"] == 0.95 else f" ({_percent(result['level'])})"


def _endpoint_people_table(results: Mapping) -> str:
    columns = {
        "people": "People",
        "rows": "Rows",
        "main_people_left_out": "People of the main set left out",
        "main_rows_left_out": "Rows of the main set left out",
        "people_not_in_main": "People not in the main set",
        "baselines": "Baselines: another one, new, lost",
        "people_not_estimable": "People not estimable",
    }

    def cell(found, column):
        value = found.get(column, NONE)
        if column == "baselines" and value != NONE:
            return f"{value['changed']}, {value['only_here']}, {value['only_in_main']}"
        return value

    rows = [
        [_label(key), name, *(cell(found, column) for column in columns)]
        for key in ENDPOINTS
        for name, found in _of_endpoint(results, key)
        if "main_people_left_out" in found
    ]
    rows += [
        [_label("cuff_range"), name, *["not run: no such cuff"] * len(columns)]
        for name, found in _of_endpoint(results, "cuff_range")
        if not found["cuffs_outside_range"]
    ]
    note = (
        "Baselines beside those of the main analysis, over everybody who has one, "
        "scored or not."
    )
    header = ["Endpoint", "Protocol", *columns.values()]
    return _table(header, rows) + "\n\n" + note


def _xgboost_table(results: Mapping) -> str:
    rows, decisions = [], []
    for name, found in _of_endpoint(results, "e7"):
        for outcome in OUTCOMES:
            moved = found["against_ridge"][outcome]
            for comparison, change in moved.items():
                changed = found.get("decision_changed", {}).get(outcome)
                rows.append(
                    [
                        name,
                        outcome.upper(),
                        COMPARISON_WORDS[comparison],
                        interval_text(found["estimates"][outcome][comparison]),
                        {None: NONE, True: "yes", False: "no"}[change["sign_changed"]],
                        number(change["change"]),
                        number(change["width_change"]),
                        {None: "not tested", True: "yes", False: "no"}[changed],
                    ]
                )
    header = ["Protocol", "", "Comparison", "XGBoost (mmHg)", "Sign changed"]
    header += ["Moved by (mmHg)", "Interval wider by (mmHg)", "Decision changed"]
    parts = [
        _table(header, rows),
        "The result is called not robust only where the decision changed; the three "
        "columns before it say what moved. Intervals have the level of the main table.",
    ]
    for protocol, result in results.items():
        both = {
            "Ridge": result["main"]["decision"],
            "XGBoost": result["secondary"]["e7"].get("decision"),
        }
        decisions += [
            [
                PROTOCOL_WORDS[protocol],
                outcome.upper(),
                words,
                *(_p(decision["tests"][outcome][k]["p"]) for k in PAIR),
                _p(decision["p_intersection_union"][outcome]),
                _to_pass(decision["level_to_pass"][outcome]),
                "yes" if decision["claimed"][outcome] else "no",
            ]
            for outcome in OUTCOMES
            for words, decision in both.items()
            if decision is not None
        ]
    if decisions:
        header = ["Protocol", "", "Model", "p, θ", "p, θ⁰", "p, both comparisons"]
        parts += [
            _table([*header, "Level to pass", "Claimed after Holm"], decisions),
            "An outcome that Holm did not reach is not claimed, whatever its own p: "
            "the other outcome alone can change a decision.",
        ]
    return "\n\n".join(parts)


def _interval_table(results: Mapping) -> str:
    words = {
        "percentile": "Percentile",
        "bca": "BCa",
        "bootstrap_t": "Bootstrap-t alone",
        "student_t": "Student t alone",
    }
    rows = []
    for name, found in _of_endpoint(results, "e8"):
        for method, result in found["methods"].items():
            claimed = result.get("claimed_by_limits")
            steps = result.get("holm_steps")
            for outcome in OUTCOMES:
                estimates = result["estimates"][outcome]
                rows.append(
                    [
                        name,
                        outcome.upper(),
                        words[method],
                        interval_text(estimates["theta"]),
                        interval_text(estimates["theta_zero"]),
                        _percent(estimates["theta"]["level"]),
                        NONE if steps is None else _steps(steps[outcome]),
                        "not tested"
                        if claimed is None
                        else ("yes" if claimed[outcome] else "no"),
                    ]
                )
    header = ["Protocol", "", "Interval", "θ (mmHg)", "θ⁰ (mmHg)", "Level"]
    header += ["Upper limits of θ, θ⁰ at each step of Holm", "Claimed by the limits"]
    note = (
        "The intervals have the level of the main table, so their widths compare. The "
        "claim is read from the upper limits at the level of each step: both below 0."
    )
    return _table(header, rows) + "\n\n" + note


def _steps(steps: Sequence[Mapping]) -> str:
    return "; ".join(
        f"{_percent(step['level'])}: {', '.join(number(step['high'][k]) for k in PAIR)}"
        for step in steps
    )


def _coverage_table(results: Mapping) -> str:
    words = {
        "with_delta_pat": "With ΔPAT",
        "without_delta_pat": "Without ΔPAT",
        "baseline_without_pat": "of these, no PAT at the baseline",
        "later_row_without_delta_pat": "of these, baseline usable, no ΔPAT later",
    }
    rows = [
        [
            name,
            label,
            group["people"],
            group["rows"],
            NONE
            if group["share_of_rows"] is None
            else f"{100 * group['share_of_rows']:.1f} %",
        ]
        for name, found in _of_endpoint(results, "e9")
        for key, label in words.items()
        for group in [found["groups"][key]]
    ]
    header = [
        "Protocol",
        "Rows with a valid cuff and four PPG features",
        "People",
        "Rows",
    ]
    return _table([*header, "Share of rows"], rows)


def _description_table(results: Mapping) -> str:
    rows, left_out = [], 0
    for name, found in _of_endpoint(results, "e10"):
        for model, by_outcome in found["models"].items():
            for outcome in OUTCOMES:
                result = by_outcome[outcome]
                r = result["pearson_r"]
                left_out = max(left_out, r["undefined_draws"] or 0)
                rows.append(
                    [
                        name,
                        outcome.upper(),
                        MODEL_WORDS[model],
                        "undefined"
                        if r["r"] is None
                        else f"{number(r['r'])} (no interval)"
                        if r["low"] is None
                        else interval_text({**r, "mean": r["r"]}),
                        *(
                            interval_text(result[key])
                            for key in result
                            if key != "pearson_r"
                        ),
                    ]
                )
    limits = [
        key.removeprefix("within_").removesuffix("_mmhg")
        for key in result
        if key != "pearson_r"
    ]
    header = ["Protocol", "", "Model", "Pearson r"]
    header += [f"Share of errors ≤ {limit} mmHg" for limit in limits]
    note = (
        "A share is a mean over people with the interval of section 7, so a limit can "
        "pass 0 or 1. Bootstrap draws in which a column is constant have no r and are "
        f"left out: {left_out} at most."
    )
    return _table(header, rows) + "\n\n" + note


def _repeat_table(results: Mapping) -> str:
    found = _of_endpoint(results, "e11")
    rows = [
        [
            label,
            *(
                interval_text({**sd, "mean": sd["sd"]}, 3 if "log" in key else 1)
                if (sd := result["within_person_sd"].get(key))
                else NONE
                for _, result in found
            ),
        ]
        for key, label in FEATURE_WORDS.items()
    ]
    rows += [
        [label, *(f"{result[people]} ({result[pairs]})" for _, result in found)]
        for label, people, pairs in (
            (
                "People (pairs), any difference of the cuffs",
                "people_before",
                "pairs_before",
            ),
            ("People (pairs) used", "people", "pairs"),
        )
    ]
    repeats = [result["cuff_repeat"] for result in results.values()]
    names = _names(results)
    cuffs = [
        ["Pair", *(" and ".join(r["measurements"]) for r in repeats)],
        ["Pairs used", *(r["pairs"] for r in repeats)],
        [
            "Left out: not adjacent, invalid cuff",
            *(f"{r['not_adjacent']}, {r['invalid_cuff']}" for r in repeats),
        ],
        [
            "Minutes apart, median [quartiles]",
            *(_quartiles(r["minutes_apart"], 1) for r in repeats),
        ],
        *(
            [
                f"σ_rep, {o.upper()} (mmHg)",
                *(number(r[o]["sigma_rep"], 1) for r in repeats),
            ]
            for o in OUTCOMES
        ),
    ]
    return "\n\n".join(
        [
            _table(["Within-person SD between two days", *(n for n, _ in found)], rows),
            "Pairs were chosen for nearly equal cuff readings, so this repeatability "
            "holds under that condition only.",
            _table(["Two cuff readings minutes apart", *names], cuffs),
            "σ_rep is the SD of the difference over √2; it includes short-term changes "
            "of the person.",
        ]
    )


def _deviation_table(deviations: Sequence[Mapping]) -> str:
    if not deviations:
        return "None."
    keys = ("date", "section", "what", "reason")
    rows = [[item[key].replace("|", "/") for key in keys] for item in deviations]
    return _table(["Date", "SAP section", "What", "Reason"], rows)


def _provenance_table(provenance: Mapping, before: str = "") -> str:
    def flat(value, name):
        if isinstance(value, Mapping):
            for key, item in value.items():
                yield from flat(item, f"{name}, {key}" if name else str(key))
        else:
            yield [name, NONE if value is None else value]

    return _table(["", "Value"], flat(provenance, before))


# ---------------------------------------------------------------------------
# Figures
# ---------------------------------------------------------------------------


def distribution(differences: Mapping[str, np.ndarray]) -> dict:
    """Bins of d_s per outcome, the same for both protocols, and the number of people in
    each: all the figure needs, without a value of any person."""
    result = {}
    for j, outcome in enumerate(OUTCOMES):
        columns = {name: values[:, j] for name, values in differences.items()}
        everyone = np.concatenate(list(columns.values()))
        edges = np.histogram_bin_edges(everyone, bins="fd") if everyone.size else [0, 1]
        if len(edges) > MAX_BINS + 1:
            edges = np.histogram_bin_edges(everyone, bins=MAX_BINS)
        result[outcome] = {
            "edges": [float(edge) for edge in edges],
            "people": {
                name: np.histogram(values, edges)[0].tolist()
                for name, values in columns.items()
            },
        }
    return result


def _note(figure: Figure, report: Mapping) -> None:
    if report["synthetic"]:
        figure.supxlabel(SYNTHETIC_NOTE, x=0.01, ha="left", fontsize=8, color=INK)


def difference_figure(report: Mapping) -> Figure:
    """Distribution over people of d_s = MAE with delta PAT minus MAE without."""
    results = report["protocols"]
    figure = Figure(figsize=(7.0, 4.6), dpi=300, layout="constrained")
    axes = figure.subplots(
        len(OUTCOMES), len(results), squeeze=False, sharex="row", sharey="row"
    )
    for row, outcome in zip(axes, OUTCOMES):
        bins, delta = report["distribution"][outcome], report["delta_mmhg"][outcome]
        edges = np.array(bins["edges"])
        for ax, (protocol, result) in zip(row, results.items()):
            theta = result["main"]["estimates"][outcome]["theta"]
            people = np.array(bins["people"][protocol])
            ax.spines[["top", "right"]].set_visible(False)
            ax.spines[["left", "bottom"]].set_color(AXIS)
            ax.tick_params(colors=MUTED, labelsize=8, length=3, width=0.6)
            ax.grid(axis="y", color=GRID, linewidth=0.6)
            ax.set_axisbelow(True)
            ax.axvspan(-delta, delta, color=BAND, zorder=0)
            ax.axvline(0, color=AXIS, linewidth=1.0, zorder=1)
            ax.bar(
                edges[:-1],
                people,
                np.diff(edges),
                align="edge",
                color=ONE_SERIES,
                edgecolor="white",
                linewidth=0.8,
                zorder=2,
            )
            top = 1.22 * max(max(counts) for counts in bins["people"].values())
            ax.set_ylim(0, top or 1)
            if theta["low"] is not None:
                height = 0.92 * top
                ax.plot(
                    [theta["low"], theta["high"]],
                    [height] * 2,
                    color=INK,
                    linewidth=1.5,
                )
                ax.plot(
                    theta["mean"], height, "D", color=INK, markersize=4.5, mec="white"
                )
            ax.set_title(
                f"{outcome.upper()}, {protocol} ({_role(result)}), n = {theta['n']}",
                loc="left",
                fontsize=9,
                color=INK,
            )
            ax.set_xlabel(
                f"d\N{LATIN SUBSCRIPT SMALL LETTER S} (mmHg); below 0, ΔPAT lowers the "
                f"error\nDiamond: mean, CI {_percent(theta['level'])}; "
                f"grey: \N{PLUS-MINUS SIGN}δ = {delta:g} mmHg",
                fontsize=8,
                color=MUTED,
            )
        row[0].set_ylabel("People", fontsize=8, color=MUTED)
    _note(figure, report)
    return figure


def flow_figure(report: Mapping) -> Figure:
    """People and rows from the published ids to the main scored set."""
    results = report["protocols"]
    columns = [_flow_boxes(result) for result in results.values()]
    lines = max(sum(_height(box) for box in boxes) for boxes in columns)
    figure = Figure(figsize=(7.0, 0.145 * lines + 0.5), dpi=300, layout="constrained")
    axes = figure.subplots(1, len(results), squeeze=False)[0]
    for ax, (protocol, result), boxes in zip(axes, results.items(), columns):
        ax.set_axis_off()
        ax.set_xlim(0, 1)
        ax.set_ylim(lines, 0)
        ax.set_title(
            f"{PROTOCOL_WORDS[protocol]} ({_role(result)})",
            loc="left",
            fontsize=9.5,
            color=INK,
        )
        top = 0.0
        for i, box in enumerate(boxes):
            main, height = box[0] == "main", _height(box)
            left, right = (0.0, 0.49) if main else (0.54, 1.0)
            middle = top + height / 2
            if i:
                start = (0.22, top - 0.4) if main else (0.22, middle)
                end = (0.22, top + 0.3) if main else (0.54, middle)
                ax.annotate(
                    "",
                    end,
                    start,
                    arrowprops={
                        "arrowstyle": "-|>",
                        "color": MUTED,
                        "linewidth": 0.8,
                        "shrinkA": 0,
                        "shrinkB": 0,
                        "mutation_scale": 7,
                    },
                )
            if not main:  # the line down the left goes on beside this box
                ax.plot(
                    [0.22, 0.22], [top - 0.4, top + height], color=MUTED, linewidth=0.8
                )
            ax.add_patch(
                FancyBboxPatch(
                    (left, top + 0.3),
                    right - left,
                    height - 0.7,
                    boxstyle="square,pad=0",
                    facecolor="white" if main else BAND,
                    edgecolor=AXIS,
                    linewidth=0.8,
                )
            )
            ax.text(
                left + 0.02,
                middle - 0.05,
                "\n".join(box[1:]),
                fontsize=6.8,
                linespacing=1.35,
                va="center",
                color=INK,
            )
            top += height
    _note(figure, report)
    return figure


def _height(box: Sequence[str]) -> float:
    return len(box) - 1 + 1.4


def _flow_boxes(result: Mapping) -> list[tuple[str, ...]]:
    """("main" or "side", line, line, ...) from top to bottom."""
    flow, main = result["flow"], result["main"]
    people, rows = flow["people"], flow["return_rows"]
    seen = sum(found["rows"] for found in rows.values())
    kept = rows.get("kept", {"rows": 0})["rows"]

    def reasons(counts):
        return [f"  {STEP_WORDS[step]}: {n}" for step, n in counts.items()]

    boxes = [
        ("main", "Published ids", f"{people['published']} people"),
        ("side", f"Development group: {people['development_group']} people"),
        (
            "main",
            "Outside the development group",
            f"{people['outside_development_group']} people",
        ),
        (
            "side",
            f"No usable baseline: {sum(flow['no_baseline'].values())} people",
            *reasons(flow["no_baseline"]),
        ),
        (
            "main",
            "With a usable baseline",
            f"{people['with_baseline']} people",
            f"{seen} rows at the return visit",
        ),
        (
            "side",
            f"No scored row: {sum(flow['no_scored_row'].values())} people",
            *reasons(flow["no_scored_row"]),
            f"Rows lost in all: {seen - kept}",
        ),
        ("main", "Main scored set", f"{people['scored']} people", f"{kept} rows"),
    ]
    if main["people_not_estimable"]:
        left = main["people_not_estimable"]
        boxes += [
            ("side", f"Fold not estimable: {left} people"),
            ("main", "Compared", f"{people['scored'] - left} people"),
        ]
    return boxes


FIGURES = {"flow": flow_figure, "differences": difference_figure}


def render(report: Mapping, folder: Path) -> list[Path]:
    """Write the tables and figures of ``report`` into ``folder``; names of synthetic
    output start with ``synthetic_``."""
    start = "synthetic_" if report["synthetic"] else ""
    paths = [Path(folder) / f"{start}tables.md"]
    paths[0].write_text(tables(report), encoding="utf-8", newline="\n")
    for name, draw in FIGURES.items():
        figure = draw(report)
        for suffix in FORMATS:
            paths.append(Path(folder) / f"{start}figure_{name}.{suffix}")
            # No time of writing, so the same report gives the same bytes.
            undated = {"CreationDate": None} if suffix == "pdf" else None
            figure.savefig(paths[-1], metadata=undated)
    return paths
