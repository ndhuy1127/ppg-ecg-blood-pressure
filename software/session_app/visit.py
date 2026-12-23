"""The ledger of one study session (visit) in the session app (``session-app-v2``).

Pure code: the app calls these methods with the time ``now`` (monotonic seconds
of the PC, one clock for the whole visit) when the operator presses a button or
the logger stream shows a device event; nothing here opens a port or a file or
draws anything. Every accepted step and every refused or odd one goes to
``journal`` (``session-app-journal-v2``), the session journal of spec section 7.
A refused operation raises ``VisitError`` and changes nothing, except that the safety
decisions of a typed result stand when the rest of its label is refused.

A step that changes the ledger writes its journal line first and makes the change
from that line (``_record``, ``_apply``), so ``from_journal`` gives the same ledger
for a session whose app stopped before it wrote its cuff log.

Rules (spec sections 4-7 and 10, decided 2026-11-27; revised 2026-11-29 and
2026-12-23; values in ``configs/session_app/``):

- the plan runs in order: screening (session 1, right arm then left; the left arm
  may be left out for a reason), M0 x2 (repeats only here, before M1), M1, at least
  5 minutes of rest, M2; one attempt open at a time. M1 and M2 both need the two M0
  cuffs and at least one M0 reading, also when M1 is stopped before it began;
- a start is refused once the 120-minute cap is reached, or, when the visit
  needs the locked LED codes, until the app has confirmed them (screening is a
  cuff on the arms and needs no PPG); the same goes for the look at the R wave of
  each recording, when the visit needs it;
- a repeat only at M0, of a labelled attempt with a board t0, that had no result
  or whose motion mark reached the device in the 60 s before its t0; at most 2 per
  session, an attempt closed before its cuff not counted; never after a device error;
- inflations count across recordings and MCU restarts, screening included,
  against the cap (6, or 4 with only M0, plus 2 in session 1); an attempt closed
  without a label states whether the cuff inflated. Only the operator closes an
  attempt: an MCU restart before its t0 leaves it open, since its cuff may be running
  with the t0 lost (2026-12-24);
- at least 2 minutes from the end of one inflation to the next;
- safety (any reading, screening included): SBP >= 180 or DBP >= 110, or a cuff
  device error, stops the session at once (latched; the operator documents it
  after); as soon as the mean of the M0 readings so far reaches 140/90, M1 and M2
  are out for the rest of the session: a lower reading later does not bring them
  back (SAP v1 section 2; one-way since 2026-12-23). Both are decided from the typed
  numbers, one of SBP and DBP being enough, before the rest of the label is looked at,
  and journaled before the label;
- a t0 belongs to no attempt after a stop (of the session, or of the maneuver of the
  open attempt), after an MCU restart that left the open attempt without its t0, and
  once the result of the open attempt was typed without one: that reading is not of
  the signal before a later press. An attempt that had its t0 can still be completed;
- code-4 marks are sent one at a time: a mark is resolved by its 0xC1 event, by a
  failed or unknown command outcome, by no event within a few seconds of its
  acknowledgement, or by an MCU restart; only then can the next one go. A motion
  mark counts only when its event arrives before the t0 of its attempt.
"""

from dataclasses import asdict, dataclass

VERSION = "session-app-v2"
CONFIG_VERSIONS = ("session-app-v0", "session-app-v1", "session-app-v2")
JOURNAL_VERSION = "session-app-journal-v2"
PHASES = ("M0", "M1", "M2")
SCREEN = "SCREEN"
ARMS = ("right", "left")          # screening order (protocol 4)
STATUSES = ("valid", "no_result", "device_error")
REPEAT_REASONS = ("no_result", "observed_motion")
MARK_KINDS = ("phase_M1", "phase_M2", "motion", "event")
EVENT_T0, EVENT_CUFF_END, EVENT_MARK = 1, 2, 4
SESSIONS = {"S001": 1, "S002": 2}
# Defaults for a config that predates these keys (protocol 4, 6.1, 6.4; SAP v1
# section 2 for the motion window).
PLAN_DEFAULTS = {"rest_before_m0_s": 600, "m1_cuff_at_s": 840, "m2_cuff_after_s": 90,
                 "rest_m1_m2_s": 300, "motion_window_s": 60, "interarm_sbp_mmhg": 10,
                 "mark_event_timeout_s": 5.0, "mark_outcome_timeout_s": 10.0}
M1_DURATION_S = 900               # paced breathing, when the config has no value
M2_STEP = 13                      # serial subtraction (protocol 6.4)
FAILED_OUTCOMES = ("unknown", "expired", "rejected", "not_sent", "session_changed")


class VisitError(ValueError):
    """An operation the rules refuse; the visit is unchanged, except for the safety
    decisions ``label`` took from the typed values first. ``actions`` names them."""

    actions = ()


class NeedsConfirmation(VisitError):
    """A label outside the usual range (``fields``) or without the pulse or the
    time of the result (``missing``): confirm it to keep it (never refused)."""

    def __init__(self, fields, missing=()):
        parts = ([f"outside the usual range: {', '.join(fields)}"] if fields else []) + (
            [f"missing: {', '.join(missing)}"] if missing else [])
        super().__init__("Confirm the label, " + "; ".join(parts))
        self.fields, self.missing = list(fields), list(missing)


def _whole(value):
    return isinstance(value, int) and not isinstance(value, bool)


@dataclass
class Attempt:
    key: str                      # E01... for M0-M2, SCR1/SCR2 for screening
    phase: str
    opened_s: float
    planned_t0_s: float | None = None
    repeat_of: str | None = None
    repeat_reason: str | None = None
    arm: str | None = None        # screening only: right or left
    motion: bool = False          # a motion mark in the 60 s before t0
    motion_s: float | None = None  # PC time of its event
    motion_us: int | None = None   # device time of its event
    motion_session_id: int | None = None
    recording: str | None = None
    device_session_id: int | None = None
    t0_ordinal: int | None = None
    t0_s: float | None = None
    t0_us: int | None = None
    phase_mark_ordinal: int | None = None
    cuff_end_ordinal: int | None = None
    cuff_end_s: float | None = None
    end_s: float | None = None    # end of its inflation, for the rest that follows
    deflated_s: float | None = None    # "Cuff xả xong" pressed, its event seen or not
    result_shown_s: float | None = None
    typed: bool = False           # SBP, DBP or a device error typed for it, saved or not
    alarm: str | None = None      # why its result stopped the session
    restarted: bool = False       # an MCU restart came before its t0: it takes none
    needs_deviation_reason: bool = False
    deviation_reason: str | None = None
    status: str | None = None
    sbp_mmhg: int | None = None
    dbp_mmhg: int | None = None
    pulse_rate_bpm: int | None = None
    note: str = ""
    safety_stop: bool = False
    aborted: str | None = None    # reason, for an attempt closed without a label
    inflation: bool | None = None  # when closed without a label: it inflated
    closed: bool = False

    @property
    def inflated(self):
        """A real inflation: a cuff result, typed at least, a board t0 (not for
        screening), or so recorded when the attempt was closed without a label."""
        if self.status is not None or self.typed or self.inflation is True:
            return True
        return self.phase != SCREEN and self.t0_s is not None


class Visit:
    def __init__(self, subject_id, session_id, config, m0_only=False,
                 require_led_lock=False, pilot=False, require_ecg_check=False):
        if config.get("version") not in CONFIG_VERSIONS:
            raise VisitError(f"Config version must be one of {CONFIG_VERSIONS}")
        if session_id not in SESSIONS:
            raise VisitError("session_id must be S001 or S002 (protocol section 3)")
        if not isinstance(pilot, bool):
            raise VisitError("pilot must be True or False")
        self.subject_id, self.session_id, self.config = subject_id, session_id, config
        self.plan = {**PLAN_DEFAULTS, **config.get("plan", {})}
        self.session_number = SESSIONS[session_id]
        self.m0_only, self.require_led_lock = m0_only, require_led_lock
        self.pilot, self.require_ecg_check = pilot, require_ecg_check
        self.ecg_upright = None       # the operator's look at the R wave, per recording
        self.left_arm_skipped = None  # reason, when the left arm is not measured
        self.skip_latched = None      # key of the M0 reading that took M1, M2 out
        self.attempts, self.journal, self.marks = [], [], []
        self.recording = self.device_session_id = None
        self.phase_marks = {}         # phase -> (recording, device session, ordinal)
        self.phase_sent_s = {}        # phase -> PC time the phase mark was sent
        self.started_s = self.stopped = self.last_inflation_end_s = None
        self.stops = []               # reason of every stop; ``stopped`` is the first
        self.rest_started_s = None
        self.stopped_phases = {}      # phase -> PC time of its stop
        self.m2_numbers = {}          # start, final and steps of the M2 count
        self.led_ready, self.led_readjusted, self.readjust_used = False, False, False
        # After a mark whose event was not seen, no new mark for a while, so a late
        # event of the old one cannot be taken for the new one's.
        self.quarantine_until = float("-inf")
        self._log("visit_created", None, subject_id=subject_id, session_id=session_id,
                  m0_only=m0_only, require_led_lock=require_led_lock, pilot=pilot,
                  require_ecg_check=require_ecg_check,
                  config_version=config.get("version"), version=JOURNAL_VERSION)

    @classmethod
    def from_journal(cls, entries, config):
        """The ledger as its journal left it: attempts, labels, stops and latches.
        ``entries`` are the parsed journal lines in order. Marks on their way are not
        restored; such a visit is only read (spec 6.6: it takes no new attempt)."""
        entries = list(entries)
        first = entries[0] if entries else {}
        if first.get("type") != "visit_created" or first.get("version") != JOURNAL_VERSION:
            raise VisitError(f"The journal must start with its {JOURNAL_VERSION} line")
        if first["config_version"] != config.get("version"):
            raise VisitError(f"The visit ran with config {first['config_version']}, not "
                             f"{config.get('version')}")
        visit = cls(first["subject_id"], first["session_id"], config,
                    **{name: first[name] for name in ("m0_only", "require_led_lock",
                                                      "pilot", "require_ecg_check")})
        visit.journal = [first]
        for entry in entries[1:]:
            visit.journal.append(entry)
            visit._apply(entry)
        return visit

    # -- journal and state ---------------------------------------------------
    def _log(self, entry_type, now, /, **fields):
        entry = {"t_s": now, "type": entry_type, **fields}
        self.journal.append(entry)
        return entry

    def _record(self, entry_type, now, /, **fields):
        """A journal line that changes the ledger, and its change."""
        self._apply(self._log(entry_type, now, **fields))

    def _refuse(self, now, why, **fields):
        self._log("refused", now, reason=why, **fields)
        raise VisitError(why)

    def _apply(self, entry):
        """The change one journal line makes to the ledger; most lines make none."""
        kind, now = entry["type"], entry.get("t_s")
        phase = str(entry.get("kind", "")).partition("phase_")[2]   # of a phase mark
        if kind == "visit_started":
            self.started_s = now
        elif kind == "rest_started":
            self.rest_started_s = now
        elif kind == "recording_started":
            self.recording, self.device_session_id = entry["recording"], None
            self.ecg_upright = None
        elif kind in ("device_session", "mcu_restart"):
            self.device_session_id = entry["device_session_id"]
            if entry.get("without_t0") is not None:
                self.attempt(entry["without_t0"]).restarted = True
        elif kind in ("led_lock_ready", "led_lock_not_ready"):
            self.led_ready = kind == "led_lock_ready"
        elif kind == "deviation" and entry["kind"] == "led_readjusted":
            self.readjust_used = self.led_readjusted = True
        elif kind == "ecg_check":
            self.ecg_upright = entry["upright"]
        elif kind == "left_arm_skipped":
            self.left_arm_skipped = entry["reason"]
        elif kind == "mark_sent" and phase:
            self.phase_sent_s[phase] = now
            if phase == "M2":
                self.m2_numbers = {"start": entry["start_number"]}
        elif kind == "mark_event" and phase:
            self.phase_marks[phase] = (entry["recording"], entry["device_session_id"],
                                       entry["ordinal"])
        elif kind == "m2_final_number":
            self.m2_numbers.update(final=entry["number"], steps=entry["steps"])
        elif kind == "maneuvers_skipped":
            self.skip_latched = entry["key"]
        elif kind in ("visit_stopped", "maneuver_stopped"):
            attempt = self.attempt(entry["open_attempt"])
            if kind == "visit_stopped":
                self.stops.append(entry["reason"] or "stopped")
                self.stopped = self.stops[0]
                if attempt is not None and entry["automatic"]:
                    attempt.alarm, attempt.typed = entry["reason"], True
            else:
                self.stopped_phases.setdefault(entry["phase"], now)
            if attempt is not None:
                attempt.safety_stop = True
        elif kind == "attempt_opened":
            self.attempts.append(Attempt(opened_s=now, **{
                name: entry[name] for name in ("key", "phase", "planned_t0_s", "repeat_of",
                                               "repeat_reason", "arm")}))
        elif entry.get("key") and self.attempt(entry["key"]) is not None:
            self._apply_to(self.attempt(entry["key"]), kind, now, entry)

    def _apply_to(self, attempt, kind, now, entry):
        """The change of a line about one attempt."""
        if kind == "motion_marked":
            attempt.motion, attempt.motion_s = True, now
            attempt.motion_us = entry["t_us"]
            attempt.motion_session_id = entry["device_session_id"]
        elif kind == "t0":
            attempt.recording = entry["recording"]
            attempt.device_session_id = entry["device_session_id"]
            attempt.t0_ordinal, attempt.t0_s = entry["ordinal"], now
            attempt.t0_us, attempt.motion = entry["t_us"], entry["motion"]
            attempt.phase_mark_ordinal = entry["phase_mark_ordinal"]
            attempt.needs_deviation_reason = entry["off_plan"]
            # Pressed before the cuff: not of this inflation.
            attempt.deflated_s = attempt.result_shown_s = None
        elif kind == "false_t0":
            attempt.recording = attempt.device_session_id = attempt.t0_ordinal = None
            attempt.t0_s = attempt.t0_us = attempt.phase_mark_ordinal = None
            attempt.needs_deviation_reason = False
            # A motion marked before the false press counts if the real t0 follows it
            # within the window.
            attempt.motion = attempt.motion_s is not None
        elif kind == "cuff_end":
            attempt.cuff_end_ordinal, attempt.cuff_end_s = entry["ordinal"], now
            attempt.end_s = self.last_inflation_end_s = now
        elif kind == "cuff_end_requested":
            attempt.deflated_s = now
        elif kind == "result_shown":
            attempt.result_shown_s = now
        elif kind == "result_typed":
            attempt.typed = True
        elif kind == "labelled":
            attempt.status, attempt.note = entry["status"], entry["note"]
            attempt.sbp_mmhg, attempt.dbp_mmhg = entry["sbp"], entry["dbp"]
            attempt.pulse_rate_bpm = entry["pulse"]
            attempt.deviation_reason = entry["deviation_reason"]
            attempt.safety_stop = attempt.safety_stop or entry["safety_stop"]
            attempt.closed = True
            attempt.end_s = attempt.cuff_end_s or now
            self.last_inflation_end_s = max(attempt.end_s,
                                            self.last_inflation_end_s or attempt.end_s)
        elif kind == "attempt_aborted":
            attempt.aborted, attempt.inflation = entry["reason"], entry["inflated"]
            attempt.closed = True
            if attempt.inflated:
                attempt.end_s = self.last_inflation_end_s = attempt.cuff_end_s or now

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
        """M1 and M2 are out of this session (safety rule (b), one-way)."""
        return self.skip_latched is not None

    def _m0_mean_high(self, readings):
        """The mean of the M0 ``readings`` so far, repeats included, is at least 140 SBP
        or 90 DBP; each of the two over the readings that have it (None: not typed)."""
        rule = self.config["safety"]
        for column, limit in zip(zip(*readings), (rule["skip_maneuvers_m0_mean_sbp"],
                                                  rule["skip_maneuvers_m0_mean_dbp"])):
            numbers = [value for value in column if value is not None]
            if numbers and sum(numbers) / len(numbers) >= limit:
                return True
        return False

    def screening_planned(self):
        """Screening inflations of this session: both arms in session 1, the right
        one only when the left arm is left out."""
        if self.session_number != 1:
            return 0
        return self.config["screening_inflations_session1"] - bool(self.left_arm_skipped)

    def screening_arms_left(self):
        """Arms still to measure at screening, in the order of the protocol."""
        done = {a.arm for a in self.attempts if a.phase == SCREEN and a.inflated}
        arms = ARMS[:self.screening_planned()]
        return [arm for arm in arms if arm not in done]

    def interarm(self, typed=None):
        """The two screening readings and their SBP difference (protocol 4), with the
        flag ``interarm_diff``; None until both arms have a valid reading. ``typed``:
        {arm: (SBP, DBP)} of a reading about to be recorded."""
        by_arm = {**{a.arm: (a.sbp_mmhg, a.dbp_mmhg) for a in self.attempts
                     if a.phase == SCREEN and a.status == "valid"}, **(typed or {})}
        if set(by_arm) != set(ARMS):
            return None
        difference = abs(by_arm["right"][0] - by_arm["left"][0])
        return {**{arm: list(by_arm[arm]) for arm in ARMS},
                "sbp_difference_mmhg": difference,
                "interarm_diff": difference >= self.plan["interarm_sbp_mmhg"]}

    def cap(self):
        caps = self.config["inflation_cap"]
        base = caps["m0_only" if self.m0_only or self.maneuvers_skipped() else "full"]
        return base + self.screening_planned()

    def unresolved_mark(self):
        return next((m for m in self.marks
                     if m["state"] in ("queued", "acked")), None)

    # -- recording, device session, LED lock and R wave --------------------------
    def start(self, now):
        self._record("visit_started", now)

    def rest_started(self, now):
        """The participant sat down to rest (protocol 6.1: >= 10 minutes before M0)."""
        self._record("rest_started", now)

    def recording_started(self, recording, now, kind="measurement"):
        self._resolve_marks(now, "recording_changed")
        self.set_led_ready(False, now, "new recording")
        self._record("recording_started", now, recording=recording, kind=kind)

    def device_session(self, device_session_id, now):
        """A SESSION_ID seen in the stream. A new one after another is an MCU
        restart: marks still waiting are resolved and the LED lock must be
        confirmed again (spec 6.6). An open attempt that needs a t0 and has none takes
        none any more: it would come in another MCU session, perhaps before the lock is
        confirmed. It stays open, because its cuff may have run with the t0 lost, and the
        operator saves its result or cancels it saying whether the cuff inflated (since
        2026-12-24; it was closed as not inflated)."""
        if device_session_id == self.device_session_id:
            return
        if self.device_session_id is None:
            self._record("device_session", now, device_session_id=device_session_id)
            return
        self._resolve_marks(now, "mcu_restart")
        self.set_led_ready(False, now, "MCU restart")
        attempt = self.open_attempt
        waiting = attempt is not None and attempt.phase != SCREEN and attempt.t0_s is None
        self._record("mcu_restart", now, device_session_id=device_session_id,
                     without_t0=attempt.key if waiting else None)

    def set_led_ready(self, ready, now, why=""):
        """The app confirmed (or lost) the locked LED codes in the current MCU
        session: a successful 0xD3 of the lock command and a running 0xD2 state of
        the same generation with those codes."""
        if bool(ready) != self.led_ready:
            self._record("led_lock_ready" if ready else "led_lock_not_ready", now, why=why)

    def start_readjust(self, now, evidence):
        """Readjust the LED codes once in a later session (protocol 6.1): only in
        session >= 2, once; sets ``led_readjusted`` for every row of the visit."""
        if self.session_number < 2:
            self._refuse(now, "LED readjustment only in a later session")
        if self.stopped:
            self._refuse(now, "the session was stopped")
        if self.readjust_used:
            self._refuse(now, "the LED codes were already readjusted once")
        if self.open_attempt is not None:
            self._refuse(now, f"attempt {self.open_attempt.key} is still open")
        self.set_led_ready(False, now, "readjustment")
        self._record("deviation", now, kind="led_readjusted", evidence=evidence)

    def check_ecg(self, upright, now, reason=""):
        """The operator looked at the ECG of this recording before M0. Swapped arm
        leads turn lead I upside down and move the R mark by about 30 ms. A wave that
        still points down with the leads checked needs its ``reason``."""
        if not isinstance(upright, bool):
            self._refuse(now, "say whether the R wave points up")
        if not upright and not str(reason).strip():
            self._refuse(now, "the R wave points down: check the arm leads, then look again")
        self._record("ecg_check", now, upright=upright, reason=reason,
                     recording=self.recording)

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

    def m1_end_s(self):
        """When M1 ended: its paced breathing (the full time, or its stop) or its
        cuff, whichever came last; None when it never started."""
        ends = [a.end_s for a in self.attempts if a.phase == "M1" and a.end_s is not None]
        if "M1" in self.phase_sent_s:
            duration = self.config.get("breathing", {}).get("duration_s", M1_DURATION_S)
            ends.append(min(self.phase_sent_s["M1"] + duration,
                            self.stopped_phases.get("M1", float("inf"))))
        return max(ends, default=None)

    def m2_rest_left_s(self, now):
        """Seconds of the rest between M1 and M2 still to come (protocol 6.4)."""
        end = self.m1_end_s()
        return 0.0 if end is None else max(0.0, end + self.plan["rest_m1_m2_s"] - now)

    def _check_order(self, phase, repeat_of, now):
        # Prerequisites count closed attempts that really inflated (an attempt
        # cancelled before any inflation does not use its slot).
        done = [a for a in self.attempts if a.closed and a.inflated]
        if phase in PHASES and self.session_number == 1:
            if sum(a.phase == SCREEN for a in done) < self.screening_planned():
                self._refuse(now, "screening (both arms) comes before M0 in session 1")
        if phase == "M0" and repeat_of is not None and (
                self.phase_sent_s or any(a.phase in ("M1", "M2") for a in done)):
            self._refuse(now, "repeats only at M0, before M1 or M2 starts")
        if phase in ("M1", "M2"):
            slots = self.config["slots_per_phase"]["M0"]
            if sum(a.phase == "M0" and a.repeat_of is None for a in done) < slots:
                self._refuse(now, f"{phase} comes after the {slots} M0 attempts")
            if not self.m0_readings():
                self._refuse(now, f"{phase} needs an M0 reading, to judge 140/90")
        if phase == "M1":
            if "M2" in self.phase_sent_s or any(a.phase == "M2" for a in done):
                self._refuse(now, "M1 comes before M2")
        if phase == "M2":
            # An M1 attempt cancelled before its cuff counts only when the breathing
            # had started: the rest below then waits for its end.
            if "M1" not in self.stopped_phases and not any(
                    a.phase == "M1" and a.closed and (a.inflated or "M1" in self.phase_sent_s)
                    for a in self.attempts):
                self._refuse(now, "M2 comes after M1")
            left = self.m2_rest_left_s(now)
            if left > 0:
                self._refuse(now, f"rest at least {self.plan['rest_m1_m2_s']} s between M1 "
                                  f"and M2 ({left:.0f} s left)")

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
        if phase != SCREEN and self.require_ecg_check and self.ecg_upright is None:
            self._refuse(now, "the R wave was not checked in this recording")
        rest = self.config["rest_between_inflations_s"]
        if (self.last_inflation_end_s is not None
                and now - self.last_inflation_end_s < rest):
            self._refuse(now, f"rest at least {rest} s between inflations "
                              f"({now - self.last_inflation_end_s:.0f} s so far)")
        if self.inflations() >= self.cap():
            self._refuse(now, f"inflation cap {self.cap()} reached")
        self._check_order(phase, repeat_of, now)
        same = [a for a in self.attempts if a.phase == phase]
        arm = None
        if phase == SCREEN:
            if self.session_number != 1:
                self._refuse(now, "screening inflations only in session 1")
            if not self.screening_arms_left():
                self._refuse(now, "both screening inflations are done")
            if repeat_of is not None:
                self._refuse(now, "screening inflations are not repeated")
            arm = self.screening_arms_left()[0]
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
        self._record("attempt_opened", now, key=key, phase=phase, arm=arm,
                     planned_t0_s=planned_t0_s, repeat_of=repeat_of,
                     repeat_reason=repeat_reason)
        return self.attempt(key)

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
        # As for the slots, a repeat closed before its cuff inflated is none.
        repeats = [a.repeat_of for a in self.attempts
                   if a.repeat_of is not None and a.inflated]
        if repeat_of in repeats:
            self._refuse(now, f"{repeat_of} is already repeated")
        if reason == "no_result" and parent.status != "no_result":
            self._refuse(now, f"{repeat_of} has a result ({parent.status})")
        if reason == "observed_motion" and not parent.motion:
            self._refuse(now, f"no motion was marked in the {self.plan['motion_window_s']} s "
                              f"before the t0 of {repeat_of}")
        if len(repeats) >= self.config["max_repeats"]:
            self._refuse(now, f"at most {self.config['max_repeats']} repeats per session")

    def skip_left_arm(self, now, reason):
        """The left arm is not measured at screening, for a reason the participant
        gave (screening form section 3); the participant stays in the study."""
        if self.session_number != 1:
            self._refuse(now, "screening inflations only in session 1")
        if any(a.arm == "left" and (a.inflated or not a.closed) for a in self.attempts):
            self._refuse(now, "the left arm was already measured")
        if not str(reason).strip():
            self._refuse(now, "a reason is needed")
        self._record("left_arm_skipped", now, reason=reason)

    # -- code-4 marks --------------------------------------------------------
    def send_mark(self, kind, now, **fields):
        """Queue a code-4 mark: ``motion`` (operator saw motion before the cuff),
        ``phase_M1`` (paced breathing starts), ``phase_M2`` (the four-digit
        ``start_number`` was read out) or ``event``. Returns the mark (the app sends
        the command and gives its inbox line with ``mark_line``), or None for a
        motion seen after t0 (a deviation only, nothing is sent)."""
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
            if any(a.phase == phase and a.inflated for a in self.attempts):
                self._refuse(now, f"{phase} is already done")
            self._check_order(phase, None, now)
        if phase == "M2":
            number = fields.get("start_number")
            if not isinstance(number, int) or not 1000 <= number <= 9999:
                self._refuse(now, "the number read out for M2 has four digits")
        mark = {"id": len(self.marks) + 1, "kind": kind, "sent_s": now, "line": None,
                "state": "queued", "attempt": attempt.key if attempt else None,
                "recording": self.recording, "device_session_id": self.device_session_id}
        self.marks.append(mark)
        self._record("mark_sent", now, mark=mark["id"], kind=kind,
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
        """The operator pressed "Cuff xả xong"; the app then sends MARK_EVENT 2. The
        press alone says that the cuff had inflated (``false_t0``)."""
        attempt = self.open_attempt or next(
            (a for a in reversed(self.attempts)
             if a.t0_s is not None and a.cuff_end_s is None), None)
        self._record("cuff_end_requested", now, key=attempt.key if attempt else None)

    def _motion_gap_s(self, attempt, now, t_us):
        """Seconds from the last motion mark of ``attempt`` to its t0, on the device
        clock when both events carry it, else on the PC clock; None without a mark."""
        if attempt.motion_s is None:
            return None
        if (attempt.motion_us is not None and t_us is not None
                and attempt.motion_session_id == self.device_session_id):
            return (t_us - attempt.motion_us) / 1e6
        return now - attempt.motion_s

    def device_event(self, code, ordinal, now, t_us=None):
        """An event packet (0xC1) of the stream, in the current recording and
        device session; ``t_us`` is its time on the device clock."""
        where = {"recording": self.recording, "device_session_id": self.device_session_id,
                 "ordinal": ordinal, "t_us": t_us}
        if code == EVENT_T0:
            attempt = self.open_attempt
            if attempt is None or attempt.phase == SCREEN or attempt.t0_s is not None:
                self._log("t0_outside_attempt", now, **where)
                return None
            refused = ("t0_after_stop" if self.stopped or attempt.phase in self.stopped_phases
                       else "t0_after_restart" if attempt.restarted
                       else "t0_after_result" if attempt.typed else None)
            if refused is not None:
                self._log(refused, now, key=attempt.key, **where)
                return None
            mark = self.phase_marks.get(attempt.phase)
            here = mark is not None and mark[:2] == (self.recording, self.device_session_id)
            late = self.config["reminders_s"]["t0_late_vs_plan"]
            gap, window = self._motion_gap_s(attempt, now, t_us), self.plan["motion_window_s"]
            motion = gap is not None and 0 <= gap <= window
            self._record("t0", now, key=attempt.key, **where,
                         planned_t0_s=attempt.planned_t0_s, motion=motion,
                         phase_mark_ordinal=mark[2] if here else None,
                         off_plan=(attempt.planned_t0_s is not None
                                   and abs(now - attempt.planned_t0_s) > late))
            if gap is not None and not motion:
                self._log("deviation", now, key=attempt.key, kind="motion_outside_window",
                          gap_s=gap, window_s=window)
            return attempt.key
        if code == EVENT_CUFF_END:
            with_t0 = [a for a in self.attempts if a.t0_s is not None]
            last = with_t0[-1] if with_t0 else None
            if (last is None or last.cuff_end_ordinal is not None
                    or (last.recording, last.device_session_id)
                    != (self.recording, self.device_session_id)):
                self._log("cuff_end_outside_attempt", now, **where)
                return None
            self._record("cuff_end", now, key=last.key, **where)
            return last.key
        if code == EVENT_MARK:
            mark = self.unresolved_mark()
            if mark is None or (mark["recording"], mark["device_session_id"]) != (
                    self.recording, self.device_session_id):
                self._log("unmatched_mark", now, **where)
                return None
            mark["state"], mark["ordinal"] = "matched", ordinal
            kind = mark["kind"]
            if kind == "motion":
                attempt = self.attempt(mark["attempt"] or "")
                if attempt is not None and not attempt.closed and attempt.t0_s is None:
                    self._record("motion_marked", now, key=attempt.key, **where)
                else:
                    self._log("deviation", now, key=mark["attempt"],
                              kind="motion_event_after_t0", **where)
            self._record("mark_event", now, mark=mark["id"], kind=kind, **where)
            return kind
        self._log("other_event", now, code=code, **where)
        return None

    def false_t0(self, now, reason):
        """The t0 of the open attempt was pressed by mistake (no inflation)."""
        attempt = self.open_attempt
        if attempt is None or attempt.t0_s is None:
            self._refuse(now, "no t0 to withdraw")
        if attempt.typed or any(t is not None for t in (
                attempt.cuff_end_s, attempt.deflated_s, attempt.result_shown_s)):
            self._refuse(now, f"the cuff of {attempt.key} inflated: its t0 stays")
        if not reason:
            self._refuse(now, "a reason is needed")
        self._record("false_t0", now, key=attempt.key, ordinal=attempt.t0_ordinal,
                     reason=reason)

    def result_shown(self, now):
        attempt = self.open_attempt
        if attempt is None:
            self._refuse(now, "no open attempt")
        self._record("result_shown", now, key=attempt.key)

    def label(self, status, now, sbp=None, dbp=None, pulse=None, note="", confirm=(),
              deviation_reason=None):
        """The cuff result of the open attempt; closes it. A reading >= 180/110 or
        a device error stops the visit at once (``stop_visit`` in the returned
        actions: the app shows the safety procedure and asks for the report);
        ``skip_maneuvers`` when the mean of the M0 readings now reaches 140/90;
        ``report_interarm`` when the two arms of the screening differ by 10 mmHg or
        more (tell the participant both readings).

        The first two are decided before anything else about the label (``_judge``):
        only a possible typing error in SBP or DBP goes before them, and the question
        about it names nothing else. When the label is then refused or asked about, they
        stand and the error carries them in ``actions``. A value that is not a whole
        number comes as typed and is refused. ``confirm``: the names of
        ``NeedsConfirmation`` the operator has said yes to, or True for all."""
        attempt = self.open_attempt
        if attempt is None:
            self._refuse(now, "no open attempt")
        if status not in STATUSES:
            self._refuse(now, f"status must be one of {STATUSES}")
        values = {"sbp_mmhg": sbp, "dbp_mmhg": dbp, "pulse_rate_bpm": pulse}
        ranges = self.config["label_ranges"]
        outside = [name for name, value in values.items()
                   if _whole(value) and not ranges[name][0] <= value <= ranges[name][1]]
        missing = []
        if status == "valid" and attempt.phase != SCREEN:   # protocol 6.2
            missing = [name for name, value in (("pulse_rate_bpm", pulse),
                                                ("result_shown", attempt.result_shown_s))
                       if value is None]
        said_yes = {*values, "result_shown"} if confirm is True else set(confirm or ())
        odd = [name for name in outside if name not in said_yes]
        if not attempt.typed and (_whole(sbp) or _whole(dbp)):
            self._record("result_typed", now, key=attempt.key)
        if status != "device_error":
            if _whole(sbp) and _whole(dbp) and not dbp < sbp:
                self._refuse(now, "DBP must be below SBP", sbp=sbp, dbp=dbp)
            if {"sbp_mmhg", "dbp_mmhg"} & set(odd):
                self._ask(now, attempt, [n for n in odd if n != "pulse_rate_bpm"], [])
        why, actions = self._judge(attempt, status, sbp, dbp, now)
        try:
            if status == "valid":
                for name in ("sbp_mmhg", "dbp_mmhg"):
                    if not _whole(values[name]):
                        self._refuse(now, f"{name} must be an integer")
            elif sbp is not None or dbp is not None:
                self._refuse(now, "only a valid result carries SBP/DBP")
            if pulse is not None and not _whole(pulse):
                self._refuse(now, "pulse_rate_bpm must be an integer")
            # A stop asks for nothing more: a missing reason, pulse or time stays
            # empty in the journal.
            if attempt.needs_deviation_reason and not deviation_reason and why is None:
                late = self.config["reminders_s"]["t0_late_vs_plan"]
                self._refuse(now, f"t0 was more than {late} s off the plan: give the reason")
            gaps = [n for n in missing if n not in said_yes] if why is None else []
            if odd or gaps:
                self._ask(now, attempt, odd, gaps)
        except VisitError as exc:
            exc.actions = tuple(actions)
            raise
        arms = (self.interarm({attempt.arm: (sbp, dbp)})
                if attempt.phase == SCREEN and status == "valid" else None)
        if arms is not None:
            self._log("interarm", now, **arms)
            if arms["interarm_diff"]:
                actions.append("report_interarm")
        # Last: a journal cut by a power cut never holds a result without what
        # followed from it.
        self._record("labelled", now, key=attempt.key, phase=attempt.phase, arm=attempt.arm,
                     status=status, sbp=sbp, dbp=dbp, pulse=pulse,
                     outside_confirmed=outside, missing=missing,
                     deviation_reason=deviation_reason, safety_stop=why is not None,
                     note=note)
        return actions

    def _ask(self, now, attempt, outside, missing):
        self._log("label_needs_confirmation", now, key=attempt.key, fields=outside,
                  missing=missing)
        raise NeedsConfirmation(outside, missing)

    def _judge(self, attempt, status, sbp, dbp, now):
        """The safety decisions of a typed result, latched and journaled at once; both
        rules read every whole number typed, whatever the status says and also when the
        other of the two is missing. Returns why the visit stops, or None, and the
        actions that are new: a result typed again after a refused label decides nothing
        twice."""
        rule, actions, why = self.config["safety"], [], None
        typed = [value if _whole(value) else None for value in (sbp, dbp)]
        if status == "device_error":
            why = f"cuff device error at {attempt.key}"
        elif any(value is not None and value >= rule[name]
                 for value, name in zip(typed, ("stop_sbp", "stop_dbp"))):
            read = "/".join("?" if value is None else str(value) for value in typed)
            why = f"safety rule (a): reading {read} at {attempt.key}"
        if why is not None and attempt.alarm is None:
            actions.append("stop_visit")
            self._latch(now, why, automatic=True)
        if (attempt.phase == "M0" and typed != [None, None]
                and not self.maneuvers_skipped()
                and self._m0_mean_high([*self.m0_readings(), typed])):
            actions.append("skip_maneuvers")
            self._record("maneuvers_skipped", now, key=attempt.key, reading=typed)
        return why, actions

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
        # A t0 that was not withdrawn, or a typed result, is an inflation whatever is
        # stated.
        counted = inflated or attempt.inflated
        self._record("attempt_aborted", now, key=attempt.key, reason=reason,
                     stated=inflated, inflated=counted)

    def m2_final(self, number, now):
        """The number the participant said once the M2 cuff had deflated (None: said
        none). It only shows whether they kept counting and never drops a label
        (protocol 6.4); ``steps`` counts the subtractions when they add up."""
        if "start" not in self.m2_numbers:
            self._refuse(now, "no M2 starting number was read out")
        if not any(a.phase == "M2" and a.end_s is not None for a in self.attempts):
            self._refuse(now, "the final number comes after the M2 cuff has deflated")
        if number is not None and (not isinstance(number, int) or isinstance(number, bool)):
            self._refuse(now, "the final number must be an integer")
        steps = None
        if number is not None:
            count, rest = divmod(self.m2_numbers["start"] - number, M2_STEP)
            steps = count if rest == 0 and count >= 0 else None
        self._record("m2_final_number", now, start=self.m2_numbers["start"], number=number,
                     steps=steps)

    # -- stops -------------------------------------------------------------
    def stop_maneuver(self, phase, now, reason):
        if phase not in ("M1", "M2"):
            self._refuse(now, "only M1 or M2 can be stopped on its own")
        attempt = self.open_attempt
        of_phase = attempt is not None and attempt.phase == phase
        self._record("maneuver_stopped", now, phase=phase, reason=reason,
                     open_attempt=attempt.key if of_phase else None)

    def _latch(self, now, reason, automatic):
        attempt = self.open_attempt
        self._record("visit_stopped", now, reason=reason, automatic=automatic,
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
        planned cuff time, the look at the R wave, the final number of M2, session
        time."""
        out, times = [], self.config["reminders_s"]
        attempt = self.open_attempt
        if attempt is not None and (self.stopped or attempt.phase in self.stopped_phases):
            out.append(("close_attempt", attempt.key))     # never "press the cuff" again
        elif attempt is not None and attempt.t0_s is not None:
            waited = now - attempt.t0_s
            if attempt.cuff_end_s is None and waited >= times["cuff_end_after_t0"]:
                out.append(("press_cuff_end", attempt.key))
        elif attempt is not None and attempt.restarted:
            out.append(("close_after_restart", attempt.key))
        elif attempt is not None and attempt.typed and attempt.phase != SCREEN:
            out.append(("close_after_result", attempt.key))
        elif attempt is not None and attempt.planned_t0_s is not None:
            out.append(("cuff_in_s", round(attempt.planned_t0_s - now)))
        rest = self.config["rest_between_inflations_s"]
        if not self.stopped and self.last_inflation_end_s is not None and \
                now - self.last_inflation_end_s < rest:
            out.append(("rest_s_left", round(rest - (now - self.last_inflation_end_s))))
        m1_over = "M1" in self.stopped_phases or any(
            a.phase == "M1" and a.closed for a in self.attempts)
        if m1_over and "M2" not in self.phase_sent_s and "M2" not in self.stopped_phases \
                and not self.stopped and self.m2_rest_left_s(now) > 0:
            out.append(("m2_rest_s_left", round(self.m2_rest_left_s(now))))
        if self.require_ecg_check and self.ecg_upright is None and not self.stopped \
                and not self.screening_arms_left():
            out.append(("check_r_wave", None))
        if not self.stopped and "start" in self.m2_numbers and \
                "final" not in self.m2_numbers and any(
                    a.phase == "M2" and a.end_s is not None for a in self.attempts):
            out.append(("m2_final_number", None))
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

    def cuff_log_rows(self):
        """Rows of ``cuff-log-v2`` (docs/data_convention.md 4.4), in attempt order:
        every closed M0-M2 attempt with a t0 and a label. Screening stays out.
        ``pilot`` and ``led_readjusted`` are the visit's, the same on every row,
        earlier ones included."""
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
                "led_readjusted": str(int(self.led_readjusted)),
                "pilot": str(int(self.pilot)),
                "note": a.note, "repeat_of_event_id": text(a.repeat_of),
                "repeat_reason": text(a.repeat_reason)})
        return rows

    def snapshot(self):
        """The attempts as plain dicts, for the report and the printed form."""
        return [asdict(a) for a in self.attempts]
