"""Folds, models and cross-fitting of paper 1 (SAP paper 1 sections 3.1, 4.1, 6).

Pure code on arrays: no file is opened here, and the caller passes only rows of
one dataset (``check_single_source``: the two DUAs forbid combining Aurora-BP and
CAS-BP, so a run that holds both is refused).

- ``outer_folds`` / ``inner_folds``: every subject id outside the development
  group, before any filtering, sorted by Unicode code point, permuted with
  ``numpy.random.Generator(PCG64(seed))``; position i goes to fold i mod 5. The
  inner folds of outer fold k split the people of the other four outer folds
  (before filtering) with seed_inner + k.
- ``fit_ridge`` / ``predict_ridge``: ridge with an unpenalised intercept; inputs
  z-scored with the unweighted mean and SD (ddof 0) of the training rows; a
  column with SD 0 is set to 0; rows weighted by ``paper1_inference.row_weights``.
- ``fit_pat_only`` / ``predict_pat_only``: delta BP = beta x Δ(1/PAT²), no
  intercept, input divided by its SD only (so Δ = 0 predicts 0).
- ``cross_fit``: out-of-fold predictions; alpha chosen per outer fold on the 13
  grid values by the per-subject MAE of section 4.1 on the inner out-of-fold
  predictions, ties (up to rounding) to the larger alpha. An inner fold is usable when its
  training set has at least N_train subjects and its held-out part has a scored
  subject; an outer fold needs a training set of N_train subjects and all five
  inner folds usable, else its subjects are "not estimable" (no prediction).
"""

from dataclasses import dataclass

import numpy as np

from software.evaluation.paper1_inference import row_weights, subject_mae

FOLDS = 5
N_TRAIN = 20
ALPHA_GRID = tuple(10.0 ** (k / 2) for k in range(-6, 7))  # 10^-3 ... 10^3, 13 values
ALPHA_TIE_TOLERANCE = 1e-12  # relative to max(1, smallest MAE)


def check_single_source(source):
    """Refuse rows of more than one dataset in one run (DUAs of both datasets)."""
    values = set(np.asarray(source, dtype=object).tolist())
    if len(values) != 1:
        raise ValueError(f"one run must hold one dataset, got {sorted(map(str, values))}")
    return values.pop()


def _permuted(ids, seed):
    ordered = sorted({str(i) for i in ids})
    rng = np.random.Generator(np.random.PCG64(seed))
    return [ordered[i] for i in rng.permutation(len(ordered))]


def outer_folds(subject_ids, seed_outer, folds=FOLDS):
    """{subject id: outer fold 0..folds-1} over every id given (before filtering)."""
    return {sid: i % folds for i, sid in enumerate(_permuted(subject_ids, seed_outer))}


def inner_folds(outer, k, seed_inner, folds=FOLDS):
    """{subject id: inner fold} for the people of the outer folds other than k."""
    others = [sid for sid, fold in outer.items() if fold != k]
    return {sid: i % folds for i, sid in enumerate(_permuted(others, seed_inner + k))}


@dataclass(frozen=True)
class RidgeFit:
    mean: np.ndarray
    scale: np.ndarray  # SD of each column; 0 marks a constant column
    intercept: float
    coef: np.ndarray


def _standardise(x, mean, scale):
    with np.errstate(divide="ignore", invalid="ignore"):
        z = np.where(scale > 0, (x - mean) / np.where(scale > 0, scale, 1.0), 0.0)
    return z


def fit_ridge(x, y, weight, alpha):
    """Weighted ridge, unpenalised intercept, z-scored inputs (train rows)."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    weight = np.asarray(weight, dtype=float)
    mean = x.mean(axis=0)
    # A constant column has SD 0 in exact arithmetic but std() can return ~1e-17
    # when its value is not representable (0.1, 0.3); test max == min instead.
    scale = np.where(np.ptp(x, axis=0) == 0, 0.0, x.std(axis=0, ddof=0))
    z = _standardise(x, mean, scale)
    design = np.column_stack([np.ones(len(z)), z])
    penalty = np.diag([0.0] + [float(alpha)] * z.shape[1])
    lhs = design.T @ (design * weight[:, None]) + penalty
    rhs = design.T @ (weight * y)
    solution = np.linalg.lstsq(lhs, rhs, rcond=None)[0]
    return RidgeFit(mean, scale, float(solution[0]), solution[1:])


def predict_ridge(fit, x):
    return fit.intercept + _standardise(np.asarray(x, dtype=float), fit.mean, fit.scale) @ fit.coef


@dataclass(frozen=True)
class PatOnlyFit:
    scale: float
    beta: float


def fit_pat_only(x, y, weight, alpha):
    """ΔBP = beta x Δ(1/PAT²) / SD, no intercept, no centring."""
    x = np.asarray(x, dtype=float).reshape(-1)
    y = np.asarray(y, dtype=float)
    weight = np.asarray(weight, dtype=float)
    scale = 0.0 if np.ptp(x) == 0 else float(x.std(ddof=0))
    if not scale > 0:
        return PatOnlyFit(0.0, 0.0)
    z = x / scale
    return PatOnlyFit(scale, float((weight * z * y).sum() / ((weight * z * z).sum() + alpha)))


def predict_pat_only(fit, x):
    x = np.asarray(x, dtype=float).reshape(-1)
    if not fit.scale > 0:
        return np.zeros_like(x)
    return fit.beta * x / fit.scale


MODELS = {"ridge": (fit_ridge, predict_ridge), "pat_only": (fit_pat_only, predict_pat_only)}


@dataclass(frozen=True)
class CrossFit:
    prediction: np.ndarray  # one per row, NaN where not estimable
    alpha: dict  # outer fold -> chosen alpha (None when not estimable)
    not_estimable: tuple  # outer folds without prediction, with the reason
    unusable_inner: dict  # outer fold -> inner folds that did not count


def _fit_predict(model, x, y, subject, day, train, test, alpha):
    fit, predict = MODELS[model]
    weight = row_weights(subject[train], day[train])
    return predict(fit(x[train], y[train], weight, alpha), x[test])


def cross_fit(x, y, subject, day, outer, seed_inner, model="ridge",
              n_train=N_TRAIN, alphas=ALPHA_GRID):
    """Out-of-fold predictions of one model over the scored rows given.

    ``x`` (rows, columns) and ``y`` (rows,) are the training/scoring rows of one
    dataset (later-visit rows of eligible subjects; the baseline is not a row);
    ``outer`` comes from ``outer_folds`` over every id before filtering. Rows
    whose subject is not in ``outer`` raise (the folds must come first).
    """
    x = np.asarray(x, dtype=float)
    if x.ndim == 1:
        x = x[:, None]
    y = np.asarray(y, dtype=float)
    subject = np.asarray(subject).astype(str)
    day = np.asarray(day)
    missing = sorted(set(subject) - set(outer))
    if missing:
        raise ValueError(f"{len(missing)} scored subjects have no outer fold")
    fold_of_row = np.array([outer[s] for s in subject])
    prediction = np.full(len(y), np.nan)
    chosen, not_estimable, unusable = {}, [], {}
    for k in range(FOLDS):
        test = fold_of_row == k
        train = ~test
        if not test.any():
            chosen[k] = None
            not_estimable.append((k, "no scored subject"))
            continue
        if len(set(subject[train])) < n_train:
            chosen[k] = None
            not_estimable.append((k, "training set below N_train"))
            continue
        inner = inner_folds(outer, k, seed_inner)
        inner_of_row = np.array([inner.get(s, -1) for s in subject])
        usable = []
        for j in range(FOLDS):
            held = train & (inner_of_row == j)
            fit_rows = train & (inner_of_row != j)
            if held.any() and len(set(subject[fit_rows])) >= n_train:
                usable.append(j)
        unusable[k] = [j for j in range(FOLDS) if j not in usable]
        if len(usable) < FOLDS:
            chosen[k] = None
            not_estimable.append((k, "fewer than five usable inner folds"))
            continue
        scores = []
        for alpha in alphas:
            inner_pred = np.full(len(y), np.nan)
            for j in usable:
                held = train & (inner_of_row == j)
                fit_rows = train & (inner_of_row != j)
                inner_pred[held] = _fit_predict(model, x, y, subject, day, fit_rows, held, alpha)
            rows = train
            _, mae = subject_mae(inner_pred[rows] - y[rows], subject[rows], day[rows])
            scores.append(mae.mean())
        # Ties go to the larger alpha. Scores equal in exact arithmetic can differ
        # by rounding (a constant input fits the same intercept at every alpha),
        # so a tie is within 1e-12 of the best, relative (2026-12-13).
        best = min(scores)
        tolerance = ALPHA_TIE_TOLERANCE * max(1.0, abs(best))
        alpha = max(a for a, s in zip(alphas, scores) if s - best <= tolerance)
        chosen[k] = alpha
        prediction[test] = _fit_predict(model, x, y, subject, day, train, test, alpha)
    return CrossFit(prediction, chosen, tuple(not_estimable), unusable)
