"""Made-up people for the tests of the analysis of paper 1 (SYNTHETIC).

The signal features of a recording are given or drawn, not extracted from a waveform,
so a whole protocol takes a moment. ``person`` is for a case written by hand,
``made_up`` for a protocol in which every kind of loss happens to somebody.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta
from itertools import count

import numpy as np

from software.data_io.aurora_bp import (
    SEATED_MEASUREMENTS,
    AnalysisInput,
    MeasurementRecord,
    ParticipantInfo,
    ParticipantRecord,
    VisitRecord,
)
from software.feature_extraction.paper1_aurora import (
    EcgPolarityResult,
    PatDiagnosticsResult,
    PpgFeatureResult,
    TimebaseCheckResult,
    WindowFeatureResult,
)

LAP, UP, DOWN = "Sitting arm lap", "Sitting arm up", "Sitting arm down"
EXTRA = (350.0, 150.0, 12.0, 60.0)
NOT_READ = object()
_index = count()


def features(
    pat_ms: float | None = 220.0,
    *,
    rise: float | None = 130.0,
    width: float = 250.0,
    amplitude: float = 1.0,
    hr: float = 65.0,
    extra: tuple | None = EXTRA,
    polarity: int = 1,
    status: str = "ok",
) -> WindowFeatureResult:
    """One recording. ``pat_ms`` None: no PAT; ``rise`` None: a PPG feature missing;
    ``extra`` None: only the four PPG features of the main analysis."""
    timebase = TimebaseCheckResult(True, 500.0, 112.0, None)
    if status != "ok":
        return WindowFeatureResult(
            "C0", timebase, None, None, 0, None, None, None, status
        )
    return WindowFeatureResult(
        "C0",
        timebase,
        None,
        EcgPolarityResult(polarity, np.arange(60.0), 60, 3.0, "ok"),
        1,
        None,
        PpgFeatureResult(
            rise,
            width,
            amplitude,
            float(np.log(amplitude)),
            hr,
            *(extra or (None,) * 4),
            counts={},
        ),
        PatDiagnosticsResult(
            pat_ms,
            60,
            58,
            57,
            1,
            1,
            2,
            "pat_jump" if pat_ms is None else "ok",
            3.0,
            0.5,
        ),
        "ok",
    )


def row(
    measurement: str,
    hours: float | None,
    cuff: tuple = (120.0, 80.0),
    signal: WindowFeatureResult | None | str = "good",
    *,
    phase: str = "initial",
    **given,
) -> tuple[dict, WindowFeatureResult | None]:
    """One measurement for ``person``, ``hours`` after midnight of the first day (None:
    no date and time). ``signal`` None is a file that cannot be read, ``NOT_READ`` a
    recording that is not seated, which the reader leaves alone."""
    fields = {
        "phase": phase,
        "measurement": measurement,
        "date_time": None
        if hours is None
        else datetime(2018, 1, 1) + timedelta(hours=hours),
        "optical_quality": 0.9,
        "waveforms_generated": True,
        "sbp": cuff[0],
        "dbp": cuff[1],
        **given,
    }
    return fields, features() if signal == "good" else signal


def person(pid: str, rows: Iterable[tuple]) -> tuple[ParticipantRecord, dict]:
    """``(record, {row_index: features})`` from the results of ``row``."""
    protocol = {"o": "oscillometric", "a": "auscultatory"}[pid[0]]
    records, signals = [], {}
    for fields, signal in rows:
        index = next(_index)
        records.append(
            MeasurementRecord(
                pid=pid,
                protocol=protocol,
                date_time_raw="",
                waveform_file_path="synthetic",
                row_index=index,
                is_dev=False,
                **fields,
            )
        )
        if signal is not NOT_READ:
            signals[index] = signal
    visits = {
        phase: VisitRecord(pid, phase, tuple(r for r in records if r.phase == phase))
        for phase in ("initial", "return")
        if any(r.phase == phase for r in records)
    }
    return ParticipantRecord(pid, protocol, False, visits), signals


def analysis_input(
    people: Iterable[tuple[ParticipantRecord, dict]],
    *,
    n_development: int = 0,
    participants: Mapping[str, ParticipantInfo] | None = None,
) -> AnalysisInput:
    people = sorted(people, key=lambda made: made[0].pid)
    return AnalysisInput(
        dataset="aurora_bp",
        protocol=people[0][0].protocol,
        synthetic=True,
        n_development=n_development,
        people=tuple(record for record, _ in people),
        features={k: v for _, signals in people for k, v in signals.items()},
        participants=participants or {},
    )


# What goes wrong with some people of ``made_up``, by number; the others are complete.
TROUBLES = {
    3: "no PAT later",
    8: "no PAT before",
    13: "invalid cuff later",
    18: "invalid cuff before",
    23: "extreme cuff later",
    28: "low quality later",
    33: "no quality before",
    38: "no extra features later",
    43: "no extra features before",
    48: "other ECG orientation later",
    53: "unreadable later",
    58: "no return visit",
    63: "no PAT later",
    68: "only the last before",
    71: "no PAT later",
    77: "no PAT later",
}


def made_up(protocol: str, people: int = 90, seed: int = 0, **kwargs) -> AnalysisInput:
    """A protocol in which delta BP follows delta PAT and the heart rate, with noise.
    "Before" and "later" troubles hit the first candidate and the first scored row;
    "only the last before" leaves the last candidate of several, and so no row after
    it at the first visit."""
    rng = np.random.default_rng([seed, len(protocol)])
    made, participants = [], {}
    for number in range(people):
        pid = f"{protocol[0]}{number:05d}"
        trouble = TROUBLES.get(number, "")
        level = rng.normal((125.0, 78.0), (12.0, 8.0))
        usual = rng.normal((220.0, 130.0, 250.0, 0.0, 66.0), (18.0, 10.0, 20.0, 0.3, 8))
        rows = []
        for phase, start in (("initial", 9.0), ("return", 9.0 + rng.uniform(20, 32))):
            if phase == "return" and trouble == "no return visit":
                continue
            day = rng.normal(0.0, 9.0) if phase == "return" else 0.0
            names = SEATED_MEASUREMENTS[protocol][phase]
            lying = {
                "oscillometric": ("Supine 1", "Supine 2"),
                "auscultatory": ("Calibration start 1",),
            }[protocol]
            for place, name in enumerate((*lying, *names)):
                if phase == "return" and name in lying:
                    continue
                change = day + rng.normal(0.0, 3.0)
                pat, rise, width, log_amplitude, hr = usual + rng.normal(
                    (-0.8 * change, 0.0, -0.5 * change, 0.0, 0.2 * change),
                    (3.0, 4.0, 6.0, 0.1, 1.5),
                )
                cuff = level + change * np.array([1.0, 0.5]) + rng.normal(0, 2.5, 2)
                hit = name == names[0] and trouble.endswith(
                    "before" if phase == "initial" else "later"
                )
                wrong = trouble.rsplit(" ", 1)[0] if hit else ""
                if trouble == "only the last before" and protocol == "auscultatory":
                    wrong = "no PAT" if phase == "initial" and name != names[-1] else ""
                signal = features(
                    None if wrong == "no PAT" else pat,
                    rise=rise,
                    width=width,
                    amplitude=float(np.exp(log_amplitude)),
                    hr=hr,
                    extra=None
                    if wrong == "no extra features"
                    else tuple(EXTRA * rng.normal(1.0, 0.05, 4)),
                    polarity=-1 if wrong == "other ECG orientation" else 1,
                )
                sbp, dbp = np.round(cuff)
                if wrong == "invalid cuff":
                    sbp = dbp
                elif wrong == "extreme cuff":
                    sbp = 265.0
                if name in lying:
                    signal = NOT_READ
                elif wrong == "unreadable":
                    signal = None
                rows.append(
                    row(
                        name,
                        start + place / 30,
                        (float(sbp), float(dbp)),
                        signal,
                        phase=phase,
                        optical_quality={"low quality": 0.3, "no quality": None}.get(
                            wrong, 0.9
                        ),
                    )
                )
        made.append(person(pid, rows))
        participants[pid] = ParticipantInfo(
            float(20 + number % 50),
            20.0 + number % 10,
            "FM"[number % 2],
            ("norm", "managed", "unmanaged")[number % 3],
            number % 4 == 0,
        )
    return analysis_input(made, participants=participants, **kwargs)
