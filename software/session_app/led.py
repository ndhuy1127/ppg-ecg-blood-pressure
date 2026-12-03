"""Per-subject PPG LED calibration and lock for the session app (protocol 6.1).

Pure code: DC summaries in, proposed codes and the lock out. The app shows each
proposal and sends it only when the operator presses Send (every command
reconfigures the MAX30101 and starts a new chain in the data, spec section 6.2).
Nothing here opens a port or a file.

Procedure (protocol section 6.1, decided 2026-10-29; codes in 0.2 mA steps, the
green code is the code of each of its two LEDs):

1. start from the bring-up codes: red and IR 0x24, green 0x12;
2. per colour, the mean DC of the first full 10 s window of contiguous samples
   taken after the chip reports the current codes (0xD2), in percent of the ADC
   full scale, plus the samples at the ADC ceiling of the configured resolution;
3. a sample at the ceiling -> one step down (before anything else); else DC
   below 30 % -> one step up, above 70 % -> one step down. Packets with ALC
   overflow are shown and journaled, not used for the step: the flag is latched
   per packet and gives no direction for one colour (decided 2026-11-29). Steps 0x08 for red and IR, 0x04 for green
   (1.6 mA a colour); never above 0x7F nor below 0x04 (red, IR) / 0x02 (green);
4. at most 6 rounds; a colour at a bound that still needs a step stops there.
   Final code: the code in range; else the last code without a sample at the
   ceiling; else the minimum. Colours not in range go to ``outside_dc_range``;
5. the codes and ``outside_dc_range`` are the ``ppg_led_lock`` of the session
   metadata (packet_receiver.study_metadata checks it).
"""

from dataclasses import dataclass, field

from software.data_io.command_wire import LED_CODE_MAX

COLORS = ("green", "red", "ir")
START = {"green": 0x12, "red": 0x24, "ir": 0x24}
STEP = {"green": 0x04, "red": 0x08, "ir": 0x08}
MINIMUM = {"green": 0x02, "red": 0x04, "ir": 0x04}
DC_RANGE = (30.0, 70.0)
MAX_ROUNDS = 6
WINDOW_S = 10.0


class LedError(ValueError):
    """A step the procedure refuses; nothing changes."""


@dataclass
class Reading:
    """The 10 s window of one colour with the current codes."""

    mean_percent: float
    ceiling_samples: int
    alc_packets: int
    seconds: float

    @property
    def saturated(self):
        return self.ceiling_samples > 0

    @property
    def in_range(self):
        return DC_RANGE[0] <= self.mean_percent <= DC_RANGE[1] and not self.saturated


@dataclass
class Calibration:
    """One run of the procedure; ``rounds`` holds (codes, readings) of each
    measured round in order."""

    codes: dict = field(default_factory=lambda: dict(START))
    rounds: list = field(default_factory=list)
    stopped: set = field(default_factory=set)     # colours held at a bound

    def ready(self, readings):
        """True when every colour has a full window with the current codes."""
        return all(c in readings and readings[c].seconds >= WINDOW_S - 1e-9
                   for c in COLORS)

    def measure(self, readings, applied):
        """Record the windows of the current codes and return the next codes,
        or None when the procedure ends (all in range, all held, or 6 rounds).
        ``applied``: the LED codes of the running 0xD2 state (``led_codes``); the
        windows count only when they are the current codes."""
        if applied != lock_codes(self.codes):
            raise LedError("the chip does not report the current codes yet")
        if not self.ready(readings):
            raise LedError("every colour needs a full 10 s window with the current codes")
        if len(self.rounds) >= MAX_ROUNDS:
            raise LedError(f"at most {MAX_ROUNDS} rounds")
        self.rounds.append((dict(self.codes), {c: readings[c] for c in COLORS}))
        if len(self.rounds) >= MAX_ROUNDS:
            return None
        proposal, change = dict(self.codes), False
        for color in COLORS:
            reading = readings[color]
            if reading.in_range or color in self.stopped:
                continue
            down = reading.saturated or reading.mean_percent > DC_RANGE[1]
            target = self.codes[color] + (-STEP[color] if down else STEP[color])
            bounded = min(LED_CODE_MAX, max(MINIMUM[color], target))
            if bounded == self.codes[color]:
                self.stopped.add(color)       # at a bound and still needs a step
                continue
            proposal[color], change = bounded, True
        if not change:
            return None
        self.codes = proposal
        return dict(proposal)

    def lock(self):
        """``ppg_led_lock`` from the measured rounds (protocol 6.1 step 4)."""
        if not self.rounds:
            raise LedError("no measured round")
        out, outside = {}, []
        for color in COLORS:
            history = [(codes[color], readings[color]) for codes, readings in self.rounds]
            good = [code for code, r in history if r.in_range]
            if good:
                out[color] = good[-1]
                continue
            outside.append(color)
            unsaturated = [code for code, r in history if not r.saturated]
            out[color] = unsaturated[-1] if unsaturated else MINIMUM[color]
        return {**out, "outside_dc_range": outside}


def command(codes):
    """The ``set_ppg_led`` inbox entry of ``codes``."""
    for color in COLORS:
        if not MINIMUM[color] <= int(codes[color]) <= LED_CODE_MAX:
            raise LedError(f"{color} code 0x{int(codes[color]):02X} out of range")
    return {"cmd": "set_ppg_led", "green": int(codes["green"]), "red": int(codes["red"]),
            "ir": int(codes["ir"])}


def lock_codes(lock):
    """LED register codes a ``ppg_led_lock`` stands for (as ``led_codes`` gives
    them from a 0xD2 state)."""
    return {"red": lock["red"], "ir": lock["ir"], "green_led3": lock["green"],
            "green_led4": lock["green"]}


class LockTracker:
    """Whether the locked codes are in effect in the current MCU session (spec
    6.2, decided 2026-11-29): the app queues the lock command at every new
    SESSION_ID of a measurement recording; the codes count only after that
    command's successful 0xD3 and a running MAX30101 0xD2 state of the same
    generation with exactly the locked codes, in either order. A restart, a
    stopped chip or another state takes it back."""

    def __init__(self, lock):
        self.lock = dict(lock)
        self.codes = lock_codes(lock)
        self.session_id = None
        self.reset()

    def reset(self):
        self.line = None              # inbox line of the lock command in flight
        self.acked_generation = None
        self.need_send = True

    def new_session(self, session_id):
        if session_id != self.session_id:
            self.session_id = session_id
            self.reset()

    def queued(self, line):
        self.line, self.need_send = line, False

    def outcome(self, line, event, result=None, generation=None):
        """An entry of the logger's command journal; returns True when it is about
        the lock command."""
        if line != self.line:
            return False
        if event == "acked" and result == "ok":
            self.acked_generation = generation
        elif event in ("acked", "unknown", "expired", "rejected", "not_sent",
                       "session_changed"):
            self.line, self.need_send = None, True   # send it again
        return True

    def ready(self, running, state):
        """``running`` and ``state`` of the live monitor (generation, codes)."""
        return (self.acked_generation is not None and running is True
                and isinstance(state, tuple) and len(state) == 2
                and state[0] == self.acked_generation and state[1] == self.codes)
