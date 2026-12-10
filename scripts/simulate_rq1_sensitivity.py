"""Sensitivity simulation of RQ1 for SAP v1 (no human data; assumptions only).

    python scripts/simulate_rq1_sensitivity.py

Reads configs/analysis/rq1_sensitivity_v2.json (or --config, e.g. the v3 config
of task C1: cuff noise levels, M6, repeated cuffs), writes a new directory
runs/rq1_sensitivity/<UTC>/ with results.json, ci_check.json, summary.md and
report.json (config hash, code hash, commit). See
software/evaluation/rq1_sensitivity.py for the model and docs/protocol/sap_v1.md
section 9 for how the result is used. The v1 config still runs and gives the v1
numbers (percentile CI only). For v3, ci_check.json holds the decision-check rows
(10 000 bootstrap draws).
"""

import argparse
import hashlib
import json
import math
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

# v4 (2026-12-10): seven delta readings (rq1_sensitivity.READINGS), where
# "equivalent" is only a CI around 0 inside +/-delta and "within_delta" is the
# "equivalent" of v3 runs; SE-0 bootstrap-t draws as in mean_intervals. A v3
# output keeps its own meaning.
SCRIPT_VERSION = "rq1-sensitivity-runner-v4"
EQUAL_BUDGET = ((25, 2), (17, 3), (30, 2), (20, 3), (35, 2), (23, 3))
READING_DESIGNS = ((25, 2), (20, 3))  # rows of the readings table


def ci_setup(config):
    """CI methods of the run and the primary one (v1 configs: percentile only)."""
    methods = config.get("ci_methods", ["percentile"])
    return methods, config.get("primary_ci_method", "percentile")


def designs(config):
    grid = [(n, k) for n in config["subject_grid"] for k in (2, 3)]
    return sorted(set(grid) | set(EQUAL_BUDGET))


def run(config):
    from software.evaluation.rq1_sensitivity import run_design

    results = []
    seed = config["seed"]
    methods, primary = ci_setup(config)
    blocks = config.get("draw_blocks", 1)
    for t_index, (name, target) in enumerate(config["targets"].items()):
        for m_index, (scenario, m2) in enumerate(target["m2"].items()):
            for e_index, (effect, models) in enumerate(target["models"].items()):
                for d_index, (subjects, sessions) in enumerate(designs(config)):
                    row = run_design(
                        [seed, t_index, m_index, e_index, d_index],
                        config["replicates"], config["bootstrap_draws"], subjects,
                        sessions, target, models, m2, target["deltas"],
                        config["levels"], methods, primary, blocks)
                    results.append({"target": name, "m2_scenario": scenario,
                                    "effect": effect, **row})
    grid = config["p2_grid"]
    for t_index, (name, target) in enumerate(config["targets"].items()):
        spec = grid[name]
        for e_index, effect in enumerate(grid["models"]):
            for m_index, mean in enumerate(spec["m2_means"]):
                for d_index, (subjects, sessions) in enumerate(grid["designs"]):
                    row = run_design(
                        [seed, 100 + t_index, e_index, m_index, d_index],
                        config["replicates"], config["bootstrap_draws"], subjects,
                        sessions, target, target["models"][effect],
                        {"m2_mean": mean, "m2_sd": spec["m2_sd"]}, target["deltas"],
                        config["levels"], methods, primary, blocks)
                    results.append({"target": name, "m2_scenario": f"grid_{mean:g}",
                                    "effect": effect, "m2_mean": mean, **row})
    return results


def run_ci_check(config):
    """Error shares of every CI method on mean-zero d_s of several shapes."""
    from software.evaluation.rq1_sensitivity import ci_error_rates

    spec = config.get("ci_check")
    if not spec:
        return []
    methods, _ = ci_setup(config)
    rows = []
    for d_index, name in enumerate(spec["distributions"]):
        for subjects in spec["subjects"]:
            rows.append({"distribution": name, "subjects": subjects,
                         "methods": ci_error_rates(
                             [config["seed"], 200 + d_index, subjects], name, subjects,
                             spec["replicates"], config["bootstrap_draws"],
                             config["levels"], methods)})
    conv = spec.get("convergence")
    for draws in (conv["draws"] if conv else ()):  # does 1 000 draws suffice?
        rows.append({"distribution": conv["distribution"], "subjects": conv["subjects"],
                     "draws": draws,
                     "methods": ci_error_rates(
                         [config["seed"], 300, draws], conv["distribution"],
                         conv["subjects"], spec["replicates"], draws,
                         config["levels"], methods)})
    return rows


def rule_delta(sigma, rule):
    """SAP section 8: max(floor, factor * sigma_rep), rounded up to ``step``."""
    raw = max(rule["floor"], rule["factor"] * sigma)
    return float(math.ceil(raw / rule["step"] - 1e-9) * rule["step"])


def resting_median(tau, sigma):
    """Median |reference change| at rest under the model: one evaluation M0 against
    BP0 (mean of two cuffs) gives SD sqrt(tau^2 + 1.5 sigma^2)."""
    return 0.67449 * math.sqrt(tau ** 2 + 1.5 * sigma ** 2)


def v3_cases(config):
    """Every v3 row: (key, seed, run_design keyword arguments)."""
    seed, rule = config["seed"], config["delta_rule"]
    for t_i, (name, target) in enumerate(config["targets"].items()):
        fixed = config["fixed_delta"][name]
        for s_i, sigma in enumerate(config["noise_levels"][name]):
            spec = {**target, "sigma_cuff": sigma}
            deltas = sorted({fixed, rule_delta(sigma, rule)})
            for m_i, m2 in enumerate(target["m2"]):
                for x_i, (m6_name, m6) in enumerate(config["m6"].items()):
                    m6_arg = m6 and {**m6[name], "pat_gain": m6["pat_gain"]}
                    for r_i, (rep_name, rep) in enumerate(config["repeat"].items()):
                        for e_i, effect in enumerate(target["models"]):
                            for d_i, (n, k) in enumerate(config["designs"]):
                                key = {"target": name, "sigma_cuff": sigma,
                                       "rule_delta": rule_delta(sigma, rule),
                                       "fixed_delta": fixed, "m2_scenario": m2,
                                       "m6": m6_name, "repeat": rep_name,
                                       "effect": effect}
                                yield key, [seed, t_i, s_i, m_i, x_i, r_i, e_i, d_i], {
                                    "subjects": n, "sessions": k, "target": spec,
                                    "models": target["models"][effect],
                                    "effect": target["m2"][m2], "deltas": deltas,
                                    "m6": m6_arg, "repeat": rep}


def run_v3(config):
    from software.evaluation.rq1_sensitivity import run_design

    common = {"levels": config["levels"], "methods": [config["primary_ci_method"]],
              "primary": config["primary_ci_method"],
              "draw_blocks": config["draw_blocks"], "extras": True}
    check = config["decision_check"]
    results, decision = [], []
    for key, seed, kwargs in v3_cases(config):
        row = run_design(seed, config["replicates"], config["bootstrap_draws"],
                         **kwargs, **common)
        results.append({**key, **row})
        if ([kwargs["subjects"], kwargs["sessions"]] in check["designs"]
                and key["m2_scenario"] in check["m2"] and key["m6"] in check["m6"]
                and key["repeat"] in check["repeat"]
                and key["effect"] in check["models"]):
            row = run_design([*seed, 500], config["replicates"],
                             check["bootstrap_draws"], **kwargs, **common)
            decision.append({**key, "bootstrap_draws": check["bootstrap_draws"],
                             **row})
    return results, decision


def _r1(row, config):
    rule = config["decision_rules"]
    return (rule["planned_design"] == [row["subjects"], row["sessions"]]
            and row["sigma_cuff"] == rule["reference_noise"][row["target"]]
            and row["effect"] == "null")


def summary_v3(results, decision, config):
    level = "0.975"
    fixed = config["fixed_delta"]
    rules = config["decision_rules"]
    mc = 100 * math.sqrt(0.25 / config["replicates"])
    lines = ["# RQ1 sensitivity simulation v3 (assumptions only, no human data)", "",
             f"CI method `{config['primary_ci_method']}`, subject level, "
             f"{config['replicates']} simulated studies per row; Monte Carlo SE of a "
             f"share at most {mc:.1f} percentage points. Every column uses the "
             "97.5 % CI (first Holm step) unless stated. SBP and DBP are simulated "
             "apart. `within±δ@δ`: share of studies whose CI lies within ±δ (SAP "
             "section 7: the three readings inside ±δ, `within_delta`; runs before "
             "2026-12-10 called it `equiv@δ`, reading 'equivalent'). `rule δ`: SAP "
             "section 8 rule applied to "
             "the simulated cuff noise. All numbers hold only under the config "
             "assumptions.", "",
             f"Decision rules written before this run ({rules['written']}):", ""]
    lines += [f"- **{k}**: {v}" for k, v in rules.items()
              if k.startswith("R")] + [""]
    lines += ["## Cuff noise levels", "",
              "| Target | σ cuff | rule δ | fixed δ | implied resting median "
              "\\|ΔBP\\| (S4: about 3 mmHg SBP) |", "| --- | ---: | ---: | ---: | ---: |"]
    for name, target in config["targets"].items():
        for sigma in config["noise_levels"][name]:
            lines.append(f"| {name} | {sigma:g} | "
                         f"{rule_delta(sigma, config['delta_rule']):g} | "
                         f"{fixed[name]:g} | "
                         f"{resting_median(target['tau_day'], sigma):.2f} |")
    lines += ["", f"## Decision check ({config['decision_check']['bootstrap_draws']} "
              "bootstrap draws)", "",
              "| Target | σ cuff | Subjects × sessions | Effect | mean d | CI width "
              "mean (q90) | within±δ@fixed δ | within±δ@rule δ | P(main) | R1 |",
              "| --- | ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |"]
    for row in decision:
        block = row["levels"][level]
        eq_fixed = block["within_delta"][str(row["fixed_delta"])]
        verdict = ("pass" if eq_fixed >= 0.80 else "**fail**") if _r1(row, config) else ""
        lines.append(
            f"| {row['target']} | {row['sigma_cuff']:g} | {row['subjects']} × "
            f"{row['sessions']} | {row['effect']} | {row['mean_d']:.2f} | "
            f"{block['ci_width_mean']:.2f} ({block['ci_width_q10_q50_q90'][2]:.2f}) | "
            f"{eq_fixed:.2f} | {block['within_delta'][str(row['rule_delta'])]:.2f} | "
            f"{block['p_main_conclusion']:.2f} | {verdict} |")
    planned = config["decision_rules"]["planned_design"]
    for name in config["targets"]:
        rows = [r for r in results if r["target"] == name]
        lines += ["", f"## {name}, design size (M2 moderate, no M6, no repeat)", "",
                  "| σ cuff | Subjects × sessions | null: CI width | null: within±δ@fixed "
                  "δ | benefit: P(main) | strong: P(main) |",
                  "| ---: | --- | ---: | ---: | ---: | ---: |"]
        base = [r for r in rows if r["m2_scenario"] == "moderate"
                and r["m6"] == "none" and r["repeat"] == "none"]
        for sigma in config["noise_levels"][name]:
            for n, k in config["designs"]:
                by = {r["effect"]: r for r in base
                      if r["sigma_cuff"] == sigma and r["subjects"] == n}
                null = by["null"]["levels"][level]
                lines.append(
                    f"| {sigma:g} | {n} × {k} | {null['ci_width_mean']:.2f} | "
                    f"{null['within_delta'][str(fixed[name])]:.2f} | "
                    f"{by['benefit']['levels'][level]['p_main_conclusion']:.2f} | "
                    f"{by['strong']['levels'][level]['p_main_conclusion']:.2f} |")
        lines += ["", f"## {name}, options at {planned[0]} × {planned[1]}", "",
                  "Null rows give precision; benefit/strong rows the chance of the "
                  "main conclusion. `d core`: mean d over the M0–M2 cuffs only; "
                  "`d true`: mean d against the latent true change. P6: median M6 "
                  "change against same-session M0.", "",
                  "| σ cuff | M2 | M6 | Repeat | null: CI width | null: within±δ@fixed δ | "
                  "null: within±δ@rule δ | benefit: P(main) | strong: P(main) | strong: "
                  "d / d core / d true | P2 | P6 |",
                  "| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- | "
                  "---: | ---: |"]
        plan = [r for r in rows if [r["subjects"], r["sessions"]] == planned
                and r["m2_scenario"] in ("narrow", "moderate")]
        groups = {}
        for r in plan:
            groups.setdefault((r["sigma_cuff"], r["m2_scenario"], r["m6"],
                               r["repeat"]), {})[r["effect"]] = r
        for (sigma, m2, m6, rep), by in groups.items():
            null = by["null"]["levels"][level]
            strong = by["strong"]
            p6 = f"{strong['p6_median']:.1f}" if "p6_median" in strong else "—"
            lines.append(
                f"| {sigma:g} | {m2} | {m6} | {rep} | {null['ci_width_mean']:.2f} | "
                f"{null['within_delta'][str(fixed[name])]:.2f} | "
                f"{null['within_delta'][str(by['null']['rule_delta'])]:.2f} | "
                f"{by['benefit']['levels'][level]['p_main_conclusion']:.2f} | "
                f"{strong['levels'][level]['p_main_conclusion']:.2f} | "
                f"{strong['mean_d']:.2f} / {strong.get('mean_d_core', strong['mean_d']):.2f}"
                f" / {strong.get('mean_d_true', float('nan')):.2f} | "
                f"{strong['p2_median']:.1f} | {p6} |")
    return "\n".join(lines)


def method_sections(results, check, config):
    """Tables added in runner v2: CI methods under the null, readings, shape check."""
    from software.evaluation.rq1_sensitivity import READINGS

    methods, primary = ci_setup(config)
    lines = []
    for target in config["targets"]:
        null = [r for r in results if r["target"] == target and r["effect"] == "null"
                and "m2_mean" not in r]
        lines += [f"## {target}, CI methods when PAT adds nothing", "",
                  f"All {len(null)} null rows of the tables above (true mean d = 0). "
                  "Nominal share on each side: 0.025 at 95 %, 0.0125 at 97.5 %. "
                  "Shares are over all simulated studies: a CI that is not defined "
                  "(bootstrap-t, SAP v1 section 5) concludes nothing and lies on "
                  "neither side; `Undefined` is the largest share of such CIs over "
                  "the rows, and widths are over the defined CIs.", "",
                  "| CI method | Level | P(U<0) mean | P(U<0) min–max | P(L>0) mean | "
                  "CI width mean | Undefined |",
                  "| --- | ---: | ---: | --- | ---: | ---: | ---: |"]
        for method in methods:
            for level in config["levels"]:
                blocks = [r["ci_methods"][method][str(level)] for r in null]
                below = [b["p_upper_below_0"] for b in blocks]
                lines.append(
                    f"| {method} | {100 * level:g} % | {sum(below) / len(below):.4f} | "
                    f"{min(below):.3f}–{max(below):.3f} | "
                    f"{sum(b['p_lower_above_0'] for b in blocks) / len(blocks):.4f} | "
                    f"{sum(b['ci_width_mean'] for b in blocks) / len(blocks):.2f} | "
                    f"{max(b.get('ci_undefined_share', 0.0) for b in blocks):.4f} |")
        mid = config["targets"][target]["deltas"][1]
        lines += ["", f"## {target}, readings of SAP section 7 at δ = {mid:g} "
                  f"({primary} CI, 95 %)", "",
                  "Columns follow the seven readings in SAP order (2026-12-10): "
                  "U < −δ; U < 0 and L < −δ ≤ U (a benefit, δ not shown); U < 0 and "
                  "L ≥ −δ (a benefit smaller than δ); L ≤ 0 ≤ U inside ±δ; L > 0 and "
                  "U ≤ δ (a harm smaller than δ); L > 0 and U > δ; the rest. "
                  "`inside ±δ` sums columns 3–5.", "",
                  "| M2 | Effect | Subjects × sessions | mean d | benefit ≥ δ shown | "
                  "benefit, δ not shown | benefit < δ | equivalent | harm < δ | "
                  "harm | inconclusive | inside ±δ |",
                  "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | "
                  "---: | ---: |"]
        for row in results:
            if (row["target"] != target or "m2_mean" in row
                    or (row["subjects"], row["sessions"]) not in READING_DESIGNS):
                continue
            share = row["levels"]["0.95"]["readings"][str(mid)]
            inside = row["levels"]["0.95"]["within_delta"][str(mid)]
            lines.append(
                f"| {row['m2_scenario']} | {row['effect']} | {row['subjects']} × "
                f"{row['sessions']} | {row['mean_d']:.2f} | "
                + " | ".join(f"{share[name]:.2f}" for name in READINGS)
                + f" | {inside:.2f} |")
        lines.append("")
    if check:
        lines += ["## CI method check on mean-zero d_s of several shapes", "",
                  f"{config['ci_check']['replicates']} samples per row, drawn directly "
                  "as d_s with true mean 0 and SD 1 (not from the BP model, whose normal "
                  "errors favour the Student t interval). `below`/`above`: share of all "
                  "samples whose 95 % CI lies entirely below/above 0; nominal 0.025 each. "
                  "A CI that is not defined lies on neither side; the line under the "
                  "table gives the share of such CIs.", "",
                  "| Shape of d_s | Subjects | " + " | ".join(
                      f"{m} below / above" for m in methods) + " |",
                  "| --- | ---: | " + " | ".join("---" for _ in methods) + " |"]
        for row in check:
            if "draws" in row:
                continue
            cells = " | ".join(
                f"{row['methods'][m]['0.95']['below']:.3f} / "
                f"{row['methods'][m]['0.95']['above']:.3f}" for m in methods)
            lines.append(f"| {row['distribution']} | {row['subjects']} | {cells} |")
        undefined = [f"{row['distribution']}, {row['subjects']} subjects, {m}: "
                     f"{row['methods'][m]['0.95'].get('undefined', 0.0):.4f}"
                     for row in check if "draws" not in row for m in methods
                     if row["methods"][m]["0.95"].get("undefined", 0.0) > 0]
        lines += ["", "Undefined 95 % CIs (share of samples): "
                  + ("; ".join(undefined) if undefined else "none") + ".", ""]
        converged = [row for row in check if "draws" in row]
        if converged:
            lines += ["## Number of bootstrap draws", "",
                      f"Shape `{converged[0]['distribution']}`, "
                      f"{converged[0]['subjects']} subjects, 97.5 % CIs (nominal 0.0125 "
                      "on each side): the tail of 1 000 draws holds about 12 draws.", "",
                      "| Draws | " + " | ".join(
                          f"{m} below / above" for m in methods) + " |",
                      "| ---: | " + " | ".join("---" for _ in methods) + " |"]
            for row in converged:
                cells = " | ".join(
                    f"{row['methods'][m]['0.975']['below']:.4f} / "
                    f"{row['methods'][m]['0.975']['above']:.4f}" for m in methods)
                lines.append(f"| {row['draws']} | {cells} |")
            lines.append("")
    return lines


def summary(results, config, check=()):
    _, primary = ci_setup(config)
    lines = ["# RQ1 sensitivity simulation (assumptions only, no human data)", "",
             f"CI method of the tables below: `{primary}` (subject level; the other "
             "methods are compared in the sections at the end). Subject draws: "
             f"{config.get('draw_blocks', 1)} separate set(s) per design.", "",
             "Each row: 2000 simulated studies. `CI width`: mean width of the 95 % "
             "subject-level CI of mean d_s (PPG+PAT - PPG-only). `P(U<0)`: share "
             "of studies whose CI lies below 0; `P(main)`: share where the CIs of "
             "d_s and d0_s (vs zero-change) both lie below 0 (SAP section 6), one "
             "outcome alone, at 95 % (no Holm) and at 97.5 % (Holm's first step); "
             "SBP and DBP are simulated apart, so the Holm procedure itself is not "
             "applied. `inconclusive@δ`: share read as inconclusive at the middle δ. "
             "`R3`: median over studies of the R3 statistic (median of per-subject "
             "median |ΔBP|); `P2`: median over studies of the P2 statistic (median "
             "over subjects of the signed M2 change against same-session M0). All "
             "numbers hold only under the assumptions of the config.", ""]
    for target in config["targets"]:
        mid = config["targets"][target]["deltas"][1]
        for scenario in config["targets"][target]["m2"]:
            lines += [f"## {target}, M2 {scenario}", "",
                      "| Subjects × sessions | Visits | Effect | mean d | mean d0 | "
                      "CI width | P(U<0) | P(main) 95 % | P(main) 97.5 % | "
                      f"inconclusive@δ={mid:g} | SD ΔBP ref | R3 | P2 |",
                      "| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | "
                      "---: | ---: | ---: | ---: |"]
            for row in results:
                if (row["target"], row["m2_scenario"]) != (target, scenario):
                    continue
                level = row["levels"]["0.95"]
                holm = row["levels"]["0.975"]
                lines.append(
                    f"| {row['subjects']} × {row['sessions']} | {row['visits']} | "
                    f"{row['effect']} | {row['mean_d']:.2f} | {row['mean_d0']:.2f} | "
                    f"{level['ci_width_mean']:.2f} | {level['p_upper_below_0']:.2f} | "
                    f"{level['p_main_conclusion']:.2f} | "
                    f"{holm['p_main_conclusion']:.2f} | "
                    f"{level['readings'][str(mid)]['inconclusive']:.2f} | "
                    f"{row['reference_delta_sd']:.1f} | {row['r3_median']:.1f} | "
                    f"{row['p2_median']:.1f} |")
            lines.append("")
        lines += [f"## {target}, P2 grid (M2 mean response varied)", "",
                  "| M2 mean | Effect | Subjects × sessions | P2 | P(main) 95 % | "
                  "P(main) 97.5 % | P(U<0) |",
                  "| ---: | --- | --- | ---: | ---: | ---: | ---: |"]
        for row in results:
            if row["target"] != target or "m2_mean" not in row:
                continue
            lines.append(
                f"| {row['m2_mean']:g} | {row['effect']} | {row['subjects']} × "
                f"{row['sessions']} | {row['p2_median']:.1f} | "
                f"{row['levels']['0.95']['p_main_conclusion']:.2f} | "
                f"{row['levels']['0.975']['p_main_conclusion']:.2f} | "
                f"{row['levels']['0.95']['p_upper_below_0']:.2f} |")
        lines.append("")
    lines += method_sections(results, check, config)
    return "\n".join(lines)


def main():
    repo = Path(__file__).resolve().parents[1]
    if not __package__:
        sys.path.insert(0, str(repo))
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", type=Path,
                        default=repo / "configs/analysis/rq1_sensitivity_v2.json")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    output = args.output or (repo / "runs" / "rq1_sensitivity"
                             / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
    if output.exists():
        parser.exit(1, "Output directory already exists; refusing overwrite\n")
    payload = args.config.read_bytes()
    config = json.loads(payload)
    if config["schema_version"] == "rq1-sensitivity-v3":
        results, check = run_v3(config)
        text = summary_v3(results, check, config)
    else:
        results = run(config)
        check = run_ci_check(config)
        text = summary(results, config, check)
    # Strict JSON: a value that is not finite is written as null (2026-12-10).
    from software._provenance import strict_json, text_file_sha256, text_sha256

    def git(*a):
        try:
            return subprocess.check_output(["git", *a], cwd=repo, text=True).strip()
        except (OSError, subprocess.CalledProcessError):
            return None

    status = git("status", "--porcelain")
    files = {name: (json.dumps(strict_json(data), indent=1, allow_nan=False)
                    + "\n").encode("utf-8")
             for name, data in (("results.json", results), ("ci_check.json", check))}
    files["summary.md"] = (text + "\n").encode("utf-8")
    report = {
        "script_version": SCRIPT_VERSION, "source_type": "SIMULATED_ASSUMPTIONS_ONLY",
        "config_sha256": text_sha256(payload),
        # mean_intervals.py holds the CI formulas (since 2026-11-11), _provenance.py
        # the JSON form; both added to the hashes on 2026-12-10.
        "code_sha256_lf": {name: text_file_sha256(repo / name) for name in (
            "scripts/simulate_rq1_sensitivity.py",
            "software/evaluation/rq1_sensitivity.py",
            "software/evaluation/mean_intervals.py", "software/_provenance.py")},
        "git_commit": git("rev-parse", "HEAD"),
        "workspace_has_changes": None if status is None else bool(status),
        "outputs_sha256": {n: hashlib.sha256(p).hexdigest() for n, p in files.items()},
        "run_time_utc": datetime.now(timezone.utc).isoformat(),
    }
    output.mkdir(parents=True)
    for name, data in files.items():
        (output / name).write_bytes(data)
    (output / "report.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8",
        newline="\n")
    print("Saved:", output)


if __name__ == "__main__":
    main()
