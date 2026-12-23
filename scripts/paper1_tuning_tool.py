"""Rehearsal of the blinded tuning procedure of paper 1 on synthetic recordings
(SAP paper 1 section 5; module software/evaluation/paper1_tuning.py).

``synthetic-demo`` goes through every step and writes every file a real run would:
sample list, marking page and label file of two people, review page and review file,
reference file, signal configuration, log. The marks and the joint decisions are
simulated from the known beats. It reads no dataset and never overwrites a file.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import numpy as np

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from software.evaluation.paper1_marking_page import (  # noqa: E402
    build_marking_page,
    build_review_page,
)
from software.evaluation.paper1_tuning import (  # noqa: E402
    MIN_SUBJECTS,
    WINDOW_END_S,
    BeatMark,
    RecordingMarks,
    ReviewDecision,
    SampleEntry,
    SplitData,
    TuningRecording,
    flagged_for_review,
    make_synthetic_tuning_recording,
    run_tuning_selection,
    write_label_file,
    write_reference_file,
    write_review_file,
    write_sample_file,
)
from software.feature_extraction.paper1_aurora import (  # noqa: E402
    ANNOTATION_BEATS,
    SEED_TUNE,
)

ANNOTATORS = ("annotator_a", "annotator_b")
JITTER_S = 0.001


def _synthetic_people(
    prefix: str, n_people: int
) -> tuple[list[TuningRecording], dict[str, tuple]]:
    """``n_people`` with the oscillometric pair, and one auscultatory person who
    decides nothing but goes through the same files."""
    recordings, truth = [], {}
    plan = [
        (f"o_{prefix}{i:02d}", "oscillometric", "Sitting arm lap", "Sitting arm lap", i)
        for i in range(n_people)
    ]
    plan.append(
        (
            f"a_{prefix}00",
            "auscultatory",
            "Seated calibration 1",
            "Temporal seated challenge 1",
            n_people,
        )
    )
    for pid, protocol, baseline, scored, i in plan:
        for phase, measurement in (("initial", baseline), ("return", scored)):
            recording, r_times, rises = make_synthetic_tuning_recording(
                pid=pid,
                phase=phase,
                protocol=protocol,
                measurement=measurement,
                hr_bpm=62.0 + 2.0 * i,
                pat_s=0.190 + 0.005 * (i % 3),
                ecg_polarity=1 if i % 2 == 0 else -1,
            )
            recordings.append(recording)
            truth[recording.recording_key] = (r_times, rises)
    return recordings, truth


def _simulated_marks(
    entry: SampleEntry, truth: tuple, rng: np.random.Generator, *, careless: bool
) -> RecordingMarks:
    """The first ten beats from t0, each time off by up to ``JITTER_S``. The careless
    person misses the third R and leaves the fourth rise undetermined."""
    beats = []
    for r_time, (start, end) in zip(*truth):
        if r_time - JITTER_S < entry.t_start_s or end + JITTER_S > WINDOW_END_S:
            continue
        r_mark, start_mark, end_mark = np.array([r_time, start, end]) + rng.uniform(
            -JITTER_S, JITTER_S, size=3
        )
        beats.append(BeatMark(float(r_mark), (float(start_mark), float(end_mark))))
        if len(beats) == ANNOTATION_BEATS:
            break
    if careless and len(beats) > 3:
        beats[3] = BeatMark(beats[3].r_time_s)
        del beats[2]
    return RecordingMarks(tuple(beats))


def run_synthetic_demo(
    output_dir: Path, *, n_subjects: int = MIN_SUBJECTS, n_boot: int = 500
) -> dict[str, object]:
    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(
            f"Refusing to write into non-empty output directory: {output_dir}"
        )
    rng = np.random.Generator(np.random.PCG64(SEED_TUNE))
    parts: dict[str, SplitData] = {}
    flagged_r = {}
    for split in ("tuning", "holdout"):
        recordings, truth = _synthetic_people(split[0], n_subjects)
        sample = write_sample_file(
            output_dir / f"sample_{split}.json", recordings, {}, split=split
        )
        # One recording where the second person marks less well, so that the review
        # has something to decide.
        hard = next(e for e in sample.entries if e.protocol == "oscillometric")
        labels = []
        for annotator_id in ANNOTATORS:
            build_marking_page(
                recordings,
                sample,
                annotator_id=annotator_id,
                output_path=output_dir / f"marking_{split}_{annotator_id}.html",
            )
            labels.append(
                write_label_file(
                    output_dir / f"labels_{split}_{annotator_id}.json",
                    sample,
                    annotator_id=annotator_id,
                    recordings={
                        entry.recording_key: _simulated_marks(
                            entry,
                            truth[entry.recording_key],
                            rng,
                            careless=entry is hard and annotator_id == ANNOTATORS[1],
                        )
                        for entry in sample.entries
                    },
                )
            )
        build_review_page(
            recordings, sample, *labels, output_path=output_dir / f"review_{split}.html"
        )
        flagged = flagged_for_review(sample, *labels)
        flagged_r[split] = sum(map(len, flagged.values()))
        review = write_review_file(
            output_dir / f"review_{split}.json",
            sample,
            *labels,
            {
                key: [ReviewDecision(r.r_time_s, "r", r.r_time_s) for r in items]
                for key, items in flagged.items()
            },
        )
        reference = write_reference_file(
            output_dir / f"reference_{split}.json", sample, *labels, review
        )
        parts[split] = SplitData(sample, tuple(recordings), reference)

    selection = run_tuning_selection(
        parts["tuning"],
        parts["holdout"],
        signal_config_path=output_dir / "signal_config.json",
        log_path=output_dir / "tuning_log.json",
        n_boot=n_boot,
    )
    return {
        "config_id": selection.config_id,
        "technical_acceptance": selection.technical_acceptance,
        "ppg_polarity": selection.fixed_ppg_polarity,
        "flagged_r": flagged_r,
        "reference_sha256": {
            split: part.reference.sha256 for split, part in parts.items()
        },
        "signal_config_sha256": selection.signal_config_sha256,
        "tuning_log_sha256": selection.log_sha256,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    demo = sub.add_parser(
        "synthetic-demo", help="Every step of the procedure on synthetic recordings."
    )
    demo.add_argument(
        "--output-dir", required=True, type=Path, help="New or empty directory."
    )
    demo.add_argument(
        "--n-subjects",
        type=int,
        default=MIN_SUBJECTS,
        help="Oscillometric people in each part; fewer than the default cannot pass "
        "criteria 2 and 3.",
    )
    demo.add_argument("--n-boot", type=int, default=500)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    summary = run_synthetic_demo(
        args.output_dir, n_subjects=args.n_subjects, n_boot=args.n_boot
    )
    sys.stdout.write(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
