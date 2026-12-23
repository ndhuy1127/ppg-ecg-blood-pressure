"""A small locked repository for the tests of the paper 1 gates (SYNTHETIC).

``LockedRepo`` is a real Git repository in a temporary folder: a stand-in SAP, the
real analysis config, one code file and an environment lock. The files that live
outside Git (manifests, signal config, release record, decision file) go to a folder
beside it. Every builder writes a valid file and returns ``(path, sha256)``; keyword
arguments replace fields, ``DROP`` removes one, so a test shows only what is wrong.
"""

from __future__ import annotations

from collections.abc import Mapping
from functools import lru_cache
import json
from pathlib import Path
import platform
import subprocess

import numpy as np

from software._provenance import text_file_sha256
from software.data_io.aurora_bp import SEED_OUTER
from software.data_io.paper1_guard import (
    COUNTS_PROTOCOLS,
    DECISION_LEVEL_SCHEMA,
    DECISION_PROTOCOL,
    ENV_LOCK_SCHEMA,
    EXPECTED_OUTCOMES,
    EXPECTED_RHOS,
    EXPECTED_SCENARIOS,
    EXPECTED_SEED_SETS,
    EXPECTED_SEEDS,
    EXPECTED_SIZE_A_VALUES,
    GATE_B_SCHEMA,
    GATE_C_SCHEMA,
    RELEASE_RECORD_SCHEMA,
    SIZE_N_RUNS,
    UNMASK_COUNTS_SCHEMA,
    VerifiedGateC,
    clopper_pearson_upper_95,
    decision_from_size_runs,
    write_canonical_json,
)
from software.evaluation.paper1_models import outer_folds
from software.feature_extraction.paper1_aurora import (
    PAPER1_CONFIGS,
    signal_config_payload,
)

REPO = Path(__file__).resolve().parents[1]
SAP_PATH = "docs/protocol/sap_paper1_v0.md"
CONFIG_PATH = "configs/analysis/paper1_analysis_v1.json"
CODE_PATH = "software/data_io/aurora_bp.py"
ENV_PATH = "configs/analysis/paper1_env_lock.json"
DROP = object()


class LockedRepo:
    """See the module docstring. ``use`` points the guard at this repository."""

    def __init__(self, root: Path) -> None:
        self.repo = root / "repo"
        self.outside = root / "outside_git"
        self.repo.mkdir(parents=True)
        self.outside.mkdir()
        self.git("init", "-q")
        self.git("config", "user.email", "test@example.com")
        self.git("config", "user.name", "Test")
        self.write(SAP_PATH, "# SAP of paper 1, locked\n")
        self.write(CONFIG_PATH, (REPO / CONFIG_PATH).read_text(encoding="utf-8"))
        self.sap_commit = self.commit("lock the SAP and the config")
        self.write(CODE_PATH, "# locked code\n")
        env = {
            "schema_version": ENV_LOCK_SCHEMA,
            "python": platform.python_version(),
            "packages": {"numpy": np.__version__},
        }
        self.write(ENV_PATH, json.dumps(env, indent=2) + "\n")
        self.commit("lock the code")

    def git(self, *args: str) -> str:
        return subprocess.check_output(
            ["git", *args], cwd=self.repo, text=True, stderr=subprocess.DEVNULL
        ).strip()

    def write(self, rel: str, text: str) -> None:
        target = self.repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")

    def commit(self, message: str) -> str:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        return self.head()

    def head(self) -> str:
        return self.git("rev-parse", "HEAD")

    def sha(self, rel: str) -> str:
        return text_file_sha256(self.repo / rel)

    def save(self, name: str, payload: Mapping, changes: Mapping = {}) -> tuple:
        content = {**payload, **changes}
        content = {key: value for key, value in content.items() if value is not DROP}
        path = self.outside / f"{name}_{len(list(self.outside.iterdir()))}.json"
        return path, write_canonical_json(path, content)

    def gate_b(self, **changes) -> tuple[Path, str]:
        return self.save(
            "gate_b",
            {
                "schema_version": GATE_B_SCHEMA,
                "sap_commit": self.sap_commit,
                "sap_path": SAP_PATH,
                "sap_sha256": self.sha(SAP_PATH),
                "config_path": CONFIG_PATH,
                "config_sha256": self.sha(CONFIG_PATH),
                "osf_registration": "https://osf.io/synthetic",
            },
            changes,
        )

    def signal_config(self, acceptance: str = "passed", **changes) -> tuple[Path, str]:
        payload = signal_config_payload(
            PAPER1_CONFIGS[0],
            dataset="aurora_bp",
            fixed_ppg_polarity=1,
            technical_acceptance=acceptance,
        )
        return self.save("signal_config", payload, changes)

    def amendment(self, number: int, applies: str, config: str = "không") -> str:
        """Write (not commit) one amendment and return its path."""
        rel = f"docs/protocol/sap_paper1_amendment_{number:02d}.md"
        self.write(
            rel,
            f"# Bản sửa {number:02d}\n\nBộ dữ liệu áp dụng: {applies}\n"
            f"Config kèm theo: {config}\n\nLý do: thử.\n",
        )
        return rel

    def gate_c(
        self,
        *,
        signal: tuple[Path, str] | None = None,
        amended_by: tuple[str, ...] = (),
        config: str = CONFIG_PATH,
        **changes,
    ) -> tuple[Path, str]:
        gate_b_path, gate_b_sha = self.gate_b()
        signal_path, signal_sha = signal or self.signal_config()
        return self.save(
            "gate_c",
            {
                "schema_version": GATE_C_SCHEMA,
                "dataset": "aurora_bp",
                "gate_b_manifest_path": gate_b_path.name,
                "gate_b_manifest_sha256": gate_b_sha,
                "amendments": [
                    {"path": rel, "sha256": self.sha(rel)} for rel in amended_by
                ],
                "effective_config_path": config,
                "effective_config_sha256": self.sha(config),
                "signal_config_path": signal_path.name,
                "signal_config_sha256": signal_sha,
                "code_commit": self.head(),
                "code_files": {CODE_PATH: self.sha(CODE_PATH)},
                "env_lock_path": ENV_PATH,
                "env_lock_sha256": self.sha(ENV_PATH),
            },
            changes,
        )

    def release(self, gate_c_sha: str, **changes) -> tuple[Path, str]:
        return self.save(
            "release",
            {
                "schema_version": RELEASE_RECORD_SCHEMA,
                "created_date": "2027-02-10",
                "aurora_gate_c_manifest_sha256": gate_c_sha,
                "cas_bp_state": "gate_c_passed",
                "cas_bp_gate_c_manifest_sha256": "a" * 64,
            },
            changes,
        )

    def counts(self, gate_c: VerifiedGateC, **changes) -> tuple[Path, str]:
        """Three people of each protocol, two of them with a scored row."""
        return self.save(
            "counts",
            {
                "schema_version": UNMASK_COUNTS_SCHEMA,
                "dataset": gate_c.dataset,
                "gate_c_manifest_sha256": gate_c.manifest_sha256,
                "git_commit": gate_c.code_commit,
                "protocols": {
                    protocol: counts_block(
                        {f"{protocol[0]}{i:05d}": [int(i < 2)] for i in range(3)}
                    )
                    for protocol in COUNTS_PROTOCOLS[gate_c.dataset]
                },
            },
            changes,
        )

    def decision(
        self,
        gate_c: VerifiedGateC,
        counts: tuple[Path, str],
        *,
        size_runs: list[dict] | None = None,
        **changes,
    ) -> tuple[Path, str]:
        """A decision file for ``counts``; a complete run unless changed."""
        protocol = DECISION_PROTOCOL[gate_c.dataset]
        block = json.loads(counts[0].read_text("utf-8"))["protocols"][protocol]
        rows = [sum(person["scored_rows_by_day"]) for person in block]
        size_runs = size_runs or make_size_runs()
        decision = decision_from_size_runs(size_runs)
        return self.save(
            "decision",
            {
                "schema_version": DECISION_LEVEL_SCHEMA,
                "dataset": gate_c.dataset,
                "protocol": protocol,
                "counts_file_sha256": counts[1],
                "gate_c_manifest_sha256": gate_c.manifest_sha256,
                "git_commit": gate_c.code_commit,
                "seeds": EXPECTED_SEEDS,
                "n_subjects": len(rows),
                "n_with_rows": sum(n > 0 for n in rows),
                "n_rows": sum(rows),
                "n_source_subjects": 40,
                "boundaries": make_boundaries(),
                "size_runs": size_runs,
                "criteria": list(decision.criteria),
                "alpha_prime_search": decision.alpha_prime_search,
                "diagnostics": {},
                "status": decision.status,
                "reason_code": decision.reason_code,
                "alpha_one_sided": decision.alpha_one_sided,
                "holm_levels": (
                    None if decision.holm_levels is None else list(decision.holm_levels)
                ),
            },
            changes,
        )


def counts_block(rows_by_day: Mapping[str, list[int]], **extra) -> list[dict]:
    """One protocol block of a counts file; ``extra`` adds a field to everybody."""
    folds = outer_folds(rows_by_day, SEED_OUTER)
    return [
        {"pid": pid, "outer_fold": folds[pid], "scored_rows_by_day": rows, **extra}
        for pid, rows in sorted(rows_by_day.items())
    ]


def make_boundaries(*, bracketed: bool = True) -> list[dict]:
    """The eight boundaries; with ``bracketed=False`` the last one is not found."""
    boundaries = [
        {"rho": rho, "outcome": outcome, "scenario": scenario, "bracketed": True}
        for rho in EXPECTED_RHOS
        for outcome in EXPECTED_OUTCOMES
        for scenario in EXPECTED_SCENARIOS
    ]
    boundaries[-1]["bracketed"] = bracketed
    return boundaries


_upper = lru_cache(maxsize=None)(clopper_pearson_upper_95)


def size_runs_from(counts: Mapping[tuple, int]) -> list[dict]:
    """``size_runs`` from ``{(seed_set, rho, outcome, scenario, a): rejections}``."""
    return [
        {
            "seed_set": seed_set,
            "rho": rho,
            "outcome": outcome,
            "scenario": scenario,
            "a": level,
            "n_runs": SIZE_N_RUNS,
            "n_reject": n_reject,
            "cp_upper": _upper(n_reject, SIZE_N_RUNS),
        }
        for (seed_set, rho, outcome, scenario, level), n_reject in counts.items()
    ]


def make_size_runs(
    check: Mapping[str, int] = {}, confirm: Mapping[str, int] = {}
) -> list[dict]:
    """The same rejections for every rho, outcome and scenario: ``check[a]`` or
    ``confirm[a]``; a level that is not given has the count of the one below it."""
    counts = {}
    for seed_set, given in zip(EXPECTED_SEED_SETS, (check, confirm), strict=True):
        current = 0
        for level in sorted(EXPECTED_SIZE_A_VALUES, key=float):
            current = given.get(level, current)
            for rho in EXPECTED_RHOS:
                for outcome in EXPECTED_OUTCOMES:
                    for scenario in EXPECTED_SCENARIOS:
                        counts[seed_set, rho, outcome, scenario, level] = current
    return size_runs_from(counts)
