"""After a study session: one headless finalizer (spec section 8, decided
2026-11-27; steps and places decided 2026-11-29). The app calls it; so can
``scripts/finalize_session.py``. Every step writes new files only and can be run
again; nothing in a recording is changed.

Places: the visit folder ``<raw>/SUB###/S00n/`` keeps the recordings, the session
journal, the locked ``cuff_log.csv``, ``exceptions.json``, ``session_index.json``
and the backup receipts; ingest outputs, the report and the printable form go to
new folders under ``<interim>/SUB###/S00n/``.

Steps:
1. ``verify``: every recording has its manifest and its hashes match;
2. ``reconcile``: every cuff-log ordinal exists in its recording's decode.json
   with the right code (t0 1, cuff_end 2, phase mark 4), in the named MCU
   session, and no (recording, MCU session, ordinal) is used twice;
3. ``ingest``: ``scripts/device_session.py`` (device_session_v2.json) for every
   recording and every MCU session in its decode.json, calibration and
   zero-cuff runs included; every cuff of the log comes out exactly once;
4. ``index``: ``session_index.json`` from the visit identity and the recordings'
   inventory, so a visit or MCU session without a cuff is indexed too;
5. ``report``: an HTML report and an A4 form (sections A and C) from the same
   locked cuff log;
6. ``backup``: copy the visit folder and its interim folder to a new folder on
   the chosen (encrypted) drive, read every copied file back and compare SHA-256;
   the receipt goes to ``<visit>/backups/``. A visit is closed only after a
   verified backup.
"""

import csv
import hashlib
import html
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

JOURNAL = "session_journal.jsonl"
CUFF_LOG = "cuff_log.csv"
INDEX = "session_index.json"
BACKUPS = "backups"
CODES = {"t0_event_ordinal": 1, "cuff_end_event_ordinal": 2, "phase_mark_event_ordinal": 4}


class FinalizeError(ValueError):
    pass


def stamp(now=None):
    return (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def recordings(visit):
    """Recording folders of the visit (``cal*``, ``meas*``) in name order."""
    from software.session_app.prep import RECORDING

    return sorted((p for p in Path(visit).iterdir()
                   if p.is_dir() and RECORDING.fullmatch(p.name)),
                  key=lambda p: (p.name[:3], int(p.name.lstrip("calmeas") or 0)))


def interim_dir(interim_root, visit):
    visit = Path(visit)
    return Path(interim_root) / visit.parent.name / visit.name


# 1 ----------------------------------------------------------------------------------
INTERRUPTED = "no_manifest"


def verify(visit):
    """{recording name: None, ``INTERRUPTED`` or the integrity problem}. A
    recording without a manifest (the logger stopped abnormally) is kept, listed
    as interrupted and not ingested; any other failure stops the finalizer."""
    from software.device.session_ingest import IngestError, verify_recording

    out = {}
    for rec in recordings(visit):
        if not (rec / "session_manifest.json").exists():
            out[rec.name] = INTERRUPTED
            continue
        try:
            verify_recording(rec)
            out[rec.name] = None
        except (IngestError, OSError, ValueError) as exc:
            out[rec.name] = f"{type(exc).__name__}: {exc}"
    return out


# 2 ----------------------------------------------------------------------------------
def read_rows(cuff_log):
    with open(cuff_log, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def reconcile(visit, rows):
    """Problems of the cuff-log rows against the decode.json of their recordings
    (empty when every ordinal checks out)."""
    decodes, problems, used = {}, [], {}
    for row in rows:
        name = row["recording"]
        if name not in decodes:
            path = Path(visit) / name / "decode.json"
            decodes[name] = (json.loads(path.read_text(encoding="utf-8"))
                             if path.is_file() else None)
        decode = decodes[name]
        where = f"{row['event_id']} ({name})"
        if decode is None:
            problems.append(f"{where}: recording has no decode.json")
            continue
        session = next((s for s in decode["sessions"]
                        if str(s["session_id"]) == row["device_session_id"]), None)
        if session is None:
            problems.append(f"{where}: MCU session {row['device_session_id']} not in "
                            "decode.json")
            continue
        events = {e["event_ordinal"]: e["data"][0] for e in session["events"]}
        for column, code in CODES.items():
            if not row[column]:
                if column == "t0_event_ordinal":
                    problems.append(f"{where}: no t0 ordinal")
                continue
            ordinal = int(row[column])
            if events.get(ordinal) != code:
                problems.append(f"{where}: {column} {ordinal} is not an event of code "
                                f"{code} (found {events.get(ordinal)})")
            key = (name, row["device_session_id"], ordinal)
            if key in used:
                problems.append(f"{where}: ordinal {ordinal} already used by {used[key]}")
            used[key] = row["event_id"]
    return problems


def append_journal(visit, entry):
    """One line appended to the session journal (the app's own journal file)."""
    entry = {"t_utc": datetime.now(timezone.utc).isoformat(), **entry}
    with open(Path(visit) / JOURNAL, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def lock_cuff_log(visit):
    """Journal the SHA-256 of the cuff log after a clean reconcile; returns it.
    Locking the same content again changes nothing; other content after a lock
    needs ``correct_cuff_log`` (old and new hash and the reason in the journal)."""
    path = Path(visit) / CUFF_LOG
    problems = reconcile(visit, read_rows(path))
    if problems:
        raise FinalizeError("; ".join(problems))
    digest, earlier = sha256_file(path), locked_sha(visit)
    if earlier == digest:
        return digest
    if earlier is not None:
        raise FinalizeError("cuff_log.csv changed after it was locked: record the "
                            "correction (correct_cuff_log) with its reason")
    append_journal(visit, {"type": "cuff_log_locked", "sha256": digest})
    return digest


def correct_cuff_log(visit, reason):
    """A hand correction of a locked cuff log (spec 7): journal the old and new
    hash with the reason, then lock the new content."""
    if not str(reason).strip():
        raise FinalizeError("a correction needs its reason")
    path = Path(visit) / CUFF_LOG
    problems = reconcile(visit, read_rows(path))
    if problems:
        raise FinalizeError("; ".join(problems))
    digest = sha256_file(path)
    append_journal(visit, {"type": "cuff_log_corrected", "old_sha256": locked_sha(visit),
                           "new_sha256": digest, "reason": reason})
    append_journal(visit, {"type": "cuff_log_locked", "sha256": digest})
    return digest


def locked_sha(visit):
    """SHA-256 of the cuff log as locked in the journal, or None."""
    path = Path(visit) / JOURNAL
    if not path.is_file():
        return None
    found = None
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if entry.get("type") == "cuff_log_locked":
            found = entry["sha256"]
    return found


# 3 ----------------------------------------------------------------------------------
def runs_of(rec):
    """(index, MCU session id) of every session in a recording's decode.json."""
    decode = json.loads((Path(rec) / "decode.json").read_text(encoding="utf-8"))
    return [(k, s["session_id"]) for k, s in enumerate(decode["sessions"])]


def ingest(visit, interim_root, config_path, now=None):
    """Run device_session for every recording with a verified manifest and every
    MCU session; returns the output folders. The cuff log must be locked."""
    from scripts import device_session

    visit = Path(visit)
    cuff_log = visit / CUFF_LOG
    if locked_sha(visit) != sha256_file(cuff_log):
        raise FinalizeError("cuff_log.csv is not locked (or changed since it was locked)")
    checked = verify(visit)
    broken = {n: p for n, p in checked.items() if p not in (None, INTERRUPTED)}
    if broken:
        raise FinalizeError(f"recordings fail their integrity check: {broken}")
    base = interim_dir(interim_root, visit) / f"ingest_{stamp(now)}"
    outs = []
    for name, problem in checked.items():
        if problem is not None:
            continue
        rec = visit / name
        for k, _ in runs_of(rec):
            out = base / f"{name}_s{k}"
            device_session.run(rec, cuff_log, config_path, out, session_index=k)
            outs.append(out)
    seen = {}
    for out in outs:
        for row in read_rows(out / "cuff_features.csv"):
            if row["event_id"] in seen:
                raise FinalizeError(f"{row['event_id']} comes out of {seen[row['event_id']]} "
                                    f"and {out.name}")
            seen[row["event_id"]] = out.name
    wanted = {r["event_id"] for r in read_rows(cuff_log)}
    if set(seen) != wanted:
        raise FinalizeError(f"cuffs not ingested: {sorted(wanted - set(seen))}")
    return outs


# 4 ----------------------------------------------------------------------------------
def index(visit, outs):
    """Write ``session_index.json`` (new file) for the visit."""
    from software.device.session_index import build_session_index

    visit = Path(visit)
    info = json.loads((visit / "visit.json").read_text(encoding="utf-8"))
    cuff_log = visit / CUFF_LOG
    ingests = []
    for out in outs:
        table = Path(out) / "cuff_features.csv"
        ingests.append({"provenance": json.loads((Path(out) / "provenance.json").read_text(
            encoding="utf-8")), "rows": read_rows(table), "table_sha256": sha256_file(table)})
    checked = verify(visit)
    broken = {n: p for n, p in checked.items() if p not in (None, INTERRUPTED)}
    if broken:
        raise FinalizeError(f"recordings fail their integrity check: {broken}")
    good = [visit / n for n, p in checked.items() if p is None]
    expected = [(rec.name, k) for rec in good for k, _ in runs_of(rec)]
    sources = {json.loads((rec / "session_metadata.json").read_text(
        encoding="utf-8"))["source_type"] for rec in good}
    if len(sources) != 1:
        raise FinalizeError(f"recordings of one visit with sources {sorted(sources)}")
    result = build_session_index([r["event_id"] for r in read_rows(cuff_log)],
                                 sha256_file(cuff_log), ingests,
                                 # As the feature table writes them (null -> "").
                                 identity=(info["subject_id"] or "", info["session_id"] or "",
                                           sources.pop()),
                                 expected_runs=expected)
    result["created_utc"] = datetime.now(timezone.utc).isoformat()
    result["ingest_dirs"] = [str(Path(o)) for o in outs]
    result["interrupted_recordings"] = sorted(n for n, p in checked.items()
                                              if p == INTERRUPTED)
    with open(visit / INDEX, "x", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, sort_keys=True)
        handle.write("\n")
    return result


# 5 ----------------------------------------------------------------------------------
def _journal_entries(visit):
    path = Path(visit) / JOURNAL
    out = []
    for line in path.read_text(encoding="utf-8").splitlines() if path.is_file() else []:
        try:
            out.append(json.loads(line))
        except ValueError:
            out.append({"type": "unreadable_line"})
    return out


def _table(headers, rows):
    head = "".join(f"<th>{html.escape(str(h))}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{html.escape('' if v is None else str(v))}</td>"
                                    for v in row) + "</tr>" for row in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


STYLE = ("<style>body{font-family:Segoe UI,Arial,sans-serif;margin:16px;color:#111}"
         "table{border-collapse:collapse;margin:8px 0}th,td{border:1px solid #999;"
         "padding:3px 6px;font-size:12px;text-align:left}h1{font-size:20px}h2{font-size:16px;"
         "margin-top:18px}.sign{margin-top:28px}@page{size:A4;margin:14mm}</style>")


def report(visit, interim_root, outs, now=None):
    """Write ``report.html`` and ``form_A4.html`` to a new folder; returns it."""
    visit = Path(visit)
    info = json.loads((visit / "visit.json").read_text(encoding="utf-8"))
    rows = read_rows(visit / CUFF_LOG)
    entries = _journal_entries(visit)
    folder = interim_dir(interim_root, visit) / f"report_{stamp(now)}"
    folder.mkdir(parents=True)
    features = []
    for out in outs:
        for r in read_rows(Path(out) / "cuff_features.csv"):
            features.append((Path(out).name, r))
    summaries = []
    for out in outs:
        path = Path(out) / "session_summary.json"
        if path.is_file():
            s = json.loads(path.read_text(encoding="utf-8"))
            summaries.append((Path(out).name, s.get("duration_s"),
                              s.get("packets_missing_total"), ", ".join(
                                  sorted(map(str, s.get("flags") or [])))[:300]))
    attempts = [e for e in entries if e.get("type") in ("attempt_opened", "labelled",
                                                        "attempt_aborted", "visit_stopped",
                                                        "deviation", "stop_reason")]
    parts = [STYLE, f"<h1>Báo cáo buổi đo {info['subject_id']} {info['session_id']}</h1>",
             f"<p>Tạo lúc {datetime.now(timezone.utc).isoformat()} — cuff_log SHA-256 "
             f"{sha256_file(visit / CUFF_LOG)}</p>",
             "<h2>Tóm tắt theo lượt ingest</h2>",
             _table(("Lượt ingest", "Thời lượng (s)", "Gói mất", "Cờ"), summaries),
             "<h2>Lượt cuff</h2>",
             _table(("Lượt", "Pha", "Trạng thái", "SBP", "DBP", "safety_stop", "Đo lại của",
                     "Lý do đo lại"),
                    [(r["event_id"], r["phase"], r["status"], r["sbp_mmhg"], r["dbp_mmhg"],
                      r["safety_stop"], r["repeat_of_event_id"], r["repeat_reason"])
                     for r in rows]),
             "<h2>Tính được và cờ (chỉ mô tả, không loại khỏi phân tích chính)</h2>",
             _table(("Lượt ingest", "Lượt", "Cờ"),
                    [(name, r.get("event_id"), r.get("flags")) for name, r in features]),
             "<h2>Nhật ký thao tác chính</h2>",
             _table(("Loại", "Lượt", "Chi tiết"),
                    [(e.get("type"), e.get("key"), json.dumps(
                        {k: v for k, v in e.items() if k not in ("type", "key")},
                        ensure_ascii=False)[:200]) for e in attempts])]
    (folder / "report.html").write_text("\n".join(parts), encoding="utf-8")
    form = form_html(info, entries, rows)
    (folder / "form_A4.html").write_text(form, encoding="utf-8")
    return folder


def form_html(info, entries, rows):
    """The paper form (session record form sections A and C), filled for signing."""
    start = next((e for e in entries if e.get("type") == "preparation"), {})
    a = [("Mã người tham gia", info["subject_id"]), ("Buổi", info["session_id"]),
         ("Ngày tạo buổi (UTC)", info.get("created_utc")),
         ("Người vận hành (mã)", start.get("operator")),
         ("Người theo dõi (mã)", start.get("monitor")),
         ("Nhiệt độ phòng (°C)", start.get("room_temp_c")),
         ("Mã bo", start.get("board")), ("Firmware", start.get("firmware")),
         ("Config ứng dụng", start.get("config_version"))]
    c = [(r["event_id"], r["phase"], r["status"], r["sbp_mmhg"], r["dbp_mmhg"],
          r["pulse_rate_bpm"], r["repeat_of_event_id"], r["repeat_reason"],
          r["safety_stop"], r["note"]) for r in rows]
    screening = [(e.get("key"), e.get("status"), e.get("sbp"), e.get("dbp"))
                 for e in entries if e.get("type") == "labelled"
                 and str(e.get("key", "")).startswith("SCR")]
    return "\n".join([
        STYLE, f"<h1>Phiếu ghi buổi đo — {info['subject_id']} {info['session_id']}</h1>",
        "<h2>A. Thông tin buổi</h2>", _table(("Mục", "Giá trị"), a),
        "<h2>C. Các lượt đo</h2>",
        _table(("Lượt", "Pha", "Trạng thái", "SBP", "DBP", "Mạch", "Đo lại của", "Lý do",
                "Dừng an toàn", "Ghi chú"), c),
        "<p>Đo hai tay khi sàng lọc:</p>",
        _table(("Lượt", "Trạng thái", "SBP", "DBP"), screening),
        "<p>Sửa tay trên giấy phải nhập lại vào ứng dụng kèm lý do.</p>",
        "<div class='sign'>Người vận hành: ____________________ &nbsp;&nbsp; "
        "Người theo dõi: ____________________ &nbsp;&nbsp; Ngày: __________</div>"])


# 6 ----------------------------------------------------------------------------------
def _files(root):
    return sorted(p for p in Path(root).rglob("*") if p.is_file() and not p.is_symlink())


def backup(visit, interim_root, destination, now=None):
    """Copy the visit folder (without earlier receipts) and its interim folder to
    ``<destination>/<SUB>_<S>_<stamp>/{raw,interim}``, read every copy back and
    compare SHA-256; write the receipt to ``<visit>/backups/``. Returns it."""
    visit, destination = Path(visit), Path(destination)
    if not destination.is_dir():
        raise FinalizeError(f"{destination} is not a folder")
    when = stamp(now)
    target = destination / f"{visit.parent.name}_{visit.name}_{when}"
    target.mkdir()
    pairs = []
    for root, sub in ((visit, "raw"), (interim_dir(interim_root, visit), "interim")):
        if not root.is_dir():
            continue
        for path in _files(root):
            rel = path.relative_to(root)
            if sub == "raw" and rel.parts[0] == BACKUPS:
                continue
            pairs.append((path, target / sub / rel, f"{sub}/{rel.as_posix()}"))
    files, bad = {}, []
    for src, dst, rel in pairs:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        original, copy = sha256_file(src), sha256_file(dst)
        files[rel] = original
        if original != copy:
            bad.append(rel)
    receipt = {"version": "session-app-backup-v1", "created_utc": datetime.now(
        timezone.utc).isoformat(), "destination": str(target), "files": files,
        "verified": not bad, "mismatched": bad}
    (visit / BACKUPS).mkdir(exist_ok=True)
    # The same receipt beside the copy: an import on another machine checks every
    # file against it (sessions.import_visit).
    for where in (visit / BACKUPS / f"{when}.json", target / "receipt.json"):
        with open(where, "x", encoding="utf-8") as handle:
            json.dump(receipt, handle, indent=2)
            handle.write("\n")
    if bad:
        raise FinalizeError(f"backup copies differ: {bad}")
    return receipt


def status(visit, interim_root=None):
    """Acquisition, ingest and backup state of a visit, shown apart."""
    visit = Path(visit)
    receipts = [json.loads(p.read_text(encoding="utf-8"))
                for p in sorted((visit / BACKUPS).glob("*.json"))] if (
        visit / BACKUPS).is_dir() else []
    verified = [r for r in receipts if r.get("verified")]
    log, index = visit / CUFF_LOG, visit / INDEX
    # Closed only when a verified backup holds the current index (taken after the
    # ingest and the report, not before).
    current = sha256_file(index) if index.is_file() else None
    closed = current is not None and any(r["files"].get(f"raw/{INDEX}") == current
                                         for r in verified)
    return {"recordings": verify(visit), "cuff_log": log.is_file(),
            "cuff_log_locked": log.is_file() and locked_sha(visit) == sha256_file(log),
            "indexed": index.is_file(), "backed_up": bool(verified), "closed": closed}
