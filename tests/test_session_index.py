"""Session index (session-index-v2): known answers on SYNTHETIC inputs."""

import hashlib
import json

import pytest

from software.device.session_index import (
    PLANNED_COLUMNS,
    SessionIndexError,
    build_session_index,
    check_led_codes,
    check_planned_visits,
    check_session_indexes,
    check_visit_folder,
    correction_counts,
    corrections,
    current_index,
    label_changes,
    led_locks,
    measured_visits,
    participants,
    read_journal,
    read_planned_visits,
    slots_pressed,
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
    # The rows say the same as the index: the analysis reads the pilots from them.
    for pilot in ("1", "0"):
        given = [{**r, "pilot": pilot} for r in rows]
        assert check_session_indexes(given, visits(*[pilot == "1"] * 2)) == 2
        with pytest.raises(SessionIndexError, match="pilot of the feature table .*S001"):
            check_session_indexes(given, visits(*[pilot == "0"] * 2))


def test_both_sessions_are_measured_with_one_set_of_led_codes():
    """SAP v1 section 2: the ingest only compares a recording with the lock in its own
    metadata, so a session 2 locked to other codes passed unseen."""
    other = [[0x16, 0x24, 0x24]]
    rows = _rows("SUB001", "S001", ["E01"]) + _rows("SUB001", "S002", ["E01"])

    def visits(first, second):
        return {("SUB001", "S001"): {"led_locks": first},
                ("SUB001", "S002"): {"led_locks": second}}
    check_led_codes(rows, visits(LED, LED))
    check_led_codes(rows, visits(LED, []))                 # stopped before meas1
    check_led_codes(rows, visits([], LED))                 # then there is no BP0 either
    # ``[None]``: a recording whose lock is not known, even when both sessions say it.
    for first, second in ((LED, other), (LED, LED + other), (LED + other, LED),
                          ([None], LED), ([None], [None]), (LED, [None])):
        with pytest.raises(SessionIndexError, match="SUB001: LED codes"):
            check_led_codes(rows, visits(first, second))
        # A visit the two reviewers quarantined has no row left and is not compared.
        if first == LED:
            check_led_codes(rows[:1], visits(first, second))
    # Readjusted in session 2 (protocol 6.1): the whole session is out of the main set.
    again = [{**r, "led_readjusted": int(r["session_id"] == "S002")} for r in rows]
    check_led_codes(again, visits(LED, LED + other))
    with pytest.raises(SessionIndexError, match="SUB001: LED codes"):
        check_led_codes(again, visits(LED + other, LED))


def test_visits_carry_the_session_of_the_adjudication():
    def index(session, **more):
        return {"subject_id": "SUB001", "session_id": session, **more}

    def said(raw, disposition, adjudicated="", recording="meas1"):
        return {"subject_id": "SUB001", "raw_session_id": raw, "recording": recording,
                "disposition": disposition, "adjudicated_session_id": adjudicated}
    first, second, third = index("S001"), index("S002"), index("S003")
    assert measured_visits([first, second]) == {("SUB001", "S001"): first,
                                                ("SUB001", "S002"): second}
    # Session 2 recorded under the number S003.
    table = [said("S001", "keep", "S001"), said("S003", "remap", "S002"),
             said("S003", "quarantine", recording="meas2")]
    assert measured_visits([first, third], table) == {("SUB001", "S001"): first,
                                                      ("SUB001", "S002"): third}
    # A quarantined visit took place; a third visit is none of the planned ones.
    table = [said("S001", "keep", "S001"), said("S002", "quarantine"),
             said("S003", "extra_visit"), said("S003", "quarantine", recording="meas2")]
    assert set(measured_visits([first, second, third], table)) == {
        ("SUB001", "S001"), ("SUB001", "S002")}
    assert set(measured_visits([first, third], [said("S003", "quarantine")])) == {
        ("SUB001", "S001")}
    with pytest.raises(SessionIndexError, match="Two visits are .*S002"):
        measured_visits([second, third], [said("S002", "keep", "S002"),
                                          said("S003", "remap", "S002")])
    with pytest.raises(SessionIndexError, match="adjudicated to two"):
        measured_visits([second], [said("S002", "keep", "S002"),
                                   said("S002", "remap", "S001", "meas2")])


def test_a_screening_counts_even_without_the_participant_fields():
    arms = {"interarm_diff": True}
    person = {"age_years": 21, "sex": "female"}
    visits = [{"subject_id": "SUB001", "session_id": "S001", "participant": person},
              {"subject_id": "SUB002", "session_id": "S001", "interarm": arms},
              {"subject_id": "SUB003", "session_id": "S001", "left_arm_skipped": "declined"},
              {"subject_id": "SUB003", "session_id": "S002"}]
    people = participants(visits)
    assert people["SUB001"] == {**person, "pilot": False, "interarm_diff": None,
                                "left_arm_skipped": None}
    assert people["SUB002"]["interarm_diff"] is True and "sex" not in people["SUB002"]
    assert people["SUB003"]["left_arm_skipped"] == "declined"
    with pytest.raises(SessionIndexError, match="SUB002: .* two session indexes"):
        participants([*visits, {**visits[1], "session_id": "S002"}])


def test_scheduled_cuffs_are_counted_from_the_journal(tmp_path):
    def opened(key, phase, repeat_of=None):
        return {"type": "attempt_opened", "key": key, "phase": phase, "repeat_of": repeat_of}
    entries = [{"type": "visit_started"}, opened("SC1", "SCREEN"),
               {"type": "labelled", "key": "SC1"}, opened("E01", "M0"),
               {"type": "attempt_aborted", "key": "E01", "inflated": False},
               opened("E02", "M0"), {"type": "labelled", "key": "E02"},
               opened("E03", "M0"), {"type": "labelled", "key": "E03"},
               opened("E04", "M0", "E03"), {"type": "labelled", "key": "E04"},
               # Stopped while the cuff was inflating: no row in the cuff log.
               opened("E05", "M1"), {"type": "attempt_aborted", "key": "E05",
                                     "inflated": True}, opened("E06", "M2")]
    journal = tmp_path / "session_journal.jsonl"
    journal.write_text("".join(json.dumps(e) + "\n" for e in entries), encoding="utf-8")
    assert slots_pressed(tmp_path) == {"M0": 2, "M1": 1, "M2": 0}
    journal.write_text(json.dumps(entries[0]) + "\n", encoding="utf-8")
    assert slots_pressed(tmp_path) is None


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
        "SUB002,S001,1,2027-02-20,2,0,0,done,chỉ đo lúc nghỉ",
        "SUB002,S002,1,2027-03-02,2,0,0,done,chỉ đo lúc nghỉ")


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
    # During the collection a visit may still be open.
    path = _plan(tmp_path, [*PLAN[:3], "SUB002,S002,1,2027-03-02,2,0,0,,chỉ đo lúc nghỉ"])
    assert read_planned_visits(path, open_visits=True)["SUB002", "S002"]["outcome"] == ""
    with pytest.raises(SessionIndexError, match="line 5 needs"):
        read_planned_visits(path)


@pytest.mark.parametrize("line, new, message", [
    (0, "SUB001,S001,0,01/03/2027,2,1,1,done,", "line 2 needs"),
    (0, "SUB001,S001,0,2027-03-01,2,1,,done,", "line 2 needs"),
    (0, "SUB001,S001,0,2027-03-01,2,-1,1,done,", "line 2 needs"),
    (0, "SUB001,S001,0,2027-03-01,1,1,1,done,", "line 2 needs"),
    (0, "SUB001,S001,0,2027-03-01,2,1,11,done,", "line 2 needs"),
    (0, "SUB001,S001,0,2027-03-01,2,1,0,done,", "line 2 needs .* a reason"),
    (0, "SUB001,S001,-1,2027-03-01,2,1,1,done,", "line 2 needs"),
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
    measured = {(s, n): {"subject_id": s, "session_id": n, "pilot": s == "SUB002"}
                for s, n in (("SUB001", "S001"), ("SUB002", "S001"), ("SUB002", "S002"))}
    check_planned_visits(plan, measured)
    with pytest.raises(SessionIndexError, match="not measured \\[\\('SUB002', 'S002'\\)\\]"):
        check_planned_visits(plan, dict(list(measured.items())[:-1]))
    for more in ("SUB001", "SUB003"):                      # written as missed, not written
        with pytest.raises(SessionIndexError, match=f"not planned as done .*{more}.*S002"):
            check_planned_visits(plan, {**measured, (more, "S002"): {"pilot": False}})
    with pytest.raises(SessionIndexError, match="pilot differs from the visits of \\['SUB001'"):
        check_planned_visits(plan, {k: {**i, "pilot": True} for k, i in measured.items()})
    # SYNTHETIC rows without an index: the visits are those of the rows.
    check_planned_visits(plan, dict.fromkeys(measured))


def test_pressed_cuffs_never_exceed_the_plan(tmp_path):
    plan = read_planned_visits(_plan(tmp_path))
    key = ("SUB001", "S001")
    measured = {k: {"pilot": k[0] == "SUB002"} for k, row in plan.items()
                if row["outcome"] == "done"}

    def cuffs(*phases, **more):
        return [{"subject_id": key[0], "session_id": key[1], "phase": p, **more}
                for p in phases]
    rows = cuffs("M0", "M0", "M1") + cuffs("M0", repeat_of_event_id="E02")
    got = check_planned_visits(plan, measured, rows)
    assert got[key] == {**plan[key], "pressed": {"M0": 2, "M1": 1, "M2": 0}}
    assert got["SUB001", "S002"]["pressed"] == {"M0": 0, "M1": 0, "M2": 0}
    # M2 was stopped while the cuff was inflating: only the journal knows.
    counted = {**measured, key: {"pilot": False, "slots_pressed": {"M0": 2, "M1": 1, "M2": 1}}}
    assert check_planned_visits(plan, counted, rows)[key]["pressed"]["M2"] == 1
    with pytest.raises(SessionIndexError, match="than planned: .*'SUB001', 'S001', 'M0'"):
        check_planned_visits(plan, measured, [*rows, *cuffs("M0")])
    # SUB002 was planned without maneuvers.
    counted["SUB002", "S001"] = {"pilot": True, "slots_pressed": {"M0": 2, "M1": 1, "M2": 0}}
    with pytest.raises(SessionIndexError, match="than planned: .*'SUB002', 'S001', 'M1'"):
        check_planned_visits(plan, counted, rows)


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


def test_corrections_are_counted_without_their_values(tmp_path):
    # SAP v1 section 2: what was corrected, when, and which label moved to another attempt.
    signed = {"type": "cuff_log_corrected", "reason": "gõ nhầm", "by": "NV1",
              "checked_by": "NV2"}
    entries = [{**signed, "index_revision": None, "after_ingest": False, "t_utc": "T1",
                "label_changes": [],
                "changes": [{"event_id": "E01", "column": "sbp_mmhg", "old": 128,
                             "new": 124}]},
               {"type": "cuff_log_locked", "sha256": "x"},
               # Ingested, but the app stopped before it wrote the index.
               {**signed, "index_revision": None, "after_ingest": True, "t_utc": "T2",
                "label_changes": [{"slot": "E02", "old": "E02", "new": "E03"}],
                "changes": [{"event_id": "E02", "column": "status", "old": "valid",
                             "new": "no_result"},
                            {"event_id": "E02", "column": "sbp_mmhg", "old": 119,
                             "new": None}]}]
    (tmp_path / "session_journal.jsonl").write_text(
        "".join(json.dumps(e) + "\n" for e in entries), encoding="utf-8")
    found, moved = corrections(tmp_path), label_changes(tmp_path)
    assert found[0] == {"event_id": "E01", "column": "sbp_mmhg", "old": 128, "new": 124,
                        "reason": "gõ nhầm", "by": "NV1", "checked_by": "NV2",
                        "index_revision": None, "after_ingest": False, "t_utc": "T1"}
    assert [c["after_ingest"] for c in found] == [False, True, True]
    assert moved == [{"slot": "E02", "old": "E02", "new": "E03", "index_revision": None,
                      "after_ingest": True, "t_utc": "T2"}]
    counted = correction_counts([
        {**INDEX, "corrections": [], "label_changes": []},
        {**INDEX, "session_id": "S002", "corrections": found, "label_changes": moved}])
    assert counted == [{"subject_id": "SUB001", "session_id": "S002",
                        "columns": ["sbp_mmhg", "status"], "values": 3,
                        "after_an_ingest": 2, "label_changes": moved}]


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
