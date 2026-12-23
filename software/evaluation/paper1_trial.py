"""SYNTHETIC people for the trial of the analysis of paper 1 (SAP paper 1 section 2,
step 4): signals, cuffs and descriptions drawn from a seed, no file read.

Each recording is 112 s of ECG, PPG and accelerometer at 500 Hz and goes through the
signal code of the analysis, so what comes out has the form of the reader's
``AnalysisInput``. The first people of each protocol have one planted problem each
(``PROBLEMS``), so every step of the flow chart has something to count, except an
unclear PPG orientation: the sign is fixed for the dataset. Pressure and PAT are tied
by an invented slope: a result on these people says nothing about blood pressure.
"""

from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import repeat
import multiprocessing

import numpy as np

from software.data_io.aurora_bp import (
    GENDERS,
    HYPERTENSION_STATUSES,
    PRIMARY_BASELINE_CANDIDATES,
    PRIMARY_RETURN_MEASUREMENTS,
    SEATED_MEASUREMENTS,
    AnalysisInput,
    MeasurementRecord,
    ParticipantInfo,
    ParticipantRecord,
    VisitRecord,
)
from software.feature_extraction.paper1_aurora import (
    WindowFeatureResult,
    extract_aurora_window_features,
)

FS_HZ = 500.0
SECONDS = 112.0
# (visit, what is wrong with the rows of the main analysis there); person i has the
# i-th problem. At the first visit "first" marks the first candidate only.
PROBLEMS = (
    ("return", "no_waveform"),
    ("return", "no_date_time"),
    ("return", "before_baseline"),
    ("return", "invalid_cuff"),
    ("return", "unreadable_file"),
    ("return", "broken_time"),
    ("return", "short_file"),
    ("return", "posture_change"),
    ("return", "missing_ppg"),
    ("return", "flat_ppg"),
    ("return", "missing_ecg"),
    ("return", "noisy_ppg"),
    ("return", "noisy_ecg"),
    ("return", "reversed_ecg"),
    ("return", "pat_jump"),
    ("return", "no_visit"),
    ("return", "extreme_cuff"),
    ("return", "low_optical_quality"),
    ("return", "no_accelerometer"),
    ("initial", "noisy_ecg"),
    ("initial", "noisy_ppg"),
    ("initial", "low_optical_quality"),
    ("initial", "before_supine"),
    ("first", "invalid_cuff"),
    ("first", "noisy_ecg"),
    ("initial", "no_description"),
)
# Measurements that are not seated: only their times and cuffs are used.
LYING = {
    "oscillometric": ("Supine 1", "Supine 2"),
    "auscultatory": ("Calibration start 1", "Calibration start 2"),
}


@dataclass(frozen=True)
class Pulse:
    """What one recording looks like."""

    hr_bpm: float
    pat_ms: float
    rise_s: float
    fall_s: float
    amplitude: float


def recording(rng: np.random.Generator, pulse: Pulse, problem: str | None = None):
    """(t, ecg, ppg, ax, ay, az) of one recording, with one problem or none."""
    seconds = 90.0 if problem == "short_file" else SECONDS
    t = np.arange(round(seconds * FS_HZ)) / FS_HZ
    interval = 60.0 / pulse.hr_bpm
    r = 0.5 + np.cumsum(rng.normal(interval, 0.02 * interval, int(seconds / 0.3)))
    r = r[r < seconds + 1.0]
    pat_ms = rng.normal(pulse.pat_ms, 3.0, r.size)
    if problem == "pat_jump":
        # Two steps: of one alone, the outlier rule may first remove the smaller side.
        pat_ms += 30.0 * (r > 70.0) + 30.0 * (r > 90.0)
    foot = r + pat_ms / 1000.0

    since_r = t - r[np.searchsorted((r[1:] + r[:-1]) / 2, t)]
    ecg = 1.2 * np.exp(-0.5 * (since_r / 0.008) ** 2)
    ecg -= 0.2 * np.exp(-0.5 * ((since_r - 0.022) / 0.010) ** 2)
    ecg += rng.normal(0.0, 0.01, t.size)
    if problem == "reversed_ecg":
        ecg = -ecg
    elif problem == "noisy_ecg":
        ecg = rng.normal(0.0, 0.3, t.size)

    last = np.searchsorted(foot, t, side="right") - 1
    ppg = rng.normal(0.0, 0.002, t.size)
    for beat in (last, last - 1):
        since_foot = np.where(beat >= 0, t - foot[np.maximum(beat, 0)], np.inf)
        ppg += pulse.amplitude * _wave(since_foot, pulse.rise_s, pulse.fall_s)
    if problem == "noisy_ppg":
        ppg = rng.normal(0.0, 1.0, t.size)
    elif problem == "flat_ppg":
        ppg[:] = 1.0
    if problem in ("missing_ppg", "missing_ecg"):
        (ppg if problem == "missing_ppg" else ecg)[t > 100.0] = np.nan

    gravity = np.zeros((3, t.size))
    gravity[2] = 1.0
    if problem == "posture_change":
        gravity[:, t > 80.0] = [[1.0], [0.0], [0.0]]
    gravity += rng.normal(0.0, 0.005, gravity.shape)
    if problem == "no_accelerometer":
        gravity[:] = np.nan
    if problem == "broken_time":
        t = t + 0.1 * (t > 70.0)
    return t, ecg, ppg, *gravity


def _wave(since_foot: np.ndarray, rise_s: float, fall_s: float) -> np.ndarray:
    """One pulse of height 1: half a cosine up, half a cosine down."""
    phase = np.where(
        since_foot < rise_s, since_foot / rise_s, 1 + (since_foot - rise_s) / fall_s
    )
    inside = (phase >= 0) & (phase <= 2)
    return np.where(inside, 0.5 * (1 - np.cos(np.pi * np.where(inside, phase, 0))), 0.0)


@dataclass(frozen=True)
class _Person:
    record: ParticipantRecord
    features: dict[int, WindowFeatureResult | None]
    info: ParticipantInfo | None


def _person(protocol: str, number: int, seed: int) -> _Person:
    """Person ``number``; depends on the seed and the number only."""
    stream = np.random.SeedSequence(
        seed, spawn_key=(sorted(SEATED_MEASUREMENTS).index(protocol), number)
    )
    rng = np.random.Generator(np.random.PCG64(stream))
    where, problem = PROBLEMS[number] if number < len(PROBLEMS) else (None, None)
    pid = f"synthetic-{protocol[0]}{number:04d}"
    level = rng.normal((125.0, 78.0), (12.0, 8.0))
    usual = Pulse(
        hr_bpm=float(np.clip(rng.normal(68.0, 8.0), 50.0, 95.0)),
        pat_ms=float(np.clip(rng.normal(220.0, 18.0), 170.0, 300.0)),
        rise_s=float(np.clip(rng.normal(0.13, 0.01), 0.10, 0.17)),
        fall_s=float(np.clip(rng.normal(0.42, 0.03), 0.34, 0.50)),
        amplitude=float(np.exp(rng.normal(0.0, 0.3))),
    )
    visits, features = {}, {}
    row_index = 1000 * number
    for phase, start in (("initial", 9.0), ("return", 9.0 + rng.uniform(20.0, 32.0))):
        if where == phase and problem == "no_visit":
            continue
        day_change = rng.normal(0.0, 9.0) if phase == "return" else 0.0
        seated = SEATED_MEASUREMENTS[protocol][phase]
        main = {
            "initial": PRIMARY_BASELINE_CANDIDATES,
            "return": PRIMARY_RETURN_MEASUREMENTS,
        }[phase][protocol]
        lying = LYING[protocol] if phase == "initial" else ()
        records = []
        for position, name in enumerate((*lying, *seated)):
            here = where == phase and name in main
            here |= where == "first" and phase == "initial" and name == main[0]
            wrong = problem if here else None
            minutes = 2.0 * position
            if wrong == "before_supine":
                minutes = -10.0 + position
            elif wrong == "before_baseline":
                minutes = -60.0 * 24 * 3
            change = day_change + rng.normal(0.0, 3.0)
            sbp, dbp = np.round(
                level + change * np.array([1.0, 0.5]) + rng.normal(0.0, 2.5, 2)
            )
            if wrong == "invalid_cuff":
                sbp = dbp
            elif wrong == "extreme_cuff":
                sbp = 265.0
            quality = float(np.clip(rng.normal(0.88, 0.08), 0.0, 1.0))
            row_index += 1
            records.append(
                MeasurementRecord(
                    pid=pid,
                    protocol=protocol,
                    phase=phase,
                    measurement=name,
                    date_time=None
                    if wrong == "no_date_time"
                    else datetime(2018, 1, 1) + timedelta(hours=start, minutes=minutes),
                    date_time_raw="",
                    optical_quality=0.4 if wrong == "low_optical_quality" else quality,
                    waveforms_generated=wrong != "no_waveform",
                    waveform_file_path="synthetic",
                    row_index=row_index,
                    is_dev=False,
                    sbp=float(sbp),
                    dbp=float(dbp),
                )
            )
            pulse = Pulse(
                hr_bpm=usual.hr_bpm + 0.2 * change + rng.normal(0.0, 1.5),
                pat_ms=usual.pat_ms - 1.0 * change + rng.normal(0.0, 3.0),
                rise_s=usual.rise_s * float(np.exp(rng.normal(0.0, 0.03))),
                fall_s=usual.fall_s * float(np.exp(rng.normal(0.0, 0.03))),
                amplitude=usual.amplitude * float(np.exp(rng.normal(0.0, 0.1))),
            )
            if name in seated:
                features[row_index] = (
                    None
                    if wrong == "unreadable_file"
                    else extract_aurora_window_features(
                        *recording(rng, pulse, wrong), fixed_ppg_polarity=1
                    )
                )
        visits[phase] = VisitRecord(pid, phase, tuple(records))
    info = ParticipantInfo(
        age_years=float(round(np.clip(rng.normal(45.0, 12.0), 21.0, 85.0))),
        bmi=float(np.clip(rng.normal(27.0, 4.0), 17.0, 45.0)),
        gender=str(rng.choice(GENDERS)),
        hypertension=str(rng.choice(HYPERTENSION_STATUSES, p=[0.7, 0.2, 0.1])),
        cvd_meds=bool(rng.random() < 0.25),
    )
    return _Person(
        ParticipantRecord(pid, protocol, False, visits),
        features,
        None if problem == "no_description" else info,
    )


def synthetic_input(
    protocol: str, people: int, seed: int, processes: int = 1
) -> AnalysisInput:
    """``people`` made-up people of one protocol, the same for any number of
    processes."""
    tasks = (repeat(protocol, people), range(people), repeat(seed, people))
    if processes > 1:
        with ProcessPoolExecutor(
            processes, mp_context=multiprocessing.get_context("spawn")
        ) as pool:
            made: Sequence[_Person] = list(pool.map(_person, *tasks, chunksize=4))
    else:
        made = list(map(_person, *tasks))
    return AnalysisInput(
        dataset="aurora_bp",
        protocol=protocol,
        synthetic=True,
        n_development=0,
        people=tuple(person.record for person in made),
        features={k: v for person in made for k, v in person.features.items()},
        participants={
            person.record.pid: person.info for person in made if person.info is not None
        },
    )
