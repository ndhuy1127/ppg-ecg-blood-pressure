"""Simulated sensitivity of the RQ1 comparison (SAP v1, docs/protocol/sap_v1.md).

No human data: every input is an assumption stated in the config
(configs/analysis/rq1_sensitivity_v1.json) and replaced by pilot values later.
For each design (subjects x sessions) it simulates the RQ1 data the SAP
analyses, computes the per-subject MAE differences d_s (PPG+PAT - PPG-only)
and d0_s (PPG+PAT - zero-change) exactly as the SAP does, takes a subject-level
CI of their means (CI_METHODS; one of them is the primary method of the run), and
reports how often each reading of SAP section 7 comes out. One set of subject
draws per simulated study is shared by d, d0, every CI level and every bootstrap
method (SAP section 5). SBP and DBP are simulated
apart, so the Holm step of SAP section 6 is not applied: the 95 % and 97.5 %
columns are the per-outcome probabilities before and at Holm's first step. The
P2 statistic of the pilot (median over subjects of the signed M2 change against
the same-session M0 mean) is reported from the first evaluation session.

Per subject s, evaluation session k (2..K) and cuff j (M0, M0, M1, M2):

- true change from the session-1 resting level: day_{s,k} + effect_{s,j}, with
  day ~ N(0, tau_day) per session and effect 0 for M0, M1_s or M2_s for the
  maneuvers (subject-level N(mean, sd));
- reference change = true change + cuff noise N(0, sigma_cuff) minus the
  calibration error of BP0 (mean of two session-1 M0 cuffs, N(0, sigma_cuff/sqrt 2));
- model prediction = b * true change + u_s + v_{s,j} (b: share of the change the
  model tracks, u: subject drift, v: cuff-level error); the two models share
  part of u and v (correlations rho_u, rho_v);
- zero-change predicts 0.
"""

import numpy as np

# The CI formulas live in mean_intervals.py (shared with subject_bootstrap.py);
# CI_METHODS and interval are re-exported here for the runner and the tests.
from software.evaluation.mean_intervals import CI_METHODS, interval  # noqa: F401

CUFFS = ("M0", "M0", "M1", "M2")  # per evaluation session (protocol 6.4)
# SAP section 7 (seven readings since 2026-12-10). A CI inside [-delta, delta] is
# split by its sign: wholly below 0 (a benefit smaller than delta), holding 0, or
# wholly above 0 (a harm smaller than delta). The three together are WITHIN_DELTA,
# the single "equivalent" of the five readings before 2026-12-10, so the shares of
# the earlier runs (R1 of rq1_sensitivity_v3.json, "CI within +-delta") equal the
# within_delta share of this code. "benefit_below_delta" became
# "benefit_delta_uncertain" (same condition).
READINGS = ("benefit_at_delta", "benefit_delta_uncertain", "benefit_within_delta",
            "equivalent", "harm_within_delta", "harm", "inconclusive")
WITHIN_DELTA = ("benefit_within_delta", "equivalent", "harm_within_delta")
# Mean-zero shapes of d_s for the method check (ci_error_rates): the BP model above
# draws normal errors, which favours the Student t interval.
CHECK_DISTRIBUTIONS = ("normal", "t3", "skew_right", "skew_left", "outlier_10pct")


def _correlated(rng, shape, sd_a, sd_b, rho):
    """Two normal arrays with SDs sd_a, sd_b and correlation rho."""
    z1, z2 = rng.standard_normal(shape), rng.standard_normal(shape)
    return sd_a * z1, sd_b * (rho * z1 + np.sqrt(1 - rho ** 2) * z2)


def session_cuffs(m6=None):
    """Cuffs of one evaluation session: CUFFS, plus M6 at the end when ``m6`` is set."""
    return CUFFS + (("M6",) if m6 else ())


def simulate_d(rng, replicates, subjects, sessions, target, models, effect, m6=None,
               repeat=None, extras=False):
    """``(d, d0, delta_sd, reference)``: per-subject d_s and d0_s, shape
    (replicates, subjects), the SD of the reference changes (one value per
    replicate) and the reference changes. Without the options below the draws and
    results are those of configs v1 and v2.

    Options of config v3:

    - ``m6`` ({"m6_mean", "m6_sd", "pat_gain"}): an M6 cuff with a subject-level
      response. ``pat_gain`` False gives PPG+PAT the PPG-only slope b at M6 (PAT
      adds nothing there); default True (same b as at the other cuffs).
    - ``repeat`` ({"phases", "rho"}): the label of each listed phase is the mean
      of two cuffs whose errors correlate rho, so its noise SD is
      sigma_cuff * sqrt((1 + rho) / 2). Predictions are not averaged and the
      plateau has no drift, so this is the best case of repeated cuffs.
    - ``extras`` True appends a dict: d against the latent true change
      (``d_true``), d over the M0-M2 cuffs only (``d_core``) and the mean MAE of
      each model and of zero-change against the cuff.
    """
    cuffs = session_cuffs(m6)
    n_eval = sessions - 1
    shape = (replicates, subjects, n_eval, len(cuffs))
    day = rng.normal(0, target["tau_day"], (replicates, subjects, n_eval, 1))
    m1 = rng.normal(target["m1_mean"], target["m1_sd"], (replicates, subjects, 1, 1))
    m2 = rng.normal(effect["m2_mean"], effect["m2_sd"], (replicates, subjects, 1, 1))
    is_m1 = np.array([c == "M1" for c in cuffs])
    is_m2 = np.array([c == "M2" for c in cuffs])
    is_m6 = np.array([c == "M6" for c in cuffs])
    true = day + np.where(is_m1, m1, 0) + np.where(is_m2, m2, 0)
    if m6:
        m6_s = rng.normal(m6["m6_mean"], m6["m6_sd"], (replicates, subjects, 1, 1))
        true = true + np.where(is_m6, m6_s, 0)
    cal = rng.normal(0, target["sigma_cuff"] / np.sqrt(2), (replicates, subjects, 1, 1))
    noise = rng.normal(0, target["sigma_cuff"], shape)
    if repeat:
        averaged = np.array([c in repeat["phases"] for c in cuffs])
        noise = noise * np.where(averaged, np.sqrt((1 + repeat["rho"]) / 2), 1.0)
    reference = true + noise - cal
    base, added = models["ppg"], models["ppg_pat"]
    u_p, u_a = _correlated(rng, (replicates, subjects, 1, 1), base["sigma_u"],
                           added["sigma_u"], models["rho_u"])
    v_p, v_a = _correlated(rng, shape, base["sigma_v"], added["sigma_v"],
                           models["rho_v"])
    b_added = added["b"]
    if m6 and not m6.get("pat_gain", True):
        b_added = np.where(is_m6, base["b"], added["b"])
    pred_p = base["b"] * true + u_p + v_p
    pred_a = b_added * true + u_a + v_a
    error_p, error_a = pred_p - reference, pred_a - reference
    mae = lambda e: np.abs(e).mean(axis=(2, 3))  # noqa: E731
    mae_a, mae_p, mae_0 = mae(error_a), mae(error_p), mae(-reference)
    d = mae_a - mae_p
    d0 = mae_a - mae_0
    delta_sd = reference.reshape(replicates, -1).std(axis=1, ddof=1)
    if not extras:
        return d, d0, delta_sd, reference
    core = ~is_m6
    more = {"d_true": mae(pred_a - true) - mae(pred_p - true),
            "d_core": mae(error_a[..., core]) - mae(error_p[..., core]),
            "mae_ppg_pat": float(mae_a.mean()), "mae_ppg": float(mae_p.mean()),
            "mae_zero_change": float(mae_0.mean())}
    return d, d0, delta_sd, reference, more


def draw_counts(draws, subjects, rng):
    """How often each subject is drawn in each bootstrap draw: (draws, subjects)."""
    counts = np.zeros((draws, subjects))
    picks = rng.integers(0, subjects, (draws, subjects))
    np.add.at(counts, (np.repeat(np.arange(draws), subjects), picks.ravel()), 1)
    return counts


def bootstrap_ci(values, counts, level):
    """Percentile CI of the mean over subjects (the SAP v1 method)."""
    return interval(values, counts, level, "percentile")


def check_sample(rng, name, shape):
    """Mean-zero, unit-variance draws of d_s with the named shape."""
    if name == "normal":
        return rng.standard_normal(shape)
    if name == "t3":
        return rng.standard_t(3, shape) / np.sqrt(3)
    if name == "skew_right":
        return rng.exponential(1, shape) - 1
    if name == "skew_left":
        return 1 - rng.exponential(1, shape)
    if name == "outlier_10pct":  # one subject in ten has five times the SD
        scale = np.where(rng.random(shape) < 0.1, 5.0, 1.0)
        return rng.standard_normal(shape) * scale / np.sqrt(0.9 + 0.1 * 25)
    raise ValueError(f"Unknown distribution: {name}")


def ci_error_rates(seed, name, subjects, replicates, draws, levels, methods,
                   chunk=2000):
    """Share of CIs that miss a true mean of 0 on each side, per method and level,
    when d_s has the named shape. ``{method: {level: {below, above, undefined,
    width}}}``: ``below``, ``above`` and ``undefined`` are shares of all
    ``replicates`` (a CI that is not defined, an undefined bootstrap-t, lies on
    neither side); ``width`` is the mean width of the defined CIs, NaN when none
    is (2026-12-10; before, an undefined CI made the width NaN and counted as a
    CI on neither side without being reported)."""
    rng = np.random.default_rng(seed)
    totals = {m: {str(level): np.zeros(4) for level in levels} for m in methods}
    done = 0
    while done < replicates:
        size = min(chunk, replicates - done)
        values = check_sample(rng, name, (size, subjects))
        counts = draw_counts(draws, subjects, rng)
        for method in methods:
            for level in levels:
                low, high = interval(values, counts, level, method)
                defined = ~(np.isnan(low) | np.isnan(high))
                totals[method][str(level)] += [
                    np.sum(high < 0), np.sum(low > 0), np.sum(defined),
                    np.sum((high - low)[defined])]
        done += size
    return {m: {level: {"below": float(t[0] / replicates),
                        "above": float(t[1] / replicates),
                        "undefined": float(1 - t[2] / replicates),
                        "width": float(t[3] / t[2]) if t[2] else float("nan")}
                for level, t in by_level.items()}
            for m, by_level in totals.items()}


def defined_widths(low, high):
    """(widths of the defined CIs, share of CIs not defined): a NaN bound marks a CI
    that is not defined, such as an undefined bootstrap-t (2026-12-10)."""
    defined = ~(np.isnan(low) | np.isnan(high))
    return (high - low)[defined], float(np.mean(~defined))


def _mean_or_nan(values):
    return float(np.mean(values)) if len(values) else float("nan")


def reading(low, high, delta):
    """SAP section 7 reading of a CI [low, high] of mean d_s against delta:
    U < -d; U < 0 and L < -d <= U; U < 0 and L >= -d; L <= 0 <= U inside [-d, d];
    L > 0 and U <= d; L > 0 and U > d; the rest (READINGS order). A NaN bound (a CI
    that is not defined, such as an undefined bootstrap-t) reads as inconclusive;
    an infinite one is a bound like any other (2026-12-10)."""
    low, high = np.asarray(low, float), np.asarray(high, float)
    delta = np.asarray(delta, float)
    if not (np.isfinite(delta).all() and (delta > 0).all()):
        raise ValueError("delta must be finite and positive")
    if np.any(low > high):
        raise ValueError("CI lower bound above its upper bound")
    defined = ~(np.isnan(low) | np.isnan(high))
    return np.select(
        [defined & c for c in (
            high < -delta, (high < 0) & (low < -delta), high < 0,
            (low >= -delta) & (low <= 0) & (high <= delta),
            (low > 0) & (high <= delta), low > 0)],
        list(READINGS[:6]), READINGS[6])


def p2_statistic(reference, cuffs=CUFFS, phase="M2"):
    """Median over subjects of the signed change at ``phase`` against the mean of
    the M0 cuffs of the same (first evaluation) session: the P2 statistic of the
    pilot for M2, the same statistic for M6."""
    first = reference[:, :, 0, :]
    m0 = first[:, :, [i for i, c in enumerate(cuffs) if c == "M0"]].mean(axis=2)
    return np.median(first[:, :, cuffs.index(phase)] - m0, axis=1)


def r3_statistic(reference):
    """Median over subjects of each subject's median |reference change| (R3)."""
    flat = np.abs(reference).reshape(reference.shape[0], reference.shape[1], -1)
    return np.median(np.median(flat, axis=2), axis=1)


def run_design(seed, replicates, draws, subjects, sessions, target, models, effect,
               deltas, levels, methods=("percentile",), primary="percentile",
               draw_blocks=1, m6=None, repeat=None, extras=False):
    """One design. ``levels`` holds the full results of the ``primary`` CI method;
    ``ci_methods`` holds the error shares and width of every method in ``methods``.
    The simulated studies are split into ``draw_blocks`` blocks, each with its own
    subject draws (1, as in v1: every study of the design shares one set).
    ``m6``, ``repeat``: options of config v3 (see simulate_d). With either set, or
    ``extras``, the row also reports d against the latent truth, d over M0-M2,
    the MAEs and CI width quantiles."""
    rng = np.random.default_rng(seed)
    v3 = bool(m6 or repeat or extras)
    d, d0, delta_sd, reference, *more = simulate_d(
        rng, replicates, subjects, sessions, target, models, effect, m6, repeat,
        extras=v3)
    cuffs = session_cuffs(m6)
    out = {"subjects": subjects, "sessions": sessions,
           "visits": subjects * sessions,
           "eval_cuffs_per_subject": (sessions - 1) * len(cuffs),
           "mean_d": float(d.mean()), "mean_d0": float(d0.mean()),
           "reference_delta_sd": float(np.median(delta_sd)),
           "r3_median": float(np.median(r3_statistic(reference))),
           "p2_median": float(np.median(p2_statistic(reference, cuffs))),
           "ci_method": primary, "levels": {}, "ci_methods": {}}
    if m6:
        out["p6_median"] = float(np.median(p2_statistic(reference, cuffs, "M6")))
    if more:
        extra = more[0]
        out.update({"mean_d_true": float(extra["d_true"].mean()),
                    "mean_d_core": float(extra["d_core"].mean()),
                    **{k: v for k, v in extra.items() if k.startswith("mae_")}})
    wanted = list(dict.fromkeys((primary, *methods)))
    limits = {(m, level): np.empty((4, replicates)) for m in wanted for level in levels}
    for rows in np.array_split(np.arange(replicates), draw_blocks):
        # One set of draws per block, shared by d, d0, every level and every method.
        counts = draw_counts(draws, subjects, rng)
        for (method, level), store in limits.items():
            store[0, rows], store[1, rows] = interval(d[rows], counts, level, method)
            store[2, rows], store[3, rows] = interval(d0[rows], counts, level, method)
    for method in wanted:
        for level in levels:
            low, high, low0, high0 = limits[method, level]
            widths, undefined = defined_widths(low, high)
            widths0, undefined0 = defined_widths(low0, high0)
            # Shares over all simulated studies: a CI that is not defined concludes
            # nothing; widths over the defined CIs, NaN when none is (2026-12-10).
            block = {"ci_width_mean": _mean_or_nan(widths),
                     "ci_undefined_share": undefined,
                     "ci_d0_undefined_share": undefined0,
                     "p_upper_below_0": float(np.mean(high < 0)),
                     "p_lower_above_0": float(np.mean(low > 0)),
                     "p_upper_below_0_zero_change": float(np.mean(high0 < 0)),
                     "p_main_conclusion": float(np.mean((high < 0) & (high0 < 0)))}
            if v3:
                block["ci_width_q10_q50_q90"] = (
                    [float(q) for q in np.quantile(widths, [0.1, 0.5, 0.9])]
                    if len(widths) else [float("nan")] * 3)
                block["ci_width_d0_mean"] = _mean_or_nan(widths0)
            out["ci_methods"].setdefault(method, {})[str(level)] = dict(block)
            if method != primary:
                continue
            block["readings"], block["within_delta"] = {}, {}
            for delta in deltas:
                labels = reading(low, high, delta)
                block["readings"][str(delta)] = {name: float(np.mean(labels == name))
                                                 for name in READINGS}
                # Share of CIs inside [-delta, delta]: the sum of the WITHIN_DELTA
                # readings (R1 of rq1_sensitivity_v3.json).
                block["within_delta"][str(delta)] = float(
                    np.mean(np.isin(labels, WITHIN_DELTA)))
            out["levels"][str(level)] = block
    return out
