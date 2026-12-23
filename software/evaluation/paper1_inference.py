"""Per-subject MAE, training weights, one-sided p-values and the decision rule of
paper 1 (SAP paper 1 sections 4.1, 6, 7 and 8).

Pure code on arrays: no file, no label column is opened here. Rows are scored
rows (a later-visit window with its cuff label); ``subject`` and ``day`` give the
subject and the day of each row (Aurora-BP has one return visit, so one day per
subject; CAS-BP has D+7, D+14, D+21).

- ``subject_mae``: MAE_s in three steps, mean |e| over the rows of a day, then
  the mean over the days of the subject, so every subject and every day of a
  subject weigh the same (SAP paper 1 section 4.1). ``bp_metrics.evaluate_bp``
  averages |e| straight over the rows of a subject, which weighs a day by its
  number of rows.
- ``row_weights``: the training weights of section 6, built the same way: each
  subject sums to 1, split equally over its days, then over the rows of a day.
- ``bootstrap_counts``: the one set of person draws for n people (section 7).
- ``is_degenerate``: samples of d_s from which nothing is inferred (section 7).
- ``one_sided_p``: p for H0: theta >= 0 against H1: theta < 0, the larger of the
  Student t and the bootstrap-t p (section 7); a degenerate sample gives p = 1.
  ``one_sided_tests`` does several samples of the same people in one pass over the
  bootstrap draws (2026-12-23, for the simulation of section 7).
- ``intersection_union`` and ``holm_two``: the decision rule of section 8.
"""

from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from scipy import stats

from software.evaluation.mean_intervals import studentized_draws
from software.evaluation.rq1_sensitivity import draw_counts


def _groups(subject, day):
    subject = np.asarray(subject)
    day = np.asarray(day)
    if subject.shape != day.shape or subject.ndim != 1:
        raise ValueError("subject and day must be 1-D arrays of the same length")
    subjects, subject_index = np.unique(subject, return_inverse=True)
    pairs = np.stack([subject_index, np.unique(day, return_inverse=True)[1]], axis=1)
    days, day_index = np.unique(pairs, axis=0, return_inverse=True)
    return subjects, subject_index, days[:, 0], day_index.reshape(-1)


def _group_means(values, group):
    """Mean over the rows of each group; ``group`` is sorted, 0, 1, 2, ..."""
    starts = np.flatnonzero(np.diff(group, prepend=-1))
    return (np.add.reduceat(values, starts, axis=0).T / np.bincount(group)).T


def subject_mae(error, subject, day):
    """(subjects, mae): MAE_s per subject, rows -> days -> subject.

    ``error`` is prediction minus reference of each row, ``(rows,)`` or
    ``(rows, columns)`` with ``mae`` ``(subjects, columns)``; a NaN error is a
    programming error here (rows that cannot be scored are dropped before), so it
    raises. Subjects come out sorted as ``numpy.unique`` sorts them.
    """
    error = np.asarray(error, dtype=float)
    subjects, _, day_subject, day_index = _groups(subject, day)
    if error.ndim not in (1, 2) or error.shape[:1] != day_index.shape:
        raise ValueError("error must have one value per row (and column)")
    if not np.isfinite(error).all():
        raise ValueError("error has a non-finite value; drop unscored rows first")
    order = np.argsort(day_index, kind="stable")
    day_mae = _group_means(np.abs(error)[order], day_index[order])
    return subjects, _group_means(day_mae, day_subject)


def row_weights(subject, day):
    """Training weight of each row: 1 per subject, equal over its days, equal over
    the rows of a day. The weights sum to the number of subjects (SAP paper 1
    section 6 fixes this scale because it changes the meaning of the ridge alpha).
    """
    subjects, _, day_subject, day_index = _groups(subject, day)
    day_rows = np.bincount(day_index)
    subject_days = np.bincount(day_subject, minlength=subjects.size)
    return 1.0 / (subject_days[day_subject[day_index]] * day_rows[day_index])


@lru_cache(maxsize=1)
def bootstrap_counts(n, draws, seed):
    """(draws, n) times each of n people, sorted by id, is drawn (section 7). Every
    comparison on the same people shares them; the analysis and the simulation of the
    type I error take them from here."""
    return draw_counts(draws, n, np.random.Generator(np.random.PCG64(seed)))


# t and t* of the same value come out of two computations and can differ in the last
# digit; so close, they are a tie, which counts as t* <= t (SAP section 7).
T_TIE = 1e-9


def is_degenerate(values):
    """Whether nothing is inferred from a sample of d_s (SAP section 7): fewer than
    three people (the bootstrap-t of two is not defined), all values equal, or SE 0.

    "All values equal" is read from the values, not from the computed SE: ten values
    of -0.1 have a mean that rounds off -0.1, so their SE comes out near 1e-18 instead
    of 0 and t near -1e16 (the rounding that ``mean_intervals.constant_draws`` handles
    for the draws; fixed 2026-12-13).
    """
    return (
        len(values) < 3
        or values.min() == values.max()
        or not values.std(ddof=1) > 0
    )


@dataclass(frozen=True)
class OneSidedTest:
    """One-sided test of H0: mean >= 0 on per-subject differences d_s."""

    n: int
    mean: float
    se: float
    t: float
    p_t: float
    p_bt: float
    p: float
    status: str  # "ok" or "degenerate"


def one_sided_p(values, counts):
    """One-sided p of H0: mean >= 0 against H1: mean < 0 (SAP paper 1 section 7).

    ``values`` (subjects,) are the d_s; ``counts`` (draws, subjects) how often each
    subject is drawn in each bootstrap draw (the same draws as the CI).

    - p_t = F_t(t; n - 1) with t = mean / SE;
    - p_bt = (1 + #{t*_b <= t}) / (B + 1), t*_b from ``studentized_draws``, which
      gives a draw of SE 0 the sign of its shift at the largest |t*| of the other
      draws, the rule of the CI; t*_b within ``T_TIE`` of t is a tie;
    - p = max(p_t, p_bt).

    A sample that ``is_degenerate``, or whose bootstrap-t is not defined, has status
    "degenerate", p = 1 so that Holm can still run, and the reading by delta is
    "inconclusive".
    """
    return one_sided_tests(np.asarray(values, dtype=float).reshape(1, -1), counts)[0]


def one_sided_tests(samples, counts):
    """``one_sided_p`` of every row of ``samples`` (samples, subjects)."""
    samples = np.asarray(samples, dtype=float)
    counts = np.asarray(counts)
    n = samples.shape[1]
    if counts.ndim != 2 or counts.shape[1] != n:
        raise ValueError("counts must be (draws, subjects) with one column per value")
    nan = float("nan")
    if n < 2:
        means = [float(row.mean()) if n else nan for row in samples]
        return [
            OneSidedTest(n, m, nan, nan, 1.0, 1.0, 1.0, "degenerate") for m in means
        ]
    t_draw, undefined = studentized_draws(samples, counts)
    tests = []
    for values, drawn, no_bootstrap in zip(samples, t_draw, undefined):
        mean = float(values.mean())
        se = float(values.std(ddof=1) / np.sqrt(n))
        if is_degenerate(values) or no_bootstrap:
            tests.append(OneSidedTest(n, mean, se, nan, 1.0, 1.0, 1.0, "degenerate"))
            continue
        t = mean / se
        p_t = float(stats.t.cdf(t, n - 1))
        limit = t + T_TIE * max(1.0, abs(t))
        p_bt = float((1 + np.count_nonzero(drawn <= limit)) / (drawn.size + 1))
        tests.append(
            OneSidedTest(n, mean, se, float(t), p_t, p_bt, max(p_t, p_bt), "ok")
        )
    return tests


def intersection_union(p_ppg, p_zero):
    """p of the claim for one output: ΔPAT beats both PPG and zero-change."""
    return max(p_ppg, p_zero)


def holm_two(p_sbp, p_dbp, alpha=0.025):
    """Holm over SBP and DBP at one-sided level ``alpha``: the smaller p must be
    <= alpha / 2, then the other is judged at alpha. Returns {"sbp": bool,
    "dbp": bool}. Ties go to SBP first; the outcome does not depend on it."""
    order = sorted((("sbp", p_sbp), ("dbp", p_dbp)), key=lambda item: item[1])
    claimed = {"sbp": False, "dbp": False}
    if order[0][1] <= alpha / 2:
        claimed[order[0][0]] = True
        claimed[order[1][0]] = order[1][1] <= alpha
    return claimed
