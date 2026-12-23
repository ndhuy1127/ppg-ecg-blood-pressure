"""Session index (session-index-v2): known answers on SYNTHETIC inputs."""

import hashlib
import json

import pytest

from software.device.session_index import (
    PLANNED_COLUMNS,
    SessionIndexError,
    build_session_index,
    check_planned_visits,
    check_session_indexes,
    check_visit_folder,
    current_index,
    led_locks,
    read_journal,
    read_planned_visits,
)

LOG_SHA = "a" * 64


def _ingest(recording, index, events, table_sha="b" * 64, log_sha=LOG_SHA,
            subject="SUB001", session="S001"):
    return {"provenance": {"recording": f"data/raw/{subject}/{session}/{recording}",
                           "session_index": index, "cuff_log_sha256": log_sha,
                           "subject_id": subject, "session_id": session,
                           "source_type": "DEVICE",
                           "outputs_sha256": {"cuff_features.csv": table_sha}},
            "rows": [{"subject_id": subject, "session_id": session, "event_id": e,
                      "source_type": "DEVICE"} for e in events],
            "table_sha256": table_sha}


def test_index_lists_every_cuff_and_ingest_run():
    # Recording r1 had an MCU restart (two session indexes); r2 is a second recording.
    ingests = [_ingest("r2", 0, ["E04", "E05"]), _ingest("r1", 1, ["E03"]),
               _ingest("r1", 0, ["E01", "E02"])]
    index = build_session_index(["E01", "E02", "E03", "E04", "E05"], LOG_SHA, ingests)
    assert index["subject_id"] == "SUB001" and index["session_id"] == "S001"
    assert index["event_ids"] == ["E01", "E02", "E03", "E04", "E05"]
    assert [(e["recording"], e["session_index"]) for e in index["ingests"]] == [
        ("r1", 0), ("r1", 1), ("r2", 0)]


def test_index_of_a_visit_with_an_interrupted_recording():
    """Its label-only table has no MCU session index; the facts of the visit go in."""
    ingests = [_ingest("meas1", None, ["E01"]), _ingest("meas2", 0, ["E02"])]
    index = build_session_index(["E01", "E02"], LOG_SHA, ingests,
                                identity=("SUB001", "S001", "DEVICE"),
                                expected_runs=[("meas2", 0), ("meas1", None)],
                                facts={"pilot": False, "revision": 1})
    assert [(e["recording"], e["session_index"]) for e in index["ingests"]] == [
        ("meas1", None), ("meas2", 0)]
    assert index["pilot"] is False and index["revision"] == 1
    with pytest.raises(SessionIndexError, match="differ from the recordings"):
        build_session_index(["E02"], LOG_SHA, ingests[1:],
                            expected_runs=[("meas2", 0), ("meas1", None)])


@pytest.mark.parametrize("log, ingests, message", [
    # The MCU session after the restart was not ingested.
    (["E01", "E02", "E03"], [_ingest("r1", 0, ["E01", "E02"])], r"not ingested \['E03'\]"),
    (["E01"], [_ingest("r1", 0, ["E01", "E02"])], r"not in the cuff log \['E02'\]"),
    (["E01", "E02"], [_ingest("r1", 0, ["E01"]), _ingest("r1", 1, ["E01", "E02"])],
     "two ingest runs"),
    (["E01"], [_ingest("r1", 0, ["E01"], log_sha="c" * 64)], "another cuff log"),
    (["E01"], [{**_ingest("r1", 0, ["E01"]), "table_sha256": "d" * 64}],
     "does not match its provenance"),
    (["E01", "E02"], [_ingest("r1", 0, ["E01"]), _ingest("r1", 0, ["E02"])], "given twice"),
    (["E01", "E02"], [_ingest("r1", 0, ["E01"]),
                      _ingest("r2", 0, ["E02"], subject="SUB002")], "one subject"),
    (["E01", "E01"], [_ingest("r1", 0, ["E01"])], "Duplicate event_id"),
    # An empty table says whose it is through its provenance (added 2026-12-23).
    (["E01"], [_ingest("r1", 0, ["E01"]), _ingest("cal1", 0, [], session="S002")],
     "one subject"),
])
def test_index_refuses_incomplete_or_mixed_ingests(log, ingests, message):
    with pytest.raises(SessionIndexError, match=message):
        build_session_index(log, LOG_SHA, ingests)


def _rows(subject, session, events, source="DEVICE"):
    return [{"subject_id": subject, "session_id": session, "event_id": e,
             "source_type": source} for e in events]


LED = [[0x12, 0x24, 0x24]]
INDEX = {"version": "session-index-v2", "subject_id": "SUB001", "session_id": "S001",
         "event_ids": ["E01", "E02", "E03"], "ingests": [], "led_locks": LED}


def test_rq1_rows_must_match_the_index():
    assert check_session_indexes(_rows("SUB001", "S001", ["E01", "E02", "E03"]),
                                 [INDEX]) == 1
    # SYNTHETIC rows need no index.
    assert check_session_indexes(_rows("SYN_00", "S001", ["E01"], "SYNTHETIC"), []) == 0


@pytest.mark.parametrize("rows, indexes, message", [
    # The table of the repeat (E03) was left out: endpoint 12/13 would change silently.
    (_rows("SUB001", "S001", ["E01", "E02"]), [INDEX], r"missing \['E03'\]"),
    (_rows("SUB001", "S001", ["E01", "E02", "E03", "E04"]), [INDEX], r"extra \['E04'\]"),
    (_rows("SUB001", "S001", ["E01", "E02", "E03", "E03"]), [INDEX], r"twice \['E03'\]"),
    (_rows("SUB002", "S001", ["E01"]), [INDEX], "No session index"),
    (_rows("SUB001", "S001", ["E01", "E02", "E03"]), [INDEX, INDEX], "Two session indexes"),
    (_rows("SUB001", "S001", ["E01"]), [{**INDEX, "version": "session-index-v1"}],
     "version"),
])
def test_rq1_rows_that_do_not_match_are_refused(rows, indexes, message):
    with pytest.raises(SessionIndexError, match=message):
        check_session_indexes(rows, indexes)


def test_tables_are_matched_on_whose_they_are():
    """Every visit has a ``cal1`` without a cuff, and all those tables share one hash
    ("e"): only subject and session tell them apart (added 2026-12-23)."""
    visits = [("SUB001", "S001"), ("SUB001", "S002"), ("SUB002", "S001")]
    runs = [("meas1", 0, "a"), ("cal1", 0, "e"), ("meas1", 1, "e")]
    indexes = [{"version": "session-index-v2", "subject_id": s, "session_id": n,
                "event_ids": ["E01"], "led_locks": LED, "ingests": [
                    {"recording": r, "session_index": k, "table_sha256": f"{s}{n}{h}"
                     if h == "a" else h} for r, k, h in runs]} for s, n in visits]
    rows = [r for s, n in visits for r in _rows(s, n, ["E01"])]
    tables = [{"subject_id": s, "session_id": n, "recording": r, "session_index": k,
               "table_sha256": f"{s}{n}{h}" if h == "a" else h}
              for s, n in visits for r, k, h in runs]
    assert check_session_indexes(rows, indexes, tables) == 3
    for lost in range(len(tables)):
        with pytest.raises(SessionIndexError, match="given 0 times"):
            check_session_indexes(rows, indexes, tables[:lost] + tables[lost + 1:])
    # One visit's empty table given twice does not stand in for another's.
    with pytest.raises(SessionIndexError, match="given 0 times|given 2 times"):
        check_session_indexes(rows, indexes, [tables[1] if n == 4 else t
                                              for n, t in enumerate(tables)])
    old = {**tables[0], "table_sha256": "before the correction"}
    with pytest.raises(SessionIndexError, match="does not list"):
        check_session_indexes(rows, indexes, [*tables, old])
    with pytest.raises(SessionIndexError, match="without an index"):
        check_session_indexes(rows, indexes, [*tables, {**tables[1], "subject_id": "SUB003"}])


def test_a_subject_is_a_pilot_in_both_sessions_or_in_none():
    rows = _rows("SUB001", "S001", ["E01"]) + _rows("SUB001", "S002", ["E01"])

    def visits(first, second):
        return [{**INDEX, "session_id": s, "event_ids": ["E01"], "pilot": p}
                for s, p in (("S001", first), ("S002", second))]
    assert check_session_indexes(rows, visits(True, True)) == 2
    with pytest.raises(SessionIndexError, match="one session only: \\['SUB001'\\]"):
        check_session_indexes(rows, visits(True, False))


def _two_sessions(first, second, readjusted="0"):
    rows = _rows("SUB001", "S001", ["E01"]) + [
        {**r, "led_readjusted": readjusted} for r in _rows("SUB001", "S002", ["E01"])]
    return rows, [{**INDEX, "session_id": s, "event_ids": ["E01"], "led_locks": locks}
                  for s, locks in (("S001", first), ("S002", second))]


def test_both_sessions_are_measured_with_one_set_of_led_codes():
    """SAP v1 section 13 (2026-11-15): the ingest only compares a recording with the
    lock in its own metadata, so a session 2 locked to other codes passed unseen."""
    other = [[0x16, 0x24, 0x24]]
    assert check_session_indexes(*_two_sessions(LED, LED)) == 2
    assert check_session_indexes(*_two_sessions(LED, [])) == 2      # stopped before meas1
    for first, second in ((LED, other), (LED, LED + other), (LED + other, LED),
                          ([None], LED), ([], LED)):
        with pytest.raises(SessionIndexError, match="SUB001: LED codes"):
            check_session_indexes(*_two_sessions(first, second))
    # Readjusted in session 2 (protocol 6.1): the whole session is out of the main set.
    assert check_session_indexes(*_two_sessions(LED, LED + other, "1")) == 2
    with pytest.raises(SessionIndexError, match="SUB001: LED codes"):
        check_session_indexes(*_two_sessions(LED + other, LED, "1"))


def test_led_locks_of_a_visit_come_from_its_measurement_recordings(tmp_path):
    lock = {"green": 0x12, "red": 0x24, "ir": 0x24, "outside_dc_range": []}
    for name, value in (("cal1", None), ("meas1", lock), ("meas2", lock),
                        ("meas10", {**lock, "green": 0x16, "outside_dc_range": ["green"]})):
        (tmp_path / name).mkdir()
        (tmp_path / name / "session_metadata.json").write_text(
            json.dumps({"ppg_led_lock": value}), encoding="utf-8")
    assert led_locks(tmp_path) == [[0x12, 0x24, 0x24], [0x16, 0x24, 0x24]]


PLAN = ("SUB001,S001,0,2027-03-01,2,1,1,done,",
        "SUB001,S002,0,2027-03-15,2,1,1,missed,hủy hẹn",
        "SUB002,S001,1,2027-02-20,2,0,0,done,", "SUB002,S002,1,2027-03-02,2,0,0,done,")


def _plan(tmp_path, lines=PLAN, header=",".join(PLANNED_COLUMNS), encoding="utf-8"):
    path = tmp_path / "planned_visits.csv"
    path.write_bytes("\r\n".join([header, *lines, ""]).encode(encoding))
    return path


def test_planned_visits_are_read_with_their_numbers(tmp_path):
    plan = read_planned_visits(_plan(tmp_path, encoding="utf-8-sig"))   # as Excel saves
    assert list(plan) == [("SUB001", "S001"), ("SUB001", "S002"), ("SUB002", "S001"),
                          ("SUB002", "S002")]
    assert plan["SUB001", "S002"] == {
        "subject_id": "SUB001", "session_id": "S002", "pilot": 0,
        "planned_date": "2027-03-15", "m0": 2, "m1": 1, "m2": 1, "outcome": "missed",
        "reason": "hủy hẹn"}


@pytest.mark.parametrize("line, new, message", [
    (0, "SUB001,S001,0,01/03/2027,2,1,1,done,", "line 2 needs"),
    (0, "SUB001,S001,0,2027-03-01,2,1,,done,", "line 2 needs"),
    (0, "SUB001,S001,0,2027-03-01,2,-1,1,done,", "line 2 needs"),
    (0, "SUB001,S001,2,2027-03-01,2,1,1,done,", "line 2 needs"),
    (0, "SUB001,S003,0,2027-03-01,2,1,1,done,", "line 2 needs"),
    (0, "SUB001,S001,0,2027-03-01,2,1,1,,", "line 2 needs"),             # still open
    (1, "SUB001,S002,0,2027-03-15,2,1,1,missed, ", "line 3 needs"),      # no reason
    (1, "SUB001,S002,0,2027-03-15,2,1,1,missed", "line 3 needs 9 columns"),
    (1, "SUB001,S002,0,2027-03-15,2,1,1,missed,bận, ốm", "line 3 needs 9 columns"),
    (1, "SUB001,S001,0,2027-03-15,2,1,1,done,", "written twice"),
    (1, "SUB001,S002,1,2027-03-15,2,1,1,done,", "one value of pilot: \\['SUB001'\\]"),
    (1, "SUB003,S002,0,2027-03-15,2,1,1,done,", "\\['SUB001', 'SUB003'\\]"),
])
def test_planned_visits_with_an_error_are_refused(tmp_path, line, new, message):
    lines = [new if n == line else old for n, old in enumerate(PLAN)]
    with pytest.raises(SessionIndexError, match=message):
        read_planned_visits(_plan(tmp_path, lines))
    with pytest.raises(SessionIndexError, match="columns must be"):
        read_planned_visits(_plan(tmp_path, header="subject_id,session_id"))


def test_the_plan_and_the_measured_visits_agree(tmp_path):
    plan = read_planned_visits(_plan(tmp_path))
    held = {("SUB001", "S001"), ("SUB002", "S001"), ("SUB002", "S002")}
    indexes = [{"subject_id": s, "session_id": n, "event_ids": ["E01"], "pilot": s == "SUB002"}
               for s, n in sorted(held)]
    check_planned_visits(plan, held, indexes)
    # Dropped by the session adjudication, or stopped before a cuff: it was measured.
    check_planned_visits(plan, held - {("SUB002", "S002")}, indexes)
    empty = [{**i, "event_ids": []} if i["session_id"] == "S002" else i for i in indexes]
    check_planned_visits(plan, held - {("SUB002", "S002")}, empty)
    with pytest.raises(SessionIndexError, match="not measured \\[\\('SUB002', 'S002'\\)\\]"):
        check_planned_visits(plan, held - {("SUB002", "S002")}, indexes[:-1])
    for more in ("SUB001", "SUB003"):                      # written as missed, not written
        with pytest.raises(SessionIndexError, match=f"not planned as done .*{more}.*S002"):
            check_planned_visits(plan, held | {(more, "S002")}, indexes)
        with pytest.raises(SessionIndexError, match=f"not planned as done .*{more}.*S002"):
            check_planned_visits(plan, held, [*indexes, {
                "subject_id": more, "session_id": "S002", "event_ids": [], "pilot": False}])
    with pytest.raises(SessionIndexError, match="pilot differs from the visits of \\['SUB001'"):
        check_planned_visits(plan, held, [{**i, "pilot": True} for i in indexes])


def _visit_folder(tmp_path, log="E01,120\n"):
    sha = hashlib.sha256(log.encode()).hexdigest()
    (tmp_path / "cuff_log.csv").write_bytes(log.encode())
    (tmp_path / "session_journal.jsonl").write_text(json.dumps(
        {"type": "cuff_log_locked", "sha256": sha}) + "\n", encoding="utf-8")
    path = tmp_path / "session_index.json"
    path.write_text(json.dumps({**INDEX, "cuff_log_sha256": sha}), encoding="utf-8")
    return path


def test_an_index_older_than_a_correction_is_refused(tmp_path):
    path = _visit_folder(tmp_path)
    assert check_visit_folder(path)["event_ids"] == ["E01", "E02", "E03"]
    assert current_index(tmp_path) == path
    # The log corrected and locked again, not ingested again.
    new = b"E01,121\n"
    (tmp_path / "cuff_log.csv").write_bytes(new)
    with pytest.raises(SessionIndexError, match="not the one the index"):
        check_visit_folder(path)
    second = tmp_path / "session_index_2.json"
    sha = hashlib.sha256(new).hexdigest()
    second.write_text(json.dumps({**INDEX, "cuff_log_sha256": sha}), encoding="utf-8")
    with pytest.raises(SessionIndexError, match="not the version locked"):
        check_visit_folder(second)
    with open(tmp_path / "session_journal.jsonl", "a", encoding="utf-8") as handle:
        handle.write(json.dumps({"type": "cuff_log_locked", "sha256": sha}) + "\n")
    assert check_visit_folder(second)["cuff_log_sha256"] == sha
    with pytest.raises(SessionIndexError, match="newest index .* session_index_2.json"):
        check_visit_folder(path)
    # A recording whose logger never finished must be in the index.
    (tmp_path / "meas2").mkdir()
    with pytest.raises(SessionIndexError, match="without a manifest are now \\['meas2'\\]"):
        check_visit_folder(second)
    (tmp_path / "meas2" / "session_manifest.json").write_text("{}", encoding="utf-8")
    assert check_visit_folder(second)
    # Ten and more sort by number, not by text; other names are no index.
    for name in ("session_index_10.json", "session_index_x.json", "session_index_02.json"):
        (tmp_path / name).write_text("{}", encoding="utf-8")
    assert current_index(tmp_path).name == "session_index_10.json"


def test_only_the_line_cut_by_a_crash_may_be_unreadable(tmp_path):
    path = tmp_path / "session_journal.jsonl"
    assert read_journal(tmp_path) == []
    lines = [json.dumps({"type": "a", "note": "dòng\u2028hai"}, ensure_ascii=False),
             json.dumps({"type": "b"})]
    path.write_bytes(("\r\n".join(lines) + '\r\n{"type": "lab').encode("utf-8"))
    assert [e["type"] for e in read_journal(tmp_path)] == ["a", "b"]
    path.write_bytes(("\n".join([*lines, "\x00\x00"]) + "\n").encode("utf-8"))
    assert len(read_journal(tmp_path)) == 2
    path.write_bytes(("\n".join([lines[0], '{"type": "lab', lines[1]]) + "\n").encode())
    with pytest.raises(SessionIndexError, match="line 2 cannot be read"):
        read_journal(tmp_path)
    reopened = json.dumps({"type": "journal_reopened"})
    path.write_bytes(("\n".join([lines[0], '{"type": "lab', reopened, lines[1]])
                      + "\n").encode("utf-8"))
    assert [e["type"] for e in read_journal(tmp_path)] == ["a", "journal_reopened", "b"]
