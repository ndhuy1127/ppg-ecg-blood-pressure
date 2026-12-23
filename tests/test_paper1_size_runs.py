"""Files and commands of the type I error check (SAP paper 1 sections 2 and 7).

SYNTHETIC: a made-up folder laid out like Aurora-BP, a temporary locked repository and
``MadeUpRuns`` in place of the simulation, so that a complete check takes a moment.
"""

from __future__ import annotations

from dataclasses import replace
from itertools import product
import json
from types import SimpleNamespace

import numpy as np
import pytest

from software.data_io.aurora_bp import (
    AuroraBPReader,
    DryRunSummary,
    format_dev_pid_list,
)
import software.data_io.paper1_guard as guard_mod
from software.data_io.paper1_guard import (
    AccessStage,
    BlindingViolationError,
    LockManifestError,
    reset_dataset_source,
    sha256_bytes_file,
    verify_decision_level,
    verify_gate_c_manifest,
    write_canonical_json,
)
from software.evaluation import paper1_simulation as sim
from software.evaluation.paper1_inference import holm_two
from software.evaluation.paper1_size_runs import (
    DRY_RUN_SCHEMA,
    SOURCE_POOL_SCHEMA,
    build_aurora_source_pool,
    feature_names,
    gate_c_report,
    load_source_pool,
    write_decision_level,
)
from scripts import paper1_size_check
from tests.aurora_bp_fixture import (
    assert_no_forbidden_text,
    build_synthetic_aurora_dir,
    register_dev_lists,
)
from tests.paper1_lock_fixture import DROP, LockedRepo, counts_block

SLOPES = {"theta": (1.0, 0.7), "theta_zero": (2.0, 1.4)}  # SBP, DBP


class MadeUpRuns:
    """Stands in for ``Workers``. theta falls with c and theta zero with k in a
    straight line from 0.3; every point has a Monte Carlo SE of exactly 0.01. A
    p-value is uniform to the power ``bend`` x exp(-theta), or theta zero: it gets
    smaller with the effect, and a larger ``bend`` rejects more often everywhere."""

    def __init__(self, bend: float = 0.85):
        self.bend = bend
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def run(self, simulation, seed, rho, n_runs, points, p_values=False):
        self.calls.append((simulation, seed, rho, n_runs, points, p_values))
        rng = np.random.default_rng([seed, int(10 * rho), len(simulation.ids)])
        noise = rng.normal(size=n_runs)
        noise = (noise - noise.mean()) / noise.std(ddof=1) * 0.01 * n_runs**0.5
        results = []
        for *slopes, of_outcome in zip(*SLOPES.values(), points):
            theta = 0.3 - np.array(of_outcome) * slopes  # (points, theta / zero)
            result = np.full((n_runs, len(of_outcome), 4), np.nan)
            result[..., :2] = theta + noise[:, None, None]
            if p_values:
                uniform = rng.random((n_runs, *theta.shape))
                result[..., 2:] = uniform ** (self.bend * np.exp(-theta))
            results.append(result)
        return results


@pytest.fixture(autouse=True)
def _reset_single_source_guard():
    reset_dataset_source()
    yield
    reset_dataset_source()


@pytest.fixture(scope="module")
def locked(tmp_path_factory):
    """A locked repository with a verified Gate C for each technical acceptance."""
    repo = LockedRepo(tmp_path_factory.mktemp("size_runs"))
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(guard_mod, "_repo_root", lambda: repo.repo)
        gate_c = {}
        for acceptance in ("passed", "holdout_check_failed"):
            path, sha256 = repo.gate_c(signal=repo.signal_config(acceptance))
            named = json.loads(path.read_text("utf-8"))["gate_b_manifest_sha256"]
            gate_c[acceptance] = verify_gate_c_manifest(
                path,
                expected_manifest_sha256=sha256,
                expected_gate_b_manifest_sha256=named,
                dataset="aurora_bp",
            )
    return SimpleNamespace(repo=repo, gate_c=gate_c)


def pool_of(
    locked, *, acceptance="passed", dataset="aurora_bp", people=None, **changes
):
    """``(path, sha256)`` of a pool; without ``people``, 12 of Aurora-BP, two of them
    with no usable row."""
    gate_c = locked.gate_c[acceptance]
    if people is None:
        people = [
            {
                "pid": source.pid,
                "rows_by_day": [len(source.features)],
                "features": source.features.tolist(),
            }
            for source in sim.synthetic_sources("aurora_bp", 10, seed=3)
        ]
        people += [{"pid": f"z{i}", "rows_by_day": [0], "features": []} for i in (0, 1)]
    return locked.repo.save(
        "source_pool",
        {
            "schema_version": SOURCE_POOL_SCHEMA,
            "dataset": dataset,
            "protocol": {"aurora_bp": "oscillometric"}.get(dataset, dataset),
            "git_commit": gate_c.code_commit,
            "signal_config_sha256": gate_c.signal_config_sha256,
            "dev_list_sha256": "d" * 64,
            "n_development": 15,
            "features": feature_names(gate_c.rules.config),
            "people": people,
        },
        changes,
    )


def read_pool(locked, pool, *, acceptance="passed", dataset="aurora_bp", **changes):
    gate_c = locked.gate_c[acceptance]
    arguments = {
        "dataset": dataset,
        "signal_config_sha256": gate_c.signal_config_sha256,
        "git_commit": gate_c.code_commit,
        **changes,
    }
    return load_source_pool(pool[0], gate_c.rules.config, **arguments)


def naming(gate_c, pool):
    """``gate_c`` as if its manifest named this pool."""
    return replace(gate_c, source_pool_sha256=pool[1])


def dry_run_of(gate_c, **changes) -> dict:
    summary = DryRunSummary(
        protocol="oscillometric",
        seed=1,
        signal_config_sha256=gate_c.signal_config_sha256,
        signal_config_id="made_up",
        subjects_total=130,
        subjects_with_seated_row=120,
        subjects_with_baseline=110,
        subjects_scored=101,
        rows_scored=101,
        rows_processed=240,
        status_counts={"ok": 240},
        flag_counts={},
        error_type_counts={},
        analysis_error_type=None,
        elapsed_seconds=1.0,
    )
    return {
        "schema_version": DRY_RUN_SCHEMA,
        "dataset": "aurora_bp",
        "git_commit": gate_c.code_commit,
        **summary.to_dict(),
        **changes,
    }


# ---------------------------------------------------------------------------
# Source pool
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def aurora(tmp_path_factory):
    """All four oscillometric people as the development group: o00001 and o00002 have
    a usable pair, so has o00003 whose baseline cuff is not valid; the return file of
    o00004 cannot be read."""
    root = tmp_path_factory.mktemp("aurora")
    repo = LockedRepo(root / "locks")
    with pytest.MonkeyPatch.context() as patch:
        info = build_synthetic_aurora_dir(
            root / "aurora", patch, numeric_bp=True, full_waveforms=True
        )
        everybody = root / "dev_everybody.txt"
        everybody.write_bytes(format_dev_pid_list([f"o0000{i}" for i in range(1, 5)]))
        lists = {
            "small": (info["dev_list"], info["dev_list_sha256"]),
            "everybody": (everybody, sha256_bytes_file(everybody)),
        }
        patch.setattr(guard_mod, "_repo_root", lambda: repo.repo)
        gate_b, signal = repo.gate_b(), repo.signal_config()

        def register(which):
            path, sha256 = lists[which]
            register_dev_lists(
                patch, osc_sha=sha256, ausc_sha=info["dev_list_ausc_sha256"]
            )
            return [
                *("--dataset-dir", str(root / "aurora"), "--dev-list", str(path)),
                *("--gate-b-manifest", str(gate_b[0]), "--gate-b-sha256", gate_b[1]),
                *("--signal-config", str(signal[0])),
                *("--signal-config-sha256", signal[1]),
            ]

        yield SimpleNamespace(repo=repo, register=register, root=root)


def test_source_pool_holds_signals_only(aurora, tmp_path):
    arguments = aurora.register("everybody")
    output = tmp_path / "pool.json"
    assert (
        paper1_size_check.main(["source-pool", *arguments, "--output", str(output)])
        == 0
    )
    payload = json.loads(output.read_text("utf-8"))
    assert payload["features"] == [
        "time_variable",
        "delta_rise_time_ms",
        "delta_width_50_ms",
        "log_amplitude_ratio",
        "delta_ppg_hr_bpm",
        "delta_pat_ms",
    ]
    assert payload["git_commit"] == aurora.repo.head()
    assert (payload["n_development"], payload["protocol"]) == (4, "oscillometric")
    # Usable by signals alone: the cuff of o00003 is not looked at.
    assert [(p["pid"], p["rows_by_day"]) for p in payload["people"]] == [
        ("o00001", [1]),
        ("o00002", [1]),
        ("o00003", [1]),
        ("o00004", [0]),
    ]
    # Days between the two times of the file; the same waveform twice changes nothing.
    days = [person["features"][0][0] for person in payload["people"][:3]]
    np.testing.assert_allclose(days, [25.25 / 24, 1.0, 25.5 / 24])
    for person in payload["people"][:3]:
        np.testing.assert_allclose(person["features"][0][1:], 0, atol=1e-9)
    assert payload["people"][3]["features"] == []
    text = output.read_text("utf-8")
    assert_no_forbidden_text(text)
    assert "124.5" not in text and "70.0" not in text


def test_source_pool_needs_the_stage_the_config_and_a_clean_tree(aurora):
    arguments = dict(zip(*[iter(aurora.register("small"))] * 2))
    reader = AuroraBPReader(
        arguments["--dataset-dir"],
        "oscillometric",
        dev_list_path=arguments["--dev-list"],
    )
    with pytest.raises(LockManifestError, match="between Gate B and Gate C"):
        build_aurora_source_pool(reader)
    reader = AuroraBPReader(
        arguments["--dataset-dir"],
        "oscillometric",
        dev_list_path=arguments["--dev-list"],
        stage=AccessStage.GATE_B_TO_GATE_C,
        gate_b_manifest_path=arguments["--gate-b-manifest"],
        expected_gate_b_manifest_sha256=arguments["--gate-b-sha256"],
        signal_config_path=arguments["--signal-config"],
        expected_signal_config_sha256=arguments["--signal-config-sha256"],
    )
    assert len(build_aurora_source_pool(reader)["people"]) == 1  # the others are scored
    aurora.repo.write("notes.txt", "not committed")
    try:
        with pytest.raises(LockManifestError, match="clean"):
            build_aurora_source_pool(reader)
    finally:
        (aurora.repo.repo / "notes.txt").unlink()


def test_pool_file_is_checked_without_showing_a_value(locked):
    pool = read_pool(locked, pool_of(locked))
    assert (pool.n_development, len(pool.sources)) == (15, 10)
    assert pool.usable == (True,) * 10 + (False,) * 2
    good = json.loads(pool_of(locked)[0].read_text("utf-8"))["people"]
    text = [{**good[0], "features": [["SECRET", 0, 0, 0, 0, 0]]}, *good[1:]]
    for changes, message in (
        ({"dataset": "cas_bp"}, "Source pool dataset"),
        ({"git_commit": "0" * 40}, "Source pool git_commit"),
        ({"signal_config_sha256": "0" * 64}, "Source pool signal_config_sha256"),
        ({"features": ["time_variable"]}, "Source pool features"),
        ({"n_development": 11}, "is not possible"),
        ({"dev_list_sha256": "abc"}, "is not possible"),
        ({"dev_list_sha256": DROP}, "other fields"),
        ({"note": 1}, "other fields"),
        ({"people": good[::-1]}, "sorted by id"),
        ({"people": [good[0], *good]}, "sorted by id"),
        ({"people": [{**good[0], "rows_by_day": [2]}]}, "entry 0: needs 6 finite"),
        ({"people": [{**good[0], "rows_by_day": [1, 0]}]}, "entry 0: its rows"),
        ({"people": [{**good[0], "sbp": 120}]}, "entry 0: needs exactly"),
        ({"people": text}, "entry 0: needs 6 finite"),
    ):
        with pytest.raises(LockManifestError, match=message) as refused:
            read_pool(locked, pool_of(locked, **changes))
        assert "SECRET" not in str(refused.value) and "s000" not in str(refused.value)
    with pytest.raises(LockManifestError, match="Source pool SHA-256 mismatch"):
        read_pool(locked, pool_of(locked), expected_sha256="0" * 64)


def test_a_cas_bp_pool_keeps_days_and_shared_cuffs(locked):
    people = []
    for source in sim.synthetic_sources("cas_bp", 6):
        rows = np.bincount(source.rows.day, minlength=3).tolist()
        places = [(day, j) for day, n in enumerate(rows) for j in range(1, n + 1)]
        cuffs = source.rows.cuffs
        pairs = [
            [day, j - 1, j]
            for r, (day, j) in enumerate(places)
            if r and cuffs[r][0] == cuffs[r - 1][-1]
        ]
        person = {"pid": source.pid, "rows_by_day": rows, "shared_cuff_pairs": pairs}
        people.append(person | {"features": source.features.tolist()})
    made = pool_of(locked, dataset="cas_bp", people=people)
    pool = read_pool(locked, made, dataset="cas_bp")
    for read, source in zip(
        pool.sources, sim.synthetic_sources("cas_bp", 6), strict=True
    ):
        np.testing.assert_array_equal(read.features, source.features)
        for name in ("day", "day_slot", "cuffs"):
            np.testing.assert_array_equal(
                getattr(read.rows, name), getattr(source.rows, name)
            )
    apart = [{**person, "shared_cuff_pairs": [[0, 1, 3]]} for person in people]
    with pytest.raises(LockManifestError, match="entry 0: its rows"):
        read_pool(
            locked, pool_of(locked, dataset="cas_bp", people=apart), dataset="cas_bp"
        )


# ---------------------------------------------------------------------------
# Gate C report
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def report(locked):
    gate_c = locked.gate_c["passed"]
    pool = read_pool(locked, pool_of(locked))
    workers = MadeUpRuns()
    made = gate_c_report(
        gate_c.rules,
        pool,
        dry_run_of(gate_c),
        technical_acceptance="passed",
        workers=workers,
        log=lambda line: None,
    )
    of_n_c = [call for call in workers.calls if len(call[0].ids) == 101]
    power = [call for call in workers.calls if call[1] == 20261217]
    return SimpleNamespace(content=made, of_n_c=of_n_c, power=power, pool=pool)


def test_gate_c_report_checks_both_numbers_of_people(locked, report):
    content = report.content
    assert [check["n_subjects"] for check in content["size_checks"]] == [101, 61]
    assert content["seeds"] == {
        "boundary": 20261214,
        "check": 20261215,
        "confirm": 20261216,
        "power": 20261217,
    }
    assert content["git_commit"] == locked.gate_c["passed"].code_commit
    assert content["dry_run"]["subjects_scored"] == 101
    for check in content["size_checks"]:
        found = [(e["parameter"], e[e["parameter"]]) for e in check["boundaries"]]
        assert found == [("c", 0.4), ("k", 0.2), ("c", 0.5), ("k", 0.25)] * 2
        assert len(check["size_runs"]) == 192
        assert check["diagnostics"]["source_pool_sha256"] == report.pool.sha256
    retention = content["signal_retention"]
    assert (retention["n_structure"], retention["n_usable"]) == (12, 10)
    json.dumps(content, allow_nan=False)
    assert "s000" not in json.dumps(content)  # totals only


def test_every_part_of_the_check_runs_on_its_seed(report):
    """What is asked of the workers for n_C, in order (SAP section 7)."""
    calls = report.of_n_c
    asked = [(seed, rho, n_runs, p) for _, seed, rho, n_runs, _, p in calls]
    # Boundaries: coarse and fine grid of each scenario and rho, then the boundary
    # points again without the largest source.
    assert asked[:10] == [
        (20261214, rho, 2000, False)
        for rho in (0.0, 0.0, 0.6, 0.6, 0.0, 0.0, 0.6, 0.6, 0.0, 0.6)
    ]
    assert [len(call[0].sources) for call in calls[:10]] == [10] * 8 + [9] * 2
    assert calls[4][4][0][:3] == [(0.4, 0.0), (0.4, 0.25), (0.4, 0.5)]
    assert calls[8][4] == [[(0.4, 1.0), (0.4, 0.2)], [(0.5, 1.0), (0.5, 0.25)]]
    assert asked[10:14] == [
        (seed, rho, 2000, True) for seed in (20261215, 20261216) for rho in (0.0, 0.6)
    ]
    assert all(call[4] == calls[8][4] for call in calls[10:14])
    # Deep in H0 at rho = 0 on the seeds of the check.
    assert asked[14:] == [(20261215, 0.0, 2000, True)]
    assert calls[14][4] == [[(0.0, 1.0), (0.0, 0.0)]] * 2


def test_rates_deep_in_h0_are_compared_run_by_run(report):
    boundary, deep = (MadeUpRuns().run(*report.of_n_c[i]) for i in (10, 14))
    entries = report.content["null_side"]
    assert [(e["outcome"], e["scenario"], e["a"]) for e in entries] == list(
        product(("sbp", "dbp"), (1, 2), ("0.0125", "0.025"))
    )
    for entry in entries:
        j, s = ("sbp", "dbp").index(entry["outcome"]), entry["scenario"] - 1
        at_zero = deep[j][:, s, 2 + s] <= float(entry["a"])
        at_boundary = boundary[j][:, s, 2 + s] <= float(entry["a"])
        assert entry["n_reject"] == at_zero.sum()
        assert entry["n_reject_at_boundary"] == at_boundary.sum()
        change = at_zero.astype(int) - at_boundary.astype(int)
        assert entry["difference"] == pytest.approx(change.mean())
        assert entry["mc_se"] == pytest.approx(change.std(ddof=1) / 2000**0.5)
        assert entry["above_boundary"] == (change.mean() > 2 * entry["mc_se"])


def test_power_table_reads_the_claims_off_each_line(report):
    lines = report.content["power"]
    keys = [
        (line["denominator"], line["retention"], line["rho"], line["scenario"])
        for line in lines
    ]
    retention = (0.5, 0.6, 0.7, 0.8, 0.9)
    assert keys == list(
        product(("file_structure", "optical_quality"), retention, (0.0, 0.6), (1, 2))
    )
    assert {line["n_subjects"] for line in lines[:20]} == {250, 300, 350, 400, 450}
    line = lines[keys.index(("optical_quality", 0.7, 0.6, 2))]
    assert (line["n_subjects"], line["n_runs"]) == (156, 500)
    # c is the larger boundary of the two outcomes, k the coarse grid.
    points = [(0.5, k) for k in (0.0, 0.25, 0.5, 0.75, 1.0, 1.25, 1.5)]
    assert [(cell["c"], cell["k"]) for cell in line["cells"]] == points

    call = next(c for c in report.power if len(c[0].ids) == 156 and c[2] == 0.6)
    runs = MadeUpRuns().run(*call)
    claimed, theta_zero = np.zeros((2, 7)), np.zeros((2, 7))
    for i in range(7):
        column = 7 + i  # after the seven cells of scenario 1
        for run in range(500):
            joined = [runs[j][run, column, 2:].max() for j in range(2)]
            claimed[:, i] += list(holm_two(*joined, 0.025).values())
        theta_zero[:, i] = [runs[j][:, column, 1].mean() for j in range(2)]
    claimed /= 500
    for j, outcome in enumerate(("sbp", "dbp")):
        for i, cell in enumerate(line["cells"]):
            assert cell[outcome]["theta_zero"] == pytest.approx(theta_zero[j, i])
            assert cell[outcome]["theta_zero_mc_se"] == pytest.approx(0.01)
            assert cell[outcome]["claimed"] == {"0.025": pytest.approx(claimed[j, i])}
    # theta zero ends at 0.3 - 1.5 slope: -delta is on the grid, -2 delta is not.
    read = {(r["outcome"], r["effect_mmhg"]): r["claimed"] for r in line["claim_at"]}
    assert set(read) == {("sbp", -2.0), ("sbp", -4.0), ("dbp", -1.5), ("dbp", -3.0)}
    for j, (outcome, effect) in enumerate((("sbp", -2.0), ("dbp", -1.5))):
        expected = np.interp(effect, theta_zero[j][::-1], claimed[j][::-1])
        assert read[outcome, effect] == pytest.approx(expected)
        assert read[outcome, 2 * effect] is None


def test_power_is_also_read_at_the_level_that_replaces_the_nominal_one(locked):
    gate_c = locked.gate_c["passed"]
    made = gate_c_report(
        gate_c.rules,
        read_pool(locked, pool_of(locked)),
        dry_run_of(gate_c),
        technical_acceptance="passed",
        workers=MadeUpRuns(bend=0.96),
        log=lambda line: None,
    )
    check = made["size_checks"][0]
    assert check["status"] == "alpha_prime"
    levels = {
        level for line in made["power"] for level in line["cells"][0]["sbp"]["claimed"]
    }
    assert levels == {"0.025", check["alpha_one_sided"]}


def test_scenario_2_of_the_power_table_needs_the_two_c_of_its_rho(report):
    found = {
        (0.0, "sbp", 1): 0.4,
        (0.0, "dbp", 1): 0.7,
        (0.6, "sbp", 1): 0.6,
        (0.6, "dbp", 1): None,
        # Scenario 2 does not matter here, whether its k was found or not.
        (0.0, "sbp", 2): 0.9,
        (0.0, "dbp", 2): None,
    }
    boundaries = [
        {"rho": rho, "outcome": outcome, "scenario": scenario, "c": c}
        for (rho, outcome, scenario), c in found.items()
    ]
    check = SimpleNamespace(
        fields={"status": "descriptive_only", "boundaries": boundaries}
    )
    people = report.of_n_c[0][0]
    lines = sim.power_table(people, check, MadeUpRuns(), log=lambda line: None)
    of_scenario_2 = [line for line in lines if line["scenario"] == 2]
    assert len(lines) == 20 + 10 and len(of_scenario_2) == 10
    assert {line["rho"] for line in of_scenario_2} == {0.0}
    assert {cell["c"] for line in of_scenario_2 for cell in line["cells"]} == {0.7}


def test_nothing_is_simulated_when_the_technical_acceptance_failed(locked):
    gate_c = locked.gate_c["holdout_check_failed"]
    made = gate_c_report(
        gate_c.rules,
        read_pool(
            locked,
            pool_of(locked, acceptance="holdout_check_failed"),
            acceptance="holdout_check_failed",
        ),
        dry_run_of(gate_c),
        technical_acceptance="holdout_check_failed",
        workers=None,
    )
    for check in made["size_checks"]:
        assert check["reason_code"] == "technical_acceptance_failed"
        assert check["n_source_subjects"] is None and check["boundaries"] is None
    assert made["null_side"] is None and made["power"] is None
    assert made["signal_retention"]["share"] == pytest.approx(10 / 12)


def test_the_dry_run_must_be_the_one_of_this_pool(locked):
    gate_c = locked.gate_c["passed"]
    pool = read_pool(locked, pool_of(locked))
    for changes, message in (
        ({"git_commit": "0" * 40}, "Dry run git_commit"),
        ({"signal_config_sha256": "0" * 64}, "Dry run signal_config_sha256"),
        ({"protocol": "auscultatory"}, "Dry run protocol"),
        ({"pids": ["o00001"]}, r"fields differ: \['pids'\]"),
        ({"analysis_error_type": "KeyError"}, r"did not get through .*\(KeyError\)"),
    ):
        with pytest.raises(LockManifestError, match=message):
            gate_c_report(
                gate_c.rules,
                pool,
                dry_run_of(gate_c, **changes),
                technical_acceptance="passed",
                workers=None,
            )
    # The report is posted: nothing but totals that agree gets into it.
    for changes in (
        {"flag_counts": {"pid_o00001": 1}},
        {"status_counts": {"ok": 239, "error": 1}, "error_type_counts": {"o00001": 1}},
        {"status_counts": {"ok": 239}},
        {"error_type_counts": {"ValueError": 1}},
        {"error_type_counts": ["o00001"]},
        {"rows_scored": "o00001"},
        {"subjects_scored": None},
        {"subjects_scored": 111},  # more than have a baseline
    ):
        with pytest.raises(BlindingViolationError, match="totals"):
            gate_c_report(
                gate_c.rules,
                pool,
                dry_run_of(gate_c, **changes),
                technical_acceptance="passed",
                workers=None,
            )


@pytest.mark.parametrize("acceptance", ["passed", "holdout_check_failed"])
def test_gate_c_is_finished_with_nobody_scored(locked, acceptance):
    gate_c = locked.gate_c[acceptance]
    made = gate_c_report(
        gate_c.rules,
        read_pool(
            locked, pool_of(locked, acceptance=acceptance), acceptance=acceptance
        ),
        dry_run_of(gate_c, subjects_scored=0, rows_scored=0),
        technical_acceptance=acceptance,
        workers=MadeUpRuns(),
        log=lambda line: None,
    )
    reason = {
        "passed": "no_estimable_subjects",
        "holdout_check_failed": "technical_acceptance_failed",
    }[acceptance]
    for check in made["size_checks"]:
        assert (check["n_subjects"], check["reason_code"]) == (0, reason)
    assert made["signal_retention"]["share"] == pytest.approx(10 / 12)


# ---------------------------------------------------------------------------
# Decision file
# ---------------------------------------------------------------------------


def write_decision(
    locked, path, *, acceptance="passed", counts=None, pool=None, bend=0.85
):
    pool = pool or pool_of(locked, acceptance=acceptance)
    gate_c = naming(locked.gate_c[acceptance], pool)
    workers = MadeUpRuns(bend)
    level = write_decision_level(
        path,
        gate_c=gate_c,
        counts_file_path=(counts or locked.repo.counts(gate_c))[0],
        source_pool_path=pool[0],
        workers=workers,
        log=lambda line: None,
    )
    return level, workers


@pytest.mark.parametrize(
    ("bend", "status"),
    [(0.85, "nominal"), (0.96, "alpha_prime"), (2, "descriptive_only")],
)
def test_the_decision_file_of_a_complete_check_is_accepted(
    locked, tmp_path, bend, status
):
    level, workers = write_decision(locked, tmp_path / "decision.json", bend=bend)
    assert level.status == status
    content = json.loads((tmp_path / "decision.json").read_text("utf-8"))
    assert (content["n_subjects"], content["n_with_rows"]) == (60, 48)
    assert content["diagnostics"]["n_estimable_subjects"] == 48
    # The people, folds and rows of the counts file are the ones simulated.
    people = workers.calls[0][0]
    assert len(people.ids) == 60 and people.with_rows.size == 48
    assert people.rows is not None and len(people.sources) == 10
    # Read back by anybody else, and refused once a number is changed.
    gate_c = locked.gate_c["passed"]
    arguments = {
        "gate_c": naming(gate_c, pool_of(locked)),
        "counts_file_path": level_counts(locked, content),
        "n_development": 15,
    }
    verify_decision_level(
        tmp_path / "decision.json", expected_sha256=level.sha256, **arguments
    )
    with pytest.raises(LockManifestError, match="not the one of the Gate C manifest"):
        verify_decision_level(
            tmp_path / "decision.json",
            expected_sha256=level.sha256,
            **{**arguments, "gate_c": gate_c},
        )
    content["boundaries"][0]["grid"][0]["estimate"] += 0.001
    changed = write_canonical_json(tmp_path / "changed.json", content)
    with pytest.raises(LockManifestError):
        verify_decision_level(
            tmp_path / "changed.json", expected_sha256=changed, **arguments
        )


def level_counts(locked, content):
    """The counts file a decision names."""
    return next(
        path
        for path in locked.repo.outside.glob("counts_*.json")
        if sha256_bytes_file(path) == content["counts_file_sha256"]
    )


def test_the_decision_run_stops_early_with_its_reason(locked, tmp_path):
    failed, workers = write_decision(
        locked, tmp_path / "failed.json", acceptance="holdout_check_failed"
    )
    assert failed.reason_code == "technical_acceptance_failed" and not workers.calls
    nobody = [
        {"pid": "a", "rows_by_day": [0], "features": []},
        {"pid": "b", "rows_by_day": [0], "features": []},
    ]
    empty, workers = write_decision(
        locked, tmp_path / "empty.json", pool=pool_of(locked, people=nobody)
    )
    assert empty.reason_code == "empty_source_pool" and not workers.calls
    few = {f"o{i}": [1] for i in range(9)}
    counts = locked.repo.counts(
        locked.gate_c["passed"],
        protocols={"auscultatory": [], "oscillometric": counts_block(few)},
    )
    stopped, workers = write_decision(locked, tmp_path / "few.json", counts=counts)
    assert stopped.reason_code == "no_estimable_subjects" and not workers.calls


def test_the_decision_run_takes_the_pool_of_the_manifest(locked, tmp_path):
    gate_c = locked.gate_c["passed"]
    pool, of_another_commit = pool_of(locked), pool_of(locked, git_commit="0" * 40)
    arguments = {
        "gate_c": naming(gate_c, pool),
        "counts_file_path": locked.repo.counts(gate_c)[0],
        "source_pool_path": pool[0],
        "workers": MadeUpRuns(),
        "log": lambda line: None,
    }
    for changes, message in (
        ({"gate_c": gate_c}, "Source pool SHA-256 mismatch"),
        ({"source_pool_path": of_another_commit[0]}, "Source pool SHA-256 mismatch"),
        (
            {
                "gate_c": naming(gate_c, of_another_commit),
                "source_pool_path": of_another_commit[0],
            },
            "Source pool git_commit",
        ),
    ):
        with pytest.raises(LockManifestError, match=message):
            write_decision_level(tmp_path / "new.json", **{**arguments, **changes})
    assert not (tmp_path / "new.json").exists()
    (tmp_path / "old.json").write_text("{}")
    with pytest.raises(FileExistsError):
        write_decision_level(tmp_path / "old.json", **arguments)
    assert not arguments["workers"].calls


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


def test_commands_from_the_dry_run_to_the_decision_file(
    aurora, tmp_path, capsys, monkeypatch
):
    """Every command once. Two scored people are too few for the check; only the power
    table, which has its own numbers of people, asks for runs."""
    workers = MadeUpRuns()
    monkeypatch.setattr(paper1_size_check, "Workers", lambda processes: workers)
    data = aurora.register("small")
    locks = data[4:]
    files = {
        name: tmp_path / f"{name}.json"
        for name in ("dry_run", "pool", "report", "level")
    }

    def run(command, *arguments, output):
        reset_dataset_source()
        full = [command, *arguments, "--output", str(files[output])]
        assert paper1_size_check.main(full) == 0
        printed = capsys.readouterr().out
        assert sha256_bytes_file(files[output]) in printed
        return json.loads(files[output].read_text("utf-8"))

    dry_run = run("dry-run", *data, "--protocol", "oscillometric", output="dry_run")
    assert (dry_run["subjects_scored"], dry_run["schema_version"]) == (
        2,
        DRY_RUN_SCHEMA,
    )
    run("source-pool", *data, output="pool")
    simulated = ("--source-pool", str(files["pool"]))
    report = run(
        "gate-c",
        *locks,
        "--dry-run",
        str(files["dry_run"]),
        *simulated,
        output="report",
    )
    assert [check["n_subjects"] for check in report["size_checks"]] == [2, 2]
    assert report["size_checks"][0]["reason_code"] == "no_estimable_subjects"
    # Without a boundary c there is no scenario 2.
    assert [line["scenario"] for line in report["power"]] == [1] * 20
    assert {call[1] for call in workers.calls} == {20261217}

    gate_b_sha = locks[locks.index("--gate-b-sha256") + 1]
    signal = (locks[locks.index("--signal-config") + 1], locks[-1])
    gate_b = locks[locks.index("--gate-b-manifest") + 1]
    gate_c = aurora.repo.gate_c(
        signal_config_path=signal[0],
        signal_config_sha256=signal[1],
        gate_b_manifest_path=gate_b,
        gate_b_manifest_sha256=gate_b_sha,
        source_pool_sha256=sha256_bytes_file(files["pool"]),
    )
    verified = verify_gate_c_manifest(
        gate_c[0],
        expected_manifest_sha256=gate_c[1],
        expected_gate_b_manifest_sha256=gate_b_sha,
        dataset="aurora_bp",
    )
    counts = aurora.repo.counts(
        verified,
        protocols={
            "auscultatory": [],
            "oscillometric": counts_block({"o00002": [1], "o00003": [0]}),
        },
    )
    level = run(
        "decision",
        *("--gate-c-manifest", str(gate_c[0]), "--gate-c-sha256", gate_c[1]),
        *("--gate-b-sha256", gate_b_sha, "--counts", str(counts[0]), *simulated),
        output="level",
    )
    assert level["status"] == "descriptive_only"


def test_output_goes_to_a_new_file_outside_the_repository(tmp_path, capsys):
    old = tmp_path / "old.json"
    old.write_text("{}")
    base = ["--dataset-dir", "x", "--dev-list", "x", "--gate-b-manifest", "x"]
    base += ["--gate-b-sha256", "x", "--signal-config", "x"]
    base += ["--signal-config-sha256", "x", "--output"]
    inside = paper1_size_check.REPO / "tmp" / "pool.json"
    for output, message in (
        (inside, "inside a Git repository"),
        (old, "never overwritten"),
    ):
        with pytest.raises(SystemExit):
            paper1_size_check.main(["source-pool", *base, str(output)])
        assert message in " ".join(capsys.readouterr().err.split())
