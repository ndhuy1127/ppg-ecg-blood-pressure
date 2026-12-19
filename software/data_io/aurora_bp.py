"""Blinded reader, hierarchical catalog, and SHA-256 inventory for Aurora-BP.

Implements the data-access and blinding rules of ``docs/protocol/sap_paper1_v0.md``
(sections 2, 3.1 and 3.2) and ``docs/literature/aurora_bp_access_and_variables.md``:

- **Default blinded mode (``PRE_GATE_B``):** only allowlisted measurement columns
  are parsed at parse time (``pid``, ``phase``, ``measurement``, ``date_time``,
  ``optical_quality``, ``waveforms_generated``, ``waveform_file_path``). BP
  columns (``sbp``, ``dbp``, observer columns), ``pressure_quality``, waveform
  ``pressure``, ``features.tsv`` rows, and ``participants.tsv`` rows are never
  parsed into memory and never appear in errors or logs.
- **Subject-ID blocking:** waveforms (``t``, ``ekg``, ``optical``, ``accel_x``,
  ``accel_y``, ``accel_z``) and ``duration`` are readable only for participants
  in the dev set before Gate B. Non-dev subjects allow only aggregate automated
  integrity checks (openability, header columns, sample count, timebase /
  sampling rate) with zero signal values in outputs, logs, or exceptions.
- **Direct ZIP streaming:** waveform TSVs are read directly from
  ``measurements_<protocol>.zip`` via ``zipfile.ZipFile`` without extracting any
  unencrypted file to disk (DUA i.D, i.E).
- **Three access stages:** ``PRE_GATE_B`` -> ``GATE_B_TO_GATE_C`` (Gate B lock
  manifest verified; non-dev dry-run on synthetic seed labels returning
  aggregate counts only) -> ``UNBLINDED_COUNT`` (Gate C lock manifest + exact
  HEAD + clean repo + env lock verified; valid-cuff counts only) ->
  ``UNBLINDED_ANALYSIS`` (also requires verified decision-level file SHA-256).
- **Single-source guard:** binds the current process to ``aurora_bp`` so a
  second dataset source (e.g. ``cas_bp``) cannot be loaded in the same run.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
import io
import math
import os
from pathlib import Path
import time
import zipfile

import numpy as np

from software._provenance import strict_json
from software.data_io.paper1_guard import (
    UNMASK_COUNTS_SCHEMA,
    AccessStage,
    BlindingViolationError,
    LockManifestError,
    VerifiedDecisionLevel,
    VerifiedGateB,
    VerifiedGateC,
    build_unblind_audit_record,
    claim_dataset_source,
    hash_bytes_file,
    is_hex_sha256,
    sha256_bytes_file,
    verify_decision_level,
    verify_gate_b_manifest,
    verify_gate_c_manifest,
    write_canonical_json,
)

DATASET_SOURCE = "aurora_bp"
PROTOCOLS = ("auscultatory", "oscillometric")
PROTOCOL_PID_PREFIX = {"auscultatory": "a", "oscillometric": "o"}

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
# Dev-set selection & loading (SAP paper 1 section 3.1)
# ---------------------------------------------------------------------------


def draw_dev_pids(
    pids: Iterable[str],
    *,
    seed: int,
    fraction: float = 0.05,
) -> tuple[str, ...]:
    """Deterministically draw ``ceil(fraction * N)`` dev participants.

    Matches SAP paper 1 section 3.1: sort unique ``pid`` strings in ascending
    Unicode order, permute with ``numpy.random.Generator(PCG64(seed))``, and
    take the first ``ceil(fraction * N)`` identifiers.
    """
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
    expected_sha256: str | None = None,
) -> tuple[frozenset[str], str]:
    """Load dev-set PIDs from a text file and verify its raw-byte SHA-256."""
    target = Path(path)
    if not target.is_file():
        raise InventoryError(f"Dev PID list file not found: {target}")
    actual_sha = sha256_bytes_file(target)
    if expected_sha256 is not None:
        if not is_hex_sha256(expected_sha256):
            raise InventoryError("expected_sha256 must be a 64-char lowercase hex digest")
        if actual_sha != expected_sha256:
            raise InventoryError(
                f"Dev PID list SHA-256 mismatch: expected {expected_sha256}, got {actual_sha}"
            )
    try:
        raw_text = target.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise AuroraBPFormatError("Could not read dev PID list as UTF-8") from exc
    pids: list[str] = []
    seen: set[str] = set()
    for line_no, raw_line in enumerate(raw_text.splitlines(), start=1):
        token = raw_line.strip()
        if not token:
            continue
        if "\t" in token or " " in token:
            raise AuroraBPFormatError(
                f"dev_list:{line_no}: invalid participant ID format"
            ) from None
        if token in seen:
            raise AuroraBPFormatError(
                f"dev_list:{line_no}: duplicate participant ID"
            ) from None
        seen.add(token)
        pids.append(token)
    if not pids:
        raise AuroraBPFormatError("Dev PID list is empty")
    return frozenset(pids), actual_sha


# ---------------------------------------------------------------------------
# Sanitized allowlist-only TSV helpers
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
    if not line:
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
    context_name: str,
    line_no: int,
) -> list[str]:
    """Split a TSV line on tabs and verify exact column count before any access.

    Never echoes row content on error (SAP paper 1 section 2).
    """
    line = _strip_line_ending(raw_line)
    parts = line.split("\t")
    if len(parts) != expected_cols:
        raise AuroraBPFormatError(
            f"{context_name}:{line_no}: expected {expected_cols} columns, "
            f"got {len(parts)}"
        ) from None
    return parts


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
    ) from None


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
        raise AuroraBPFormatError("Invalid waveform_file_path") from None
    parts = normalized.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise AuroraBPFormatError("Unsafe waveform_file_path") from None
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
        stripped = norm[len(prefix):]
        if stripped in namelist_set:
            return stripped
    return None


def _member_matches_pid(member_name: str, pid: str) -> bool:
    """Check that a waveform zip member path belongs to ``pid`` (prevents a dev
    PID record from loading a non-dev participant's waveform via mismatched path)."""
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
    dev_list_sha256: str | None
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
    """Aggregate-only waveform integrity check summary (SAP paper 1 section 2)."""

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

    Contains ONLY participant ID, outer fold (0..4), and scored row count(s)
    by follow-up day (Aurora-BP: single return visit, so a 1-tuple). No BP
    values, baseline flags, features, PAT, timestamps, or loss reasons.
    """

    pid: str
    outer_fold: int | None
    scored_rows_by_day: tuple[int, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "outer_fold": self.outer_fold,
            "pid": self.pid,
            "scored_rows_by_day": list(self.scored_rows_by_day),
        }


@dataclass(frozen=True)
class UnblindedCountSummary:
    """Phase-1 unblinding output (SAP paper 1 section 2, finalized 2026-12-17).

    - ``to_dict()`` returns aggregate counts ONLY (safe for logs/reports, no PIDs).
    - ``to_unmask_counts_payload()`` builds the record-level
      ``paper1-unmask-counts-v1`` JSON stored alongside data outside Git/OSF
      (only its SHA-256 goes to OSF).
    """

    protocol: str
    n_subjects_non_dev: int
    n_subjects_with_valid_cuff: int
    rows_per_subject: tuple[int, ...]
    subject_entries: tuple[SubjectCountEntry, ...]
    valid_cuff_rows: int
    invalid_cuff_rows: int
    out_of_range_cuff_rows: int
    audit_record: Mapping[str, object]

    def to_dict(self) -> dict:
        return strict_json(
            {
                "protocol": self.protocol,
                "n_subjects_non_dev": self.n_subjects_non_dev,
                "n_subjects_with_valid_cuff": self.n_subjects_with_valid_cuff,
                "rows_per_subject": list(self.rows_per_subject),
                "valid_cuff_rows": self.valid_cuff_rows,
                "invalid_cuff_rows": self.invalid_cuff_rows,
                "out_of_range_cuff_rows": self.out_of_range_cuff_rows,
                "audit_record": dict(self.audit_record),
            }
        )

    def to_unmask_counts_payload(self) -> dict[str, object]:
        """Build the ``paper1-unmask-counts-v1`` JSON payload (SAP section 2).

        Record-level (contains PIDs): save alongside the encrypted dataset
        outside Git and OSF; upload only its SHA-256 to OSF.
        """
        return strict_json(
            {
                "dataset": DATASET_SOURCE,
                "gate_c_manifest_sha256": self.audit_record["gate_c_manifest_sha256"],
                "git_commit": self.audit_record["git_commit"],
                "protocols": {
                    self.protocol: [entry.to_dict() for entry in self.subject_entries]
                },
                "schema_version": UNMASK_COUNTS_SCHEMA,
            }
        )

    def write_unmask_counts_file(self, path: str | os.PathLike[str]) -> str:
        """Write ``paper1-unmask-counts-v1`` as canonical UTF-8/LF/sorted JSON
        and return its raw-byte SHA-256."""
        return write_canonical_json(path, self.to_unmask_counts_payload())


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
    """Count data rows in ``participants.tsv`` without parsing any field values
    (SAP paper 1 section 2: ``participants.tsv`` is row-count only before lock)."""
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


def inspect_features_header_file(features_path: str | os.PathLike[str]) -> tuple[str, ...]:
    """Read ONLY the header line of ``features.tsv`` (SAP paper 1 section 2)."""
    target = Path(features_path)
    if not target.is_file():
        raise InventoryError(f"features.tsv not found: {target}")
    with target.open("r", encoding="utf-8", errors="strict") as handle:
        first_line = handle.readline()
    cleaned = _strip_line_ending(first_line).lstrip("\ufeff")
    if not cleaned:
        raise AuroraBPFormatError("features.tsv:1: empty header")
    cols = tuple(cleaned.split("\t"))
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
        pid_idx = idx_map["pid"]
        phase_idx = idx_map["phase"]
        wf_gen_idx = idx_map["waveforms_generated"]
        for line_no, raw_line in enumerate(handle, start=2):
            if not raw_line.strip():
                continue
            parts = _split_checked_row(
                raw_line,
                expected_cols=expected_cols,
                context_name=context,
                line_no=line_no,
            )
            pid = parts[pid_idx].strip()
            if not pid:
                raise AuroraBPFormatError(
                    f"{context}:{line_no}: empty value in column 'pid'"
                ) from None
            phase = parts[phase_idx].strip()
            wf_gen = _parse_bool01(
                parts[wf_gen_idx],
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
        raise AuroraBPFormatError(f"Could not open zip archive {zip_path.name}") from exc
    file_entries = [info for info in infos if not info.is_dir()]
    tsv_entries = [info for info in file_entries if info.filename.lower().endswith(".tsv")]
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
    """Compute a blinded SHA-256 + MD5 inventory of an Aurora-BP directory.

    Claims ``aurora_bp`` via the process-level single-source guard. Never reads
    BP columns, ``pressure_quality``, ``duration``, waveform values,
    ``features.tsv`` data rows, or ``participants.tsv`` data values.
    """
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
            raise InventoryError("Aurora-BP inventory SHA-256 mismatch: " + "; ".join(mismatches))

    return DatasetInventory(
        dataset_source=DATASET_SOURCE,
        dataset_dir=str(root),
        files=tuple(entries),
        missing_expected_files=missing_expected,
    )


# ---------------------------------------------------------------------------
# Valid-cuff rule (SAP paper 1 section 3.1)
# ---------------------------------------------------------------------------


def is_valid_cuff(sbp: float | None, dbp: float | None) -> bool:
    """SAP paper 1 section 3.1: both SBP and DBP present, finite, positive, and SBP > DBP."""
    if sbp is None or dbp is None:
        return False
    return math.isfinite(sbp) and math.isfinite(dbp) and sbp > dbp > 0.0


def is_extreme_cuff(sbp: float, dbp: float) -> bool:
    """SAP paper 1 section 3.1 reporting flag (outside 60-260 / 30-160 mmHg)."""
    return (
        sbp < EXTREME_SBP_RANGE[0]
        or sbp > EXTREME_SBP_RANGE[1]
        or dbp < EXTREME_DBP_RANGE[0]
        or dbp > EXTREME_DBP_RANGE[1]
    )


# ---------------------------------------------------------------------------
# Main Aurora-BP Blinded Reader
# ---------------------------------------------------------------------------


class AuroraBPReader:
    """Blinded reader for one Aurora-BP protocol (``auscultatory`` or ``oscillometric``).

    Defaults to ``AccessStage.PRE_GATE_B``. Every instance claims ``aurora_bp``
    on the process-level single-source guard.
    """

    def __init__(
        self,
        dataset_dir: str | os.PathLike[str],
        protocol: str,
        *,
        dev_pids: Iterable[str] | None = None,
        dev_list_path: str | os.PathLike[str] | None = None,
        expected_dev_list_sha256: str | None = None,
        stage: AccessStage = AccessStage.PRE_GATE_B,
        gate_b_manifest_path: str | os.PathLike[str] | None = None,
        gate_c_manifest_path: str | os.PathLike[str] | None = None,
        expected_gate_c_manifest_sha256: str | None = None,
        counts_file_path: str | os.PathLike[str] | None = None,
        decision_level_path: str | os.PathLike[str] | None = None,
        expected_decision_level_sha256: str | None = None,
        repo_root: str | os.PathLike[str] | None = None,
        check_git: bool = True,
        enforce_pid_prefix: bool = True,
        python_version: str | None = None,
        package_version_getter=None,
    ) -> None:
        claim_dataset_source(DATASET_SOURCE)
        if protocol not in PROTOCOLS:
            raise ValueError(f"protocol must be one of {PROTOCOLS}, got {protocol!r}")
        if not isinstance(stage, AccessStage):
            raise ValueError(f"stage must be an AccessStage, got {stage!r}")

        self.dataset_dir = Path(dataset_dir)
        if not self.dataset_dir.is_dir():
            raise InventoryError(f"Aurora-BP directory not found: {self.dataset_dir}")
        self.protocol = protocol
        self.stage = stage
        self.enforce_pid_prefix = enforce_pid_prefix
        self.measurements_path = self.dataset_dir / f"measurements_{protocol}.tsv"
        self.zip_path = self.dataset_dir / f"measurements_{protocol}.zip"
        if not self.measurements_path.is_file():
            raise InventoryError(
                f"Measurements file not found: {self.measurements_path}"
            )

        # Resolve dev-set IDs (required before unblinding; never empty).
        if dev_list_path is not None and dev_pids is not None:
            raise ValueError("Provide either dev_list_path or dev_pids, not both")
        if dev_list_path is not None:
            self.dev_pids, self.dev_list_sha256 = load_dev_pid_list(
                dev_list_path,
                expected_sha256=expected_dev_list_sha256,
            )
        elif dev_pids is not None:
            cleaned = frozenset(str(pid).strip() for pid in dev_pids if str(pid).strip())
            if not cleaned:
                raise ValueError("dev_pids must contain at least one participant ID")
            self.dev_pids = cleaned
            self.dev_list_sha256 = None
        else:
            raise BlindingViolationError(
                "dev_list_path or dev_pids is required to enforce subject-ID blocking "
                "(SAP paper 1 section 2)"
            )

        # Verify stage lock manifests upfront before any data access.
        self.gate_b: VerifiedGateB | None = None
        self.gate_c: VerifiedGateC | None = None
        self.decision_level: VerifiedDecisionLevel | None = None

        if stage == AccessStage.GATE_B_TO_GATE_C:
            if gate_b_manifest_path is None or repo_root is None:
                raise LockManifestError(
                    "GATE_B_TO_GATE_C requires gate_b_manifest_path and repo_root"
                )
            self.gate_b = verify_gate_b_manifest(
                gate_b_manifest_path,
                repo_root=repo_root,
                check_git=check_git,
            )
        elif stage in (AccessStage.UNBLINDED_COUNT, AccessStage.UNBLINDED_ANALYSIS):
            if gate_c_manifest_path is None or repo_root is None:
                raise LockManifestError(
                    f"{stage.value} requires gate_c_manifest_path and repo_root"
                )
            kwargs = {
                "repo_root": repo_root,
                "expected_manifest_sha256": expected_gate_c_manifest_sha256,
                "python_version": python_version,
            }
            if package_version_getter is not None:
                kwargs["package_version_getter"] = package_version_getter
            self.gate_c = verify_gate_c_manifest(gate_c_manifest_path, **kwargs)
            self.gate_b = self.gate_c.gate_b

            if stage == AccessStage.UNBLINDED_ANALYSIS:
                if (
                    decision_level_path is None
                    or expected_decision_level_sha256 is None
                ):
                    raise LockManifestError(
                        "UNBLINDED_ANALYSIS requires decision_level_path and "
                        "expected_decision_level_sha256 registered after Phase 1 count "
                        "(SAP paper 1 section 2)"
                    )
                self.decision_level = verify_decision_level(
                    decision_level_path,
                    expected_decision_level_sha256,
                    expected_dataset=DATASET_SOURCE,
                    expected_gate_c_sha256=self.gate_c.manifest_sha256,
                    counts_file_path=counts_file_path,
                )

    def inspect_features_header(self) -> tuple[str, ...]:
        """Return ONLY the column names of ``features.tsv`` (never data rows)."""
        return inspect_features_header_file(self.dataset_dir / "features.tsv")

    def count_participants(self) -> int:
        """Return ONLY the data-row count of ``participants.tsv`` (never values)."""
        return count_participants_file(self.dataset_dir / "participants.tsv")

    def load_catalog(self, *, include_dev_duration: bool = False) -> ProtocolCatalog:
        """Build the ``participant -> visit (phase) -> measurement`` catalog.

        - In ``PRE_GATE_B``, ``GATE_B_TO_GATE_C``, and ``UNBLINDED_COUNT``: BP
          columns are NEVER parsed; ``sbp`` and ``dbp`` are always ``None``.
        - ``duration`` is ONLY parsed when ``include_dev_duration=True`` AND the
          row belongs to ``dev_pids``; for non-dev rows it is never accessed.
        - In ``UNBLINDED_ANALYSIS``: ``sbp`` and ``dbp`` are parsed (still never
          ``pressure_quality`` or observer columns).
        """
        read_labels = self.stage == AccessStage.UNBLINDED_ANALYSIS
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

        with self.measurements_path.open("r", encoding="utf-8", errors="strict") as handle:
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
            pid_i = idx_map["pid"]
            phase_i = idx_map["phase"]
            meas_i = idx_map["measurement"]
            dt_i = idx_map["date_time"]
            oq_i = idx_map["optical_quality"]
            wfg_i = idx_map["waveforms_generated"]
            wfp_i = idx_map["waveform_file_path"]
            dur_i = idx_map.get("duration") if include_dev_duration else None
            sbp_i = idx_map.get("sbp") if read_labels else None
            dbp_i = idx_map.get("dbp") if read_labels else None

            for line_no, raw_line in enumerate(handle, start=2):
                if not raw_line.strip():
                    continue
                parts = _split_checked_row(
                    raw_line,
                    expected_cols=expected_cols,
                    context_name=context,
                    line_no=line_no,
                )
                pid = parts[pid_i].strip()
                if not pid:
                    raise AuroraBPFormatError(
                        f"{context}:{line_no}: empty value in column 'pid'"
                    ) from None
                if self.enforce_pid_prefix and not pid.startswith(prefix):
                    raise AuroraBPFormatError(
                        f"{context}:{line_no}: pid prefix does not match protocol "
                        f"{self.protocol!r}"
                    ) from None
                phase = parts[phase_i].strip()
                measurement = parts[meas_i].strip()
                dt_raw = parts[dt_i].strip()
                dt_val = _parse_optional_datetime(
                    dt_raw, context_name=context, line_no=line_no, col_name="date_time"
                )
                oq_val = _parse_optional_float(
                    parts[oq_i],
                    context_name=context,
                    line_no=line_no,
                    col_name="optical_quality",
                )
                wfg_val = _parse_bool01(
                    parts[wfg_i],
                    context_name=context,
                    line_no=line_no,
                    col_name="waveforms_generated",
                )
                wfp_val = parts[wfp_i].strip()
                is_dev = pid in self.dev_pids

                # Subject-ID blocking on ``duration``: never even index for non-dev.
                dur_val = None
                if dur_i is not None and is_dev:
                    dur_val = _parse_optional_float(
                        parts[dur_i],
                        context_name=context,
                        line_no=line_no,
                        col_name="duration",
                    )

                sbp_val = None
                dbp_val = None
                if read_labels and sbp_i is not None and dbp_i is not None:
                    sbp_val = _parse_optional_float(
                        parts[sbp_i],
                        context_name=context,
                        line_no=line_no,
                        col_name="sbp",
                    )
                    dbp_val = _parse_optional_float(
                        parts[dbp_i],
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

        # Sort participants by Unicode code-point order (SAP paper 1 section 6).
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

    def read_dev_duration(self, pid: str) -> tuple[tuple[str, str, float | None], ...]:
        """Read ``duration`` values for one dev participant; always refused for
        non-dev IDs (SAP paper 1 section 2: ``duration`` is dev-set window-overlap
        checking only, never a feature/filter on scored subjects)."""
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
                "use run_unblinded_count (SAP paper 1 section 2)"
            )
        # UNBLINDED_ANALYSIS permits waveform access.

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
                t_i = idx_map["t"]
                ekg_i = idx_map["ekg"]
                opt_i = idx_map["optical"]
                ax_i = idx_map["accel_x"]
                ay_i = idx_map["accel_y"]
                az_i = idx_map["accel_z"]

                for line_no, raw_line in enumerate(text_stream, start=2):
                    if not raw_line.strip():
                        continue
                    parts = _split_checked_row(
                        raw_line,
                        expected_cols=expected_cols,
                        context_name=context,
                        line_no=line_no,
                    )
                    # ``pressure`` column is never indexed or parsed.
                    t_vals.append(
                        _parse_waveform_float(
                            parts[t_i],
                            context_name=context,
                            line_no=line_no,
                            col_name="t",
                            require_finite=True,
                        )
                    )
                    ekg_vals.append(
                        _parse_waveform_float(
                            parts[ekg_i],
                            context_name=context,
                            line_no=line_no,
                            col_name="ekg",
                        )
                    )
                    opt_vals.append(
                        _parse_waveform_float(
                            parts[opt_i],
                            context_name=context,
                            line_no=line_no,
                            col_name="optical",
                        )
                    )
                    ax_vals.append(
                        _parse_waveform_float(
                            parts[ax_i],
                            context_name=context,
                            line_no=line_no,
                            col_name="accel_x",
                        )
                    )
                    ay_vals.append(
                        _parse_waveform_float(
                            parts[ay_i],
                            context_name=context,
                            line_no=line_no,
                            col_name="accel_y",
                        )
                    )
                    az_vals.append(
                        _parse_waveform_float(
                            parts[az_i],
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
        """Read one waveform directly from ``measurements_<protocol>.zip``.

        Enforces subject-ID blocking by access stage and never reads ``pressure``.
        """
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
        """Automated waveform integrity check returning aggregate counts ONLY.

        Allowed for non-dev participants before Gate B (SAP paper 1 section 2):
        verifies openability, required column names, consistent columns, sample
        count > 0, valid timebase and sampling rate (plus optional per-step
        bounds such as P12 ``(0.00198, 0.00202)`` s). Never exposes per-subject
        IDs or signal values in outputs, logs, or exceptions.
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
                t_i = idx_map["t"]
                other_indices = tuple(
                    idx_map[col] for col in WAVEFORM_ALLOWED_COLUMNS if col != "t"
                )
                n_samples = 0
                prev_t: float | None = None
                dts: list[float] = []
                for line_no, raw_line in enumerate(text_stream, start=2):
                    if not raw_line.strip():
                        continue
                    parts = _split_checked_row(
                        raw_line,
                        expected_cols=expected_cols,
                        context_name="waveform",
                        line_no=line_no,
                    )
                    t_val = _parse_waveform_float(
                        parts[t_i],
                        context_name="waveform",
                        line_no=line_no,
                        col_name="t",
                        require_finite=True,
                    )
                    for idx in other_indices:
                        _parse_waveform_float(
                            parts[idx],
                            context_name="waveform",
                            line_no=line_no,
                            col_name="signal",
                        )
                    if prev_t is not None:
                        dt = t_val - prev_t
                        if not (math.isfinite(dt) and dt > 0):
                            return "non_monotonic_timebase"
                        if step_bounds_s is not None and not (
                            step_bounds_s[0] <= dt <= step_bounds_s[1]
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
        processor: Callable[[MeasurementRecord, WaveformData, tuple[float, float]], Mapping[str, object]],
        *,
        seed: int,
        records: Iterable[MeasurementRecord] | None = None,
    ) -> DryRunSummary:
        """Automated Gate C dry-run over non-dev participants using synthetic BP
        labels generated from ``seed`` (SAP paper 1 section 2).

        - Requires ``AccessStage.GATE_B_TO_GATE_C`` (Gate B manifest verified).
        - Real BP columns are NEVER read or permuted.
        - ``processor`` must return a mapping with ONLY ``status`` (str) and
          optional ``flags`` (iterable of str).
        - Returns ONLY aggregate counts and elapsed runtime.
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
                for m in catalog.iter_measurements(include_dev=False, include_non_dev=True)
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
                # Synthetic BP label generated solely from seed (never real BP).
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
                if not isinstance(status, str) or not status:
                    raise BlindingViolationError(
                        "Gate C dry-run processor must return a non-empty string 'status'"
                    )
                status_counts[status] += 1
                flags = outcome.get("flags", ())
                if flags is not None:
                    if isinstance(flags, (str, bytes)):
                        raise BlindingViolationError("'flags' must be an iterable of strings")
                    for flag in flags:
                        if not isinstance(flag, str):
                            raise BlindingViolationError("Each flag must be a string")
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

    def build_audit_record(self, *, unblind_phase: str | None = None) -> dict:
        """Build an audit log entry for unblinded runs (SAP paper 1 section 2)."""
        if self.gate_c is None:
            raise LockManifestError(
                "Audit record requires a verified Gate C manifest"
            )
        inputs = {
            self.measurements_path.name: sha256_bytes_file(self.measurements_path),
        }
        if self.zip_path.is_file():
            inputs[self.zip_path.name] = sha256_bytes_file(self.zip_path)
        if self.dev_list_sha256 is not None:
            inputs["dev_list"] = self.dev_list_sha256
        return build_unblind_audit_record(
            source=DATASET_SOURCE,
            protocol=self.protocol,
            unblind_phase=unblind_phase or self.stage.value,
            gate_c=self.gate_c,
            input_sha256=inputs,
            decision_level=self.decision_level,
        )

    def run_unblinded_count(
        self,
        *,
        row_predicate: Callable[[MeasurementRecord], bool] | None = None,
        outer_folds: Mapping[str, int] | None = None,
        seed_outer: int | None = None,
        folds: int = 5,
    ) -> UnblindedCountSummary:
        """Phase-1 unblinding: apply the valid-cuff rule and output counts ONLY.

        SAP paper 1 section 2 (finalized 2026-12-17): produces both the
        PID-free aggregate summary (``to_dict()``) and the record-level
        ``paper1-unmask-counts-v1`` payload (``to_unmask_counts_payload()`` /
        ``write_unmask_counts_file()``) listing every non-dev subject, its
        outer fold, and its scored row count(s) — with NO BP labels, NO
        baseline flags, NO features, NO PAT, NO timestamps, and NO loss table.
        """
        if self.stage not in (
            AccessStage.UNBLINDED_COUNT,
            AccessStage.UNBLINDED_ANALYSIS,
        ):
            raise BlindingViolationError(
                "run_unblinded_count requires AccessStage.UNBLINDED_COUNT or "
                "UNBLINDED_ANALYSIS with a verified Gate C manifest "
                "(SAP paper 1 section 2)"
            )
        if outer_folds is not None and seed_outer is not None:
            raise ValueError("Provide either outer_folds or seed_outer, not both")

        context = self.measurements_path.name
        prefix = PROTOCOL_PID_PREFIX[self.protocol]
        required = [*MEASUREMENT_ALLOWED_COLUMNS, *UNBLINDED_LABEL_COLUMNS]

        non_dev_subjects: set[str] = set()
        valid_rows_by_pid: Counter[str] = Counter()
        valid_cuff_rows = 0
        invalid_cuff_rows = 0
        out_of_range_cuff_rows = 0
        row_index = 0

        with self.measurements_path.open("r", encoding="utf-8", errors="strict") as handle:
            header_line = handle.readline()
            if not header_line:
                raise AuroraBPFormatError(f"{context}:1: empty measurements TSV")
            expected_cols, idx_map = _parse_tsv_header(
                header_line,
                required_columns=required,
                context_name=context,
            )
            pid_i = idx_map["pid"]
            phase_i = idx_map["phase"]
            meas_i = idx_map["measurement"]
            dt_i = idx_map["date_time"]
            oq_i = idx_map["optical_quality"]
            wfg_i = idx_map["waveforms_generated"]
            wfp_i = idx_map["waveform_file_path"]
            sbp_i = idx_map["sbp"]
            dbp_i = idx_map["dbp"]

            for line_no, raw_line in enumerate(handle, start=2):
                if not raw_line.strip():
                    continue
                parts = _split_checked_row(
                    raw_line,
                    expected_cols=expected_cols,
                    context_name=context,
                    line_no=line_no,
                )
                pid = parts[pid_i].strip()
                if not pid:
                    raise AuroraBPFormatError(
                        f"{context}:{line_no}: empty value in column 'pid'"
                    ) from None
                if self.enforce_pid_prefix and not pid.startswith(prefix):
                    raise AuroraBPFormatError(
                        f"{context}:{line_no}: pid prefix does not match protocol "
                        f"{self.protocol!r}"
                    ) from None
                is_dev = pid in self.dev_pids
                if is_dev:
                    row_index += 1
                    continue

                non_dev_subjects.add(pid)
                dt_raw = parts[dt_i].strip()
                blinded_record = MeasurementRecord(
                    pid=pid,
                    protocol=self.protocol,
                    phase=parts[phase_i].strip(),
                    measurement=parts[meas_i].strip(),
                    date_time=_parse_optional_datetime(
                        dt_raw, context_name=context, line_no=line_no, col_name="date_time"
                    ),
                    date_time_raw=dt_raw,
                    optical_quality=_parse_optional_float(
                        parts[oq_i],
                        context_name=context,
                        line_no=line_no,
                        col_name="optical_quality",
                    ),
                    waveforms_generated=_parse_bool01(
                        parts[wfg_i],
                        context_name=context,
                        line_no=line_no,
                        col_name="waveforms_generated",
                    ),
                    waveform_file_path=parts[wfp_i].strip(),
                    row_index=row_index,
                    is_dev=False,
                )
                row_index += 1

                if row_predicate is not None and not row_predicate(blinded_record):
                    continue

                sbp_val = _parse_optional_float(
                    parts[sbp_i],
                    context_name=context,
                    line_no=line_no,
                    col_name="sbp",
                )
                dbp_val = _parse_optional_float(
                    parts[dbp_i],
                    context_name=context,
                    line_no=line_no,
                    col_name="dbp",
                )
                if is_valid_cuff(sbp_val, dbp_val):
                    valid_cuff_rows += 1
                    valid_rows_by_pid[pid] += 1
                    assert sbp_val is not None and dbp_val is not None
                    if is_extreme_cuff(sbp_val, dbp_val):
                        out_of_range_cuff_rows += 1
                else:
                    invalid_cuff_rows += 1

        # Compute outer folds before any filtering if seed_outer was given (SAP section 6).
        ordered_pids = sorted(non_dev_subjects)
        fold_map: Mapping[str, int] | None = outer_folds
        if seed_outer is not None:
            rng = np.random.Generator(np.random.PCG64(int(seed_outer)))
            perm = rng.permutation(len(ordered_pids))
            fold_map = {
                ordered_pids[int(idx)]: pos % folds
                for pos, idx in enumerate(perm)
            }

        subject_entries = tuple(
            SubjectCountEntry(
                pid=pid,
                outer_fold=int(fold_map[pid]) if (fold_map is not None and pid in fold_map) else None,
                scored_rows_by_day=(int(valid_rows_by_pid.get(pid, 0)),),
            )
            for pid in ordered_pids
        )

        # Anonymized per-subject counts sorted ascending (no PIDs exposed in to_dict()).
        rows_per_subject = tuple(sorted(valid_rows_by_pid.values()))
        audit = self.build_audit_record(unblind_phase=AccessStage.UNBLINDED_COUNT.value)
        return UnblindedCountSummary(
            protocol=self.protocol,
            n_subjects_non_dev=len(non_dev_subjects),
            n_subjects_with_valid_cuff=len(valid_rows_by_pid),
            rows_per_subject=rows_per_subject,
            subject_entries=subject_entries,
            valid_cuff_rows=valid_cuff_rows,
            invalid_cuff_rows=invalid_cuff_rows,
            out_of_range_cuff_rows=out_of_range_cuff_rows,
            audit_record=audit,
        )
