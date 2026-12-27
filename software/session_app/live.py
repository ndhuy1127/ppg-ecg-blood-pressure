"""Live view of the packet stream for the session app (spec section 6.1).

Pure code: bytes in (read from the growing ``raw.bin`` the logger writes, or from
the demo device), display buffers and device happenings out. It decodes with the
logger's own ``StreamDecoder``; it never writes anything and is not the record:
``decode.json`` after the session is (spec section 2, point 3). Live numbers lag
and are not the SQI flags of the analysis.
"""

import time
from collections import deque

import numpy as np

from software.data_io.live_monitor import LiveMonitor, led_codes
from software.data_io.packet_receiver import decode_afe_config, decode_device_info
from software.data_io.packet_wire import (
    AFE_CONFIG_CHANNEL,
    COMMAND_ACK_CHANNEL,
    DEVICE_INFO_CHANNEL,
    ECG_CHANNEL,
    EVENT_CHANNEL,
    PPG_CHANNELS,
    STATUS_BITS,
    WIRE_VERSION,
    WIRE_VERSION_V02,
    StreamDecoder,
)
from software.device.features import ECG_VALID_ETAGS, ecg_amplitude_mv
from software.signal_processing.fiducials import Channel, prepare

ACC_CHANNELS = (0xA1, 0xA2, 0xA3)
FIFO_OVERFLOW, MCU_OVERFLOW, REANCHORED = 1 << 0, 1 << 1, 1 << 5
# Descriptive lights (spec 6.1, 10.1 point 17; never block, never a repeat reason):
# ECG lead-off from the signal (|raw| >= 35 mV, decided 2026-11-24; 18-bit signed
# codes over +/- 50 mV at VREF 1 V and gain 20), PPG saturation when more than 5 %
# of a colour's last 10 s sit at the ADC ceiling (protocol 6.1).
ECG_MV_PER_CODE = 50.0 / (1 << 17)
LEAD_OFF_MV = 35.0
SATURATION_SHARE = 0.05
PPG_LOG_S = 75.0
# STATUS bits worth showing the operator: FIFO and MCU buffer overflow, AFE error,
# ALC overflow. Bit 2 (ECG lead-off) is not used since 2026-11-24 (lead-off comes
# from the signal); bit 4 (latency unmeasured) is set on every packet of V1; the
# others are timing details of the logger.
SHOWN_STATUS_BITS = (0, 1, 3, 6)
DATA_CHANNELS = (ECG_CHANNEL, *PPG_CHANNELS, *ACC_CHANNELS)


def ecg_display(words):
    """Signed 18-bit samples of MAX30001 words; invalid ETAGs become NaN so the
    trace shows a gap instead of a value (schema section 8)."""
    words = np.asarray(words, dtype=np.int64) & 0xFFFFFF
    codes = (words >> 6) & 0x3FFFF
    codes = np.where(codes >= 1 << 17, codes - (1 << 18), codes).astype(float)
    etag = (words >> 3) & 7
    codes[~np.isin(etag, ECG_VALID_ETAGS)] = np.nan
    return codes


def display_points(x, y, max_points=1200):
    """At most ``max_points`` points for drawing, keeping each bucket's minimum and
    maximum in time order so R peaks and pulse feet stay visible (drawing only;
    the data are not changed)."""
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    if y.size <= max_points:
        return x, y
    size = -(-y.size // (max_points // 2))          # samples per bucket, rounded up
    buckets = -(-y.size // size)
    padded = np.full(buckets * size, np.nan)
    padded[:y.size] = y
    grid = padded.reshape(buckets, size)
    finite = np.isfinite(grid)
    low = np.argmin(np.where(finite, grid, np.inf), axis=1)
    high = np.argmax(np.where(finite, grid, -np.inf), axis=1)
    base = np.arange(buckets) * size
    index = np.sort(np.stack((base + low, base + high), axis=1), axis=1).ravel()
    index = np.minimum(index, y.size - 1)
    return x[index], y[index]


def y_limits(y, margin=0.1):
    """Limits of a trace with a margin; None when there is nothing finite."""
    y = np.asarray(y, dtype=float)
    y = y[np.isfinite(y)]
    if not y.size:
        return None
    low, high = float(y.min()), float(y.max())
    pad = (high - low) * margin or max(abs(high), 1.0) * margin
    return low - pad, high + pad


class LiveStream:
    """Decode bytes as they come; keep the last ``window_s`` of each channel."""

    def __init__(self, window_s=10.0, clock=time.monotonic, rate_window_s=30.0):
        self.window_s, self.rate_window_s = window_s, rate_window_s
        # Per ECG and PPG channel, the packets of the last ``rate_window_s`` as
        # (samples counted by the device at the packet end, its time in us).
        self.rate_marks = {}
        # The logger's DC windows (contiguous samples with the current LED codes)
        # for the LED procedure; it never prints here (no DC lines).
        self.monitor = LiveMonitor(notify=lambda text: None, clock=clock,
                                   dc_every_s=1e9, dc_window_s=window_s)
        self.decoder = StreamDecoder(supported_versions=(WIRE_VERSION, WIRE_VERSION_V02))
        self.buffers, self.fs_hz = {}, {}
        self.session_id = None
        self.device_us = None         # newest packet time on the clock of this MCU session
        # Gaps of SEQ per channel: ``lost`` while recording; ``lost_overflow`` those
        # whose next packet says the MCU buffer overflowed (bit 1), i.e. the device
        # ran while nobody read the port, as before a recording starts.
        self.last_seq, self.lost, self.lost_overflow = {}, {}, {}
        self.status_seen = {}
        self.led = None
        self.identity = None          # 0xD1 of the current MCU session
        self.max30101_registers = None  # registers of the last running 0xD2 state
        self.bytes = 0
        # PPG packets of the last ``PPG_LOG_S`` on the device clock, for the
        # readjust check of a later session (protocol 6.1): (session, anchor us,
        # channel, samples, samples at the ceiling, generation).
        self.ppg_log = deque()

    def _buffer(self, channel, fs_hz, count):
        if channel not in self.buffers:
            self.fs_hz[channel] = fs_hz
            self.buffers[channel] = deque(maxlen=max(int(fs_hz * self.window_s), count))
        return self.buffers[channel]

    def feed(self, chunk):
        """Returns what happened in these bytes, in stream order:
        ``("session", id)``, ``("event", code, ordinal)``, ``("ack", data)``."""
        self.bytes += len(chunk)
        out = []
        for item in self.decoder.feed(chunk):
            packet = item.packet
            # In wire order, so a PPG packet is logged with the chip state of its
            # own place in the stream.
            self.monitor.observe([packet])
            if packet.session_id != self.session_id:
                self.session_id, self.device_us = packet.session_id, 0
                self.last_seq.clear()
                self.rate_marks.clear()
                self.identity = self.max30101_registers = None
                out.append(("session", packet.session_id))
            self.device_us = max(self.device_us, int(packet.t_anchor_us))
            channel = packet.channel_id
            previous = self.last_seq.get(channel)
            if previous is not None and packet.seq > previous + 1:
                into = self.lost_overflow if packet.status & MCU_OVERFLOW else self.lost
                into[channel] = into.get(channel, 0) + packet.seq - previous - 1
            self.last_seq[channel] = packet.seq
            for bit, name in STATUS_BITS.items():
                if packet.status & (1 << bit) and bit in SHOWN_STATUS_BITS:
                    self.status_seen[name] = self.status_seen.get(name, 0) + 1
            if channel == EVENT_CHANNEL and len(packet.data) == 1:
                out.append(("event", int(packet.data[0]), int(packet.first_sample_index),
                            int(packet.t_anchor_us)))
            elif channel == COMMAND_ACK_CHANNEL:
                out.append(("ack", tuple(packet.data)))
            elif channel == DEVICE_INFO_CHANNEL:
                identity, problem = decode_device_info(packet)
                if problem is None:
                    self.identity = identity
            elif channel == AFE_CONFIG_CHANNEL:
                config, problem = decode_afe_config(packet)
                if problem is None and config.get("registers") and "MAX30101" in str(
                        config.get("afe", "")):
                    try:
                        self.led = led_codes(config["registers"])
                        if config.get("source") == "chip" and config.get("configured"):
                            self.max30101_registers = dict(config["registers"])
                    except (KeyError, ValueError):
                        pass
            elif channel in DATA_CHANNELS and packet.fs_nominal_mhz > 0:
                values = list(packet.data)
                fs = packet.fs_nominal_mhz / 1000.0
                buffer = self._buffer(channel, fs, len(values))
                buffer.extend(ecg_display(values) if channel == ECG_CHANNEL else values)
                if channel not in ACC_CHANNELS:
                    self._mark_rate(packet, len(values))
                if channel in PPG_CHANNELS:
                    self._log_ppg(packet, values)
        return out

    def _mark_rate(self, packet, count):
        """One more packet for ``rates``. A new sample chain (bit 5, or an index that
        goes back) starts the window again; a packet after a FIFO overflow (bit 0) has
        no usable time (packet_logger.md, step 6)."""
        marks = self.rate_marks.setdefault(packet.channel_id, deque())
        if packet.status & REANCHORED or (marks and packet.first_sample_index < marks[-1][0]):
            marks.clear()
        if packet.status & FIFO_OVERFLOW:
            return
        marks.append((packet.first_sample_index + count, int(packet.t_anchor_us)))
        while marks[-1][1] - marks[0][1] > self.rate_window_s * 1e6:
            marks.popleft()

    def rates(self):
        """{channel: samples per second on the device clock} over the last window; a
        channel comes in once its packets cover two thirds of the window. Packets lost
        on the way to the PC do not change it: the device counted their samples."""
        out = {}
        for channel, marks in self.rate_marks.items():
            span_s = (marks[-1][1] - marks[0][1]) / 1e6 if marks else 0.0
            if span_s >= self.rate_window_s * 2 / 3:
                out[channel] = (marks[-1][0] - marks[0][0]) / span_s
        return out

    def _log_ppg(self, packet, values):
        state = self.monitor.state
        running = self.monitor.running and isinstance(state, tuple) and len(state) == 2
        generation = state[0] if running else None
        flags = tuple(v >= self.monitor.ceiling for v in values)
        fs = packet.fs_nominal_mhz / 1000.0
        self.ppg_log.append((packet.session_id, int(packet.t_anchor_us), packet.channel_id,
                             fs, flags, generation))
        while self.ppg_log and self.ppg_log[-1][1] - self.ppg_log[0][1] > PPG_LOG_S * 1e6:
            self.ppg_log.popleft()

    def readjust_evidence(self, t0_us, session_id, window_s=60.0, share=SATURATION_SHARE,
                          min_coverage=0.95):
        """Per colour, the share of samples at the ADC ceiling in the device-time
        window [t0 - 60 s, t0) of the first M0 (protocol 6.1, decided 2026-11-29):
        ``eligible`` when a colour exceeds 5 %; ``indeterminate`` when a colour has
        under 95 % of its nominal samples there, or the chip state changed or is
        unknown in the window. Returned with every number so the app can show and
        journal it."""
        lo, colors, out, why = t0_us - window_s * 1e6, self.monitor.colors, {}, None
        present = sorted({r[2] for r in self.ppg_log if r[0] == session_id})
        if not present:
            return {"decision": "indeterminate", "reason": "no PPG packet in the window",
                    "colors": {}}
        for channel in present:   # the slots this MCU session sends
            n = clipped = 0
            generations = set()
            fs_seen = None
            for session, anchor, ch, fs, flags, generation in self.ppg_log:
                if session != session_id or ch != channel or not fs:
                    continue
                # The anchor is the time of the packet's last sample (FIFO read);
                # each sample is placed back from it at the nominal period.
                step = 1e6 / fs
                last = len(flags) - 1
                inside = [f for i, f in enumerate(flags)
                          if lo <= anchor - (last - i) * step < t0_us]
                if inside:
                    n += len(inside)
                    clipped += sum(inside)
                    generations.add(generation)
                    fs_seen = fs
            fs = fs_seen or self.fs_hz.get(channel) or 200.0
            coverage = n / (fs * window_s)
            out[colors.get(channel, str(channel))] = {
                "samples": n, "ceiling_samples": clipped, "coverage": coverage,
                "share": clipped / n if n else None,
                "generations": sorted(g for g in generations if g is not None)}
            if coverage < min_coverage:
                why = why or f"{colors.get(channel)} covers {coverage:.0%} of the window"
            if None in generations or len(generations) > 1:
                why = why or "the MAX30101 state changed or is unknown in the window"
        if why is not None:
            return {"decision": "indeterminate", "reason": why, "colors": out}
        over = [c for c, w in out.items() if w["share"] is not None and w["share"] > share]
        return {"decision": "eligible" if over else "not_eligible", "over": over,
                "colors": out}

    def trace(self, channel):
        """(time in s, ending at 0, values) of the last window of ``channel``."""
        values = np.asarray(self.buffers.get(channel, ()), dtype=float)
        if not values.size:
            return np.zeros(0), values
        fs = self.fs_hz[channel]
        return (np.arange(values.size) - values.size) / fs, values

    def dc(self):
        """Per colour DC windows of the LED procedure (``LiveMonitor.dc_summary``)."""
        return self.monitor.dc_summary()

    def lights(self):
        """Descriptive lights of the last window: ``lead_off`` (ECG |raw| >= 35 mV)
        and ``saturated`` (colours with > 5 % of samples at the ADC ceiling)."""
        _, ecg = self.trace(ECG_CHANNEL)
        finite = ecg[np.isfinite(ecg)]
        lead_off = bool(finite.size) and float(np.abs(finite).max()) * ECG_MV_PER_CODE \
            >= LEAD_OFF_MV
        saturated = sorted(color for color, w in self.dc().items()
                           if w["samples"] and w["ceiling_samples"] / w["samples"]
                           > SATURATION_SHARE)
        return {"lead_off": lead_off, "saturated": saturated}

    def ecg_size_mv(self, signal, rules, min_share=0.9):
        """Size of the QRS in the last window, in mV: ``ecg_amplitude_mv``, the measure
        behind the analysis flag ecg:low_amplitude, with the ``signal`` and
        ``ecg_amplitude`` values of the ingest config, so that the light and the flag
        cannot drift apart. 0 for a constant ECG. None when nothing can be said: the
        window is not ``min_share`` full, that share of its samples is not valid, or an
        artefact hides the beats. Invalid samples are bridged, as in the analysis."""
        _, codes = self.trace(ECG_CHANNEL)
        fs_hz = self.fs_hz.get(ECG_CHANNEL)
        valid = np.isfinite(codes)
        if not fs_hz or valid.sum() < min_share * self.window_s * fs_hz:
            return None
        index = np.arange(codes.size)
        mv = np.interp(index, index[valid], codes[valid]) * ECG_MV_PER_CODE
        values, _, issues, _ = prepare(Channel(mv, fs_hz, "mV", clock_id=None), signal,
                                       "ecg")
        if issues:
            return 0.0 if issues == ["flat"] else None
        return ecg_amplitude_mv(values, fs_hz, signal, rules)[0]

    def acc_magnitude(self):
        """|acceleration| from the last samples common to the three axes."""
        parts = [np.asarray(self.buffers.get(c, ()), dtype=float) for c in ACC_CHANNELS]
        n = min(p.size for p in parts)
        if n == 0:
            return np.zeros(0), np.zeros(0)
        magnitude = np.sqrt(sum(p[-n:] ** 2 for p in parts))
        return (np.arange(n) - n) / self.fs_hz[ACC_CHANNELS[0]], magnitude
