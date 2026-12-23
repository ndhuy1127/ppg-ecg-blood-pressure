"""Limits of agreement for repeated measurements against published worked examples."""

import numpy as np
import pytest

from software.evaluation import repeated_agreement as ra
from software.evaluation.rq1_sensitivity import draw_counts

# Differences RV - IC of the ejection fraction example of Bland and Altman 2007
# (doi:10.1080/10543400701329422, Table 1), 12 persons and 60 pairs. Persons 5 to 8 are
# split 6, 4, 4, 6, the split that gives the sum of m squared (312) and the ANOVA table of
# the paper; the labels printed in the preprint are one row off there.
PUBLISHED = [
    [1.26, 1.80, 0.99, 0.55, 1.53],
    [2.10, 2.97, 2.45, 2.45],
    [0.04, -0.26, -0.22, -0.24, 0.04, -0.25],
    [0.07, -0.59, -0.89, -0.81, -1.12],
    [0.10, 0.12, 0.08, 0.71, 0.77, 0.69],
    [0.02, 0.61, 0.22, 0.51],
    [2.04, 1.99, 1.97, 1.84],
    [-0.18, 0.20, 0.75, 1.09, 1.03, 1.37],
    [1.31, 1.80, 1.01],
    [-0.13, 0.03, 1.58, 0.91, 0.97],
    [-0.42, -0.02, -0.48, -0.68, -0.99, -1.04],
    [0.56, 0.52, 1.10, 1.00, 0.70, 0.60],
]


def one_sample(errors):
    values = ra.components(*ra.person_summary(errors), np.ones((1, len(errors))))
    return {k: float(v[0]) for k, v in values.items()}


def test_components_of_the_published_example():
    got = one_sample(PUBLISHED)
    assert got["within"] == pytest.approx(0.170714026, abs=1e-6)
    assert got["between"] == pytest.approx(0.81062203, abs=1e-6)
    assert np.sqrt(got["within"] + got["between"]) == pytest.approx(
        0.99062408, abs=1e-6
    )
    assert got["pooled"] == pytest.approx(0.6021667, abs=1e-6)
    # The paper puts its limits around the mean of all pairs, the SAP around the mean of
    # the persons' means: the same width.
    half = (got["loa_high"] - got["loa_low"]) / 2
    assert got["pooled"] - half == pytest.approx(-1.3394565, abs=1e-6)
    assert got["pooled"] + half == pytest.approx(2.5437899, abs=1e-6)
    assert got["bias"] == pytest.approx(np.mean([np.mean(e) for e in PUBLISHED]))
    assert got["bias"] != pytest.approx(got["pooled"], abs=1e-3)


def test_zou_on_the_published_example():
    """Zou's example is the first four persons; the bounds are those of the paper as
    quoted by the tests of the R package SimplyAgree (agree_nest)."""
    got = ra.zou_limits(PUBLISHED[:4])
    assert (got["loa_low"], got["loa_high"]) == pytest.approx((-2.14, 3.59), abs=0.005)
    assert got["ci_95"]["loa_low"] == pytest.approx([-9.83, -0.33], abs=0.011)
    assert got["ci_95"]["loa_high"] == pytest.approx([1.77, 11.27], abs=0.011)


def test_bootstrap_builds_the_sample_again_in_every_draw():
    """The same intervals from samples written out person by person, where a person drawn
    twice is two persons."""
    counts = draw_counts(400, len(PUBLISHED), np.random.default_rng(3))
    got = ra.agreement(PUBLISHED, counts)
    slow = [
        one_sample(
            [PUBLISHED[i] for i, times in enumerate(row) for _ in range(int(times))]
        )
        for row in counts
    ]
    for key in ("bias", "loa_low", "loa_high"):
        assert got["ci_95"][key] == pytest.approx(
            np.quantile([s[key] for s in slow], (0.025, 0.975)).tolist(), abs=1e-9
        )
    assert got["share_of_draws_between_set_to_zero"] == np.mean(
        [s["between"] < 0 for s in slow]
    )
    assert (got["n_subjects"], got["n_cuffs"], got["draws"]) == (12, 60, 400)
    assert got["undefined_draws"] == 0
    assert got["zou"] == ra.zou_limits(PUBLISHED)


def test_negative_between_person_variance_counts_as_zero():
    # Every person has the same mean, so the between mean square is 0.
    errors = [[-1.0, 1.0], [-2.0, 2.0], [-3.0, 3.0]]
    got = ra.agreement(errors, draw_counts(200, 3, np.random.default_rng(1)))
    assert got["between_set_to_zero"] and got["between_variance"] == 0
    assert got["within_variance"] == pytest.approx((2 + 8 + 18) / 3)
    assert got["loa_high"] == pytest.approx(1.96 * np.sqrt(28 / 3))
    assert got["share_of_draws_between_set_to_zero"] == 1.0


def test_shift_and_scale():
    base = ra.agreement(PUBLISHED, draw_counts(300, 12, np.random.default_rng(5)))
    moved = ra.agreement(
        [[1e3 + 2 * e for e in person] for person in PUBLISHED],
        draw_counts(300, 12, np.random.default_rng(5)),
    )
    for a, b in ((base, moved), (base["zou"], moved["zou"])):
        for key in ("loa_low", "loa_high"):
            assert b[key] == pytest.approx(1e3 + 2 * a[key], abs=1e-9)
            assert b["ci_95"][key] == pytest.approx(
                [1e3 + 2 * q for q in a["ci_95"][key]], abs=1e-9
            )


def coverage(persons, between, within, cuffs, samples=400, draws=1000):
    """Share of simulated samples whose 95 % CI holds the true limit, both limits
    together: (bootstrap by person, Zou)."""
    rng = np.random.default_rng(20261223)
    counts = draw_counts(draws, persons, np.random.default_rng(1))
    limit = 1.96 * np.hypot(between, within)
    hits = np.zeros(2)
    for _ in range(samples):
        errors = [
            rng.normal(0, between) + rng.normal(0, within, cuffs)
            for _ in range(persons)
        ]
        got = ra.agreement(errors, counts)
        for i, ci in enumerate((got["ci_95"], got["zou"]["ci_95"])):
            hits[i] += ci["loa_low"][0] <= -limit <= ci["loa_low"][1]
            hits[i] += ci["loa_high"][0] <= limit <= ci["loa_high"][1]
    return hits / (2 * samples)


def test_only_zou_holds_the_level_with_few_persons():
    """SAP v1 section 11: the percentile bootstrap is too narrow at 15 persons."""
    bootstrap, zou = coverage(15, 4.0, 3.0, 4)
    assert bootstrap < 0.90
    assert 0.93 <= zou <= 0.97


def test_draws_without_repeated_cuffs_are_counted_not_used():
    errors = [[0.0, 1.0], [2.0], [3.0], [5.0]]
    counts = np.array([[1, 1, 1, 1], [0, 2, 1, 1], [2, 1, 1, 0]])
    got = ra.agreement(errors, counts)
    assert got["undefined_draws"] == 1 and got["draws"] == 3
    # The second draw has no repeated cuff, so no limits; its bias exists all the same.
    means = [0.5, 2.0, 3.0, 5.0]
    drawn = [
        np.mean([means[i] for i in row])
        for row in ((0, 1, 2, 3), (1, 1, 2, 3), (0, 0, 1, 2))
    ]
    assert got["ci_95"]["bias"] == pytest.approx(
        np.quantile(drawn, (0.025, 0.975)).tolist()
    )
    used = [
        one_sample([errors[i] for i in row]) for row in ((0, 1, 2, 3), (0, 0, 1, 2))
    ]
    for key in ("loa_low", "loa_high"):
        assert got["ci_95"][key] == pytest.approx(
            np.quantile([u[key] for u in used], (0.025, 0.975)).tolist()
        )
    with pytest.raises(ValueError, match="No bootstrap draw"):
        ra.agreement(errors, counts[1:2])


@pytest.mark.parametrize(
    "errors",
    [
        [[1.0, 2.0], [3.0, 4.0]],  # two persons
        [[1.0], [2.0], [3.0]],  # no repeated cuff
        [[1.0, 2.0], [3.0], []],
        [[1.0, 2.0], [3.0], [np.nan]],
    ],
)
def test_samples_without_an_answer_are_refused(errors):
    with pytest.raises(ValueError):
        ra.agreement(errors, np.ones((1, len(errors))))
