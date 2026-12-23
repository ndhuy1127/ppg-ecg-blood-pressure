"""Blinded reader, hierarchical catalog, and SHA-256 inventory for Aurora-BP.

Implements the data-access, blinding, and unblinding rules of
``docs/protocol/sap_paper1_v0.md`` (sections 2, 3.1, 3.2, 5, 12; updated 2026-12-23):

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
- **Gate B -> C dry-run:** the locked pipeline itself (not a caller's function)
  over the seated rows of non-dev people, with seed-generated synthetic BP labels
  and the signal configuration whose SHA-256 is already posted; outputs ONLY
  counts, including the number of people of the scored set (n_C).
- **Unblinding (``UNBLINDED_COUNT`` -> ``UNBLINDED_ANALYSIS``):** both require
  verified Gate C manifest AND verified ``paper1-release-v1`` (state of CAS-BP),
  and append to the unblinding log before the first label is read. The signal
  configuration, the PPG sign and the outer-fold seed come from the locked files,
  never from an argument. Phase 1 runs the full locked pipeline for both protocols
  using ``paper1_models.outer_folds`` and outputs ONLY the combined
  ``paper1-unmask-counts-v1`` file plus the log (zero cuff-failure or out-of-range
  summaries).
- **Labels of the development group are never read, in any stage.**
- **One selection of baseline and scored rows** (``primary_candidates``,
  ``select_scored_rows``) for the dry run, the count phase and the analysis phase;
  the endpoints of section 4.3 go through the same ``select_rows``.
- **Analysis phase:** ``load_analysis_input`` gives the labels, signal features and
  self-reported description (``participants.tsv``) of the people outside the
  development group, but only when the usable rows counted from them once more are
  those of the counts file; else it raises ``CountsMismatchError``.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from functools import partial
import hashlib
import io
import math
from operator import attrgetter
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
    EffectiveRules,
    LockManifestError,
    OsfCheck,
    Paper1GuardError,
    VerifiedDecisionLevel,
    VerifiedGateB,
    VerifiedGateC,
    VerifiedReleaseRecord,
    append_unblind_log,
    build_unblind_audit_record,
    check_unmask_counts,
    claim_dataset_source,
    hash_bytes_file,
    is_count,
    is_hex_sha256,
    load_signal_config,
    resolve_effective_rules,
    sha256_bytes_file,
    verify_decision_level,
    verify_gate_b_manifest,
    verify_gate_c_manifest,
    verify_osf_check,
    verify_release_record,
    write_canonical_json,
)
from software.evaluation.paper1_models import outer_folds as compute_outer_folds
from software.feature_extraction.paper1_aurora import (
    WINDOW_STATUSES,
    DeltaFeatureResult,
    LockedSignalConfig,
    WindowFeatureResult,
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
# holdout halves (14 and 17 people each, SAP section 5, 2026-12-17). A run that scores
# people takes "full" only: with half a list the other half would count as scored
# people (SAP section 2, 2026-12-23).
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

# Every seated measurement an endpoint of SAP paper 1 may use (section 3.2, rows
# considered); the dry run goes through all of them, not only the primary set.
SEATED_MEASUREMENTS: dict[str, dict[str, tuple[str, ...]]] = {
    "oscillometric": {
        "initial": ("Sitting arm lap", "Sitting arm up", "Sitting arm down"),
        "return": ("Sitting arm lap", "Sitting arm up", "Sitting arm down"),
    },
    "auscultatory": {
        "initial": PRIMARY_BASELINE_CANDIDATES["auscultatory"],
        "return": tuple(sorted(PRIMARY_RETURN_MEASUREMENTS["auscultatory"])),
    },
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
# ``participants.tsv``, read in the analysis phase only (SAP sections 2 and 11); the
# names and values are those of the public documentation of the dataset.
PARTICIPANT_COLUMNS = (
    "pid",
    "age",
    "height",
    "weight",
    "gender",
    "self_report_htn",
    "cvd_meds",
)
GENDERS = ("F", "M")
HYPERTENSION_STATUSES = ("norm", "managed", "unmanaged")

# Waveform allowlist NEVER includes ``pressure`` (tonometry wrist pressure tracks BP).
WAVEFORM_ALLOWED_COLUMNS = ("t", "ekg", "optical", "accel_x", "accel_y", "accel_z")

# Reasons a seated row is out from the file structure alone (SAP section 3.2).
ROW_EXCLUSIONS = ("no_waveform", "no_date_time", "not_after_supine")
# The only words a dry run can report: no signal value can leave through a string.
DRY_RUN_STATUSES = (*ROW_EXCLUSIONS, *WINDOW_STATUSES, "error")
DRY_RUN_FLAGS = (
    "accel_missing",
    "ppg_ok",
    "pat_ok",
    "pat_jump",
    "below_n_min",
    "between_n_min_and_2k",
    "bad_ecg_signal",
    "too_few_ecg_candidates",
    "ambiguous_ecg_polarity",
)

# SAP paper 1 section 3.1: reporting-only extreme-BP bounds (never used to drop rows
# from the primary valid-cuff rule).
EXTREME_SBP_RANGE = (60.0, 260.0)
EXTREME_DBP_RANGE = (30.0, 160.0)

_TRUE_TOKENS = frozenset(("1", "true"))
_FALSE_TOKENS = frozenset(("0", "false", ""))
_EMPTY_FLOAT_TOKENS = frozenset(("", "na", "nan", "null", "none"))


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
    raw = target.read_bytes()  # once: the people read are the people hashed
    actual_sha = hashlib.sha256(raw).hexdigest()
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
    pids: list[str] = []
    seen: set[str] = set()
    lines = _decode_utf8(raw, "dev_list").splitlines()
    for line_no, raw_line in enumerate(lines, start=1):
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
    """Aggregate-only Gate C dry-run summary on synthetic labels (SAP section 2).

    ``subjects_scored`` is n_C of the type I error check: people of the primary
    scored set before the valid-cuff rule (SAP section 7). ``analysis_error_type`` is
    None when the whole analysis ran on the synthetic labels. The file made from it is
    posted, so anything but totals that agree, under fixed words, is refused here,
    when it is made and when it is read back. An error is known by its type name, in
    which a digit, as in the id of a person, has no place.
    """

    protocol: str
    seed: int
    signal_config_sha256: str
    signal_config_id: str
    subjects_total: int
    subjects_with_seated_row: int
    subjects_with_baseline: int
    subjects_scored: int
    rows_scored: int
    rows_processed: int
    status_counts: Mapping[str, int]
    flag_counts: Mapping[str, int]
    error_type_counts: Mapping[str, int]
    analysis_error_type: str | None
    elapsed_seconds: float

    def __post_init__(self) -> None:
        tables = (self.status_counts, self.flag_counts, self.error_type_counts)
        error_types = [
            *self.error_type_counts,
            *([] if self.analysis_error_type is None else [self.analysis_error_type]),
        ]
        people = [
            self.subjects_total,
            self.subjects_with_seated_row,
            self.subjects_with_baseline,
            self.subjects_scored,
        ]
        if not (
            all(isinstance(table, Mapping) for table in tables)
            and all(is_count(n) for table in tables for n in table.values())
            and all(map(is_count, (*people, self.rows_scored, self.rows_processed)))
            and people == sorted(people, reverse=True)
            and set(self.status_counts) <= set(DRY_RUN_STATUSES)
            and set(self.flag_counts) <= set(DRY_RUN_FLAGS)
            and all(str(name).replace("_", "").isalpha() for name in error_types)
            and sum(self.status_counts.values()) == self.rows_processed
            and sum(self.error_type_counts.values())
            == self.status_counts.get("error", 0)
        ):
            raise BlindingViolationError(
                "A dry run gives totals under its fixed words, and nothing else (SAP "
                "paper 1 section 2)"
            )

    def to_dict(self) -> dict:
        return strict_json(
            {
                "protocol": self.protocol,
                "seed": self.seed,
                "signal_config_sha256": self.signal_config_sha256,
                "signal_config_id": self.signal_config_id,
                "subjects_total": self.subjects_total,
                "subjects_with_seated_row": self.subjects_with_seated_row,
                "subjects_with_baseline": self.subjects_with_baseline,
                "subjects_scored": self.subjects_scored,
                "rows_scored": self.rows_scored,
                "rows_processed": self.rows_processed,
                "status_counts": dict(sorted(self.status_counts.items())),
                "flag_counts": dict(sorted(self.flag_counts.items())),
                "error_type_counts": dict(sorted(self.error_type_counts.items())),
                "analysis_error_type": self.analysis_error_type,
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


def check_participants_header(participants_path: str | os.PathLike[str]) -> None:
    """Refuse a ``participants.tsv`` without the columns of the people table. Only the
    column names are looked at, so this can run before the labels are opened."""
    target = Path(participants_path)
    if not target.is_file():
        raise InventoryError(f"participants.tsv not found: {target}")
    with target.open("rb") as handle:
        header = _decode_utf8(handle.readline(), target.name)
    _parse_tsv_header(
        header, required_columns=PARTICIPANT_COLUMNS, context_name=target.name
    )


def _decode_utf8(raw: bytes, context_name: str) -> str:
    """Text of ``raw``. A ``UnicodeDecodeError`` keeps the bytes it failed on, which
    may be blood pressure, so it never leaves here, not even as a context (SAP
    section 2)."""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass
    raise AuroraBPFormatError(f"{context_name}: invalid UTF-8 bytes")


def _reads_as_number(text: str) -> bool:
    try:
        float(text)
    except ValueError:
        return False
    return True


def inspect_features_header_file(
    features_path: str | os.PathLike[str],
) -> tuple[str, ...]:
    """Read ONLY the header line of ``features.tsv`` (SAP paper 1 section 2).

    Refuses empty, missing, duplicate, or blank column names, and a first line with a
    number in it: that is a row of values, not a header.
    """
    target = Path(features_path)
    if not target.is_file():
        raise InventoryError(f"features.tsv not found: {target}")
    with target.open("rb") as handle:
        first_line = _decode_utf8(handle.readline(), "features.tsv:1")
    cleaned = _strip_line_ending(first_line).lstrip("\ufeff")
    if not cleaned or not cleaned.strip():
        raise AuroraBPFormatError("features.tsv:1: empty header")
    cols = tuple(cleaned.split("\t"))
    if any(not c.strip() for c in cols):
        raise AuroraBPFormatError("features.tsv:1: blank column name in header")
    if len(set(cols)) != len(cols):
        raise AuroraBPFormatError("features.tsv:1: duplicate column names")
    if any(_reads_as_number(c) for c in cols):
        raise AuroraBPFormatError("features.tsv:1: a row of values, not a header")
    return cols


def _blinded_measurement_summary(tsv_path: Path) -> dict[str, object]:
    """Extract allowlisted structural counts from ``measurements_<protocol>.tsv``."""
    pids: set[str] = set()
    phase_counts: Counter[str] = Counter()
    row_count = 0
    waveforms_generated_count = 0
    context = tsv_path.name
    text = _decode_utf8(tsv_path.read_bytes(), context)
    with io.StringIO(text, newline=None) as handle:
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
# Selection of baseline and scored rows (dry run, count phase, analysis phase)
# ---------------------------------------------------------------------------


def after_every_supine(visit: VisitRecord, record: MeasurementRecord) -> bool:
    """Whether a row comes strictly after every supine ("start") measurement of its
    auscultatory visit; if not, its posture is unknown (SAP section 3.2, time order
    1)."""
    return not any(
        m.date_time >= record.date_time
        for m in visit.measurements
        if "start" in m.measurement.lower() and m.date_time is not None
    )


def row_exclusion(visit: VisitRecord, record: MeasurementRecord) -> str | None:
    """Why a seated row cannot be used, from the file structure alone, else None
    (one of ``ROW_EXCLUSIONS``; no cuff or waveform value is read here)."""
    if not record.waveforms_generated or not record.waveform_file_path:
        return "no_waveform"
    if record.date_time is None:
        return "no_date_time"
    if record.protocol == "auscultatory" and not after_every_supine(visit, record):
        return "not_after_supine"
    return None


def usable_records(
    participant: ParticipantRecord, phase: str, names: Iterable[str]
) -> tuple[MeasurementRecord, ...]:
    """The rows of one visit with the given names, in the order of the names, that
    the file structure leaves in."""
    visit = participant.get_visit(phase)
    if visit is None:
        return ()
    return tuple(
        record
        for name in names
        for record in visit.by_name(name)
        if row_exclusion(visit, record) is None
    )


def primary_candidates(
    participant: ParticipantRecord,
) -> tuple[tuple[MeasurementRecord, ...], tuple[MeasurementRecord, ...]]:
    """``(baseline candidates, return rows)`` of the primary set of one person, in
    the locked order, from the file structure alone (SAP section 3.2).

    A person seen at one visit only has the other list empty; the marking sample
    keeps such people (SAP section 5), the scored set drops them by itself.
    """
    protocol = participant.protocol
    baselines = usable_records(
        participant, "initial", PRIMARY_BASELINE_CANDIDATES[protocol]
    )
    returns = usable_records(
        participant, "return", PRIMARY_RETURN_MEASUREMENTS[protocol]
    )
    return baselines, tuple(sorted(returns, key=attrgetter("row_index")))


@dataclass(frozen=True)
class ScoredRow:
    """One scored row: the record, its features and their change from baseline."""

    record: MeasurementRecord
    features: WindowFeatureResult
    delta: DeltaFeatureResult
    days: float  # from the baseline to this row, the time variable of section 3.2


@dataclass(frozen=True)
class ScoredSet:
    """Baseline and scored rows of one person; no baseline means no scored row."""

    baseline: MeasurementRecord | None
    baseline_features: WindowFeatureResult | None
    rows: tuple[ScoredRow, ...]


FeaturesOf = Callable[[MeasurementRecord], WindowFeatureResult | None]
CuffOf = Callable[[MeasurementRecord], tuple[float | None, float | None]]


def select_rows(
    candidates: Iterable[MeasurementRecord],
    later: Iterable[MeasurementRecord],
    *,
    features_of: FeaturesOf,
    cuff_of: CuffOf,
    baseline_usable: Callable[[WindowFeatureResult], bool] = attrgetter(
        "has_absolute_features"
    ),
    change_usable: Callable[[DeltaFeatureResult], bool] = attrgetter(
        "has_primary_features"
    ),
) -> ScoredSet:
    """Baseline and scored rows of one person (SAP section 3.1); ``features_of``
    returns None for an unreadable waveform.

    - Baseline: the first of ``candidates``, in the order given, with a valid cuff
      and ``baseline_usable`` features; no later row is looked at.
    - Scored row: one of ``later`` strictly after that baseline, with a valid cuff,
      whose change from the baseline is ``change_usable``.
    """
    baseline: MeasurementRecord | None = None
    baseline_features: WindowFeatureResult | None = None
    for record in candidates:
        if not is_valid_cuff(*cuff_of(record)):
            continue
        features = features_of(record)
        if features is not None and baseline_usable(features):
            baseline, baseline_features = record, features
            break
    if baseline is None or baseline_features is None:
        return ScoredSet(None, None, ())

    rows: list[ScoredRow] = []
    for record in later:
        if record.date_time <= baseline.date_time or not is_valid_cuff(
            *cuff_of(record)
        ):
            continue
        features = features_of(record)
        if features is None:
            continue
        delta = compute_delta_features(baseline_features, features)
        if change_usable(delta):
            days = (record.date_time - baseline.date_time) / timedelta(days=1)
            rows.append(ScoredRow(record, features, delta, days))
    return ScoredSet(baseline, baseline_features, tuple(rows))


def select_scored_rows(
    participant: ParticipantRecord, *, features_of: FeaturesOf, cuff_of: CuffOf
) -> ScoredSet:
    """The primary scored set of RQ-A for one person (SAP sections 3.1 and 3.2).

    The one implementation for the dry run (synthetic cuffs), the count phase and
    the analysis phase, so n_C, the counts file and the analysis cannot select
    rows differently. Usable means absolute PAT and the four PPG features at the
    baseline, delta PAT (same ECG orientation) and the four PPG changes in a scored
    row.
    """
    return select_rows(
        *primary_candidates(participant), features_of=features_of, cuff_of=cuff_of
    )


def scored_row_counts(
    people: Iterable[ParticipantRecord], *, features_of: FeaturesOf, cuff_of: CuffOf
) -> tuple[SubjectCountEntry, ...]:
    """The entries of one protocol in the counts file: everybody outside the
    development group, sorted by id. The count phase writes them and the analysis
    phase makes them again to compare (``recount_difference``)."""
    people = sorted(people, key=attrgetter("pid"))
    # The config in force has the same seed: the reader compared them.
    folds = compute_outer_folds([person.pid for person in people], SEED_OUTER)
    return tuple(
        SubjectCountEntry(
            pid=person.pid,
            outer_fold=int(folds[person.pid]),
            scored_rows_by_day=(
                len(
                    select_scored_rows(
                        person, features_of=features_of, cuff_of=cuff_of
                    ).rows
                ),
            ),
        )
        for person in people
    )


# ---------------------------------------------------------------------------
# What the analysis phase works on
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ParticipantInfo:
    """What one person said about themselves; None where the cell is empty or holds
    something the public documentation does not list."""

    age_years: float | None
    bmi: float | None  # kg/m2, from height and weight
    gender: str | None  # one of GENDERS
    hypertension: str | None  # one of HYPERTENSION_STATUSES
    cvd_meds: bool | None


@dataclass(frozen=True)
class AnalysisInput:
    """One protocol as the analysis sees it: the people outside the development
    group with their labels, and the signal features of their seated rows."""

    dataset: str
    protocol: str
    synthetic: bool  # the labels are made up; nothing of it may pass for a result
    n_development: int
    people: tuple[ParticipantRecord, ...]  # sorted by id
    features: Mapping[int, WindowFeatureResult | None]  # by row_index; None: unreadable
    participants: Mapping[str, ParticipantInfo]

    def features_of(self, record: MeasurementRecord) -> WindowFeatureResult | None:
        return self.features[record.row_index]

    @staticmethod
    def cuff_of(record: MeasurementRecord) -> tuple[float | None, float | None]:
        return record.sbp, record.dbp


class CountsMismatchError(Paper1GuardError):
    """The analysis phase finds other usable rows than the count phase did (SAP section
    2). ``totals``: {protocol: by how much}, without an id."""

    def __init__(self, message: str, totals: Mapping[str, Mapping[str, int]]) -> None:
        super().__init__(message)
        self.totals = dict(totals)


def recount_difference(
    data: AnalysisInput, counted: Iterable[Mapping[str, object]]
) -> dict[str, int] | None:
    """The entries of one protocol of the counts file, made again from the labels and
    features the models are about to use, beside those of the count phase: None when
    they are the same, else totals."""
    entries = scored_row_counts(
        data.people, features_of=data.features_of, cuff_of=data.cuff_of
    )
    now = {entry.pid: entry.to_dict() for entry in entries}
    then = {entry["pid"]: entry for entry in counted}
    if now == then:
        return None

    def rows(entries: Mapping[str, Mapping]) -> int:
        return sum(sum(entry["scored_rows_by_day"]) for entry in entries.values())

    both = now.keys() & then.keys()
    return {
        "people_in_counts_file": len(then),
        "people_now": len(now),
        "people_only_in_counts_file": len(then) - len(both),
        "people_only_now": len(now) - len(both),
        "people_with_other_rows_or_fold": sum(now[p] != then[p] for p in both),
        "rows_in_counts_file": rows(then),
        "rows_now": rows(now),
    }


def seated_records(participant: ParticipantRecord) -> tuple[MeasurementRecord, ...]:
    """Every seated row an endpoint may use that the file structure leaves in."""
    return tuple(
        record
        for phase, names in SEATED_MEASUREMENTS[participant.protocol].items()
        for record in usable_records(participant, phase, names)
    )


_TRUE_FALSE = {
    "1": True,
    "1.0": True,
    "true": True,
    "0": False,
    "0.0": False,
    "false": False,
}


def _finite_number(token: str) -> float | None:
    try:
        value = float(token)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def _participant_info(row: Mapping[str, str]) -> ParticipantInfo:
    """One row of ``participants.tsv``: height in inches, weight in pounds."""
    cell = {name: token.strip() for name, token in row.items()}
    height, weight = _finite_number(cell["height"]), _finite_number(cell["weight"])
    known = height is not None and weight is not None and height > 0 and weight > 0
    return ParticipantInfo(
        age_years=_finite_number(cell["age"]),
        bmi=weight * 0.45359237 / (height * 0.0254) ** 2 if known else None,
        gender=cell["gender"] if cell["gender"] in GENDERS else None,
        hypertension=cell["self_report_htn"]
        if cell["self_report_htn"] in HYPERTENSION_STATUSES
        else None,
        cvd_meds=_TRUE_FALSE.get(cell["cvd_meds"].lower()),
    )


def _with_synthetic_cuffs(
    participant: ParticipantRecord, rng: np.random.Generator
) -> ParticipantRecord:
    """The person with a made-up valid cuff in every row of both visits; the rows
    come from a catalog without labels (SAP section 2, dry run)."""

    def labelled(record: MeasurementRecord) -> MeasurementRecord:
        sbp = float(np.clip(rng.normal(120.0, 12.0), 90.0, 180.0))
        pulse = float(np.clip(rng.normal(45.0, 8.0), 15.0, 80.0))
        return replace(record, sbp=sbp, dbp=sbp - pulse)

    return replace(
        participant,
        visits={
            phase: replace(visit, measurements=tuple(map(labelled, visit.measurements)))
            for phase, visit in participant.visits.items()
            if phase in ("initial", "return")
        },
    )


# ---------------------------------------------------------------------------
# Main Aurora-BP Blinded Reader (immutable governance fields after __init__)
# ---------------------------------------------------------------------------


class AuroraBPReader:
    """Blinded reader for one Aurora-BP protocol (``auscultatory`` or ``oscillometric``).

    - Defaults to ``AccessStage.PRE_GATE_B``.
    - ``stage`` and governance attributes are immutable once constructed.
    - Dev-set list is accepted ONLY from a file whose raw-byte SHA-256 matches
      ``REGISTERED_DEV_LIST_SHA256[protocol]`` (SAP sections 2, 3.1, 5); from Gate B
      on only the list of the whole group.
    - Every instance claims ``aurora_bp`` on the process-level single-source guard.
    - From Gate B on, the analysis config in force must equal the values the code
      runs with (``paper1_config.check_analysis_config``).
    - The dry run needs ``signal_config_path`` and the SHA-256 posted on OSF; the
      unblinded stages take the signal configuration from the Gate C manifest.
    - The unblinded stages need ``audit_log_path``: their entry is on disk before
      the constructor returns, so before any label can be read. They also need the
      registered SHA-256 of the Gate B manifest; its path is in the Gate C manifest.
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
        decision_osf_check: OsfCheck | Mapping[str, str] | None = None,
        signal_config_path: str | os.PathLike[str] | None = None,
        expected_signal_config_sha256: str | None = None,
        audit_log_path: str | os.PathLike[str] | None = None,
        enforce_pid_prefix: bool = True,
    ) -> None:
        if getattr(self, "_frozen", False):
            raise AttributeError(
                "AuroraBPReader is set up once (SAP paper 1 section 2)"
            )
        object.__setattr__(self, "_frozen", True)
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
        rules: EffectiveRules | None = None
        release_rec: VerifiedReleaseRecord | None = None
        decision_level: VerifiedDecisionLevel | None = None
        osf_check: OsfCheck | None = None
        signal_config: LockedSignalConfig | None = None
        signal_config_sha: str | None = None
        input_sha: dict[str, str] = {}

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
            rules = resolve_effective_rules(gate_b, DATASET_SOURCE)
            if (
                signal_config_path is not None
                or expected_signal_config_sha256 is not None
            ):
                _, signal_config = load_signal_config(
                    signal_config_path,
                    expected_sha256=expected_signal_config_sha256,
                    dataset=DATASET_SOURCE,
                )
                signal_config_sha = expected_signal_config_sha256
        elif stage in (AccessStage.UNBLINDED_COUNT, AccessStage.UNBLINDED_ANALYSIS):
            if signal_config_path is not None:
                raise LockManifestError(
                    f"{stage.value} takes the signal config from the Gate C manifest"
                )
            if gate_b_manifest_path is not None:
                raise LockManifestError(
                    f"{stage.value} finds the Gate B manifest through the Gate C one"
                )
            if (
                gate_c_manifest_path is None
                or expected_gate_c_manifest_sha256 is None
                or expected_gate_b_manifest_sha256 is None
            ):
                raise LockManifestError(
                    f"{stage.value} requires gate_c_manifest_path, "
                    "expected_gate_c_manifest_sha256 and "
                    "expected_gate_b_manifest_sha256"
                )
            if audit_log_path is None:
                raise LockManifestError(
                    f"{stage.value} requires audit_log_path (SAP paper 1 section 2)"
                )
            gate_c = verify_gate_c_manifest(
                gate_c_manifest_path,
                expected_manifest_sha256=expected_gate_c_manifest_sha256,
                expected_gate_b_manifest_sha256=expected_gate_b_manifest_sha256,
                dataset=DATASET_SOURCE,
            )
            gate_b = gate_c.gate_b
            rules = gate_c.rules
            signal_config = gate_c.signal_config
            signal_config_sha = gate_c.signal_config_sha256

            # SAP section 2: paper1-release-v1 is required before BOTH Phase 1
            # (count) and Phase 2 (analysis) on Aurora-BP.
            if release_record_path is None or expected_release_sha256 is None:
                raise LockManifestError(
                    f"{stage.value} requires release_record_path and "
                    "expected_release_sha256 (paper1-release-v1, SAP section 2)"
                )
            release_rec = verify_release_record(
                release_record_path,
                expected_release_sha256=expected_release_sha256,
                dataset=DATASET_SOURCE,
                expected_gate_c_sha256=gate_c.manifest_sha256,
            )

            if stage == AccessStage.UNBLINDED_ANALYSIS:
                if (
                    counts_file_path is None
                    or decision_level_path is None
                    or expected_decision_level_sha256 is None
                    or decision_osf_check is None
                ):
                    raise LockManifestError(
                        "UNBLINDED_ANALYSIS requires counts_file_path, "
                        "decision_level_path, expected_decision_level_sha256 and "
                        "decision_osf_check (SAP paper 1 section 2)"
                    )
                decision_level = verify_decision_level(
                    decision_level_path,
                    expected_sha256=expected_decision_level_sha256,
                    gate_c=gate_c,
                    counts_file_path=counts_file_path,
                    n_development=len(dev_pids),
                )
                osf_check = verify_osf_check(
                    decision_osf_check,
                    expected_sha256=decision_level.sha256,
                    not_before=release_rec.created_date,
                )

        if rules is not None:
            # Imported here because that module checks the constants of this one.
            from software.evaluation.paper1_config import check_analysis_config

            check_analysis_config(rules.config)

        if gate_c is not None:
            if not zip_path.is_file():
                raise InventoryError(f"Waveform zip archive not found: {zip_path}")
            input_sha = {
                meas_path.name: sha256_bytes_file(meas_path),
                zip_path.name: sha256_bytes_file(zip_path),
                f"dev_list_{protocol}": dev_list_sha,
            }
            if stage == AccessStage.UNBLINDED_ANALYSIS:
                people_path = root_dir / "participants.tsv"
                check_participants_header(people_path)
                input_sha[people_path.name] = sha256_bytes_file(people_path)
            append_unblind_log(
                audit_log_path,
                build_unblind_audit_record(
                    protocol=protocol,
                    unblind_phase=stage.value,
                    gate_c=gate_c,
                    release_record=release_rec,
                    input_sha256=input_sha,
                    decision_level=decision_level,
                    decision_osf_check=osf_check,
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
        object.__setattr__(self, "rules", rules)
        object.__setattr__(self, "signal_config", signal_config)
        object.__setattr__(self, "signal_config_sha256", signal_config_sha)
        object.__setattr__(self, "release_record", release_rec)
        object.__setattr__(self, "decision_level", decision_level)
        object.__setattr__(self, "input_sha256", input_sha)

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
        if read_labels and self.stage not in (
            AccessStage.UNBLINDED_COUNT,
            AccessStage.UNBLINDED_ANALYSIS,
        ):
            raise BlindingViolationError(
                f"Labels cannot be read in stage {self.stage.value!r} (SAP paper 1 "
                "section 2)"
            )
        raw = self.measurements_path.read_bytes()
        source_sha = hashlib.sha256(raw).hexdigest()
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

        with io.StringIO(_decode_utf8(raw, context), newline=None) as handle:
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
            # Two column maps: 'duration' exists only for the development group, the
            # labels only for everyone else (cuffs of the group are never read, SAP
            # section 7), so neither is ever sliced out of the wrong row.
            dev_map = {k: idx_map[k] for k in MEASUREMENT_ALLOWED_COLUMNS}
            scored_map = dict(dev_map)
            if read_labels:
                scored_map["sbp"] = idx_map["sbp"]
                scored_map["dbp"] = idx_map["dbp"]
            if include_dev_duration:
                dev_map["duration"] = idx_map["duration"]
            pid_only_map = {"pid": idx_map["pid"]}

            for line_no, raw_line in enumerate(handle, start=2):
                if not raw_line.strip():
                    continue
                # Extract pid first: it decides which columns the row may give.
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
                row = _split_checked_row(
                    raw_line,
                    expected_cols=expected_cols,
                    index_map=dev_map if is_dev else scored_map,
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
                if read_labels and not is_dev:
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

        BP columns are parsed ONLY in ``AccessStage.UNBLINDED_ANALYSIS`` and never
        for dev participants; ``duration`` is parsed ONLY for dev participants when
        requested.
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

    def read_window_features(self, record: MeasurementRecord) -> WindowFeatureResult:
        """The locked pipeline on a waveform that ``read_waveform`` may give out."""
        self._check_direct_waveform_access(record.pid)
        with zipfile.ZipFile(self.zip_path, "r") as zf:
            return self._window_features(zf, frozenset(zf.namelist()), record)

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

    def _window_features(
        self,
        zf: zipfile.ZipFile,
        namelist_set: frozenset[str],
        record: MeasurementRecord,
    ) -> WindowFeatureResult:
        """The locked pipeline on one waveform, with the locked signal config."""
        if self.signal_config is None:
            raise LockManifestError(
                "No signal configuration is locked for this reader (SAP paper 1 "
                "section 5, step 4)"
            )
        wf = self._read_waveform_from_zip(zf, namelist_set, record)
        return extract_aurora_window_features(
            wf.t,
            wf.ekg,
            wf.optical,
            wf.accel_x,
            wf.accel_y,
            wf.accel_z,
            config=self.signal_config.config,
            fixed_ppg_polarity=self.signal_config.fixed_ppg_polarity,
        )

    def run_gate_c_dry_run(self, *, seed: int) -> DryRunSummary:
        """The locked pipeline over every seated row of the people outside the
        development group, with synthetic BP labels drawn from ``seed`` (SAP paper 1
        section 2, between Gate B and Gate C).

        What runs is fixed: the signal configuration given to the constructor, whose
        SHA-256 must already be on OSF (SAP section 5, step 4), and the selection the
        count phase uses. Only counts by a fixed vocabulary and the run time come
        out; an exception leaves its type name and nothing else. Any error makes its
        row unusable here, so one run shows them all; the count phase accepts only an
        unreadable file and stops on anything else, so fix the others before Gate C.

        The whole analysis then runs in memory on the synthetic labels, tables and
        figures included; whether it got through is all that is kept of it.
        """
        if self.stage != AccessStage.GATE_B_TO_GATE_C:
            raise BlindingViolationError(
                "run_gate_c_dry_run requires AccessStage.GATE_B_TO_GATE_C with a "
                "verified Gate B manifest (SAP paper 1 section 2)"
            )
        if self.signal_config is None or self.signal_config_sha256 is None:
            raise LockManifestError(
                "The dry run requires signal_config_path and the SHA-256 posted on OSF "
                "(SAP paper 1 section 5, step 4)"
            )
        if not self.zip_path.is_file():
            raise InventoryError(f"Waveform zip archive not found: {self.zip_path}")

        catalog = self.load_catalog()
        rng = np.random.Generator(np.random.PCG64(int(seed)))
        people = tuple(
            _with_synthetic_cuffs(person, rng)
            for person in catalog.participants.values()
            if not person.is_dev
        )
        status_counts: Counter[str] = Counter()
        flag_counts: Counter[str] = Counter()
        error_type_counts: Counter[str] = Counter()
        features: dict[int, WindowFeatureResult | None] = {}
        with_seated_row = 0
        t0 = time.monotonic()

        with zipfile.ZipFile(self.zip_path, "r") as zf:
            namelist_set = frozenset(zf.namelist())
            for person in people:
                rows_before = len(features)
                for phase, names in SEATED_MEASUREMENTS[self.protocol].items():
                    visit = person.get_visit(phase)
                    if visit is None:
                        continue
                    for record in visit.measurements:
                        if record.measurement not in names:
                            continue
                        features[record.row_index] = None
                        status = row_exclusion(visit, record)
                        if status is None:
                            try:
                                result = self._window_features(zf, namelist_set, record)
                            except Exception as exc:
                                error_type_counts[type(exc).__name__] += 1
                                status = "error"
                            else:
                                features[record.row_index] = result
                                status = result.window_status
                                flag_counts.update(_dry_run_flags(result))
                        status_counts[status] += 1
                with_seated_row += len(features) > rows_before

        data = AnalysisInput(
            dataset=DATASET_SOURCE,
            protocol=self.protocol,
            synthetic=True,
            n_development=catalog.n_dev_participants,
            people=people,
            features=features,
            participants={},
        )
        scored = [
            select_scored_rows(
                person, features_of=data.features_of, cuff_of=data.cuff_of
            )
            for person in people
        ]
        # Imported here because that module works on the input defined in this one.
        from software.evaluation.paper1_analysis_runs import rehearse_analysis

        return DryRunSummary(
            protocol=self.protocol,
            seed=int(seed),
            signal_config_sha256=self.signal_config_sha256,
            signal_config_id=self.signal_config.config_id,
            subjects_total=len(people),
            subjects_with_seated_row=with_seated_row,
            subjects_with_baseline=sum(s.baseline is not None for s in scored),
            subjects_scored=sum(bool(s.rows) for s in scored),
            rows_scored=sum(len(s.rows) for s in scored),
            rows_processed=len(features),
            status_counts=dict(sorted(status_counts.items())),
            flag_counts=dict(sorted(flag_counts.items())),
            error_type_counts=dict(sorted(error_type_counts.items())),
            analysis_error_type=rehearse_analysis(data, self.rules.config),
            elapsed_seconds=time.monotonic() - t0,
        )

    def _features_or_none(
        self,
        zf: zipfile.ZipFile,
        namelist_set: frozenset[str],
        record: MeasurementRecord,
    ) -> WindowFeatureResult | None:
        """The rule of both unblinded phases: an unreadable file makes its row
        unusable, any other error stops the run."""
        try:
            return self._window_features(zf, namelist_set, record)
        except (AuroraBPFormatError, FileNotFoundError, BlindingViolationError):
            return None

    def _compute_protocol_unmask_counts(self) -> tuple[SubjectCountEntry, ...]:
        """Run the full locked Phase-1 pipeline for this protocol and return ONLY
        ``SubjectCountEntry`` records (no cuff counts, no labels, no loss table).

        The signal configuration, the PPG sign and the fold seed are those of the
        Gate C manifest; there is nothing to pass.
        """
        if self.gate_c is None:
            raise BlindingViolationError(
                "Unblinded count requires AccessStage.UNBLINDED_COUNT or "
                "UNBLINDED_ANALYSIS with verified Gate C and release record"
            )
        catalog = self._load_catalog_internal(read_labels=True)
        with zipfile.ZipFile(self.zip_path, "r") as zf:
            namelist_set = frozenset(zf.namelist())
            return scored_row_counts(
                [p for p in catalog.participants.values() if not p.is_dev],
                features_of=lambda record: self._features_or_none(
                    zf, namelist_set, record
                ),
                cuff_of=AnalysisInput.cuff_of,
            )

    def _read_participants(self, pids: Iterable[str]) -> dict[str, ParticipantInfo]:
        """``participants.tsv`` for the people given; of the others, the development
        group and the other protocol, only the id is looked at."""
        path = self.dataset_dir / "participants.tsv"
        context, wanted = path.name, frozenset(pids)
        found: dict[str, ParticipantInfo] = {}
        with io.StringIO(_decode_utf8(path.read_bytes(), context), newline=None) as f:
            n_cols, index_map = _parse_tsv_header(
                f.readline(), required_columns=PARTICIPANT_COLUMNS, context_name=context
            )
            cells = partial(
                _split_checked_row, expected_cols=n_cols, context_name=context
            )
            pid_only = {"pid": index_map["pid"]}
            for line_no, line in enumerate(f, start=2):
                if not line.strip():
                    continue
                pid = cells(line, index_map=pid_only, line_no=line_no)["pid"].strip()
                if pid not in wanted:
                    continue
                if pid in found:
                    raise AuroraBPFormatError(
                        f"{context}:{line_no}: a second row for the same person"
                    )
                found[pid] = _participant_info(
                    cells(line, index_map=index_map, line_no=line_no)
                )
        return found

    def load_analysis_input(
        self, progress: Callable[[str], None] = lambda line: None
    ) -> AnalysisInput:
        """Labels, signal features and self-reported description of the people outside
        the development group, for the analysis phase only (SAP section 2, phase 2).

        Every seated row that the file structure leaves in is processed, under the
        rule of the count phase for an unreadable file. ``progress`` gets totals only.
        Raises ``CountsMismatchError`` when the usable rows are not those of the counts
        file, so nothing can be learnt from labels that were not counted.
        """
        if self.stage != AccessStage.UNBLINDED_ANALYSIS:
            raise BlindingViolationError(
                "load_analysis_input requires AccessStage.UNBLINDED_ANALYSIS (SAP "
                "paper 1 section 2)"
            )
        catalog = self.load_catalog()
        people = tuple(p for p in catalog.participants.values() if not p.is_dev)
        participants = self._read_participants(person.pid for person in people)
        records = [record for person in people for record in seated_records(person)]
        features: dict[int, WindowFeatureResult | None] = {}
        with zipfile.ZipFile(self.zip_path, "r") as zf:
            namelist_set = frozenset(zf.namelist())
            for n, record in enumerate(records, start=1):
                features[record.row_index] = self._features_or_none(
                    zf, namelist_set, record
                )
                if n % 500 == 0 or n == len(records):
                    progress(f"{self.protocol}: {n} of {len(records)} recordings")
        data = AnalysisInput(
            dataset=DATASET_SOURCE,
            protocol=self.protocol,
            synthetic=False,
            n_development=catalog.n_dev_participants,
            people=people,
            features=features,
            participants=participants,
        )
        counted = self.decision_level.counts["protocols"][self.protocol]
        totals = recount_difference(data, counted)
        if totals is not None:
            raise CountsMismatchError(
                f"The usable rows of {self.protocol} are not those of the counts file",
                {self.protocol: totals},
            )
        return data


def _dry_run_flags(result: WindowFeatureResult) -> list[str]:
    """Fixed words (``DRY_RUN_FLAGS``) that describe one processed window."""
    flags: list[str] = []
    if result.posture is not None and result.posture.accel_missing:
        flags.append("accel_missing")
    if result.window_status in ("ok", "bad_ppg_signal", "bad_ppg_polarity"):
        ecg = result.ecg_polarity
        if ecg is None:
            flags.append("bad_ecg_signal")
        elif ecg.status == "too_few_candidates":
            flags.append("too_few_ecg_candidates")
        elif ecg.status == "ambiguous_polarity":
            flags.append("ambiguous_ecg_polarity")
    if result.ppg is not None and result.ppg.has_core_four:
        flags.append("ppg_ok")
    if result.pat is not None:
        flags.append(
            "pat_ok" if result.pat.jump_status == "ok" else result.pat.jump_status
        )
    return flags


def run_aurora_unblinded_count(
    dataset_dir: str | os.PathLike[str],
    *,
    dev_list_auscultatory: str | os.PathLike[str],
    dev_list_oscillometric: str | os.PathLike[str],
    gate_c_manifest_path: str | os.PathLike[str],
    expected_gate_c_manifest_sha256: str,
    expected_gate_b_manifest_sha256: str,
    release_record_path: str | os.PathLike[str],
    expected_release_sha256: str,
    counts_output_path: str | os.PathLike[str],
    audit_log_output_path: str | os.PathLike[str],
) -> UnblindedCountOutput:
    """Phase-1 unblinding for Aurora-BP across BOTH protocols (SAP section 2).

    - Runs the full locked pipeline for both ``auscultatory`` and ``oscillometric``
      with the signal configuration, PPG sign and fold seed of the Gate C manifest.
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
            expected_gate_b_manifest_sha256=expected_gate_b_manifest_sha256,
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
    check_unmask_counts(counts_payload, gate_c)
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
