"""Blinded reader of CAS-BP Dataset-1 for paper 1: the frame (SAP paper 1 sections 2,
3.1 and 3.3).

Written from the public description of the format, before the data are granted
(docs/literature/cas_bp_access_request.md section 7). Every point of the layout has to
be checked again on the files.

Only the stage before Gate B exists here:

- ``desc.csv`` holds the cuff readings. Only its header and its number of rows are
  read, and its files are never hashed one by one: equal hashes of two sessions would
  tell that their readings are equal (SAP section 3.3).
- ``ppw.csv``, the radial pressure wave, is never parsed (SAP section 3.3).
- Signals are read for the development group only, from a list whose SHA-256 is
  registered. No list is registered before the CAS-BP addendum, so no signal can be
  read before it.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
from types import MappingProxyType

import numpy as np

from software.data_io.paper1_guard import (
    AccessStage,
    BlindingViolationError,
    claim_dataset_source,
    hash_bytes_file,
)

DATASET_SOURCE = "cas_bp"

# Folder ``BA2001_4_2``: person BA2001, fourth day (D+21), second session.
DAYS = (0, 7, 14, 21)
SESSIONS_PER_DAY = 3
PERSON_FOLDER = re.compile(r"[A-Z]{2}\d+")
SESSION_FOLDER = re.compile(r"([A-Z]{2}\d+)_([1-4])_([1-3])")

SIGNAL_FILE = "ppg_ecg.csv"
LABEL_FILE = "desc.csv"
PRESSURE_WAVE_FILE = "ppw.csv"
SESSION_FILES = frozenset({SIGNAL_FILE, LABEL_FILE, PRESSURE_WAVE_FILE})

TIME_COLUMN = "DIFFERENTIAL_TIME"
ECG_COLUMN = "ECG"
PPG_COLUMNS = MappingProxyType(
    {"infrared": "PPGCIR", "red": "PPGCR", "yellow": "PPGCY", "blue": "PPGCB"}
)
SIGNAL_COLUMNS = (TIME_COLUMN, ECG_COLUMN, *PPG_COLUMNS.values())

# SHA-256 of the lists of the development group, by name (``full``, ``tuning``,
# ``holdout``). Filled when the CAS-BP addendum is posted (SAP sections 2 and 3.1).
REGISTERED_DEV_LIST_SHA256: dict[str, str] = {}

_COLUMN_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_ ()/%.-]*")


class CasBPFormatError(ValueError):
    """A file that does not fit the description. Never carries the text of a cell."""


@dataclass(frozen=True, order=True)
class SessionRecord:
    """One recording session. No cuff reading, no signal."""

    pid: str
    day_index: int  # 1 to 4, as in the folder name
    session: int  # 1 to 3 within the day, as in the folder name

    @property
    def day(self) -> int:
        """Nominal days since day D."""
        return DAYS[self.day_index - 1]

    @property
    def folder(self) -> str:
        return f"{self.pid}/{self.pid}_{self.day_index}_{self.session}"


@dataclass(frozen=True)
class CasBPCatalog:
    """People and sessions found in the folders. ``issues`` counts what did not fit,
    so nothing is left out in silence."""

    sessions: tuple[SessionRecord, ...]
    pids: tuple[str, ...]  # every person folder, also one without a session
    label_files: Mapping[str, int]  # number of desc.csv per level of the tree
    issues: Mapping[str, int]


@dataclass(frozen=True)
class SessionSignals:
    """Signals of one session. ``t`` is in the unit of the file, which the public
    description does not give."""

    record: SessionRecord
    t: np.ndarray
    ecg: np.ndarray
    ppg: Mapping[str, np.ndarray]


def scan_structure(dataset_dir: str | os.PathLike[str]) -> CasBPCatalog:
    """Read folder and file names only; no file is opened."""
    root = Path(dataset_dir)
    if not root.is_dir():
        raise FileNotFoundError(f"CAS-BP folder not found: {root}")
    pids: list[str] = []
    sessions: list[SessionRecord] = []
    issues: Counter[str] = Counter()
    labels = Counter({"dataset": 0, "person": 0, "session": 0})
    for person in sorted(root.iterdir()):
        if person.name == LABEL_FILE:
            labels["dataset"] += 1
            continue
        if not person.is_dir() or not PERSON_FOLDER.fullmatch(person.name):
            issues["unexpected_name"] += 1
            continue
        pids.append(person.name)
        found = False
        for item in sorted(person.iterdir()):
            if item.name == LABEL_FILE:
                labels["person"] += 1
                continue
            match = SESSION_FOLDER.fullmatch(item.name)
            if not item.is_dir() or match is None:
                issues["unexpected_name"] += 1
                continue
            if match[1] != person.name:
                issues["session_of_another_person"] += 1
                continue
            found = True
            names = {entry.name for entry in item.iterdir()}
            labels["session"] += LABEL_FILE in names
            issues["unexpected_name"] += len(names - SESSION_FILES)
            if SIGNAL_FILE not in names:
                issues["no_signal_file"] += 1
                continue
            sessions.append(SessionRecord(match[1], int(match[2]), int(match[3])))
        issues["person_without_session"] += not found
    return CasBPCatalog(
        sessions=tuple(sorted(sessions)),
        pids=tuple(sorted(pids)),
        label_files=MappingProxyType(dict(labels)),
        issues=MappingProxyType({key: n for key, n in sorted(issues.items()) if n}),
    )


def _decode(raw: bytes, name: str) -> str:
    """Text of ``raw``. A ``UnicodeDecodeError`` keeps the bytes it failed on, which
    may be a reading, so it never leaves here, not even as a context."""
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    raise CasBPFormatError(f"{name}: not UTF-8 text")


def _column_names(first_line: str, name: str) -> tuple[str, ...]:
    """Header cells, refused when one of them may be a value instead of a name."""
    names = tuple(cell.strip().strip('"') for cell in first_line.strip().split(","))
    if any(not _COLUMN_NAME.fullmatch(cell) or _is_number(cell) for cell in names):
        raise CasBPFormatError(f"{name}: the first line is not a header")
    if len(set(names)) != len(names):
        raise CasBPFormatError(f"{name}: a column name comes twice")
    return names


def _is_number(cell: str) -> bool:
    try:
        float(cell)  # also "nan" and "inf", which start with a letter
    except ValueError:
        return False
    return True


def label_file_shapes(
    dataset_dir: str | os.PathLike[str],
) -> dict[tuple[tuple[str, ...], int], int]:
    """How many ``desc.csv`` have each (column names, number of data rows).

    With ``CasBPCatalog.label_files`` this is what the files say about the unit of a
    cuff label (SAP section 3.3): one pair per session, per day or per person. No cell
    below the header is split, kept or compared.
    """
    root = Path(dataset_dir)
    shapes: Counter[tuple[tuple[str, ...], int]] = Counter()
    for path in sorted(root.rglob(LABEL_FILE)):
        with path.open("rb") as handle:
            names = _column_names(_decode(handle.readline(), LABEL_FILE), LABEL_FILE)
            rows = sum(1 for line in handle if line.strip())
        shapes[names, rows] += 1
    return dict(shapes)


def inventory_cas_bp(dataset_dir: str | os.PathLike[str]) -> dict[str, object]:
    """SHA-256 of the files (SAP section 2), without telling label files apart.

    All ``desc.csv`` share one digest, over their paths and contents; their sizes are
    left out as well, because the length of a file depends on the readings in it.
    """
    root = Path(dataset_dir)
    files: dict[str, dict[str, object]] = {}
    labels = hashlib.sha256()
    n_labels = 0
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        if path.name == LABEL_FILE:
            content = hashlib.sha256(path.read_bytes()).digest()
            labels.update(rel.encode("utf-8") + b"\0" + content)
            n_labels += 1
            continue
        size, sha256, _ = hash_bytes_file(path)
        files[rel] = {"size_bytes": size, "sha256": sha256}
    return {
        "dataset": DATASET_SOURCE,
        "files": files,
        "label_files": {"count": n_labels, "sha256_of_all": labels.hexdigest()},
    }


def shared_cuff_pairs(sessions_by_day: Sequence[Sequence[int]]) -> list[list[int]]:
    """Pairs of scored rows taken to share one cuff reading, for the counts file.

    SAP section 3.3 (2026-12-22): when nothing tells whether two neighbouring sessions
    share a reading, the reading after a session is taken to be the one before the
    next, by the session numbers of the folders and before any row is dropped.
    ``sessions_by_day`` holds, for D+7, D+14 and D+21, the numbers of the sessions that
    can still be scored. A pair is ``[day position, i, i + 1]``, with i counting the
    remaining rows of that day from 1.
    """
    if len(sessions_by_day) != len(DAYS) - 1:
        raise ValueError("sessions_by_day needs one entry for each of D+7, D+14, D+21")
    pairs = []
    for day, numbers in enumerate(sessions_by_day):
        if any(n not in range(1, SESSIONS_PER_DAY + 1) for n in numbers) or any(
            later <= earlier for earlier, later in zip(numbers, numbers[1:])
        ):
            raise ValueError("session numbers must increase and lie between 1 and 3")
        for row, (earlier, later) in enumerate(zip(numbers, numbers[1:]), start=1):
            if later == earlier + 1:
                pairs.append([day, row, row + 1])
    return pairs


def _read_signal_table(path: Path) -> dict[str, np.ndarray]:
    """Columns of one ``ppg_ecg.csv``. Errors name the file and the column only."""
    lines = _decode(path.read_bytes(), SIGNAL_FILE).splitlines()
    if not lines:
        raise CasBPFormatError(f"{SIGNAL_FILE}: the file is empty")
    names = _column_names(lines[0], SIGNAL_FILE)
    missing = [column for column in SIGNAL_COLUMNS if column not in names]
    if missing:
        raise CasBPFormatError(f"{SIGNAL_FILE}: missing columns {missing}")
    rows = [line for line in lines[1:] if line.strip()]
    if not rows:
        raise CasBPFormatError(f"{SIGNAL_FILE}: no sample")
    if any(row.count(",") != len(names) - 1 for row in rows):
        raise CasBPFormatError(f"{SIGNAL_FILE}: a row has another number of cells")
    table = None
    try:
        table = np.loadtxt(
            rows,
            delimiter=",",
            usecols=[names.index(column) for column in SIGNAL_COLUMNS],
            ndmin=2,
            comments=None,
        )
    except ValueError:  # its text quotes the cell
        pass
    if table is None:
        raise CasBPFormatError(f"{SIGNAL_FILE}: a cell is not a number")
    for column, values in zip(SIGNAL_COLUMNS, table.T):
        if not np.all(np.isfinite(values)):
            raise CasBPFormatError(f"{SIGNAL_FILE}: {column} has a value not finite")
    return dict(zip(SIGNAL_COLUMNS, table.T.copy()))


def time_step_summary(t: np.ndarray) -> dict[str, float | int]:
    """Steps of a time column in its own unit, to find that unit on the development
    group before any PAT (1 000 Hz is 1 ms per step)."""
    t = np.asarray(t, dtype=float)
    if t.ndim != 1 or len(t) < 2 or not np.all(np.isfinite(t)):
        raise ValueError("t must be a finite series of at least two samples")
    steps = np.diff(t)
    return {
        "median": float(np.median(steps)),
        "min": float(steps.min()),
        "max": float(steps.max()),
        "n_not_increasing": int(np.sum(steps <= 0)),
    }


class CasBPReader:
    """Reader of one CAS-BP folder, blinded. Set up once and not changed afterwards.

    Without ``dev_list_path`` it gives the structure only, which is what drawing the
    development group needs (SAP section 3.1).
    """

    def __init__(
        self,
        dataset_dir: str | os.PathLike[str],
        *,
        dev_list_path: str | os.PathLike[str] | None = None,
        stage: AccessStage = AccessStage.PRE_GATE_B,
    ) -> None:
        if getattr(self, "_frozen", False):
            raise AttributeError("CasBPReader is set up once (SAP paper 1 section 2)")
        object.__setattr__(self, "_frozen", True)
        claim_dataset_source(DATASET_SOURCE)
        if stage is not AccessStage.PRE_GATE_B:
            raise BlindingViolationError(
                "Only the stage before Gate B is written for CAS-BP; its labels stay "
                "closed (SAP paper 1 section 2)"
            )
        catalog = scan_structure(dataset_dir)
        dev_pids: frozenset[str] = frozenset()
        dev_list_sha256 = None
        if dev_list_path is not None:
            raw = Path(dev_list_path).read_bytes()  # once: hashed as it is read
            dev_list_sha256 = hashlib.sha256(raw).hexdigest()
            if dev_list_sha256 not in REGISTERED_DEV_LIST_SHA256.values():
                raise BlindingViolationError(
                    "The list of the CAS-BP development group is not a registered one "
                    "(SAP paper 1 sections 2 and 3.1)"
                )
            dev_pids = frozenset(_decode(raw, "development list").split())
            if not dev_pids or not dev_pids <= set(catalog.pids):
                raise BlindingViolationError(
                    "The development list names nobody, or somebody not in the folder"
                )
        object.__setattr__(self, "stage", stage)
        object.__setattr__(self, "catalog", catalog)
        object.__setattr__(self, "dev_pids", dev_pids)
        object.__setattr__(self, "dev_list_sha256", dev_list_sha256)
        object.__setattr__(self, "_root", Path(dataset_dir))

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError(f"CasBPReader attribute {name!r} cannot be changed")

    def __delattr__(self, name: str) -> None:
        raise AttributeError(f"CasBPReader attribute {name!r} cannot be deleted")

    def read_signals(self, record: SessionRecord) -> SessionSignals:
        """ECG and the four PPG channels of a session of the development group."""
        if record.pid not in self.dev_pids:
            raise BlindingViolationError(
                "Signals of people outside the development group are blocked before "
                "Gate B (SAP paper 1 section 2)"
            )
        if record not in self.catalog.sessions:
            raise ValueError("The session is not in the catalog of this reader")
        table = _read_signal_table(self._root / record.folder / SIGNAL_FILE)
        return SessionSignals(
            record=record,
            t=table[TIME_COLUMN],
            ecg=table[ECG_COLUMN],
            ppg=MappingProxyType(
                {name: table[column] for name, column in PPG_COLUMNS.items()}
            ),
        )
