"""Governance guards for paper 1 datasets (SAP paper 1 sections 2 and 7, 2026-12-20).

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
- ``verify_release_record`` enforces ``paper1-release-v1`` (CAS-BP waiting rule)
  before both Phase 1 (count) and Phase 2 (analysis) on Aurora-BP.
- ``verify_decision_level`` enforces ``paper1-decision-level-v1``: the one-sided
  95% Clopper-Pearson bounds, ``criteria``, ``alpha_prime_search``, ``status``,
  ``reason_code`` and the levels are recomputed from ``size_runs`` and compared
  with the file (2026-12-24).
- ``append_unblind_log`` only adds lines to the unblinding log. The reader writes
  its entry before any label can be read, in both phases (2026-12-24).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from enum import Enum
import hashlib
from importlib.metadata import PackageNotFoundError, version as pkg_version
import json
import math
import os
from pathlib import Path
import platform
import subprocess
import threading

from scipy.stats import beta as beta_dist

from software._provenance import strict_json, text_file_sha256, text_sha256

REPO_ROOT = Path(__file__).resolve().parents[2]
VN_TZ = timezone(timedelta(hours=7))
CAS_BP_EARLIEST_RELEASE_DATE = date(2027, 2, 21)

GATE_B_SCHEMA = "paper1-gate-b-lock-v1"
GATE_C_SCHEMA = "paper1-gate-c-lock-v1"
RELEASE_RECORD_SCHEMA = "paper1-release-v1"
UNMASK_COUNTS_SCHEMA = "paper1-unmask-counts-v1"
DECISION_LEVEL_SCHEMA = "paper1-decision-level-v1"
ENV_LOCK_SCHEMA = "paper1-env-lock-v1"
UNBLIND_LOG_SCHEMA = "paper1-unblind-log-v1"

CAS_BP_RELEASE_STATES = ("not_received_by_cutoff", "gate_c_passed")
DECISION_STATUSES = ("nominal", "alpha_prime", "descriptive_only")
EARLY_STOP_REASON_CODES = (
    "empty_source_pool",
    "boundary_not_bracketed",
    "technical_acceptance_failed",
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


def _load_external_json_file(path: Path, label: str) -> tuple[dict, str]:
    """Load a JSON file outside Git and return ``(parsed_dict, raw_byte_sha256)``."""
    if not path.is_file():
        raise LockManifestError(f"{label} file not found: {path}")
    raw_bytes = path.read_bytes()
    digest = hashlib.sha256(raw_bytes).hexdigest()
    try:
        data = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise LockManifestError(f"Could not parse {label} JSON") from exc
    if not isinstance(data, dict):
        raise LockManifestError(f"{label} must be a JSON object")
    return data, digest


def _load_tracked_json_file(path: Path, label: str) -> tuple[dict, str]:
    """Load a Git-tracked JSON file and return ``(parsed_dict, lf_text_sha256)``."""
    if not path.is_file():
        raise LockManifestError(f"{label} file not found: {path}")
    digest = text_file_sha256(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise LockManifestError(f"Could not parse {label} JSON") from exc
    if not isinstance(data, dict):
        raise LockManifestError(f"{label} must be a JSON object")
    return data, digest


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
    data, actual_sha = _load_tracked_json_file(path, "environment lock")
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
class VerifiedGateC:
    """Verified Gate C lock manifest (code + signal config + env locked)."""

    manifest_path: str
    manifest_sha256: str
    gate_b: VerifiedGateB
    code_commit: str
    code_files_sha256: Mapping[str, str]
    env_lock_path: str
    env_lock_sha256: str
    signal_config_path: str | None
    signal_config_sha256: str | None
    signal_config: Mapping[str, object] | None
    cas_bp_addendum_path: str | None
    cas_bp_addendum_sha256: str | None


@dataclass(frozen=True)
class VerifiedReleaseRecord:
    """Verified ``paper1-release-v1`` record (CAS-BP ordering rule, SAP section 2)."""

    path: str
    sha256: str
    created_date: str
    aurora_gate_c_manifest_sha256: str
    cas_bp_state: str
    cas_bp_gate_c_manifest_sha256: str | None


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
    (SAP paper 1 sections 2 and 7, ``paper1-decision-level-v1``, 2026-12-20)."""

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

    @property
    def allows_confirmatory_tests(self) -> bool:
        return self.status in ("nominal", "alpha_prime")

    @property
    def alpha_float(self) -> float | None:
        return float(self.alpha_one_sided) if self.alpha_one_sided is not None else None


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
    data, manifest_sha = _load_external_json_file(m_path, "Gate B manifest")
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


def verify_gate_c_manifest(
    manifest_path: str | os.PathLike[str],
    *,
    expected_manifest_sha256: str,
) -> VerifiedGateC:
    """Verify a Gate C lock manifest before any unblinding (SAP section 2, 2026-12-20).

    - Manifest itself is outside Git, hashed on exact raw bytes against the
      required ``expected_manifest_sha256``.
    - Repository root, Python version, and installed packages are resolved
      internally (never supplied by caller).
    - Enforces exact ``HEAD == code_commit``, clean working tree, Gate B
      verification, tracked code files, environment lock, optional signal config
      (byte-hashed if outside Git, LF-hashed if inside Git), and optional CAS-BP
      addendum.
    """
    if not is_hex_sha256(expected_manifest_sha256):
        raise LockManifestError(
            "expected_manifest_sha256 is required and must be a 64-char lowercase hex SHA-256"
        )
    root = Path(os.path.abspath(_repo_root()))
    m_path = Path(manifest_path)
    if not m_path.is_absolute():
        m_path = Path(os.path.abspath(m_path))
    data, manifest_sha = _load_external_json_file(m_path, "Gate C manifest")
    if manifest_sha != expected_manifest_sha256:
        raise LockManifestError(
            f"Gate C manifest SHA-256 mismatch: expected {expected_manifest_sha256}, "
            f"got {manifest_sha}"
        )
    if data.get("schema_version") != GATE_C_SCHEMA:
        raise LockManifestError(
            f"Gate C manifest schema_version must be {GATE_C_SCHEMA!r}"
        )
    code_commit = data.get("code_commit")
    verify_git_head_and_clean(root, code_commit)

    gate_b_path_raw = data.get("gate_b_manifest_path")
    gate_b_sha = data.get("gate_b_manifest_sha256")
    if not isinstance(gate_b_path_raw, str) or not is_hex_sha256(gate_b_sha):
        raise LockManifestError(
            "Gate C manifest missing valid gate_b_manifest_path/sha256"
        )
    gate_b_path = Path(gate_b_path_raw)
    if not gate_b_path.is_absolute():
        candidate_beside = m_path.parent / gate_b_path
        gate_b_path = (
            candidate_beside if candidate_beside.is_file() else root / gate_b_path
        )
    gate_b = verify_gate_b_manifest(
        gate_b_path,
        expected_manifest_sha256=gate_b_sha,
    )
    verify_git_file_unchanged(root, gate_b.sap_path)
    verify_git_file_unchanged(root, gate_b.config_path)

    # Selected signal configuration file from Week 15-16 tuning (SAP section 2 & 5).
    sig_cfg_path_raw = data.get("signal_config_path")
    sig_cfg_sha = data.get("signal_config_sha256")
    verified_sig_path: str | None = None
    verified_sig_sha: str | None = None
    signal_config: dict | None = None
    if sig_cfg_path_raw is not None or sig_cfg_sha is not None:
        if not isinstance(sig_cfg_path_raw, str) or not is_hex_sha256(sig_cfg_sha):
            raise LockManifestError(
                "Invalid signal_config_path/signal_config_sha256 in Gate C manifest"
            )
        sig_p = Path(sig_cfg_path_raw)
        if not sig_p.is_absolute() and (m_path.parent / sig_p).is_file():
            sig_p = m_path.parent / sig_p
        if sig_p.is_absolute():
            signal_config, actual_sig_sha = _load_external_json_file(
                sig_p, "signal config"
            )
            verified_sig_path = str(sig_p)
        else:
            sig_rel = verify_git_file_unchanged(root, sig_cfg_path_raw)
            signal_config, actual_sig_sha = _load_tracked_json_file(
                root / sig_rel, "signal config"
            )
            verified_sig_path = sig_rel.as_posix()
        if actual_sig_sha != sig_cfg_sha:
            raise LockManifestError("Signal config SHA-256 mismatch")
        verified_sig_sha = sig_cfg_sha

    addendum_path = data.get("cas_bp_addendum_path")
    addendum_sha = data.get("cas_bp_addendum_sha256")
    verified_addendum_path: str | None = None
    verified_addendum_sha: str | None = None
    if addendum_path is not None:
        if not isinstance(addendum_path, str) or not is_hex_sha256(addendum_sha):
            raise LockManifestError(
                "Invalid cas_bp_addendum_path/cas_bp_addendum_sha256"
            )
        add_rel = verify_git_file_unchanged(root, addendum_path)
        if text_file_sha256(root / add_rel) != addendum_sha:
            raise LockManifestError("CAS-BP addendum SHA-256 mismatch")
        verified_addendum_path = add_rel.as_posix()
        verified_addendum_sha = addendum_sha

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
        gate_b=gate_b,
        code_commit=code_commit,
        code_files_sha256=verified_code,
        env_lock_path=env_rel.as_posix(),
        env_lock_sha256=env_sha,
        signal_config_path=verified_sig_path,
        signal_config_sha256=verified_sig_sha,
        signal_config=signal_config,
        cas_bp_addendum_path=verified_addendum_path,
        cas_bp_addendum_sha256=verified_addendum_sha,
    )


def verify_release_record(
    release_record_path: str | os.PathLike[str],
    *,
    expected_release_sha256: str,
    expected_aurora_gate_c_sha256: str,
) -> VerifiedReleaseRecord:
    """Verify ``paper1-release-v1`` before both Phase 1 (count) and Phase 2
    (analysis) of Aurora-BP unblinding (SAP paper 1 section 2, 2026-12-20)."""
    if not is_hex_sha256(expected_release_sha256):
        raise LockManifestError(
            "expected_release_sha256 must be a 64-char lowercase hex SHA-256"
        )
    if not is_hex_sha256(expected_aurora_gate_c_sha256):
        raise LockManifestError(
            "expected_aurora_gate_c_sha256 must be a 64-char lowercase hex SHA-256"
        )
    target = Path(release_record_path)
    data, actual_sha = _load_external_json_file(target, "release record")
    if actual_sha != expected_release_sha256:
        raise LockManifestError(
            f"Release record SHA-256 mismatch: expected {expected_release_sha256}, "
            f"got {actual_sha}"
        )
    if data.get("schema_version") != RELEASE_RECORD_SCHEMA:
        raise LockManifestError(
            f"Release record schema_version must be {RELEASE_RECORD_SCHEMA!r}"
        )
    created_date_raw = data.get("created_date")
    if not isinstance(created_date_raw, str):
        raise LockManifestError("Release record missing 'created_date' (YYYY-MM-DD)")
    try:
        date.fromisoformat(created_date_raw)
    except ValueError as exc:
        raise LockManifestError(
            "Release record 'created_date' must be YYYY-MM-DD"
        ) from exc

    aurora_sha = data.get("aurora_gate_c_manifest_sha256")
    if aurora_sha != expected_aurora_gate_c_sha256:
        raise LockManifestError(
            "Release record aurora_gate_c_manifest_sha256 does not match active Gate C manifest"
        )

    state = data.get("cas_bp_state")
    if state not in CAS_BP_RELEASE_STATES:
        raise LockManifestError(
            f"Release record cas_bp_state must be one of {CAS_BP_RELEASE_STATES}, "
            f"got {state!r}"
        )

    cas_sha: str | None = None
    if state == "not_received_by_cutoff":
        today_vn = _current_vn_date()
        if today_vn < CAS_BP_EARLIEST_RELEASE_DATE:
            raise LockManifestError(
                f"Cannot unmask Aurora-BP under 'not_received_by_cutoff' before "
                f"{CAS_BP_EARLIEST_RELEASE_DATE.isoformat()} (VN date is "
                f"{today_vn.isoformat()}; SAP paper 1 section 2)"
            )
    else:  # gate_c_passed
        raw_cas = data.get("cas_bp_gate_c_manifest_sha256")
        if not is_hex_sha256(raw_cas):
            raise LockManifestError(
                "Release record with cas_bp_state='gate_c_passed' requires valid "
                "'cas_bp_gate_c_manifest_sha256'"
            )
        cas_sha = raw_cas

    return VerifiedReleaseRecord(
        path=str(target),
        sha256=actual_sha,
        created_date=created_date_raw,
        aurora_gate_c_manifest_sha256=aurora_sha,
        cas_bp_state=state,
        cas_bp_gate_c_manifest_sha256=cas_sha,
    )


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
        if not isinstance(entry, dict):
            raise LockManifestError("Each size_runs entry must be a JSON object")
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
    return table


def decision_from_size_runs(size_runs: object) -> SizeDecision:
    """The decision rule of SAP paper 1 section 7 on the 192 rejection counts.

    Gives every field of ``paper1-decision-level-v1`` that follows from the counts:
    ``criteria``, ``alpha_prime_search``, ``status``, ``reason_code`` and the levels.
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

    # Step 2: the largest alpha' whose point estimates pass at every rho.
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


def verify_decision_level(
    path: str | os.PathLike[str],
    *,
    expected_sha256: str,
    expected_dataset: str,
    expected_protocol: str,
    expected_gate_c_sha256: str,
    expected_git_commit: str,
    counts_file_path: str | os.PathLike[str],
) -> VerifiedDecisionLevel:
    """Verify ``paper1-decision-level-v1`` before Phase 2 analysis (SAP sections 2 & 7).

    - Raw-byte SHA-256 of the decision-level file must match ``expected_sha256``.
    - Raw-byte SHA-256 of ``counts_file_path`` must match ``counts_file_sha256``
      (required, never optional).
    - Checks ``dataset``, ``protocol``, ``gate_c_manifest_sha256``,
      ``git_commit``, ``seeds``, and decimal-string ``alpha_one_sided``/``holm_levels``.
    - Recomputes ``cp_upper``, ``criteria``, ``alpha_prime_search``, ``status``,
      ``reason_code`` and the levels from ``size_runs`` and compares each with the
      file. When ``reason_code`` is an early-stop code, before the size simulation,
      ``size_runs``, ``criteria`` and ``alpha_prime_search`` must be null.
    """
    if not is_hex_sha256(expected_sha256):
        raise LockManifestError(
            "expected_sha256 must be a 64-char lowercase hex SHA-256"
        )
    if not is_hex_sha256(expected_gate_c_sha256):
        raise LockManifestError(
            "expected_gate_c_sha256 must be a 64-char lowercase hex SHA-256"
        )
    if not is_git_commit_sha(expected_git_commit):
        raise LockManifestError(
            "expected_git_commit must be a 40-char lowercase Git commit SHA"
        )

    target = Path(path)
    data, actual_sha = _load_external_json_file(target, "decision level")
    if actual_sha != expected_sha256:
        raise LockManifestError(
            f"Decision-level file SHA-256 mismatch: expected {expected_sha256}, "
            f"got {actual_sha}"
        )
    if data.get("schema_version") != DECISION_LEVEL_SCHEMA:
        raise LockManifestError(
            f"Decision-level schema_version must be {DECISION_LEVEL_SCHEMA!r}"
        )

    dataset = data.get("dataset")
    if dataset != expected_dataset:
        raise LockManifestError(
            f"Decision-level dataset mismatch: expected {expected_dataset!r}, "
            f"got {dataset!r}"
        )
    protocol = data.get("protocol")
    if protocol != expected_protocol:
        raise LockManifestError(
            f"Decision-level protocol mismatch: expected {expected_protocol!r}, "
            f"got {protocol!r}"
        )
    gate_c_sha = data.get("gate_c_manifest_sha256")
    if gate_c_sha != expected_gate_c_sha256:
        raise LockManifestError(
            "Decision-level gate_c_manifest_sha256 does not match active Gate C manifest"
        )
    git_commit = data.get("git_commit")
    if git_commit != expected_git_commit:
        raise LockManifestError(
            f"Decision-level git_commit mismatch: expected {expected_git_commit!r}, "
            f"got {git_commit!r}"
        )

    counts_sha = data.get("counts_file_sha256")
    if not is_hex_sha256(counts_sha):
        raise LockManifestError(
            "Decision-level file missing valid 'counts_file_sha256'"
        )
    c_path = Path(counts_file_path)
    if not c_path.is_file():
        raise LockManifestError(f"Counts file not found: {c_path}")
    actual_counts_sha = sha256_bytes_file(c_path)
    if actual_counts_sha != counts_sha:
        raise LockManifestError(
            f"Counts file SHA-256 mismatch: decision file records {counts_sha}, "
            f"disk file has {actual_counts_sha}"
        )

    seeds = data.get("seeds")
    if seeds != EXPECTED_SEEDS:
        raise LockManifestError(
            f"Decision-level seeds must equal {EXPECTED_SEEDS}, got {seeds!r}"
        )

    status = data.get("status")
    reason_code = data.get("reason_code")
    alpha = data.get("alpha_one_sided")
    holm = data.get("holm_levels")

    if status not in DECISION_STATUSES:
        raise LockManifestError(
            f"Decision-level status must be one of {DECISION_STATUSES}, got {status!r}"
        )
    if reason_code not in ALL_REASON_CODES:
        raise LockManifestError(f"Decision-level reason_code invalid: {reason_code!r}")

    missing = {"size_runs", "criteria", "alpha_prime_search"} - set(data)
    if missing:
        raise LockManifestError(
            f"Decision-level file lacks {sorted(missing)} (SAP paper 1 section 2)"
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
        return VerifiedDecisionLevel(
            path=str(target),
            sha256=actual_sha,
            dataset=dataset,
            protocol=protocol,
            counts_file_sha256=counts_sha,
            gate_c_manifest_sha256=gate_c_sha,
            git_commit=git_commit,
            status=status,
            reason_code=reason_code,
            alpha_one_sided=None,
            holm_levels=None,
        )

    # Full recomputation from size_runs (192 entries) per SAP section 2 & 7.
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

    return VerifiedDecisionLevel(
        path=str(target),
        sha256=actual_sha,
        dataset=dataset,
        protocol=protocol,
        counts_file_sha256=counts_sha,
        gate_c_manifest_sha256=gate_c_sha,
        git_commit=git_commit,
        status=status,
        reason_code=reason_code,
        alpha_one_sided=decision.alpha_one_sided,
        holm_levels=decision.holm_levels,
    )


def write_canonical_json(
    path: str | os.PathLike[str], payload: Mapping[str, object]
) -> str:
    """Write UTF-8, LF-only, sorted-key strict JSON and return raw-byte SHA-256.

    Refuses to overwrite an existing file.
    """
    target = Path(path)
    if target.exists():
        raise FileExistsError(f"Refusing to overwrite existing file: {target}")
    text = (
        json.dumps(
            strict_json(dict(payload)), indent=2, sort_keys=True, allow_nan=False
        )
        + "\n"
    )
    raw = text.encode("utf-8")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def build_unblind_audit_record(
    *,
    source: str,
    protocol: str,
    unblind_phase: str,
    gate_c: VerifiedGateC,
    input_sha256: Mapping[str, str],
    release_record: VerifiedReleaseRecord | None = None,
    decision_level: VerifiedDecisionLevel | None = None,
) -> dict:
    """The log entry of one reader that is about to see labels (SAP section 2)."""
    record = {
        "schema_version": UNBLIND_LOG_SCHEMA,
        "event": "labels_opened",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "source": source,
        "protocol": protocol,
        "unblind_phase": unblind_phase,
        "git_commit": gate_c.code_commit,
        "gate_b_manifest_sha256": gate_c.gate_b.manifest_sha256,
        "gate_c_manifest_sha256": gate_c.manifest_sha256,
        "sap_sha256": gate_c.gate_b.sap_sha256,
        "config_sha256": gate_c.gate_b.config_sha256,
        "signal_config_sha256": gate_c.signal_config_sha256,
        "env_lock_sha256": gate_c.env_lock_sha256,
        "release_record_sha256": (
            release_record.sha256 if release_record is not None else None
        ),
        "input_sha256": dict(sorted(input_sha256.items())),
        "decision_level_sha256": (
            decision_level.sha256 if decision_level is not None else None
        ),
        "decision_level_status": (
            decision_level.status if decision_level is not None else None
        ),
        "counts_file_sha256": (
            decision_level.counts_file_sha256 if decision_level is not None else None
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
