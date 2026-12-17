"""The ledger of one study session (visit) in the session app (``session-app-v1``).

Pure code: the app calls these methods with the time ``now`` (monotonic seconds
of the PC, one clock for the whole visit) when the operator presses a button or
the logger stream shows a device event; nothing here opens a port or a file or
draws anything. Every accepted step and every refused or odd one goes to
``journal`` (``session-app-journal-v1``), the session journal of spec section 7.
A refused operation raises ``VisitError`` and changes nothing.

Rules (spec sections 4-7 and 10, decided 2026-11-27; revised 2026-11-29; values
in ``configs/session_app/``):

- the plan runs in order: screening (session 1, two inflations, both arms), M0 x2
  (repeats only here, before M1), M1, M2; one attempt open at a time;
- a start is refused once the 120-minute cap is reached, or, when the visit
  needs the locked LED codes, until the app has confirmed them (screening is a
  cuff on the arms and needs no PPG);
- a repeat only at M0, of a labelled attempt with a board t0, that had no result
  or whose motion mark reached the device before its t0; at most 2 per session;
  never after a device error;
- inflations count across recordings and MCU restarts, screening included,
  against the cap (6, or 4 with only M0, plus 2 in session 1); an attempt closed
  without a label states whether the cuff inflated;
- at least 2 minutes from the end of one inflation to the next;
- safety (any reading, screening included): SBP >= 180 or DBP >= 110, or a cuff
  device error, stops the session at once (latched; the operator documents it
  after); a mean of the M0 readings >= 140/90 takes M1 and M2 out;
- code-4 marks are sent one at a time: a mark is resolved by its 0xC1 event, by a
  failed or unknown command outcome, by no event within a few seconds of its
  acknowledgement, or by an MCU restart; only then can the next one go. A motion
  mark counts only when its event arrives before the t0 of its attempt.
"""

from dataclasses import asdict, dataclass

VERSION = "session-app-v1"
CONFIG_VERSIONS = ("session-app-v0", "session-app-v1")
JOURNAL_VERSION = "session-app-journal-v1"
PHASES = ("M0", "M1", "M2")
SCREEN = "SCREEN"
STATUSES = ("valid", "no_result", "device_error")
REPEAT_REASONS = ("no_result", "observed_motion")
MARK_KINDS = ("phase_M1", "phase_M2", "motion", "event")
EVENT_T0, EVENT_CUFF_END, EVENT_MARK = 1, 2, 4
SESSIONS = {"S001": 1, "S002": 2}
# Defaults for a v0 config, which predates these keys (protocol 6.1, 6.4).
PLAN_DEFAULTS = {"rest_before_m0_s": 600, "m1_cuff_at_s": 840, "m2_cuff_after_s": 90,
                 "mark_event_timeout_s": 5.0, "mark_outcome_timeout_s": 10.0}
FAILED_OUTCOMES = ("unknown", "expired", "rejected", "not_sent", "session_changed")


class VisitError(ValueError):
    """An operation the rules refuse; the visit is unchanged."""


class NeedsConfirmation(VisitError):
    """A label outside the usual range: confirm it to keep it (never refused)."""

    def __init__(self, fields):
        super().__init__(f"Outside the usual range, confirm: {', '.join(fields)}")
        self.fields = fields


@dataclass
class Attempt:
    key: str                      # E01... for M0-M2, SCR1/SCR2 for screening
    phase: str
    opened_s: float
    planned_t0_s: float | None = None
    repeat_of: str | None = None
    repeat_reason: str | None = None
    motion: bool = False          # a motion mark reached the device before t0
    recording: str | None = None
    device_session_id: int | None = None
    t0_ordinal: int | None = None
    t0_s: float | None = None
    phase_mark_ordinal: int | None = None
    cuff_end_ordinal: int | None = None
    cuff_end_s: float | None = None
    result_shown_s: float | None = None
    needs_deviation_reason: bool = False
    deviation_reason: str | None = None
    status: str | None = None
    sbp_mmhg: int | None = None
    dbp_mmhg: int | None = None
    pulse_rate_bpm: int | None = None
    note: str = ""
    safety_stop: bool = False
    aborted: str | None = None    # reason, for an attempt closed without a label
    inflation: bool | None = None  # stated when closed without a label
    closed: bool = False

    @property
    def inflated(self):
        """A real inflation: a cuff result, a board t0 (not for screening), or
        stated when the attempt was closed without a label."""
        if self.status is not None or self.inflation is True:
            return True
        return self.phase != SCREEN and self.t0_s is not None


class Visit:
    def __init__(self, subject_id, session_id, config, m0_only=False,
                 require_led_lock=False):
        if config.get("version") not in CONFIG_VERSIONS:
            raise VisitError(f"Config version must be one of {CONFIG_VERSIONS}")
        if session_id not in SESSIONS:
            raise VisitError("session_id must be S001 or S002 (protocol section 3)")
        self.subject_id, self.session_id, self.config = subject_id, session_id, config
        self.plan = {**PLAN_DEFAULTS, **config.get("plan", {})}
        self.session_number = SESSIONS[session_id]
        self.m0_only, self.require_led_lock = m0_only, require_led_lock
        self.attempts, self.journal, self.marks = [], [], []
        self.recording = self.device_session_id = None
        self.phase_marks = {}         # phase -> (recording, device session, ordinal, sent)
        self.phase_sent_s = {}        # phase -> PC time the phase mark was sent
        self.started_s = self.stopped = self.last_inflation_end_s = None
        self.rest_started_s = None
        self.stopped_phases = set()
        self.led_ready, self.led_readjusted, self.readjust_used = False, False, False
        # After a mark whose event was not seen, no new mark for a while, so a late
        # event of the old one cannot be taken for the new one's.
        self.quarantine_until = float("-inf")
        self._log("visit_created", None, subject_id=subject_id, session_id=session_id,
                  m0_only=m0_only, require_led_lock=require_led_lock,
                  config_version=config.get("version"), version=JOURNAL_VERSION)

    # -- journal and state ---------------------------------------------------
    def _log(self, entry_type, now, /, **fields):
        entry = {"t_s": now, "type": entry_type, **fields}
        self.journal.append(entry)
        return entry

    def _refuse(self, now, why, **fields):
        self._log("refused", now, reason=why, **fields)
        raise VisitError(why)

    @property
    def open_attempt(self):
        return next((a for a in self.attempts if not a.closed), None)

    def attempt(self, key):
        return next((a for a in self.attempts if a.key == key), None)

    def inflations(self):
        return sum(a.inflated for a in self.attempts)

    def m0_readings(self):
        return [(a.sbp_mmhg, a.dbp_mmhg) for a in self.attempts
                if a.phase == "M0" and a.status == "valid"]

    def maneuvers_skipped(self):
        """Safety rule (b): mean of the M0 readings >= 140/90 (every valid M0
        reading of the session)."""
        readings = self.m0_readings()
        if not readings:
            return False
        rule = self.config["safety"]
        sbp = sum(r[0] for r in readings) / len(readings)
        dbp = sum(r[1] for r in readings) / len(readings)
        return (sbp >= rule["skip_maneuvers_m0_mean_sbp"]
                or dbp >= rule["skip_maneuvers_m0_mean_dbp"])

    def cap(self):
        caps = self.config["inflation_cap"]
        base = caps["m0_only" if self.m0_only or self.maneuvers_skipped() else "full"]
        return base + (self.config["screening_inflations_session1"]
                       if self.session_number == 1 else 0)

    def unresolved_mark(self):
        return next((m for m in self.marks
                     if m["state"] in ("queued", "acked")), None)

    # -- recording, device session and LED lock -------------------------------
    def start(self, now):
        self.started_s = now
        self._log("visit_started", now)

    def rest_started(self, now):
        """The participant sat down to rest (protocol 6.1: >= 10 minutes before M0)."""
        self.rest_started_s = now
        self._log("rest_started", now)

    def recording_started(self, recording, now, kind="measurement"):
        self.recording, self.device_session_id = recording, None
        self._resolve_marks(now, "recording_changed")
        self.set_led_ready(False, now, "new recording")
        self._log("recording_started", now, recording=recording, kind=kind)

    def device_session(self, device_session_id, now):
        """A SESSION_ID seen in the stream. A new one after another is an MCU
        restart: marks still waiting are resolved and the LED lock must be
        confirmed again (spec 6.6)."""
        if device_session_id == self.device_session_id:
            return
        restart = self.device_session_id is not None
        if restart:
            self._resolve_marks(now, "mcu_restart")
            self.set_led_ready(False, now, "MCU restart")
        self.device_session_id = device_session_id
        self._log("mcu_restart" if restart else "device_session", now,
                  device_session_id=device_session_id)
        attempt = self.open_attempt
        if restart and attempt is not None and attempt.phase != SCREEN \
                and attempt.t0_s is None:
            # Its t0 would come in another MCU session, perhaps before the lock is
            # confirmed again: the operator opens a new attempt instead.
            attempt.aborted, attempt.inflation, attempt.closed = (
                "MCU restart before t0", False, True)
            self._log("attempt_aborted", now, key=attempt.key, reason=attempt.aborted,
                      inflated=False, automatic=True)

    def set_led_ready(self, ready, now, why=""):
        """The app confirmed (or lost) the locked LED codes in the current MCU
        session: a successful 0xD3 of the lock command and a running 0xD2 state of
        the same generation with those codes."""
        if bool(ready) != self.led_ready:
            self.led_ready = bool(ready)
            self._log("led_lock_ready" if ready else "led_lock_not_ready", now, why=why)

    def start_readjust(self, now, evidence):
        """Readjust the LED codes once in a later session (protocol 6.1): only in
        session >= 2, once; sets ``led_readjusted`` for every row of the visit."""
        if self.session_number < 2:
            self._refuse(now, "LED readjustment only in a later session")
        if self.readjust_used:
            self._refuse(now, "the LED codes were already readjusted once")
        if self.open_attempt is not None:
            self._refuse(now, f"attempt {self.open_attempt.key} is still open")
        self.readjust_used = self.led_readjusted = True
        self.set_led_ready(False, now, "readjustment")
        self._log("deviation", now, kind="led_readjusted", evidence=evidence)

    # -- attempts ------------------------------------------------------------
    def _planned_t0(self, phase, now):
        if phase == "M0":
            if not any(a.phase == "M0" and a.inflated for a in self.attempts):
                return (None if self.rest_started_s is None
                        else self.rest_started_s + self.plan["rest_before_m0_s"])
            end = self.last_inflation_end_s
            return None if end is None else end + self.config["rest_between_inflations_s"]
        if phase == "M1" and "M1" in self.phase_sent_s:
            return self.phase_sent_s["M1"] + self.plan["m1_cuff_at_s"]
        if phase == "M2" and "M2" in self.phase_sent_s:
            return self.phase_sent_s["M2"] + self.plan["m2_cuff_after_s"]
        return None

    def _check_order(self, phase, repeat_of, now):
        # Prerequisites count closed attempts that really inflated (an attempt
        # cancelled before any inflation does not use its slot).
        done = [a for a in self.attempts if a.closed and a.inflated]
        if phase in PHASES and self.session_number == 1:
            if sum(a.phase == SCREEN for a in done) < \
                    self.config["screening_inflations_session1"]:
                self._refuse(now, "screening (both arms) comes before M0 in session 1")
        if phase == "M0" and repeat_of is not None and (
                "M1" in self.phase_sent_s or any(a.phase in ("M1", "M2")
                                                 for a in self.attempts)):
            self._refuse(now, "repeats only at M0, before M1 starts")
        if phase == "M1":
            slots = self.config["slots_per_phase"]["M0"]
            if sum(a.phase == "M0" and a.repeat_of is None for a in done) < slots:
                self._refuse(now, f"M1 comes after the {slots} M0 attempts")
        if phase == "M2" and "M1" not in self.stopped_phases and not any(
                a.phase == "M1" and a.closed for a in self.attempts):
            self._refuse(now, "M2 comes after M1")

    def open(self, phase, now, planned_t0_s=None, repeat_of=None, repeat_reason=None):
        """Open an attempt of ``phase`` (M0, M1, M2 or SCREEN)."""
        if self.stopped:
            self._refuse(now, "the session was stopped")
        if self.open_attempt is not None:
            self._refuse(now, f"attempt {self.open_attempt.key} is still open")
        if phase not in (*PHASES, SCREEN):
            self._refuse(now, f"phase must be one of {(*PHASES, SCREEN)}")
        if phase in self.stopped_phases:
            self._refuse(now, f"{phase} was stopped")
        if phase in ("M1", "M2") and (self.m0_only or self.maneuvers_skipped()):
            self._refuse(now, f"{phase} is not done in this session (M0 only, or the "
                              "mean of the M0 readings reached 140/90)")
        limit = self.config["reminders_s"]["visit_cap"]
        if self.started_s is not None and now - self.started_s >= limit:
            self._refuse(now, f"the visit cap of {limit / 60:.0f} minutes is reached")
        if phase != SCREEN and self.require_led_lock and not self.led_ready:
            self._refuse(now, "the locked LED codes are not confirmed in this MCU session")
        rest = self.config["rest_between_inflations_s"]
        if (self.last_inflation_end_s is not None
                and now - self.last_inflation_end_s < rest):
            self._refuse(now, f"rest at least {rest} s between inflations "
                              f"({now - self.last_inflation_end_s:.0f} s so far)")
        if self.inflations() >= self.cap():
            self._refuse(now, f"inflation cap {self.cap()} reached")
        self._check_order(phase, repeat_of, now)
        same = [a for a in self.attempts if a.phase == phase]
        if phase == SCREEN:
            if self.session_number != 1:
                self._refuse(now, "screening inflations only in session 1")
            if len([a for a in same if a.inflated or not a.closed]) >= \
                    self.config["screening_inflations_session1"]:
                self._refuse(now, "both screening inflations are done")
            if repeat_of is not None:
                self._refuse(now, "screening inflations are not repeated")
        elif repeat_of is None:
            # An attempt closed before any inflation does not take a slot.
            taken = sum(a.repeat_of is None and (a.inflated or not a.closed) for a in same)
            if taken >= self.config["slots_per_phase"][phase]:
                self._refuse(now, f"every {phase} slot has its scheduled attempt; a "
                                  "repeat needs repeat_of")
        else:
            self._check_repeat(phase, repeat_of, repeat_reason, now)
        if phase == SCREEN:
            key = f"SCR{len(same) + 1}"
        else:
            key = f"E{sum(a.phase != SCREEN for a in self.attempts) + 1:02d}"
        if planned_t0_s is None:
            planned_t0_s = self._planned_t0(phase, now)
        attempt = Attempt(key=key, phase=phase, opened_s=now, planned_t0_s=planned_t0_s,
                          repeat_of=repeat_of, repeat_reason=repeat_reason)
        self.attempts.append(attempt)
        self._log("attempt_opened", now, key=key, phase=phase, planned_t0_s=planned_t0_s,
                  repeat_of=repeat_of, repeat_reason=repeat_reason)
        return attempt

    def _check_repeat(self, phase, repeat_of, reason, now):
        if phase not in self.config["repeat_phases"]:
            self._refuse(now, f"repeats only at {self.config['repeat_phases']} "
                              "(SAP section 2)")
        if reason not in REPEAT_REASONS:
            self._refuse(now, f"repeat reason must be one of {REPEAT_REASONS}")
        parent = self.attempt(repeat_of)
        if (parent is None or parent.phase != phase or not parent.closed
                or parent.status is None):
            self._refuse(now, f"{repeat_of} is not a labelled {phase} attempt")
        if parent.t0_s is None:
            self._refuse(now, f"{repeat_of} has no board t0, so it has no cuff-log row")
        if parent.status == "device_error":
            self._refuse(now, "a device error stops the session; no repeat")
        if any(a.repeat_of == repeat_of for a in self.attempts):
            self._refuse(now, f"{repeat_of} is already repeated")
        if reason == "no_result" and parent.status != "no_result":
            self._refuse(now, f"{repeat_of} has a result ({parent.status})")
        if reason == "observed_motion" and not parent.motion:
            self._refuse(now, f"no motion was marked before the t0 of {repeat_of}")
        if sum(a.repeat_of is not None for a in self.attempts) >= self.config["max_repeats"]:
            self._refuse(now, f"at most {self.config['max_repeats']} repeats per session")

    # -- code-4 marks --------------------------------------------------------
    def send_mark(self, kind, now, **fields):
        """Queue a code-4 mark: ``motion`` (operator saw motion before the cuff),
        ``phase_M1`` (paced breathing starts), ``phase_M2`` (starting number read
        out) or ``event``. Returns the mark (the app sends the command and gives its
        inbox line with ``mark_line``), or None for a motion seen after t0 (a
        deviation only, nothing is sent)."""
        if kind not in MARK_KINDS:
            self._refuse(now, f"mark kind must be one of {MARK_KINDS}")
        waiting = self.unresolved_mark()
        if waiting is not None:
            self._refuse(now, f"mark {waiting['kind']} is still waiting for its event")
        if now < self.quarantine_until:
            self._refuse(now, f"wait {self.quarantine_until - now:.0f} s after a mark "
                              "whose event was not seen")
        attempt = self.open_attempt
        if kind == "motion":
            if attempt is None:
                self._refuse(now, "no open attempt")
            if attempt.t0_s is not None:
                self._log("deviation", now, key=attempt.key, kind="motion_after_t0",
                          note=fields.get("note", ""))
                return None
        phase = kind.split("_", 1)[1] if kind.startswith("phase_") else None
        if phase is not None:
            if (self.m0_only or self.maneuvers_skipped() or phase in self.stopped_phases
                    or self.stopped):
                self._refuse(now, f"{phase} is not done in this session")
            if attempt is not None:
                self._refuse(now, f"attempt {attempt.key} is still open")
            self._check_order(phase, None, now)
            self.phase_sent_s[phase] = now
        mark = {"id": len(self.marks) + 1, "kind": kind, "sent_s": now, "line": None,
                "state": "queued", "attempt": attempt.key if attempt else None,
                "recording": self.recording, "device_session_id": self.device_session_id}
        self.marks.append(mark)
        self._log("mark_sent", now, mark=mark["id"], kind=kind,
                  attempt=mark["attempt"], **fields)
        return mark

    def mark_motion(self, now, note=""):
        """Kept for the screen: a motion mark; True when it was sent."""
        return self.send_mark("motion", now, note=note) is not None

    def mark_line(self, mark_id, line, now):
        """The inbox line the app wrote for this mark's command."""
        mark = self.marks[mark_id - 1]
        mark["line"] = line
        self._log("mark_command_queued", now, mark=mark_id, line=line)

    def command_outcome(self, line, event, now, result=None, recording=None):
        """An outcome of the logger's command journal for inbox ``line`` of
        ``recording`` (the current one when None; lines restart per recording)."""
        recording = self.recording if recording is None else recording
        mark = next((m for m in self.marks
                     if m["line"] == line and m["recording"] == recording), None)
        if mark is None or mark["state"] not in ("queued", "acked"):
            return
        if event == "acked" and result == "ok":
            mark["state"], mark["acked_s"] = "acked", now
            self._log("mark_acked", now, mark=mark["id"], line=line)
        elif event in FAILED_OUTCOMES or event == "acked":
            mark["state"] = "failed"
            self._log("mark_command_failed", now, mark=mark["id"], line=line, event=event,
                      result=result)

    def _resolve_marks(self, now, why):
        for mark in self.marks:
            if mark["state"] in ("queued", "acked"):
                mark["state"] = why
                self._log("mark_unresolved", now, mark=mark["id"], kind=mark["kind"],
                          reason=why)

    def tick(self, now):
        """Resolve a mark whose event never came: acknowledged but no 0xC1 within
        ``mark_event_timeout_s``, or no command outcome within
        ``mark_outcome_timeout_s``; later code-4 events are then unmatched."""
        mark = self.unresolved_mark()
        if mark is None:
            return
        if mark["state"] == "acked" and now - mark["acked_s"] > self.plan[
                "mark_event_timeout_s"]:
            mark["state"] = "event_lost"
            self.quarantine_until = now + self.plan["mark_outcome_timeout_s"]
            self._log("mark_event_lost", now, mark=mark["id"], kind=mark["kind"])
        elif mark["state"] == "queued" and now - mark["sent_s"] > self.plan[
                "mark_outcome_timeout_s"]:
            mark["state"] = "no_outcome"
            self.quarantine_until = now + self.plan["mark_outcome_timeout_s"]
            self._log("mark_no_outcome", now, mark=mark["id"], kind=mark["kind"])

    def request_cuff_end(self, now):
        """The operator pressed "Cuff xả xong"; the app then sends MARK_EVENT 2."""
        last = [a for a in self.attempts if a.t0_s is not None and a.cuff_end_s is None]
        self._log("cuff_end_requested", now, key=last[-1].key if last else None)

    def device_event(self, code, ordinal, now):
        """An event packet (0xC1) of the stream, in the current recording and
        device session."""
        where = {"recording": self.recording, "device_session_id": self.device_session_id,
                 "ordinal": ordinal}
        if code == EVENT_T0:
            attempt = self.open_attempt
            if attempt is None or attempt.phase == SCREEN or attempt.t0_s is not None:
                self._log("t0_outside_attempt", now, **where)
                return None
            attempt.recording, attempt.device_session_id = (self.recording,
                                                            self.device_session_id)
            attempt.t0_ordinal, attempt.t0_s = ordinal, now
            mark = self.phase_marks.get(attempt.phase)
            if mark is not None and mark[:2] == (self.recording, self.device_session_id):
                attempt.phase_mark_ordinal = mark[2]
            late = self.config["reminders_s"]["t0_late_vs_plan"]
            if (attempt.planned_t0_s is not None
                    and abs(now - attempt.planned_t0_s) > late):
                attempt.needs_deviation_reason = True
            self._log("t0", now, key=attempt.key, **where,
                      planned_t0_s=attempt.planned_t0_s)
            return attempt.key
        if code == EVENT_CUFF_END:
            with_t0 = [a for a in self.attempts if a.t0_s is not None]
            last = with_t0[-1] if with_t0 else None
            if (last is None or last.cuff_end_ordinal is not None
                    or (last.recording, last.device_session_id)
                    != (self.recording, self.device_session_id)):
                self._log("cuff_end_outside_attempt", now, **where)
                return None
            last.cuff_end_ordinal, last.cuff_end_s = ordinal, now
            self.last_inflation_end_s = now
            self._log("cuff_end", now, key=last.key, **where)
            return last.key
        if code == EVENT_MARK:
            mark = self.unresolved_mark()
            if mark is None or (mark["recording"], mark["device_session_id"]) != (
                    self.recording, self.device_session_id):
                self._log("unmatched_mark", now, **where)
                return None
            mark["state"], mark["ordinal"] = "matched", ordinal
            kind = mark["kind"]
            if kind.startswith("phase_"):
                self.phase_marks[kind.split("_", 1)[1]] = (self.recording,
                                                           self.device_session_id, ordinal)
            if kind == "motion":
                attempt = self.attempt(mark["attempt"] or "")
                if attempt is not None and not attempt.closed and attempt.t0_s is None:
                    attempt.motion = True
                    self._log("motion_marked", now, key=attempt.key, **where)
                else:
                    self._log("deviation", now, key=mark["attempt"],
                              kind="motion_event_after_t0", **where)
            self._log("mark_event", now, mark=mark["id"], kind=kind, **where)
            return kind
        self._log("other_event", now, code=code, **where)
        return None

    def false_t0(self, now, reason):
        """The t0 of the open attempt was pressed by mistake (no inflation)."""
        attempt = self.open_attempt
        if attempt is None or attempt.t0_s is None or attempt.cuff_end_s is not None:
            self._refuse(now, "no t0 to withdraw")
        if not reason:
            self._refuse(now, "a reason is needed")
        self._log("false_t0", now, key=attempt.key, ordinal=attempt.t0_ordinal,
                  reason=reason)
        attempt.t0_ordinal = attempt.t0_s = attempt.phase_mark_ordinal = None
        attempt.recording = attempt.device_session_id = None
        attempt.needs_deviation_reason = False
        attempt.motion = False

    def result_shown(self, now):
        attempt = self.open_attempt
        if attempt is None:
            self._refuse(now, "no open attempt")
        attempt.result_shown_s = now
        self._log("result_shown", now, key=attempt.key)

    def label(self, status, now, sbp=None, dbp=None, pulse=None, note="", confirm=False,
              deviation_reason=None):
        """The cuff result of the open attempt; closes it. A reading >= 180/110 or
        a device error stops the visit at once (``stop_visit`` in the returned
        actions: the app shows the safety procedure and asks for the report);
        ``skip_maneuvers`` when the mean of the M0 readings now reaches 140/90."""
        attempt = self.open_attempt
        if attempt is None:
            self._refuse(now, "no open attempt")
        if status not in STATUSES:
            self._refuse(now, f"status must be one of {STATUSES}")
        values = {"sbp_mmhg": sbp, "dbp_mmhg": dbp, "pulse_rate_bpm": pulse}
        if status == "valid":
            for name in ("sbp_mmhg", "dbp_mmhg"):
                if not isinstance(values[name], int) or isinstance(values[name], bool):
                    self._refuse(now, f"{name} must be an integer")
            if not dbp < sbp:
                self._refuse(now, "DBP must be below SBP")
        elif sbp is not None or dbp is not None:
            self._refuse(now, "only a valid result carries SBP/DBP")
        if pulse is not None and (not isinstance(pulse, int) or isinstance(pulse, bool)):
            self._refuse(now, "pulse_rate_bpm must be an integer")
        if attempt.needs_deviation_reason and not deviation_reason:
            self._refuse(now, "t0 was more than "
                              f"{self.config['reminders_s']['t0_late_vs_plan']} s off the "
                              "plan: give the reason")
        ranges = self.config["label_ranges"]
        outside = [name for name, value in values.items()
                   if value is not None and not ranges[name][0] <= value <= ranges[name][1]]
        if outside and not confirm:
            self._log("label_needs_confirmation", now, key=attempt.key, fields=outside)
            raise NeedsConfirmation(outside)
        skipped_before = self.maneuvers_skipped()
        attempt.status, attempt.note = status, note
        attempt.sbp_mmhg, attempt.dbp_mmhg, attempt.pulse_rate_bpm = sbp, dbp, pulse
        attempt.deviation_reason = deviation_reason
        attempt.closed = True
        end = attempt.cuff_end_s or now
        self.last_inflation_end_s = max(end, self.last_inflation_end_s or end)
        actions = []
        rule = self.config["safety"]
        why = None
        if status == "valid" and (sbp >= rule["stop_sbp"] or dbp >= rule["stop_dbp"]):
            why = f"safety rule (a): reading {sbp}/{dbp} at {attempt.key}"
        if status == "device_error":
            why = f"cuff device error at {attempt.key}"
        self._log("labelled", now, key=attempt.key, status=status, sbp=sbp, dbp=dbp,
                  pulse=pulse, outside_confirmed=outside, deviation_reason=deviation_reason,
                  note=note)
        if why is not None:
            attempt.safety_stop = True
            actions.append("stop_visit")
            self._latch(now, why, automatic=True)
        if not skipped_before and self.maneuvers_skipped():
            actions.append("skip_maneuvers")
            self._log("maneuvers_skipped", now, key=attempt.key)
        return actions

    def abort(self, now, reason, inflated):
        """Close the open attempt without a label (spec 4: never "no_result"),
        stating whether the cuff inflated (it counts against the cap if so)."""
        attempt = self.open_attempt
        if attempt is None:
            self._refuse(now, "no open attempt")
        if not reason:
            self._refuse(now, "a reason is needed")
        if not isinstance(inflated, bool):
            self._refuse(now, "say whether the cuff inflated")
        attempt.aborted, attempt.inflation, attempt.closed = reason, inflated, True
        if attempt.inflated:
            self.last_inflation_end_s = attempt.cuff_end_s or now
        self._log("attempt_aborted", now, key=attempt.key, reason=reason,
                  inflated=attempt.inflated)

    # -- stops -------------------------------------------------------------
    def stop_maneuver(self, phase, now, reason):
        if phase not in ("M1", "M2"):
            self._refuse(now, "only M1 or M2 can be stopped on its own")
        self.stopped_phases.add(phase)
        attempt = self.open_attempt
        if attempt is not None and attempt.phase == phase:
            attempt.safety_stop = True
        self._log("maneuver_stopped", now, phase=phase, reason=reason)

    def _latch(self, now, reason, automatic):
        if not self.stopped:
            self.stopped = reason or "stopped"
        attempt = self.open_attempt
        if attempt is not None:
            attempt.safety_stop = True
        self._log("visit_stopped", now, reason=reason, automatic=automatic,
                  open_attempt=attempt.key if attempt else None)

    def stop_visit(self, now, reason=""):
        """Stop the session at once (safety document section 4); the reason can
        follow (``stop_reason``). The open attempt carries ``safety_stop``."""
        self._latch(now, reason, automatic=False)

    def stop_reason(self, now, reason):
        """The operator's account of a stop, written after the stop."""
        self._log("stop_reason", now, reason=reason)

    # -- reminders and outputs -----------------------------------------------
    def reminders(self, now):
        """What the app should show now: overdue cuff end, rest still needed,
        planned cuff time, session time."""
        out, times = [], self.config["reminders_s"]
        attempt = self.open_attempt
        if (attempt is not None and attempt.t0_s is not None and attempt.cuff_end_s is None
                and now - attempt.t0_s >= times["cuff_end_after_t0"]):
            out.append(("press_cuff_end", attempt.key))
        if attempt is not None and attempt.t0_s is None and attempt.planned_t0_s is not None:
            out.append(("cuff_in_s", round(attempt.planned_t0_s - now)))
        rest = self.config["rest_between_inflations_s"]
        if self.last_inflation_end_s is not None and now - self.last_inflation_end_s < rest:
            out.append(("rest_s_left", round(rest - (now - self.last_inflation_end_s))))
        if self.started_s is not None:
            if now - self.started_s >= times["visit_cap"]:
                out.append(("visit_cap_reached", None))
            elif now - self.started_s >= times["visit_warn"]:
                out.append(("visit_time_warning", None))
        return out

    def exceptions(self):
        """M0-M2 inflations that cannot go into the cuff log (spec section 7):
        no t0 from the board, or closed without a label."""
        out = []
        for a in self.attempts:
            if a.phase == SCREEN or not a.inflated:
                continue
            if a.t0_s is None:
                out.append({"key": a.key, "why": "no_t0", "status": a.status,
                            "aborted": a.aborted})
            elif a.status is None:
                out.append({"key": a.key, "why": "no_label", "aborted": a.aborted})
        return out

    def cuff_log_rows(self, led_readjusted=None, pilot=0):
        """Rows of ``cuff-log-v2`` (docs/data_convention.md 4.4), in attempt order:
        every closed M0-M2 attempt with a t0 and a label. Screening stays out.
        ``led_readjusted`` defaults to the visit's flag and is the same on every
        row, earlier ones included."""
        led = self.led_readjusted if led_readjusted is None else led_readjusted
        rows, keys = [], set()
        for a in self.attempts:
            if a.phase == SCREEN or a.t0_s is None or a.status is None:
                continue
            if a.repeat_of is not None and a.repeat_of not in keys:
                raise VisitError(f"{a.key} repeats {a.repeat_of}, which has no row "
                                 "(no t0 or no label); resolve it in the journal first")
            keys.add(a.key)

            def text(value):
                return "" if value is None else str(value)

            rows.append({
                "recording": a.recording, "event_id": a.key, "phase": a.phase,
                "device_session_id": text(a.device_session_id),
                "t0_event_ordinal": text(a.t0_ordinal),
                "phase_mark_event_ordinal": text(a.phase_mark_ordinal),
                "cuff_end_event_ordinal": text(a.cuff_end_ordinal),
                "sbp_mmhg": text(a.sbp_mmhg), "dbp_mmhg": text(a.dbp_mmhg),
                "pulse_rate_bpm": text(a.pulse_rate_bpm), "status": a.status,
                "safety_stop": str(int(a.safety_stop)),
                "led_readjusted": str(int(bool(led))), "pilot": str(int(pilot)),
                "note": a.note, "repeat_of_event_id": text(a.repeat_of),
                "repeat_reason": text(a.repeat_reason)})
        return rows

    def snapshot(self):
        """The attempts as plain dicts, for the report and the printed form."""
        return [asdict(a) for a in self.attempts]
