"""Governance guards for paper 1 datasets (SAP paper 1 section 2).

Shared by Aurora-BP now and CAS-BP later so both datasets enforce the exact same
blinding, single-source isolation, and lock-manifest rules:

- Process-level single-source guard: one run loads at most one dataset source
  (DUA Aurora-BP ii.b, CAS-BP; SAP paper 1 section 2).
- Three-stage access control: ``PRE_GATE_B`` (default blinded),
  ``GATE_B_TO_GATE_C`` (SAP locked, dry-run only on synthetic labels), and
  unblinding in two phases (``UNBLINDED_COUNT`` then ``UNBLINDED_ANALYSIS``).
- Lock-manifest verification: Gate B manifest (SAP commit, SAP/config SHA-256),
  Gate C manifest (Gate B SHA-256, optional CAS-BP addendum SHA-256, exact Git
  HEAD == code_commit, clean working tree, tracked code hashes, environment lock
  matching Python + installed packages), and decision-level file SHA-256 between
  phase 1 (count) and phase 2 (analysis).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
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
from typing import Mapping

from software._provenance import strict_json, text_file_sha256, text_sha256

GATE_B_SCHEMA = "paper1-gate-b-lock-v1"
GATE_C_SCHEMA = "paper1-gate-c-lock-v1"
UNMASK_COUNTS_SCHEMA = "paper1-unmask-counts-v1"
DECISION_LEVEL_SCHEMA = "paper1-decision-level-v1"
ENV_LOCK_SCHEMA = "paper1-env-lock-v1"
DECISION_STATUSES = ("nominal", "alpha_prime", "descriptive_only")
NOMINAL_ALPHA = 0.025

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
    """Raised when Gate B, Gate C, or decision-level lock verification fails."""


class AccessStage(str, Enum):
    """Paper 1 data-access stages (SAP paper 1 section 2)."""

    PRE_GATE_B = "pre_gate_b"
    GATE_B_TO_GATE_C = "gate_b_to_gate_c"
    UNBLINDED_COUNT = "unblinded_count"
    UNBLINDED_ANALYSIS = "unblinded_analysis"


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
    """Raw-byte SHA-256 hex digest of ``path`` (for binary/raw dataset files)."""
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
    full = Path(os.path.abspath(candidate if candidate.is_absolute() else root / candidate))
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
    committed = _git_output(root, "rev-parse", "--verify", "--quiet", f"HEAD:./{rel_posix}")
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


def _load_json_file(path: Path, label: str) -> tuple[dict, str]:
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
    *,
    python_version: str | None = None,
    package_version_getter=pkg_version,
) -> str:
    """Verify the environment lock file hash, Python version, and installed packages."""
    if not is_hex_sha256(expected_sha256):
        raise LockManifestError("env_lock_sha256 must be a 64-char lowercase hex SHA-256")
    path = Path(env_lock_path)
    data, actual_sha = _load_json_file(path, "environment lock")
    if actual_sha != expected_sha256:
        raise LockManifestError(
            f"Environment lock SHA-256 mismatch: expected {expected_sha256}, got {actual_sha}"
        )
    if data.get("schema_version") != ENV_LOCK_SCHEMA:
        raise LockManifestError(
            f"Environment lock schema_version must be {ENV_LOCK_SCHEMA!r}"
        )
    expected_python = data.get("python")
    if not isinstance(expected_python, str) or not expected_python.strip():
        raise LockManifestError("Environment lock must specify 'python' version string")
    current_python = python_version if python_version is not None else platform.python_version()
    if current_python != expected_python:
        raise LockManifestError(
            f"Python version mismatch: running {current_python!r}, "
            f"lock requires {expected_python!r}"
        )
    packages = data.get("packages")
    if not isinstance(packages, dict) or not packages:
        raise LockManifestError("Environment lock must specify a non-empty 'packages' mapping")
    mismatches = []
    for pkg_name, locked_ver in sorted(packages.items()):
        if not isinstance(pkg_name, str) or not isinstance(locked_ver, str):
            raise LockManifestError("Environment lock package entries must map str -> str")
        try:
            installed = package_version_getter(pkg_name)
        except PackageNotFoundError:
            mismatches.append(f"{pkg_name}: not installed (locked {locked_ver})")
            continue
        if installed != locked_ver:
            mismatches.append(f"{pkg_name}: installed {installed} != locked {locked_ver}")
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
    """Verified Gate C lock manifest (code + environment locked before unblinding)."""

    manifest_path: str
    manifest_sha256: str
    gate_b: VerifiedGateB
    code_commit: str
    code_files_sha256: Mapping[str, str]
    env_lock_path: str
    env_lock_sha256: str
    cas_bp_addendum_path: str | None
    cas_bp_addendum_sha256: str | None


@dataclass(frozen=True)
class VerifiedDecisionLevel:
    """Verified Type-I decision level file registered on OSF after Phase 1 count
    (SAP paper 1 section 2, ``paper1-decision-level-v1``, finalized 2026-12-17)."""

    path: str
    sha256: str
    dataset: str
    counts_file_sha256: str
    gate_c_manifest_sha256: str
    status: str  # "nominal", "alpha_prime", or "descriptive_only"
    alpha_one_sided: float | None
    holm_levels: tuple[float, float] | None

    @property
    def allows_confirmatory_tests(self) -> bool:
        return self.status in ("nominal", "alpha_prime")


def verify_gate_b_manifest(
    manifest_path: str | os.PathLike[str],
    *,
    repo_root: str | os.PathLike[str],
    check_git: bool = True,
) -> VerifiedGateB:
    """Verify a Gate B lock manifest (SAP paper 1 section 2)."""
    root = Path(os.path.abspath(repo_root))
    m_path = Path(manifest_path)
    if not m_path.is_absolute():
        m_path = root / m_path
    data, manifest_sha = _load_json_file(m_path, "Gate B manifest")
    if data.get("schema_version") != GATE_B_SCHEMA:
        raise LockManifestError(
            f"Gate B manifest schema_version must be {GATE_B_SCHEMA!r}"
        )
    sap_commit = data.get("sap_commit")
    if not is_git_commit_sha(sap_commit):
        raise LockManifestError("Gate B manifest must specify a 40-char lowercase sap_commit")
    sap_path = data.get("sap_path")
    sap_sha = data.get("sap_sha256")
    config_path = data.get("config_path")
    config_sha = data.get("config_sha256")
    if not isinstance(sap_path, str) or not is_hex_sha256(sap_sha):
        raise LockManifestError("Gate B manifest missing valid sap_path/sap_sha256")
    if not isinstance(config_path, str) or not is_hex_sha256(config_sha):
        raise LockManifestError("Gate B manifest missing valid config_path/config_sha256")

    sap_rel = _resolve_repo_relative(root, sap_path)
    config_rel = _resolve_repo_relative(root, config_path)
    if text_file_sha256(root / sap_rel) != sap_sha:
        raise LockManifestError(f"SAP file SHA-256 differs from Gate B manifest: {sap_rel.as_posix()!r}")
    if text_file_sha256(root / config_rel) != config_sha:
        raise LockManifestError(
            f"Config file SHA-256 differs from Gate B manifest: {config_rel.as_posix()!r}"
        )
    if check_git:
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
    repo_root: str | os.PathLike[str],
    expected_manifest_sha256: str | None = None,
    python_version: str | None = None,
    package_version_getter=pkg_version,
) -> VerifiedGateC:
    """Verify a Gate C lock manifest before any unblinding (SAP paper 1 section 2).

    The Gate C manifest itself is a separate file (typically stored outside the
    repository and anchored by its SHA-256 on OSF, because a file committed in
    ``code_commit`` cannot record ``code_commit``). Always enforces:
    - optional OSF-anchored ``expected_manifest_sha256``;
    - exact ``HEAD == code_commit`` and clean working tree;
    - Gate B manifest hash + verification;
    - optional CAS-BP addendum hash + git clean check;
    - all locked repo files (SAP, config, code files, env lock) tracked,
      unchanged against HEAD, matching SHA-256;
    - environment lock matching Python + installed packages.
    """
    root = Path(os.path.abspath(repo_root))
    m_path = Path(manifest_path)
    if not m_path.is_absolute():
        m_path = Path(os.path.abspath(m_path))
    data, manifest_sha = _load_json_file(m_path, "Gate C manifest")
    if expected_manifest_sha256 is not None:
        if not is_hex_sha256(expected_manifest_sha256):
            raise LockManifestError(
                "expected_manifest_sha256 must be a 64-char lowercase hex SHA-256"
            )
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
        raise LockManifestError("Gate C manifest missing valid gate_b_manifest_path/sha256")
    gate_b_path = Path(gate_b_path_raw)
    if not gate_b_path.is_absolute():
        candidate_beside = m_path.parent / gate_b_path
        gate_b_path = candidate_beside if candidate_beside.is_file() else root / gate_b_path
    gate_b = verify_gate_b_manifest(gate_b_path, repo_root=root, check_git=True)
    if gate_b.manifest_sha256 != gate_b_sha:
        raise LockManifestError("Gate B manifest SHA-256 differs from Gate C manifest")
    verify_git_file_unchanged(root, gate_b.sap_path)
    verify_git_file_unchanged(root, gate_b.config_path)

    addendum_path = data.get("cas_bp_addendum_path")
    addendum_sha = data.get("cas_bp_addendum_sha256")
    verified_addendum_path: str | None = None
    verified_addendum_sha: str | None = None
    if addendum_path is not None:
        if not isinstance(addendum_path, str) or not is_hex_sha256(addendum_sha):
            raise LockManifestError("Invalid cas_bp_addendum_path/cas_bp_addendum_sha256")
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
        raise LockManifestError("Gate C manifest missing valid env_lock_path/env_lock_sha256")
    env_rel = verify_git_file_unchanged(root, env_path)
    verify_environment_lock(
        root / env_rel,
        env_sha,
        python_version=python_version,
        package_version_getter=package_version_getter,
    )

    return VerifiedGateC(
        manifest_path=str(m_path),
        manifest_sha256=manifest_sha,
        gate_b=gate_b,
        code_commit=code_commit,
        code_files_sha256=verified_code,
        env_lock_path=env_rel.as_posix(),
        env_lock_sha256=env_sha,
        cas_bp_addendum_path=verified_addendum_path,
        cas_bp_addendum_sha256=verified_addendum_sha,
    )


def verify_decision_level(
    path: str | os.PathLike[str],
    expected_sha256: str,
    *,
    expected_dataset: str | None = None,
    expected_gate_c_sha256: str | None = None,
    counts_file_path: str | os.PathLike[str] | None = None,
) -> VerifiedDecisionLevel:
    """Verify the decision-level file produced after Phase 1 count and Type-I check.

    Follows SAP paper 1 section 2 (``paper1-decision-level-v1``, finalized
    2026-12-17):
    - SHA-256 is computed on the exact raw bytes of the file on disk.
    - Checks ``dataset``, ``gate_c_manifest_sha256``, ``counts_file_sha256``
      (against ``counts_file_path`` when given), and consistency between
      ``status`` (``nominal`` / ``alpha_prime`` / ``descriptive_only``),
      ``alpha_one_sided``, and ``holm_levels``.
    - Any mismatch raises ``LockManifestError`` (halts the entire analysis run).
    """
    if not is_hex_sha256(expected_sha256):
        raise LockManifestError(
            "expected_decision_level_sha256 must be a 64-char lowercase hex SHA-256"
        )
    target = Path(path)
    if not target.is_file():
        raise LockManifestError(f"decision level file not found: {target}")
    actual_sha = sha256_bytes_file(target)
    if actual_sha != expected_sha256:
        raise LockManifestError(
            f"Decision-level file SHA-256 mismatch: expected {expected_sha256}, "
            f"got {actual_sha}"
        )
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise LockManifestError("Could not parse decision level JSON") from exc
    if not isinstance(data, dict):
        raise LockManifestError("decision level must be a JSON object")
    if data.get("schema_version") != DECISION_LEVEL_SCHEMA:
        raise LockManifestError(
            f"Decision-level schema_version must be {DECISION_LEVEL_SCHEMA!r}"
        )

    dataset = data.get("dataset")
    if not isinstance(dataset, str) or not dataset.strip():
        raise LockManifestError("Decision-level file missing valid 'dataset'")
    if expected_dataset is not None and dataset != expected_dataset:
        raise LockManifestError(
            f"Decision-level dataset mismatch: expected {expected_dataset!r}, "
            f"got {dataset!r}"
        )

    gate_c_sha = data.get("gate_c_manifest_sha256")
    if not is_hex_sha256(gate_c_sha):
        raise LockManifestError(
            "Decision-level file missing valid 'gate_c_manifest_sha256'"
        )
    if expected_gate_c_sha256 is not None and gate_c_sha != expected_gate_c_sha256:
        raise LockManifestError(
            "Decision-level gate_c_manifest_sha256 does not match active Gate C manifest"
        )

    counts_sha = data.get("counts_file_sha256")
    if not is_hex_sha256(counts_sha):
        raise LockManifestError(
            "Decision-level file missing valid 'counts_file_sha256'"
        )
    if counts_file_path is not None:
        c_path = Path(counts_file_path)
        if not c_path.is_file():
            raise LockManifestError(f"Counts file not found: {c_path}")
        actual_counts_sha = sha256_bytes_file(c_path)
        if actual_counts_sha != counts_sha:
            raise LockManifestError(
                f"Counts file SHA-256 mismatch: decision file records {counts_sha}, "
                f"disk file has {actual_counts_sha}"
            )

    status = data.get("status")
    if status not in DECISION_STATUSES:
        raise LockManifestError(
            f"Decision-level status must be one of {DECISION_STATUSES}, got {status!r}"
        )
    alpha = data.get("alpha_one_sided")
    holm = data.get("holm_levels")

    if status == "descriptive_only":
        if alpha is not None or holm is not None:
            raise LockManifestError(
                "status 'descriptive_only' requires alpha_one_sided=null and "
                "holm_levels=null"
            )
        return VerifiedDecisionLevel(
            path=str(target),
            sha256=actual_sha,
            dataset=dataset,
            counts_file_sha256=counts_sha,
            gate_c_manifest_sha256=gate_c_sha,
            status=status,
            alpha_one_sided=None,
            holm_levels=None,
        )

    if (
        isinstance(alpha, bool)
        or not isinstance(alpha, (int, float))
        or not math.isfinite(float(alpha))
    ):
        raise LockManifestError("alpha_one_sided must be a finite number")
    alpha_f = float(alpha)
    if status == "nominal":
        if not math.isclose(alpha_f, NOMINAL_ALPHA, rel_tol=0.0, abs_tol=1e-12):
            raise LockManifestError(
                f"status 'nominal' requires alpha_one_sided == {NOMINAL_ALPHA}, "
                f"got {alpha_f}"
            )
    else:  # alpha_prime
        if not (0.0 < alpha_f < NOMINAL_ALPHA):
            raise LockManifestError(
                f"status 'alpha_prime' requires 0 < alpha_one_sided < {NOMINAL_ALPHA}, "
                f"got {alpha_f}"
            )

    if (
        not isinstance(holm, list)
        or len(holm) != 2
        or any(
            isinstance(v, bool)
            or not isinstance(v, (int, float))
            or not math.isfinite(float(v))
            for v in holm
        )
    ):
        raise LockManifestError("holm_levels must be a 2-element list of finite numbers")
    h1, h2 = float(holm[0]), float(holm[1])
    if not (
        math.isclose(h1, alpha_f / 2.0, rel_tol=1e-9, abs_tol=1e-12)
        and math.isclose(h2, alpha_f, rel_tol=1e-9, abs_tol=1e-12)
    ):
        raise LockManifestError(
            f"holm_levels {[h1, h2]} inconsistent with alpha_one_sided={alpha_f}"
        )

    return VerifiedDecisionLevel(
        path=str(target),
        sha256=actual_sha,
        dataset=dataset,
        counts_file_sha256=counts_sha,
        gate_c_manifest_sha256=gate_c_sha,
        status=status,
        alpha_one_sided=alpha_f,
        holm_levels=(h1, h2),
    )


def write_canonical_json(path: str | os.PathLike[str], payload: Mapping[str, object]) -> str:
    """Write UTF-8, LF-only, sorted-key strict JSON and return raw-byte SHA-256
    (SAP paper 1 section 2: format for ``paper1-unmask-counts-v1`` and
    ``paper1-decision-level-v1``). Refuses to overwrite an existing file."""
    target = Path(path)
    if target.exists():
        raise FileExistsError(f"Refusing to overwrite existing file: {target}")
    text = json.dumps(strict_json(dict(payload)), indent=2, sort_keys=True, allow_nan=False) + "\n"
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
    decision_level: VerifiedDecisionLevel | None = None,
) -> dict:
    """Build a JSON-serializable audit record for every unblinded run (SAP section 2)."""
    record = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "source": source,
        "protocol": protocol,
        "unblind_phase": unblind_phase,
        "git_commit": gate_c.code_commit,
        "gate_b_manifest_sha256": gate_c.gate_b.manifest_sha256,
        "gate_c_manifest_sha256": gate_c.manifest_sha256,
        "sap_sha256": gate_c.gate_b.sap_sha256,
        "config_sha256": gate_c.gate_b.config_sha256,
        "env_lock_sha256": gate_c.env_lock_sha256,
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
