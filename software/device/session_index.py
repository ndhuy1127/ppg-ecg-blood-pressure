"""Session index (``session-index-v2``): what one study session produced.

One file per session of one subject (session app spec section 10.1, point 12,
decided 2026-11-27): the SHA-256 and ``event_id`` list of its locked cuff log,
and every ingest run (recording, MCU session index) with the hash of its feature
table. ``build_session_index`` checks that every cuff of the log comes out of
exactly one ingest run; ``check_session_indexes`` makes the RQ1 analysis refuse
feature tables that miss a cuff, repeat one, or belong to no index. Without it, a
missing table of a repeat would change endpoints 12 and 13 silently.

v2 (decided 2026-12-23): a corrected cuff log gets a new index file beside the old
one (``session_index.json``, ``session_index_2.json``, ...), and only the newest one
counts; tables are matched on subject, session, recording and MCU session, since the
app names the recordings of every visit ``cal1``, ``meas1``, ...

The readers of the visit folder that both the app and the analysis need are here
too: ``read_journal``, ``locked_sha``, ``corrections``, ``without_manifest``,
``led_locks``, ``current_index`` and ``check_visit_folder``; and so is the planned-visit
log (``read_planned_visits``), the only trace of a visit that never took place.
"""

import csv
import hashlib
import json
import re
from datetime import date
from pathlib import Path

VERSION = "session-index-v2"
JOURNAL = "session_journal.jsonl"
CUFF_LOG = "cuff_log.csv"
INDEX_NAME = re.compile(r"session_index(?:_([1-9][0-9]*))?\.json")
RECORDING = re.compile(r"(cal|meas)([0-9]+)")      # a recording folder of a visit
# docs/data_convention.md section 4.7 (decided 2026-12-23): one row per person and
# session, both written before session 1; m0, m1, m2 are the planned cuffs of a phase.
PLANNED_COLUMNS = ("subject_id", "session_id", "pilot", "planned_date", "m0", "m1", "m2",
                   "outcome", "reason")


class SessionIndexError(ValueError):
    pass


# -- the visit folder -----------------------------------------------------------------
def index_name(revision):
    return "session_index.json" if revision == 1 else f"session_index_{revision}.json"


def index_revision(path):
    """1 for ``session_index.json``, n for ``session_index_n.json``, else None."""
    match = INDEX_NAME.fullmatch(Path(path).name)
    return int(match[1] or 1) if match else None


def current_index(visit):
    """The newest index file of a visit folder, or None."""
    found = [p for p in Path(visit).iterdir() if index_revision(p) is not None]
    return max(found, key=index_revision, default=None)


def journal_lines(visit):
    """(line number, entry) of every line of the session journal that is not blank;
    the entry is None when the line cannot be read."""
    path, out = Path(visit) / JOURNAL, []
    text = path.read_bytes().decode("utf-8", errors="replace") if path.is_file() else ""
    # Not splitlines(): a note may hold a separator such as U+2028.
    for n, line in enumerate(text.split("\n"), start=1):
        if line.strip():
            try:
                entry = json.loads(line)
            except ValueError:
                entry = None
            out.append((n, entry if isinstance(entry, dict) else None))
    return out


def read_journal(visit):
    """The entries of the session journal, in order. One kind of unreadable line is
    left out: the one being written when the app died, which ends the file or is
    followed by the ``journal_reopened`` line of the finalizer. Any other unreadable
    line is an error."""
    lines = journal_lines(visit)
    for (n, entry), (_, following) in zip(lines, lines[1:]):
        if entry is None and (following or {}).get("type") != "journal_reopened":
            raise SessionIndexError(f"{Path(visit) / JOURNAL}: line {n} cannot be read")
    return [entry for _, entry in lines if entry is not None]


def locked_sha(visit):
    """SHA-256 of the cuff log as last locked in the journal, or None."""
    found = [e["sha256"] for e in read_journal(visit) if e.get("type") == "cuff_log_locked"]
    return found[-1] if found else None


def corrections(visit):
    """Every recorded change of the cuff log or of a value of the visit: event_id
    ("*" for the visit), column, old, new, reason, by and time."""
    return [{**change, **{k: e.get(k) for k in ("reason", "by", "t_utc")}}
            for e in read_journal(visit) if e.get("type") == "cuff_log_corrected"
            for change in e.get("changes", [])]


def recordings(visit):
    """Recording folders of the visit (``cal*``, ``meas*``) in name order."""
    found = [(m[1], int(m[2]), p) for p in Path(visit).iterdir()
             if p.is_dir() and (m := RECORDING.fullmatch(p.name))]
    return [p for _, _, p in sorted(found)]


def without_manifest(visit):
    """Names of the recordings whose logger never finished: no manifest, or one that
    a power cut left unreadable."""
    out = []
    for rec in recordings(visit):
        try:
            whole = isinstance(json.loads((rec / "session_manifest.json").read_bytes()), dict)
        except (OSError, ValueError):
            whole = False
        if not whole:
            out.append(rec.name)
    return out


def led_locks(visit):
    """The LED codes [green, red, IR] the measurement recordings of the visit were locked
    to, in order and without repeats: one entry unless they changed during the visit."""
    out = []
    for rec in recordings(visit):
        if rec.name.startswith("meas"):
            lock = json.loads((rec / "session_metadata.json").read_text(
                encoding="utf-8")).get("ppg_led_lock")
            codes = None if lock is None else [lock[c] for c in ("green", "red", "ir")]
            if codes not in out:
                out.append(codes)
    return out


def _file_sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def check_visit_folder(path):
    """The index file ``path`` describes its visit as it stands, else an error: it is
    the newest index of the folder; ``cuff_log.csv`` beside it is the one it was made
    from and the one last locked in the journal; nothing was corrected since, and the
    recordings without a manifest are those it lists. Returns the index."""
    path, index = Path(path), json.loads(Path(path).read_text(encoding="utf-8"))
    visit = path.parent
    newest = current_index(visit)
    if newest is None or newest.name != path.name:
        raise SessionIndexError(f"{path}: the newest index of this visit is "
                                f"{newest.name if newest else 'missing'}")
    log = visit / CUFF_LOG
    digest = _file_sha256(log) if log.is_file() else None
    if digest is None or digest != index.get("cuff_log_sha256"):
        raise SessionIndexError(f"{path}: cuff_log.csv beside it is not the one the index "
                                "was made from; ingest the visit again")
    if locked_sha(visit) != digest:
        raise SessionIndexError(f"{path}: cuff_log.csv is not the version locked in the "
                                "session journal")
    if index.get("corrections", []) != corrections(visit):
        raise SessionIndexError(f"{path}: a value of the visit was corrected after this index; "
                                "ingest the visit again")
    if index.get("interrupted_recordings", []) != without_manifest(visit):
        raise SessionIndexError(f"{path}: the recordings without a manifest are now "
                                f"{without_manifest(visit)}; ingest the visit again")
    return index


# -- the index --------------------------------------------------------------------------
def build_session_index(log_event_ids, log_sha256, ingests, identity=None,
                        expected_runs=None, facts=None):
    """The index of one session.

    ``log_event_ids``: every ``event_id`` of the locked cuff log, all recordings.
    ``ingests``: one dict per ingest output with ``provenance`` (the
    ``provenance.json`` of ``scripts/device_session.py``), ``rows`` (its
    ``cuff_features.csv`` rows) and ``table_sha256`` (hash of that file).
    ``identity`` (subject_id, session_id, source_type) comes from the acquisition
    records, so a visit or an MCU session without a cuff is still indexed;
    ``expected_runs``: every (recording, session_index) the recordings hold, from
    their decode.json; the ingests must be exactly these (added 2026-11-29). The
    label-only table of an interrupted recording has session_index None.
    ``facts``: what else the index says of the visit (pilot, participant, inter-arm
    result, interrupted recordings, corrections, revision; added 2026-12-23)."""
    if len(set(log_event_ids)) != len(log_event_ids):
        raise SessionIndexError("Duplicate event_id in the cuff log")
    seen, runs, ids, entries = {}, set(), set(), []
    for item in ingests:
        prov, rows = item["provenance"], item["rows"]
        if prov.get("cuff_log_sha256") != log_sha256:
            raise SessionIndexError(f"{prov.get('recording')}: ingest used another cuff log")
        if prov.get("outputs_sha256", {}).get("cuff_features.csv") != item["table_sha256"]:
            raise SessionIndexError(f"{prov.get('recording')}: cuff_features.csv does not "
                                    "match its provenance")
        name = (prov.get("recording") or "").replace("\\", "/").rstrip("/").split("/")[-1]
        run = (name, prov.get("session_index"))
        if run in runs:
            raise SessionIndexError(f"Ingest run {run} given twice")
        runs.add(run)
        if "subject_id" in prov:       # says whose table it is, a row or none
            ids.add((prov["subject_id"] or "", prov["session_id"] or "",
                     prov.get("source_type")))
        entries.append({"recording": run[0], "session_index": run[1],
                        "table_sha256": item["table_sha256"]})
        for row in rows:
            ids.add((row["subject_id"], row["session_id"], row.get("source_type")))
            if row["event_id"] in seen:
                raise SessionIndexError(f"event_id {row['event_id']} comes out of two "
                                        f"ingest runs: {seen[row['event_id']]} and {run}")
            seen[row["event_id"]] = run
    if identity is not None:
        ids.add(tuple(identity))
    if len(ids) != 1:
        raise SessionIndexError(f"The tables must be of one subject and session, got "
                                f"{sorted(ids, key=str)}")
    if expected_runs is not None:
        expected = set(expected_runs)
        if expected != runs:
            raise SessionIndexError(f"Ingest runs differ from the recordings: missing "
                                    f"{sorted(expected - runs, key=str)}, extra "
                                    f"{sorted(runs - expected, key=str)}")
    missing = sorted(set(log_event_ids) - set(seen))
    extra = sorted(set(seen) - set(log_event_ids))
    if missing or extra:
        raise SessionIndexError(f"Cuff log and feature tables differ: not ingested "
                                f"{missing}, not in the cuff log {extra}")
    subject, session, source = ids.pop()
    return {"version": VERSION, "subject_id": subject, "session_id": session,
            "source_type": source, "cuff_log_sha256": log_sha256,
            "event_ids": sorted(log_event_ids),
            "runs_checked_against_recordings": expected_runs is not None,
            "ingests": sorted(entries, key=lambda e: (e["recording"], str(e["session_index"]))),
            **(facts or {})}


def participants(indexes):
    """{subject_id: what session 1 says of the person}: the participant fields of the
    app, ``pilot``, ``interarm_diff`` (True, False, or None when one arm has no reading)
    and why the left arm was not measured. Read by the RQ1 analysis (SAP v1 sections 2,
    3)."""
    out = {}
    for index in indexes:
        if index.get("participant") is None:
            continue
        if index["subject_id"] in out:
            raise SessionIndexError(f"{index['subject_id']}: participant fields in two "
                                    "session indexes")
        out[index["subject_id"]] = {
            **index["participant"], "pilot": bool(index.get("pilot")),
            "interarm_diff": (index.get("interarm") or {}).get("interarm_diff"),
            "left_arm_skipped": index.get("left_arm_skipped")}
    return out


def check_session_indexes(rows, indexes, tables=None):
    """RQ1 rows against the session indexes (before the session adjudication,
    on the raw session_id). Every (subject_id, session_id) of a non-SYNTHETIC
    row needs exactly one index, and its rows must carry each indexed
    ``event_id`` exactly once and no other. ``tables``: one dict per feature table
    given to the analysis (subject_id, session_id, recording, session_index,
    table_sha256); the tables of a visit must be exactly those its index lists,
    empty ones included. Recordings of different visits share their names and all
    empty tables one hash, so whose table it is counts (changed 2026-12-23). A
    subject is a pilot in both sessions or in none (SAP v1 section 2), and is measured
    with one set of LED codes in both unless ``led_readjusted`` is 1 in session 2 (SAP v1
    section 13): the ingest compares each recording with its own metadata only.
    Returns the number of indexes used."""
    by_key = {}
    for index in indexes:
        if index.get("version") != VERSION:
            raise SessionIndexError(f"Session index version must be {VERSION}")
        key = (index["subject_id"], index["session_id"])
        if key in by_key:
            raise SessionIndexError(f"Two session indexes for {key}")
        by_key[key] = index
    found = {}
    for row in rows:
        key = (row.get("subject_id"), row.get("session_id"))
        if key not in by_key:
            if row.get("source_type") == "SYNTHETIC":
                continue
            raise SessionIndexError(f"No session index for {key}: the feature tables of "
                                    "every session need its session_index.json")
        found.setdefault(key, []).append(row["event_id"])
    for key, index in by_key.items():
        got = found.get(key, [])
        repeated = sorted({e for e in got if got.count(e) > 1})
        missing = sorted(set(index["event_ids"]) - set(got))
        extra = sorted(set(got) - set(index["event_ids"]))
        if repeated or missing or extra:
            raise SessionIndexError(f"Session {key}: feature tables do not match its index "
                                    f"(missing {missing}, extra {extra}, twice {repeated})")
    pilots = {}
    for (subject, session), index in by_key.items():
        pilots.setdefault(subject, {})[session] = index.get("pilot")
    mixed = sorted(s for s, visits in pilots.items() if len(set(visits.values())) > 1)
    if mixed:
        raise SessionIndexError(f"Subjects that are a pilot in one session only: {mixed}")
    readjusted = {row.get("subject_id") for row in rows if row.get("session_id") == "S002"
                  and str(row.get("led_readjusted")) == "1"}
    for subject in sorted(pilots):
        first, second = (by_key.get((subject, session), {"led_locks": []})["led_locks"]
                         for session in ("S001", "S002"))
        if len(first) > 1 or (second and second != first and subject not in readjusted):
            raise SessionIndexError(f"{subject}: LED codes [green, red, IR] {first} in session "
                                    f"1 and {second} in session 2, and led_readjusted is not "
                                    "1 in session 2")
    if tables is not None:
        given = {}
        for t in tables:
            given.setdefault((t["subject_id"], t["session_id"]), []).append(
                (t["recording"], t["session_index"], t["table_sha256"]))
        orphans = sorted(set(given) - set(by_key), key=str)
        if orphans:
            raise SessionIndexError(f"Feature tables of visits without an index: {orphans}")
        for key, index in by_key.items():
            listed = [(e["recording"], e["session_index"], e["table_sha256"])
                      for e in index["ingests"]]
            mine = given.get(key, [])
            for run in listed:
                if mine.count(run) != 1:
                    raise SessionIndexError(f"Session {key}: run {run[0]}#{run[1]} given "
                                            f"{mine.count(run)} times (needs exactly one "
                                            "table)")
            extra = sorted({f"{r}#{k}" for r, k, h in mine if (r, k, h) not in listed})
            if extra:
                raise SessionIndexError(f"Session {key}: tables that its index does not "
                                        f"list: {extra}")
    return len(by_key)


# -- the planned-visit log --------------------------------------------------------------
def read_planned_visits(path):
    """{(subject_id, session_id): row} of the planned-visit log, ``pilot`` and the planned
    cuffs as int. ``outcome`` is ``done`` (the visit began, whether or not it was stopped)
    or ``missed`` (it never began, with the ``reason``); a visit still open cannot be
    analysed."""
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != PLANNED_COLUMNS:
            raise SessionIndexError(f"{path}: columns must be {','.join(PLANNED_COLUMNS)}")
        rows = list(reader)
    out = {}
    for n, row in enumerate(rows, start=2):
        if None in row or None in row.values():
            raise SessionIndexError(f"{path}: line {n} needs {len(PLANNED_COLUMNS)} columns")
        key, numbers = (row["subject_id"], row["session_id"]), {}
        try:
            date.fromisoformat(row["planned_date"])
            numbers = {name: int(row[name]) for name in ("pilot", "m0", "m1", "m2")}
        except ValueError:
            pass
        if (not key[0] or key[1] not in ("S001", "S002") or not numbers
                or min(numbers.values()) < 0 or numbers["pilot"] > 1
                or row["outcome"] not in ("done", "missed")
                or (row["outcome"] == "missed" and not row["reason"].strip())):
            raise SessionIndexError(
                f"{path}: line {n} needs a subject, S001 or S002, pilot 0 or 1, a date "
                "YYYY-MM-DD, the planned cuffs of M0, M1 and M2, and outcome done or missed "
                "(with a reason)")
        if key in out:
            raise SessionIndexError(f"{path}: line {n}: {key} is written twice")
        out[key] = {**row, **numbers}
    pilot = {}
    for (subject, _), row in out.items():
        pilot.setdefault(subject, []).append(row["pilot"])
    odd = sorted(s for s, values in pilot.items() if len(values) != 2 or values[0] != values[1])
    if odd:
        raise SessionIndexError(f"{path}: both sessions of a person are planned from the start, "
                                f"with one value of pilot: {odd}")
    return out


def check_planned_visits(planned, held, indexes=()):
    """The plan and the measured visits agree: each visit of ``held`` (the (subject,
    session) of the rows of the analysis) and each index without a cuff is planned as
    done, each visit planned as done was measured, and the pilots are the same people.
    A visit the session adjudication dropped is no longer in ``held`` but still counts
    as measured through its index."""
    names = {(i["subject_id"], i["session_id"]): i for i in indexes}
    held = {*held, *(key for key, i in names.items() if not i["event_ids"])}
    done = {key for key, row in planned.items() if row["outcome"] == "done"}
    extra, absent = sorted(held - done), sorted(done - held - set(names))
    if extra or absent:
        raise SessionIndexError(f"Planned-visit log: measured but not planned as done {extra}, "
                                f"planned as done but not measured {absent}")
    pilots = {s for (s, _), row in planned.items() if row["pilot"]}
    odd = sorted({s for (s, _), i in names.items() if bool(i.get("pilot")) != (s in pilots)})
    if odd:
        raise SessionIndexError(f"Planned-visit log: pilot differs from the visits of {odd}")
