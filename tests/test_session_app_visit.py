"""Session app ledger (software/session_app/visit.py): SYNTHETIC known answers."""

import copy
import json
import random
from pathlib import Path

import pytest

from software.device import session_ingest as si
from software.session_app.visit import NeedsConfirmation, Visit, VisitError
from tests.device_fixtures import write_cuff_log

ROOT = Path(__file__).resolve().parents[1]


def config(version):
    path = ROOT / f"configs/session_app/session_app_{version}.json"
    return json.loads(path.read_text(encoding="utf-8"))


CONFIG = config("v2")


def visit(session="S001", **kw):
    v = Visit("SUB001", session, CONFIG, **kw)
    v.start(0.0)
    v.recording_started("rec1", 0.0)
    v.device_session(1, 0.0)
    return v


def mark(v, kind, t, ordinal, **fields):
    """A code-4 mark that goes through: queued, inbox line, acked, event."""
    m = v.send_mark(kind, t, **fields)
    if m is None:
        return None
    v.mark_line(m["id"], m["id"], t)
    v.command_outcome(m["id"], "acked", t + 0.1, result="ok")
    return v.device_event(4, ordinal, t + 0.2)


def screening(v, t=0.0, right=(118, 76), left=(116, 75)):
    """Both arms, right first; the actions of the second reading."""
    for n, (sbp, dbp) in enumerate((right, left)):
        v.open("SCREEN", t + 200 * n)
        actions = v.label("valid", t + 200 * n + 60, sbp=sbp, dbp=dbp)
    return actions


def valid(v, t, sbp=120, dbp=80, pulse=66, **kw):
    """A complete valid label: the result was shown, the pulse is there."""
    v.result_shown(t)
    return v.label("valid", t, sbp=sbp, dbp=dbp, pulse=pulse, **kw)


def cuff(v, phase, t, t0, end, status="valid", sbp=120, dbp=78, motion=None, **kw):
    """One attempt at time ``t``: open, (motion mark with its event ordinal), t0,
    cuff_end, label. The planned t0 is the t0 time, so no deviation reason."""
    kw.setdefault("planned_t0_s", t + 10)
    v.open(phase, t, **kw)
    if motion is not None:
        assert mark(v, "motion", t + 1, motion) == "motion"
    v.device_event(1, t0, t + 10)
    v.device_event(2, end, t + 60)
    if status == "valid":
        return valid(v, t + 70, sbp, dbp)
    return v.label(status, t + 70)


def two_m0(v):
    """The two scheduled M0 readings; the next cuff can start at 600."""
    cuff(v, "M0", 0, 0, 1)
    cuff(v, "M0", 300, 2, 3)


def test_full_first_session_gives_a_cuff_log_the_ingest_reads(tmp_path):
    v = visit()
    screening(v)
    cuff(v, "M0", 400, 0, 1)
    cuff(v, "M0", 700, 2, 3)
    assert mark(v, "phase_M1", 1000, 4) == "phase_M1"
    cuff(v, "M1", 1850, 5, 6, sbp=114, dbp=74)
    mark(v, "phase_M2", 2300, 7, start_number=4021)
    cuff(v, "M2", 2390, 8, 9, sbp=130, dbp=84)
    v.m2_final(3930, 2480)
    assert v.inflations() == 6 and v.cap() == 8
    rows = v.cuff_log_rows()
    # Screening stays out of the cuff log; event ids number the M0-M2 attempts.
    assert [(r["event_id"], r["phase"], r["t0_event_ordinal"], r["cuff_end_event_ordinal"],
             r["phase_mark_event_ordinal"]) for r in rows] == [
        ("E01", "M0", "0", "1", ""), ("E02", "M0", "2", "3", ""),
        ("E03", "M1", "5", "6", "4"), ("E04", "M2", "8", "9", "7")]
    log = write_cuff_log(tmp_path / "cuff_log.csv", rows, v2=True)
    cuffs = si.read_cuff_log(log, "rec1")
    assert [c["event_id"] for c in cuffs] == ["E01", "E02", "E03", "E04"]
    assert cuffs[2]["phase_mark_event_ordinal"] == 4 and cuffs[3]["sbp_mmhg"] == 130
    assert v.exceptions() == []
    assert v.journal[0]["version"] == "session-app-journal-v2"


def test_plan_runs_in_order():
    v = visit()
    with pytest.raises(VisitError, match="screening"):
        v.open("M0", 0)
    screening(v)
    with pytest.raises(VisitError, match="M1 comes after"):
        v.open("M1", 400)
    with pytest.raises(VisitError, match="M2 comes after the 2 M0"):
        visit("S002").open("M2", 0)
    v = visit("S002")
    cuff(v, "M0", 0, 0, 1)
    cuff(v, "M0", 300, 2, 3)
    with pytest.raises(VisitError, match="M2 comes after M1"):
        v.open("M2", 600)
    cuff(v, "M1", 600, 4, 5)
    with pytest.raises(VisitError, match="before M1"):
        v.open("M0", 900, repeat_of="E01", repeat_reason="observed_motion")


def test_motion_counts_only_when_its_event_comes_before_t0(tmp_path):
    v = visit("S002")
    cuff(v, "M0", 0, 1, 2, motion=0)
    assert v.attempt("E01").motion
    with pytest.raises(VisitError, match="rest at least 120 s"):
        v.open("M0", 100, repeat_of="E01", repeat_reason="observed_motion")
    cuff(v, "M0", 300, 3, 4, repeat_of="E01", repeat_reason="observed_motion")
    # A motion mark sent before t0 whose event comes after t0 gives no repeat.
    v.open("M0", 600, planned_t0_s=605)
    m = v.send_mark("motion", 601)
    v.mark_line(m["id"], m["id"], 601)
    v.device_event(1, 5, 605)                    # t0 first
    v.command_outcome(m["id"], "acked", 606, result="ok")
    v.device_event(4, 6, 607)                    # then the motion event
    assert not v.attempt("E03").motion
    assert any(e.get("kind") == "motion_event_after_t0" for e in v.journal)
    v.device_event(2, 7, 650)
    valid(v, 660, 118, 76)
    # Motion pressed after t0: a deviation, nothing is sent.
    v.open("M1", 900)
    v.device_event(1, 8, 905)
    assert v.mark_motion(906) is False
    assert v.journal[-1]["kind"] == "motion_after_t0"
    rows = {r["event_id"]: r for r in v.cuff_log_rows()}
    assert rows["E02"]["repeat_of_event_id"] == "E01"
    si.read_cuff_log(write_cuff_log(tmp_path / "log.csv", list(rows.values()), v2=True),
                     "rec1")


def test_marks_go_one_at_a_time_and_a_lost_event_never_shifts_the_next():
    v = visit("S002")
    cuff(v, "M0", 0, 0, 1)
    cuff(v, "M0", 300, 2, 3)
    m1 = v.send_mark("phase_M1", 600)
    v.mark_line(m1["id"], 1, 600)
    with pytest.raises(VisitError, match="still waiting"):
        v.send_mark("event", 601)
    v.command_outcome(1, "acked", 600.1, result="ok")
    v.tick(603)                                  # within the event timeout
    assert v.unresolved_mark() is m1
    v.tick(606)                                  # acked, no 0xC1 within 5 s: lost
    assert m1["state"] == "event_lost"
    # No new mark for a while: a late M1 event then finds nothing waiting.
    with pytest.raises(VisitError, match="wait"):
        v.send_mark("event", 610)
    assert v.device_event(4, 4, 612) is None     # the late M1 event: unmatched
    assert "M1" not in v.phase_marks
    m2 = v.send_mark("event", 617, event_type="ho")
    v.mark_line(m2["id"], 2, 617)
    v.command_outcome(2, "acked", 617.1, result="ok")
    assert v.device_event(4, 5, 617.2) == "event"
    # An outcome of the same line number in another recording is not this mark's.
    m5 = v.send_mark("event", 618)
    v.mark_line(m5["id"], 1, 618)
    v.command_outcome(1, "rejected", 618.1, recording="other_recording")
    assert m5["state"] == "queued"
    v.command_outcome(1, "acked", 618.2, result="ok")
    v.device_event(4, 6, 618.3)
    # A failed command resolves its mark at once.
    m3 = v.send_mark("event", 620)
    v.mark_line(m3["id"], 3, 620)
    v.command_outcome(3, "unknown", 623)
    assert m3["state"] == "failed" and v.unresolved_mark() is None
    # No outcome at all within 10 s resolves it too.
    m4 = v.send_mark("event", 630)
    v.tick(641)
    assert m4["state"] == "no_outcome"


def test_prerequisites_count_real_inflations_and_maneuver_starts_follow_the_plan():
    v = visit()
    for t in (0, 10):
        v.open("SCREEN", t)
        v.abort(t + 1, "cuff not placed", inflated=False)
    with pytest.raises(VisitError, match="screening"):
        v.open("M0", 20)                     # two cancelled screenings are not two done
    w = visit("S002")
    w.open("M0", 0)
    w.abort(1, "opened by mistake", inflated=False)
    cuff(w, "M0", 10, 0, 1)
    with pytest.raises(VisitError, match="M1 comes after"):
        w.send_mark("phase_M1", 300)          # breathing cannot start before two M0
    cuff(w, "M0", 300, 2, 3)
    mark(w, "phase_M1", 600, 4)
    with pytest.raises(VisitError, match="before M1"):
        w.open("M0", 700, repeat_of="E02", repeat_reason="observed_motion")


def restarted():
    """E01 opened, then an MCU restart before the app saw a t0."""
    v = visit("S002")
    v.open("M0", 0, planned_t0_s=10)
    v.device_session(2, 5)
    return v


def test_an_mcu_restart_before_t0_leaves_the_attempt_to_the_operator():
    """The cuff may have run already, its t0 lost with the restart: only the operator
    knows (changed 2026-12-24; it was closed as not inflated)."""
    v = restarted()
    assert v.open_attempt.key == "E01" and v.inflations() == 0
    assert v.reminders(6) == [("close_after_restart", "E01")]
    # A t0 of the new MCU session, perhaps before the LED lock is confirmed, is not its t0.
    assert v.device_event(1, 0, 20) is None
    assert v.journal[-1]["type"] == "t0_after_restart" and v.attempt("E01").t0_s is None
    # The cuff had run: its result still counts and still stops the visit.
    v.request_cuff_end(50)
    v.result_shown(55)
    assert v.label("valid", 60, sbp=185, dbp=90, pulse=70) == ["stop_visit", "skip_maneuvers"]
    assert v.stopped and v.inflations() == 1 and v.cuff_log_rows() == []
    assert v.exceptions() == [{"key": "E01", "why": "no_t0", "status": "valid",
                               "aborted": None}]
    # It had run without a result: the cap and the 120 s of rest count it.
    v = restarted()
    v.abort(60, "no result, MCU restart", inflated=True)
    assert v.inflations() == 1
    with pytest.raises(VisitError, match="rest at least 120 s"):
        v.open("M0", 100)
    # It had not run: a new attempt in the new MCU session takes its slot.
    v = restarted()
    v.abort(10, "MCU restart", inflated=False)
    assert v.inflations() == 0
    v.open("M0", 10)
    v.device_event(1, 0, 20)
    assert v.attempt("E02").device_session_id == 2


def test_an_mcu_restart_touches_no_attempt_that_has_its_t0_or_needs_none():
    v = visit("S002")
    v.open("M0", 0)
    v.device_event(1, 0, 10)
    v.device_session(2, 20)
    assert not v.open_attempt.restarted and v.reminders(30) == []
    assert valid(v, 60) == [] and len(v.cuff_log_rows()) == 1
    v = visit()
    v.open("SCREEN", 0)                          # a screening cuff has no t0
    v.device_session(2, 5)
    assert not v.open_attempt.restarted and v.reminders(30) == []
    assert v.label("valid", 60, sbp=118, dbp=76) == []


def test_repeat_rules():
    v = visit("S002")
    cuff(v, "M0", 0, 0, 1, status="no_result")
    cuff(v, "M0", 300, 2, 3)
    with pytest.raises(VisitError, match="no motion was marked"):
        v.open("M0", 600, repeat_of="E02", repeat_reason="observed_motion")
    with pytest.raises(VisitError, match="has a result"):
        v.open("M0", 600, repeat_of="E02", repeat_reason="no_result")
    with pytest.raises(VisitError, match="every M0 slot"):
        v.open("M0", 600)
    cuff(v, "M0", 600, 4, 5, status="no_result", repeat_of="E01",
         repeat_reason="no_result")
    with pytest.raises(VisitError, match="already repeated"):
        v.open("M0", 900, repeat_of="E01", repeat_reason="no_result")
    cuff(v, "M0", 900, 6, 7, repeat_of="E03", repeat_reason="no_result")
    v.attempt("E04").status = "no_result"
    with pytest.raises(VisitError, match="at most 2 repeats"):
        v.open("M0", 1200, repeat_of="E04", repeat_reason="no_result")
    cuff(v, "M1", 1200, 8, 9, status="no_result")
    with pytest.raises(VisitError, match="repeats only at"):
        v.open("M1", 1500, repeat_of="E05", repeat_reason="no_result")
    # A labelled original without a board t0 has no cuff-log row: no repeat of it.
    w = visit("S002")
    w.open("M0", 0)
    w.label("no_result", 60)
    with pytest.raises(VisitError, match="no board t0"):
        w.open("M0", 300, repeat_of="E01", repeat_reason="no_result")


def test_caps_screening_and_time_limit():
    assert visit("S001").cap() == 8 and visit("S002").cap() == 6
    assert visit("S002", m0_only=True).cap() == 4 and visit("S001", m0_only=True).cap() == 6
    with pytest.raises(VisitError, match="only in session 1"):
        visit("S002").open("SCREEN", 0)
    v = visit("S001")
    v.open("SCREEN", 0)
    assert v.inflations() == 0                   # opening is not an inflation
    v.label("valid", 30, sbp=120, dbp=80)
    v.open("SCREEN", 200)
    v.abort(210, "cuff not placed", inflated=False)
    v.open("SCREEN", 220)                        # the slot was not used
    v.label("valid", 250, sbp=121, dbp=80)
    with pytest.raises(VisitError, match="both screening"):
        v.open("SCREEN", 500)
    with pytest.raises(VisitError, match="M1 is not done|only M0"):
        visit("S002", m0_only=True).open("M1", 0)
    # The 120-minute cap refuses a new start.
    w = visit("S002")
    with pytest.raises(VisitError, match="visit cap"):
        w.open("M0", 7200)


def test_led_lock_gates_measurement_attempts():
    v = visit("S001", require_led_lock=True)
    v.open("SCREEN", 0)                          # screening needs no PPG
    v.label("valid", 30, sbp=120, dbp=80)
    v.open("SCREEN", 200)
    v.label("valid", 230, sbp=120, dbp=80)
    with pytest.raises(VisitError, match="locked LED codes"):
        v.open("M0", 400)
    v.set_led_ready(True, 401, "0xD3 ok and 0xD2 generation 3")
    v.open("M0", 402)
    v.abort(403, "test", inflated=False)
    v.device_session(2, 404)                     # MCU restart: confirm again
    assert not v.led_ready
    with pytest.raises(VisitError, match="locked LED codes"):
        v.open("M0", 405)


def test_readjust_once_marks_every_row():
    v = visit("S002", require_led_lock=True)
    v.set_led_ready(True, 0)
    cuff(v, "M0", 0, 0, 1)
    v.start_readjust(100, {"green_ceiling_share": 0.08})
    assert not v.led_ready
    with pytest.raises(VisitError, match="already readjusted"):
        v.start_readjust(110, {})
    v.recording_started("rec2", 150)
    v.device_session(7, 150)
    v.set_led_ready(True, 160)
    cuff(v, "M0", 300, 0, 1)
    assert {r["led_readjusted"] for r in v.cuff_log_rows()} == {"1"}
    with pytest.raises(VisitError, match="later session"):
        visit("S001").start_readjust(0, {})
    w = visit("S002")
    w.stop_visit(10)
    with pytest.raises(VisitError, match="session was stopped"):
        w.start_readjust(20, {})


def test_safety_stops_are_latched_at_once():
    # (a) any reading, screening included, >= 180/110 stops the session at once.
    v = visit("S001")
    v.open("SCREEN", 0)
    assert v.label("valid", 30, sbp=181, dbp=100, confirm=True) == ["stop_visit"]
    assert v.stopped and v.attempt("SCR1").safety_stop
    with pytest.raises(VisitError, match="stopped"):
        v.open("SCREEN", 400)
    v.stop_reason(50, "reading reported to the medical contact")
    # A device error stops at once too and flags its attempt.
    v = visit("S002")
    assert cuff(v, "M0", 0, 0, 1, status="device_error") == ["stop_visit"]
    assert v.stopped and v.attempt("E01").safety_stop
    # (b) a mean of the M0 readings >= 140/90 takes M1 and M2 out.
    v = visit("S002")
    assert cuff(v, "M0", 0, 0, 1, sbp=150, dbp=85) == ["skip_maneuvers"]
    cuff(v, "M0", 300, 2, 3, sbp=136, dbp=85)
    assert v.maneuvers_skipped() and v.cap() == 4
    with pytest.raises(VisitError, match="M1 is not done"):
        v.open("M1", 600)
    with pytest.raises(VisitError, match="M2 is not done"):
        v.send_mark("phase_M2", 600, start_number=4021)
    # A manual stop latches before any reason; the open attempt is flagged.
    v = visit("S002")
    cuff(v, "M0", 0, 0, 1)
    cuff(v, "M0", 300, 2, 3)
    v.open("M1", 600)
    v.stop_visit(610)
    assert v.stopped and v.open_attempt.safety_stop
    # Stopping only M1 flags the open M1 attempt and refuses another.
    v = visit("S002")
    cuff(v, "M0", 0, 0, 1)
    cuff(v, "M0", 300, 2, 3)
    v.open("M1", 600)
    v.stop_maneuver("M1", 610, "dizziness")
    assert v.open_attempt.safety_stop
    v.abort(620, "maneuver stopped before the cuff", inflated=False)
    with pytest.raises(VisitError, match="M1 was stopped"):
        v.open("M1", 950)
    v.open("M2", 950)                            # M2 still possible after a stopped M1


def test_labels_are_checked_and_extremes_confirmed():
    v = visit("S002")
    v.open("M0", 0, planned_t0_s=10)
    v.device_event(1, 0, 50)
    v.device_event(2, 1, 100)
    with pytest.raises(VisitError, match="DBP must be below SBP"):
        v.label("valid", 110, sbp=80, dbp=90)
    with pytest.raises(VisitError, match="only a valid result"):
        v.label("no_result", 110, sbp=120)
    with pytest.raises(VisitError, match="give the reason"):
        v.label("valid", 110, sbp=120, dbp=80)
    with pytest.raises(NeedsConfirmation) as exc:
        v.label("valid", 110, sbp=210, dbp=80, pulse=35, deviation_reason="needed rest")
    assert (exc.value.fields, exc.value.missing) == (["sbp_mmhg"], [])
    assert v.open_attempt is not None
    actions = v.label("valid", 110, sbp=210, dbp=80, pulse=35, confirm=True,
                      deviation_reason="needed rest")
    assert actions == ["stop_visit", "skip_maneuvers"]


def test_planned_times_follow_the_plan():
    v = visit("S002")
    v.rest_started(0)
    assert v.open("M0", 5).planned_t0_s == 600
    v.device_event(1, 0, 600)
    v.device_event(2, 1, 650)
    valid(v, 660)
    assert v.open("M0", 775).planned_t0_s == 770       # cuff end + 120 s rest
    v.device_event(1, 2, 776)
    v.device_event(2, 3, 820)
    valid(v, 830)
    mark(v, "phase_M1", 1000, 4)
    assert v.open("M1", 1001).planned_t0_s == 1840     # 14 minutes into M1


def test_mcu_restart_and_stray_events(tmp_path):
    v = visit("S002")
    v.device_event(1, 0, 0)
    assert v.journal[-1]["type"] == "t0_outside_attempt"
    v.open("M0", 10)
    v.device_event(1, 1, 20)
    v.false_t0(25, "pressed twice")
    assert v.inflations() == 0
    v.device_event(1, 2, 30)
    m = v.send_mark("event", 31, note="cough")
    v.device_session(2, 40)                      # MCU restart: the waiting mark resolves
    assert m["state"] == "mcu_restart"
    assert v.journal[-1]["type"] == "mcu_restart"
    v.device_event(2, 0, 80)
    assert v.journal[-1]["type"] == "cuff_end_outside_attempt"
    valid(v, 90)
    cuff(v, "M0", 300, 1, 2)
    rows = v.cuff_log_rows()
    assert [(r["device_session_id"], r["t0_event_ordinal"], r["cuff_end_event_ordinal"])
            for r in rows] == [("1", "2", ""), ("2", "1", "2")]
    si.read_cuff_log(write_cuff_log(tmp_path / "log.csv", rows, v2=True), "rec1")


def test_exceptions_and_slots():
    v = visit("S002")
    v.open("M0", 0)
    v.abort(5, "opened by mistake", inflated=False)
    with pytest.raises(VisitError, match="say whether"):
        v.open("M0", 6) and v.abort(7, "x", inflated=None)
    v.abort(8, "again", inflated=False)
    v.open("M0", 10)
    valid(v, 60)                                # inflated, the board t0 was missed
    v.open("M0", 300)
    v.device_event(1, 0, 310)
    v.abort(320, "participant moved off the chair", inflated=True)
    assert v.exceptions() == [{"key": "E03", "why": "no_t0", "status": "valid",
                               "aborted": None},
                              {"key": "E04", "why": "no_label",
                               "aborted": "participant moved off the chair"}]
    assert v.cuff_log_rows() == []
    assert v.inflations() == 2


def test_reminders():
    v = visit("S002")
    v.open("M0", 0, planned_t0_s=5)
    assert ("cuff_in_s", 3) in v.reminders(2)
    v.device_event(1, 0, 10)
    assert v.reminders(100) == []
    assert v.reminders(130) == [("press_cuff_end", "E01")]
    v.device_event(2, 1, 140)
    valid(v, 150)
    assert v.reminders(200) == [("rest_s_left", 60)]
    assert ("visit_time_warning", None) in v.reminders(6000)
    assert ("visit_cap_reached", None) in v.reminders(7200)


# -- rules of session-app-v2 (2026-12-23) ---------------------------------------------
def test_a_lower_reading_never_brings_the_maneuvers_back():
    v = visit("S002")
    assert cuff(v, "M0", 0, 0, 1, sbp=138, dbp=80, motion=9) == []
    assert cuff(v, "M0", 300, 2, 3, sbp=144, dbp=80) == ["skip_maneuvers"]
    # The repeat of E01 takes the mean down to 136; M1 and M2 stay out.
    assert cuff(v, "M0", 600, 4, 5, sbp=126, dbp=78, repeat_of="E01",
                repeat_reason="observed_motion") == []
    assert v.maneuvers_skipped() and v.cap() == 4
    with pytest.raises(VisitError, match="M1 is not done"):
        v.send_mark("phase_M1", 900)
    assert [e["key"] for e in v.journal if e["type"] == "maneuvers_skipped"] == ["E02"]
    # DBP alone is enough, and the rule looks at M0 only.
    v = visit("S002")
    assert cuff(v, "M0", 0, 0, 1, sbp=120, dbp=90) == ["skip_maneuvers"]
    v = visit("S002")
    two_m0(v)
    assert cuff(v, "M1", 600, 4, 5, sbp=160, dbp=95) == []
    assert not v.maneuvers_skipped()


def test_nothing_missing_holds_back_a_safety_stop():
    v = visit("S002")
    v.open("M0", 0, planned_t0_s=10)
    v.device_event(1, 0, 90)                     # late cuff, no reason, no pulse, no time
    assert v.label("valid", 150, sbp=182, dbp=100) == ["stop_visit", "skip_maneuvers"]
    entry = next(e for e in v.journal if e["type"] == "labelled")
    assert entry["safety_stop"] and entry["missing"] == ["pulse_rate_bpm", "result_shown"]
    assert v.attempt("E01").safety_stop and v.stopped
    v = visit("S002")
    v.open("M0", 0, planned_t0_s=10)
    v.device_event(1, 0, 90)
    assert v.label("device_error", 150) == ["stop_visit"]
    # A reading outside the usual range may be a typing error: it is still asked.
    v = visit("S002")
    v.open("M0", 0)
    with pytest.raises(NeedsConfirmation) as exc:
        v.label("valid", 60, sbp=230, dbp=80)
    assert exc.value.fields == ["sbp_mmhg"] and not v.stopped


def test_a_label_without_pulse_or_result_time_is_asked_for():
    v = visit("S002")
    v.open("M0", 0)
    v.device_event(1, 0, 10)
    v.device_event(2, 1, 60)
    with pytest.raises(NeedsConfirmation) as exc:
        v.label("valid", 70, sbp=120, dbp=80)
    assert exc.value.fields == [] and exc.value.missing == ["pulse_rate_bpm",
                                                            "result_shown"]
    assert v.journal[-1]["type"] == "label_needs_confirmation"
    v.result_shown(70)
    with pytest.raises(NeedsConfirmation) as exc:
        v.label("valid", 70, sbp=120, dbp=80)
    assert exc.value.missing == ["pulse_rate_bpm"]
    assert v.label("valid", 71, sbp=120, dbp=80, confirm=True) == []
    # Screening readings and an attempt without a result need neither.
    v = visit("S001")
    v.open("SCREEN", 0)
    assert v.label("valid", 60, sbp=118, dbp=76) == []
    v = visit("S002")
    v.open("M0", 0)
    assert v.label("no_result", 60) == []


@pytest.mark.parametrize("gap_s, device_us, counts", [
    (59.0, None, True), (60.0, None, True), (61.0, None, False),
    # The device clock decides when both events carry it: the PC saw them 5 s apart.
    (5.0, (1_000_000, 61_000_000), True), (5.0, (1_000_000, 61_200_000), False),
])
def test_motion_counts_within_60_s_before_t0(gap_s, device_us, counts):
    v = visit("S002")
    v.open("M0", 0, planned_t0_s=10 + gap_s)
    m = v.send_mark("motion", 9)
    v.mark_line(m["id"], 1, 9)
    v.command_outcome(1, "acked", 9.5, result="ok")
    times = device_us or (None, None)
    v.device_event(4, 0, 10, t_us=times[0])
    v.device_event(1, 1, 10 + gap_s, t_us=times[1])
    assert v.attempt("E01").motion is counts
    v.device_event(2, 2, 120)
    valid(v, 130)
    late = [e for e in v.journal if e.get("kind") == "motion_outside_window"]
    assert len(late) == (not counts)
    if counts:
        v.open("M0", 400, repeat_of="E01", repeat_reason="observed_motion")
    else:
        with pytest.raises(VisitError, match="no motion was marked in the 60 s"):
            v.open("M0", 400, repeat_of="E01", repeat_reason="observed_motion")


def test_a_false_t0_does_not_lose_the_motion_mark():
    v = visit("S002")
    v.open("M0", 0, planned_t0_s=40)
    assert mark(v, "motion", 1, 0) == "motion"
    v.device_event(1, 1, 20)
    v.false_t0(22, "pressed by mistake")
    assert v.attempt("E01").motion and v.attempt("E01").t0_s is None
    v.device_event(1, 2, 40)
    assert v.attempt("E01").motion
    w = visit("S002")
    w.open("M0", 0, planned_t0_s=90)
    mark(w, "motion", 1, 0)
    w.device_event(1, 1, 20)
    w.false_t0(22, "pressed by mistake")
    w.device_event(1, 2, 90)                     # the real t0 is 89 s after the mark
    assert not w.attempt("E01").motion


def test_screening_measures_the_right_arm_then_the_left():
    v = visit("S001")
    assert v.screening_arms_left() == ["right", "left"]
    v.open("SCREEN", 0)
    v.abort(5, "cuff not placed", inflated=False)
    assert v.open("SCREEN", 10).arm == "right"   # that arm was not measured yet
    v.label("valid", 60, sbp=131, dbp=80)
    assert v.interarm() is None and v.screening_arms_left() == ["left"]
    with pytest.raises(VisitError, match="rest at least 120 s"):
        v.open("SCREEN", 100)
    v.open("SCREEN", 200)
    assert v.label("valid", 260, sbp=121, dbp=79) == ["report_interarm"]
    assert v.interarm() == {"right": [131, 80], "left": [121, 79],
                            "sbp_difference_mmhg": 10, "interarm_diff": True}
    entry = next(e for e in v.journal if e["type"] == "interarm")
    assert entry["interarm_diff"] and entry["sbp_difference_mmhg"] == 10
    v = visit("S001")
    assert screening(v, right=(118, 76), left=(127, 80)) == []     # 9 mmHg: no flag
    assert v.interarm()["interarm_diff"] is False


def test_the_left_arm_can_be_left_out_for_a_reason():
    v = visit("S001")
    v.open("SCREEN", 0)
    v.label("valid", 60, sbp=118, dbp=76)
    with pytest.raises(VisitError, match="a reason is needed"):
        v.skip_left_arm(70, " ")
    with pytest.raises(VisitError, match="screening"):
        v.open("M0", 300)
    v.skip_left_arm(80, "arteriovenous fistula")
    assert v.cap() == 7 and v.interarm() is None and v.screening_arms_left() == []
    with pytest.raises(VisitError, match="both screening"):
        v.open("SCREEN", 300)
    v.open("M0", 300)
    v = visit("S001")
    screening(v)
    with pytest.raises(VisitError, match="already measured"):
        v.skip_left_arm(500, "too late")
    with pytest.raises(VisitError, match="only in session 1"):
        visit("S002").skip_left_arm(0, "x")


def test_the_r_wave_is_checked_in_every_recording_before_m0():
    v = visit("S001", require_ecg_check=True)
    screening(v)                                  # screening needs no ECG
    assert ("check_r_wave", None) in v.reminders(300)
    with pytest.raises(VisitError, match="R wave was not checked"):
        v.open("M0", 400)
    with pytest.raises(VisitError, match="points down"):
        v.check_ecg(False, 401)
    with pytest.raises(VisitError, match="R wave was not checked"):
        v.open("M0", 402)
    v.check_ecg(True, 403)
    assert ("check_r_wave", None) not in v.reminders(403)
    cuff(v, "M0", 404, 0, 1)
    v.recording_started("rec2", 600)              # the leads may have moved
    v.device_session(1, 600)
    with pytest.raises(VisitError, match="R wave was not checked"):
        v.open("M0", 700)
    v.check_ecg(False, 701, reason="leads checked, small R wave")
    v.open("M0", 702)
    assert [e["upright"] for e in v.journal if e["type"] == "ecg_check"] == [True, False]
    with pytest.raises(VisitError, match="say whether"):
        v.check_ecg(None, 703)


def test_m2_waits_five_minutes_after_m1():
    v = visit("S002")
    two_m0(v)
    mark(v, "phase_M1", 600, 4)
    cuff(v, "M1", 1440, 5, 6)                     # cuff over at 1500 = end of breathing
    assert v.m1_end_s() == 1500
    assert ("m2_rest_s_left", 200) in v.reminders(1600)
    with pytest.raises(VisitError, match=r"rest at least 300 s between M1 and M2 \(1 s"):
        v.send_mark("phase_M2", 1799, start_number=4021)
    with pytest.raises(VisitError, match="rest at least 300 s between M1 and M2"):
        v.open("M2", 1799)
    assert not any(k == "m2_rest_s_left" for k, _ in v.reminders(1800))
    assert mark(v, "phase_M2", 1800, 7, start_number=4021) == "phase_M2"
    # The cuff came early: the breathing still counts to its 15 minutes.
    v = visit("S002")
    two_m0(v)
    mark(v, "phase_M1", 600, 4)
    cuff(v, "M1", 1200, 5, 6)
    assert v.m1_end_s() == 1500
    # Stopped before the cuff: the rest runs from the stop; a second stop is no news.
    v = visit("S002")
    two_m0(v)
    mark(v, "phase_M1", 600, 4)
    v.stop_maneuver("M1", 700, "dizziness")
    v.stop_maneuver("M1", 900, "again")
    with pytest.raises(VisitError, match="between M1 and M2"):
        v.send_mark("phase_M2", 990, start_number=4021)
    assert mark(v, "phase_M2", 1000, 5, start_number=4021) == "phase_M2"


def test_m2_numbers_are_checked_and_never_drop_a_label():
    v = visit("S002")
    two_m0(v)
    with pytest.raises(VisitError, match="M2 comes after M1"):
        v.send_mark("phase_M2", 600, start_number=4021)
    v.stop_maneuver("M1", 600, "not wanted")
    for number in (999, 10000, None, "4021"):
        with pytest.raises(VisitError, match="four digits"):
            v.send_mark("phase_M2", 900, start_number=number)
    with pytest.raises(VisitError, match="no M2 starting number"):
        v.m2_final(4000, 900)
    mark(v, "phase_M2", 900, 4, start_number=4021)
    with pytest.raises(VisitError, match="after the M2 cuff"):
        v.m2_final(4000, 950)
    assert v.open("M2", 960).planned_t0_s == 990   # 90 s into the subtraction
    v.device_event(1, 5, 990)
    v.device_event(2, 6, 1040)
    assert ("m2_final_number", None) in v.reminders(1041)
    v.m2_final(4021 - 13 * 7, 1042)
    assert v.m2_numbers == {"start": 4021, "final": 3930, "steps": 7}
    assert ("m2_final_number", None) not in v.reminders(1043)
    v.m2_final(3931, 1044)                         # corrected: does not add up
    assert v.m2_numbers["steps"] is None
    v.m2_final(None, 1045)                         # said none
    assert v.m2_numbers == {"start": 4021, "final": None, "steps": None}
    valid(v, 1050, 131, 84)
    assert [r["event_id"] for r in v.cuff_log_rows()][-1] == "E03"


def test_pilot_is_written_on_every_row():
    for pilot in (False, True):
        v = visit("S002", pilot=pilot)
        two_m0(v)
        assert {r["pilot"] for r in v.cuff_log_rows()} == {str(int(pilot))}
        assert v.journal[0]["pilot"] is pilot
    with pytest.raises(VisitError, match="pilot"):
        visit("S002", pilot=None)


def test_older_configs_keep_the_same_rules():
    for version in ("v0", "v1"):
        cfg = config(version)
        v = Visit("SUB001", "S002", cfg)
        assert {k: v.plan[k] for k in ("rest_m1_m2_s", "motion_window_s",
                                       "interarm_sbp_mmhg", "m1_cuff_at_s")} == {
            k: CONFIG["plan"][k] for k in ("rest_m1_m2_s", "motion_window_s",
                                           "interarm_sbp_mmhg", "m1_cuff_at_s")}
    with pytest.raises(VisitError, match="Config version"):
        Visit("SUB001", "S002", {**CONFIG, "version": "session-app-v9"})


# -- the order of the safety rules (2026-12-23) -----------------------------------------
def test_the_maneuvers_need_a_reading_of_m0():
    # Stopping M1 before it began does not open the way to M2: nothing was judged yet.
    v = visit("S002")
    v.stop_maneuver("M1", 5, "does not want to breathe slowly")
    for step in (lambda: v.send_mark("phase_M2", 10, start_number=4021),
                 lambda: v.open("M2", 10)):
        with pytest.raises(VisitError, match="M2 comes after the 2 M0 attempts"):
            step()
    # Two cuffs without a result neither, until a repeat gives one.
    cuff(v, "M0", 20, 0, 1, status="no_result")
    cuff(v, "M0", 300, 2, 3, status="no_result")
    with pytest.raises(VisitError, match="M2 needs an M0 reading"):
        v.send_mark("phase_M2", 600, start_number=4021)
    cuff(v, "M0", 600, 4, 5, repeat_of="E01", repeat_reason="no_result")
    assert mark(v, "phase_M2", 900, 6, start_number=4021) == "phase_M2"


def one_cuff(planned=10):
    """E01 with its t0 at 10 s, on plan unless ``planned`` says otherwise."""
    v = visit("S002")
    v.open("M0", 0, planned_t0_s=planned)
    v.device_event(1, 0, 10)
    return v


@pytest.mark.parametrize("status, typed, refused, stop", [
    ("valid", {"sbp": 185, "dbp": 90, "pulse": "6O"}, "pulse_rate_bpm must be", "185/90"),
    ("valid", {"sbp": None, "dbp": 112}, "sbp_mmhg must be an integer", "?/112"),
    ("valid", {"sbp": 181, "dbp": "9O"}, "dbp_mmhg must be an integer", "181/?"),
    ("no_result", {"sbp": 190}, "only a valid result", "190/?"),
    ("device_error", {"sbp": 120, "dbp": 80}, "only a valid result", "device error"),
])
def test_a_typing_error_never_holds_back_a_stop(status, typed, refused, stop):
    v = one_cuff()
    with pytest.raises(VisitError, match=refused) as exc:
        v.label(status, 60, **typed)
    assert exc.value.actions[0] == "stop_visit" and stop in v.stopped
    assert v.open_attempt.key == "E01" and v.open_attempt.safety_stop
    # Typed again without the error: the label is kept, nothing is decided twice.
    good = {"sbp": 185, "dbp": 90, "pulse": 60} if status == "valid" else {}
    again = v.label(status, 70, confirm=True, **good)
    assert "stop_visit" not in again and len(v.stops) == 1
    # What was typed first stands, also when the attempt had to be cancelled.
    w = one_cuff()
    with pytest.raises(VisitError):
        w.label(status, 60, **typed)
    w.abort(70, "no result on the machine", inflated=False)
    assert w.stopped == v.stopped and w.inflations() == 1


def test_a_missing_reason_never_holds_back_the_140_90_rule():
    v = one_cuff(planned=100)                    # 90 s before the plan
    with pytest.raises(VisitError, match="give the reason") as exc:
        v.label("valid", 60, sbp=150, dbp=85, pulse=66)
    assert exc.value.actions == ("skip_maneuvers",) and not v.stopped
    v.abort(70, "entered later", inflated=True)
    cuff(v, "M0", 300, 1, 2, sbp=120, dbp=80)
    with pytest.raises(VisitError, match="M1 is not done"):
        v.open("M1", 600)
    # A pulse outside the usual range is asked for after the decision.
    v = one_cuff()
    v.result_shown(50)
    with pytest.raises(NeedsConfirmation) as exc:
        v.label("valid", 60, sbp=150, dbp=85, pulse=20)
    assert exc.value.actions == ("skip_maneuvers",) and v.maneuvers_skipped()
    assert v.label("valid", 60, sbp=150, dbp=85, pulse=20, confirm=True) == []


@pytest.mark.parametrize("status, typed, refused", [
    ("no_result", {"sbp": 155, "dbp": 85}, "only a valid result"),
    ("valid", {"sbp": 155}, "dbp_mmhg must be an integer"),
    ("valid", {"sbp": 155, "dbp": "8O"}, "dbp_mmhg must be an integer"),
    ("valid", {"dbp": 100}, "sbp_mmhg must be an integer"),
])
def test_the_140_90_rule_reads_every_typed_number(status, typed, refused):
    """130/80, then a second M0 reading that takes one of the means to 142.5 or 90: M1 and
    M2 are out, also when the status is wrong or the other number is missing."""
    def second(**numbers):
        v = visit("S002")
        cuff(v, "M0", 0, 0, 1, sbp=130, dbp=80)
        v.open("M0", 300, planned_t0_s=310)
        v.device_event(1, 2, 310)
        with pytest.raises(VisitError, match=refused) as exc:
            v.label(status, 360, **numbers)
        return v, exc.value.actions
    v, actions = second(**typed)
    assert actions == ("skip_maneuvers",) and v.maneuvers_skipped() and not v.stopped
    v.abort(400, "the machine cannot be read", inflated=True)
    with pytest.raises(VisitError, match="M1 is not done"):
        v.send_mark("phase_M1", 700)
    # One below the mean of 140 (or 90) decides nothing.
    v, actions = second(**{k: x - 6 if isinstance(x, int) else x for k, x in typed.items()})
    assert actions == () and not v.maneuvers_skipped()


def test_no_m0_repeat_once_m2_has_begun():
    """M1 stopped before it began, the number of M2 read out, its attempt cancelled: a
    repeat of M0 now would put the phase mark of M2 before its t0."""
    v = visit("S002")
    cuff(v, "M0", 0, 0, 1, status="no_result")
    cuff(v, "M0", 300, 2, 3)
    v.stop_maneuver("M1", 400, "does not want to breathe slowly")
    assert mark(v, "phase_M2", 500, 4, start_number=4021) == "phase_M2"
    v.open("M2", 510)
    v.abort(520, "cuff loose", inflated=False)
    with pytest.raises(VisitError, match="before M1 or M2 starts"):
        v.open("M0", 600, repeat_of="E01", repeat_reason="no_result")
    v.open("M2", 600)


def test_a_t0_after_a_typed_result_is_not_its_t0():
    """The t0 of E01 never came. Its reading must not go with the signal before a t0
    pressed after it (decided 2026-12-24)."""
    v = visit("S002")
    v.open("M0", 0, planned_t0_s=10)
    v.request_cuff_end(45)
    v.result_shown(50)
    assert v.reminders(55) == [("cuff_in_s", -45)]
    with pytest.raises(VisitError, match="pulse_rate_bpm must be"):
        v.label("valid", 60, sbp=122, dbp=78, pulse="6O")
    assert v.reminders(65) == [("close_after_result", "E01")] and v.inflations() == 1
    assert v.device_event(1, 0, 70) is None
    assert v.journal[-1]["type"] == "t0_after_result"
    first = v.attempt("E01")
    assert (first.t0_s, first.deflated_s, first.result_shown_s) == (None, 45, 50)
    assert v.label("valid", 80, sbp=122, dbp=78, pulse=60) == []
    assert v.cuff_log_rows() == [] and [e["why"] for e in v.exceptions()] == ["no_t0"]
    # Cancelled instead: a cuff that gave a number has inflated, whatever is stated.
    v = visit("S002")
    v.open("M0", 0)
    with pytest.raises(VisitError):
        v.label("no_result", 60, sbp=122)
    v.abort(70, "wrong button", inflated=False)
    assert v.inflations() == 1 and v.journal[-1]["stated"] is False
    # Saved by mistake with nothing typed: the attempt still waits for its t0.
    v = visit("S002")
    v.open("M0", 0)
    with pytest.raises(VisitError):
        v.label("valid", 5)
    assert v.device_event(1, 0, 10) == "E01"


def test_the_first_question_is_about_the_blood_pressure_alone():
    """205/85 with pulse 200 and no time of the result: a No meant for the pulse must not
    leave the visit running (decided 2026-12-24)."""
    v = one_cuff()
    with pytest.raises(NeedsConfirmation) as exc:
        v.label("valid", 60, sbp=205, dbp=85, pulse=200)
    assert (exc.value.fields, exc.value.missing) == (["sbp_mmhg"], [])
    assert exc.value.actions == () and not v.stopped
    with pytest.raises(NeedsConfirmation) as exc:
        v.label("valid", 61, sbp=205, dbp=85, pulse=200, confirm=("sbp_mmhg",))
    assert (exc.value.fields, exc.value.missing) == (["pulse_rate_bpm"], [])
    assert exc.value.actions == ("stop_visit", "skip_maneuvers") and "205/85" in v.stopped
    assert v.label("valid", 70, sbp=205, dbp=85, pulse=100, confirm=("sbp_mmhg",)) == []
    # Without a decision the second question names all that is left.
    v = one_cuff()
    ask = dict(sbp=72, dbp=45, pulse=200)
    for confirm, fields, missing in (((), ["sbp_mmhg"], []),
                                     (("sbp_mmhg",), ["pulse_rate_bpm"], ["result_shown"]),
                                     (("sbp_mmhg", "pulse_rate_bpm"), [], ["result_shown"])):
        with pytest.raises(NeedsConfirmation) as exc:
            v.label("valid", 60, confirm=confirm, **ask)
        assert (exc.value.fields, exc.value.missing) == (fields, missing)
    assert v.label("valid", 60, confirm=("sbp_mmhg", "pulse_rate_bpm", "result_shown"),
                   **ask) == []


@pytest.mark.parametrize("typed, error", [
    ({"sbp": 1850, "dbp": 90}, NeedsConfirmation), ({"sbp": 120, "dbp": 800}, VisitError),
    ({"sbp": 85, "dbp": 180}, VisitError),
])
def test_a_likely_typing_error_is_asked_before_it_stops_anything(typed, error):
    v = one_cuff()
    with pytest.raises(error) as exc:
        v.label("valid", 60, pulse=66, **typed)
    assert exc.value.actions == () and not v.stopped and not v.maneuvers_skipped()


@pytest.mark.parametrize("stop", [
    lambda v: v.stop_visit(610), lambda v: v.stop_maneuver("M1", 610, "dizzy")])
def test_a_t0_after_a_stop_belongs_to_no_attempt(stop):
    v = visit("S002")
    two_m0(v)
    v.open("M1", 600)
    stop(v)
    assert ("close_attempt", "E03") in v.reminders(615)
    assert not {"cuff_in_s", "press_cuff_end"} & {kind for kind, _ in v.reminders(615)}
    assert v.device_event(1, 4, 620) is None
    assert v.journal[-1]["type"] == "t0_after_stop" and v.attempt("E03").t0_s is None
    v.abort(700, "stopped", inflated=True)       # the cuff was started all the same
    assert v.exceptions() == [{"key": "E03", "why": "no_t0", "status": None,
                               "aborted": "stopped"}]
    assert v.inflations() == 3 and len(v.cuff_log_rows()) == 2


def test_a_cuff_that_was_inflating_at_the_stop_can_be_completed():
    v = one_cuff()
    v.stop_visit(20)
    v.request_cuff_end(50)
    assert v.device_event(2, 1, 50) == "E01"
    assert valid(v, 60) == [] and v.open_attempt is None
    (row,) = v.cuff_log_rows()
    assert (row["safety_stop"], row["cuff_end_event_ordinal"], row["sbp_mmhg"]) == (
        "1", "1", "120")
    assert v.reminders(70) == []                 # no rest to wait for any more


@pytest.mark.parametrize("seen", [
    lambda v: v.result_shown(60), lambda v: v.request_cuff_end(60),
    lambda v: v.device_event(2, 1, 60),
    lambda v: v.label("valid", 60, sbp=122, dbp=78, pulse="x"),
    lambda v: v.label("valid", 60, dbp=78),
    lambda v: v.label("valid", 60, sbp=150, dbp=85, pulse="x"),
    lambda v: v.label("valid", 60, sbp=185, dbp=85, pulse="x")])
def test_a_t0_stays_once_the_cuff_is_known_to_have_inflated(seen):
    v = one_cuff()
    try:
        seen(v)
    except VisitError:
        pass
    with pytest.raises(VisitError, match="cuff of E01 inflated: its t0 stays"):
        v.false_t0(70, "pressed by mistake")
    assert v.attempt("E01").t0_s == 10


def test_a_button_pressed_before_t0_says_nothing_of_the_cuff():
    v = visit("S002")
    v.open("M0", 0)
    v.result_shown(1)
    v.request_cuff_end(2)
    v.device_event(1, 0, 10)
    v.false_t0(12, "the button was touched")
    assert v.attempt("E01").t0_s is None


def test_an_attempt_closed_before_its_cuff_uses_up_no_repeat():
    v = visit("S002")
    cuff(v, "M0", 0, 0, 1, status="no_result")
    for n in range(2, 5):                        # three MCU restarts, two repeats allowed
        v.open("M0", 200 + 10 * n, repeat_of="E01", repeat_reason="no_result")
        v.device_session(n, 205 + 10 * n)
        v.abort(206 + 10 * n, "MCU restart", inflated=False)
    cuff(v, "M0", 300, 0, 1, repeat_of="E01", repeat_reason="no_result")
    with pytest.raises(VisitError, match="already repeated"):
        v.open("M0", 600, repeat_of="E01", repeat_reason="no_result")
    # Nor does an M1 attempt opened by mistake end the repeats.
    cuff(v, "M0", 600, 2, 3, status="no_result")
    v.open("M1", 900)
    v.abort(905, "wrong phase", inflated=False)
    cuff(v, "M0", 910, 4, 5, repeat_of="E06", repeat_reason="no_result")
    assert [r["repeat_of_event_id"] for r in v.cuff_log_rows()] == ["", "E01", "", "E06"]


def decided(v):
    """What the results in the ledger call for: (stop, M1 and M2 out)."""
    stop, out, readings = False, False, []
    for a in v.attempts:
        stop |= a.status == "device_error" or (a.sbp_mmhg or 0) >= 180 or (
            a.dbp_mmhg or 0) >= 110
        if a.phase == "M0" and a.status == "valid":
            readings.append((a.sbp_mmhg, a.dbp_mmhg))
            out |= any(sum(r[k] for r in readings) >= limit * len(readings)
                       for k, limit in enumerate((140, 90)))
    return stop, out


def test_a_journal_cut_anywhere_never_holds_a_result_without_its_decision():
    v = one_cuff()
    valid(v, 60, sbp=185, dbp=95)
    assert [e["type"] for e in v.journal[-3:]] == ["visit_stopped", "maneuvers_skipped",
                                                   "labelled"]
    for n in range(1, len(v.journal) + 1):
        cut = Visit.from_journal(v.journal[:n], CONFIG)
        stop, out = decided(cut)
        assert (not stop or cut.stopped) and (not out or cut.maneuvers_skipped())


# -- the ledger rebuilt from its journal ------------------------------------------------
STATE = ("subject_id", "session_id", "m0_only", "pilot", "require_led_lock",
         "require_ecg_check", "recording", "device_session_id", "ecg_upright",
         "left_arm_skipped", "skip_latched", "phase_marks", "phase_sent_s", "started_s",
         "stopped", "stops", "last_inflation_end_s", "rest_started_s", "stopped_phases",
         "m2_numbers", "led_ready", "led_readjusted", "readjust_used")


def same_ledger(a, b):
    assert a.snapshot() == b.snapshot()
    assert {k: getattr(a, k) for k in STATE} == {k: getattr(b, k) for k in STATE}
    assert a.exceptions() == b.exceptions() and a.interarm() == b.interarm()
    assert a.inflations() == b.inflations() and a.cap() == b.cap()
    rows = []
    for v in (a, b):
        try:
            rows.append(v.cuff_log_rows())
        except VisitError as exc:
            rows.append(str(exc))
    assert rows[0] == rows[1]


def random_session(seed):
    """A visit driven by random button presses and device events, wrong ones too."""
    rng = random.Random(seed)
    v = Visit("SUB001", rng.choice(("S001", "S002")), CONFIG, m0_only=rng.random() < 0.2,
              require_led_lock=rng.random() < 0.5, pilot=rng.random() < 0.5,
              require_ecg_check=rng.random() < 0.5)
    t, ordinal, session, recordings = 0.0, 0, 1, 1
    v.start(t)
    v.rest_started(t)
    v.recording_started("meas1", t)
    v.device_session(session, t)
    v.set_led_ready(True, t, "test")
    v.check_ecg(True, t)

    def next_phase():
        done = [a.phase for a in v.attempts if a.inflated]
        return "M2" if "M1" in done else "M1" if done.count("M0") > 1 else "M0"

    def next_step():
        """Most of the time the step an operator would take, else any."""
        if rng.random() < 0.4:
            return rng.randrange(20)
        attempt = v.open_attempt
        if attempt is None:
            phase = next_phase()
            if v.screening_arms_left():
                return 0
            if phase != "M0" and phase not in v.phase_sent_s:
                return 15
            return {"M0": 1, "M1": 3, "M2": 4}[phase]
        if attempt.phase != "SCREEN" and attempt.t0_s is None:
            return rng.choice((5, 5, 14))
        return 8 if attempt.t0_s is not None and attempt.cuff_end_s is None else 10

    def reading():
        high = rng.random() < 0.1
        return {"sbp": rng.choice((185, 150)) if high else rng.randint(100, 145),
                "dbp": rng.randint(55, 92), "pulse": rng.choice((None, 64, 72, 72, "7O"))}

    for _ in range(rng.randint(20, 90)):
        t += rng.choice((1, 5, 30, 70, 130, 310))
        now = t + rng.random()
        us = int(now * 1e6)
        step = next_step()
        try:
            if step < 5:
                phases = ("SCREEN", "M0", "M0", "M1", "M2")
                kw = {}
                if rng.random() < 0.3 and v.attempts:
                    kw = {"repeat_of": rng.choice(v.attempts).key,
                          "repeat_reason": rng.choice(("no_result", "observed_motion"))}
                v.open(phases[step] if not kw else "M0", now, **kw)
            elif step < 8:
                v.device_event(1, ordinal, now, t_us=us)
                ordinal += 1
            elif step < 10:
                if rng.random() < 0.7:
                    v.request_cuff_end(now)
                v.device_event(2, ordinal, now, t_us=us)
                ordinal += 1
            elif step < 13:
                if rng.random() < 0.7 and v.open_attempt is not None:
                    v.result_shown(now)
                status = rng.choice(("valid", "valid", "valid", "no_result",
                                     "device_error" if rng.random() < 0.2 else "valid"))
                v.label(status, now, note="n",
                        confirm=rng.choice((True, True, True, (), ("sbp_mmhg",))),
                        deviation_reason=rng.choice((None, "rest")),
                        **(reading() if status == "valid" else {}))
            elif step == 13:
                v.abort(now, "x", inflated=rng.random() < 0.5)
            elif step < 16:
                kind = "motion" if step == 14 else rng.choice(
                    ("event", "phase_M1", f"phase_{next_phase()}"))
                kind = "event" if kind == "phase_M0" else kind
                m = v.send_mark(kind, now, **({"start_number": rng.randint(900, 9999)}
                                              if kind == "phase_M2" else {}))
                if m is not None:
                    v.mark_line(m["id"], m["id"], now)
                    if rng.random() < 0.85:
                        v.command_outcome(m["id"], "acked", now, result="ok")
                        v.device_event(4, ordinal, now, t_us=us)
                        ordinal += 1
                    else:
                        v.tick(now + 11)
            elif step == 16:
                rng.choice((lambda: v.false_t0(now, "mistake"),
                            lambda: v.stop_maneuver(rng.choice(("M1", "M2")), now, "tired"),
                            lambda: v.m2_final(rng.choice((None, 3000, 2987)), now),
                            lambda: v.skip_left_arm(now, "reason"),
                            lambda: v.start_readjust(now, {"over": ["green"]})))()
            elif step == 17:
                v.set_led_ready(rng.random() < 0.8, now, "test")
                v.check_ecg(rng.random() < 0.8, now, reason=rng.choice(("", "checked")))
            elif step == 18 and rng.random() < 0.4:
                session += 1
                v.device_session(session, now)
                ordinal = 0
            elif step == 19 and rng.random() < 0.3:
                recordings += 1
                session += 1
                ordinal = 0
                v.recording_started(f"meas{recordings}", now)
                v.device_session(session, now)
            elif step == 19 and rng.random() < 0.05:
                v.stop_visit(now)
        except VisitError:
            pass
    if rng.random() < 0.7 and "start" in v.m2_numbers and any(
            a.phase == "M2" and a.end_s is not None for a in v.attempts):
        v.m2_final(rng.choice((None, 3000, v.m2_numbers["start"] - 26)), t + 1)
    return v


def test_a_visit_is_rebuilt_from_its_journal_alone():
    labelled = opened = stopped = skipped = 0
    for seed in range(400):
        v = random_session(seed)
        lines = [json.loads(json.dumps(e)) for e in v.journal]
        rebuilt = Visit.from_journal(lines, copy.deepcopy(CONFIG))
        same_ledger(v, rebuilt)
        assert rebuilt.journal == lines
        # Cut anywhere: the ledger of that moment, never an error, and no result
        # without the safety decision that follows from it.
        cut = Visit.from_journal(lines[:random.Random(seed).randrange(1, len(lines) + 1)],
                                 CONFIG)
        for ledger in (v, cut):
            stop, out = decided(ledger)
            assert (not stop or ledger.stopped) and (not out or ledger.maneuvers_skipped())
        opened += len(v.attempts)
        labelled += sum(a.status is not None for a in v.attempts)
        stopped += bool(v.stopped)
        skipped += v.maneuvers_skipped()
    # The random sessions really exercise the rules.
    assert opened > 1000 and labelled > 500 and stopped > 40 and skipped > 40, (
        opened, labelled, stopped, skipped)


def test_a_foreign_journal_is_refused():
    v = visit("S002")
    for bad in ([], v.journal[1:], [{**v.journal[0], "version": "session-app-journal-v1"}]):
        with pytest.raises(VisitError, match="must start with"):
            Visit.from_journal(bad, CONFIG)
    with pytest.raises(VisitError, match="ran with config session-app-v2"):
        Visit.from_journal(v.journal, config("v1"))
    # Lines of the app and of the finalizer change nothing in the ledger.
    more = [*v.journal, {"t_s": 3.0, "type": "command_queued", "line": 1},
            {"t_utc": "2027-02-15T00:00:00+00:00", "type": "cuff_log_locked", "sha256": "a"}]
    same_ledger(v, Visit.from_journal(more, CONFIG))
