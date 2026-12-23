"""Folds, models and cross-fitting of paper 1 (SAP paper 1 sections 3.1, 4.1, 6).

Pure code on arrays: no file is opened here, and the caller passes only rows of
one dataset (``check_single_source``: the two DUAs forbid combining Aurora-BP and
CAS-BP, so a run that holds both is refused).

- ``outer_folds`` / ``inner_folds``: every subject id outside the development
  group, before any filtering, sorted by Unicode code point, permuted with
  ``numpy.random.Generator(PCG64(seed))``; position i goes to fold i mod 5. The
  inner folds of outer fold k split the people of the other four outer folds
  (before filtering) with seed_inner + k.
- ``ridge_path``: ridge with an unpenalised intercept; inputs z-scored with the
  unweighted mean and SD (ddof 0) of the training rows; a column with SD 0 is set
  to 0; rows weighted by ``paper1_inference.row_weights``.
- ``pat_only_path``: delta BP = beta x Δ(1/PAT²), no intercept, input divided by
  its SD only (so Δ = 0 predicts 0).
- ``plan_folds``: which rows every fit trains on and predicts. An inner fold is
  usable when its training set has at least N_train subjects and its held-out part
  has a scored subject; an outer fold needs a training set of N_train subjects and
  all five inner folds usable, else its subjects are "not estimable".
- ``cross_fit``: out-of-fold predictions; alpha chosen per outer fold on the 13
  grid values by the per-subject MAE of section 4.1 on the inner out-of-fold
  predictions, ties (up to rounding) to the larger alpha.
- ``cross_fit_xgboost``: endpoint 7, fixed parameters on the same outer folds, rows
  and weights.

A path holds the fits of one training set at every alpha and for every outcome
column, from one eigendecomposition. The simulation of section 7 needs thousands of
runs of this very code, so ``cross_fit`` takes many outcome columns at once
(2026-12-23; the results are those of one fit per alpha and column).
"""

from dataclasses import dataclass

import numpy as np

from software.evaluation.paper1_inference import row_weights

FOLDS = 5
N_TRAIN = 20
ALPHA_GRID = tuple(10.0 ** (k / 2) for k in range(-6, 7))  # 10^-3 ... 10^3, 13 values
ALPHA_TIE_TOLERANCE = 1e-12  # relative to max(1, smallest MAE)


def check_single_source(source):
    """Refuse rows of more than one dataset in one run (DUAs of both datasets)."""
    values = set(np.asarray(source, dtype=object).tolist())
    if len(values) != 1:
        raise ValueError(
            f"one run must hold one dataset, got {sorted(map(str, values))}"
        )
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


def column_sd(x):
    """Unweighted SD (ddof 0) of each column, exactly 0 for a constant one."""
    # A constant column has SD 0 in exact arithmetic but std() can return ~1e-17
    # when its value is not representable (0.1, 0.3); test max == min instead.
    return np.where(np.ptp(x, axis=0) == 0, 0.0, x.std(axis=0, ddof=0))


@dataclass(frozen=True)
class LinearPath:
    """The fits of one training set at every alpha, one column per outcome.

    A constant input takes no part: the arrays after ``scale`` hold the others only,
    so a model with a constant input predicts to the last bit what the model without
    it does, and their difference is 0 and not rounding noise. ``alpha`` below is one
    number, one per outcome ``(outcomes,)``, or a grid ``(alphas, 1, 1)`` that puts an
    axis for the alphas in front of the result.
    """

    mean: np.ndarray
    scale: np.ndarray  # SD of each input; 0 marks a constant one
    centre: np.ndarray  # weighted mean of the z-scores; 0 without an intercept
    offset: np.ndarray  # weighted mean of each outcome; 0 without an intercept
    eigenvalues: np.ndarray
    vectors: np.ndarray
    projected: np.ndarray  # (inputs, outcomes)

    def coef(self, alpha):
        """(inputs, outcomes) coefficients of the z-scores."""
        return self.vectors @ (self.projected / (self.eigenvalues[:, None] + alpha))

    def intercept(self, alpha):
        """(outcomes,) prediction at the training mean of every input."""
        return self.offset - self.centre @ self.coef(alpha)

    def predict(self, x, alpha):
        """(rows, outcomes) predictions."""
        z = _z_scores(np.asarray(x, dtype=float), self.mean, self.scale)
        return self.offset + (z - self.centre) @ self.coef(alpha)


def _z_scores(x, mean, scale):
    """z-scores of the inputs that are not constant."""
    varies = scale > 0
    return (x[:, varies] - mean[varies]) / scale[varies]


def ridge_path(x, y, weight):
    """Weighted ridge, unpenalised intercept, z-scored inputs (train rows)."""
    mean, scale = x.mean(axis=0), column_sd(x)
    z = _z_scores(x, mean, scale)
    total = weight.sum()
    centre, offset = weight @ z / total, weight @ y / total
    weighted = (z - centre) * weight[:, None]
    eigenvalues, vectors = np.linalg.eigh(weighted.T @ (z - centre))
    projected = vectors.T @ (weighted.T @ (y - offset))
    return LinearPath(mean, scale, centre, offset, eigenvalues, vectors, projected)


def pat_only_path(x, y, weight):
    """ΔBP = beta x Δ(1/PAT²) / SD, no intercept, no centring."""
    if x.shape[1] != 1:
        raise ValueError("the PAT-only model has one input, the change of 1/PAT²")
    zero, scale = np.zeros(1), column_sd(x)
    z = _z_scores(x, zero, scale)
    weighted = z * weight[:, None]
    return LinearPath(
        zero,
        scale,
        np.zeros(z.shape[1]),
        np.zeros(y.shape[1]),
        (weighted * z).sum(axis=0),
        np.eye(z.shape[1]),
        weighted.T @ y,
    )


MODELS = {"ridge": ridge_path, "pat_only": pat_only_path}


@dataclass(frozen=True)
class FoldPlan:
    """The rows of every fit of one nested cross-validation."""

    splits: dict  # estimable outer fold -> (train, test, ((fit, held), ...)) row masks
    not_estimable: tuple  # outer folds without prediction, with the reason
    unusable_inner: dict  # outer fold -> inner folds that did not count

    @property
    def n_predicted(self):
        """Rows that get a prediction."""
        return int(sum(test.sum() for _, test, _ in self.splits.values()))


def plan_folds(subject, outer, seed_inner, n_train=N_TRAIN):
    """``FoldPlan`` of the scored rows whose subjects are given, one per row.

    ``outer`` comes from ``outer_folds`` over every id before filtering. Rows whose
    subject is not in it raise (the folds must come first). What can be estimated
    follows from the people alone, so one row per person gives the same folds.
    """
    subject = np.asarray(subject).astype(str)
    missing = sorted(set(subject) - set(outer))
    if missing:
        raise ValueError(f"{len(missing)} scored subjects have no outer fold")
    fold_of_row = np.array([outer[s] for s in subject])
    splits, not_estimable, unusable = {}, [], {}
    for k in range(FOLDS):
        test = fold_of_row == k
        train = ~test
        if not test.any():
            not_estimable.append((k, "no scored subject"))
            continue
        if len(set(subject[train])) < n_train:
            not_estimable.append((k, "training set below N_train"))
            continue
        inner = inner_folds(outer, k, seed_inner)
        inner_of_row = np.array([inner.get(s, -1) for s in subject])
        pairs = [(train & (inner_of_row != j), inner_of_row == j) for j in range(FOLDS)]
        unusable[k] = [
            j
            for j, (fit_rows, held) in enumerate(pairs)
            if not held.any() or len(set(subject[fit_rows])) < n_train
        ]
        if unusable[k]:
            not_estimable.append((k, "fewer than five usable inner folds"))
            continue
        splits[k] = (train, test, tuple(pairs))
    return FoldPlan(splits, tuple(not_estimable), unusable)


@dataclass(frozen=True)
class CrossFit:
    prediction: np.ndarray  # same shape as y, NaN where not estimable
    # outer fold -> chosen alpha, None when not estimable; for y with a column axis
    # a tuple with one alpha per column
    alpha: dict
    not_estimable: tuple  # outer folds without prediction, with the reason
    unusable_inner: dict  # outer fold -> inner folds that did not count
    constant_columns: int  # inputs with SD 0, summed over every training set
    paths: dict  # estimable outer fold -> fit on its training rows, for endpoint 9


def cross_fit(
    x,
    y,
    subject,
    day,
    outer,
    seed_inner,
    model="ridge",
    n_train=N_TRAIN,
    alphas=ALPHA_GRID,
):
    """Out-of-fold predictions of one model over the scored rows given.

    ``x`` (rows, columns) and ``y`` are the training/scoring rows of one dataset
    (later-visit rows of eligible subjects; the baseline is not a row). ``y`` is
    (rows,) or (rows, outcomes); every outcome column gets its own alphas and the
    predictions it would get alone.
    """
    x = np.asarray(x, dtype=float)
    if x.ndim == 1:
        x = x[:, None]
    y = np.asarray(y, dtype=float)
    columns = y[:, None] if y.ndim == 1 else y
    subject = np.asarray(subject).astype(str)
    plan = plan_folds(subject, outer, seed_inner, n_train)
    # A person's rows are all in a training set or all out of it, so their weights
    # are the same in every one of them.
    weight = row_weights(subject, np.asarray(day))
    fit = MODELS[model]
    grid = np.asarray(alphas, dtype=float)
    prediction = np.full(columns.shape, np.nan)
    chosen, paths = dict.fromkeys(range(FOLDS)), {}
    constant = 0
    for k, (train, test, inner) in plan.splits.items():
        # Mean over the people of the MAE of section 4.1: with these weights it is
        # the weighted sum of |error| over the number of people.
        score = np.zeros((grid.size, columns.shape[1]))
        for fit_rows, held in inner:
            path = fit(x[fit_rows], columns[fit_rows], weight[fit_rows])
            error = np.abs(path.predict(x[held], grid[:, None, None]) - columns[held])
            score += np.einsum("r,aro->ao", weight[held], error)
            constant += np.count_nonzero(path.scale == 0)
        score /= len(set(subject[train]))
        # Ties go to the larger alpha. Scores equal in exact arithmetic can differ
        # by rounding (a constant input fits the same intercept at every alpha),
        # so a tie is within 1e-12 of the best, relative (2026-12-13).
        best = score.min(axis=0)
        tied = score - best <= ALPHA_TIE_TOLERANCE * np.maximum(1.0, np.abs(best))
        alpha = np.where(tied, grid[:, None], -np.inf).max(axis=0)
        paths[k] = path = fit(x[train], columns[train], weight[train])
        prediction[test] = path.predict(x[test], alpha)
        constant += np.count_nonzero(path.scale == 0)
        chosen[k] = float(alpha[0]) if y.ndim == 1 else tuple(alpha.tolist())
    return CrossFit(
        prediction.reshape(y.shape),
        chosen,
        plan.not_estimable,
        plan.unusable_inner,
        int(constant),
        paths,
    )


def cross_fit_xgboost(
    x, y, subject, day, outer, seed_inner, *, params, seed, n_train=N_TRAIN
):
    """(rows,) out-of-fold predictions of XGBoost with fixed parameters (SAP section 6,
    endpoint 7); NaN where not estimable.

    Nothing is tuned, so the inner folds only say, as in ``cross_fit``, whose
    predictions exist: both kinds of model are compared on the same people.
    """
    from xgboost import XGBRegressor  # slow to load, needed by one endpoint

    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    subject = np.asarray(subject).astype(str)
    weight = row_weights(subject, np.asarray(day))
    prediction = np.full(y.shape, np.nan)
    for train, test, _ in plan_folds(
        subject, outer, seed_inner, n_train
    ).splits.values():
        model = XGBRegressor(**params, random_state=seed)
        model.fit(x[train], y[train], sample_weight=weight[train])
        prediction[test] = model.predict(x[test])
    return prediction
