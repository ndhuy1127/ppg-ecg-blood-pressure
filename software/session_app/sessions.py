"""Session list and import of a visit from another machine (spec section 9 and
9.1; decided 2026-11-27, import through staging decided 2026-11-29).

The list reads small files only (visit.json, the journal, receipts), so it stays
quick on a low-RAM laptop; incomplete and zero-cuff visits are listed too.

Import copies a backup folder made by ``after.backup`` (``raw/`` and ``interim/``)
into a staging folder on the destination volume, checks every file against the
backup receipt it carries, every recording against its own manifest and the cuff
log against the newest session index, and only then renames it into place. A
recording without a manifest passes only when that index lists it as interrupted
(2026-12-23). Nothing is imported in part; an existing visit is never overwritten.
"""

import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

from software.device.session_index import (
    CUFF_LOG,
    SessionIndexError,
    check_visit_folder,
    current_index,
    journal_lines,
)
from software.session_app.after import BACKUPS, INTERRUPTED, sha256_file, verify
from software.session_app.prep import SESSIONS, SUBJECT, VISIT_FILE, calendar_days


class ImportErrorVisit(ValueError):
    pass


def _journal_counts(visit):
    """Counts for the list, unreadable lines left out (the finalizer is the one that
    refuses a damaged journal)."""
    counts = {"inflations": 0, "valid": 0, "no_result": 0, "device_error": 0,
              "stopped": False, "led_readjusted": False}
    for _, entry in journal_lines(visit):
        if entry is None:
            continue
        kind = entry.get("type")
        if kind == "labelled":
            counts["inflations"] += 1
            counts[entry.get("status", "valid")] = counts.get(entry.get("status"), 0) + 1
        elif kind == "attempt_aborted" and entry.get("inflated"):
            counts["inflations"] += 1
        elif kind == "visit_stopped":
            counts["stopped"] = True
        elif kind == "deviation" and entry.get("kind") == "led_readjusted":
            counts["led_readjusted"] = True
    return counts


def list_visits(raw_root):
    """One row per visit folder under ``raw_root``, sorted by subject and session."""
    rows = []
    root = Path(raw_root)
    if not root.is_dir():
        return rows
    for subject in sorted(p for p in root.iterdir() if SUBJECT.fullmatch(p.name)):
        first = None
        for session in SESSIONS:
            visit = subject / session
            if not visit.is_dir():
                continue
            info_path = visit / VISIT_FILE
            info = json.loads(info_path.read_text(encoding="utf-8")) if info_path.is_file() \
                else {}
            created = info.get("created_utc")
            if session == "S001":
                first = created
            gap = None
            if session == "S002" and first and created:
                gap = calendar_days(datetime.fromisoformat(first),
                                    datetime.fromisoformat(created))
            receipts = sorted((visit / BACKUPS).glob("*.json")) if (
                visit / BACKUPS).is_dir() else []
            backed = any(json.loads(p.read_text(encoding="utf-8")).get("verified")
                         for p in receipts)
            rows.append({"subject_id": subject.name, "session_id": session,
                         "pilot": info.get("pilot"), "created_utc": created,
                         "recordings": sorted(p.name for p in visit.iterdir()
                                              if p.is_dir() and p.name != BACKUPS),
                         "cuff_log": (visit / CUFF_LOG).is_file(),
                         "indexed": current_index(visit) is not None,
                         "backed_up": backed,
                         "imported_from": info.get("imported_from"),
                         "gap_days": gap, **_journal_counts(visit)})
    return rows


def _safe_files(root):
    out = []
    for path in sorted(Path(root).rglob("*")):
        if path.is_symlink() or (hasattr(os.path, "isjunction") and os.path.isjunction(path)):
            raise ImportErrorVisit(f"{path} is a link; refused")
        if path.is_file():
            out.append(path)
    return out


def import_visit(backup_folder, raw_root, interim_root, source_machine=""):
    """Import one backup folder; returns the new visit folder."""
    backup_folder = Path(backup_folder)
    raw_src, interim_src = backup_folder / "raw", backup_folder / "interim"
    info_path = raw_src / VISIT_FILE
    if not info_path.is_file():
        raise ImportErrorVisit(f"{backup_folder} has no raw/{VISIT_FILE}")
    info = json.loads(info_path.read_text(encoding="utf-8"))
    subject, session = info["subject_id"], info["session_id"]
    if not SUBJECT.fullmatch(subject) or session not in SESSIONS:
        raise ImportErrorVisit(f"bad visit identity {subject} {session}")
    dest = Path(raw_root) / subject / session
    dest_interim = Path(interim_root) / subject / session
    if dest.exists() or dest_interim.exists():
        raise ImportErrorVisit(f"{subject} {session} already exists here")
    receipt = backup_folder / "receipt.json"
    if not receipt.is_file():
        raise ImportErrorVisit(f"{backup_folder} has no receipt.json: not a verified backup")
    expected = json.loads(receipt.read_text(encoding="utf-8"))
    if not expected.get("verified"):
        raise ImportErrorVisit("the backup receipt is not verified")
    expected = expected["files"]
    staging = Path(raw_root) / f".import_{subject}_{session}"
    staging_interim = Path(interim_root) / f".import_{subject}_{session}"
    for folder in (staging, staging_interim):
        if folder.exists():
            raise ImportErrorVisit(f"{folder} exists: an earlier import did not finish")
    try:
        for src, dst in ((raw_src, staging), (interim_src, staging_interim)):
            if not src.is_dir():
                continue
            for path in _safe_files(src):
                target = dst / path.relative_to(src)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, target)
        staged = {f"raw/{p.relative_to(staging).as_posix()}" for p in _safe_files(staging)}
        if staging_interim.exists():
            staged |= {f"interim/{p.relative_to(staging_interim).as_posix()}"
                       for p in _safe_files(staging_interim)}
        if staged != set(expected):
            raise ImportErrorVisit(f"files differ from the backup receipt: extra "
                                   f"{sorted(staged - set(expected))}, missing "
                                   f"{sorted(set(expected) - staged)}")
        for rel, digest in expected.items():
            sub, _, rest = rel.partition("/")
            where = (staging if sub == "raw" else staging_interim) / rest
            if sha256_file(where) != digest:
                raise ImportErrorVisit(f"{rel} differs from the backup receipt")
        index = current_index(staging)
        if index is None or not (staging / CUFF_LOG).is_file():
            raise ImportErrorVisit("only a finalized visit is imported (cuff_log.csv and "
                                   "session_index.json)")
        lost = json.loads(index.read_text(encoding="utf-8")).get("interrupted_recordings", [])
        problems = {k: v for k, v in verify(staging).items()
                    if v is not None and not (v == INTERRUPTED and k in lost)}
        if problems:
            raise ImportErrorVisit(f"recordings fail their manifest: {problems}")
        try:
            check_visit_folder(index)
        except SessionIndexError as exc:
            raise ImportErrorVisit(str(exc)) from None
        record = {"imported_utc": datetime.now(timezone.utc).isoformat(),
                  "source_folder": str(backup_folder), "source_machine": source_machine}
        with open(staging / "import_receipt.json", "x", encoding="utf-8") as handle:
            json.dump(record, handle, indent=2)
            handle.write("\n")
        dest.parent.mkdir(parents=True, exist_ok=True)
        moved_interim = False
        if staging_interim.exists():
            dest_interim.parent.mkdir(parents=True, exist_ok=True)
            staging_interim.rename(dest_interim)
            moved_interim = True
        try:
            staging.rename(dest)
        except Exception:
            if moved_interim:
                dest_interim.rename(staging_interim)   # back to staging, then cleaned
            raise
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        shutil.rmtree(staging_interim, ignore_errors=True)
        raise
    return dest
