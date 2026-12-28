"""Live stream reader and demo device of the session app (SYNTHETIC)."""

import json
from collections import deque
from pathlib import Path

import numpy as np
import pytest

from software.data_io.packet_wire import StreamDecoder
from software.device.features import load_config
from software.session_app import prep
from software.session_app.fake_device import FakeDevice
from software.session_app.live import ECG_MV_PER_CODE, LiveStream, ecg_display

INGEST = json.loads((Path(__file__).parents[1] / prep.INGEST_CONFIG).read_text("utf-8"))
SIGNAL, ECG_RULE = load_config(INGEST)[0], INGEST["ecg_amplitude"]


@pytest.fixture(scope="module")
def device_bytes():
    device = FakeDevice(duration_s=30.0)
    first = device.read(10.0)
    ordinals = [device.event(1, 10.5), device.event(4, 11.0), device.event(2, 12.0)]
    rest = device.read(31.0)  # anchors carry latency past 30 s
    return first, rest, ordinals, device


def test_events_come_back_in_order_with_their_ordinals(device_bytes):
    first, rest, ordinals, device = device_bytes
    assert ordinals == [0, 1, 2]
    live = LiveStream()
    assert live.feed(first) == [("session", 1)]
    events = [e for e in live.feed(rest) if e[0] == "event"]
    assert [e[:3] for e in events] == [("event", 1, 0), ("event", 4, 1), ("event", 2, 2)]
    assert all(isinstance(e[3], int) for e in events)  # device time of each event
    assert device.finished
    # The demo stream is one valid packet stream: nothing dropped by the decoder.
    decoder = StreamDecoder(supported_versions=(2,))
    decoder.feed(first + rest)
    decoder.finish()
    assert decoder.errors == [] and decoder.skipped == []


def test_chunking_does_not_change_the_buffers(device_bytes):
    first, rest, _, _ = device_bytes
    whole, pieces = LiveStream(window_s=5.0), LiveStream(window_s=5.0)
    whole.feed(first + rest)
    data = first + rest
    for start in range(0, len(data), 777):
        pieces.feed(data[start:start + 777])
    for channel in (0xE1, 0xF1, 0xF2, 0xF3):
        t1, v1 = whole.trace(channel)
        t2, v2 = pieces.trace(channel)
        assert np.array_equal(v1, v2, equal_nan=True) and np.array_equal(t1, t2)
    # 5 s window: 512 x 5 ECG samples, 200 x 5 per PPG slot; times end at 0.
    assert whole.trace(0xE1)[1].size == 2560 and whole.trace(0xF1)[1].size == 1000
    assert whole.trace(0xF1)[0][-1] == pytest.approx(-1 / 200)
    assert whole.led == {"red": 40, "ir": 44, "green_led3": 18, "green_led4": 18}
    assert whole.device_us == pieces.device_us


def test_the_device_clock_starts_again_with_the_mcu():
    from dataclasses import replace

    from software.data_io.packet_wire import encode_packet

    device = FakeDevice(duration_s=5.0)
    packets = [i.packet for i in StreamDecoder(supported_versions=(2,)).feed(device.read(6.0))]
    live = LiveStream()
    assert live.device_us is None
    live.feed(b"".join(map(encode_packet, packets)))
    before = live.device_us
    assert before == max(p.t_anchor_us for p in packets)
    first = min(packets, key=lambda p: p.t_anchor_us)
    live.feed(encode_packet(replace(first, session_id=first.session_id + 1)))
    assert live.device_us == first.t_anchor_us < before


def test_measured_rates_come_from_the_device_clock():
    """The demo stream has the rates of its spec, lost packets change nothing, a new
    sample chain starts the window again."""
    from dataclasses import replace

    from software.data_io.packet_wire import encode_packet

    device = FakeDevice(duration_s=45.0)
    items = StreamDecoder(supported_versions=(2,)).feed(device.read(46.0))
    packets = [i.packet for i in items]
    live = LiveStream(rate_window_s=30.0)
    live.feed(b"".join(encode_packet(p) for p in packets
                       if p.t_anchor_us < device.start_us + 15e6))
    assert live.rates() == {}                          # under two thirds of the window
    live = LiveStream(rate_window_s=30.0)
    live.feed(b"".join(encode_packet(p) for n, p in enumerate(packets) if n % 7))
    rates = live.rates()
    assert set(rates) == {0xE1, 0xF1, 0xF2, 0xF3}
    assert rates[0xE1] == pytest.approx(512.0, rel=1e-3)
    assert rates[0xF1] == pytest.approx(200.0, rel=2e-2)
    # The ECG clock 0.5 % fast on the device clock: seen in the rate.
    start = device.start_us
    fast = [replace(p, t_anchor_us=int(start + (p.t_anchor_us - start) / 1.005))
            if p.channel_id == 0xE1 else p for p in packets]
    live = LiveStream(rate_window_s=30.0)
    live.feed(b"".join(encode_packet(p) for p in fast))
    assert live.rates()[0xE1] == pytest.approx(rates[0xE1] * 1.005, rel=1e-4)
    # Bit 5 (re-anchored index) 10 s before the end: no rate until it covers 20 s.
    late = next(p for p in packets
                if p.channel_id == 0xE1 and p.t_anchor_us > start + 35e6)
    chained = [replace(p, status=p.status | 1 << 5) if p is late else p for p in packets]
    live = LiveStream(rate_window_s=30.0)
    live.feed(b"".join(encode_packet(p) for p in chained))
    assert 0xE1 not in live.rates() and 0xF1 in live.rates()


def test_lost_packets_are_counted(device_bytes):
    first, _, _, _ = device_bytes
    items = StreamDecoder(supported_versions=(2,)).feed(first)
    ppg = [i for i in items if i.packet.channel_id == 0xF1]
    victim = ppg[10]  # one green PPG packet lost on the way
    data = first[:victim.offset] + first[victim.offset + victim.size:]
    live = LiveStream()
    live.feed(data)
    assert live.lost == {0xF1: 1}


def test_ecg_display_decodes_18_bit_words_and_hides_invalid_etags():
    # code -5 (18-bit two's complement) with ETAG 000, code 7 with ETAG 010 (EOF),
    # code 3 with ETAG 111 (FIFO empty: not a sample).
    words = [((-5) & 0x3FFFF) << 6, (7 << 6) | (2 << 3), (3 << 6) | (7 << 3)]
    out = ecg_display(words)
    assert out[0] == -5 and out[1] == 7 and np.isnan(out[2])


def test_display_points_keep_the_peaks_and_never_exceed_the_budget():
    from software.session_app.live import display_points, y_limits

    x = np.arange(5000) / 512.0
    y = np.zeros(5000)
    y[1234], y[4321] = 900.0, -700.0   # an R peak and a deep trough
    y[2000:2100] = np.nan              # a gap (invalid ETAG)
    xs, ys = display_points(x, y, max_points=1200)
    assert xs.size <= 1200 and np.all(np.diff(xs) >= 0)
    assert np.nanmax(ys) == 900.0 and np.nanmin(ys) == -700.0
    assert 1234 / 512.0 in xs and 4321 / 512.0 in xs
    short = np.arange(10.0)
    assert np.array_equal(display_points(short, short)[1], short)
    assert y_limits([0.0, 10.0]) == (-1.0, 11.0)
    assert y_limits([np.nan]) is None and y_limits([5.0, 5.0]) == (4.5, 5.5)


def test_overflow_gaps_and_hidden_status_bits(device_bytes):
    """A gap whose next packet carries MCU buffer overflow (bit 1) is counted apart
    (the device ran while nobody read the port); bits 2 and 4 are not shown."""
    from dataclasses import replace

    from software.data_io.packet_wire import encode_packet

    first, _, _, _ = device_bytes
    items = StreamDecoder(supported_versions=(2,)).feed(first)
    green = [i for i in items if i.packet.channel_id == 0xF1]
    red = [i for i in items if i.packet.channel_id == 0xF2]
    drop = {id(green[5]), id(green[6]), id(red[9])}
    out = b""
    for i in items:
        if id(i) in drop:
            continue
        packet = i.packet
        if i is green[7]:      # after the green gap: overflow, lead-off and latency bits
            packet = replace(packet, status=packet.status | 0b10110)
        out += encode_packet(packet)
    live = LiveStream()
    live.feed(out)
    assert live.lost_overflow == {0xF1: 2} and live.lost == {0xF2: 1}
    assert live.status_seen == {"mcu_buffer_overflow": 1}


def test_readjust_evidence_counts_samples_in_the_device_time_window():
    from software.session_app.live import LiveStream

    live = LiveStream()
    live.fs_hz = {0xF1: 200.0, 0xF2: 200.0, 0xF3: 200.0}
    t0 = 100_000_000
    # 8-sample packets every 40 ms over 75 s before t0; green clipped on 10 % of
    # samples, red and IR never; one chip state (generation 3).
    for ch in (0xF1, 0xF2, 0xF3):
        for k in range(75 * 25):
            anchor = t0 - 75_000_000 + (k + 1) * 40_000
            flags = tuple(ch == 0xF1 and i == 0 for i in range(8))
            live.ppg_log.append((1, anchor, ch, 200.0, (True,) + flags[1:] if ch == 0xF1
                                 and k % 10 < 8 else flags, 3))
    out = live.readjust_evidence(t0, 1)
    assert out["decision"] == "eligible"
    green = out["colors"][live.monitor.colors[0xF1]]
    assert 0.95 <= green["coverage"] <= 1.01 and green["share"] > 0.05
    # A state change inside the window makes the decision indeterminate.
    live.ppg_log.append((1, t0 - 1_000, 0xF2, 200.0, (False,) * 8, 4))
    assert live.readjust_evidence(t0, 1)["decision"] == "indeterminate"


def _ecg_only(mv, fs_hz=512.0):
    live = LiveStream()
    live.fs_hz[0xE1] = fs_hz
    live.buffers[0xE1] = deque(np.asarray(mv, dtype=float) / ECG_MV_PER_CODE)
    return live


def _ecg_mv(r_mv, noise_mv=0.04, seconds=10.0, dc_mv=6.3):
    """R waves of ``r_mv`` every 0.8 s on the DC and noise of bring-up report 12.23."""
    t = np.arange(0, seconds, 1 / 512.0)
    beats = sum(np.exp(-0.5 * ((t - r) / 0.009) ** 2) for r in np.arange(0.4, seconds, 0.8))
    return dc_mv + r_mv * beats + np.random.default_rng(1227).normal(0, noise_mv, t.size)


def test_size_of_the_ecg_in_the_last_10_s(device_bytes):
    first, rest, _, _ = device_bytes
    live = LiveStream()
    assert live.ecg_size_mv(SIGNAL, ECG_RULE) is None          # nothing received yet
    live.feed(first + rest)
    assert live.ecg_size_mv(SIGNAL, ECG_RULE) > 5              # the demo has an R of 11 mV
    limit = ECG_RULE["min_mv"]
    assert _ecg_only(_ecg_mv(0.0)).ecg_size_mv(SIGNAL, ECG_RULE) < limit / 5
    assert _ecg_only(_ecg_mv(0.1)).ecg_size_mv(SIGNAL, ECG_RULE) < limit
    assert _ecg_only(_ecg_mv(0.25)).ecg_size_mv(SIGNAL, ECG_RULE) > limit
    assert _ecg_only(np.full(5120, 6.3)).ecg_size_mv(SIGNAL, ECG_RULE) == 0.0


def test_size_of_the_ecg_needs_a_full_window():
    mv = _ecg_mv(0.5)
    whole = _ecg_only(mv).ecg_size_mv(SIGNAL, ECG_RULE)
    assert 0.3 < whole < 0.5                                    # of the filtered QRS
    # Not full yet, or too few valid samples: nothing is said.
    assert _ecg_only(mv[:4607]).ecg_size_mv(SIGNAL, ECG_RULE) is None
    assert _ecg_only(mv[:4608]).ecg_size_mv(SIGNAL, ECG_RULE) is not None
    holes = mv.copy()
    holes[1000:1040] = np.nan                                   # bridged, as in the analysis
    assert _ecg_only(holes).ecg_size_mv(SIGNAL, ECG_RULE) == pytest.approx(whole, abs=0.03)
    holes[1000:1600] = np.nan
    assert _ecg_only(holes).ecg_size_mv(SIGNAL, ECG_RULE) is None
