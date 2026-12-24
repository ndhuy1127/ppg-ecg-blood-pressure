"""Blinded reader, hierarchical catalog, and SHA-256 inventory for Aurora-BP.

Implements the data-access, blinding, and unblinding rules of
``docs/protocol/sap_paper1_v0.md`` (sections 2, 3.1, 3.2, 5; updated 2026-12-20):

- **Default blinded mode (``PRE_GATE_B``):** only allowlisted measurement columns
  are sliced at parse time via tab scanning (forbidden columns are never even
  allocated as strings in memory and never appear in errors, exception chains,
  or logs).
- **Registered dev-set file blocking:** ``AuroraBPReader`` accepts ONLY a dev
  PID file whose raw-byte SHA-256 is registered in SAP sections 3.1/5 (no
  caller-supplied lists, no self-matching unverified files). The reader's
  ``stage`` is immutable once constructed.
- **Direct ZIP streaming:** waveform TSVs are read directly from
  ``measurements_<protocol>.zip`` via ``zipfile.ZipFile`` without extracting any
  unencrypted file to disk (DUA i.D, i.E).
- **Non-dev structural integrity check:** verifies openability, header columns,
  column counts, sample count, and timebase ``t`` without parsing ``ekg``,
  ``optical``, ``accel_*``, or ``pressure`` values into numbers.
- **Gate B -> C dry-run:** streams non-dev waveforms with seed-generated
  synthetic BP labels; accepts ONLY fixed-vocabulary ``status`` and ``flags``
  values so no signal value can leak through free-form strings.
- **Unblinding (``UNBLINDED_COUNT`` -> ``UNBLINDED_ANALYSIS``):** both require
  verified Gate C manifest AND verified ``paper1-release-v1`` (CAS-BP waiting
  rule), the list of the WHOLE development group, and an unblinding log whose
  entry is on disk before any label is read (2026-12-24). Phase 1 runs the full
  locked pipeline for both protocols, with the signal config named by the Gate C
  manifest and ``paper1_models.outer_folds``, and outputs ONLY the combined
  ``paper1-unmask-counts-v1`` file plus the unblinding log (zero cuff-failure or
  out-of-range summaries).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import io
import math
import os
from pathlib import Path
import time
import zipfile

import numpy as np

from software._provenance import strict_json
from software.data_io.paper1_guard import (
    UNBLIND_LOG_SCHEMA,
    UNMASK_COUNTS_SCHEMA,
    AccessStage,
    BlindingViolationError,
    LockManifestError,
    VerifiedDecisionLevel,
    VerifiedGateB,
    VerifiedGateC,
    VerifiedReleaseRecord,
    append_unblind_log,
    build_unblind_audit_record,
    claim_dataset_source,
    hash_bytes_file,
    is_hex_sha256,
    sha256_bytes_file,
    verify_decision_level,
    verify_gate_b_manifest,
    verify_gate_c_manifest,
    verify_release_record,
    write_canonical_json,
)
from software.evaluation.paper1_models import outer_folds as compute_outer_folds
from software.feature_extraction.paper1_aurora import (
    PAPER1_CONFIGS,
    SIGNAL_CONFIG_SCHEMA,
    Paper1SignalConfig,
    compute_delta_features,
    extract_aurora_window_features,
)

DATASET_SOURCE = "aurora_bp"
PROTOCOLS = ("auscultatory", "oscillometric")
PROTOCOL_PID_PREFIX = {"auscultatory": "a", "oscillometric": "o"}

# SAP paper 1 section 6: locked outer-fold seed.
SEED_OUTER = 20261209

# SHA-256 of the registered PID lists of the development group: all of it (28
# oscillometric and 34 auscultatory people, SAP section 3.1), and its tuning and
# holdout halves (14 and 17 people each, SAP section 5, 2026-12-17). From Gate B on
# the reader takes "full" only: with half a list the other half would count as
# scored people (2026-12-24).
REGISTERED_DEV_LIST_SHA256: dict[str, dict[str, str]] = {
    "oscillometric": {
        "full": "f46651ae90b2d9b69a042b3b51d4fa2bec4222bebe2dff144efff475393357c1",
        "tuning": "50617f53d3a965467e938cc1a0911645401588287ff40cfc21e97f91893574b3",
        "holdout": "3cfc461d0b141c9e31b630a031a0095d0ce33cb0cae4426aa65e174c4259d5a8",
    },
    "auscultatory": {
        "full": "189136dc0c04a6adc248ebf4bdc0ca323166b155b573d9c64db490589b02e6f8",
        "tuning": "b7199d73ef7074e725775e5fa978b24c4f4d707cc0efb9403614a8c8cc740c8c",
        "holdout": "fa052388e43c3338db167d40c7e81282c9d2872a9389cdfd77f8ace591fd9ebc",
    },
}

# Primary RQ-A baseline & scored measurement labels (SAP paper 1 section 3.2).
PRIMARY_BASELINE_CANDIDATES: dict[str, tuple[str, ...]] = {
    "oscillometric": ("Sitting arm lap",),
    "auscultatory": (
        "Seated calibration 1",
        "Seated calibration 2",
        "Seated calibration 3",
        "Static seated challenge 1",
        "Static seated challenge 2",
        "Static seated challenge 3",
    ),
}
PRIMARY_RETURN_MEASUREMENTS: dict[str, frozenset[str]] = {
    "oscillometric": frozenset({"Sitting arm lap"}),
    "auscultatory": frozenset(
        {
            "Temporal seated challenge 1",
            "Temporal seated challenge 2",
            "Temporal seated challenge 3",
        }
    ),
}

EXPECTED_ZENODO_FILES = (
    "DataUseAgreement_AuroraBPStudyData.pdf",
    "README.md",
    "participants.tsv",
    "measurements_auscultatory.tsv",
    "measurements_oscillometric.tsv",
    "features.tsv",
    "measurements_auscultatory.zip",
    "measurements_oscillometric.zip",
)

# SAP paper 1 section 2 (amended 2026-12-10): exact allowlists.
MEASUREMENT_ALLOWED_COLUMNS = (
    "pid",
    "phase",
    "measurement",
    "date_time",
    "optical_quality",
    "waveforms_generated",
    "waveform_file_path",
)
DEV_ONLY_MEASUREMENT_COLUMNS = ("duration",)
UNBLINDED_LABEL_COLUMNS = ("sbp", "dbp")

# Waveform allowlist NEVER includes ``pressure`` (tonometry wrist pressure tracks BP).
WAVEFORM_ALLOWED_COLUMNS = ("t", "ekg", "optical", "accel_x", "accel_y", "accel_z")

# Fixed vocabularies for Gate C dry-run (prevents leaking values via free strings).
ALLOWED_DRY_RUN_STATUSES = frozenset(
    {
        "ok",
        "no_waveform",
        "bad_timebase",
        "short_file",
        "posture_changed",
        "bad_ppg_polarity",
        "bad_ecg_polarity",
        "no_pat",
        "no_ppg_features",
        "error",
    }
)
ALLOWED_DRY_RUN_FLAGS = frozenset(
    {
        "accel_missing",
        "ppg_ok",
        "pat_ok",
        "pat_jump",
        "below_n_min",
        "between_n_min_and_2k",
        "ambiguous_ecg_polarity",
        "ambiguous_ppg_polarity",
    }
)

# SAP paper 1 section 3.1: reporting-only extreme-BP bounds (never used to drop rows
# from the primary valid-cuff rule).
EXTREME_SBP_RANGE = (60.0, 260.0)
EXTREME_DBP_RANGE = (30.0, 160.0)

_TRUE_TOKENS = frozenset(("1", "true"))
_FALSE_TOKENS = frozenset(("0", "false", ""))
_EMPTY_FLOAT_TOKENS = frozenset(("", "na", "nan", "null", "none"))
_ALLOWED_DRY_RUN_KEYS = frozenset(("status", "flags"))


class AuroraBPFormatError(ValueError):
    """Sanitized TSV/ZIP format error (never includes raw row or forbidden values)."""


class InventoryError(ValueError):
    """Raised when dataset inventory files are missing or SHA-256 hashes mismatch."""


# ---------------------------------------------------------------------------
# Dev-set selection & loading (SAP paper 1 sections 3.1 and 5)
# ---------------------------------------------------------------------------


def draw_dev_pids(
    pids: Iterable[str],
    *,
    seed: int,
    fraction: float = 0.05,
) -> tuple[str, ...]:
    """Deterministically draw ``ceil(fraction * N)`` dev participants."""
    if not (0.0 < fraction <= 1.0):
        raise ValueError("fraction must be in (0, 1]")
    unique = sorted({str(pid).strip() for pid in pids if str(pid).strip()})
    if not unique:
        raise ValueError("pids must contain at least one non-empty participant ID")
    rng = np.random.Generator(np.random.PCG64(int(seed)))
    n_dev = math.ceil(fraction * len(unique))
    order = rng.permutation(len(unique))[:n_dev]
    return tuple(unique[int(idx)] for idx in order)


def format_dev_pid_list(dev_pids: Iterable[str]) -> bytes:
    """Serialize dev PIDs as LF-terminated lines (one PID per line, trailing LF)."""
    cleaned = [str(pid).strip() for pid in dev_pids if str(pid).strip()]
    if not cleaned or len(set(cleaned)) != len(cleaned):
        raise ValueError("dev_pids must be non-empty with unique participant IDs")
    return ("\n".join(cleaned) + "\n").encode("utf-8")


def load_dev_pid_list(
    path: str | os.PathLike[str],
    *,
    protocol: str | None = None,
    expected_sha256: str | None = None,
    require_registered: bool = False,
) -> tuple[frozenset[str], str]:
    """Load dev-set PIDs from a text file and verify its raw-byte SHA-256.

    When ``require_registered=True`` (always enforced by ``AuroraBPReader``),
    the file's raw-byte SHA-256 must match one of the registered digests in
    ``REGISTERED_DEV_LIST_SHA256[protocol]`` (SAP sections 2, 3.1, 5).
    """
    target = Path(path)
    if not target.is_file():
        raise InventoryError(f"Dev PID list file not found: {target}")
    actual_sha = sha256_bytes_file(target)
    if expected_sha256 is not None:
        if not is_hex_sha256(expected_sha256):
            raise InventoryError(
                "expected_sha256 must be a 64-char lowercase hex digest"
            )
        if actual_sha != expected_sha256:
            raise InventoryError(
                f"Dev PID list SHA-256 mismatch: expected {expected_sha256}, "
                f"got {actual_sha}"
            )
    if require_registered:
        if protocol not in REGISTERED_DEV_LIST_SHA256:
            raise ValueError(f"Unknown protocol for registered dev list: {protocol!r}")
        if actual_sha not in REGISTERED_DEV_LIST_SHA256[protocol].values():
            raise BlindingViolationError(
                f"Dev PID list SHA-256 {actual_sha} is not a registered list for "
                f"protocol {protocol!r} (SAP paper 1 sections 2, 3.1 and 5)"
            )
    utf8_failed = False
    raw_text = ""
    try:
        raw_text = target.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        utf8_failed = True
    if utf8_failed:
        raise AuroraBPFormatError("Could not read dev PID list as UTF-8")

    pids: list[str] = []
    seen: set[str] = set()
    for line_no, raw_line in enumerate(raw_text.splitlines(), start=1):
        token = raw_line.strip()
        if not token:
            continue
        if "\t" in token or " " in token:
            raise AuroraBPFormatError(
                f"dev_list:{line_no}: invalid participant ID format"
            )
        if token in seen:
            raise AuroraBPFormatError(f"dev_list:{line_no}: duplicate participant ID")
        seen.add(token)
        pids.append(token)
    if not pids:
        raise AuroraBPFormatError("Dev PID list is empty")
    return frozenset(pids), actual_sha


# ---------------------------------------------------------------------------
# Sanitized allowlist-only TSV helpers (never allocate forbidden columns!)
# ---------------------------------------------------------------------------


def _strip_line_ending(raw_line: str) -> str:
    if raw_line.endswith("\r\n"):
        return raw_line[:-2]
    if raw_line.endswith("\n") or raw_line.endswith("\r"):
        return raw_line[:-1]
    return raw_line


def _parse_tsv_header(
    raw_line: str,
    *,
    required_columns: Iterable[str],
    optional_allowed_columns: Iterable[str] = (),
    context_name: str,
) -> tuple[int, dict[str, int]]:
    """Parse TSV header and return ``(column_count, {allowed_col: index})``.

    Forbidden columns are never indexed or returned.
    """
    line = _strip_line_ending(raw_line).lstrip("\ufeff")
    if not line or not line.strip():
        raise AuroraBPFormatError(f"{context_name}:1: empty TSV header")
    columns = line.split("\t")
    if len(set(columns)) != len(columns):
        raise AuroraBPFormatError(f"{context_name}:1: duplicate column names in header")
    required = tuple(required_columns)
    allowed_set = set(required) | set(optional_allowed_columns)
    index_map: dict[str, int] = {}
    for idx, name in enumerate(columns):
        if name in allowed_set:
            index_map[name] = idx
    missing = [col for col in required if col not in index_map]
    if missing:
        raise AuroraBPFormatError(
            f"{context_name}:1: missing required columns {missing}"
        )
    return len(columns), index_map


def _split_checked_row(
    raw_line: str,
    *,
    expected_cols: int,
    index_map: Mapping[str, int],
    context_name: str,
    line_no: int,
) -> dict[str, str]:
    """Verify exact column count and extract ONLY allowlisted columns by scanning
    tab boundaries in ``raw_line`` — forbidden column cells are NEVER sliced or
    allocated as strings in memory (SAP paper 1 section 2, 2026-12-20).

    Never echoes row content on error.
    """
    line = _strip_line_ending(raw_line)
    actual_cols = line.count("\t") + 1
    if actual_cols != expected_cols:
        raise AuroraBPFormatError(
            f"{context_name}:{line_no}: expected {expected_cols} columns, "
            f"got {actual_cols}"
        )
    if not index_map:
        return {}
    by_idx = {idx: name for name, idx in index_map.items()}
    max_wanted = max(by_idx)
    out: dict[str, str] = {}
    start = 0
    col = 0
    while col <= max_wanted:
        tab_pos = line.find("\t", start)
        end = len(line) if tab_pos == -1 else tab_pos
        col_name = by_idx.get(col)
        if col_name is not None:
            out[col_name] = line[start:end]
        if tab_pos == -1:
            break
        start = tab_pos + 1
        col += 1
    return out


def _parse_optional_float(
    token: str,
    *,
    context_name: str,
    line_no: int,
    col_name: str,
    allow_nan_tokens: bool = True,
) -> float | None:
    cleaned = token.strip()
    if not cleaned:
        return None
    if allow_nan_tokens and cleaned.lower() in _EMPTY_FLOAT_TOKENS:
        return None
    value: float | None = None
    try:
        value = float(cleaned)
    except ValueError:
        pass
    if value is None:
        raise AuroraBPFormatError(
            f"{context_name}:{line_no}: invalid float in column {col_name!r}"
        )
    if not math.isfinite(value):
        if allow_nan_tokens and math.isnan(value):
            return None
        raise AuroraBPFormatError(
            f"{context_name}:{line_no}: non-finite float in column {col_name!r}"
        )
    return value


def _parse_waveform_float(
    token: str,
    *,
    context_name: str,
    line_no: int,
    col_name: str,
    require_finite: bool = False,
) -> float:
    cleaned = token.strip()
    if not cleaned or cleaned.lower() in _EMPTY_FLOAT_TOKENS:
        if require_finite:
            raise AuroraBPFormatError(
                f"{context_name}:{line_no}: missing value in column {col_name!r}"
            )
        return float("nan")
    value: float | None = None
    try:
        value = float(cleaned)
    except ValueError:
        pass
    if value is None:
        raise AuroraBPFormatError(
            f"{context_name}:{line_no}: invalid numeric value in column {col_name!r}"
        )
    if require_finite and not math.isfinite(value):
        raise AuroraBPFormatError(
            f"{context_name}:{line_no}: non-finite value in column {col_name!r}"
        )
    return value


def _parse_bool01(
    token: str,
    *,
    context_name: str,
    line_no: int,
    col_name: str,
) -> bool:
    cleaned = token.strip().lower()
    if cleaned in _TRUE_TOKENS:
        return True
    if cleaned in _FALSE_TOKENS:
        return False
    raise AuroraBPFormatError(
        f"{context_name}:{line_no}: invalid boolean flag in column {col_name!r}"
    )


def _parse_optional_datetime(
    token: str,
    *,
    context_name: str,
    line_no: int,
    col_name: str,
) -> datetime | None:
    cleaned = token.strip()
    if not cleaned:
        return None
    parsed: datetime | None = None
    try:
        parsed = datetime.fromisoformat(cleaned)
    except ValueError:
        pass
    if parsed is None:
        raise AuroraBPFormatError(
            f"{context_name}:{line_no}: invalid timestamp in column {col_name!r}"
        )
    return parsed


def _normalize_zip_member_path(raw_path: str) -> str:
    """Normalize a relative path inside a zip archive and reject path traversal."""
    normalized = raw_path.strip().replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    if not normalized or normalized.startswith("/") or "\x00" in normalized:
        raise AuroraBPFormatError("Invalid waveform_file_path")
    parts = normalized.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise AuroraBPFormatError("Unsafe waveform_file_path")
    return normalized


def _resolve_zip_member(
    namelist_set: frozenset[str],
    raw_path: str,
    protocol: str,
) -> str | None:
    """Resolve ``waveform_file_path`` against the zip archive's member names."""
    norm = _normalize_zip_member_path(raw_path)
    if norm in namelist_set:
        return norm
    prefix = f"measurements_{protocol}/"
    if not norm.startswith(prefix) and (prefix + norm) in namelist_set:
        return prefix + norm
    if norm.startswith(prefix):
        stripped = norm[len(prefix) :]
        if stripped in namelist_set:
            return stripped
    return None


def _member_matches_pid(member_name: str, pid: str) -> bool:
    """Check that a waveform zip member path belongs to ``pid``."""
    parts = member_name.split("/")
    filename = parts[-1]
    if not filename.startswith(f"{pid}."):
        return False
    if len(parts) >= 2 and not parts[-2].startswith("measurements_"):
        return parts[-2] == pid
    return True


# ---------------------------------------------------------------------------
# Data structures: participant -> visit (phase) -> measurement, waveform, reports
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MeasurementRecord:
    """One row of ``measurements_<protocol>.tsv`` (allowlisted fields only)."""

    pid: str
    protocol: str
    phase: str
    measurement: str
    date_time: datetime | None
    date_time_raw: str
    optical_quality: float | None
    waveforms_generated: bool
    waveform_file_path: str
    row_index: int
    is_dev: bool
    duration: float | None = None
    sbp: float | None = None
    dbp: float | None = None


@dataclass(frozen=True)
class VisitRecord:
    """All measurements of one participant during one visit (``phase``)."""

    pid: str
    phase: str
    measurements: tuple[MeasurementRecord, ...]

    def by_name(self, measurement_name: str) -> tuple[MeasurementRecord, ...]:
        return tuple(m for m in self.measurements if m.measurement == measurement_name)


@dataclass(frozen=True)
class ParticipantRecord:
    """Hierarchical view of one participant: ``participant -> visits -> measurements``."""

    pid: str
    protocol: str
    is_dev: bool
    visits: Mapping[str, VisitRecord]

    def get_visit(self, phase: str) -> VisitRecord | None:
        return self.visits.get(phase)

    def all_measurements(self) -> tuple[MeasurementRecord, ...]:
        out: list[MeasurementRecord] = []
        for visit in self.visits.values():
            out.extend(visit.measurements)
        return tuple(out)


@dataclass(frozen=True)
class ProtocolCatalog:
    """Participant -> visit -> measurement hierarchy for one Aurora-BP protocol."""

    protocol: str
    participants: Mapping[str, ParticipantRecord]
    dev_pids: frozenset[str]
    dev_list_sha256: str
    source_tsv_sha256: str
    stage: AccessStage
    total_rows: int

    @property
    def n_participants(self) -> int:
        return len(self.participants)

    @property
    def n_dev_participants(self) -> int:
        return sum(1 for p in self.participants.values() if p.is_dev)

    @property
    def n_non_dev_participants(self) -> int:
        return sum(1 for p in self.participants.values() if not p.is_dev)

    def iter_measurements(
        self,
        *,
        include_dev: bool = True,
        include_non_dev: bool = True,
        phases: Iterable[str] | None = None,
    ) -> Iterable[MeasurementRecord]:
        phase_set = set(phases) if phases is not None else None
        for participant in self.participants.values():
            if participant.is_dev and not include_dev:
                continue
            if not participant.is_dev and not include_non_dev:
                continue
            for phase_name, visit in participant.visits.items():
                if phase_set is not None and phase_name not in phase_set:
                    continue
                yield from visit.measurements


@dataclass(frozen=True)
class WaveformData:
    """Waveform channels read directly from ZIP (``pressure`` is never loaded)."""

    pid: str
    protocol: str
    phase: str
    measurement: str
    member_name: str
    t: np.ndarray
    ekg: np.ndarray
    optical: np.ndarray
    accel_x: np.ndarray
    accel_y: np.ndarray
    accel_z: np.ndarray
    n_samples: int
    estimated_fs_hz: float | None


@dataclass(frozen=True)
class IntegritySummary:
    """Aggregate-only structural waveform integrity summary (SAP section 2)."""

    protocol: str
    total_checked: int
    passed: int
    failed: int
    failure_counts: Mapping[str, int]

    def to_dict(self) -> dict:
        return strict_json(
            {
                "protocol": self.protocol,
                "total_checked": self.total_checked,
                "passed": self.passed,
                "failed": self.failed,
                "failure_counts": dict(sorted(self.failure_counts.items())),
            }
        )


@dataclass(frozen=True)
class DryRunSummary:
    """Aggregate-only Gate C dry-run summary on synthetic labels (SAP section 2)."""

    protocol: str
    seed: int
    subjects_processed: int
    rows_processed: int
    status_counts: Mapping[str, int]
    flag_counts: Mapping[str, int]
    error_type_counts: Mapping[str, int]
    elapsed_seconds: float

    def to_dict(self) -> dict:
        return strict_json(
            {
                "protocol": self.protocol,
                "seed": self.seed,
                "subjects_processed": self.subjects_processed,
                "rows_processed": self.rows_processed,
                "status_counts": dict(sorted(self.status_counts.items())),
                "flag_counts": dict(sorted(self.flag_counts.items())),
                "error_type_counts": dict(sorted(self.error_type_counts.items())),
                "elapsed_seconds": self.elapsed_seconds,
            }
        )


@dataclass(frozen=True)
class SubjectCountEntry:
    """One non-dev subject entry of ``paper1-unmask-counts-v1`` (SAP section 2).

    Contains ONLY ``pid``, ``outer_fold`` (0..4, required), and
    ``scored_rows_by_day`` (length 1 for Aurora-BP). Zero BP values, baseline
    flags, cuff-failure counts, features, PAT, timestamps, or loss reasons.
    """

    pid: str
    outer_fold: int
    scored_rows_by_day: tuple[int, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "outer_fold": self.outer_fold,
            "pid": self.pid,
            "scored_rows_by_day": list(self.scored_rows_by_day),
        }


@dataclass(frozen=True)
class UnblindedCountOutput:
    """Phase-1 unblinding output: ONLY counts file + audit log (SAP section 2).

    Contains NO invalid-cuff count, NO out-of-range cuff count, and NO cuff
    summary.
    """

    counts_file_path: str
    counts_file_sha256: str
    audit_log_path: str
    audit_log_sha256: str
    protocols_counts: Mapping[str, tuple[SubjectCountEntry, ...]]


@dataclass(frozen=True)
class FileInventoryEntry:
    """Hash and size record for one file in the Aurora-BP dataset directory."""

    relative_path: str
    size_bytes: int
    sha256: str
    md5: str
    metadata: Mapping[str, object]

    def to_dict(self) -> dict:
        return strict_json(
            {
                "relative_path": self.relative_path,
                "size_bytes": self.size_bytes,
                "sha256": self.sha256,
                "md5": self.md5,
                "metadata": dict(self.metadata),
            }
        )


@dataclass(frozen=True)
class DatasetInventory:
    """Blinded SHA-256 inventory of an Aurora-BP dataset directory."""

    dataset_source: str
    dataset_dir: str
    files: tuple[FileInventoryEntry, ...]
    missing_expected_files: tuple[str, ...]

    def by_path(self) -> dict[str, FileInventoryEntry]:
        return {entry.relative_path: entry for entry in self.files}

    def to_dict(self) -> dict:
        return strict_json(
            {
                "dataset_source": self.dataset_source,
                "dataset_dir": self.dataset_dir,
                "files": [entry.to_dict() for entry in self.files],
                "missing_expected_files": list(self.missing_expected_files),
            }
        )


# ---------------------------------------------------------------------------
# Blinded inspection & inventory helpers
# ---------------------------------------------------------------------------


def count_participants_file(participants_path: str | os.PathLike[str]) -> int:
    """Count data rows in ``participants.tsv`` without parsing any field values."""
    target = Path(participants_path)
    if not target.is_file():
        raise InventoryError(f"participants.tsv not found: {target}")
    count = 0
    with target.open("rb") as handle:
        header = handle.readline()
        if not header or not header.strip():
            raise AuroraBPFormatError("participants.tsv:1: empty header")
        for raw_line in handle:
            if raw_line.strip():
                count += 1
    return count


def inspect_features_header_file(
    features_path: str | os.PathLike[str],
) -> tuple[str, ...]:
    """Read ONLY the header line of ``features.tsv`` (SAP paper 1 section 2).

    Refuses empty, missing, duplicate, or blank column names.
    """
    target = Path(features_path)
    if not target.is_file():
        raise InventoryError(f"features.tsv not found: {target}")
    with target.open("r", encoding="utf-8", errors="strict") as handle:
        first_line = handle.readline()
    cleaned = _strip_line_ending(first_line).lstrip("\ufeff")
    if not cleaned or not cleaned.strip():
        raise AuroraBPFormatError("features.tsv:1: empty header")
    cols = tuple(cleaned.split("\t"))
    if any(not c.strip() for c in cols):
        raise AuroraBPFormatError("features.tsv:1: blank column name in header")
    if len(set(cols)) != len(cols):
        raise AuroraBPFormatError("features.tsv:1: duplicate column names")
    return cols


def _blinded_measurement_summary(tsv_path: Path) -> dict[str, object]:
    """Extract allowlisted structural counts from ``measurements_<protocol>.tsv``."""
    pids: set[str] = set()
    phase_counts: Counter[str] = Counter()
    row_count = 0
    waveforms_generated_count = 0
    context = tsv_path.name
    with tsv_path.open("r", encoding="utf-8", errors="strict") as handle:
        header_line = handle.readline()
        if not header_line:
            raise AuroraBPFormatError(f"{context}:1: empty file")
        header_clean = _strip_line_ending(header_line).lstrip("\ufeff")
        columns = tuple(header_clean.split("\t"))
        expected_cols, idx_map = _parse_tsv_header(
            header_line,
            required_columns=MEASUREMENT_ALLOWED_COLUMNS,
            context_name=context,
        )
        summary_map = {k: idx_map[k] for k in ("pid", "phase", "waveforms_generated")}
        for line_no, raw_line in enumerate(handle, start=2):
            if not raw_line.strip():
                continue
            row = _split_checked_row(
                raw_line,
                expected_cols=expected_cols,
                index_map=summary_map,
                context_name=context,
                line_no=line_no,
            )
            pid = row["pid"].strip()
            if not pid:
                raise AuroraBPFormatError(
                    f"{context}:{line_no}: empty value in column 'pid'"
                )
            phase = row["phase"].strip()
            wf_gen = _parse_bool01(
                row["waveforms_generated"],
                context_name=context,
                line_no=line_no,
                col_name="waveforms_generated",
            )
            pids.add(pid)
            phase_counts[phase] += 1
            row_count += 1
            if wf_gen:
                waveforms_generated_count += 1
    return {
        "columns": list(columns),
        "row_count": row_count,
        "unique_pid_count": len(pids),
        "phase_counts": dict(sorted(phase_counts.items())),
        "waveforms_generated_count": waveforms_generated_count,
    }


def _zip_structure_summary(zip_path: Path) -> dict[str, object]:
    """Inspect only the ZIP central directory (no decompression)."""
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            infos = zf.infolist()
    except (OSError, zipfile.BadZipFile) as exc:
        raise AuroraBPFormatError(
            f"Could not open zip archive {zip_path.name}"
        ) from exc
    file_entries = [info for info in infos if not info.is_dir()]
    tsv_entries = [
        info for info in file_entries if info.filename.lower().endswith(".tsv")
    ]
    return {
        "member_count": len(file_entries),
        "tsv_member_count": len(tsv_entries),
    }


def inventory_aurora_bp(
    dataset_dir: str | os.PathLike[str],
    *,
    expected_sha256: Mapping[str, str] | None = None,
    require_all_zenodo_files: bool = False,
) -> DatasetInventory:
    """Compute a blinded SHA-256 + MD5 inventory of an Aurora-BP directory."""
    claim_dataset_source(DATASET_SOURCE)
    root = Path(dataset_dir)
    if not root.is_dir():
        raise InventoryError(f"Aurora-BP directory not found: {root}")

    entries: list[FileInventoryEntry] = []
    found_names: set[str] = set()
    for item in sorted(root.iterdir(), key=lambda p: p.name):
        if not item.is_file():
            continue
        rel = item.name
        found_names.add(rel)
        size_bytes, sha256_hex, md5_hex = hash_bytes_file(item)
        meta: dict[str, object] = {}
        if rel == "participants.tsv":
            meta["row_count"] = count_participants_file(item)
        elif rel == "features.tsv":
            meta["columns"] = list(inspect_features_header_file(item))
        elif rel in ("measurements_auscultatory.tsv", "measurements_oscillometric.tsv"):
            meta.update(_blinded_measurement_summary(item))
        elif rel in ("measurements_auscultatory.zip", "measurements_oscillometric.zip"):
            meta.update(_zip_structure_summary(item))
        entries.append(
            FileInventoryEntry(
                relative_path=rel,
                size_bytes=size_bytes,
                sha256=sha256_hex,
                md5=md5_hex,
                metadata=meta,
            )
        )

    missing_expected = tuple(
        name for name in EXPECTED_ZENODO_FILES if name not in found_names
    )
    if require_all_zenodo_files and missing_expected:
        raise InventoryError(
            f"Missing expected Aurora-BP Zenodo files: {list(missing_expected)}"
        )

    if expected_sha256 is not None:
        entry_map = {e.relative_path: e for e in entries}
        mismatches: list[str] = []
        for rel_name, expected_hash in sorted(expected_sha256.items()):
            if not is_hex_sha256(expected_hash):
                raise InventoryError(
                    f"expected_sha256 for {rel_name!r} is not a 64-char lowercase hex digest"
                )
            entry = entry_map.get(rel_name)
            if entry is None:
                mismatches.append(f"{rel_name}: missing")
            elif entry.sha256 != expected_hash:
                mismatches.append(
                    f"{rel_name}: expected {expected_hash}, got {entry.sha256}"
                )
        if mismatches:
            raise InventoryError(
                "Aurora-BP inventory SHA-256 mismatch: " + "; ".join(mismatches)
            )

    return DatasetInventory(
        dataset_source=DATASET_SOURCE,
        dataset_dir=str(root),
        files=tuple(entries),
        missing_expected_files=missing_expected,
    )


# ---------------------------------------------------------------------------
# Valid-cuff rule (SAP paper 1 section 3.1, 2026-12-20)
# ---------------------------------------------------------------------------


def is_valid_cuff(sbp: float | None, dbp: float | None) -> bool:
    """SAP paper 1 section 3.1 (2026-12-20): both SBP and DBP present, finite,
    and SBP > DBP. No extra restriction (including DBP > 0)."""
    if sbp is None or dbp is None:
        return False
    return math.isfinite(sbp) and math.isfinite(dbp) and sbp > dbp


def is_extreme_cuff(sbp: float, dbp: float) -> bool:
    """SAP paper 1 section 3.1 reporting flag (outside 60-260 / 30-160 mmHg)."""
    return (
        sbp < EXTREME_SBP_RANGE[0]
        or sbp > EXTREME_SBP_RANGE[1]
        or dbp < EXTREME_DBP_RANGE[0]
        or dbp > EXTREME_DBP_RANGE[1]
    )


# ---------------------------------------------------------------------------
# Shared primary-set eligibility helper (Phase 1 count & Phase 2 analysis)
# ---------------------------------------------------------------------------


def _select_primary_candidates(
    participant: ParticipantRecord,
) -> tuple[list[MeasurementRecord], list[MeasurementRecord]]:
    """Apply SAP paper 1 section 3.2 row selection & time ordering (no cuff or
    waveform values read here). Returns ``(baseline_candidates, return_candidates)``."""
    protocol = participant.protocol
    init_visit = participant.get_visit("initial")
    ret_visit = participant.get_visit("return")
    if init_visit is None or ret_visit is None:
        return [], []

    def _usable_meta(rec: MeasurementRecord) -> bool:
        return (
            rec.waveforms_generated
            and bool(rec.waveform_file_path)
            and rec.date_time is not None
        )

    # Auscultatory time-order rule (1): seated measurements must be strictly
    # after all supine ("start") measurements of the same visit.
    def _after_supine(visit: VisitRecord, rec: MeasurementRecord) -> bool:
        if protocol != "auscultatory":
            return True
        if rec.date_time is None:
            return False
        supine_times = [
            m.date_time
            for m in visit.measurements
            if "start" in m.measurement.lower() and m.date_time is not None
        ]
        return all(rec.date_time > st for st in supine_times)

    base_order = PRIMARY_BASELINE_CANDIDATES[protocol]
    baseline_candidates: list[MeasurementRecord] = []
    for meas_name in base_order:
        for rec in init_visit.by_name(meas_name):
            if _usable_meta(rec) and _after_supine(init_visit, rec):
                baseline_candidates.append(rec)

    ret_allowed = PRIMARY_RETURN_MEASUREMENTS[protocol]
    return_candidates = [
        rec
        for rec in ret_visit.measurements
        if rec.measurement in ret_allowed
        and _usable_meta(rec)
        and _after_supine(ret_visit, rec)
    ]
    return baseline_candidates, return_candidates


def locked_signal_config(
    payload: Mapping[str, object] | None,
) -> tuple[Paper1SignalConfig, int | None]:
    """Signal config and dataset PPG sign of the file named by the Gate C manifest
    (SAP sections 2 and 5).

    ``payload`` is ``paper1-signal-config-v1`` as the tuning step writes it, its hash
    already checked with the manifest. Every parameter it lists must equal the value
    the code has for that ``config_id``.
    """
    if payload is None:
        raise LockManifestError(
            "The Gate C manifest names no chosen signal config (SAP paper 1 sections "
            "2 and 5)"
        )
    if payload.get("schema_version") != SIGNAL_CONFIG_SCHEMA:
        raise LockManifestError(
            f"Signal config schema_version must be {SIGNAL_CONFIG_SCHEMA!r}"
        )
    config = next(
        (c for c in PAPER1_CONFIGS if c.config_id == payload.get("config_id")), None
    )
    if config is None:
        raise LockManifestError(
            f"Signal config_id {payload.get('config_id')!r} is not one of "
            f"{[c.config_id for c in PAPER1_CONFIGS]}"
        )
    for name, in_code in asdict(config).items():
        if isinstance(in_code, tuple):
            in_code = list(in_code)
        if name in payload and payload[name] != in_code:
            raise LockManifestError(
                f"Signal config {config.config_id} has {name} = {payload[name]!r}, the "
                f"code has {in_code!r}"
            )
    if "locked_ppg_polarity" not in payload:
        raise LockManifestError("Signal config lacks 'locked_ppg_polarity'")
    polarity = payload["locked_ppg_polarity"]
    if polarity is not None and (isinstance(polarity, bool) or polarity not in (-1, 1)):
        raise LockManifestError("'locked_ppg_polarity' must be -1, 1 or null")
    return config, polarity


# ---------------------------------------------------------------------------
# Main Aurora-BP Blinded Reader (immutable governance fields after __init__)
# ---------------------------------------------------------------------------


class AuroraBPReader:
    """Blinded reader for one Aurora-BP protocol (``auscultatory`` or ``oscillometric``).

    - Defaults to ``AccessStage.PRE_GATE_B``.
    - ``stage`` and governance attributes are immutable once constructed.
    - Dev-set list is accepted ONLY from a file whose raw-byte SHA-256 matches
      ``REGISTERED_DEV_LIST_SHA256[protocol]`` (SAP sections 2, 3.1, 5); from Gate B
      on it must be the list of the whole group.
    - The unblinded stages need ``audit_log_path``: their entry is on disk before
      any label can be read. They run the signal config of the Gate C manifest.
    - Every instance claims ``aurora_bp`` on the process-level single-source guard.
    """

    def __init__(
        self,
        dataset_dir: str | os.PathLike[str],
        protocol: str,
        *,
        dev_list_path: str | os.PathLike[str],
        expected_dev_list_sha256: str | None = None,
        stage: AccessStage = AccessStage.PRE_GATE_B,
        gate_b_manifest_path: str | os.PathLike[str] | None = None,
        expected_gate_b_manifest_sha256: str | None = None,
        gate_c_manifest_path: str | os.PathLike[str] | None = None,
        expected_gate_c_manifest_sha256: str | None = None,
        release_record_path: str | os.PathLike[str] | None = None,
        expected_release_sha256: str | None = None,
        counts_file_path: str | os.PathLike[str] | None = None,
        decision_level_path: str | os.PathLike[str] | None = None,
        expected_decision_level_sha256: str | None = None,
        audit_log_path: str | os.PathLike[str] | None = None,
        enforce_pid_prefix: bool = True,
    ) -> None:
        object.__setattr__(self, "_frozen", False)
        claim_dataset_source(DATASET_SOURCE)
        if protocol not in PROTOCOLS:
            raise ValueError(f"protocol must be one of {PROTOCOLS}, got {protocol!r}")
        if not isinstance(stage, AccessStage):
            raise ValueError(f"stage must be an AccessStage, got {stage!r}")

        root_dir = Path(dataset_dir)
        if not root_dir.is_dir():
            raise InventoryError(f"Aurora-BP directory not found: {root_dir}")
        meas_path = root_dir / f"measurements_{protocol}.tsv"
        zip_path = root_dir / f"measurements_{protocol}.zip"
        if not meas_path.is_file():
            raise InventoryError(f"Measurements file not found: {meas_path}")

        # Dev-set PIDs MUST come from a registered file (SAP sections 2, 3.1, 5).
        dev_pids, dev_list_sha = load_dev_pid_list(
            dev_list_path,
            protocol=protocol,
            expected_sha256=expected_dev_list_sha256,
            require_registered=True,
        )
        if (
            stage != AccessStage.PRE_GATE_B
            and dev_list_sha != REGISTERED_DEV_LIST_SHA256[protocol]["full"]
        ):
            raise BlindingViolationError(
                f"{stage.value} needs the list of the whole development group; with a "
                "part of it the others would count as scored people (SAP paper 1 "
                "section 2)"
            )

        # Verify stage lock manifests upfront before any data access.
        gate_b: VerifiedGateB | None = None
        gate_c: VerifiedGateC | None = None
        release_rec: VerifiedReleaseRecord | None = None
        decision_level: VerifiedDecisionLevel | None = None
        signal_config: Paper1SignalConfig | None = None
        fixed_ppg_polarity: int | None = None

        if stage == AccessStage.GATE_B_TO_GATE_C:
            if gate_b_manifest_path is None or expected_gate_b_manifest_sha256 is None:
                raise LockManifestError(
                    "GATE_B_TO_GATE_C requires gate_b_manifest_path and "
                    "expected_gate_b_manifest_sha256"
                )
            gate_b = verify_gate_b_manifest(
                gate_b_manifest_path,
                expected_manifest_sha256=expected_gate_b_manifest_sha256,
            )
        elif stage in (AccessStage.UNBLINDED_COUNT, AccessStage.UNBLINDED_ANALYSIS):
            if gate_c_manifest_path is None or expected_gate_c_manifest_sha256 is None:
                raise LockManifestError(
                    f"{stage.value} requires gate_c_manifest_path and "
                    "expected_gate_c_manifest_sha256"
                )
            if audit_log_path is None:
                raise LockManifestError(
                    f"{stage.value} requires audit_log_path (SAP paper 1 section 2)"
                )
            gate_c = verify_gate_c_manifest(
                gate_c_manifest_path,
                expected_manifest_sha256=expected_gate_c_manifest_sha256,
            )
            gate_b = gate_c.gate_b
            signal_config, fixed_ppg_polarity = locked_signal_config(
                gate_c.signal_config
            )

            # SAP section 2 (2026-12-20): paper1-release-v1 is required before
            # BOTH Phase 1 (count) and Phase 2 (analysis) on Aurora-BP.
            if release_record_path is None or expected_release_sha256 is None:
                raise LockManifestError(
                    f"{stage.value} requires release_record_path and "
                    "expected_release_sha256 (paper1-release-v1, SAP section 2)"
                )
            release_rec = verify_release_record(
                release_record_path,
                expected_release_sha256=expected_release_sha256,
                expected_aurora_gate_c_sha256=gate_c.manifest_sha256,
            )

            if stage == AccessStage.UNBLINDED_ANALYSIS:
                if (
                    counts_file_path is None
                    or decision_level_path is None
                    or expected_decision_level_sha256 is None
                ):
                    raise LockManifestError(
                        "UNBLINDED_ANALYSIS requires counts_file_path, "
                        "decision_level_path, and expected_decision_level_sha256 "
                        "(SAP paper 1 section 2)"
                    )
                decision_level = verify_decision_level(
                    decision_level_path,
                    expected_sha256=expected_decision_level_sha256,
                    expected_dataset=DATASET_SOURCE,
                    expected_protocol="oscillometric",
                    expected_gate_c_sha256=gate_c.manifest_sha256,
                    expected_git_commit=gate_c.code_commit,
                    counts_file_path=counts_file_path,
                )

        if gate_c is not None:
            if not zip_path.is_file():
                raise InventoryError(f"Waveform zip archive not found: {zip_path}")
            append_unblind_log(
                audit_log_path,
                build_unblind_audit_record(
                    source=DATASET_SOURCE,
                    protocol=protocol,
                    unblind_phase=stage.value,
                    gate_c=gate_c,
                    input_sha256={
                        meas_path.name: sha256_bytes_file(meas_path),
                        zip_path.name: sha256_bytes_file(zip_path),
                        f"dev_list_{protocol}": dev_list_sha,
                    },
                    release_record=release_rec,
                    decision_level=decision_level,
                ),
            )

        object.__setattr__(self, "dataset_dir", root_dir)
        object.__setattr__(self, "protocol", protocol)
        object.__setattr__(self, "_stage", stage)
        object.__setattr__(self, "enforce_pid_prefix", enforce_pid_prefix)
        object.__setattr__(self, "measurements_path", meas_path)
        object.__setattr__(self, "zip_path", zip_path)
        object.__setattr__(self, "dev_pids", dev_pids)
        object.__setattr__(self, "dev_list_sha256", dev_list_sha)
        object.__setattr__(self, "gate_b", gate_b)
        object.__setattr__(self, "gate_c", gate_c)
        object.__setattr__(self, "signal_config", signal_config)
        object.__setattr__(self, "fixed_ppg_polarity", fixed_ppg_polarity)
        object.__setattr__(self, "release_record", release_rec)
        object.__setattr__(self, "decision_level", decision_level)
        object.__setattr__(self, "_frozen", True)

    @property
    def stage(self) -> AccessStage:
        return self._stage

    def __setattr__(self, name: str, value: object) -> None:
        if getattr(self, "_frozen", False):
            raise AttributeError(
                f"AuroraBPReader attribute {name!r} is immutable after initialization "
                "(SAP paper 1 section 2)"
            )
        object.__setattr__(self, name, value)

    def __delattr__(self, name: str) -> None:
        raise AttributeError(
            f"AuroraBPReader attribute {name!r} cannot be deleted "
            "(SAP paper 1 section 2)"
        )

    def inspect_features_header(self) -> tuple[str, ...]:
        """Return ONLY the column names of ``features.tsv`` (never data rows)."""
        return inspect_features_header_file(self.dataset_dir / "features.tsv")

    def count_participants(self) -> int:
        """Return ONLY the data-row count of ``participants.tsv`` (never values)."""
        return count_participants_file(self.dataset_dir / "participants.tsv")

    def _load_catalog_internal(
        self,
        *,
        include_dev_duration: bool = False,
        read_labels: bool = False,
    ) -> ProtocolCatalog:
        source_sha = sha256_bytes_file(self.measurements_path)
        context = self.measurements_path.name
        prefix = PROTOCOL_PID_PREFIX[self.protocol]

        required = list(MEASUREMENT_ALLOWED_COLUMNS)
        optional: list[str] = []
        if include_dev_duration:
            optional.extend(DEV_ONLY_MEASUREMENT_COLUMNS)
        if read_labels:
            required.extend(UNBLINDED_LABEL_COLUMNS)

        by_pid_phase: dict[str, dict[str, list[MeasurementRecord]]] = {}
        total_rows = 0

        with self.measurements_path.open(
            "r", encoding="utf-8", errors="strict"
        ) as handle:
            header_line = handle.readline()
            if not header_line:
                raise AuroraBPFormatError(f"{context}:1: empty measurements TSV")
            expected_cols, idx_map = _parse_tsv_header(
                header_line,
                required_columns=required,
                optional_allowed_columns=optional,
                context_name=context,
            )
            if include_dev_duration and "duration" not in idx_map:
                raise AuroraBPFormatError(
                    f"{context}:1: requested include_dev_duration but column 'duration' "
                    "is absent"
                )
            base_map = {k: idx_map[k] for k in MEASUREMENT_ALLOWED_COLUMNS}
            if read_labels:
                base_map["sbp"] = idx_map["sbp"]
                base_map["dbp"] = idx_map["dbp"]
            dev_map = dict(base_map)
            if include_dev_duration:
                dev_map["duration"] = idx_map["duration"]
            pid_only_map = {"pid": idx_map["pid"]}

            for line_no, raw_line in enumerate(handle, start=2):
                if not raw_line.strip():
                    continue
                # Extract pid first so non-dev rows NEVER slice 'duration'.
                pid_probe = _split_checked_row(
                    raw_line,
                    expected_cols=expected_cols,
                    index_map=pid_only_map,
                    context_name=context,
                    line_no=line_no,
                )
                pid = pid_probe["pid"].strip()
                if not pid:
                    raise AuroraBPFormatError(
                        f"{context}:{line_no}: empty value in column 'pid'"
                    )
                if self.enforce_pid_prefix and not pid.startswith(prefix):
                    raise AuroraBPFormatError(
                        f"{context}:{line_no}: pid prefix does not match protocol "
                        f"{self.protocol!r}"
                    )
                is_dev = pid in self.dev_pids
                row_map = dev_map if (include_dev_duration and is_dev) else base_map
                row = _split_checked_row(
                    raw_line,
                    expected_cols=expected_cols,
                    index_map=row_map,
                    context_name=context,
                    line_no=line_no,
                )

                phase = row["phase"].strip()
                measurement = row["measurement"].strip()
                dt_raw = row["date_time"].strip()
                dt_val = _parse_optional_datetime(
                    dt_raw, context_name=context, line_no=line_no, col_name="date_time"
                )
                oq_val = _parse_optional_float(
                    row["optical_quality"],
                    context_name=context,
                    line_no=line_no,
                    col_name="optical_quality",
                )
                wfg_val = _parse_bool01(
                    row["waveforms_generated"],
                    context_name=context,
                    line_no=line_no,
                    col_name="waveforms_generated",
                )
                wfp_val = row["waveform_file_path"].strip()

                dur_val = None
                if include_dev_duration and is_dev:
                    dur_val = _parse_optional_float(
                        row["duration"],
                        context_name=context,
                        line_no=line_no,
                        col_name="duration",
                    )

                sbp_val = None
                dbp_val = None
                if read_labels:
                    sbp_val = _parse_optional_float(
                        row["sbp"],
                        context_name=context,
                        line_no=line_no,
                        col_name="sbp",
                    )
                    dbp_val = _parse_optional_float(
                        row["dbp"],
                        context_name=context,
                        line_no=line_no,
                        col_name="dbp",
                    )

                record = MeasurementRecord(
                    pid=pid,
                    protocol=self.protocol,
                    phase=phase,
                    measurement=measurement,
                    date_time=dt_val,
                    date_time_raw=dt_raw,
                    optical_quality=oq_val,
                    waveforms_generated=wfg_val,
                    waveform_file_path=wfp_val,
                    row_index=total_rows,
                    is_dev=is_dev,
                    duration=dur_val,
                    sbp=sbp_val,
                    dbp=dbp_val,
                )
                by_pid_phase.setdefault(pid, {}).setdefault(phase, []).append(record)
                total_rows += 1

        participants: dict[str, ParticipantRecord] = {}
        for pid in sorted(by_pid_phase):
            visits = {
                phase_name: VisitRecord(
                    pid=pid,
                    phase=phase_name,
                    measurements=tuple(rows),
                )
                for phase_name, rows in by_pid_phase[pid].items()
            }
            participants[pid] = ParticipantRecord(
                pid=pid,
                protocol=self.protocol,
                is_dev=(pid in self.dev_pids),
                visits=visits,
            )

        return ProtocolCatalog(
            protocol=self.protocol,
            participants=participants,
            dev_pids=self.dev_pids,
            dev_list_sha256=self.dev_list_sha256,
            source_tsv_sha256=source_sha,
            stage=self.stage,
            total_rows=total_rows,
        )

    def load_catalog(self, *, include_dev_duration: bool = False) -> ProtocolCatalog:
        """Build the ``participant -> visit (phase) -> measurement`` catalog.

        BP columns are parsed ONLY in ``AccessStage.UNBLINDED_ANALYSIS``;
        ``duration`` is parsed ONLY for dev participants when requested.
        """
        return self._load_catalog_internal(
            include_dev_duration=include_dev_duration,
            read_labels=(self.stage == AccessStage.UNBLINDED_ANALYSIS),
        )

    def read_dev_duration(self, pid: str) -> tuple[tuple[str, str, float | None], ...]:
        """Read ``duration`` values for one dev participant; always refused for
        non-dev IDs (SAP paper 1 section 2)."""
        if pid not in self.dev_pids:
            raise BlindingViolationError(
                f"Cannot read 'duration' for non-dev participant in stage "
                f"{self.stage.value!r} (SAP paper 1 section 2)"
            )
        catalog = self.load_catalog(include_dev_duration=True)
        participant = catalog.participants.get(pid)
        if participant is None:
            raise KeyError(f"Participant not found in {self.protocol} catalog")
        return tuple(
            (m.phase, m.measurement, m.duration) for m in participant.all_measurements()
        )

    def _check_direct_waveform_access(self, pid: str) -> None:
        if self.stage == AccessStage.PRE_GATE_B:
            if pid not in self.dev_pids:
                raise BlindingViolationError(
                    "Direct waveform access for non-dev participants is blocked "
                    "before Gate B (SAP paper 1 section 2)"
                )
        elif self.stage == AccessStage.GATE_B_TO_GATE_C:
            if pid not in self.dev_pids:
                raise BlindingViolationError(
                    "Direct per-subject waveform access for non-dev participants is "
                    "blocked between Gate B and Gate C; use run_gate_c_dry_run "
                    "(SAP paper 1 section 2)"
                )
        elif self.stage == AccessStage.UNBLINDED_COUNT:
            raise BlindingViolationError(
                "Direct waveform access is blocked in UNBLINDED_COUNT phase; "
                "use run_aurora_unblinded_count (SAP paper 1 section 2)"
            )

    def _read_waveform_from_zip(
        self,
        zf: zipfile.ZipFile,
        namelist_set: frozenset[str],
        record: MeasurementRecord,
    ) -> WaveformData:
        if not record.waveforms_generated or not record.waveform_file_path:
            raise AuroraBPFormatError(
                f"Measurement row {record.row_index} has no generated waveform file"
            )
        member = _resolve_zip_member(
            namelist_set, record.waveform_file_path, self.protocol
        )
        if member is None:
            raise FileNotFoundError(
                f"Waveform archive member not found for row {record.row_index}"
            )
        if not _member_matches_pid(member, record.pid):
            raise BlindingViolationError(
                "Waveform archive member path does not match measurement participant ID"
            )

        context = member
        t_vals: list[float] = []
        ekg_vals: list[float] = []
        opt_vals: list[float] = []
        ax_vals: list[float] = []
        ay_vals: list[float] = []
        az_vals: list[float] = []

        utf8_failed = False
        zip_failed = False
        try:
            with zf.open(member, "r") as raw_stream:
                text_stream = io.TextIOWrapper(
                    raw_stream, encoding="utf-8", errors="strict", newline=""
                )
                header_line = text_stream.readline()
                if not header_line:
                    raise AuroraBPFormatError(f"{context}:1: empty waveform TSV")
                expected_cols, idx_map = _parse_tsv_header(
                    header_line,
                    required_columns=WAVEFORM_ALLOWED_COLUMNS,
                    context_name=context,
                )
                for line_no, raw_line in enumerate(text_stream, start=2):
                    if not raw_line.strip():
                        continue
                    row = _split_checked_row(
                        raw_line,
                        expected_cols=expected_cols,
                        index_map=idx_map,
                        context_name=context,
                        line_no=line_no,
                    )
                    # ``pressure`` column is never sliced or parsed.
                    t_vals.append(
                        _parse_waveform_float(
                            row["t"],
                            context_name=context,
                            line_no=line_no,
                            col_name="t",
                            require_finite=True,
                        )
                    )
                    ekg_vals.append(
                        _parse_waveform_float(
                            row["ekg"],
                            context_name=context,
                            line_no=line_no,
                            col_name="ekg",
                        )
                    )
                    opt_vals.append(
                        _parse_waveform_float(
                            row["optical"],
                            context_name=context,
                            line_no=line_no,
                            col_name="optical",
                        )
                    )
                    ax_vals.append(
                        _parse_waveform_float(
                            row["accel_x"],
                            context_name=context,
                            line_no=line_no,
                            col_name="accel_x",
                        )
                    )
                    ay_vals.append(
                        _parse_waveform_float(
                            row["accel_y"],
                            context_name=context,
                            line_no=line_no,
                            col_name="accel_y",
                        )
                    )
                    az_vals.append(
                        _parse_waveform_float(
                            row["accel_z"],
                            context_name=context,
                            line_no=line_no,
                            col_name="accel_z",
                        )
                    )
        except UnicodeDecodeError:
            utf8_failed = True
        except zipfile.BadZipFile:
            zip_failed = True
        if utf8_failed:
            raise AuroraBPFormatError(
                f"{context}: invalid UTF-8 bytes in waveform archive member"
            )
        if zip_failed:
            raise AuroraBPFormatError(f"{context}: corrupted zip stream")

        t_arr = np.asarray(t_vals, dtype=np.float64)
        n_samples = int(t_arr.size)
        est_fs: float | None = None
        if n_samples >= 2:
            diffs = np.diff(t_arr)
            if np.all(np.isfinite(diffs)) and np.all(diffs > 0):
                med_dt = float(np.median(diffs))
                if med_dt > 0:
                    est_fs = 1.0 / med_dt

        return WaveformData(
            pid=record.pid,
            protocol=self.protocol,
            phase=record.phase,
            measurement=record.measurement,
            member_name=member,
            t=t_arr,
            ekg=np.asarray(ekg_vals, dtype=np.float64),
            optical=np.asarray(opt_vals, dtype=np.float64),
            accel_x=np.asarray(ax_vals, dtype=np.float64),
            accel_y=np.asarray(ay_vals, dtype=np.float64),
            accel_z=np.asarray(az_vals, dtype=np.float64),
            n_samples=n_samples,
            estimated_fs_hz=est_fs,
        )

    def read_waveform(self, record: MeasurementRecord) -> WaveformData:
        """Read one waveform directly from ``measurements_<protocol>.zip``."""
        if record.protocol != self.protocol:
            raise ValueError(
                f"MeasurementRecord protocol {record.protocol!r} does not match "
                f"reader protocol {self.protocol!r}"
            )
        self._check_direct_waveform_access(record.pid)
        if not self.zip_path.is_file():
            raise InventoryError(f"Waveform zip archive not found: {self.zip_path}")
        with zipfile.ZipFile(self.zip_path, "r") as zf:
            namelist_set = frozenset(zf.namelist())
            return self._read_waveform_from_zip(zf, namelist_set, record)

    def check_waveform_integrity(
        self,
        records: Iterable[MeasurementRecord] | None = None,
        *,
        expected_fs_hz: float = 500.0,
        fs_rtol: float = 0.1,
        step_bounds_s: tuple[float, float] | None = None,
    ) -> IntegritySummary:
        """Automated structural waveform integrity check returning aggregate counts ONLY.

        Allowed for non-dev participants before Gate B (SAP paper 1 section 2):
        verifies openability, required header column names, exact column count per
        row, sample count > 0, and timebase ``t`` / sampling rate — WITHOUT ever
        converting ``ekg``, ``optical``, ``accel_*``, or ``pressure`` values to
        numbers (WEEK_14 review requirement).
        """
        if not self.zip_path.is_file():
            raise InventoryError(f"Waveform zip archive not found: {self.zip_path}")
        if records is None:
            catalog = self.load_catalog()
            target_records = [
                m for m in catalog.iter_measurements() if m.waveforms_generated
            ]
        else:
            target_records = [m for m in records if m.waveforms_generated]

        passed = 0
        failed = 0
        failure_counts: Counter[str] = Counter()

        with zipfile.ZipFile(self.zip_path, "r") as zf:
            namelist_set = frozenset(zf.namelist())
            for record in target_records:
                reason = self._check_single_waveform_integrity(
                    zf,
                    namelist_set,
                    record,
                    expected_fs_hz=expected_fs_hz,
                    fs_rtol=fs_rtol,
                    step_bounds_s=step_bounds_s,
                )
                if reason is None:
                    passed += 1
                else:
                    failed += 1
                    failure_counts[reason] += 1

        return IntegritySummary(
            protocol=self.protocol,
            total_checked=len(target_records),
            passed=passed,
            failed=failed,
            failure_counts=dict(sorted(failure_counts.items())),
        )

    def _check_single_waveform_integrity(
        self,
        zf: zipfile.ZipFile,
        namelist_set: frozenset[str],
        record: MeasurementRecord,
        *,
        expected_fs_hz: float,
        fs_rtol: float,
        step_bounds_s: tuple[float, float] | None = None,
    ) -> str | None:
        if not record.waveform_file_path:
            return "missing_path"
        try:
            member = _resolve_zip_member(
                namelist_set, record.waveform_file_path, self.protocol
            )
        except AuroraBPFormatError:
            return "invalid_path"
        if member is None:
            return "missing_member"
        if not _member_matches_pid(member, record.pid):
            return "pid_path_mismatch"

        try:
            with zf.open(member, "r") as raw_stream:
                text_stream = io.TextIOWrapper(
                    raw_stream, encoding="utf-8", errors="strict", newline=""
                )
                header_line = text_stream.readline()
                if not header_line:
                    return "empty_file"
                expected_cols, idx_map = _parse_tsv_header(
                    header_line,
                    required_columns=WAVEFORM_ALLOWED_COLUMNS,
                    context_name="waveform",
                )
                # Structural check only: extract ONLY column ``t``, NEVER parse
                # ekg/optical/accel/pressure values into numbers!
                t_only_map = {"t": idx_map["t"]}
                n_samples = 0
                prev_t: float | None = None
                dts: list[float] = []
                for line_no, raw_line in enumerate(text_stream, start=2):
                    if not raw_line.strip():
                        continue
                    row = _split_checked_row(
                        raw_line,
                        expected_cols=expected_cols,
                        index_map=t_only_map,
                        context_name="waveform",
                        line_no=line_no,
                    )
                    t_val = _parse_waveform_float(
                        row["t"],
                        context_name="waveform",
                        line_no=line_no,
                        col_name="t",
                        require_finite=True,
                    )
                    if prev_t is not None:
                        dt = t_val - prev_t
                        if not (math.isfinite(dt) and dt > 0):
                            return "non_monotonic_timebase"
                        if step_bounds_s is not None and not (
                            step_bounds_s[0] - 1e-9 <= dt <= step_bounds_s[1] + 1e-9
                        ):
                            return "step_out_of_bounds"
                        dts.append(dt)
                    prev_t = t_val
                    n_samples += 1
        except AuroraBPFormatError:
            return "malformed_row"
        except UnicodeDecodeError:
            return "invalid_utf8"
        except (OSError, zipfile.BadZipFile, RuntimeError):
            return "zip_error"

        if n_samples == 0:
            return "empty_waveform"
        if n_samples < 2:
            return "insufficient_samples"
        med_dt = float(np.median(np.asarray(dts, dtype=np.float64)))
        if med_dt <= 0:
            return "invalid_sampling_rate"
        fs = 1.0 / med_dt
        if abs(fs - expected_fs_hz) > fs_rtol * expected_fs_hz:
            return "unexpected_sampling_rate"
        return None

    def run_gate_c_dry_run(
        self,
        processor: Callable[
            [MeasurementRecord, WaveformData, tuple[float, float]],
            Mapping[str, object],
        ],
        *,
        seed: int,
        records: Iterable[MeasurementRecord] | None = None,
    ) -> DryRunSummary:
        """Automated Gate C dry-run over non-dev participants using synthetic BP
        labels generated from ``seed`` (SAP paper 1 section 2).

        - Requires ``AccessStage.GATE_B_TO_GATE_C``.
        - ``processor`` must return ``status`` in ``ALLOWED_DRY_RUN_STATUSES``
          and optional ``flags`` each in ``ALLOWED_DRY_RUN_FLAGS`` (fixed
          vocabularies prevent smuggling values via free-form strings).
        """
        if self.stage != AccessStage.GATE_B_TO_GATE_C:
            raise BlindingViolationError(
                "run_gate_c_dry_run requires AccessStage.GATE_B_TO_GATE_C with a "
                "verified Gate B manifest (SAP paper 1 section 2)"
            )
        if not self.zip_path.is_file():
            raise InventoryError(f"Waveform zip archive not found: {self.zip_path}")

        if records is None:
            catalog = self.load_catalog()
            target_records = [
                m
                for m in catalog.iter_measurements(
                    include_dev=False, include_non_dev=True
                )
                if m.waveforms_generated
            ]
        else:
            target_records = [
                m for m in records if (not m.is_dev) and m.waveforms_generated
            ]

        rng = np.random.Generator(np.random.PCG64(int(seed)))
        status_counts: Counter[str] = Counter()
        flag_counts: Counter[str] = Counter()
        error_type_counts: Counter[str] = Counter()
        subjects_seen: set[str] = set()
        t0 = time.monotonic()

        with zipfile.ZipFile(self.zip_path, "r") as zf:
            namelist_set = frozenset(zf.namelist())
            for record in target_records:
                subjects_seen.add(record.pid)
                synth_sbp = float(np.clip(rng.normal(120.0, 12.0), 90.0, 180.0))
                synth_pp = float(np.clip(rng.normal(45.0, 8.0), 15.0, 80.0))
                synth_dbp = synth_sbp - synth_pp
                try:
                    wf = self._read_waveform_from_zip(zf, namelist_set, record)
                    outcome = processor(record, wf, (synth_sbp, synth_dbp))
                except Exception as exc:
                    error_type_counts[type(exc).__name__] += 1
                    status_counts["error"] += 1
                    continue

                if not isinstance(outcome, Mapping):
                    raise BlindingViolationError(
                        "Gate C dry-run processor must return a mapping of status/flags only"
                    )
                extra_keys = set(outcome.keys()) - _ALLOWED_DRY_RUN_KEYS
                if extra_keys:
                    raise BlindingViolationError(
                        f"Gate C dry-run processor returned disallowed keys: "
                        f"{sorted(extra_keys)}; per-subject values are forbidden before Gate C"
                    )
                status = outcome.get("status")
                if (
                    not isinstance(status, str)
                    or status not in ALLOWED_DRY_RUN_STATUSES
                ):
                    raise BlindingViolationError(
                        "Gate C dry-run processor returned a status outside the fixed "
                        "ALLOWED_DRY_RUN_STATUSES vocabulary"
                    )
                status_counts[status] += 1
                flags = outcome.get("flags", ())
                if flags is not None:
                    if isinstance(flags, (str, bytes)):
                        raise BlindingViolationError(
                            "'flags' must be an iterable of fixed flag tokens"
                        )
                    for flag in flags:
                        if (
                            not isinstance(flag, str)
                            or flag not in ALLOWED_DRY_RUN_FLAGS
                        ):
                            raise BlindingViolationError(
                                "Gate C dry-run processor returned a flag outside the "
                                "fixed ALLOWED_DRY_RUN_FLAGS vocabulary"
                            )
                        flag_counts[flag] += 1

        elapsed = time.monotonic() - t0
        return DryRunSummary(
            protocol=self.protocol,
            seed=int(seed),
            subjects_processed=len(subjects_seen),
            rows_processed=len(target_records),
            status_counts=dict(sorted(status_counts.items())),
            flag_counts=dict(sorted(flag_counts.items())),
            error_type_counts=dict(sorted(error_type_counts.items())),
            elapsed_seconds=elapsed,
        )

    def _compute_protocol_unmask_counts(self) -> tuple[SubjectCountEntry, ...]:
        """Run the full locked Phase-1 pipeline for this protocol and return ONLY
        ``SubjectCountEntry`` records (no cuff counts, no labels, no loss table).
        The signal config and PPG sign are those of the Gate C manifest.

        Shared logic for both Phase 1 (count) and Phase 2 verification.
        """
        if self.stage not in (
            AccessStage.UNBLINDED_COUNT,
            AccessStage.UNBLINDED_ANALYSIS,
        ):
            raise BlindingViolationError(
                "Unblinded count requires AccessStage.UNBLINDED_COUNT or "
                "UNBLINDED_ANALYSIS with verified Gate C and release record"
            )
        if not self.zip_path.is_file():
            raise InventoryError(f"Waveform zip archive not found: {self.zip_path}")

        catalog = self._load_catalog_internal(
            include_dev_duration=False, read_labels=True
        )
        non_dev_pids = sorted(
            pid for pid, p in catalog.participants.items() if not p.is_dev
        )
        folds = compute_outer_folds(non_dev_pids, seed_outer=SEED_OUTER)

        entries: list[SubjectCountEntry] = []
        with zipfile.ZipFile(self.zip_path, "r") as zf:
            namelist_set = frozenset(zf.namelist())
            for pid in non_dev_pids:
                participant = catalog.participants[pid]
                base_cands, ret_cands = _select_primary_candidates(participant)

                # Step 1: find the first eligible baseline candidate (cuff + signal).
                chosen_baseline_rec: MeasurementRecord | None = None
                chosen_baseline_feat = None
                for cand in base_cands:
                    if not is_valid_cuff(cand.sbp, cand.dbp):
                        continue
                    try:
                        wf = self._read_waveform_from_zip(zf, namelist_set, cand)
                    except (
                        AuroraBPFormatError,
                        FileNotFoundError,
                        BlindingViolationError,
                    ):
                        continue
                    feat = extract_aurora_window_features(
                        wf.t,
                        wf.ekg,
                        wf.optical,
                        wf.accel_x,
                        wf.accel_y,
                        wf.accel_z,
                        config=self.signal_config,
                        fixed_ppg_polarity=self.fixed_ppg_polarity,
                    )
                    if (
                        feat.window_status == "ok"
                        and feat.ppg is not None
                        and feat.ppg.has_core_four
                        and feat.pat is not None
                        and feat.pat.pat_median_ms is not None
                    ):
                        chosen_baseline_rec = cand
                        chosen_baseline_feat = feat
                        break

                if chosen_baseline_rec is None or chosen_baseline_feat is None:
                    entries.append(
                        SubjectCountEntry(
                            pid=pid,
                            outer_fold=int(folds[pid]),
                            scored_rows_by_day=(0,),
                        )
                    )
                    continue

                # Step 2: count return rows strictly after baseline with valid cuff
                # AND usable delta features (including matching ECG polarity).
                n_scored = 0
                assert chosen_baseline_rec.date_time is not None
                for cand in ret_cands:
                    if (
                        cand.date_time is None
                        or cand.date_time <= chosen_baseline_rec.date_time
                    ):
                        continue
                    if not is_valid_cuff(cand.sbp, cand.dbp):
                        continue
                    try:
                        wf = self._read_waveform_from_zip(zf, namelist_set, cand)
                    except (
                        AuroraBPFormatError,
                        FileNotFoundError,
                        BlindingViolationError,
                    ):
                        continue
                    feat = extract_aurora_window_features(
                        wf.t,
                        wf.ekg,
                        wf.optical,
                        wf.accel_x,
                        wf.accel_y,
                        wf.accel_z,
                        config=self.signal_config,
                        fixed_ppg_polarity=self.fixed_ppg_polarity,
                    )
                    if feat.window_status != "ok":
                        continue
                    delta = compute_delta_features(chosen_baseline_feat, feat)
                    if delta.has_primary_features:
                        n_scored += 1

                entries.append(
                    SubjectCountEntry(
                        pid=pid,
                        outer_fold=int(folds[pid]),
                        scored_rows_by_day=(n_scored,),
                    )
                )

        return tuple(entries)


def run_aurora_unblinded_count(
    dataset_dir: str | os.PathLike[str],
    *,
    dev_list_auscultatory: str | os.PathLike[str],
    dev_list_oscillometric: str | os.PathLike[str],
    gate_c_manifest_path: str | os.PathLike[str],
    expected_gate_c_manifest_sha256: str,
    release_record_path: str | os.PathLike[str],
    expected_release_sha256: str,
    counts_output_path: str | os.PathLike[str],
    audit_log_output_path: str | os.PathLike[str],
) -> UnblindedCountOutput:
    """Phase-1 unblinding for Aurora-BP across BOTH protocols (SAP section 2, 2026-12-20).

    - Runs the full locked pipeline for both ``auscultatory`` and ``oscillometric``
      with the signal config and PPG sign of the Gate C manifest.
    - Uses ``paper1_models.outer_folds`` (mandatory ``outer_fold``).
    - Writes ONE combined ``paper1-unmask-counts-v1`` JSON file (UTF-8, LF,
      sorted keys, outside Git/OSF) and appends to the unblinding log.
    - Outputs NO invalid-cuff count, NO out-of-range cuff count, and NO cuff summary.

    Both readers are built, and both log entries written, before the first label is
    read; an existing counts file stops the run before that too.
    """
    if Path(counts_output_path).exists():
        raise FileExistsError(
            f"Refusing to overwrite existing file: {counts_output_path}"
        )
    dev_lists = {
        "auscultatory": dev_list_auscultatory,
        "oscillometric": dev_list_oscillometric,
    }
    readers = {
        proto: AuroraBPReader(
            dataset_dir,
            proto,
            dev_list_path=dev_lists[proto],
            stage=AccessStage.UNBLINDED_COUNT,
            gate_c_manifest_path=gate_c_manifest_path,
            expected_gate_c_manifest_sha256=expected_gate_c_manifest_sha256,
            release_record_path=release_record_path,
            expected_release_sha256=expected_release_sha256,
            audit_log_path=audit_log_output_path,
        )
        for proto in PROTOCOLS
    }
    protocols_counts = {
        proto: reader._compute_protocol_unmask_counts()
        for proto, reader in readers.items()
    }
    gate_c = readers["oscillometric"].gate_c
    counts_payload: dict[str, object] = {
        "dataset": DATASET_SOURCE,
        "gate_c_manifest_sha256": gate_c.manifest_sha256,
        "git_commit": gate_c.code_commit,
        "protocols": {
            proto: [entry.to_dict() for entry in entries]
            for proto, entries in protocols_counts.items()
        },
        "schema_version": UNMASK_COUNTS_SCHEMA,
    }
    counts_sha = write_canonical_json(counts_output_path, counts_payload)
    audit_sha = append_unblind_log(
        audit_log_output_path,
        {
            "schema_version": UNBLIND_LOG_SCHEMA,
            "event": "counts_written",
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "source": DATASET_SOURCE,
            "gate_c_manifest_sha256": gate_c.manifest_sha256,
            "counts_file_sha256": counts_sha,
        },
    )

    return UnblindedCountOutput(
        counts_file_path=str(counts_output_path),
        counts_file_sha256=counts_sha,
        audit_log_path=str(audit_log_output_path),
        audit_log_sha256=audit_sha,
        protocols_counts=protocols_counts,
    )
