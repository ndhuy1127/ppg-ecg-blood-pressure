"""The locks between the SAP of paper 1 and the labels (SAP sections 2, 7 and 12).

Gate B and Gate C manifests, amendments, the release record, the decision-level file
and the unblinding log. Everything is SYNTHETIC: a temporary Git repository and JSON
files; no label or signal of any dataset is involved.
"""

from __future__ import annotations

from collections import Counter
from datetime import date
from decimal import Decimal
import inspect
import json
from types import SimpleNamespace

import numpy as np
import pytest
from scipy.stats import binomtest

import software.data_io.paper1_guard as guard
from software.data_io.paper1_guard import (
    EXPECTED_OUTCOMES,
    EXPECTED_RHOS,
    EXPECTED_SCENARIOS,
    EXPECTED_SEED_SETS,
    EXPECTED_SIZE_A_VALUES,
    LockManifestError,
    append_unblind_log,
    check_unmask_counts,
    decision_from_size_runs,
    list_sap_amendments,
    load_external_json,
    resolve_effective_rules,
    sha256_bytes_file,
    verify_decision_level,
    verify_gate_b_manifest,
    verify_gate_c_manifest,
    verify_osf_check,
    verify_release_record,
)
from tests.paper1_lock_fixture import (
    CODE_PATH,
    CONFIG_PATH,
    DROP,
    SAP_PATH,
    LockedRepo,
    counts_block,
    make_boundaries,
    make_size_runs,
    size_runs_from,
)

NEW_CONFIG = "configs/analysis/paper1_analysis_v2.json"


@pytest.fixture
def locked(tmp_path, monkeypatch) -> LockedRepo:
    """A repository a test may change."""
    repo = LockedRepo(tmp_path)
    monkeypatch.setattr(guard, "_repo_root", lambda: repo.repo)
    return repo


@pytest.fixture(scope="module")
def shared(tmp_path_factory):
    """One repository, two verified Gate C and their counts files, for tests that
    change nothing in the repository."""
    repo = LockedRepo(tmp_path_factory.mktemp("shared"))
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(guard, "_repo_root", lambda: repo.repo)
        gate_c = {
            acceptance: verify_c(repo.gate_c(signal=repo.signal_config(acceptance)))
            for acceptance in ("passed", "holdout_check_failed")
        }
        counts = {key: repo.counts(value) for key, value in gate_c.items()}
        yield SimpleNamespace(repo=repo, gate_c=gate_c, counts=counts)


def verify_b(manifest):
    return verify_gate_b_manifest(manifest[0], expected_manifest_sha256=manifest[1])


def verify_c(manifest, dataset="aurora_bp", gate_b_sha=None):
    named = json.loads(manifest[0].read_text("utf-8")).get("gate_b_manifest_sha256")
    return verify_gate_c_manifest(
        manifest[0],
        expected_manifest_sha256=manifest[1],
        expected_gate_b_manifest_sha256=gate_b_sha or named,
        dataset=dataset,
    )


# ---------------------------------------------------------------------------
# JSON files outside Git
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "content",
    ['{"status": "a", "status": "b"}', '{"x": NaN}', "[1]", '{"x": 1', b"\xff\xfe{}"],
)
def test_json_that_can_be_read_in_two_ways_is_refused(tmp_path, content):
    path = tmp_path / "file.json"
    path.write_bytes(content if isinstance(content, bytes) else content.encode())
    with pytest.raises(LockManifestError):
        load_external_json(path, "test")


# ---------------------------------------------------------------------------
# Gate B and the amendments after it
# ---------------------------------------------------------------------------


def test_gate_b_manifest_is_hashed_on_its_bytes(shared):
    path, digest = shared.repo.gate_b()
    assert verify_b((path, digest)).sap_commit == shared.repo.sap_commit
    crlf = path.with_name("crlf.json")
    crlf.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    with pytest.raises(LockManifestError, match="SHA-256 mismatch"):
        verify_b((crlf, digest))


def test_gate_b_needs_the_files_of_the_locked_commit(locked):
    # The hash is right for the file on disk, but the commit has another content.
    locked.write(SAP_PATH, "# SAP of paper 1, changed after the lock\n")
    with pytest.raises(LockManifestError, match="does not contain exact blob"):
        verify_b(locked.gate_b())
    # No argument can switch that comparison off.
    assert set(inspect.signature(verify_gate_b_manifest).parameters) == {
        "manifest_path",
        "expected_manifest_sha256",
    }


def test_gate_b_locks_the_sap_and_the_config_by_name(shared):
    twice = {"sap_path": CONFIG_PATH, "sap_sha256": shared.repo.sha(CONFIG_PATH)}
    with pytest.raises(LockManifestError, match="is not a file named"):
        verify_b(shared.repo.gate_b(**twice))
    config = {"config_path": SAP_PATH, "config_sha256": shared.repo.sha(SAP_PATH)}
    with pytest.raises(LockManifestError, match="is not a file named"):
        verify_b(shared.repo.gate_b(**config))


def test_rules_in_force_without_amendment_are_those_of_gate_b(shared):
    gate_b = verify_b(shared.repo.gate_b())
    for dataset in ("aurora_bp", "cas_bp"):
        rules = resolve_effective_rules(gate_b, dataset)
        assert rules.amendments == ()
        assert (rules.config_path, rules.config_sha256) == (
            CONFIG_PATH,
            gate_b.config_sha256,
        )


def test_amendments_apply_to_the_datasets_they_name(locked):
    locked.write(NEW_CONFIG, '{"version": "paper1-analysis-v2"}\n')
    first = locked.amendment(1, "cả hai")
    second = locked.amendment(2, "Aurora-BP", NEW_CONFIG)
    third = locked.amendment(3, "CAS-BP")
    locked.commit("three amendments")
    gate_b = verify_b(locked.gate_b())

    aurora = resolve_effective_rules(gate_b, "aurora_bp")
    assert [a.path for a in aurora.amendments] == [first, second]
    assert aurora.config_path == NEW_CONFIG
    assert aurora.config == {"version": "paper1-analysis-v2"}
    cas = resolve_effective_rules(gate_b, "cas_bp")
    assert [a.path for a in cas.amendments] == [first, third]
    assert cas.config_path == CONFIG_PATH


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda r: r.amendment(2, "Aurora-BP"), "without a gap"),
        (lambda r: r.amendment(1, "Aurora-BP và CAS-BP"), "must be one of"),
        (lambda r: r.amendment(1, ""), "exactly one line"),
        (lambda r: r.amendment(1, "Aurora-BP", CONFIG_PATH), "new config file"),
        (lambda r: r.amendment(1, "Aurora-BP", "configs/none.json"), "does not exist"),
        (
            lambda r: r.write("docs/protocol/sap_paper1_amendment_1.md", "x\n"),
            "must be named",
        ),
        (
            lambda r: r.write("docs/protocol/old/sap_paper1_amendment_01.md", "x\n"),
            "must be named",
        ),
        (
            lambda r: r.write("docs/protocol/sap_paper1_amendment_01.md", "x\n"),
            "exactly one line",
        ),
    ],
)
def test_an_amendment_that_cannot_be_read_stops_everything(locked, change, message):
    change(locked)
    locked.commit("a wrong amendment")
    with pytest.raises(LockManifestError, match=message):
        resolve_effective_rules(verify_b(locked.gate_b()), "aurora_bp")


def test_an_amendment_changed_after_its_commit_is_refused(locked):
    rel = locked.amendment(1, "Aurora-BP")
    locked.commit("one amendment")
    assert len(list_sap_amendments(locked.repo)) == 1
    locked.write(rel, (locked.repo / rel).read_text("utf-8") + "thêm một dòng\n")
    with pytest.raises(LockManifestError, match="modified against HEAD"):
        list_sap_amendments(locked.repo)


# ---------------------------------------------------------------------------
# Gate C
# ---------------------------------------------------------------------------


def test_gate_c_gives_what_runs(locked):
    rel = locked.amendment(1, "Aurora-BP")
    locked.commit("one amendment")
    gate_c = verify_c(locked.gate_c(amended_by=(rel,)))
    assert gate_c.code_commit == locked.head()
    assert [a.path for a in gate_c.rules.amendments] == [rel]
    assert gate_c.rules.config_path == CONFIG_PATH
    assert gate_c.signal_config.config_id == "C0"
    assert gate_c.signal_config.fixed_ppg_polarity == 1
    assert gate_c.signal_config.technical_acceptance == "passed"


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"amendments": DROP}, "'amendments' must list"),
        ({"amendments": [{"path": "x", "sha256": "0" * 64}]}, "'amendments' must list"),
        ({"effective_config_sha256": "0" * 64}, "must be the config in force"),
        ({"effective_config_path": SAP_PATH}, "must be the config in force"),
        ({"dataset": "cas_bp"}, "is for dataset 'cas_bp'"),
        ({"dataset": DROP}, "is for dataset None"),
        ({"signal_config_path": DROP}, "needs its path"),
        ({"signal_config_sha256": "0" * 64}, "Signal config SHA-256 mismatch"),
        ({"code_files": {}}, "non-empty 'code_files'"),
        ({"code_files": {CODE_PATH: "0" * 64}}, "Code file SHA-256 mismatch"),
        ({"env_lock_sha256": "0" * 64}, "Environment lock SHA-256 mismatch"),
        ({"gate_b_manifest_sha256": "0" * 64}, "Gate B manifest SHA-256 mismatch"),
    ],
)
def test_gate_c_refuses_a_manifest_that_does_not_fit(shared, changes, message):
    with pytest.raises(LockManifestError, match=message):
        verify_c(shared.repo.gate_c(**changes))


def test_gate_c_must_name_the_registered_gate_b(shared):
    # The second manifest is valid by itself; it is only not the registered one.
    _, registered = shared.repo.gate_b()
    other = shared.repo.gate_b(osf_registration=None)
    manifest = shared.repo.gate_c(
        gate_b_manifest_path=other[0].name, gate_b_manifest_sha256=other[1]
    )
    assert verify_c(manifest).gate_b.manifest_sha256 == other[1]
    with pytest.raises(LockManifestError, match="another Gate B manifest"):
        verify_c(manifest, gate_b_sha=registered)


def test_gate_c_refuses_an_amendment_it_does_not_list(locked):
    rel = locked.amendment(1, "Aurora-BP")
    locked.commit("one amendment")
    with pytest.raises(LockManifestError, match="'amendments' must list"):
        verify_c(locked.gate_c())
    # Listing one that is only for the other dataset is wrong too.
    other = locked.amendment(2, "CAS-BP")
    locked.commit("one for the other dataset")
    with pytest.raises(LockManifestError, match="'amendments' must list"):
        verify_c(locked.gate_c(amended_by=(rel, other)))


def test_gate_c_needs_the_config_of_the_newest_amendment(locked):
    locked.write(NEW_CONFIG, '{"version": "paper1-analysis-v2"}\n')
    rel = locked.amendment(1, "Aurora-BP", NEW_CONFIG)
    locked.commit("a new config")
    with pytest.raises(LockManifestError, match="must be the config in force"):
        verify_c(locked.gate_c(amended_by=(rel,)))
    gate_c = verify_c(locked.gate_c(amended_by=(rel,), config=NEW_CONFIG))
    assert gate_c.rules.config_path == NEW_CONFIG


def test_gate_c_refuses_an_edited_signal_config(shared):
    repo = shared.repo
    path, _ = repo.signal_config()
    parameters = json.loads(path.read_text("utf-8"))["parameters"]
    parameters["P5"]["foot_rise_min_fraction"] = 0.31
    with pytest.raises(LockManifestError, match="Signal config refused"):
        verify_c(repo.gate_c(signal=repo.signal_config(parameters=parameters)))


def test_gate_c_of_cas_bp_stays_shut_until_its_window_is_registered(shared):
    repo = shared.repo
    signal = repo.signal_config(dataset="cas_bp")
    with pytest.raises(LockManifestError, match="Signal config refused"):
        verify_c(repo.gate_c(dataset="cas_bp", signal=signal), dataset="cas_bp")


def test_gate_c_needs_the_locked_commit_and_environment(locked, monkeypatch):
    manifest = locked.gate_c()
    verify_c(manifest)

    monkeypatch.setattr(guard, "_current_python_version", lambda: "3.10.0")
    with pytest.raises(LockManifestError, match="Python version mismatch"):
        verify_c(manifest)
    monkeypatch.undo()
    monkeypatch.setattr(guard, "_repo_root", lambda: locked.repo)
    monkeypatch.setattr(guard, "_installed_package_version", lambda name: "0.0.1")
    with pytest.raises(LockManifestError, match="does not match environment lock"):
        verify_c(manifest)
    monkeypatch.undo()
    monkeypatch.setattr(guard, "_repo_root", lambda: locked.repo)

    # A file nobody listed is enough: the tree must be clean.
    locked.write("notes.txt", "not committed\n")
    with pytest.raises(LockManifestError, match="not clean"):
        verify_c(manifest)
    # And the locked commit being an ancestor of HEAD is not enough.
    locked.commit("one commit later")
    with pytest.raises(LockManifestError, match="does not equal locked commit"):
        verify_c(manifest)
    assert verify_c(locked.gate_c()).code_commit == locked.head()


# ---------------------------------------------------------------------------
# Release record: the three states of CAS-BP
# ---------------------------------------------------------------------------

AURORA, CAS = "b" * 64, "a" * 64
NOT_RECEIVED = {
    "cas_bp_state": "not_received_by_cutoff",
    "cas_bp_gate_c_manifest_sha256": DROP,
}


def excluded(reason):
    return {
        "cas_bp_state": "excluded",
        "cas_bp_gate_c_manifest_sha256": DROP,
        "cas_bp_exclusion_reason": reason,
        "cas_bp_exclusion_record_sha256": "c" * 64,
    }


def release(shared, monkeypatch, *, today, dataset="aurora_bp", gate_c=None, **changes):
    monkeypatch.setattr(guard, "_current_vn_date", lambda: date.fromisoformat(today))
    path, digest = shared.repo.release(AURORA, **changes)
    return verify_release_record(
        path,
        expected_release_sha256=digest,
        dataset=dataset,
        expected_gate_c_sha256=gate_c or {"aurora_bp": AURORA, "cas_bp": CAS}[dataset],
    )


@pytest.mark.parametrize(
    ("changes", "valid_from"),
    [
        ({}, None),
        (NOT_RECEIVED, "2027-02-21"),
        (excluded("access_denied"), None),
        (excluded("label_unit"), None),
        (excluded("side_by_side_refused"), None),
        (excluded("gate_c_deadline_missed"), "2027-03-15"),
    ],
)
def test_each_state_opens_aurora_from_its_first_day(
    shared, monkeypatch, changes, valid_from
):
    first = valid_from or "2027-01-29"
    record = release(
        shared, monkeypatch, today=first, **{**changes, "created_date": first}
    )
    assert record.cas_bp_state == changes.get("cas_bp_state", "gate_c_passed")
    if valid_from is None:
        return
    day_before = date.fromordinal(date.fromisoformat(first).toordinal() - 1).isoformat()
    # Neither the date in the record nor the clock may be before that day.
    for created, today in ((day_before, first), (first, day_before)):
        with pytest.raises(LockManifestError, match="is valid from"):
            release(
                shared, monkeypatch, today=today, **{**changes, "created_date": created}
            )


def test_cas_bp_opens_only_after_its_own_gate_c(shared, monkeypatch):
    late = {"today": "2027-04-01", "created_date": "2027-04-01"}
    assert release(shared, monkeypatch, dataset="cas_bp", **late)
    for changes in (NOT_RECEIVED, excluded("label_unit")):
        with pytest.raises(LockManifestError, match="CAS-BP opens only"):
            release(shared, monkeypatch, dataset="cas_bp", **late, **changes)
    with pytest.raises(LockManifestError, match="CAS-BP opens only"):
        release(shared, monkeypatch, dataset="cas_bp", gate_c="d" * 64, **late)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"aurora_gate_c_manifest_sha256": "d" * 64}, "does not match active"),
        ({"cas_bp_gate_c_manifest_sha256": DROP}, "exactly the fields"),
        ({**NOT_RECEIVED, "cas_bp_exclusion_reason": "x"}, "exactly the fields"),
        ({"cas_bp_state": "excluded"}, "exactly the fields"),
        (excluded("too_late"), "cas_bp_exclusion_reason must be one of"),
        ({"cas_bp_state": "waiting"}, "cas_bp_state must be one of"),
        ({"created_date": "21/02/2027"}, "YYYY-MM-DD"),
        ({"created_date": "2027-04-02"}, "dated in the future"),
        ({"cas_bp_gate_c_manifest_sha256": "A" * 64}, "must be a SHA-256"),
    ],
)
def test_other_release_records_are_refused(shared, monkeypatch, changes, message):
    with pytest.raises(LockManifestError, match=message):
        release(shared, monkeypatch, today="2027-04-01", **changes)


# ---------------------------------------------------------------------------
# The decision rule of section 7
# ---------------------------------------------------------------------------

LEVELS = sorted(EXPECTED_SIZE_A_VALUES, key=float)
COMPONENTS = [
    (seed_set, rho, outcome, scenario)
    for seed_set in EXPECTED_SEED_SETS
    for rho in EXPECTED_RHOS
    for outcome in EXPECTED_OUTCOMES
    for scenario in EXPECTED_SCENARIOS
]


def by_hand(counts):
    """Section 7 written again: whole-number comparisons and SciPy's exact interval."""

    def worst(seed_set, rho, outcome, level):
        return max(counts[seed_set, rho, outcome, k, level] for k in (1, 2))

    def upper(n_reject):
        interval = binomtest(n_reject, 2000).proportion_ci(0.90, method="exact")
        return interval.high

    def bounds_hold(seed_set, alpha):
        half = str(Decimal(alpha) / 2)
        return all(
            max(upper(worst(seed_set, rho, j, alpha)) for j in ("sbp", "dbp")) <= 0.0375
            and sum(upper(worst(seed_set, rho, j, half)) for j in ("sbp", "dbp"))
            <= 0.0375
            for rho in (0.0, 0.6)
        )

    def points_hold(alpha):
        half = str(Decimal(alpha) / 2)
        return all(  # 2.5 % of 2,000 runs is 50
            max(worst("check", rho, j, alpha) for j in ("sbp", "dbp")) <= 50
            and sum(worst("check", rho, j, half) for j in ("sbp", "dbp")) <= 50
            for rho in (0.0, 0.6)
        )

    if bounds_hold("check", "0.025"):
        return "nominal", None, "0.025"
    for alpha in ("0.0225", "0.02", "0.0175", "0.015", "0.0125", "0.01"):
        if points_hold(alpha):
            if bounds_hold("confirm", alpha):
                return "alpha_prime", "nominal_failed", alpha
            return "descriptive_only", "alpha_prime_confirmation_failed", None
    return "descriptive_only", "no_alpha_prime_candidate", None


def test_decision_rule_agrees_with_a_second_implementation():
    rng = np.random.default_rng(20261223)
    seen = Counter()
    for _ in range(120):
        # True size of each component relative to its level, 0.8 to 2.6 times.
        base = rng.uniform(0.8, 2.6)
        counts = {}
        for component in COMPONENTS:
            p_values = np.sort(rng.random(2000)) / (base * rng.uniform(0.85, 1.15))
            for level in LEVELS:
                counts[(*component, level)] = int(np.sum(p_values <= float(level)))
        decision = decision_from_size_runs(size_runs_from(counts))
        status, reason, alpha = by_hand(counts)
        assert (decision.status, decision.reason_code) == (status, reason)
        assert decision.alpha_one_sided == alpha
        assert decision.holm_levels == (
            None if alpha is None else (str(Decimal(alpha) / 2), alpha)
        )
        seen[status, reason] += 1
    assert set(seen) == {
        ("nominal", None),
        ("alpha_prime", "nominal_failed"),
        ("descriptive_only", "alpha_prime_confirmation_failed"),
        ("descriptive_only", "no_alpha_prime_candidate"),
    }


def test_decision_rule_at_its_limits():
    # 2.5 % exactly passes the search, one more run does not.
    nominal_fails = {"0.025": 80}
    exact = {"0.005": 10, "0.01": 25, "0.02": 50, "0.0225": 51, **nominal_fails}
    assert decision_from_size_runs(make_size_runs(exact)).alpha_one_sided == "0.02"
    above = {**exact, "0.02": 51, "0.0225": 52}
    assert decision_from_size_runs(make_size_runs(above)).alpha_one_sided == "0.0175"
    # The two outcomes together at half the level: 2 x 26 runs are 2.6 %.
    half_sum = {**exact, "0.01": 26}
    lower = decision_from_size_runs(make_size_runs(half_sum)).alpha_one_sided
    assert lower == "0.0175"


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda runs: runs.pop(), "exactly 192"),
        (lambda runs: runs.__setitem__(1, dict(runs[0])), "Duplicate"),
        (lambda runs: runs[0].update(cp_upper=0.5), "cp_upper mismatch"),
        (lambda runs: runs[0].update(n_runs=1999), "n_runs must be 2000"),
        (lambda runs: runs[0].update(a=0.025), "Invalid size_runs level"),
        (lambda runs: runs[0].update(rho=0.3), "Invalid size_runs rho"),
        (lambda runs: runs[0].update(n_reject=True), "Invalid size_runs n_reject"),
    ],
)
def test_an_incomplete_or_edited_table_is_refused(change, message):
    runs = make_size_runs({"0.005": 10}, {"0.005": 10})
    change(runs)
    with pytest.raises(LockManifestError, match=message):
        decision_from_size_runs(runs)


def test_rejections_cannot_go_down_when_the_level_goes_up():
    with pytest.raises(LockManifestError, match="goes down"):
        decision_from_size_runs(make_size_runs({"0.005": 20, "0.01": 19}))


# ---------------------------------------------------------------------------
# The decision file
# ---------------------------------------------------------------------------

ALPHA_PRIME_RUNS = make_size_runs(
    {"0.005": 10, "0.01": 25, "0.02": 45, "0.0225": 60, "0.025": 80},
    {"0.005": 10, "0.01": 25, "0.02": 45, "0.0225": 60},
)
STOPPED = {
    "status": "descriptive_only",
    "alpha_one_sided": None,
    "holm_levels": None,
    "size_runs": None,
    "criteria": None,
    "alpha_prime_search": None,
}


def check_decision(shared, *, acceptance="passed", counts=None, **changes):
    gate_c = shared.gate_c[acceptance]
    counts = counts or shared.counts[acceptance]
    size_runs = changes.get("size_runs")
    path, digest = shared.repo.decision(
        gate_c, counts, **{"size_runs": size_runs, **changes}
    )
    if "size_runs" in changes and size_runs is None:
        # The builder fills in a complete run; take it out again.
        payload = json.loads(path.read_text("utf-8")) | {"size_runs": None}
        path, digest = shared.repo.save("decision", payload)
    return verify_decision_level(
        path, expected_sha256=digest, gate_c=gate_c, counts_file_path=counts[0]
    )


def test_a_valid_decision_file_gives_the_levels(shared):
    nominal = check_decision(shared)
    assert nominal.allows_confirmatory_tests
    assert nominal.holm_levels == ("0.0125", "0.025")
    lowered = check_decision(shared, size_runs=ALPHA_PRIME_RUNS)
    assert (lowered.status, lowered.alpha_one_sided) == ("alpha_prime", "0.02")
    assert lowered.holm_levels == ("0.01", "0.02")


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        # A level nobody computed, in either direction.
        ({"status": "nominal", "reason_code": None}, "status differs"),
        ({"alpha_one_sided": "0.0225"}, "alpha_one_sided differs"),
        ({"holm_levels": ["0.0125", "0.025"]}, "holm_levels differs"),
        ({"reason_code": None}, "reason_code differs"),
        ({"criteria": []}, "criteria differs"),
        ({"alpha_prime_search": None}, "alpha_prime_search differs"),
        # A file of another run.
        ({"dataset": "cas_bp"}, "dataset mismatch"),
        ({"protocol": "auscultatory"}, "protocol mismatch"),
        ({"git_commit": "0" * 40}, "git_commit mismatch"),
        ({"gate_c_manifest_sha256": "0" * 64}, "gate_c_manifest_sha256 mismatch"),
        ({"counts_file_sha256": "0" * 64}, "Counts file SHA-256 mismatch"),
        ({"seeds": {"boundary": 1, "check": 2, "confirm": 3}}, "seeds mismatch"),
        ({"n_subjects": 4}, "n_subjects is 4"),
        ({"n_rows": 3}, "n_rows is 3"),
        ({"n_with_rows": 3}, "n_with_rows is 3"),
        ({"n_source_subjects": 0}, "n_source_subjects 0 disagrees"),
        ({"boundaries": make_boundaries()[:7]}, "all 8 boundaries"),
        ({"boundaries": make_boundaries(bracketed=False)}, "all 8 boundaries"),
        ({"boundaries": None}, "must be a list"),
        ({"diagnostics": DROP}, "missing \\['diagnostics'\\]"),
        ({"comment": "ok"}, "unknown \\['comment'\\]"),
    ],
)
def test_a_decision_file_that_does_not_fit_is_refused(shared, changes, message):
    with pytest.raises(LockManifestError, match=message):
        check_decision(shared, **{"size_runs": ALPHA_PRIME_RUNS, **changes})


def test_one_changed_number_inside_the_criteria_is_refused(shared):
    path, _ = shared.repo.decision(shared.gate_c["passed"], shared.counts["passed"])
    criteria = json.loads(path.read_text("utf-8"))["criteria"]
    criteria[1]["half_upper"]["dbp"] += 1e-4
    with pytest.raises(LockManifestError, match="criteria differs"):
        check_decision(shared, criteria=criteria)


@pytest.mark.parametrize(
    ("reason", "fields"),
    [
        ("empty_source_pool", {"boundaries": None, "n_source_subjects": 0}),
        ("no_estimable_subjects", {"boundaries": None}),
        (
            "boundary_not_bracketed",
            {"boundaries": make_boundaries(bracketed=False)},
        ),
    ],
)
def test_a_run_that_stopped_early_is_descriptive_only(shared, reason, fields):
    stopped = {**STOPPED, "reason_code": reason, **fields}
    assert not check_decision(shared, **stopped).allows_confirmatory_tests
    # Results next to a reason that says they were never computed.
    with pytest.raises(LockManifestError, match="Early-stop"):
        check_decision(shared, **{**stopped, "size_runs": make_size_runs()})
    with pytest.raises(LockManifestError, match="Early-stop"):
        check_decision(shared, **{**stopped, "status": "nominal"})


def test_failed_technical_acceptance_leaves_only_the_descriptive_report(shared):
    failed = {
        **STOPPED,
        "reason_code": "technical_acceptance_failed",
        "boundaries": None,
        "n_source_subjects": None,
    }
    failing = {"acceptance": "holdout_check_failed"}
    assert not check_decision(shared, **failing, **failed).allows_confirmatory_tests
    # A signal config that failed cannot come with a level, and one that passed
    # cannot be written off with this reason.
    with pytest.raises(LockManifestError, match="technical_acceptance is"):
        check_decision(shared, **failing)
    with pytest.raises(LockManifestError, match="technical_acceptance is"):
        check_decision(shared, **failed)


@pytest.mark.parametrize("field", ["git_commit", "gate_c_manifest_sha256", "dataset"])
def test_a_counts_file_of_another_run_is_refused(shared, field):
    other = shared.repo.counts(shared.gate_c["passed"], **{field: "0" * 64})
    with pytest.raises(LockManifestError, match=f"Counts file {field} mismatch"):
        check_decision(shared, counts=other)


def edited_block(change):
    block = counts_block({"o1": [1], "o2": [0], "o3": [2]})
    change(block)
    return block


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda block: block.reverse(), "sorted by id"),
        (lambda block: block.insert(0, dict(block[0])), "sorted by id"),
        (lambda block: block[1].pop("pid"), "exactly the fields"),
        (lambda block: block[1].update(baseline="ok"), "exactly the fields"),
        (lambda block: block[1].update(pid=""), "sorted by id"),
        (lambda block: block[1].update(scored_rows_by_day=[-1]), "entry 1: scored"),
        (lambda block: block[1].update(scored_rows_by_day=[True]), "entry 1: scored"),
        (lambda block: block[1].update(scored_rows_by_day=[0, 1]), "entry 1: scored"),
        (lambda block: block[2].update(outer_fold=4), "entry 2: outer_fold"),
        (lambda block: block[2].update(outer_fold=None), "entry 2: outer_fold"),
    ],
)
def test_a_counts_file_with_a_wrong_entry_is_refused(shared, change, message):
    gate_c = shared.gate_c["passed"]
    good = {"auscultatory": counts_block({"a1": [3]}), "oscillometric": []}
    path, _ = shared.repo.counts(gate_c, protocols=good)
    counts = json.loads(path.read_text("utf-8"))
    check_unmask_counts(counts, gate_c)
    counts["protocols"]["oscillometric"] = edited_block(lambda block: None)
    check_unmask_counts(counts, gate_c)
    counts["protocols"]["oscillometric"] = edited_block(change)
    with pytest.raises(LockManifestError, match=message) as refused:
        check_unmask_counts(counts, gate_c)
    assert "o2" not in str(refused.value) and "o3" not in str(refused.value)


def test_a_counts_file_has_every_protocol_and_nothing_else(shared):
    gate_c = shared.gate_c["passed"]
    path, _ = shared.repo.counts(gate_c)
    counts = json.loads(path.read_text("utf-8"))
    one = {"oscillometric": counts["protocols"]["oscillometric"]}
    with pytest.raises(LockManifestError, match="protocol blocks"):
        check_unmask_counts({**counts, "protocols": one}, gate_c)
    with pytest.raises(LockManifestError, match="exactly the fields"):
        check_unmask_counts({**counts, "shared_cuff_assumed": False}, gate_c)


@pytest.mark.parametrize(
    ("pairs", "ok"),
    [
        ([], True),
        ([[0, 1, 2]], True),
        ([[0, 1, 2], [0, 2, 3], [2, 1, 2]], True),  # row 2 shares both its cuffs
        ([[0, 1, 3]], False),  # row 2 lies between them
        ([[0, 3, 4]], False),  # three rows on that day
        ([[2, 1, 2], [0, 1, 2]], False),  # not sorted
        ([[0, 1, 2], [0, 1, 2]], False),
        ([[0, 2, 1]], False),
        ([[0, 0, 1]], False),
        ([[1, 1, 2]], False),  # one row on that day
        ([[3, 1, 2]], False),
        ([[0, 1]], False),
        ({}, False),
    ],
)
def test_shared_cuffs_of_cas_bp_join_neighbouring_rows(pairs, ok):
    gate_c = SimpleNamespace(
        dataset="cas_bp",
        manifest_sha256=CAS,
        code_commit="0" * 40,
        rules=SimpleNamespace(config={"seeds": {"outer": 20261209}}),
    )
    counts = {
        "schema_version": guard.UNMASK_COUNTS_SCHEMA,
        "dataset": "cas_bp",
        "gate_c_manifest_sha256": CAS,
        "git_commit": "0" * 40,
        "shared_cuff_assumed": True,
        "protocols": {
            "cas_bp": counts_block({"s1": [3, 1, 2]}, shared_cuff_pairs=pairs)
        },
    }
    if ok:
        check_unmask_counts(counts, gate_c)
        assert guard.count_sizes(counts, "cas_bp")["n_rows"] == 6
    else:
        with pytest.raises(LockManifestError, match="shared_cuff_pairs"):
            check_unmask_counts(counts, gate_c)
    with pytest.raises(LockManifestError, match="shared_cuff_assumed"):
        check_unmask_counts({**counts, "shared_cuff_assumed": None}, gate_c)


# ---------------------------------------------------------------------------
# Comparison with OSF, unblinding log
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"osf_sha256": "0" * 64}, "differs from the file"),
        ({"checked_by": " "}, "who did it"),
        ({"checked_on": "2027-03-02"}, "in the future"),
        ({"checked_on": "2027-02-20"}, "before the release record"),
        ({"checked_on": "1/3/2027"}, "YYYY-MM-DD"),
        ({"note": "ok"}, "exactly the fields"),
    ],
)
def test_the_comparison_with_osf_names_who_and_when(monkeypatch, changes, message):
    monkeypatch.setattr(guard, "_current_vn_date", lambda: date(2027, 3, 1))
    entry = {
        "checked_by": "annotator_a",
        "checked_on": "2027-03-01",
        "osf_sha256": AURORA,
    }
    given = {"expected_sha256": AURORA, "not_before": "2027-02-21"}
    assert verify_osf_check(entry, **given).checked_by == "annotator_a"
    assert verify_osf_check({**entry, "checked_on": "2027-02-21"}, **given)
    with pytest.raises(LockManifestError, match=message):
        verify_osf_check({**entry, **changes}, **given)


def test_the_unblinding_log_only_grows(tmp_path, monkeypatch):
    log = tmp_path / "log" / "unblind.jsonl"
    synced = []
    monkeypatch.setattr(
        guard.os, "fsync", lambda _: synced.append(log.read_bytes().count(b"\n"))
    )
    append_unblind_log(log, {"event": "labels_opened", "phase": 1})
    first = log.read_bytes()
    assert synced == [1]  # forced to disk, with the entry already in the file
    digest = append_unblind_log(log, {"event": "counts_written"})
    assert log.read_bytes().startswith(first)
    assert digest == sha256_bytes_file(log)
    lines = log.read_text("utf-8").splitlines()
    assert [json.loads(line)["event"] for line in lines] == [
        "labels_opened",
        "counts_written",
    ]
