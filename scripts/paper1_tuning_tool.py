"""The blinded tuning procedure of paper 1, step by step (SAP paper 1 section 5;
module software/evaluation/paper1_tuning.py).

On Aurora-BP, first for the tuning half of the development group, then for the holdout
half: ``mark`` writes the sample list and a marking page for each of the two people;
``review`` writes the page on which both decide the R they do not agree on;
``reference`` locks the reference R. Then ``select`` chooses the configuration on the
tuning half, checks it once on the holdout half and writes the signal configuration.
The signals of the holdout half open only when the tuning half is complete. Every file
of the run lies in one folder outside Git, with the data; the files the pages save go
there under the name the page gives them. The trace of the single check lies beside the
list of the holdout people, whatever the folder. Nothing is overwritten and no blood
pressure is read.

``synthetic-demo`` goes through the same steps on made-up recordings, with simulated
marks and joint decisions. It reads no dataset.
"""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Mapping, Sequence
import json
from pathlib import Path
import sys

import numpy as np

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from software._provenance import inside_git_tree  # noqa: E402
from software.data_io.aurora_bp import (  # noqa: E402
    PROTOCOLS,
    REGISTERED_DEV_LIST_SHA256,
    AuroraBPReader,
)
from software.data_io.paper1_guard import (  # noqa: E402
    DECISION_PROTOCOL,
    BlindingViolationError,
    resolve_effective_rules,
    sha256_bytes_file,
    verify_gate_b_manifest,
)
from software.evaluation.paper1_config import check_analysis_config  # noqa: E402
from software.evaluation.paper1_marking_page import (  # noqa: E402
    build_marking_page,
    build_review_page,
)
from software.evaluation.paper1_tuning import (  # noqa: E402
    BOOTSTRAP_DRAWS,
    MIN_SUBJECTS,
    SPLITS,
    WINDOW_END_S,
    BeatMark,
    LabelFile,
    MarkingFileError,
    MarkingSample,
    RecordingMarks,
    ReferenceFile,
    ReviewDecision,
    SampleEntry,
    SelectionResult,
    SplitData,
    TuningRecording,
    collect_marking_recordings,
    flagged_for_review,
    load_label_file,
    load_reference_file,
    load_review_file,
    load_sample_file,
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

# The files of one part. The pages save the labels and the review under these names.
SAMPLE = "sample_{split}.json"
MARKING_PAGE = "marking_{split}_{annotator}.html"
LABELS = "paper1_nhan_{split}_{annotator}.json"
REVIEW_PAGE = "review_{split}.html"
REVIEW = "paper1_xem_lai_{split}_chung.json"
REFERENCE = "reference_{split}.json"
HOLDOUT_TRACE = "paper1_holdout_checked.json"


# ---------------------------------------------------------------------------
# The steps, on whatever recordings
# ---------------------------------------------------------------------------


def write_marking_pages(
    folder: Path,
    split: str,
    recordings: Sequence[TuningRecording],
    file_checks: Mapping[str, Mapping[str, object]],
) -> MarkingSample:
    """Step 1: the sample list with its start times, then a page for each person."""
    sample = write_sample_file(
        folder / SAMPLE.format(split=split), recordings, file_checks, split=split
    )
    for annotator in ANNOTATORS:
        build_marking_page(
            recordings,
            sample,
            annotator_id=annotator,
            output_path=folder / MARKING_PAGE.format(split=split, annotator=annotator),
        )
    return sample


def load_marks(folder: Path, split: str) -> tuple[MarkingSample, LabelFile, LabelFile]:
    """The sample list and the label file of each person."""
    sample = load_sample_file(folder / SAMPLE.format(split=split))
    first, second = (
        load_label_file(
            folder / LABELS.format(split=split, annotator=annotator), sample
        )
        for annotator in ANNOTATORS
    )
    return sample, first, second


def write_review_page(
    folder: Path, split: str, recordings: Sequence[TuningRecording]
) -> dict[str, object]:
    """Step 2: the page with every R both people decide on together. It needs no R to
    decide: the empty review is saved from it all the same."""
    marks = load_marks(folder, split)
    build_review_page(
        recordings, *marks, output_path=folder / REVIEW_PAGE.format(split=split)
    )
    return {
        "labels_sha256": {labels.annotator_id: labels.sha256 for labels in marks[1:]},
        "r_to_review": sum(map(len, flagged_for_review(*marks).values())),
    }


def lock_reference(folder: Path, split: str) -> ReferenceFile:
    """Step 3: the reference R and the agreed rises, from the two label files and the
    joint review."""
    marks = load_marks(folder, split)
    review = load_review_file(folder / REVIEW.format(split=split), *marks)
    return write_reference_file(folder / REFERENCE.format(split=split), *marks, review)


def load_reference(
    folder: Path, split: str, *, expected_sha256: str | None = None
) -> tuple[MarkingSample, ReferenceFile]:
    """The sample list and the locked reference of one part, once the reference is
    shown to be what the label files and the review beside it give."""
    marks = load_marks(folder, split)
    review = load_review_file(folder / REVIEW.format(split=split), *marks)
    path = folder / REFERENCE.format(split=split)
    return marks[0], load_reference_file(
        path, *marks, review, expected_sha256=expected_sha256
    )


def load_references(
    folder: Path, sha256: Mapping[str, str]
) -> dict[str, tuple[MarkingSample, ReferenceFile]]:
    """Both parts, each with the SHA-256 that step 3 printed."""
    return {
        split: load_reference(folder, split, expected_sha256=sha256[split])
        for split in SPLITS
    }


def select(
    folder: Path,
    references: Mapping[str, tuple[MarkingSample, ReferenceFile]],
    recordings: Mapping[str, Sequence[TuningRecording]],
    *,
    holdout_trace_path: Path,
    n_boot: int = BOOTSTRAP_DRAWS,
) -> SelectionResult:
    """Step 4, on what ``load_references`` gives."""
    parts = []
    for split in SPLITS:
        sample, reference = references[split]
        parts.append(SplitData(sample, tuple(recordings[split]), reference))
    return run_tuning_selection(
        *parts,
        signal_config_path=folder / "signal_config.json",
        log_path=folder / "tuning_log.json",
        holdout_trace_path=holdout_trace_path,
        n_boot=n_boot,
    )


# ---------------------------------------------------------------------------
# On Aurora-BP
# ---------------------------------------------------------------------------


def registered_list(args: argparse.Namespace, protocol: str, split: str) -> Path:
    """The file of ``--dev-lists`` that is the registered list of one half."""
    sha256 = REGISTERED_DEV_LIST_SHA256[protocol][split]
    for path in args.dev_lists:
        if sha256_bytes_file(path) == sha256:
            return Path(path)
    raise BlindingViolationError(
        f"No file of --dev-lists is the registered {split} list of the {protocol} "
        f"people (SHA-256 {sha256})"
    )


def read_part(
    args: argparse.Namespace, split: str
) -> tuple[tuple[TuningRecording, ...], dict[str, dict[str, object]]]:
    """The recordings of one half of the development group, both protocols, and what
    the checks of their files found.

    The lists are told apart by the registered SHA-256. The reader stays in its first
    stage: that one opens the signals of the people on its list and of nobody else, so
    the other half stays shut (SAP section 2). The holdout half opens only when the
    tuning half is complete, up to its reference (SAP section 5).
    """
    if split == "holdout":
        if not (args.folder / REFERENCE.format(split="tuning")).is_file():
            raise MarkingFileError(
                "The tuning half comes first: its reference is not locked yet"
            )
        load_reference(args.folder, "tuning")
    gate_b = verify_gate_b_manifest(
        args.gate_b_manifest, expected_manifest_sha256=args.gate_b_sha256
    )
    check_analysis_config(resolve_effective_rules(gate_b, "aurora_bp").config)
    readers, people = {}, []
    for protocol in PROTOCOLS:
        readers[protocol] = AuroraBPReader(
            args.dataset_dir,
            protocol,
            dev_list_path=registered_list(args, protocol, split),
            expected_dev_list_sha256=REGISTERED_DEV_LIST_SHA256[protocol][split],
        )
        participants = readers[protocol].load_catalog().participants
        people += [participants[pid] for pid in sorted(readers[protocol].dev_pids)]
    return collect_marking_recordings(
        people, lambda record: readers[record.protocol].read_waveform(record)
    )


def run_mark(args: argparse.Namespace) -> dict[str, object]:
    recordings, file_checks = read_part(args, args.split)
    sample = write_marking_pages(args.folder, args.split, recordings, file_checks)
    return {
        "recordings": Counter(entry.protocol for entry in sample.entries),
        "file_checks": file_checks,
        "sample_sha256": sample.sha256,
    }


def run_review(args: argparse.Namespace) -> dict[str, object]:
    load_marks(args.folder, args.split)  # a label file at fault stops here
    recordings, _ = read_part(args, args.split)
    return write_review_page(args.folder, args.split, recordings)


def run_reference(args: argparse.Namespace) -> dict[str, object]:
    return {"reference_sha256": lock_reference(args.folder, args.split).sha256}


def run_select(args: argparse.Namespace) -> dict[str, object]:
    # Both references are checked before a signal of either half opens.
    references = load_references(args.folder, dict(zip(SPLITS, args.reference_sha256)))
    holdout_list = registered_list(args, DECISION_PROTOCOL["aurora_bp"], "holdout")
    return summary_of(
        select(
            args.folder,
            references,
            {split: read_part(args, split)[0] for split in SPLITS},
            holdout_trace_path=holdout_list.with_name(HOLDOUT_TRACE),
        )
    )


def summary_of(selection: SelectionResult) -> dict[str, object]:
    return {
        "config_id": selection.config_id,
        "technical_acceptance": selection.technical_acceptance,
        "ppg_polarity": selection.fixed_ppg_polarity,
        "signal_config_sha256": selection.signal_config_sha256,
        "tuning_log_sha256": selection.log_sha256,
    }


# ---------------------------------------------------------------------------
# On made-up recordings
# ---------------------------------------------------------------------------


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


def simulate_marking(
    folder: Path, sample: MarkingSample, truth: Mapping[str, tuple]
) -> None:
    """The two label files, from the known beats. The second person is careless in one
    recording, so that the review has something to decide."""
    rng = np.random.Generator(np.random.PCG64(SEED_TUNE))
    hard = next(e for e in sample.entries if e.protocol == "oscillometric")
    for annotator in ANNOTATORS:
        write_label_file(
            folder / LABELS.format(split=sample.split, annotator=annotator),
            sample,
            annotator_id=annotator,
            recordings={
                entry.recording_key: _simulated_marks(
                    entry,
                    truth[entry.recording_key],
                    rng,
                    careless=entry is hard and annotator == ANNOTATORS[1],
                )
                for entry in sample.entries
            },
        )


def simulate_review(folder: Path, split: str) -> None:
    """The review file: every R looked at again is one."""
    marks = load_marks(folder, split)
    write_review_file(
        folder / REVIEW.format(split=split),
        *marks,
        {
            key: [ReviewDecision(r.r_time_s, "r", r.r_time_s) for r in items]
            for key, items in flagged_for_review(*marks).items()
        },
    )


def run_synthetic_demo(
    folder: Path, *, n_subjects: int = MIN_SUBJECTS, n_boot: int = 500
) -> dict[str, object]:
    if folder.exists() and any(folder.iterdir()):
        raise FileExistsError(
            f"Refusing to write into non-empty output directory: {folder}"
        )
    recordings, reference_sha256, flagged_r = {}, {}, {}
    for split in SPLITS:
        recordings[split], truth = _synthetic_people(split[0], n_subjects)
        sample = write_marking_pages(folder, split, recordings[split], {})
        simulate_marking(folder, sample, truth)
        review = write_review_page(folder, split, recordings[split])
        flagged_r[split] = review["r_to_review"]
        simulate_review(folder, split)
        reference_sha256[split] = lock_reference(folder, split).sha256
    selection = select(
        folder,
        load_references(folder, reference_sha256),
        recordings,
        holdout_trace_path=folder / HOLDOUT_TRACE,
        n_boot=n_boot,
    )
    return {
        **summary_of(selection),
        "flagged_r": flagged_r,
        "reference_sha256": reference_sha256,
    }


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------


def folder_outside_git(text: str) -> Path:
    if inside_git_tree(text):
        raise argparse.ArgumentTypeError(
            f"{text} is inside a Git repository; these files stay with the data"
        )
    return Path(text)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)

    def command(name, run, text, *, reads_signals=True, one_part=True):
        sub = commands.add_parser(name, help=text, description=text)
        sub.set_defaults(run=run)
        sub.add_argument("--folder", required=True, type=folder_outside_git)
        if one_part:
            sub.add_argument("--split", required=True, choices=SPLITS)
        if reads_signals:
            for flag in ("--dataset-dir", "--gate-b-manifest", "--gate-b-sha256"):
                sub.add_argument(flag, required=True)
            sub.add_argument(
                "--dev-lists",
                required=True,
                nargs="+",
                help="the lists of the halves, in any order; found by SHA-256",
            )
        return sub

    command("mark", run_mark, "Sample list and one marking page for each person")
    command("review", run_review, "Page for the R the two people do not agree on")
    command(
        "reference",
        run_reference,
        "Lock the reference R and the agreed rises",
        reads_signals=False,
    )
    choose = command(
        "select",
        run_select,
        "Choose on the tuning half, check once on the holdout half",
        one_part=False,
    )
    choose.add_argument(
        "--reference-sha256",
        required=True,
        nargs=2,
        metavar=("TUNING", "HOLDOUT"),
        help="as printed by the command reference",
    )
    demo = commands.add_parser(
        "synthetic-demo", help="Every step of the procedure on synthetic recordings."
    )
    demo.set_defaults(
        run=lambda args: run_synthetic_demo(
            args.output_dir, n_subjects=args.n_subjects, n_boot=args.n_boot
        )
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
    sys.stdout.write(json.dumps(args.run(args), indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
