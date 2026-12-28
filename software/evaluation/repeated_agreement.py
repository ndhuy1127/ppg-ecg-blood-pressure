"""Bland-Altman limits of agreement for repeated measurements (SAP v1 section 11).

Each cuff gives one difference e = predicted - reference; a person gives several, and
the true value changes between them. Descriptive only. Added 2026-12-23.

- ``agreement``: Bland and Altman 2007 (doi:10.1080/10543400701329422), the case where
  the true value varies. A one-way random-effects ANOVA by person splits the variance of
  e into a between-person and a within-person part, for unequal numbers of cuffs; a
  negative between-person estimate counts as 0. Limits = bias +/- 1.96 x sqrt(between +
  within). The bias is the equal-weight mean of the persons' mean e, as everywhere in the
  SAP; the paper takes the mean of all cuffs, given as ``bias_pooled_cuffs``.
- The CIs are percentiles of a bootstrap by person: the components are computed again in
  every draw, and a person drawn twice counts as two persons. Too narrow with few people:
  for 15 to 35 persons the CIs of the limits cover 85 to 93 % of simulated samples.
- ``zou_limits``: Zou 2013 (doi:10.1177/0962280211402548), the sensitivity: closed-form
  limits and CIs (MOVER) from the variance of the persons' means and the within-person
  mean square. They cover about 95 % in the same simulation.

Both assume the same within-person variance for everyone, independent differences within
a person, and a number of cuffs that does not depend on the values measured.
"""

import numpy as np
from scipy import stats

# Written 1.96 in the SAP and in both papers: the 95 % limits and the normal quantile of
# Zou's intervals.
Z = 1.96


def person_summary(errors):
    """(cuffs, mean, within sum of squares) per person; ``errors`` holds one sequence
    of differences per person."""
    groups = [np.asarray(e, dtype=float) for e in errors]
    if any(g.ndim != 1 or not g.size or not np.isfinite(g).all() for g in groups):
        raise ValueError("Every person needs at least one finite difference")
    m = np.array([g.size for g in groups], dtype=float)
    if len(groups) < 3 or m.sum() <= len(groups):
        raise ValueError("Limits of agreement need three persons and repeated cuffs")
    return (
        m,
        np.array([g.mean() for g in groups]),
        np.array([((g - g.mean()) ** 2).sum() for g in groups]),
    )


def components(m, mean, ssw, weights):
    """The estimates of each row of ``weights`` (samples, persons), how often each person
    is in the sample: bias, pooled bias, within- and between-person variance (before a
    negative one is set to 0), and the limits. NaN where every person of a sample has one
    cuff, which leaves no within-person variance."""
    persons, cuffs = weights.sum(axis=1), weights @ m
    centre = mean.mean()
    shift = mean - centre
    pooled = weights @ (m * shift) / cuffs
    between_ss = np.maximum(weights @ (m * shift**2) - cuffs * pooled**2, 0.0)
    with np.errstate(divide="ignore", invalid="ignore"):
        within = np.where(cuffs > persons, weights @ ssw / (cuffs - persons), np.nan)
    divisor = (cuffs**2 - weights @ m**2) / ((persons - 1) * cuffs)
    between = (between_ss / (persons - 1) - within) / divisor
    bias = centre + weights @ shift / persons
    half = Z * np.sqrt(np.maximum(between, 0.0) + within)
    return {
        "bias": bias,
        "pooled": centre + pooled,
        "within": within,
        "between": between,
        "loa_low": bias - half,
        "loa_high": bias + half,
    }


def zou_limits(errors):
    """Limits and 95 % CIs of Zou 2013. The variance of one difference is the variance
    of the persons' means plus (1 - 1 / harmonic mean of the cuffs) x the within-person
    mean square; the two parts have chi-square limits on n - 1 and N - n degrees of
    freedom, joined by MOVER, first for the total variance, then for bias +/- 1.96 SD."""
    m, mean, ssw = person_summary(errors)
    n, cuffs = len(m), m.sum()
    of_means = mean.var(ddof=1)
    rest = (1 - (1 / m).mean()) * ssw.sum() / (cuffs - n)
    total = of_means + rest
    parts = ((of_means, n - 1), (rest, cuffs - n))
    low = total - np.hypot(
        *(v * (1 - df / stats.chi2.ppf(0.975, df)) for v, df in parts)
    )
    high = total + np.hypot(
        *(v * (df / stats.chi2.ppf(0.025, df) - 1) for v, df in parts)
    )
    sd, bias = np.sqrt(total), mean.mean()
    outer = Z * np.sqrt(of_means / n + (np.sqrt(high) - sd) ** 2)
    inner = Z * np.sqrt(of_means / n + (sd - np.sqrt(low)) ** 2)
    limits = (bias - Z * sd, bias + Z * sd)
    return {
        "sd": float(sd),
        "loa_low": float(limits[0]),
        "loa_high": float(limits[1]),
        "ci_95": {
            "loa_low": [float(limits[0] - outer), float(limits[0] + inner)],
            "loa_high": [float(limits[1] - inner), float(limits[1] + outer)],
        },
    }


def agreement(errors, counts):
    """Bias, variance components and limits of agreement of ``errors`` (one sequence per
    person), their bootstrap CIs over ``counts`` (draws, persons) and Zou's limits."""
    m, mean, ssw = person_summary(errors)
    point = {
        k: float(v[0])
        for k, v in components(m, mean, ssw, np.ones((1, len(m)))).items()
    }
    drawn = components(m, mean, ssw, np.asarray(counts, dtype=float))
    defined = np.isfinite(drawn["within"])
    if not defined.any():
        raise ValueError("No bootstrap draw has a person with repeated cuffs")
    between = max(point["between"], 0.0)
    return {
        "n_subjects": len(m),
        "n_cuffs": int(m.sum()),
        "bias": point["bias"],
        "bias_pooled_cuffs": point["pooled"],
        "within_variance": point["within"],
        "between_variance": between,
        "between_set_to_zero": point["between"] < 0,
        "sd": float(np.sqrt(between + point["within"])),
        "loa_low": point["loa_low"],
        "loa_high": point["loa_high"],
        # The bias exists in every draw, the limits only in the defined ones.
        "ci_95": {
            k: [float(q) for q in np.nanquantile(drawn[k], (0.025, 0.975))]
            for k in ("bias", "loa_low", "loa_high")
        },
        "draws": len(defined),
        "undefined_draws": int((~defined).sum()),
        "share_of_draws_between_set_to_zero": float(
            (drawn["between"][defined] < 0).mean()
        ),
        "zou": zou_limits(errors),
    }
