"""After a study session: one headless finalizer (spec section 8, decided
2026-11-27; steps and places decided 2026-11-29). The app calls it; so can
``scripts/finalize_session.py``. Every step writes new files only and can be run
again; nothing in a recording is changed.

Places: the visit folder ``<raw>/SUB###/S00n/`` keeps the recordings, the session
journal, the locked ``cuff_log.csv``, ``exceptions.json``, the session indexes and
the backup receipts; ingest outputs, the report and the printable form go to new
folders under ``<interim>/SUB###/S00n/``.

Before the steps, when needed (decided 2026-12-23, spec 10.3):
- ``rebuild``: the app died before it wrote ``cuff_log.csv``, or the file was lost or
  damaged later; it comes from the journal alone, with what the paper form says of an
  attempt left open;
- ``declare_interrupted``: a recording has no manifest because its logger was killed
  or the computer went down. Its cuffs stay in the log with their labels; its signal
  is not used;
- ``correct_cuff_log``: one or more values of the log changed, each with its old and
  new value, the reason, the code of who corrects and that of a second person who
  compared it with the paper form. The journal holds the text of every version, so a
  change made outside the app is seen and refused until it is recorded; it also says
  whether an ingest of the visit had started by then and which labels now come from
  another attempt. Then steps 2 to 6 run again: a new ingest folder, a new index
  revision.

Steps:
1. ``verify``: every recording has its manifest and its hashes match;
2. ``reconcile``: every cuff-log ordinal exists in its recording's decode.json
   with the right code (t0 1, cuff_end 2, phase mark 4), in the named MCU
   session, no (recording, MCU session, ordinal) is used twice, none is an event that
   the app withdrew or gave to something else during the visit, and the events follow the
   order of the attempts;
3. ``ingest``: ``scripts/device_session.py`` (device_session_v2.json) for every
   recording and every MCU session in its decode.json, calibration and
   zero-cuff runs included, and a label-only table for the cuffs of an interrupted
   recording; every cuff of the log comes out exactly once;
4. ``index``: ``session_index.json`` (then ``session_index_2.json``, ...) from the
   visit identity and the recordings' inventory, so a visit or MCU session without a
   cuff is indexed too;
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
import io
import json
import re
import shutil
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from software.device.session_index import (
    CUFF_LOG,
    JOURNAL,
    SessionIndexError,
    check_visit_folder,
    corrections,
    current_index,
    index_name,
    index_revision,
    journal_lines,
    label_changes,
    led_locks,
    locked_sha,
    read_journal,
    recordings,
    slots_pressed,
    without_manifest,
)

BACKUPS = "backups"
EXCEPTIONS = "exceptions.json"
CODES = {"t0_event_ordinal": 1, "cuff_end_event_ordinal": 2, "phase_mark_event_ordinal": 4}
# What a correction may change: what was read or typed on one row (event links
# included), and the values of the whole visit (event_id "*"). The attempts, their
# phases and repeat links come from the visit rules and are never edited.
ROW_COLUMNS = ("status", "sbp_mmhg", "dbp_mmhg", "pulse_rate_bpm", "note",
               "device_session_id", *CODES)
VISIT_COLUMNS = ("pilot", "led_readjusted")
PARTICIPANT = "participant."       # visit value of a participant field, session 1
# A logger may still be decoding raw.bin (no file grows then): a recording counts as
# interrupted only this long after its last write.
IDLE_S = 600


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


def interim_dir(interim_root, visit):
    visit = Path(visit)
    return Path(interim_root) / visit.parent.name / visit.name


# 1 ----------------------------------------------------------------------------------
INTERRUPTED = "no_manifest"


def verify(visit):
    """{recording name: None, ``INTERRUPTED`` or the integrity problem}. A
    recording without a readable manifest (the logger stopped abnormally) is kept,
    listed as interrupted and not ingested; any other failure stops the finalizer."""
    from software.device.session_ingest import IngestError, verify_recording

    out, open_ended = {}, without_manifest(visit)
    for rec in recordings(visit):
        if rec.name in open_ended:
            out[rec.name] = INTERRUPTED
            continue
        try:
            verify_recording(rec)
            out[rec.name] = None
        except (IngestError, OSError, ValueError) as exc:
            out[rec.name] = f"{type(exc).__name__}: {exc}"
    return out


def interrupted(visit):
    """The recordings without a manifest that the journal declares interrupted."""
    declared = {e["recording"] for e in read_journal(visit)
                if e.get("type") == "recording_interrupted"}
    return [name for name in without_manifest(visit) if name in declared]


def declare_interrupted(visit, recording, reason, by, idle_s=IDLE_S):
    """Journal that ``recording`` ended without a manifest and will not get one.
    Its bytes are kept. Refused while its logger may still be closing it."""
    visit = Path(visit)
    _signed(reason, by)
    if recording not in without_manifest(visit):
        raise FinalizeError(f"{recording} is not a recording without a manifest")
    if not (visit / recording / "session_metadata.json").is_file():
        raise FinalizeError(f"{recording} has no session_metadata.json")
    files = [*(visit / recording).iterdir(), visit / f"logger_console_{recording}.txt"]
    idle = time.time() - max(p.stat().st_mtime for p in files if p.is_file())
    if idle < idle_s:
        raise FinalizeError(f"{recording} was written {idle:.0f} s ago and its logger may "
                            f"still be closing it: wait until {idle_s} s have passed")
    return append_journal(visit, {"type": "recording_interrupted", "recording": recording,
                                  "reason": reason, "by": by})


def recording_start_utc(visit, recording):
    """When a recording began, from the visit clock of the journal (its zero is the
    creation of visit.json, to within a second)."""
    info = json.loads((Path(visit) / "visit.json").read_text(encoding="utf-8"))
    for e in read_journal(visit):
        if e.get("type") == "recording_started" and e.get("recording") == recording:
            return (datetime.fromisoformat(info["created_utc"])
                    + timedelta(seconds=e["t_s"])).isoformat()
    raise FinalizeError(f"the session journal does not say when {recording} began")


# 2 ----------------------------------------------------------------------------------
def read_rows(cuff_log):
    with open(cuff_log, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def cuff_log_text(rows):
    """The canonical text of a cuff log: cuff-log-v2, LF, UTF-8."""
    from software.device.session_ingest import CUFF_COLUMNS_V2

    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=CUFF_COLUMNS_V2, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def text_sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def write_outputs(folder, ledger, text=None):
    """``cuff_log.csv`` (``text``, or the rows of the visit rules) and
    ``exceptions.json`` of a visit. A file already there with other content, cut by a
    crash or edited, is kept under another name. Returns the fields of the
    ``outputs_written`` journal line, the text of the log among them: from then on that
    text is the log, so an attempt still open is refused."""
    if text is None:
        left = ledger.open_attempt
        if left is not None:
            raise FinalizeError(f"attempt {left.key} must be closed before the visit ends")
        text = cuff_log_text(ledger.cuff_log_rows())
    for name, content in ((CUFF_LOG, text), (EXCEPTIONS, json.dumps(
            ledger.exceptions(), indent=2, ensure_ascii=False))):
        path, data = Path(folder) / name, content.encode("utf-8")
        if path.exists():
            if path.read_bytes() == data:
                continue
            path.rename(path.with_name(f"{name}.{stamp()}.old"))
        with open(path, "xb") as handle:
            handle.write(data)
    return {"cuff_rows": len(_parse(text)), "sha256": text_sha(text), "text": text}


def paper_answer(text):
    """What the paper form has for an attempt, as typed: ``120/80 66`` (SBP/DBP and
    pulse, the pulse optional), ``no_result`` or ``device_error``."""
    text = str(text).strip()
    if text in ("no_result", "device_error"):
        return {"status": text}
    match = re.fullmatch(r"(\d{2,3})\s*/\s*(\d{2,3})(?:\s+(\d{2,3}))?", text)
    if not match:
        raise FinalizeError(f"cannot read {text!r}: type 120/80 66, no_result or device_error")
    sbp, dbp, pulse = (None if v is None else int(v) for v in match.groups())
    return {"status": "valid", "sbp": sbp, "dbp": dbp, "pulse": pulse}


def left_open(visit, config):
    """The attempt that was open when the app died, or None."""
    from software.session_app.visit import Visit

    return Visit.from_journal(read_journal(visit), config).open_attempt


def rebuild(visit, config, paper=None, by=None):
    """Make the outputs of the visit what its journal says (``write_outputs``): the
    last journaled text of the cuff log, or, when the app died before it wrote one,
    the visit rules replayed on the journal. When an attempt was still open then,
    ``paper`` says what the paper form has for it: ``{"status", "sbp", "dbp",
    "pulse", "note"}``, or ``{"abort": reason, "inflated": bool}`` when it has no
    result; ``by`` is the code of who read the form. Those lines join the journal
    first, marked ``paper_form``."""
    from software.session_app.visit import Visit

    visit, entries = Path(visit), read_journal(visit)
    ledger, known, path = Visit.from_journal(entries, config), journaled_text(visit), \
        visit / CUFF_LOG
    if known is not None and path.is_file() and path.read_bytes() == known.encode("utf-8"):
        raise FinalizeError("cuff_log.csv is what the session journal says: nothing to "
                            "rebuild")
    left = ledger.open_attempt if known is None else None
    if left is not None:
        if paper is None:
            raise FinalizeError(f"{left.key} ({left.phase}) was still open when the app "
                                "stopped: say what the paper form has for it")
        _signed("paper form", by)
        now = max(e["t_s"] for e in entries if e.get("t_s") is not None)
        if "abort" in paper:
            ledger.abort(now, paper["abort"], paper["inflated"])
        else:
            ledger.label(now=now, confirm=True, deviation_reason=(
                "the app stopped during this attempt" if left.needs_deviation_reason
                else None), **paper)
        for entry in ledger.journal[len(entries):]:
            append_journal(visit, {**entry, "paper_form": by})
    elif paper is not None:
        raise FinalizeError("no attempt was open when the app stopped")
    fields = write_outputs(visit, ledger, known)
    return append_journal(visit, {"type": "outputs_written", "rebuilt": True, **fields})


def _decode(rec):
    """``decode.json`` of a recording, or None when there is none or a power cut left
    it unreadable (that of a whole recording is checked by ``verify``)."""
    try:
        return json.loads((Path(rec) / "decode.json").read_bytes())
    except (OSError, ValueError):
        return None


def _given_live(visit):
    """{(recording, MCU session, ordinal): what the app gave the event to during the
    visit}: the key of an attempt for a t0 or a cuff end, the kind of a mark, None for a
    t0 that was withdrawn ("t0 nhầm") or refused. An event it gave to nothing is not
    there: a button pressed twice, say, which a correction may use."""
    out, t0 = {}, {}
    for e in read_journal(visit):
        kind = e.get("type")
        if kind == "false_t0":
            out[t0[e["key"]]] = None
        elif kind in ("t0", "cuff_end", "mark_event", "t0_after_stop", "t0_after_restart",
                      "t0_after_result"):
            event = (e["recording"], str(e["device_session_id"]), e["ordinal"])
            out[event] = {"t0": e.get("key"), "cuff_end": e.get("key"),
                          "mark_event": e.get("kind")}.get(kind)
            if kind == "t0":
                t0[e["key"]] = event
    return out


def reconcile(visit, rows):
    """Problems of the cuff-log rows against the decode.json of their recordings and
    against what the app made of the same events during the visit (empty when every
    ordinal checks out). A recording declared interrupted has no usable decode.json:
    there the code and the MCU session of an event are not checked."""
    lost, given = interrupted(visit), _given_live(visit)
    decodes, problems, used = {}, [], {}
    for row in rows:
        name = row["recording"]
        if name not in decodes:
            decodes[name] = None if name in lost else _decode(Path(visit) / name)
        decode = decodes[name]
        where = f"{row['event_id']} ({name})"
        events = None
        if name not in lost:
            if decode is None:
                problems.append(f"{where}: recording has no readable decode.json (declare "
                                "it interrupted if its logger was killed)")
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
            if events is not None and events.get(ordinal) != code:
                problems.append(f"{where}: {column} {ordinal} is not an event of code "
                                f"{code} (found {events.get(ordinal)})")
            key = (name, row["device_session_id"], ordinal)
            if key in used:
                problems.append(f"{where}: ordinal {ordinal} already used by {used[key]}")
            used[key] = row["event_id"]
            # A row of the log cannot show this: an attempt that was cancelled has none,
            # and a packet of code 4 does not say which button sent it (2026-12-24).
            owner = f"phase_{row['phase']}" if code == 4 else row["event_id"]
            if given.get(key, owner) != owner:
                problems.append(f"{where}: {column} {ordinal} was " + (
                    "withdrawn or refused" if given[key] is None
                    else f"given to {given[key]}") + " during the visit")
    return problems or _order_problems(visit, rows, decodes)


def _order_problems(visit, rows, decodes):
    """The log lists the attempts as they took place, so their events follow in that order:
    two attempts with their events swapped pass every other check, and each reading would
    get the signal of the other (added 2026-12-23). Within one MCU session a t0 comes after
    the cuff end of the attempt before, a phase mark after the t0 before it and before its
    own t0, a cuff end after its own t0. The recordings, and the MCU sessions of one
    (decode.json order; for an interrupted recording, as they first appear), never go
    back."""
    names, problems, before = [r.name for r in recordings(visit)], [], None
    sessions = {name: [str(s["session_id"]) for s in decode["sessions"]] if decode else []
                for name, decode in decodes.items()}
    for row in rows:
        name, sid = row["recording"], row["device_session_id"]
        order = sessions[name]
        if sid not in order:
            order.append(sid)
        place = (names.index(name), order.index(sid))
        t0, end, mark = (int(row[c]) if row[c] else None for c in CODES)
        last_t0 = last_end = -1
        if before is not None and before[0] == place:
            last_t0, last_end = before[1], before[2]
        if ((before is not None and place < before[0]) or t0 <= last_end
                or not last_t0 < (t0 if mark is None else mark) <= t0
                or (end is not None and end <= t0)):
            problems.append(f"{row['event_id']} ({name}): its events do not follow the "
                            "order of the attempts")
        before = (place, t0, t0 if end is None else end)
    return problems


def append_journal(visit, entry):
    """One line appended to the session journal (the app's own journal file). When
    the app died while writing its last line, a ``journal_reopened`` line comes
    first, so that the broken one is known for what it is (``read_journal``)."""
    path = Path(visit) / JOURNAL
    read_journal(visit)                # any other damage stops here
    now = {"t_utc": datetime.now(timezone.utc).isoformat()}
    lines, before = [{**now, **entry}], journal_lines(visit)
    unfinished = path.is_file() and path.read_bytes()[-1:] not in (b"", b"\n")
    if unfinished or (before and before[-1][1] is None):
        lines.insert(0, {**now, "type": "journal_reopened"})
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(("\n" if unfinished else "")
                     + "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in lines))
    return lines[-1]


def _signed(reason, by):
    if not str(reason or "").strip():
        raise FinalizeError("a reason is needed")
    if not str(by or "").strip():
        raise FinalizeError("the code of the person who records this is needed")


def journaled_text(visit):
    """The cuff log as the journal last recorded it, or None (a log written before
    the journal kept its text)."""
    found = [e["text"] for e in read_journal(visit) if "text" in e and e.get("type") in (
        "outputs_written", "cuff_log_corrected", "cuff_log_locked")]
    return found[-1] if found else None


def _trusted_text(visit):
    """``journaled_text``, refused when the app died before it wrote one: a cuff log cut
    by the crash can look whole and miss attempts."""
    known = journaled_text(visit)
    if known is None and any(e.get("type") == "visit_created" for e in read_journal(visit)):
        raise FinalizeError("the app stopped before it wrote cuff_log.csv: rebuild it from "
                            "the journal first")
    return known


def lock_cuff_log(visit):
    """Journal the SHA-256 and the text of the cuff log after a clean reconcile;
    returns the hash. Locking the same content again changes nothing. Content that
    is not what the journal last recorded is refused: ``correct_cuff_log`` records
    a change with its reason."""
    path = Path(visit) / CUFF_LOG
    known = _trusted_text(visit)
    digest = sha256_file(path)
    if known is not None and text_sha(known) != digest:
        raise FinalizeError("cuff_log.csv was changed outside the app: record the change "
                            "with its reason, or rebuild the file from the journal")
    problems = reconcile(visit, read_rows(path))
    if problems:
        raise FinalizeError("; ".join(problems))
    if locked_sha(visit) != digest:
        append_journal(visit, {"type": "cuff_log_locked", "sha256": digest,
                               "text": path.read_bytes().decode("utf-8")})
    return digest


def visit_facts(visit):
    """What the session index says of the visit besides its cuffs: pilot, the
    participant fields and the inter-arm result (session 1), after corrections, and the
    scheduled cuffs that were pressed."""
    from software.session_app.prep import VISIT_FILE

    info = json.loads((Path(visit) / VISIT_FILE).read_text(encoding="utf-8"))
    facts = {"pilot": info.get("pilot"), "participant": info.get("participant")}
    for c in corrections(visit):
        if c["event_id"] == "*" and c["column"] == "pilot":
            facts["pilot"] = c["new"] == "1"
        elif c["event_id"] == "*" and c["column"].startswith(PARTICIPANT):
            name = c["column"][len(PARTICIPANT):]
            facts["participant"] = {**facts["participant"], name: c["new"]}
    entries = read_journal(visit)
    # The comparison is journaled before the label it follows from: after a power cut
    # between the two it may be of a reading that was never saved.
    saved = {e["arm"]: [e["sbp"], e["dbp"]] for e in entries if e.get("type") == "labelled"
             and e.get("arm") is not None and e["status"] == "valid"}
    arms = [e for e in entries if e.get("type") == "interarm"
            and {"right": e["right"], "left": e["left"]} == saved]
    skipped = [e["reason"] for e in entries if e.get("type") == "left_arm_skipped"]
    facts["interarm"] = {k: arms[-1][k] for k in ("right", "left", "sbp_difference_mmhg",
                                                  "interarm_diff")} if arms else None
    facts["left_arm_skipped"] = skipped[-1] if skipped else None
    facts["slots_pressed"] = slots_pressed(visit)
    return facts


def labels_from(rows):
    """{original attempt: the attempt that labels its slot} of a cuff log, None for no
    valid one: the first valid attempt in time (SAP v1 section 2)."""
    slot, chosen = {}, {}
    for row in rows:
        key = row["event_id"]
        slot[key] = first = slot.get(row["repeat_of_event_id"], key)
        if chosen.setdefault(first) is None and row["status"] == "valid":
            chosen[first] = key
    return chosen


def correct_cuff_log(visit, reason, by, checked_by, changes=None, config=None):
    """Change values of the cuff log (spec 7 and 10.3) and lock the result.

    ``changes``: dicts with ``event_id``, ``column`` (``ROW_COLUMNS``) and ``new``;
    ``event_id`` "*" for a value of the whole visit (``VISIT_COLUMNS``, or
    ``participant.<field>`` in session 1, checked against ``config``). Without
    ``changes`` the file was edited by hand and the differences from the journaled
    text are the changes. The whole new log must pass the checks of the ingest and
    ``reconcile``. The journal gets every old and new value, the reason, the code ``by``,
    the code ``checked_by`` of the second person who compared the change with the paper
    form, whether an ingest had started by then (``after_ingest``: its tables may have
    been read, with an index or without one), the index revision there was, the slots
    whose label now comes from another attempt and the new text, then the lock. Returns
    the new hash."""
    from software.device.session_ingest import read_cuff_log
    from software.session_app.prep import decimal, whole

    visit, path = Path(visit), Path(visit) / CUFF_LOG
    _signed(reason, by)
    second = str(checked_by or "").strip()
    if second.casefold() in ("", str(by).strip().casefold()):
        raise FinalizeError("a second person must compare the change with the paper form: "
                            "their code is needed")
    known = _trusted_text(visit)
    text = path.read_bytes().decode("utf-8")
    if changes is None:
        if known is None:
            raise FinalizeError("the journal has no earlier text of cuff_log.csv to compare "
                                "with")
        rows, edited = _parse(known), _parse(text)
        if [list(r) for r in rows] != [list(r) for r in edited] or \
                [r["event_id"] for r in rows] != [r["event_id"] for r in edited]:
            raise FinalizeError("the edited file has other rows or columns than the journaled "
                                "one: attempts are never added, removed or reordered")
        listed = [{"event_id": r["event_id"], "column": c, "new": n[c]}
                  for r, n in zip(rows, edited) for c in r if r[c] != n[c]]
        # A visit value is the same on every row: one change, not one per row.
        same = {c["column"]: c["new"] for c in listed if c["column"] in VISIT_COLUMNS}
        changes = [c for c in listed if c["column"] not in VISIT_COLUMNS] + [
            {"event_id": "*", "column": k, "new": v} for k, v in same.items()]
    else:
        if known is not None and known != text:
            raise FinalizeError("cuff_log.csv was changed outside the app: record the change "
                                "with its reason, or rebuild the file from the journal")
        rows, edited = _parse(text), None
    facts, done, labels = visit_facts(visit), [], labels_from(rows)
    for change in changes:
        event, column, value = (change[k] for k in ("event_id", "column", "new"))
        if event == "*" and column.startswith(PARTICIPANT):
            if column.endswith(("_years", "_cm")):   # typed as text
                value = decimal(value, column)
                value = whole(value) if column.endswith("_years") else value
            old = _participant_value(facts, column[len(PARTICIPANT):], value, config)
        elif event == "*" and column in VISIT_COLUMNS:
            value = str(value)
            if value not in ("0", "1"):
                raise FinalizeError(f"{column} is 0 or 1")
            old = rows[0][column] if rows else None
            if column == "pilot" and old is None:
                old = {True: "1", False: "0"}.get(facts["pilot"])
            for row in rows:
                row[column] = value
        elif column in ROW_COLUMNS and any(r["event_id"] == event for r in rows):
            value = str(value)
            row = next(r for r in rows if r["event_id"] == event)
            old, row[column] = row[column], value
        else:
            raise FinalizeError(f"{column} of {event} cannot be corrected here")
        if old != value:
            done.append({"event_id": event, "column": column, "old": old, "new": value})
    if edited is not None and rows != edited:
        raise FinalizeError(f"{', '.join(VISIT_COLUMNS)} must be the same on every row")
    new_text = cuff_log_text(rows)
    if not done:
        if new_text != text:           # rewritten by another program, no value changed
            path.write_bytes(new_text.encode("utf-8"))
        return lock_cuff_log(visit)
    trial = path.with_name(CUFF_LOG + ".new")
    trial.write_bytes(new_text.encode("utf-8"))
    try:
        for name in sorted({r["recording"] for r in rows}):
            read_cuff_log(trial, name)
        problems = reconcile(visit, rows)
        if problems:
            raise FinalizeError("; ".join(problems))
        trial.replace(path)
    finally:
        trial.unlink(missing_ok=True)
    digest, newest, now = sha256_file(path), current_index(visit), labels_from(rows)
    append_journal(visit, {
        "type": "cuff_log_corrected", "old_sha256": text_sha(known or text),
        "new_sha256": digest, "reason": reason, "by": by, "checked_by": second,
        "after_ingest": newest is not None or any(
            e.get("type") == "ingest_started" for e in read_journal(visit)),
        "index_revision": None if newest is None else index_revision(newest),
        "changes": done, "label_changes": [{"slot": k, "old": labels[k], "new": now[k]}
                                           for k in labels if labels[k] != now[k]],
        "text": new_text})
    append_journal(visit, {"type": "cuff_log_locked", "sha256": digest, "text": new_text})
    return digest


def _parse(text):
    return list(csv.DictReader(io.StringIO(text, newline="")))


def _participant_value(facts, name, value, config):
    """The old value of a participant field; the new one must pass the checks of the
    preparation screen."""
    from software.session_app import prep

    record = facts["participant"]
    if record is None or name not in record:
        raise FinalizeError(f"this visit has no participant field {name!r}")
    facts["participant"] = prep.participant_record(config, {**record, name: value})
    return record[name]


# 3 ----------------------------------------------------------------------------------
def runs_of(rec):
    """(index, MCU session id) of every session in a recording's decode.json."""
    decode = json.loads((Path(rec) / "decode.json").read_text(encoding="utf-8"))
    return [(k, s["session_id"]) for k, s in enumerate(decode["sessions"])]


def ingest(visit, interim_root, config_path, now=None):
    """Run device_session for every recording with a verified manifest and every
    MCU session, and a label-only table for each interrupted recording with a cuff;
    returns the output folders. The cuff log must be locked. The journal says that an
    ingest starts before its first table is written: from then on the features can be
    read, so a later correction is one made after an ingest (SAP v1 section 2)."""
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
    append_journal(visit, {"type": "ingest_started", "folder": base.name})
    outs, with_cuff = [], {r["recording"] for r in read_rows(cuff_log)}
    for name, problem in checked.items():
        rec = visit / name
        if problem is not None:
            if name in with_cuff:
                out = base / f"{name}_interrupted"
                device_session.run_interrupted(rec, cuff_log, config_path, out,
                                               recording_start_utc(visit, name))
                outs.append(out)
            continue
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
    """Write the session index of the visit: ``session_index.json``, or the next
    revision beside the earlier ones, which stay. A visit stopped before its first
    recording (at the screening, say) is indexed too: it took place."""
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
    with_cuff = {r["recording"] for r in read_rows(cuff_log)}
    expected = [(n, k) for n, p in checked.items() if p is None
                for k, _ in runs_of(visit / n)] + [
        (n, None) for n in interrupted(visit) if n in with_cuff]
    sources = {json.loads((visit / n / "session_metadata.json").read_text(
        encoding="utf-8"))["source_type"] for n in checked
        if (visit / n / "session_metadata.json").is_file()} or {"DEVICE"}
    if len(sources) != 1:
        raise FinalizeError(f"recordings of one visit with sources {sorted(sources)}")
    result = build_session_index([r["event_id"] for r in read_rows(cuff_log)],
                                 sha256_file(cuff_log), ingests,
                                 # As the feature table writes them (null -> "").
                                 identity=(info["subject_id"] or "", info["session_id"] or "",
                                           sources.pop()),
                                 expected_runs=expected, facts={
                                     **visit_facts(visit), "led_locks": led_locks(visit),
                                     "corrections": corrections(visit),
                                     "label_changes": label_changes(visit),
                                     "interrupted_recordings": without_manifest(visit)})
    before = current_index(visit)
    result["revision"] = 1 if before is None else index_revision(before) + 1
    result["replaces"] = None if before is None else {"file": before.name,
                                                      "sha256": sha256_file(before)}
    result["created_utc"] = datetime.now(timezone.utc).isoformat()
    result["ingest_dirs"] = [str(Path(o)) for o in outs]
    with open(visit / index_name(result["revision"]), "x", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, sort_keys=True, ensure_ascii=False)
        handle.write("\n")
    return result


# 5 ----------------------------------------------------------------------------------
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
    entries = read_journal(visit)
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
             "<h2>Sửa sau buổi</h2>",
             _table(("Lượt", "Cột", "Giá trị cũ", "Giá trị mới", "Lý do", "Người sửa (mã)",
                     "Người đối chiếu phiếu (mã)"),
                    [[c[k] for k in ("event_id", "column", "old", "new", "reason", "by",
                                     "checked_by")] for c in corrections(visit)]),
             "<p>Vị trí đổi lượt được chọn làm nhãn: " + html.escape("; ".join(
                 f"{c['slot']}: {c['old'] or 'không có'} → {c['new'] or 'không có'}"
                 for c in label_changes(visit)) or "không có") + ".</p>",
             "<p>Bản ghi bị ngắt, chỉ giữ nhãn: "
             f"{html.escape(', '.join(interrupted(visit)) or 'không có')}.</p>",
             "<h2>Tính được và cờ (chỉ mô tả, không loại khỏi phân tích chính)</h2>",
             _table(("Lượt ingest", "Lượt", "Cờ"),
                    [(name, r.get("event_id"), r.get("flags")) for name, r in features]),
             "<h2>Nhật ký thao tác chính</h2>",
             _table(("Loại", "Lượt", "Chi tiết"),
                    [(e.get("type"), e.get("key"), json.dumps(
                        {k: v for k, v in e.items() if k not in ("type", "key")},
                        ensure_ascii=False)[:200]) for e in attempts])]
    (folder / "report.html").write_text("\n".join(parts), encoding="utf-8")
    form = form_html(info, entries, rows, visit_facts(visit))
    (folder / "form_A4.html").write_text(form, encoding="utf-8")
    return folder


def form_html(info, entries, rows, facts):
    """The paper form (session record form sections A and C), filled for signing."""
    start = next((e for e in entries if e.get("type") == "preparation"), {})
    person = facts["participant"] or {}
    a = [("Mã người tham gia", info["subject_id"]), ("Buổi", info["session_id"]),
         ("Ngày tạo buổi (UTC)", info.get("created_utc")),
         ("Người vận hành (mã)", start.get("operator")),
         ("Người theo dõi (mã)", start.get("monitor")),
         ("Nhiệt độ phòng (°C)", start.get("room_temp_c")),
         ("Mã bo", start.get("board")), ("Firmware", start.get("firmware")),
         ("Config ứng dụng", start.get("config_version")),
         ("Pilot hay thu chính", {True: "pilot", False: "thu chính"}.get(facts["pilot"])),
         *((text, person[name]) for name, text in (
             ("age_years", "Tuổi"), ("sex", "Giới tính"), ("handedness", "Tay thuận"),
             ("arm_circumference_cm", "Chu vi bắp tay phải (cm)"),
             ("cuff_size", "Cỡ vòng bít")) if name in person)]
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
    log, newest, known = visit / CUFF_LOG, current_index(visit), journaled_text(visit)
    digest = sha256_file(log) if log.is_file() else None
    # Indexed: the newest index describes the visit as it stands, so a correction asks
    # for a new ingest. Closed: a verified backup, taken after that ingest, holds it.
    try:
        indexed = newest is not None and check_visit_folder(newest) is not None
    except SessionIndexError:
        indexed = False
    closed = indexed and any(r["files"].get(f"raw/{newest.name}") == sha256_file(newest)
                             for r in verified)
    return {"recordings": verify(visit), "interrupted": interrupted(visit),
            "cuff_log": digest is not None,
            "changed_outside": None not in (digest, known) and digest != text_sha(known),
            "cuff_log_locked": digest is not None and digest == locked_sha(visit),
            "indexed": indexed,
            "index": newest.name if newest is not None else None,
            "corrections": len(corrections(visit)),
            "backed_up": bool(verified), "closed": closed}
