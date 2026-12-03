"""Session app ledger (software/session_app/visit.py): SYNTHETIC known answers."""

import json
from pathlib import Path

import pytest

from software.device import session_ingest as si
from software.session_app.visit import NeedsConfirmation, Visit, VisitError
from tests.device_fixtures import write_cuff_log

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / "configs/session_app/session_app_v0.json").read_text(
    encoding="utf-8"))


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


def screening(v, t=0.0):
    for n in range(2):
        v.open("SCREEN", t + 200 * n)
        v.label("valid", t + 200 * n + 60, sbp=118, dbp=76)


def cuff(v, phase, t, t0, end, status="valid", sbp=120, dbp=78, motion=None, **kw):
    """One attempt at time ``t``: open, (motion mark with its event ordinal), t0,
    cuff_end, label. The planned t0 is the t0 time, so no deviation reason."""
    kw.setdefault("planned_t0_s", t + 10)
    v.open(phase, t, **kw)
    if motion is not None:
        assert mark(v, "motion", t + 1, motion) == "motion"
    v.device_event(1, t0, t + 10)
    v.device_event(2, end, t + 60)
    labels = {"sbp": sbp, "dbp": dbp} if status == "valid" else {}
    return v.label(status, t + 70, **labels)


def test_full_first_session_gives_a_cuff_log_the_ingest_reads(tmp_path):
    v = visit()
    screening(v)
    cuff(v, "M0", 400, 0, 1)
    cuff(v, "M0", 700, 2, 3)
    assert mark(v, "phase_M1", 1000, 4) == "phase_M1"
    cuff(v, "M1", 1900, 5, 6, sbp=114, dbp=74)
    mark(v, "phase_M2", 2200, 7)
    cuff(v, "M2", 2290, 8, 9, sbp=130, dbp=84)
    assert v.inflations() == 6 and v.cap() == 8
    rows = v.cuff_log_rows(pilot=0)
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
    assert v.journal[0]["version"] == "session-app-journal-v1"


def test_plan_runs_in_order():
    v = visit()
    with pytest.raises(VisitError, match="screening"):
        v.open("M0", 0)
    screening(v)
    with pytest.raises(VisitError, match="M1 comes after"):
        v.open("M1", 400)
    with pytest.raises(VisitError, match="M2 comes after M1"):
        visit("S002").open("M2", 0)
    v = visit("S002")
    cuff(v, "M0", 0, 0, 1)
    cuff(v, "M0", 300, 2, 3)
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
    v.label("valid", 660, sbp=118, dbp=76)
    # Motion pressed after t0: a deviation, nothing is sent.
    v.open("M1", 900)
    v.device_event(1, 8, 905)
    assert v.mark_motion(906) is False
    assert v.journal[-1]["kind"] == "motion_after_t0"
    rows = {r["event_id"]: r for r in v.cuff_log_rows(pilot=0)}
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


def test_an_mcu_restart_before_t0_closes_the_open_attempt():
    v = visit("S002")
    v.open("M0", 0)
    v.device_session(2, 5)
    assert v.open_attempt is None and v.attempt("E01").aborted == "MCU restart before t0"
    assert v.inflations() == 0
    v.open("M0", 10)                          # a new attempt in the new MCU session
    v.device_event(1, 0, 20)
    assert v.attempt("E02").device_session_id == 2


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
    assert {r["led_readjusted"] for r in v.cuff_log_rows(pilot=0)} == {"1"}
    with pytest.raises(VisitError, match="later session"):
        visit("S001").start_readjust(0, {})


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
    # (b) mean of the M0 readings >= 140/90 takes M1 and M2 out.
    v = visit("S002")
    assert cuff(v, "M0", 0, 0, 1, sbp=150, dbp=85) == ["skip_maneuvers"]
    cuff(v, "M0", 300, 2, 3, sbp=136, dbp=85)
    assert v.maneuvers_skipped() and v.cap() == 4
    with pytest.raises(VisitError, match="M1 is not done"):
        v.open("M1", 600)
    with pytest.raises(VisitError, match="M2 is not done"):
        v.send_mark("phase_M2", 600)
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
        v.open("M1", 900)
    v.open("M2", 900)                            # M2 still possible after a stopped M1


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
    assert exc.value.fields == ["sbp_mmhg", "pulse_rate_bpm"]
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
    v.label("valid", 660, sbp=120, dbp=80)
    assert v.open("M0", 775).planned_t0_s == 770       # cuff end + 120 s rest
    v.device_event(1, 2, 776)
    v.device_event(2, 3, 820)
    v.label("valid", 830, sbp=120, dbp=80)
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
    v.label("valid", 90, sbp=120, dbp=80)
    cuff(v, "M0", 300, 1, 2)
    rows = v.cuff_log_rows(pilot=0)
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
    v.label("valid", 60, sbp=120, dbp=80)       # inflated, the board t0 was missed
    v.open("M0", 300)
    v.device_event(1, 0, 310)
    v.abort(320, "participant moved off the chair", inflated=True)
    assert v.exceptions() == [{"key": "E03", "why": "no_t0", "status": "valid",
                               "aborted": None},
                              {"key": "E04", "why": "no_label",
                               "aborted": "participant moved off the chair"}]
    assert v.cuff_log_rows(pilot=0) == []
    assert v.inflations() == 2


def test_reminders():
    v = visit("S002")
    v.open("M0", 0, planned_t0_s=5)
    assert ("cuff_in_s", 3) in v.reminders(2)
    v.device_event(1, 0, 10)
    assert v.reminders(100) == []
    assert v.reminders(130) == [("press_cuff_end", "E01")]
    v.device_event(2, 1, 140)
    v.label("valid", 150, sbp=120, dbp=80)
    assert v.reminders(200) == [("rest_s_left", 60)]
    assert ("visit_time_warning", None) in v.reminders(6000)
    assert ("visit_cap_reached", None) in v.reminders(7200)
