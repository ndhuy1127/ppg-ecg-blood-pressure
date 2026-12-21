"""CLI tool for the Week 15-16 blinded signal-tuning & dual-annotator workflow
(SAP paper 1 section 5).

Week 14 deliverable: runs end-to-end on synthetic data (beat sampling by seed,
two-annotator blind HTML interface generation, consensus reconciliation,
C0..C5 configuration selection, single holdout verification, and canonical
JSON trial log + selected signal config). Refuses to overwrite existing files.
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

from software.evaluation.paper1_tuning import (  # noqa: E402
    SEED_TUNE,
    AnnotatedBeat,
    RecordingAnnotation,
    TuningRecording,
    build_annotation_manifest,
    build_blind_annotator_html,
    compute_recording_consensus,
    load_annotator_file,
    make_synthetic_tuning_recording,
    run_tuning_selection,
    save_annotator_file,
)


def _simulate_blind_annotations(
    entries,
    truth_by_key: dict[str, tuple[np.ndarray, list[tuple[float, float]]]],
    *,
    annotator_id: str,
    jitter_s: float,
    rng: np.random.Generator,
) -> list[RecordingAnnotation]:
    out: list[RecordingAnnotation] = []
    for entry in entries:
        r_peaks, rise_ints = truth_by_key[entry.recording_key]
        beats: list[AnnotatedBeat] = []
        for r_t, (lo, hi) in zip(r_peaks, rise_ints):
            if r_t < entry.t_start_s or r_t >= entry.window_end_s:
                continue
            r_mark = float(r_t + rng.uniform(-jitter_s, jitter_s))
            lo_mark = float(lo + rng.uniform(-jitter_s, jitter_s))
            hi_mark = float(hi + rng.uniform(-jitter_s, jitter_s))
            if hi_mark <= lo_mark:
                hi_mark = lo_mark + 0.050
            beats.append(
                AnnotatedBeat(
                    r_time_s=r_mark,
                    rise_start_s=lo_mark,
                    rise_end_s=hi_mark,
                )
            )
            if len(beats) >= entry.target_beats:
                break
        out.append(
            RecordingAnnotation(
                annotator_id=annotator_id,
                pid=entry.pid,
                recording_key=entry.recording_key,
                t_start_s=entry.t_start_s,
                beats=tuple(beats),
            )
        )
    return out


def run_synthetic_demo(
    output_dir: Path,
    *,
    seed_tune: int = SEED_TUNE,
    n_tune_subjects: int = 6,
    n_holdout_subjects: int = 6,
    n_boot: int = 500,
) -> dict[str, object]:
    """Run the full Week 15-16 tuning workflow on synthetic waveforms ONLY."""
    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(
            f"Refusing to write into non-empty output directory: {output_dir}"
        )
    output_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.Generator(np.random.PCG64(int(seed_tune)))

    tune_recs: list[TuningRecording] = []
    hold_recs: list[TuningRecording] = []
    truth: dict[str, tuple[np.ndarray, list[tuple[float, float]]]] = {}

    for i in range(n_tune_subjects):
        pid = f"syn_t{i:03d}"
        ecg_pol = 1 if i % 2 == 0 else -1
        for phase in ("initial", "return"):
            rec, r_p, r_i = make_synthetic_tuning_recording(
                pid=pid,
                phase=phase,
                hr_bpm=64.0 + 2.0 * i,
                pat_s=0.190 + 0.005 * (i % 3),
                ecg_polarity=ecg_pol,
                ppg_polarity=1,
            )
            tune_recs.append(rec)
            truth[rec.recording_key] = (r_p, r_i)

    for i in range(n_holdout_subjects):
        pid = f"syn_h{i:03d}"
        ecg_pol = 1 if i % 2 == 0 else -1
        for phase in ("initial", "return"):
            rec, r_p, r_i = make_synthetic_tuning_recording(
                pid=pid,
                phase=phase,
                hr_bpm=66.0 + 2.0 * i,
                pat_s=0.195 + 0.004 * (i % 3),
                ecg_polarity=ecg_pol,
                ppg_polarity=1,
            )
            hold_recs.append(rec)
            truth[rec.recording_key] = (r_p, r_i)

    tune_entries, tune_manifest_sha = build_annotation_manifest(
        tune_recs,
        seed_tune=seed_tune,
        split_name="tuning",
        output_path=output_dir / "manifest_tuning.json",
    )
    hold_entries, hold_manifest_sha = build_annotation_manifest(
        hold_recs,
        seed_tune=seed_tune,
        split_name="holdout",
        output_path=output_dir / "manifest_holdout.json",
    )

    # Export offline blind HTML annotators for Huy and Linh.
    build_blind_annotator_html(
        tune_recs[:2],
        tune_entries[:2],
        annotator_id="huy",
        split_name="tuning",
        seed_tune=seed_tune,
        output_path=output_dir / "annotator_tuning_huy.html",
    )
    build_blind_annotator_html(
        tune_recs[:2],
        tune_entries[:2],
        annotator_id="linh",
        split_name="tuning",
        seed_tune=seed_tune,
        output_path=output_dir / "annotator_tuning_linh.html",
    )

    # Simulate two independent blind annotators (Huy and Linh) on tuning & holdout.
    for split_name, entries in (("tuning", tune_entries), ("holdout", hold_entries)):
        ann_huy = _simulate_blind_annotations(
            entries, truth, annotator_id="huy", jitter_s=0.001, rng=rng
        )
        ann_linh = _simulate_blind_annotations(
            entries, truth, annotator_id="linh", jitter_s=0.001, rng=rng
        )
        save_annotator_file(
            output_dir / f"labels_{split_name}_huy.json",
            annotator_id="huy",
            split_name=split_name,
            seed_tune=seed_tune,
            recordings=ann_huy,
        )
        save_annotator_file(
            output_dir / f"labels_{split_name}_linh.json",
            annotator_id="linh",
            split_name=split_name,
            seed_tune=seed_tune,
            recordings=ann_linh,
        )

    # Load back from disk & reconcile two-annotator consensus.
    _, tune_a, _ = load_annotator_file(output_dir / "labels_tuning_huy.json")
    _, tune_b, _ = load_annotator_file(output_dir / "labels_tuning_linh.json")
    tune_cons = {
        k: compute_recording_consensus(tune_a[k], tune_b[k]) for k in sorted(tune_a)
    }

    _, hold_a, _ = load_annotator_file(output_dir / "labels_holdout_huy.json")
    _, hold_b, _ = load_annotator_file(output_dir / "labels_holdout_linh.json")
    hold_cons = {
        k: compute_recording_consensus(hold_a[k], hold_b[k]) for k in sorted(hold_a)
    }

    selection = run_tuning_selection(
        tune_recs,
        tune_cons,
        hold_recs,
        hold_cons,
        seed_tune=seed_tune,
        n_boot=n_boot,
        tuning_log_output_path=output_dir / "tuning_log.json",
        selected_config_output_path=output_dir / "selected_signal_config.json",
    )
    return {
        "holdout_manifest_sha256": hold_manifest_sha,
        "selected_config_id": selection.selected_config_id,
        "selected_config_sha256": selection.selected_config_sha256,
        "status": selection.status,
        "tuning_log_sha256": selection.tuning_log_sha256,
        "tuning_manifest_sha256": tune_manifest_sha,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Week 15-16 Paper 1 blinded signal-tuning & dual-annotator workflow "
            "(SAP paper 1 section 5; synthetic dry-run)."
        )
    )
    sub = parser.add_subparsers(dest="command", required=True)
    demo = sub.add_parser(
        "synthetic-demo",
        help="Run end-to-end sampling, blind HTML export, consensus, and C0..C5 selection on synthetic data.",
    )
    demo.add_argument(
        "--output-dir",
        required=True,
        help="New or empty output directory (refuses to overwrite existing files).",
    )
    demo.add_argument("--seed-tune", type=int, default=SEED_TUNE)
    demo.add_argument("--n-tune-subjects", type=int, default=6)
    demo.add_argument("--n-holdout-subjects", type=int, default=6)
    demo.add_argument("--n-boot", type=int, default=500)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "synthetic-demo":
        summary = run_synthetic_demo(
            Path(args.output_dir),
            seed_tune=args.seed_tune,
            n_tune_subjects=args.n_tune_subjects,
            n_holdout_subjects=args.n_holdout_subjects,
            n_boot=args.n_boot,
        )
        sys.stdout.write(json.dumps(summary, indent=2, sort_keys=True) + "\n")
        return 0
    raise SystemExit(f"Unknown command: {args.command}")


if __name__ == "__main__":
    raise SystemExit(main())
