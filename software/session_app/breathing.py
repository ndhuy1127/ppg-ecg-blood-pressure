"""Paced breathing sound for M1 (protocol 6.4; decided 2026-11-29).

One WAV for the whole 15 minutes, generated from the versioned config (a high
tone at each inhale start, a low tone at each exhale start: inhale 4 s, exhale
6 s) and played once, asynchronously, so the cue spacing lives in the audio file
and the window stays responsive. The app journals when playback started and
stopped; the audible onset is checked on the laptop before the first session.
"""

import math
import struct
import wave


def make_wav(path, cfg):
    """Write the cue file (16-bit mono) to ``path`` (new file); returns its
    duration in seconds."""
    rate, total = int(cfg["sample_rate_hz"]), float(cfg["duration_s"])
    cycle = float(cfg["inhale_s"]) + float(cfg["exhale_s"])
    tone_n = int(cfg["tone_s"] * rate)
    frames = bytearray(int(total * rate) * 2)

    def tone(start_s, hz):
        first = int(start_s * rate)
        for i in range(tone_n):
            n = first + i
            if n * 2 + 1 >= len(frames):
                break
            fade = min(1.0, i / (0.01 * rate), (tone_n - i) / (0.01 * rate))
            value = int(12000 * fade * math.sin(2 * math.pi * hz * i / rate))
            struct.pack_into("<h", frames, n * 2, value)

    t = 0.0
    while t < total:
        tone(t, cfg["inhale_hz"])
        tone(t + cfg["inhale_s"], cfg["exhale_hz"])
        t += cycle
    with open(path, "xb") as handle, wave.open(handle, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(bytes(frames))
    return total


def phase_at(elapsed_s, cfg):
    """("hít vào" or "thở ra", seconds left in that phase) at ``elapsed_s``, or
    None after the end."""
    if elapsed_s >= cfg["duration_s"]:
        return None
    cycle = cfg["inhale_s"] + cfg["exhale_s"]
    into = elapsed_s % cycle
    if into < cfg["inhale_s"]:
        return "hít vào", cfg["inhale_s"] - into
    return "thở ra", cycle - into


def play(path):
    """Start playing ``path`` asynchronously (Windows); returns None or the error
    text, which the app journals."""
    try:
        import winsound

        winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC
                           | winsound.SND_NODEFAULT)
        return None
    except Exception as exc:  # noqa: BLE001 - shown and journaled as is
        return f"{type(exc).__name__}: {exc}"


def stop():
    try:
        import winsound

        winsound.PlaySound(None, 0)
        return None
    except Exception as exc:  # noqa: BLE001
        return f"{type(exc).__name__}: {exc}"
