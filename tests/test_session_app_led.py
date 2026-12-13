"""LED calibration of the session app (protocol 6.1; software/session_app/led.py)."""

import pytest

from software.data_io.packet_receiver import validate_metadata  # noqa: F401
from software.session_app import led


def reading(mean, ceiling=0, alc=0, seconds=10.0):
    return led.Reading(mean_percent=mean, ceiling_samples=ceiling, alc_packets=alc,
                       seconds=seconds)


def readings(green, red, ir):
    return {"green": green, "red": red, "ir": ir}


def measure(cal, values):
    return cal.measure(values, led.lock_codes(cal.codes))


def test_steps_follow_the_protocol_rule():
    cal = led.Calibration()
    assert cal.codes == {"green": 0x12, "red": 0x24, "ir": 0x24}
    nxt = measure(cal, readings(reading(5.0), reading(50.0), reading(80.0)))
    # Green low -> +0x04; red in range -> kept; IR high -> -0x08.
    assert nxt == {"green": 0x16, "red": 0x24, "ir": 0x1C}


def test_ceiling_samples_step_down_and_alc_overflow_is_only_reported():
    cal = led.Calibration()
    nxt = measure(cal, readings(reading(5.0, ceiling=3), reading(40.0, alc=1),
                               reading(80.0)))
    # A ceiling sample wins over a low mean; ALC overflow alone changes nothing.
    assert nxt == {"green": 0x0E, "red": 0x24, "ir": 0x1C}
    assert cal.rounds[0][1]["red"].alc_packets == 1


def test_windows_count_only_with_the_codes_the_chip_reports():
    cal = led.Calibration()
    with pytest.raises(led.LedError, match="does not report"):
        cal.measure(readings(reading(50), reading(50), reading(50)),
                    led.lock_codes({"green": 0x12, "red": 0x2C, "ir": 0x24}))


def test_needs_a_full_window_with_the_current_codes():
    cal = led.Calibration()
    with pytest.raises(led.LedError, match="10 s"):
        measure(cal, readings(reading(50, seconds=6.0), reading(50), reading(50)))
    with pytest.raises(led.LedError):
        measure(cal, {"green": reading(50), "red": reading(50)})


def test_ends_when_all_in_range_and_locks_those_codes():
    cal = led.Calibration()
    assert measure(cal, readings(reading(50), reading(45), reading(60))) is None
    assert cal.lock() == {"green": 0x12, "red": 0x24, "ir": 0x24, "outside_dc_range": []}


def test_bounds_hold_a_colour_and_mark_it_outside():
    # Green stays at 1 % however high it goes: it climbs to 0x7F, stops there and is
    # locked at its last unsaturated code, listed outside the range.
    cal = led.Calibration()
    codes = []
    for _ in range(led.MAX_ROUNDS):
        nxt = measure(cal, readings(reading(1.0), reading(50), reading(50)))
        codes.append(dict(cal.codes))
        if nxt is None:
            break
    lock = cal.lock()
    assert lock["outside_dc_range"] == ["green"]
    assert lock["green"] == cal.rounds[-1][0]["green"]
    assert len(cal.rounds) <= led.MAX_ROUNDS
    assert lock["red"] == 0x24 and lock["ir"] == 0x24


def test_minimum_code_holds_and_saturation_everywhere_gives_the_minimum():
    cal = led.Calibration(codes={"green": 0x02, "red": 0x04, "ir": 0x04})
    assert measure(cal, readings(reading(90, ceiling=5), reading(90, ceiling=5),
                                reading(90, ceiling=5))) is None
    assert cal.stopped == {"green", "red", "ir"}
    assert cal.lock() == {"green": 0x02, "red": 0x04, "ir": 0x04,
                          "outside_dc_range": ["green", "red", "ir"]}


def test_never_above_0x7f_and_at_most_six_rounds():
    cal = led.Calibration(codes={"green": 0x7C, "red": 0x7A, "ir": 0x24})
    nxt = measure(cal, readings(reading(1), reading(1), reading(50)))
    assert nxt == {"green": 0x7F, "red": 0x7F, "ir": 0x24}
    for _ in range(led.MAX_ROUNDS - 1):
        measure(cal, readings(reading(1), reading(1), reading(50)))
        if len(cal.rounds) >= led.MAX_ROUNDS or not (
                {"green", "red"} - cal.stopped):
            break
    with pytest.raises(led.LedError):
        while True:
            measure(cal, readings(reading(1), reading(1), reading(50)))


def test_lock_is_valid_session_metadata():
    from software.data_io.packet_receiver import LED_COLORS, LED_LOCK_FIELDS

    cal = led.Calibration()
    measure(cal, readings(reading(50), reading(50), reading(10)))
    lock = cal.lock()
    assert set(lock) == LED_LOCK_FIELDS and set(LED_COLORS) <= set(lock)
    assert led.command(lock) == {"cmd": "set_ppg_led", "green": lock["green"],
                                 "red": lock["red"], "ir": lock["ir"]}
    assert led.lock_codes(lock)["green_led4"] == lock["green"]
    with pytest.raises(led.LedError):
        led.command({"green": 0x01, "red": 0x24, "ir": 0x24})
