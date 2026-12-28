"""Governance guards for paper 1 (SAP paper 1 sections 2, 7 and 12, 2026-12-23).

Shared by Aurora-BP and CAS-BP so both datasets enforce the exact same blinding,
single-source isolation, release-order, and lock-manifest rules:

- Process-level single-source guard: one run loads at most one dataset source.
- Three-stage access control: ``PRE_GATE_B`` (default blinded),
  ``GATE_B_TO_GATE_C`` (SAP locked, dry-run only on synthetic seed labels), and
  unblinding in two phases (``UNBLINDED_COUNT`` then ``UNBLINDED_ANALYSIS``).
- Hashing convention (SAP section 2, 2026-12-20):
  - Git-tracked files (SAP, config, code, env lock): LF-normalised text SHA-256
    via ``software._provenance.text_file_sha256``.
  - Files outside Git (Gate B/C manifests, release record, counts file, decision
    level file, PID lists, raw data): exact raw-byte SHA-256 via
    ``sha256_bytes_file`` (no CRLF->LF normalisation).
- Lock verification resolves repository root, Python version, and installed
  package versions internally (callers cannot inject fake values) and requires
  OSF-anchored expected SHA-256 digests.
- ``resolve_effective_rules`` finds the amendments that apply to one dataset and
  the analysis config in force (section 12); a Gate C manifest has to list exactly
  those, plus the signal configuration that runs.
- ``verify_release_record`` enforces ``paper1-release-v1`` (the three states of
  CAS-BP) before both Phase 1 (count) and Phase 2 (analysis) of either dataset.
- ``decision_from_size_runs`` is the decision rule of section 7 on rejection
  counts; ``verify_decision_level`` recomputes it and compares every derived field
  of ``paper1-decision-level-v1`` (boundary search on its recorded grid, bounds,
  criteria (a)/(b), alpha-prime search, confirmation, ``status``, levels), the counts
  file and the technical acceptance.
- ``check_unmask_counts``: the counts file to the letter, both before it is written
  and before Phase 2.
- ``append_unblind_log``: an append-only log; a reader that can see labels writes
  its entry before the first label is read.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field as dataclass_field
from datetime import date, datetime, timedelta, timezone
from enum import Enum
import hashlib
from importlib.metadata import PackageNotFoundError, version as pkg_version
import json
import math
import os
from pathlib import Path
import platform
import re
import subprocess
import threading
import unicodedata

from scipy.stats import beta as beta_dist

from software._provenance import strict_json, text_file_sha256, text_sha256
from software.evaluation.paper1_boundary import (
    PARAMETERS,
    SearchState,
    boundary_entry,
    replay_search,
)
from software.evaluation.paper1_models import outer_folds, plan_folds
from software.feature_extraction.paper1_aurora import (
    LockedSignalConfig,
    SignalConfigError,
    parse_signal_config,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
VN_TZ = timezone(timedelta(hours=7))
DATASETS = ("aurora_bp", "cas_bp")
# Last day CAS-BP can be received, and last day it can pass its Gate C (SAP
# section 2). The states that depend on them are valid from the day after.
CAS_BP_CUTOFF_DATE = date(2027, 2, 20)
CAS_BP_GATE_C_DEADLINE = date(2027, 3, 14)

GATE_B_SCHEMA = "paper1-gate-b-lock-v1"
GATE_C_SCHEMA = "paper1-gate-c-lock-v1"
RELEASE_RECORD_SCHEMA = "paper1-release-v1"
UNMASK_COUNTS_SCHEMA = "paper1-unmask-counts-v1"
DECISION_LEVEL_SCHEMA = "paper1-decision-level-v1"
ENV_LOCK_SCHEMA = "paper1-env-lock-v1"
UNBLIND_LOG_SCHEMA = "paper1-unblind-log-v1"

# The two files a Gate B manifest locks.
SAP_PATH_PATTERN = re.compile(r"docs/protocol/sap_paper1_v\d+\.md")
CONFIG_PATH_PATTERN = re.compile(r"configs/analysis/paper1_analysis_v\d+\.json")

# What the SAP has to say before it is locked: its status, and the day foot v1 was
# approved for paper 1 (SAP section 5). Neither can be added after the lock.
SAP_STATUS_PREFIX = "> **Trạng thái:"
SAP_FOOT_APPROVAL = re.compile(r"Foot v1 cho bài 1: duyệt 20\d{2}-\d{2}-\d{2}\b")

# Amendments after the lock (SAP section 12): one numbered file each, with two
# lines the code reads.
AMENDMENT_DIR = "docs/protocol"
AMENDMENT_PREFIX = "sap_paper1_amendment"
AMENDMENT_DATASET_LINE = "Bộ dữ liệu áp dụng:"
AMENDMENT_CONFIG_LINE = "Config kèm theo:"
AMENDMENT_NO_CONFIG = "không"
AMENDMENT_DATASETS = {
    "Aurora-BP": ("aurora_bp",),
    "CAS-BP": ("cas_bp",),
    "cả hai": ("aurora_bp", "cas_bp"),
}

# Release record: the fields each state adds to the common ones.
RELEASE_COMMON_KEYS = frozenset(
    {
        "schema_version",
        "created_date",
        "aurora_gate_c_manifest_sha256",
        "cas_bp_state",
    }
)
CAS_BP_RELEASE_STATES: dict[str, frozenset[str]] = {
    "gate_c_passed": frozenset({"cas_bp_gate_c_manifest_sha256"}),
    "not_received_by_cutoff": frozenset(),
    "excluded": frozenset(
        {"cas_bp_exclusion_reason", "cas_bp_exclusion_record_sha256"}
    ),
}
CAS_BP_EXCLUSION_REASONS = (
    "access_denied",
    "label_unit",
    "side_by_side_refused",
    "gate_c_deadline_missed",
)

# ``paper1-unmask-counts-v1``: protocol blocks and later days of each dataset.
COUNTS_PROTOCOLS = {
    "aurora_bp": ("auscultatory", "oscillometric"),
    "cas_bp": ("cas_bp",),
}
COUNTS_DAYS = {"aurora_bp": 1, "cas_bp": 3}
# The one protocol block of the counts file whose type I error is checked (SAP
# sections 2 and 3.2).
DECISION_PROTOCOL = {"aurora_bp": "oscillometric", "cas_bp": "cas_bp"}
DECISION_STATUSES = ("nominal", "alpha_prime", "descriptive_only")
# Reasons that stop before the size runs, in the order they are looked at.
EARLY_STOP_REASON_CODES = (
    "technical_acceptance_failed",
    "empty_source_pool",
    "no_estimable_subjects",
    "boundary_not_bracketed",
)
POST_SIZE_DESCRIPTIVE_REASONS = (
    "no_alpha_prime_candidate",
    "alpha_prime_confirmation_failed",
)
ALL_REASON_CODES = (
    None,
    "nominal_failed",
    *EARLY_STOP_REASON_CODES,
    *POST_SIZE_DESCRIPTIVE_REASONS,
)
DECISION_LEVEL_KEYS = frozenset(
    {
        "schema_version",
        "dataset",
        "protocol",
        "counts_file_sha256",
        "gate_c_manifest_sha256",
        "git_commit",
        "seeds",
        "n_subjects",
        "n_with_rows",
        "n_rows",
        "n_source_subjects",
        "boundaries",
        "size_runs",
        "criteria",
        "alpha_prime_search",
        "diagnostics",
        "status",
        "reason_code",
        "alpha_one_sided",
        "holm_levels",
    }
)

SIZE_RUN_KEYS = frozenset(
    {
        "seed_set",
        "rho",
        "outcome",
        "scenario",
        "a",
        "n_runs",
        "n_reject",
        "cp_upper",
    }
)
DIAGNOSTIC_KEYS = frozenset(
    {
        "sd_sum_ppg_features",
        "r2_pat_on_ppg_and_time",
        "n_estimable_subjects",
        "source_pool_sha256",
        "false_claims",
        "elapsed_seconds",
    }
)

# SAP paper 1 section 7 (decimal strings so grid matching never uses float equality).
NOMINAL_ALPHA_STR = "0.025"
NOMINAL_HALF_ALPHA_STR = "0.0125"
ALPHA_PRIME_GRID: tuple[tuple[str, str], ...] = (
    ("0.0225", "0.01125"),
    ("0.02", "0.01"),
    ("0.0175", "0.00875"),
    ("0.015", "0.0075"),
    ("0.0125", "0.00625"),
    ("0.01", "0.005"),
)
ALPHA_PRIME_HALF_MAP: dict[str, str] = {
    NOMINAL_ALPHA_STR: NOMINAL_HALF_ALPHA_STR,
    **dict(ALPHA_PRIME_GRID),
}
EXPECTED_SIZE_A_VALUES: frozenset[str] = frozenset(
    {NOMINAL_ALPHA_STR, NOMINAL_HALF_ALPHA_STR}
    | {a for pair in ALPHA_PRIME_GRID for a in pair}
)
EXPECTED_SIZE_RUNS_COUNT = 2 * 2 * 2 * 2 * len(EXPECTED_SIZE_A_VALUES)  # 192
EXPECTED_SEEDS = {"boundary": 20261214, "check": 20261215, "confirm": 20261216}
EXPECTED_RHOS = (0.0, 0.6)
EXPECTED_OUTCOMES = ("sbp", "dbp")
EXPECTED_SCENARIOS = (1, 2)
EXPECTED_SEED_SETS = ("check", "confirm")
SIZE_CEILING = 0.0375
POINT_CEILING = 0.025
SIZE_N_RUNS = 2000

_HASH_CHUNK_BYTES = 1024 * 1024  # 1 MiB streaming chunks for multi-GB archives
_HEX_CHARS = frozenset("0123456789abcdef")

_SOURCE_LOCK = threading.Lock()
_ACTIVE_SOURCE: str | None = None


class Paper1GuardError(RuntimeError):
    """Base error for paper 1 data-governance violations."""


class DatasetSourceConflictError(Paper1GuardError):
    """Raised when a process attempts to load more than one dataset source."""


class BlindingViolationError(Paper1GuardError):
    """Raised when blinded data or out-of-dev subjects are accessed prematurely."""


class LockManifestError(Paper1GuardError):
    """Raised when Gate B, Gate C, release, or decision-level verification fails."""


class AccessStage(str, Enum):
    """Paper 1 data-access stages (SAP paper 1 section 2)."""

    PRE_GATE_B = "pre_gate_b"
    GATE_B_TO_GATE_C = "gate_b_to_gate_c"
    UNBLINDED_COUNT = "unblinded_count"
    UNBLINDED_ANALYSIS = "unblinded_analysis"


def _repo_root() -> Path:
    """Resolve the repository root internally (monkeypatchable in tests only)."""
    return REPO_ROOT


def _current_python_version() -> str:
    """Return the running Python version (monkeypatchable in tests only)."""
    return platform.python_version()


def _installed_package_version(package_name: str) -> str:
    """Return installed package version (monkeypatchable in tests only)."""
    return pkg_version(package_name)


def _current_vn_date() -> date:
    """Return today's date in Vietnam time (UTC+07:00)."""
    return datetime.now(VN_TZ).date()


def claim_dataset_source(source: str) -> str:
    """Bind the current process to a single dataset source (e.g. ``aurora_bp``).

    Calling again with the same canonical source name is allowed; calling with a
    different source raises ``DatasetSourceConflictError``.
    """
    if not isinstance(source, str) or not source.strip():
        raise ValueError("dataset source name must be a non-empty string")
    canonical = source.strip().lower()
    global _ACTIVE_SOURCE
    with _SOURCE_LOCK:
        if _ACTIVE_SOURCE is None:
            _ACTIVE_SOURCE = canonical
            return _ACTIVE_SOURCE
        if _ACTIVE_SOURCE != canonical:
            raise DatasetSourceConflictError(
                f"Single-source guard: process already bound to {_ACTIVE_SOURCE!r}; "
                f"refusing to load second dataset source {canonical!r} "
                "(SAP paper 1 section 2, DUA non-combination rule)"
            )
        return _ACTIVE_SOURCE


def active_dataset_source() -> str | None:
    """Return the dataset source currently bound to this process, or None."""
    with _SOURCE_LOCK:
        return _ACTIVE_SOURCE


def reset_dataset_source() -> None:
    """Clear the process-level dataset source binding (for test isolation only)."""
    global _ACTIVE_SOURCE
    with _SOURCE_LOCK:
        _ACTIVE_SOURCE = None


def is_hex_sha256(value: object) -> bool:
    """Whether ``value`` is a 64-character lowercase hexadecimal SHA-256 digest."""
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(ch in _HEX_CHARS for ch in value)
    )


def is_git_commit_sha(value: object) -> bool:
    """Whether ``value`` is a full 40-character lowercase Git commit SHA-1."""
    return (
        isinstance(value, str)
        and len(value) == 40
        and all(ch in _HEX_CHARS for ch in value)
    )


def hash_bytes_file(path: str | os.PathLike[str]) -> tuple[int, str, str]:
    """Stream raw bytes of ``path`` and return ``(size_bytes, sha256_hex, md5_hex)``."""
    target = Path(path)
    sha = hashlib.sha256()
    md5 = hashlib.md5()
    size = 0
    with target.open("rb") as handle:
        while True:
            chunk = handle.read(_HASH_CHUNK_BYTES)
            if not chunk:
                break
            size += len(chunk)
            sha.update(chunk)
            md5.update(chunk)
    return size, sha.hexdigest(), md5.hexdigest()


def sha256_bytes_file(path: str | os.PathLike[str]) -> str:
    """Raw-byte SHA-256 hex digest of ``path`` (files outside Git, no LF norm)."""
    _, digest, _ = hash_bytes_file(path)
    return digest


def _git_output(repo_root: Path, *args: str) -> str | None:
    try:
        return subprocess.check_output(
            ["git", *args],
            cwd=repo_root,
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def _git_blob(repo_root: Path, commit: str, rel_posix: str) -> bytes | None:
    try:
        kind = subprocess.check_output(
            ["git", "cat-file", "-t", commit],
            cwd=repo_root,
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        if kind != "commit":
            return None
        return subprocess.check_output(
            ["git", "show", f"{commit}:{rel_posix}"],
            cwd=repo_root,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.CalledProcessError):
        return None


def _resolve_repo_relative(repo_root: Path, path_value: str | os.PathLike[str]) -> Path:
    """Ensure ``path_value`` lies strictly inside ``repo_root`` with no symlinks."""
    root = Path(os.path.abspath(repo_root))
    candidate = Path(path_value)
    full = Path(
        os.path.abspath(candidate if candidate.is_absolute() else root / candidate)
    )
    try:
        rel = Path(os.path.relpath(full, root))
    except ValueError as exc:
        raise LockManifestError(
            f"Locked path {str(path_value)!r} is outside repository root"
        ) from exc
    if rel.parts[:1] == ("..",) or rel == Path("."):
        raise LockManifestError(
            f"Locked path {str(path_value)!r} escapes repository root"
        )
    for depth in range(1, len(rel.parts) + 1):
        if (root / Path(*rel.parts[:depth])).is_symlink():
            raise LockManifestError(
                f"Locked path {rel.as_posix()!r} traverses a symlink"
            )
    if not full.is_file():
        raise LockManifestError(f"Locked file does not exist: {rel.as_posix()!r}")
    return rel


def verify_git_file_unchanged(
    repo_root: str | os.PathLike[str],
    path_value: str | os.PathLike[str],
) -> Path:
    """Verify ``path_value`` is inside ``repo_root``, tracked, has no symlinks, and
    equals the blob at HEAD (including clean-filter hash check)."""
    root = Path(os.path.abspath(repo_root))
    rel = _resolve_repo_relative(root, path_value)
    rel_posix = rel.as_posix()
    spec = f":(literal){rel_posix}"
    for args in (
        ("ls-files", "--error-unmatch", "--", spec),
        ("diff", "--quiet", "HEAD", "--", spec),
    ):
        try:
            done = subprocess.run(
                ["git", *args],
                cwd=root,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError as exc:
            raise LockManifestError(
                f"Git verification unavailable for {rel_posix!r}"
            ) from exc
        if done.returncode != 0:
            raise LockManifestError(
                f"Locked file is untracked or modified against HEAD: {rel_posix!r}"
            )
    current = _git_output(root, "hash-object", "--", rel_posix)
    committed = _git_output(
        root, "rev-parse", "--verify", "--quiet", f"HEAD:./{rel_posix}"
    )
    if not current or current != committed:
        raise LockManifestError(
            f"Locked file content differs from HEAD blob: {rel_posix!r}"
        )
    return rel


def verify_git_head_and_clean(
    repo_root: str | os.PathLike[str],
    expected_commit: str,
) -> str:
    """Verify HEAD equals ``expected_commit`` exactly (ancestor is not enough)
    and the repository working tree is completely clean (SAP paper 1 section 2)."""
    if not is_git_commit_sha(expected_commit):
        raise LockManifestError(
            f"Expected commit must be a 40-char lowercase hex SHA, got {expected_commit!r}"
        )
    root = Path(os.path.abspath(repo_root))
    head = _git_output(root, "rev-parse", "--verify", "HEAD")
    if head != expected_commit:
        raise LockManifestError(
            f"HEAD commit {head!r} does not equal locked commit {expected_commit!r} "
            "(an ancestor commit is not accepted; SAP paper 1 section 2)"
        )
    status = _git_output(root, "status", "--porcelain")
    if status is None:
        raise LockManifestError("Could not inspect git working tree status")
    if status != "":
        raise LockManifestError(
            "Working tree is not clean; unblinding requires a clean repository at the "
            "locked commit"
        )
    return head


def clean_head_commit() -> str:
    """HEAD of this repository, for a file that names the code it came from; refused
    while the working tree has changes."""
    root = Path(os.path.abspath(_repo_root()))
    head = _git_output(root, "rev-parse", "--verify", "HEAD")
    return verify_git_head_and_clean(root, head or "")


def _unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ValueError("a JSON object repeats a key")
    return out


def _refuse_constant(token: str) -> object:
    raise ValueError(f"{token} is not strict JSON")


def _parse_json_object(raw_bytes: bytes, label: str) -> dict:
    """Strict JSON object: UTF-8, no repeated key (the later one would silently win
    over the one a person read), no NaN or Infinity."""
    try:
        data = json.loads(
            raw_bytes.decode("utf-8"),
            object_pairs_hook=_unique_keys,
            parse_constant=_refuse_constant,
        )
    except ValueError as exc:
        raise LockManifestError(f"Could not parse {label} JSON") from exc
    if not isinstance(data, dict):
        raise LockManifestError(f"{label} must be a JSON object")
    return data


def load_external_json(path: str | os.PathLike[str], label: str) -> tuple[dict, str]:
    """Load a JSON file outside Git and return ``(parsed_dict, raw_byte_sha256)``."""
    path = Path(path)
    if not path.is_file():
        raise LockManifestError(f"{label} file not found: {path}")
    raw_bytes = path.read_bytes()
    return _parse_json_object(raw_bytes, label), hashlib.sha256(raw_bytes).hexdigest()


def _load_tracked_json(path: Path, label: str) -> tuple[dict, str]:
    """Load a Git-tracked JSON file and return ``(parsed_dict, lf_text_sha256)``."""
    if not path.is_file():
        raise LockManifestError(f"{label} file not found: {path}")
    raw_bytes = path.read_bytes()
    return _parse_json_object(raw_bytes, label), text_sha256(raw_bytes)


def _parse_iso_date(value: object, label: str) -> date:
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise LockManifestError(f"{label} must be a date written YYYY-MM-DD")


def _is_tracked(repo_root: Path, path: Path) -> bool:
    """Whether ``path`` lies inside the repository and is tracked by Git."""
    try:
        rel = Path(os.path.relpath(path, repo_root))
    except ValueError:  # another drive
        return False
    if rel.is_absolute() or rel.parts[:1] == ("..",):
        return False
    return (
        _git_output(
            repo_root,
            "ls-files",
            "--error-unmatch",
            "--",
            f":(literal){rel.as_posix()}",
        )
        is not None
    )


def verify_environment_lock(
    env_lock_path: str | os.PathLike[str],
    expected_sha256: str,
) -> str:
    """Verify Git-tracked environment lock hash, running Python version, and packages."""
    if not is_hex_sha256(expected_sha256):
        raise LockManifestError(
            "env_lock_sha256 must be a 64-char lowercase hex SHA-256"
        )
    path = Path(env_lock_path)
    data, actual_sha = _load_tracked_json(path, "environment lock")
    if actual_sha != expected_sha256:
        raise LockManifestError(
            f"Environment lock SHA-256 mismatch: expected {expected_sha256}, "
            f"got {actual_sha}"
        )
    if data.get("schema_version") != ENV_LOCK_SCHEMA:
        raise LockManifestError(
            f"Environment lock schema_version must be {ENV_LOCK_SCHEMA!r}"
        )
    expected_python = data.get("python")
    if not isinstance(expected_python, str) or not expected_python.strip():
        raise LockManifestError("Environment lock must specify 'python' version string")
    current_python = _current_python_version()
    if current_python != expected_python:
        raise LockManifestError(
            f"Python version mismatch: running {current_python!r}, "
            f"lock requires {expected_python!r}"
        )
    packages = data.get("packages")
    if not isinstance(packages, dict) or not packages:
        raise LockManifestError(
            "Environment lock must specify a non-empty 'packages' mapping"
        )
    mismatches = []
    for pkg_name, locked_ver in sorted(packages.items()):
        if not isinstance(pkg_name, str) or not isinstance(locked_ver, str):
            raise LockManifestError(
                "Environment lock package entries must map str -> str"
            )
        try:
            installed = _installed_package_version(pkg_name)
        except PackageNotFoundError:
            mismatches.append(f"{pkg_name}: not installed (locked {locked_ver})")
            continue
        if installed != locked_ver:
            mismatches.append(
                f"{pkg_name}: installed {installed} != locked {locked_ver}"
            )
    if mismatches:
        raise LockManifestError(
            "Installed environment does not match environment lock: "
            + "; ".join(mismatches)
        )
    return actual_sha


@dataclass(frozen=True)
class VerifiedGateB:
    """Verified Gate B lock manifest (SAP + analysis config locked before Gate C)."""

    manifest_path: str
    manifest_sha256: str
    sap_commit: str
    sap_path: str
    sap_sha256: str
    config_path: str
    config_sha256: str
    osf_registration: str | None


@dataclass(frozen=True)
class SapAmendment:
    """One ``sap_paper1_amendment_NN.md`` (SAP section 12)."""

    number: int
    path: str
    sha256: str
    datasets: tuple[str, ...]
    config_path: str | None


@dataclass(frozen=True)
class EffectiveRules:
    """The locked SAP plus what amends it for one dataset (SAP section 12).

    ``amendments`` holds only those that apply to ``dataset``, in number order;
    ``config`` is the parsed analysis config in force: the newest one among them,
    else the one of the Gate B manifest.
    """

    dataset: str
    amendments: tuple[SapAmendment, ...]
    config_path: str
    config_sha256: str
    config: Mapping[str, object]


@dataclass(frozen=True)
class VerifiedGateC:
    """Verified Gate C lock manifest of one dataset (code, rules in force, signal
    configuration and environment locked)."""

    manifest_path: str
    manifest_sha256: str
    dataset: str
    gate_b: VerifiedGateB
    rules: EffectiveRules
    code_commit: str
    code_files_sha256: Mapping[str, str]
    env_lock_path: str
    env_lock_sha256: str
    signal_config_path: str
    signal_config_sha256: str
    signal_config: LockedSignalConfig
    source_pool_sha256: str  # of the type I error check
    cas_bp_addendum_path: str | None
    cas_bp_addendum_sha256: str | None


@dataclass(frozen=True)
class VerifiedReleaseRecord:
    """Verified ``paper1-release-v1``: order of the two datasets (SAP section 2)."""

    path: str
    sha256: str
    created_date: str
    aurora_gate_c_manifest_sha256: str
    cas_bp_state: str
    cas_bp_gate_c_manifest_sha256: str | None
    cas_bp_exclusion_reason: str | None
    cas_bp_exclusion_record_sha256: str | None


@dataclass(frozen=True)
class OsfCheck:
    """One person compared a SHA-256 about to be typed with the one posted on OSF
    (SAP section 2, before the analysis phase)."""

    checked_by: str
    checked_on: str
    osf_sha256: str


@dataclass(frozen=True)
class SizeDecision:
    """All fields the decision rule of SAP section 7 derives from ``size_runs``."""

    status: str
    reason_code: str | None
    alpha_one_sided: str | None
    holm_levels: tuple[str, str] | None
    criteria: tuple[dict, ...]
    alpha_prime_search: dict | None


@dataclass(frozen=True)
class VerifiedDecisionLevel:
    """Verified Type-I decision level file registered on OSF after Phase 1 count
    (SAP paper 1 sections 2 and 7, ``paper1-decision-level-v1``)."""

    path: str
    sha256: str
    dataset: str
    protocol: str
    counts_file_sha256: str
    gate_c_manifest_sha256: str
    git_commit: str
    status: str  # "nominal", "alpha_prime", or "descriptive_only"
    reason_code: str | None
    alpha_one_sided: str | None
    holm_levels: tuple[str, str] | None
    counts: Mapping = dataclass_field(repr=False)  # the counts file, with ids

    @property
    def allows_confirmatory_tests(self) -> bool:
        return self.status in ("nominal", "alpha_prime")

    @property
    def alpha_float(self) -> float | None:
        return float(self.alpha_one_sided) if self.alpha_one_sided is not None else None


def sap_lock_problems(text: str) -> list[str]:
    """What still keeps this SAP text from being the locked one; empty when nothing."""
    problems = []
    status = [ln for ln in text.splitlines() if ln.startswith(SAP_STATUS_PREFIX)]
    if len(status) != 1 or "chưa khóa" in status[0] or "khóa" not in status[0]:
        problems.append("the status line does not say that the SAP is locked")
    if not SAP_FOOT_APPROVAL.search(text):
        problems.append("the day foot v1 was approved for paper 1 is missing")
    return problems


def build_gate_b_manifest(
    sap_commit: str,
    *,
    sap_path: str,
    config_path: str,
    branch: str = "origin/develop",
) -> dict[str, object]:
    """Content of the Gate B manifest that locks ``sap_commit`` (SAP paper 1 section 2).

    The commit has to be on ``branch``: pull requests are squashed, so the commit that
    is registered is the one after the merge. ``osf_registration`` stays null, because
    the SHA-256 of the manifest goes into that registration.
    """
    if not is_git_commit_sha(sap_commit):
        raise LockManifestError("sap_commit must be a full 40-char lowercase hash")
    root = Path(os.path.abspath(_repo_root()))
    if _git_output(root, "merge-base", "--is-ancestor", sap_commit, branch) is None:
        raise LockManifestError(f"Commit {sap_commit} is not on {branch}")
    hashes = []
    for path in (sap_path, config_path):
        blob = _git_blob(root, sap_commit, path)
        if blob is None:
            raise LockManifestError(f"Commit {sap_commit} does not contain {path!r}")
        if path == sap_path:
            problems = sap_lock_problems(blob.decode("utf-8"))
            if problems:
                raise LockManifestError(f"{path} is not locked: {'; '.join(problems)}")
        hashes.append(text_sha256(blob))
    return {
        "schema_version": GATE_B_SCHEMA,
        "sap_commit": sap_commit,
        "sap_path": sap_path,
        "sap_sha256": hashes[0],
        "config_path": config_path,
        "config_sha256": hashes[1],
        "osf_registration": None,
    }


def verify_gate_b_manifest(
    manifest_path: str | os.PathLike[str],
    *,
    expected_manifest_sha256: str,
) -> VerifiedGateB:
    """Verify a Gate B lock manifest (SAP paper 1 section 2, 2026-12-20).

    The manifest file itself lives outside Git and is hashed on exact raw bytes
    (no LF normalisation) against the required ``expected_manifest_sha256``.
    Tracked SAP and analysis config files are hashed with LF normalisation and
    must be the ones of ``sap_commit``; that check cannot be switched off.
    """
    if not is_hex_sha256(expected_manifest_sha256):
        raise LockManifestError(
            "expected_manifest_sha256 is required and must be a 64-char lowercase hex SHA-256"
        )
    root = Path(os.path.abspath(_repo_root()))
    m_path = Path(manifest_path)
    if not m_path.is_absolute():
        m_path = Path(os.path.abspath(m_path))
    data, manifest_sha = load_external_json(m_path, "Gate B manifest")
    if manifest_sha != expected_manifest_sha256:
        raise LockManifestError(
            f"Gate B manifest SHA-256 mismatch: expected {expected_manifest_sha256}, "
            f"got {manifest_sha}"
        )
    if data.get("schema_version") != GATE_B_SCHEMA:
        raise LockManifestError(
            f"Gate B manifest schema_version must be {GATE_B_SCHEMA!r}"
        )
    sap_commit = data.get("sap_commit")
    if not is_git_commit_sha(sap_commit):
        raise LockManifestError(
            "Gate B manifest must specify a 40-char lowercase sap_commit"
        )
    sap_path = data.get("sap_path")
    sap_sha = data.get("sap_sha256")
    config_path = data.get("config_path")
    config_sha = data.get("config_sha256")
    if not isinstance(sap_path, str) or not is_hex_sha256(sap_sha):
        raise LockManifestError("Gate B manifest missing valid sap_path/sap_sha256")
    if not isinstance(config_path, str) or not is_hex_sha256(config_sha):
        raise LockManifestError(
            "Gate B manifest missing valid config_path/config_sha256"
        )

    sap_rel = _resolve_repo_relative(root, sap_path)
    config_rel = _resolve_repo_relative(root, config_path)
    for rel, pattern in (
        (sap_rel, SAP_PATH_PATTERN),
        (config_rel, CONFIG_PATH_PATTERN),
    ):
        if not pattern.fullmatch(rel.as_posix()):
            raise LockManifestError(
                f"Gate B manifest locks {rel.as_posix()!r}, which is not a file named "
                f"{pattern.pattern!r}"
            )
    if text_file_sha256(root / sap_rel) != sap_sha:
        raise LockManifestError(
            f"SAP file SHA-256 differs from Gate B manifest: {sap_rel.as_posix()!r}"
        )
    if text_file_sha256(root / config_rel) != config_sha:
        raise LockManifestError(
            f"Config file SHA-256 differs from Gate B manifest: {config_rel.as_posix()!r}"
        )
    for rel, expected in ((sap_rel, sap_sha), (config_rel, config_sha)):
        blob = _git_blob(root, sap_commit, rel.as_posix())
        if blob is None or text_sha256(blob) != expected:
            raise LockManifestError(
                f"Gate B sap_commit {sap_commit!r} does not contain exact blob for "
                f"{rel.as_posix()!r}"
            )
    osf = data.get("osf_registration")
    if osf is not None and not isinstance(osf, str):
        raise LockManifestError("osf_registration must be a string or null")
    return VerifiedGateB(
        manifest_path=str(m_path),
        manifest_sha256=manifest_sha,
        sap_commit=sap_commit,
        sap_path=sap_rel.as_posix(),
        sap_sha256=sap_sha,
        config_path=config_rel.as_posix(),
        config_sha256=config_sha,
        osf_registration=osf,
    )


def _amendment_field(lines: list[str], label: str, rel: str) -> str:
    values = [
        line[len(label) :].strip(" `") for line in lines if line.startswith(label)
    ]
    if len(values) != 1 or not values[0]:
        raise LockManifestError(
            f"{rel} must have exactly one line starting with {label!r} and a value "
            "(SAP paper 1 section 12)"
        )
    return values[0]


def list_sap_amendments(repo_root: Path) -> tuple[SapAmendment, ...]:
    """Every tracked amendment, in number order (SAP section 12).

    A file whose name starts like an amendment but does not follow
    ``sap_paper1_amendment_NN.md``, a gap in the numbers, or a missing line stops
    everything: a skipped amendment would silently leave the old rule in force.
    """
    listing = _git_output(repo_root, "ls-files", "--", AMENDMENT_DIR)
    if listing is None:
        raise LockManifestError("Could not list the SAP amendments tracked by Git")
    by_number: dict[int, str] = {}
    for rel in listing.splitlines():
        name = rel.rsplit("/", 1)[-1]
        if not name.lower().startswith(AMENDMENT_PREFIX):
            continue
        match = re.fullmatch(rf"{AMENDMENT_PREFIX}_(\d\d)\.md", name)
        if match is None or rel != f"{AMENDMENT_DIR}/{name}":
            raise LockManifestError(
                f"SAP amendment {rel!r} must be named "
                f"{AMENDMENT_DIR}/{AMENDMENT_PREFIX}_NN.md"
            )
        by_number[int(match[1])] = rel
    if sorted(by_number) != list(range(1, len(by_number) + 1)):
        raise LockManifestError(
            f"SAP amendments must be numbered from 01 without a gap, got "
            f"{sorted(by_number)}"
        )

    amendments: list[SapAmendment] = []
    for number, rel in sorted(by_number.items()):
        verify_git_file_unchanged(repo_root, rel)
        raw = (repo_root / rel).read_bytes()
        try:
            text = unicodedata.normalize("NFC", raw.decode("utf-8"))
        except UnicodeDecodeError as exc:
            raise LockManifestError(f"{rel} is not UTF-8") from exc
        lines = text.splitlines()
        applies = _amendment_field(lines, AMENDMENT_DATASET_LINE, rel)
        if applies not in AMENDMENT_DATASETS:
            raise LockManifestError(
                f"{rel}: {AMENDMENT_DATASET_LINE!r} must be one of "
                f"{list(AMENDMENT_DATASETS)}, got {applies!r}"
            )
        config = _amendment_field(lines, AMENDMENT_CONFIG_LINE, rel)
        amendments.append(
            SapAmendment(
                number=number,
                path=rel,
                sha256=text_sha256(raw),
                datasets=AMENDMENT_DATASETS[applies],
                config_path=None if config == AMENDMENT_NO_CONFIG else config,
            )
        )
    return tuple(amendments)


def resolve_effective_rules(gate_b: VerifiedGateB, dataset: str) -> EffectiveRules:
    """Amendments and analysis config in force for one dataset (SAP section 12).

    Derived from the repository, never from the caller, so the dry run, the Gate C
    manifest and the unblinded phases cannot disagree on it.
    """
    if dataset not in DATASETS:
        raise ValueError(f"dataset must be one of {DATASETS}, got {dataset!r}")
    root = Path(os.path.abspath(_repo_root()))
    amendments = list_sap_amendments(root)
    config_paths = [gate_b.config_path]
    for amendment in amendments:
        if amendment.config_path is None:
            continue
        rel = verify_git_file_unchanged(root, amendment.config_path).as_posix()
        if rel in config_paths:
            raise LockManifestError(
                f"{amendment.path} must come with a new config file, not {rel!r} again "
                "(SAP paper 1 section 12)"
            )
        config_paths.append(rel)
    applying = tuple(a for a in amendments if dataset in a.datasets)
    in_force = next(
        (a.config_path for a in reversed(applying) if a.config_path is not None),
        gate_b.config_path,
    )
    verify_git_file_unchanged(root, gate_b.sap_path)
    config_rel = verify_git_file_unchanged(root, in_force)
    config, config_sha = _load_tracked_json(root / config_rel, "analysis config")
    if (
        config_rel.as_posix() == gate_b.config_path
        and config_sha != gate_b.config_sha256
    ):
        raise LockManifestError("Analysis config differs from the Gate B manifest")
    return EffectiveRules(
        dataset=dataset,
        amendments=applying,
        config_path=config_rel.as_posix(),
        config_sha256=config_sha,
        config=config,
    )


def load_signal_config(
    path: str | os.PathLike[str],
    *,
    expected_sha256: str,
    dataset: str,
    beside: str | os.PathLike[str] = ".",
) -> tuple[str, LockedSignalConfig]:
    """Read one signal configuration file and check it against its posted SHA-256.

    ``path`` is absolute, or relative to ``beside`` or to the repository. A file
    tracked by Git is hashed with LF line ends and must equal HEAD; any other file
    is hashed on its raw bytes (SAP section 2).
    """
    if not isinstance(path, (str, os.PathLike)) or not is_hex_sha256(expected_sha256):
        raise LockManifestError(
            "A signal config needs its path and its 64-char lowercase hex SHA-256 "
            "(SAP paper 1 section 2)"
        )
    root = Path(os.path.abspath(_repo_root()))
    target = Path(path)
    candidates = (
        [target] if target.is_absolute() else [Path(beside) / target, root / target]
    )
    found = next((Path(os.path.abspath(c)) for c in candidates if c.is_file()), None)
    if found is None:
        raise LockManifestError(f"Signal config file not found: {path}")
    if _is_tracked(root, found):
        rel = verify_git_file_unchanged(root, found)
        payload, digest = _load_tracked_json(root / rel, "signal config")
        shown = rel.as_posix()
    else:
        payload, digest = load_external_json(found, "signal config")
        shown = str(found)
    if digest != expected_sha256:
        raise LockManifestError(
            f"Signal config SHA-256 mismatch: expected {expected_sha256}, got {digest}"
        )
    try:
        return shown, parse_signal_config(payload, dataset=dataset)
    except SignalConfigError as exc:
        raise LockManifestError(f"Signal config refused: {exc}") from exc


def verify_gate_c_manifest(
    manifest_path: str | os.PathLike[str],
    *,
    expected_manifest_sha256: str,
    expected_gate_b_manifest_sha256: str,
    dataset: str,
) -> VerifiedGateC:
    """Verify the Gate C lock manifest of ``dataset`` before any unblinding.

    - Manifest itself is outside Git, hashed on exact raw bytes against the
      required ``expected_manifest_sha256``. The Gate B manifest it names must be
      the one registered on OSF, whose SHA-256 is typed as well.
    - Repository root, Python version, and installed packages are resolved
      internally (never supplied by caller).
    - Enforces exact ``HEAD == code_commit``, clean working tree, Gate B
      verification, the amendments and analysis config in force for the dataset
      (``resolve_effective_rules``), tracked code files, the environment lock, the
      signal configuration that runs (always required, SAP section 2), and the
      CAS-BP addendum (required for CAS-BP). The SHA-256 of the source pool is taken
      from it by whoever opens the pool or the decision file.
    """
    if dataset not in DATASETS:
        raise ValueError(f"dataset must be one of {DATASETS}, got {dataset!r}")
    if not is_hex_sha256(expected_manifest_sha256):
        raise LockManifestError(
            "expected_manifest_sha256 is required and must be a 64-char lowercase hex SHA-256"
        )
    root = Path(os.path.abspath(_repo_root()))
    m_path = Path(manifest_path)
    if not m_path.is_absolute():
        m_path = Path(os.path.abspath(m_path))
    data, manifest_sha = load_external_json(m_path, "Gate C manifest")
    if manifest_sha != expected_manifest_sha256:
        raise LockManifestError(
            f"Gate C manifest SHA-256 mismatch: expected {expected_manifest_sha256}, "
            f"got {manifest_sha}"
        )
    if data.get("schema_version") != GATE_C_SCHEMA:
        raise LockManifestError(
            f"Gate C manifest schema_version must be {GATE_C_SCHEMA!r}"
        )
    if data.get("dataset") != dataset:
        raise LockManifestError(
            f"Gate C manifest is for dataset {data.get('dataset')!r}, not {dataset!r}"
        )
    code_commit = data.get("code_commit")
    verify_git_head_and_clean(root, code_commit)

    gate_b_path_raw = data.get("gate_b_manifest_path")
    gate_b_sha = data.get("gate_b_manifest_sha256")
    if not isinstance(gate_b_path_raw, str) or not is_hex_sha256(gate_b_sha):
        raise LockManifestError(
            "Gate C manifest missing valid gate_b_manifest_path/sha256"
        )
    if gate_b_sha != expected_gate_b_manifest_sha256:
        raise LockManifestError(
            "Gate C manifest names another Gate B manifest than the registered one: "
            f"expected {expected_gate_b_manifest_sha256!r}, got {gate_b_sha}"
        )
    gate_b_path = Path(gate_b_path_raw)
    if not gate_b_path.is_absolute():
        candidate_beside = m_path.parent / gate_b_path
        gate_b_path = (
            candidate_beside if candidate_beside.is_file() else root / gate_b_path
        )
    gate_b = verify_gate_b_manifest(gate_b_path, expected_manifest_sha256=gate_b_sha)

    # Amendments and analysis config in force: derived here, then compared.
    rules = resolve_effective_rules(gate_b, dataset)
    derived = [{"path": a.path, "sha256": a.sha256} for a in rules.amendments]
    if data.get("amendments") != derived:
        raise LockManifestError(
            "Gate C manifest 'amendments' must list, in order, the amendments that "
            f"apply to {dataset!r} (an empty list when there is none): expected "
            f"{derived}, got {data.get('amendments')!r}"
        )
    if (
        data.get("effective_config_path") != rules.config_path
        or data.get("effective_config_sha256") != rules.config_sha256
    ):
        raise LockManifestError(
            "Gate C manifest effective_config_path/effective_config_sha256 must be "
            f"the config in force for {dataset!r}: {rules.config_path!r}, "
            f"{rules.config_sha256}"
        )

    sig_path, signal_config = load_signal_config(
        data.get("signal_config_path"),
        expected_sha256=data.get("signal_config_sha256"),
        dataset=dataset,
        beside=m_path.parent,
    )
    if not is_hex_sha256(data.get("source_pool_sha256")):
        raise LockManifestError(
            "Gate C manifest missing valid source_pool_sha256 (SAP paper 1 section 2)"
        )

    addendum_path = data.get("cas_bp_addendum_path")
    addendum_sha = data.get("cas_bp_addendum_sha256")
    verified_addendum_path: str | None = None
    if addendum_path is None and addendum_sha is None:
        if dataset == "cas_bp":
            raise LockManifestError(
                "Gate C manifest of CAS-BP requires its addendum "
                "(SAP paper 1 section 2)"
            )
    else:
        if not isinstance(addendum_path, str) or not is_hex_sha256(addendum_sha):
            raise LockManifestError(
                "Invalid cas_bp_addendum_path/cas_bp_addendum_sha256"
            )
        add_rel = verify_git_file_unchanged(root, addendum_path)
        if text_file_sha256(root / add_rel) != addendum_sha:
            raise LockManifestError("CAS-BP addendum SHA-256 mismatch")
        verified_addendum_path = add_rel.as_posix()

    code_files = data.get("code_files")
    if not isinstance(code_files, dict) or not code_files:
        raise LockManifestError("Gate C manifest must list non-empty 'code_files'")
    verified_code: dict[str, str] = {}
    for rel_path, expected_hash in sorted(code_files.items()):
        if not isinstance(rel_path, str) or not is_hex_sha256(expected_hash):
            raise LockManifestError(f"Invalid code_files entry for {rel_path!r}")
        rel = verify_git_file_unchanged(root, rel_path)
        actual = text_file_sha256(root / rel)
        if actual != expected_hash:
            raise LockManifestError(
                f"Code file SHA-256 mismatch for {rel.as_posix()!r}: "
                f"expected {expected_hash}, got {actual}"
            )
        verified_code[rel.as_posix()] = actual

    env_path = data.get("env_lock_path")
    env_sha = data.get("env_lock_sha256")
    if not isinstance(env_path, str) or not is_hex_sha256(env_sha):
        raise LockManifestError(
            "Gate C manifest missing valid env_lock_path/env_lock_sha256"
        )
    env_rel = verify_git_file_unchanged(root, env_path)
    verify_environment_lock(root / env_rel, env_sha)

    return VerifiedGateC(
        manifest_path=str(m_path),
        manifest_sha256=manifest_sha,
        dataset=dataset,
        gate_b=gate_b,
        rules=rules,
        code_commit=code_commit,
        code_files_sha256=verified_code,
        env_lock_path=env_rel.as_posix(),
        env_lock_sha256=env_sha,
        signal_config_path=sig_path,
        signal_config_sha256=data["signal_config_sha256"],
        signal_config=signal_config,
        source_pool_sha256=data["source_pool_sha256"],
        cas_bp_addendum_path=verified_addendum_path,
        cas_bp_addendum_sha256=(
            addendum_sha if verified_addendum_path is not None else None
        ),
    )


def verify_release_record(
    release_record_path: str | os.PathLike[str],
    *,
    expected_release_sha256: str,
    dataset: str,
    expected_gate_c_sha256: str,
) -> VerifiedReleaseRecord:
    """Verify ``paper1-release-v1`` before either unblinded phase of ``dataset``
    (SAP paper 1 section 2, 2026-12-22).

    ``expected_gate_c_sha256`` is the Gate C manifest of that dataset in use now.
    Aurora-BP opens under any of the three CAS-BP states; CAS-BP opens only when
    the record says it passed its own Gate C. A state that speaks of a deadline is
    valid only after that day, both for the date of the record and for the system
    date in Vietnam. The dates and hashes stop mistakes; the proof of the order is
    the time stamp of the OSF posts.
    """
    if dataset not in DATASETS:
        raise ValueError(f"dataset must be one of {DATASETS}, got {dataset!r}")
    if not is_hex_sha256(expected_release_sha256):
        raise LockManifestError(
            "expected_release_sha256 must be a 64-char lowercase hex SHA-256"
        )
    if not is_hex_sha256(expected_gate_c_sha256):
        raise LockManifestError(
            "expected_gate_c_sha256 must be a 64-char lowercase hex SHA-256"
        )
    target = Path(release_record_path)
    data, actual_sha = load_external_json(target, "release record")
    if actual_sha != expected_release_sha256:
        raise LockManifestError(
            f"Release record SHA-256 mismatch: expected {expected_release_sha256}, "
            f"got {actual_sha}"
        )
    if data.get("schema_version") != RELEASE_RECORD_SCHEMA:
        raise LockManifestError(
            f"Release record schema_version must be {RELEASE_RECORD_SCHEMA!r}"
        )
    state = data.get("cas_bp_state")
    if state not in CAS_BP_RELEASE_STATES:
        raise LockManifestError(
            f"Release record cas_bp_state must be one of "
            f"{list(CAS_BP_RELEASE_STATES)}, got {state!r}"
        )
    expected_keys = RELEASE_COMMON_KEYS | CAS_BP_RELEASE_STATES[state]
    if set(data) != expected_keys:
        raise LockManifestError(
            f"Release record with cas_bp_state={state!r} must have exactly the fields "
            f"{sorted(expected_keys)}, got {sorted(data)}"
        )
    created = _parse_iso_date(data["created_date"], "Release record 'created_date'")
    aurora_sha = data["aurora_gate_c_manifest_sha256"]
    if not is_hex_sha256(aurora_sha):
        raise LockManifestError(
            "Release record aurora_gate_c_manifest_sha256 must be a SHA-256"
        )

    valid_from: date | None = None
    cas_sha: str | None = None
    reason: str | None = None
    exclusion_sha: str | None = None
    if state == "gate_c_passed":
        cas_sha = data["cas_bp_gate_c_manifest_sha256"]
        if not is_hex_sha256(cas_sha):
            raise LockManifestError(
                "Release record cas_bp_gate_c_manifest_sha256 must be a SHA-256"
            )
    elif state == "not_received_by_cutoff":
        valid_from = CAS_BP_CUTOFF_DATE + timedelta(days=1)
    else:  # excluded
        reason = data["cas_bp_exclusion_reason"]
        exclusion_sha = data["cas_bp_exclusion_record_sha256"]
        if reason not in CAS_BP_EXCLUSION_REASONS:
            raise LockManifestError(
                f"Release record cas_bp_exclusion_reason must be one of "
                f"{list(CAS_BP_EXCLUSION_REASONS)}, got {reason!r}"
            )
        if not is_hex_sha256(exclusion_sha):
            raise LockManifestError(
                "Release record cas_bp_exclusion_record_sha256 must be a SHA-256"
            )
        if reason == "gate_c_deadline_missed":
            valid_from = CAS_BP_GATE_C_DEADLINE + timedelta(days=1)
    today_vn = _current_vn_date()
    if valid_from is not None:
        for day, what in ((created, "created_date"), (today_vn, "system date (UTC+7)")):
            if day < valid_from:
                raise LockManifestError(
                    f"Release state {reason or state!r} is valid from "
                    f"{valid_from.isoformat()}; {what} is {day.isoformat()} "
                    "(SAP paper 1 section 2)"
                )
    if created > today_vn:
        raise LockManifestError("The release record is dated in the future")

    if dataset == "aurora_bp":
        if aurora_sha != expected_gate_c_sha256:
            raise LockManifestError(
                "Release record aurora_gate_c_manifest_sha256 does not match active "
                "Gate C manifest"
            )
    elif cas_sha != expected_gate_c_sha256:
        raise LockManifestError(
            "CAS-BP opens only when the release record says 'gate_c_passed' with the "
            "SHA-256 of its active Gate C manifest (SAP paper 1 section 2)"
        )

    return VerifiedReleaseRecord(
        path=str(target),
        sha256=actual_sha,
        created_date=data["created_date"],
        aurora_gate_c_manifest_sha256=aurora_sha,
        cas_bp_state=state,
        cas_bp_gate_c_manifest_sha256=cas_sha,
        cas_bp_exclusion_reason=reason,
        cas_bp_exclusion_record_sha256=exclusion_sha,
    )


def verify_osf_check(
    entry: object, *, expected_sha256: str, not_before: str
) -> OsfCheck:
    """Check the note of the person who compared a typed SHA-256 with OSF.

    ``not_before`` is the date of the release record: the file compared comes after
    the count phase, which needs that record.
    """
    keys = {"checked_by", "checked_on", "osf_sha256"}
    if isinstance(entry, OsfCheck):
        entry = {key: getattr(entry, key) for key in keys}
    if not isinstance(entry, Mapping) or set(entry) != keys:
        raise LockManifestError(
            f"The OSF comparison must have exactly the fields {sorted(keys)} "
            "(SAP paper 1 section 2)"
        )
    if not isinstance(entry["checked_by"], str) or not entry["checked_by"].strip():
        raise LockManifestError("The OSF comparison must say who did it")
    checked_on = _parse_iso_date(entry["checked_on"], "OSF comparison date")
    if checked_on > _current_vn_date():
        raise LockManifestError("The OSF comparison is dated in the future")
    if checked_on < _parse_iso_date(not_before, "Release record 'created_date'"):
        raise LockManifestError(
            f"The OSF comparison is dated {entry['checked_on']}, before the release "
            f"record ({not_before}) that every unblinded phase needs"
        )
    if entry["osf_sha256"] != expected_sha256:
        raise LockManifestError(
            "The SHA-256 read on OSF differs from the file about to be used"
        )
    return OsfCheck(entry["checked_by"], entry["checked_on"], expected_sha256)


def clopper_pearson_upper_95(n_reject: int, n_runs: int) -> float:
    """One-sided 95% Clopper-Pearson upper bound: 0.95 quantile of Beta(x+1, n-x)."""
    if n_runs <= 0 or not (0 <= n_reject <= n_runs):
        raise ValueError("Need n_runs > 0 and 0 <= n_reject <= n_runs")
    if n_reject == n_runs:
        return 1.0
    return float(beta_dist.ppf(0.95, n_reject + 1, n_runs - n_reject))


def _read_size_runs(size_runs: object) -> dict[tuple[str, float, str, int, str], int]:
    """Rejection counts of the complete 192-entry table, each entry checked."""
    if not isinstance(size_runs, list) or len(size_runs) != EXPECTED_SIZE_RUNS_COUNT:
        raise LockManifestError(
            f"Decision-level size_runs must have exactly {EXPECTED_SIZE_RUNS_COUNT} "
            f"entries, got {len(size_runs) if isinstance(size_runs, list) else type(size_runs).__name__}"
        )

    table: dict[tuple[str, float, str, int, str], int] = {}
    for entry in size_runs:
        if not isinstance(entry, dict) or set(entry) != SIZE_RUN_KEYS:
            raise LockManifestError(
                f"Each size_runs entry needs exactly the fields {sorted(SIZE_RUN_KEYS)}"
            )
        seed_set = entry.get("seed_set")
        rho = entry.get("rho")
        outcome = entry.get("outcome")
        scenario = entry.get("scenario")
        a_str = entry.get("a")
        n_runs = entry.get("n_runs")
        n_reject = entry.get("n_reject")
        cp_recorded = entry.get("cp_upper")

        if seed_set not in EXPECTED_SEED_SETS:
            raise LockManifestError(f"Invalid size_runs seed_set: {seed_set!r}")
        if isinstance(rho, bool) or not isinstance(rho, (int, float)):
            raise LockManifestError(f"Invalid size_runs rho: {rho!r}")
        rho_f = float(rho)
        if rho_f not in EXPECTED_RHOS:
            raise LockManifestError(f"Invalid size_runs rho: {rho!r}")
        if outcome not in EXPECTED_OUTCOMES:
            raise LockManifestError(f"Invalid size_runs outcome: {outcome!r}")
        if isinstance(scenario, bool) or scenario not in EXPECTED_SCENARIOS:
            raise LockManifestError(f"Invalid size_runs scenario: {scenario!r}")
        if not isinstance(a_str, str) or a_str not in EXPECTED_SIZE_A_VALUES:
            raise LockManifestError(f"Invalid size_runs level 'a': {a_str!r}")
        if isinstance(n_runs, bool) or n_runs != SIZE_N_RUNS:
            raise LockManifestError(
                f"size_runs n_runs must be {SIZE_N_RUNS}, got {n_runs!r}"
            )
        if (
            isinstance(n_reject, bool)
            or not isinstance(n_reject, int)
            or not (0 <= n_reject <= n_runs)
        ):
            raise LockManifestError(f"Invalid size_runs n_reject: {n_reject!r}")
        if isinstance(cp_recorded, bool) or not isinstance(cp_recorded, (int, float)):
            raise LockManifestError("size_runs missing numeric cp_upper")

        cp_calc = clopper_pearson_upper_95(n_reject, n_runs)
        if not _same_number(cp_recorded, cp_calc):
            raise LockManifestError(
                f"size_runs cp_upper mismatch for {(seed_set, rho_f, outcome, scenario, a_str)}: "
                f"recorded {cp_recorded}, recomputed {cp_calc}"
            )
        key = (seed_set, rho_f, outcome, int(scenario), a_str)
        if key in table:
            raise LockManifestError(f"Duplicate size_runs key: {key}")
        table[key] = n_reject

    # 192 distinct valid keys are the whole grid.
    _refuse_drops(table, "size_runs n_reject")
    return table


def _refuse_drops(table: Mapping[tuple, int], what: str) -> None:
    """What happens in a run at one level happens at every larger one too, so a count
    cannot go down with the level, the last part of its key."""
    levels = sorted({key[-1] for key in table}, key=float)
    for *group, level in table:
        if level != levels[0]:
            smaller = levels[levels.index(level) - 1]
            if table[(*group, smaller)] > table[(*group, level)]:
                raise LockManifestError(
                    f"{what} goes down from {smaller} to {level} for {tuple(group)}"
                )


def decision_from_size_runs(size_runs: object) -> SizeDecision:
    """The decision rule of SAP paper 1 section 7 on the 192 rejection counts.

    The simulation writes its decision file with this function and the reader
    checks the file with it, so there is one implementation of criteria (a) and
    (b), of the alpha' search on the check seeds and of the single confirmation.
    """
    table = _read_size_runs(size_runs)

    def larger_count(seed_set: str, rho: float, outcome: str, a_str: str) -> int:
        """s_j(a): the larger of the two components, as a count."""
        return max(
            table[(seed_set, rho, outcome, scenario, a_str)]
            for scenario in EXPECTED_SCENARIOS
        )

    def upper_criteria(seed_set: str, alpha_str: str) -> list[dict]:
        """Criteria (a) and (b) on the one-sided 95% bounds, one entry per rho."""
        half_str = ALPHA_PRIME_HALF_MAP[alpha_str]
        entries = []
        for rho in EXPECTED_RHOS:
            s_upper, half_upper = (
                {
                    outcome: clopper_pearson_upper_95(
                        larger_count(seed_set, rho, outcome, level), SIZE_N_RUNS
                    )
                    for outcome in EXPECTED_OUTCOMES
                }
                for level in (alpha_str, half_str)
            )
            b_sum = sum(half_upper.values())
            a_pass = max(s_upper.values()) <= SIZE_CEILING
            b_pass = b_sum <= SIZE_CEILING
            entries.append(
                {
                    "seed_set": seed_set,
                    "alpha": alpha_str,
                    "rho": rho,
                    "s_upper": s_upper,
                    "a_pass": a_pass,
                    "half_upper": half_upper,
                    "b_sum_upper": b_sum,
                    "b_pass": b_pass,
                    "pass": a_pass and b_pass,
                }
            )
        return entries

    # Step 1: the nominal level on the check seeds.
    criteria = upper_criteria("check", NOMINAL_ALPHA_STR)
    if all(entry["pass"] for entry in criteria):
        return SizeDecision(
            status="nominal",
            reason_code=None,
            alpha_one_sided=NOMINAL_ALPHA_STR,
            holm_levels=(NOMINAL_HALF_ALPHA_STR, NOMINAL_ALPHA_STR),
            criteria=tuple(criteria),
            alpha_prime_search=None,
        )

    # Step 2: the largest alpha' whose point estimates pass at every rho. Counts are
    # added before the division, so a sum of exactly 2.5 % is not lost to rounding.
    candidates = []
    selected: str | None = None
    for alpha_str, half_str in ALPHA_PRIME_GRID:
        entries = []
        for rho in EXPECTED_RHOS:
            s_point = {
                outcome: larger_count("check", rho, outcome, alpha_str) / SIZE_N_RUNS
                for outcome in EXPECTED_OUTCOMES
            }
            half_sum = (
                sum(
                    larger_count("check", rho, outcome, half_str)
                    for outcome in EXPECTED_OUTCOMES
                )
                / SIZE_N_RUNS
            )
            entries.append(
                {
                    "alpha": alpha_str,
                    "rho": rho,
                    "s_point": s_point,
                    "s_half_sum": half_sum,
                    "pass": max(s_point.values()) <= POINT_CEILING
                    and half_sum <= POINT_CEILING,
                }
            )
        candidates.extend(entries)
        if selected is None and all(entry["pass"] for entry in entries):
            selected = alpha_str

    # Step 3: one confirmation of that alpha' on the independent seeds.
    confirmation = None if selected is None else upper_criteria("confirm", selected)
    search = {
        "candidates": candidates,
        "selected": selected,
        "confirmation": confirmation,
    }
    if confirmation is not None:
        criteria = criteria + confirmation
    confirmed = confirmation is not None and all(e["pass"] for e in confirmation)
    if not confirmed:
        return SizeDecision(
            status="descriptive_only",
            reason_code=(
                "no_alpha_prime_candidate"
                if selected is None
                else "alpha_prime_confirmation_failed"
            ),
            alpha_one_sided=None,
            holm_levels=None,
            criteria=tuple(criteria),
            alpha_prime_search=search,
        )
    return SizeDecision(
        status="alpha_prime",
        reason_code="nominal_failed",
        alpha_one_sided=selected,
        holm_levels=(ALPHA_PRIME_HALF_MAP[selected], selected),
        criteria=tuple(criteria),
        alpha_prime_search=search,
    )


def _same_number(recorded: object, computed: float) -> bool:
    return (
        isinstance(recorded, (int, float))
        and not isinstance(recorded, bool)
        and math.isclose(float(recorded), computed, rel_tol=1e-7, abs_tol=1e-9)
    )


def _same_value(recorded: object, computed: object) -> bool:
    """JSON value equal to the recomputed one: same keys and lengths, booleans and
    strings exact, numbers up to float printing."""
    if isinstance(computed, Mapping):
        return (
            isinstance(recorded, Mapping)
            and set(recorded) == set(computed)
            and all(_same_value(recorded[key], computed[key]) for key in computed)
        )
    if isinstance(computed, (list, tuple)):
        return (
            isinstance(recorded, list)
            and len(recorded) == len(computed)
            and all(_same_value(r, c) for r, c in zip(recorded, computed))
        )
    if computed is None or isinstance(computed, (bool, str)):
        return type(recorded) is type(computed) and recorded == computed
    return _same_number(recorded, computed)


def is_count(value: object, low: int = 0) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= low


def rows_by_day_ok(rows: object, dataset: str) -> bool:
    """One whole number for each later day of the dataset."""
    return (
        isinstance(rows, list)
        and len(rows) == COUNTS_DAYS[dataset]
        and all(is_count(n) for n in rows)
    )


def cuff_pairs_ok(pairs: object, rows_by_day: Sequence[int]) -> bool:
    """Whether ``[day, i, j]`` are in range, sorted, once each, with j = i + 1.

    A label is the mean of the cuffs before and after its recording, so the only cuff
    two rows can share is the one between them (SAP paper 1 section 3.3); two rows
    with another scored row in between cannot.
    """
    return (
        isinstance(pairs, list)
        and all(
            isinstance(pair, list)
            and len(pair) == 3
            and all(is_count(number) for number in pair)
            and pair[0] < len(rows_by_day)
            and 1 <= pair[1] < rows_by_day[pair[0]]
            and pair[2] == pair[1] + 1
            for pair in pairs
        )
        and all(first < second for first, second in zip(pairs, pairs[1:]))
    )


def check_unmask_counts(counts: Mapping[str, object], gate_c: VerifiedGateC) -> None:
    """Refuse a counts file that is not ``paper1-unmask-counts-v1`` to the letter.

    Exact fields, the dataset, Gate C manifest and commit in use, every protocol
    block of the dataset, people sorted by id with the outer fold of section 6, one
    row count per later day; for CAS-BP also the pairs of scored rows that share a
    cuff. That everybody outside the development group is there can only be seen
    with the data. Messages give the place in the block, never the id.
    """
    dataset = gate_c.dataset
    cas_bp = dataset == "cas_bp"
    for field, expected in (
        ("schema_version", UNMASK_COUNTS_SCHEMA),
        ("dataset", dataset),
        ("gate_c_manifest_sha256", gate_c.manifest_sha256),
        ("git_commit", gate_c.code_commit),
    ):
        if counts.get(field) != expected:
            raise LockManifestError(
                f"Counts file {field} mismatch: expected {expected!r}, "
                f"got {counts.get(field)!r}"
            )
    fields = {
        "schema_version",
        "dataset",
        "gate_c_manifest_sha256",
        "git_commit",
        "protocols",
    } | ({"shared_cuff_assumed"} if cas_bp else set())
    if set(counts) != fields:
        raise LockManifestError(
            f"Counts file must have exactly the fields {sorted(fields)}, got "
            f"{sorted(counts)}"
        )
    if cas_bp and not isinstance(counts["shared_cuff_assumed"], bool):
        raise LockManifestError("Counts file shared_cuff_assumed must be true or false")
    protocols = counts["protocols"]
    wanted = COUNTS_PROTOCOLS[dataset]
    if not isinstance(protocols, Mapping) or set(protocols) != set(wanted):
        raise LockManifestError(
            f"Counts file must have exactly the protocol blocks {list(wanted)}"
        )

    entry_fields = {"pid", "outer_fold", "scored_rows_by_day"} | (
        {"shared_cuff_pairs"} if cas_bp else set()
    )
    for protocol, block in protocols.items():
        where = f"Counts file, block {protocol!r}"
        if not isinstance(block, list) or not all(
            isinstance(entry, Mapping) and set(entry) == entry_fields for entry in block
        ):
            raise LockManifestError(
                f"{where}: every person needs exactly the fields {sorted(entry_fields)}"
            )
        pids = [entry["pid"] for entry in block]
        if not all(isinstance(pid, str) and pid for pid in pids) or any(
            first >= second for first, second in zip(pids, pids[1:])
        ):
            raise LockManifestError(
                f"{where}: people must be sorted by id, each of them once"
            )
        folds = outer_folds(pids, gate_c.rules.config["seeds"]["outer"])
        for place, entry in enumerate(block):
            rows = entry["scored_rows_by_day"]
            if not rows_by_day_ok(rows, dataset):
                raise LockManifestError(
                    f"{where}, entry {place}: scored_rows_by_day must be "
                    f"{COUNTS_DAYS[dataset]} whole number(s)"
                )
            if (
                not is_count(entry["outer_fold"])
                or entry["outer_fold"] != folds[entry["pid"]]
            ):
                raise LockManifestError(
                    f"{where}, entry {place}: outer_fold is not the one of section 6"
                )
            if cas_bp and not cuff_pairs_ok(entry["shared_cuff_pairs"], rows):
                raise LockManifestError(
                    f"{where}, entry {place}: shared_cuff_pairs must be sorted pairs "
                    "of neighbouring rows of one day"
                )


def count_sizes(counts: Mapping[str, object], protocol: str) -> dict[str, int]:
    """Sizes of one protocol block of a checked counts file."""
    rows = [sum(entry["scored_rows_by_day"]) for entry in counts["protocols"][protocol]]
    return {
        "n_subjects": len(rows),
        "n_with_rows": sum(1 for n in rows if n > 0),
        "n_rows": sum(rows),
    }


def _check_boundaries(
    boundaries: object,
    reason_code: str | None,
    n_source: int,
    size: Mapping[str, object],
) -> None:
    """Search every boundary again on its own recorded grid (SAP paper 1 section 7).

    ``size`` is ``type_one_error`` of the config in force. The eight entries (rho,
    outcome, scenario) must be exactly what ``paper1_boundary`` gives for their grids.
    A complete run has them all bracketed and each run again without the largest
    source, unless there is only one source. ``boundary_not_bracketed`` has one that
    is not; scenario 2 is run only when scenario 1 has none. The reasons before the
    search have no boundaries.
    """
    stopped = reason_code == "boundary_not_bracketed"
    if reason_code in EARLY_STOP_REASON_CODES and not stopped:
        if boundaries is not None:
            raise LockManifestError(
                f"reason_code {reason_code!r} stops before the boundary search, so "
                "'boundaries' must be null"
            )
        return
    keys = [
        (rho, outcome, scenario)
        for rho in EXPECTED_RHOS
        for outcome in EXPECTED_OUTCOMES
        for scenario in EXPECTED_SCENARIOS
    ]
    if (
        not isinstance(boundaries, list)
        or not all(
            isinstance(entry, Mapping)
            and isinstance(entry.get("grid"), list)
            and isinstance(entry.get("bracketed"), bool)
            for entry in boundaries
        )
        or [(e.get("rho"), e.get("outcome"), e.get("scenario")) for e in boundaries]
        != keys
    ):
        raise LockManifestError(
            f"Decision-level 'boundaries' must be the {len(keys)} entries (rho, "
            "outcome, scenario) in this order, each with its grid and 'bracketed'"
        )
    of_scenario_1 = [entry for entry in boundaries if entry["scenario"] == 1]
    go_on = all(entry["bracketed"] for entry in of_scenario_1)
    boundary_c = None
    for entry, (rho, outcome, scenario) in zip(boundaries, keys):
        where = f"Boundary rho={rho}, {outcome}, scenario {scenario}"
        state = SearchState()
        if scenario == 1 or go_on:
            try:
                state = replay_search(
                    entry["grid"],
                    size["grid"][PARAMETERS[scenario]],
                    n_runs=size["runs_per_grid_point"],
                    z=size["z_one_sided"],
                )
            except ValueError as exc:
                raise LockManifestError(f"{where}: {exc}") from exc
        elif entry["grid"]:
            raise LockManifestError(
                f"{where}: not to be run, scenario 1 is not bracketed everywhere"
            )
        expected = boundary_entry(
            rho, outcome, scenario, entry["grid"], state, boundary_c
        )
        if scenario == 1:
            boundary_c = expected["c"]
        again = entry.get("leave_largest_source_out")
        # Copied from the grid, where JSON keeps every bit: no tolerance.
        if entry != expected | {"leave_largest_source_out": again}:
            raise LockManifestError(f"{where} differs from the search on its grid")
        if (again is None) != (stopped or n_source == 1) or (
            again is not None
            and not (
                isinstance(again, Mapping)
                and set(again) == {"value", "estimate", "mc_se"}
                and all(_is_finite(number) for number in again.values())
                and again["value"] == expected[expected["parameter"]]
                and again["mc_se"] >= 0
            )
        ):
            raise LockManifestError(
                f"{where}: leave_largest_source_out must be the boundary run again "
                "without the largest source (null with one source, or when a boundary "
                "is not bracketed)"
            )
    if all(entry["bracketed"] for entry in boundaries) == stopped:
        raise LockManifestError(
            f"reason_code {reason_code!r} disagrees with the boundaries: "
            f"{sum(not entry['bracketed'] for entry in boundaries)} of {len(keys)} "
            "are not bracketed"
        )


def _is_finite(value: object) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _check_diagnostics(
    diagnostics: object,
    reason_code: str | None,
    n_estimable: int,
    source_pool_sha256: str,
    size_runs: object,
) -> None:
    """The reported quantities of ``DIAGNOSTIC_KEYS`` (null when nothing was run).

    The sum of four z-scores has an SD of at most 4. A claim needs the smaller p at or
    below alpha / 2 (Holm), and a claimed outcome has the p of its true null component
    there too, so the false claims of a scenario cannot be more than the rejections of
    its two components at alpha / 2.
    """
    if (
        reason_code in EARLY_STOP_REASON_CODES
        and reason_code != "boundary_not_bracketed"
    ):
        if diagnostics is not None:
            raise LockManifestError(
                f"reason_code {reason_code!r} runs nothing, so 'diagnostics' must be "
                "null"
            )
        return
    if not isinstance(diagnostics, Mapping) or set(diagnostics) != DIAGNOSTIC_KEYS:
        raise LockManifestError(
            f"Decision-level 'diagnostics' needs exactly {sorted(DIAGNOSTIC_KEYS)}"
        )
    r_squared = diagnostics["r2_pat_on_ppg_and_time"]
    if not (
        _is_finite(diagnostics["sd_sum_ppg_features"])
        and 0 <= diagnostics["sd_sum_ppg_features"] <= 4 + 1e-9
        and (r_squared is None or (_is_finite(r_squared) and 0 <= r_squared <= 1))
        and _is_finite(diagnostics["elapsed_seconds"])
        and diagnostics["elapsed_seconds"] > 0
    ):
        raise LockManifestError("Decision-level 'diagnostics' has an impossible value")
    if diagnostics["source_pool_sha256"] != source_pool_sha256:
        raise LockManifestError(
            "Decision-level source_pool_sha256 is not the one of the Gate C manifest"
        )
    if (
        not is_count(diagnostics["n_estimable_subjects"])
        or diagnostics["n_estimable_subjects"] != n_estimable
    ):
        raise LockManifestError(
            f"Decision-level n_estimable_subjects is "
            f"{diagnostics['n_estimable_subjects']!r}, the counts file gives "
            f"{n_estimable}"
        )
    false_claims = diagnostics["false_claims"]
    if reason_code == "boundary_not_bracketed":
        if false_claims is not None:
            raise LockManifestError("false_claims needs the size runs")
        return
    table = _read_size_runs(size_runs)
    keys = [
        (seed_set, rho, scenario, alpha)
        for seed_set in EXPECTED_SEED_SETS
        for rho in EXPECTED_RHOS
        for scenario in EXPECTED_SCENARIOS
        for alpha in ALPHA_PRIME_HALF_MAP
    ]
    if not isinstance(false_claims, list) or len(false_claims) != len(keys):
        raise LockManifestError(f"false_claims must have {len(keys)} entries")
    counts = {}
    for entry, key in zip(false_claims, keys):
        seed_set, rho, scenario, alpha = key
        most = min(
            SIZE_N_RUNS,
            sum(
                table[seed_set, rho, outcome, scenario, ALPHA_PRIME_HALF_MAP[alpha]]
                for outcome in EXPECTED_OUTCOMES
            ),
        )
        n_false = entry.get("n_false") if isinstance(entry, Mapping) else None
        expected = {
            "seed_set": seed_set,
            "rho": rho,
            "scenario": scenario,
            "alpha": alpha,
            "n_runs": SIZE_N_RUNS,
            "n_false": n_false,
        }
        if entry != expected or not is_count(n_false) or n_false > most:
            raise LockManifestError(
                f"false_claims {key}: {n_false!r} false claims, at most {most} fit the "
                "size runs"
            )
        counts[key] = n_false
    _refuse_drops(counts, "false_claims n_false")


def verify_decision_level(
    path: str | os.PathLike[str],
    *,
    expected_sha256: str,
    gate_c: VerifiedGateC,
    counts_file_path: str | os.PathLike[str],
    n_development: int,
) -> VerifiedDecisionLevel:
    """Verify ``paper1-decision-level-v1`` before Phase 2 analysis (SAP sections 2 & 7).

    Dataset, protocol, commit and technical acceptance come from the verified Gate C
    manifest, never from the caller; ``n_development`` is the size of the verified
    development list, which the sources of the simulation come from. The file is
    refused when:

    - its raw-byte SHA-256 differs from the typed ``expected_sha256``, or it does not
      have exactly the registered fields;
    - it names another dataset, protocol, Gate C manifest, commit, seeds or counts
      file, or its sizes differ from that counts file;
    - ``technical_acceptance_failed`` is given for a signal config that passed, or is
      missing for one that did not;
    - ``no_estimable_subjects`` is given although the folds of the counts file leave
      somebody with a prediction, or is missing when they do not;
    - a boundary is not the one its recorded grid leads to, or the diagnostics do not
      fit the counts file and the size runs;
    - a reason that stops before the size runs comes with size runs, criteria or an
      alpha' search, or disagrees with the boundaries;
    - bounds, criteria, alpha' search, ``status``, ``reason_code`` or levels differ
      from ``decision_from_size_runs``.

    Any mismatch stops everything, the descriptive part included.
    """
    if not is_hex_sha256(expected_sha256):
        raise LockManifestError(
            "expected_sha256 must be a 64-char lowercase hex SHA-256"
        )
    target = Path(path)
    data, actual_sha = load_external_json(target, "decision level")
    if actual_sha != expected_sha256:
        raise LockManifestError(
            f"Decision-level file SHA-256 mismatch: expected {expected_sha256}, "
            f"got {actual_sha}"
        )
    if data.get("schema_version") != DECISION_LEVEL_SCHEMA:
        raise LockManifestError(
            f"Decision-level schema_version must be {DECISION_LEVEL_SCHEMA!r}"
        )
    if set(data) != DECISION_LEVEL_KEYS:
        raise LockManifestError(
            "Decision-level fields differ from the registered ones: missing "
            f"{sorted(DECISION_LEVEL_KEYS - set(data))}, unknown "
            f"{sorted(set(data) - DECISION_LEVEL_KEYS)}"
        )

    protocol = DECISION_PROTOCOL[gate_c.dataset]
    for field, expected in (
        ("dataset", gate_c.dataset),
        ("protocol", protocol),
        ("gate_c_manifest_sha256", gate_c.manifest_sha256),
        ("git_commit", gate_c.code_commit),
        ("seeds", EXPECTED_SEEDS),
    ):
        if data[field] != expected:
            raise LockManifestError(
                f"Decision-level {field} mismatch: expected {expected!r}, "
                f"got {data[field]!r}"
            )

    counts_sha = data["counts_file_sha256"]
    if not is_hex_sha256(counts_sha):
        raise LockManifestError(
            "Decision-level file missing valid 'counts_file_sha256'"
        )
    counts, actual_counts_sha = load_external_json(Path(counts_file_path), "counts")
    if actual_counts_sha != counts_sha:
        raise LockManifestError(
            f"Counts file SHA-256 mismatch: decision file records {counts_sha}, "
            f"disk file has {actual_counts_sha}"
        )
    check_unmask_counts(counts, gate_c)
    for field, expected in count_sizes(counts, protocol).items():
        if isinstance(data[field], bool) or data[field] != expected:
            raise LockManifestError(
                f"Decision-level {field} is {data[field]!r}, the counts file gives "
                f"{expected}"
            )

    status = data["status"]
    reason_code = data["reason_code"]
    alpha = data["alpha_one_sided"]
    holm = data["holm_levels"]
    if status not in DECISION_STATUSES:
        raise LockManifestError(
            f"Decision-level status must be one of {DECISION_STATUSES}, got {status!r}"
        )
    if reason_code not in ALL_REASON_CODES:
        raise LockManifestError(f"Decision-level reason_code invalid: {reason_code!r}")
    acceptance = gate_c.signal_config.technical_acceptance
    if (reason_code == "technical_acceptance_failed") != (acceptance != "passed"):
        raise LockManifestError(
            f"Decision-level reason_code {reason_code!r} disagrees with the signal "
            f"config, whose technical_acceptance is {acceptance!r}"
        )
    n_source = data["n_source_subjects"]
    if reason_code == "technical_acceptance_failed":
        source_ok = n_source is None
    elif reason_code == "empty_source_pool":
        source_ok = is_count(n_source) and n_source == 0
    else:
        source_ok = is_count(n_source, 1) and n_source <= n_development
    if not source_ok:
        raise LockManifestError(
            f"Decision-level n_source_subjects {n_source!r} disagrees with "
            f"reason_code {reason_code!r} and a development group of {n_development}"
        )
    block = counts["protocols"][protocol]
    n_estimable = plan_folds(
        [entry["pid"] for entry in block if sum(entry["scored_rows_by_day"])],
        {entry["pid"]: entry["outer_fold"] for entry in block},
        gate_c.rules.config["seeds"]["inner"],
    ).n_predicted
    if reason_code not in ("technical_acceptance_failed", "empty_source_pool") and (
        reason_code == "no_estimable_subjects"
    ) != (n_estimable == 0):
        raise LockManifestError(
            f"Decision-level reason_code {reason_code!r} disagrees with the counts "
            f"file, whose folds give {n_estimable} people a prediction"
        )
    _check_boundaries(
        data["boundaries"],
        reason_code,
        n_source,
        gate_c.rules.config["type_one_error"],
    )

    if reason_code in EARLY_STOP_REASON_CODES:
        not_run = ("size_runs", "criteria", "alpha_prime_search")
        if (
            status != "descriptive_only"
            or alpha is not None
            or holm is not None
            or any(data[field] is not None for field in not_run)
        ):
            raise LockManifestError(
                f"Early-stop reason_code {reason_code!r} requires "
                "status='descriptive_only' and null for alpha_one_sided, holm_levels, "
                f"{', '.join(not_run)}"
            )
    else:
        decision = decision_from_size_runs(data["size_runs"])
        for field, recorded, computed in (
            ("status", status, decision.status),
            ("reason_code", reason_code, decision.reason_code),
            ("alpha_one_sided", alpha, decision.alpha_one_sided),
            ("holm_levels", holm, decision.holm_levels),
            ("criteria", data["criteria"], decision.criteria),
            (
                "alpha_prime_search",
                data["alpha_prime_search"],
                decision.alpha_prime_search,
            ),
        ):
            if not _same_value(recorded, computed):
                raise LockManifestError(
                    f"Decision-level {field} differs from the value recomputed from "
                    f"size_runs (SAP paper 1 section 7): file {recorded!r}, "
                    f"recomputed {computed!r}"
                )
    _check_diagnostics(
        data["diagnostics"],
        reason_code,
        n_estimable,
        gate_c.source_pool_sha256,
        data["size_runs"],
    )

    return VerifiedDecisionLevel(
        path=str(target),
        sha256=actual_sha,
        dataset=gate_c.dataset,
        protocol=protocol,
        counts_file_sha256=counts_sha,
        gate_c_manifest_sha256=gate_c.manifest_sha256,
        git_commit=gate_c.code_commit,
        status=status,
        reason_code=reason_code,
        alpha_one_sided=alpha,
        holm_levels=tuple(holm) if holm is not None else None,
        counts=counts,
    )


def write_canonical_json(
    path: str | os.PathLike[str], payload: Mapping[str, object]
) -> str:
    """Write UTF-8, LF-only, sorted-key strict JSON and return raw-byte SHA-256.

    Refuses to overwrite an existing file.
    """
    target = Path(path)
    text = (
        json.dumps(
            strict_json(dict(payload)), indent=2, sort_keys=True, allow_nan=False
        )
        + "\n"
    )
    raw = text.encode("utf-8")
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        handle = target.open("xb")  # of two runs at once, one stops here
    except FileExistsError:
        raise FileExistsError(
            f"Refusing to overwrite existing file: {target}"
        ) from None
    with handle:
        handle.write(raw)
    return hashlib.sha256(raw).hexdigest()


def build_unblind_audit_record(
    *,
    protocol: str,
    unblind_phase: str,
    gate_c: VerifiedGateC,
    release_record: VerifiedReleaseRecord,
    input_sha256: Mapping[str, str],
    decision_level: VerifiedDecisionLevel | None = None,
    decision_osf_check: OsfCheck | None = None,
) -> dict:
    """The log entry of one reader that is about to see labels (SAP section 2).

    ``typed_sha256`` holds the values entered for this run; each was compared with
    its file before this entry is written. The configuration recorded is the one
    that runs, read from the Gate C manifest.
    """
    signal = gate_c.signal_config
    record = {
        "schema_version": UNBLIND_LOG_SCHEMA,
        "event": "labels_opened",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "source": gate_c.dataset,
        "protocol": protocol,
        "unblind_phase": unblind_phase,
        "git_commit": gate_c.code_commit,
        "typed_sha256": {
            "gate_b_manifest": gate_c.gate_b.manifest_sha256,
            "gate_c_manifest": gate_c.manifest_sha256,
            "release_record": release_record.sha256,
            "decision_level": decision_level.sha256 if decision_level else None,
        },
        "sap_sha256": gate_c.gate_b.sap_sha256,
        "amendments": [
            {"path": a.path, "sha256": a.sha256} for a in gate_c.rules.amendments
        ],
        "config_path": gate_c.rules.config_path,
        "config_sha256": gate_c.rules.config_sha256,
        "signal_config": {
            "sha256": gate_c.signal_config_sha256,
            "config_id": signal.config_id,
            "fixed_ppg_polarity": signal.fixed_ppg_polarity,
            "technical_acceptance": signal.technical_acceptance,
        },
        "env_lock_sha256": gate_c.env_lock_sha256,
        "cas_bp_state": release_record.cas_bp_state,
        "cas_bp_exclusion_reason": release_record.cas_bp_exclusion_reason,
        "input_sha256": dict(sorted(input_sha256.items())),
        "decision_level_status": decision_level.status if decision_level else None,
        "counts_file_sha256": (
            decision_level.counts_file_sha256 if decision_level else None
        ),
        "decision_osf_check": (
            {
                "checked_by": decision_osf_check.checked_by,
                "checked_on": decision_osf_check.checked_on,
                "osf_sha256": decision_osf_check.osf_sha256,
            }
            if decision_osf_check
            else None
        ),
    }
    return strict_json(record)


def append_unblind_log(
    path: str | os.PathLike[str], entry: Mapping[str, object]
) -> str:
    """Append one entry (one JSON line, sorted keys, LF) to the unblinding log and
    return the SHA-256 of the whole file.

    The log only grows. An entry is on disk before the caller goes on, so a run that
    breaks after reading labels still leaves its trace.
    """
    target = Path(path)
    line = json.dumps(strict_json(dict(entry)), sort_keys=True, allow_nan=False) + "\n"
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("ab") as handle:
        handle.write(line.encode("utf-8"))
        handle.flush()
        os.fsync(handle.fileno())
    return sha256_bytes_file(target)
