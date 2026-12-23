"""Confidence intervals of a mean over subjects (SAP v1 section 5).

Shared by the RQ1 sensitivity simulation (software/evaluation/rq1_sensitivity.py)
and the analysis bootstrap (software/evaluation/subject_bootstrap.py), so both use
the same formulas. Moved here from rq1_sensitivity.py on 2026-11-11 without
changing them.

``values`` is (replicates, subjects): one value per subject, for example
d_s = MAE_s(model) - MAE_s(reference). ``counts`` is (draws, subjects): how often
each subject is drawn in each bootstrap draw; every bootstrap method uses the
same draws.
"""

import numpy as np
from scipy import stats

# "percentile" is the SAP v1 method of 2026-11-07; the others were added on
# 2026-11-10 after the simulated null scenarios showed it under-covers at 15-35
# subjects (share of CIs below 0 about 3.7 % against a nominal 2.5 %).
CI_METHODS = ("percentile", "bca", "bootstrap_t", "student_t", "t_envelope")


def row_quantile(ordered, prob):
    """Linearly interpolated quantile of each row of ``ordered`` (sorted along
    axis 1) at that row's own probability."""
    position = np.clip(prob, 0, 1) * (ordered.shape[1] - 1)
    lower = np.floor(position).astype(int)
    upper = np.minimum(lower + 1, ordered.shape[1] - 1)
    weight = position - lower
    rows = np.arange(ordered.shape[0])
    return ordered[rows, lower] * (1 - weight) + ordered[rows, upper] * weight


def constant_draws(values, counts):
    """(mask, value) of the bootstrap draws whose drawn subjects all hold one value:
    a (replicates, draws) mask and that value (NaN elsewhere). Found from the values
    with a positive count, not from a variance, which rounding leaves slightly above
    0 for such a draw (a mean of 0.1 drawn three times is 0.1 * 3 / 3, one rounding
    off 0.1), giving a huge t (2026-12-10)."""
    support = counts > 0
    single = support.sum(axis=1) == 1
    constant = np.repeat(single[None, :], values.shape[0], axis=0)
    common = np.where(constant, values[:, support.argmax(axis=1)], np.nan)
    tied = (np.diff(np.sort(values, axis=1), axis=1) == 0).any(axis=1)
    for row in np.flatnonzero(tied):
        drawn = np.where(support, values[row], np.nan)
        low, high = np.nanmin(drawn, axis=1), np.nanmax(drawn, axis=1)
        constant[row] = low == high
        common[row] = np.where(low == high, low, np.nan)
    return constant, common


def draw_variances(values, counts, constant):
    """(replicates, draws) sample variance (ddof 1) of each bootstrap draw, 0 for
    the draws of one value (``constant``, from ``constant_draws``). One pass on the
    deviations to the sample mean (both weighted means of the pass are taken on
    the deviations, not on the values: a mean taken on values near 8 rounds at
    eps x 8, which values 8 + [0, 2, 8] x 2**-49 turn into a variance 2.6 times
    too large). Where that pass keeps under sqrt(eps) of the draw's mean square,
    its rounding may be the whole result, so the draw is done again on its own
    values minus one of them, exact for values close together: values 0, 0 and
    1e-10 drawn among values up to 10 have variance 3.3e-21, which the one pass
    loses in the rounding of squares near 11 (2026-12-10)."""
    subjects = values.shape[1]
    deviation = values - values.mean(axis=1, keepdims=True)
    centred = deviation @ counts.T / subjects
    squares = (deviation ** 2) @ counts.T / subjects
    second = np.maximum(squares - centred ** 2, 0)
    close = ~constant & (second <= np.sqrt(np.finfo(float).eps) * squares)
    for row, draw in zip(*np.nonzero(close)):
        own = values[row] - values[row, counts[draw].argmax()]
        own = own - own @ counts[draw] / subjects
        second[row, draw] = (own ** 2) @ counts[draw] / subjects
    return np.where(constant, 0.0, second * subjects / (subjects - 1))


def studentized_draws(values, counts):
    """(t_draw, undefined) of the bootstrap-t: t_draw (replicates, draws) is each
    draw's shift from the sample mean divided by its own standard error, and
    ``undefined`` (replicates,) marks the replicates whose bootstrap-t distribution
    is not defined. Shared by ``interval`` and the one-sided p-value of paper 1
    (``paper1_inference.one_sided_p``), so both treat a draw of SE 0 alike.
    Moved out of ``interval`` on 2026-12-13 without changing it."""
    subjects = values.shape[1]
    mean = values.mean(axis=1)
    # The shift of each draw from the sample mean, summed on the deviations as
    # in ``draw_variances``: from the means of the values it carries their
    # rounding, eps x |value|, which a draw of small SE turns into a large
    # error of t (2026-12-10).
    centred = (values - mean[:, None]) @ counts.T / subjects
    # A draw that takes everybody once is the sample itself, with a shift of 0 that
    # rounding can leave near 1e-16; with two subjects that is every draw not of one
    # value, and the rule for an undefined bootstrap-t below needs the 0 (2026-12-24).
    centred = np.where(counts.min(axis=1) > 0, 0.0, centred)
    # A draw of one value has SE 0 by ``constant_draws`` (2026-12-10).
    constant, common = constant_draws(values, counts)
    se_draw = np.sqrt(draw_variances(values, counts, constant) / subjects)
    degenerate = ~(se_draw > 0)
    with np.errstate(divide="ignore", invalid="ignore"):
        t_draw = np.where(degenerate, 0.0, centred / se_draw)
    # A draw with SE 0 away from the sample mean has an unbounded t of the sign
    # of its shift: it takes that sign at the largest |t| of the replicate's
    # other draws, so it stays in its tail (before 2026-12-10 it counted as
    # t = 0, which thinned the tails). A draw at the mean, up to the rounding of
    # the mean (subjects x eps x the largest |value|), stays 0. A sample of
    # equal values (se 0) gives [mean, mean].
    extreme = np.abs(t_draw).max(axis=1, keepdims=True)
    shift = np.where(constant, common - mean[:, None], centred)
    rounding = (subjects * np.finfo(float).eps
                * np.abs(values).max(axis=1, keepdims=True))
    side = np.where(np.abs(shift) > rounding, np.sign(shift), 0.0)
    t_draw = np.where(degenerate, side * extreme, t_draw)
    # No t* other than 0 to stand for such a draw (two subjects: every draw not
    # of one value sits at the mean): the bootstrap-t distribution is not
    # defined, nor the CI, which is NaN and reads as inconclusive (2026-12-10).
    undefined = (extreme[:, 0] == 0) & (degenerate & (side != 0)).any(axis=1)
    return t_draw, undefined


def interval(values, counts, level, method="percentile"):
    """Two-sided CI of the mean over subjects (axis 1); ``values`` (replicates,
    subjects) -> (low, high) arrays. Every bootstrap method uses the same subject
    draws ``counts`` (draws, subjects).

    - percentile: quantiles of the resampled means;
    - bca: bias-corrected and accelerated, acceleration from the jackknife;
    - bootstrap_t: studentised, each draw divided by its own standard error;
    - student_t: mean +/- t(n-1) * SD / sqrt(n), no resampling;
    - t_envelope: the wider limit on each side of bootstrap_t and student_t, so
      it lies below 0 only when both do (student_t is the more liberal one when
      d_s is skewed, bootstrap_t when it has heavy tails).
    """
    if method not in CI_METHODS:
        raise ValueError(f"Unknown CI method: {method}")
    if method == "t_envelope":
        low_b, high_b = interval(values, counts, level, "bootstrap_t")
        low_t, high_t = interval(values, counts, level, "student_t")
        return np.minimum(low_b, low_t), np.maximum(high_b, high_t)
    subjects = values.shape[1]
    alpha = 1 - level
    mean = values.mean(axis=1)
    se = values.std(axis=1, ddof=1) / np.sqrt(subjects)
    if method == "student_t":
        half = stats.t.ppf(1 - alpha / 2, subjects - 1) * se
        return mean - half, mean + half
    means = values @ counts.T / subjects  # (replicates, draws)
    if method == "percentile":
        return (np.quantile(means, alpha / 2, axis=1),
                np.quantile(means, 1 - alpha / 2, axis=1))
    centred = means - mean[:, None]
    if method == "bootstrap_t":
        t_draw, undefined = studentized_draws(values, counts)
        low = mean - np.quantile(t_draw, 1 - alpha / 2, axis=1) * se
        high = mean - np.quantile(t_draw, alpha / 2, axis=1) * se
        return np.where(undefined, np.nan, low), np.where(undefined, np.nan, high)
    draws = means.shape[1]
    below = (centred < 0).mean(axis=1) + 0.5 * (centred == 0).mean(axis=1)
    bias = stats.norm.ppf(np.clip(below, 0.5 / draws, 1 - 0.5 / draws))
    deviation = values - mean[:, None]
    spread = (deviation ** 2).sum(axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        accel = np.where(spread > 0,
                         (deviation ** 3).sum(axis=1) / (6 * spread ** 1.5), 0.0)
    ordered = np.sort(means, axis=1)
    limits = []
    for z in (stats.norm.ppf(alpha / 2), stats.norm.ppf(1 - alpha / 2)):
        shifted = bias + z
        denominator = 1 - accel * shifted
        with np.errstate(divide="ignore", invalid="ignore"):
            prob = stats.norm.cdf(bias + shifted / denominator)
        # At or past the pole of the BCa map (a strongly skewed sample far in the
        # tail) the limit is the end of the bootstrap distribution on the side of
        # ``shifted``, not the other end the formula jumps to (2026-12-10).
        prob = np.where(denominator > 0, prob, (shifted > 0).astype(float))
        limits.append(row_quantile(ordered, prob))
    return limits[0], limits[1]
