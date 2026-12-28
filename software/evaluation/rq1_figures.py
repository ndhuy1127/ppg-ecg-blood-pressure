"""The three figures of SAP v1 section 11, drawn from what ``rq1_analysis.analyze`` gives:
d_s by person, reference delta BP by phase, and Bland-Altman for repeated measurements.

No result is computed here; only the quartiles and the persons' centres that place marks
are. Phases keep one colour and one marker in every figure (blue, orange and aqua stay
apart for colour-blind readers; the marker carries the phase without colour). With 15 to
35 people no palette can tell people apart by colour, so thin lines join the cuffs of one
person instead (SAP section 11, amended 2026-12-23). SYNTHETIC input is written on every
figure. Added 2026-12-23.
"""

from pathlib import Path

import numpy as np
from matplotlib.figure import Figure

from software.evaluation.rq1_analysis import PHASES, TARGETS

INK, MUTED, GRID, AXIS, BAND = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#efefef"
ONE_SERIES = "#257de0"
PHASE_STYLE = {
    "M0": ("#257de0", "o", "rest"),
    "M1": ("#f47230", "s", "slow breathing"),
    "M2": ("#00b894", "^", "mental arithmetic"),
}
MODEL_NAMES = {"ppg": "PPG-only", "ppg_pat": "PPG + PAT"}
DOT = {"s": 30, "linewidths": 0.8, "edgecolors": "white", "zorder": 4}
REFERENCE = {"color": MUTED, "linewidth": 1.1, "dashes": (5, 3), "zorder": 3}
MEAN_ROW = -0.6
FORMATS = ("png", "pdf")


def _figure(rows, columns, height, synthetic, **options):
    figure = Figure(figsize=(7.0, height), dpi=300, layout="constrained")
    axes = figure.subplots(rows, columns, squeeze=False, **options)
    for ax in axes.flat:
        ax.spines[["top", "right"]].set_visible(False)
        ax.spines[["left", "bottom"]].set_color(AXIS)
        ax.tick_params(colors=MUTED, labelsize=8, length=3, width=0.6)
        ax.grid(color=GRID, linewidth=0.6)
        ax.set_axisbelow(True)
    if synthetic:
        note = "SYNTHETIC input: this figure only checks the code."
        figure.supxlabel(note, x=0.01, ha="left", fontsize=8, color=INK)
    return figure, axes


def _title(ax, text, line=None):
    """Panel title; ``line`` is a smaller second line."""
    ax.set_title(text, loc="left", fontsize=10, color=INK, pad=18 if line else 6)
    if line:
        ax.annotate(
            line,
            (0, 1),
            xycoords="axes fraction",
            xytext=(0, 6),
            textcoords="offset points",
            fontsize=8,
            color=MUTED,
        )


def _number(value):
    return f"{value:.1f}".replace("-", "\N{MINUS SIGN}")


def d_by_subject(report, synthetic=False):
    """d_s of every person, both outcomes in the order of d_s for SBP so that one row is
    one person, with the mean and its CI at the level used below them."""
    contrasts = {t: report["main"]["targets"][t]["contrasts"]["d"] for t in TARGETS}
    of_sbp = contrasts["SBP"]["per_subject"]
    order = sorted(of_sbp, key=of_sbp.get)
    height = 1.6 + 0.17 * len(order)
    figure, axes = _figure(1, 2, height, synthetic, sharey=True)
    for ax, target in zip(axes[0], TARGETS):
        contrast = contrasts[target]
        conclusion = report["main"]["targets"][target]["main_conclusion"]
        level, delta = conclusion["level_used"], conclusion["delta_mmhg"]
        interval = contrast["ci_975" if level == 0.975 else "ci_95"]
        ax.axvline(0, color=AXIS, linewidth=1.0, zorder=2)
        notes = f"Diamond: mean, CI {100 * level:g} %"
        if delta is not None:
            for limit in (-delta, delta):
                ax.axvline(limit, **REFERENCE)
            notes += f"; dashed: \N{PLUS-MINUS SIGN}δ = {delta:g} mmHg"
        values = [contrast["per_subject"][s] for s in order]
        ax.scatter(values, range(1, len(order) + 1), color=ONE_SERIES, **DOT)
        ax.plot(interval, [MEAN_ROW] * 2, color=INK, linewidth=1.5, zorder=3)
        ax.scatter([contrast["mean"]], [MEAN_ROW], color=INK, marker="D", **DOT)
        ax.set_xlabel(
            f"d\N{LATIN SUBSCRIPT SMALL LETTER S} (mmHg); below 0, PAT lowers the error"
            f"\n{notes}",
            fontsize=8.5,
            color=MUTED,
        )
        ax.grid(axis="y", visible=False)
        ax.tick_params(axis="y", labelsize=7, length=0)
        _title(ax, target)
    axes[0][0].set_yticks([MEAN_ROW, *range(1, len(order) + 1)], ["Mean", *order])
    axes[0][0].set_ylim(MEAN_ROW - 0.8, len(order) + 0.8)
    return figure


def _swarm(values, near, width=0.36):
    """Sideways offsets that keep marks apart: from the lowest value up, each takes the
    place nearest the middle that no value closer than ``near`` holds. Four places on
    each side leave a mark's width between them; when they do not suffice the column is
    laid out again with more, closer ones, so marks may overlap but none hides another."""
    order = np.argsort(values, kind="stable")
    for side in range(4, len(values) + 4):
        places = [0.0]
        for k in range(1, side + 1):
            places += [k * width / side, -k * width / side]
        offsets = np.zeros(len(values))
        last = dict.fromkeys(places, -np.inf)  # highest value placed there so far
        for i in order:
            free = [p for p in places if values[i] - last[p] >= near]
            if not free:
                break
            offsets[i] = free[0]
            last[free[0]] = values[i]
        else:
            return offsets
    return np.zeros(len(values))


def delta_by_phase(cuffs, synthetic=False):
    """Reference delta BP of the main-set cuffs by phase: every cuff, the band between the
    quartiles and the median."""
    figure, axes = _figure(1, 2, 3.5, synthetic)
    for ax, target in zip(axes[0], TARGETS):
        chosen = {p: [] for p in PHASES}
        for c in cuffs:
            if c["target"] == target and c["cuff_set"] == "main":
                chosen[c["phase"]].append(c["delta_bp_mmhg"])
        near = 0.04 * np.ptp([v for values in chosen.values() for v in values]) or 1.0
        ax.axhline(0, color=AXIS, linewidth=1.0, zorder=2)
        for x, phase in enumerate(PHASES):
            color, marker, _ = PHASE_STYLE[phase]
            values = chosen[phase]
            if values:
                ends = [x - 0.44, x + 0.44]
                low, middle, high = np.percentile(values, (25, 50, 75))
                ax.fill_between(ends, low, high, color=BAND, linewidth=0, zorder=1.5)
                ax.plot(ends, [middle] * 2, color=INK, linewidth=1.5, zorder=3)
                offsets = _swarm(values, near)
                ax.scatter(x + offsets, values, color=color, marker=marker, **DOT)
        names = [f"{p}\n{PHASE_STYLE[p][2]}\n{len(chosen[p])} cuffs" for p in PHASES]
        ax.set_xticks(range(len(PHASES)), names, fontsize=7.5)
        ax.set_xlim(-0.55, len(PHASES) - 0.45)
        ax.grid(axis="x", visible=False)
        ax.set_ylabel("Reference ΔBP against BP₀ (mmHg)", fontsize=8.5, color=MUTED)
        _title(ax, target)
    note = "One mark per cuff; line: median; band: from the first to the third quartile"
    figure.suptitle(note, x=0.01, ha="left", fontsize=8, color=MUTED)
    return figure


def bland_altman(cuffs, agreement, models, synthetic=False):
    """Predicted minus reference delta BP against their mean, one panel per outcome and
    model, with the bias, the limits of agreement and their bootstrap CIs."""
    figure, axes = _figure(2, 2, 6.6, synthetic, sharex="row", sharey="row")
    for row, target in zip(axes, TARGETS):
        for ax, model in zip(row, models):
            people, phases = {}, {p: [] for p in PHASES}
            for c in cuffs:
                if c["target"] == target and c["cuff_set"] == "main":
                    predicted, reference = c[model], c["delta_bp_mmhg"]
                    point = ((predicted + reference) / 2, predicted - reference)
                    people.setdefault(c["subject_id"], []).append(point)
                    phases[c["phase"]].append(point)
            for points in people.values():
                centre = np.mean(points, axis=0)
                for point in points:
                    ax.plot(
                        *zip(centre, point), color="#d2d2d2", linewidth=0.6, zorder=2.5
                    )
            for phase, points in phases.items():
                color, marker, name = PHASE_STYLE[phase]
                if points:
                    label = f"{phase}, {name}"
                    x, y = zip(*points)
                    ax.scatter(x, y, color=color, marker=marker, label=label, **DOT)
            limits = agreement[target][model]
            for key in ("loa_low", "bias", "loa_high"):
                ax.axhspan(*limits["ci_95"][key], color=BAND, linewidth=0, zorder=1.5)
                ax.axhline(limits[key], **REFERENCE)
            low, bias, high = (
                _number(limits[k]) for k in ("loa_low", "bias", "loa_high")
            )
            _title(
                ax,
                f"{target}, {MODEL_NAMES.get(model, model)}",
                f"Bias {bias}; limits of agreement {low} and {high} mmHg",
            )
        row[0].set_ylabel(
            "Predicted \N{MINUS SIGN} reference ΔBP (mmHg)", fontsize=8.5, color=MUTED
        )
    for ax in axes[-1]:
        ax.set_xlabel(
            "Mean of predicted and reference ΔBP (mmHg)", fontsize=8.5, color=MUTED
        )
    figure.legend(
        *axes[0][0].get_legend_handles_labels(),
        loc="outside upper left",
        ncols=len(PHASES),
        frameon=False,
        fontsize=8,
        labelcolor=INK,
        handletextpad=0.3,
        title="Thin lines join the cuffs of one person; dashed: bias and limits; "
        "bands: their 95 % CI",
        title_fontsize=8,
        alignment="left",
    )
    return figure


def write_figures(report, cuffs, models, output, synthetic):
    """Write the figures of section 11 as PNG and PDF into ``output``; their file names."""
    figures = {
        "d_by_subject": d_by_subject(report, synthetic),
        "delta_bp_by_phase": delta_by_phase(cuffs, synthetic),
        "bland_altman": bland_altman(cuffs, report["bland_altman"], models, synthetic),
    }
    names = []
    for name, figure in figures.items():
        for kind in FORMATS:
            path = Path(output) / f"{name}.{kind}"
            if path.exists():
                raise ValueError(f"{path} exists")
            # No creation time in the PDF: the same run gives the same file.
            metadata = {"CreationDate": None} if kind == "pdf" else None
            figure.savefig(path, metadata=metadata)
            names.append(path.name)
    return names
