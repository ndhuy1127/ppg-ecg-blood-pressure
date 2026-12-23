"""The runs of the analysis of paper 1 and the files they write (SAP paper 1 sections 2
and 11).

- ``run_aurora_analysis``: the analysis phase, once the decision level is on OSF. The
  usable rows are counted again and compared with the counts file before any model is
  learnt; a difference stops the run and leaves a record of it.
- ``run_trial``: the same analysis on SYNTHETIC people, to see every table and figure
  before a label is opened. No data file is read.
- ``rehearse_analysis``: the same analysis inside the dry run of Gate C, on its
  synthetic labels; whether it got through is all that leaves it.

A run makes a new directory with ``report.json`` (totals, estimates, bin counts) and
the tables and figures drawn from it, none with an id. The predictions of single rows
go to a file of their own, which stays with the data.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
import csv
from datetime import datetime, timezone
from importlib.metadata import version
import io
import json
import os
from pathlib import Path
import platform
import re

import numpy as np

from software._provenance import strict_json
from software.data_io.aurora_bp import (
    AnalysisInput,
    AuroraBPReader,
    scored_row_counts,
)
from software.data_io.paper1_guard import (
    DECISION_PROTOCOL,
    UNBLIND_LOG_SCHEMA,
    VN_TZ,
    AccessStage,
    LockManifestError,
    OsfCheck,
    Paper1GuardError,
    VerifiedDecisionLevel,
    append_unblind_log,
    load_external_json,
    sha256_bytes_file,
    write_canonical_json,
)
from software.evaluation.paper1_analysis import (
    AURORA_PROTOCOLS,
    OUTCOMES,
    Judgement,
    ProtocolAnalysis,
    analyse,
)
from software.evaluation.paper1_report import FIGURES, distribution, render, tables
from software.evaluation.paper1_trial import synthetic_input

REPORT_SCHEMA = "paper1-analysis-report-v1"
MISMATCH_SCHEMA = "paper1-recount-mismatch-v1"
DEVIATIONS_SCHEMA = "paper1-deviations-v1"
DEVIATION_KEYS = ("date", "section", "what", "reason")
PACKAGES = ("numpy", "scipy", "xgboost", "matplotlib")
# Why the main comparison of a protocol is described only (SAP section 8), in words.
DESCRIBED_ONLY = {
    "technical_acceptance_failed": "the R peaks or feet failed the technical "
    "acceptance of section 5",
    "empty_source_pool": "no development person had usable signals for the type I "
    "error check",
    "no_estimable_subjects": "no person could get a prediction under the fold rules",
    "boundary_not_bracketed": "the type I error check found no boundary of H0",
    "no_alpha_prime_candidate": "the type I error was too high at every level tried",
    "alpha_prime_confirmation_failed": "the lower level failed its confirmation",
}

Log = Callable[[str], None]


class CountsMismatchError(Paper1GuardError):
    """The analysis phase finds other usable rows than the count phase did."""


# ---------------------------------------------------------------------------
# Before any model
# ---------------------------------------------------------------------------


def judgement_of(
    dataset: str, protocol: str, decision: VerifiedDecisionLevel
) -> Judgement:
    """What the decision file lets the main comparison of ``protocol`` claim."""
    if protocol != DECISION_PROTOCOL[dataset]:
        return Judgement(None, "descriptive_protocol")
    if not decision.allows_confirmatory_tests:
        return Judgement(None, decision.reason_code)
    return Judgement(decision.alpha_float)


def recount(data: AnalysisInput) -> list[dict]:
    """The block of one protocol of the counts file, made again from the labels and
    features the models are about to use."""
    entries = scored_row_counts(
        data.people, features_of=data.features_of, cuff_of=data.cuff_of
    )
    return [entry.to_dict() for entry in entries]


def recount_differences(inputs: Iterable[AnalysisInput], counts: Mapping) -> dict:
    """{protocol: totals} where the usable rows by person are not those of the counts
    file; empty when all agree. Totals only: the record of a stop holds no id."""
    differences = {}
    for data in inputs:
        now = {entry["pid"]: entry for entry in recount(data)}
        then = {entry["pid"]: entry for entry in counts["protocols"][data.protocol]}
        if now != then:
            both = now.keys() & then.keys()
            differences[data.protocol] = {
                "people_in_counts_file": len(then),
                "people_now": len(now),
                "people_only_in_counts_file": len(then) - len(both),
                "people_only_now": len(now) - len(both),
                "people_with_other_rows_or_fold": sum(now[p] != then[p] for p in both),
                "rows_in_counts_file": _rows(then.values()),
                "rows_now": _rows(now.values()),
            }
    return differences


def _rows(entries: Iterable[Mapping]) -> int:
    return sum(sum(entry["scored_rows_by_day"]) for entry in entries)


# ---------------------------------------------------------------------------
# Deviations from the SAP
# ---------------------------------------------------------------------------


def load_deviations(path: str | os.PathLike[str]) -> tuple[list[dict], str]:
    """``(rows, SHA-256)`` of the deviations written by hand: a JSON object with the
    schema and ``deviations``, a list of objects with a date, the SAP section, what
    differs and why."""
    payload, sha256 = load_external_json(path, "deviations")
    rows = payload.get("deviations")
    if (
        set(payload) != {"schema_version", "deviations"}
        or payload["schema_version"] != DEVIATIONS_SCHEMA
        or not isinstance(rows, list)
        or not all(isinstance(row, Mapping) and _is_deviation(row) for row in rows)
    ):
        raise ValueError(
            f"{path}: needs schema_version {DEVIATIONS_SCHEMA!r} and a list "
            f"'deviations' of objects with exactly {list(DEVIATION_KEYS)}, each a text "
            "in one line, the date as YYYY-MM-DD"
        )
    return [{key: row[key].strip() for key in DEVIATION_KEYS} for row in rows], sha256


def _is_deviation(row: Mapping) -> bool:
    return (
        set(row) == set(DEVIATION_KEYS)
        and all(
            isinstance(v, str) and v.strip() and "\n" not in v for v in row.values()
        )
        and re.fullmatch(r"\d{4}-\d{2}-\d{2}", row["date"].strip()) is not None
    )


def logged_deviations(log_path: str | os.PathLike[str], dataset: str) -> list[dict]:
    """What the unblinding log says about earlier runs: the labels of a dataset are to
    be opened once for the analysis (SAP section 2). Read before this run writes to
    the log; the cause of an earlier run is for the rows written by hand."""
    path = Path(log_path)
    lines = path.read_text("utf-8").splitlines() if path.is_file() else []
    entries = [entry for entry in map(json.loads, lines) if entry["source"] == dataset]

    def opened(stage: AccessStage) -> list[dict]:
        """One entry per run; the other protocol has its own beside it."""
        return [
            entry
            for entry in entries
            if entry["event"] == "labels_opened"
            and entry["unblind_phase"] == stage.value
            and entry["protocol"] == DECISION_PROTOCOL[dataset]
        ]

    stopped = [entry for entry in entries if entry["event"] == "recount_mismatch"]
    return [
        {
            "date": entry["timestamp_utc"][:10],
            "section": "2",
            "what": what,
            "reason": "seen in the unblinding log; the cause is written by hand",
        }
        for found, what in (
            (opened(AccessStage.UNBLINDED_COUNT)[:-1], "an earlier count phase"),
            (
                opened(AccessStage.UNBLINDED_ANALYSIS),
                "an earlier analysis run opened the labels",
            ),
            (stopped, "an earlier analysis run did not find the rows counted"),
        )
        for entry in found
    ]


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------


def provenance(config: Mapping, git_commit: str, sha256: Mapping[str, str]) -> dict:
    """What a run was made of. ``sha256``: name of each input and its SHA-256."""
    seeds = {name: config["seeds"][name] for name in ("outer", "inner", "boot")}
    return {
        "date": datetime.now(VN_TZ).date().isoformat(),
        "git_commit": git_commit,
        "sha256": dict(sha256),
        "seeds": seeds | {"xgboost": config["xgboost_sensitivity"]["seed"]},
        "python": platform.python_version(),
        **{package: version(package) for package in PACKAGES},
    }


def build_report(
    analyses: Mapping[str, ProtocolAnalysis],
    config: Mapping,
    *,
    dataset: str,
    synthetic: bool,
    deviations: Sequence[Mapping] = (),
    made_of: Mapping | None = None,
) -> dict:
    """The content of ``report.json``."""
    return strict_json(
        {
            "schema_version": REPORT_SCHEMA,
            "dataset": dataset,
            "synthetic": synthetic,
            "delta_mmhg": {o: config["delta_mmhg"][o] for o in OUTCOMES},
            "protocols": {name: made.report for name, made in analyses.items()},
            "distribution": distribution(
                {name: made.differences for name, made in analyses.items()}
            ),
            "deviations": list(deviations),
            "provenance": dict(made_of or {}),
        }
    )


def names_a_person(text: str, pids: Iterable[str]) -> bool:
    lower = text.lower()
    return any(
        pid.lower() in lower
        and re.search(rf"\b{re.escape(pid)}\b", text, re.IGNORECASE) is not None
        for pid in pids
    )


def write_numbers(
    report: Mapping,
    analyses: Mapping[str, ProtocolAnalysis],
    folder: Path,
    rows_path: Path,
) -> dict[str, str]:
    """``report.json`` and the predictions of single rows; {file name: SHA-256}.
    Nothing is written when the report holds an id."""
    text = json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    if names_a_person(text, {pid for made in analyses.values() for pid in made.pids}):
        raise ValueError("the report holds the id of a person; nothing was written")
    report_path = folder / _named(report, "report.json")
    with report_path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    write_rows(rows_path, analyses)
    return _sha256([report_path, rows_path])


def draw(report_path: Path, folder: Path) -> dict[str, str]:
    """The tables and figures of a saved report; {file name: SHA-256}."""
    report, _ = load_external_json(report_path, "report")
    if report.get("schema_version") != REPORT_SCHEMA:
        raise ValueError(f"{report_path}: not a report of schema {REPORT_SCHEMA!r}")
    return _sha256(render(report, folder))


def redraw(
    report_path: str | os.PathLike[str], output_dir: str | os.PathLike[str]
) -> dict[str, str]:
    """The same in a folder of their own; no label is opened."""
    return draw(Path(report_path), _new_folder(output_dir))


def _sha256(paths: Iterable[Path]) -> dict[str, str]:
    return {path.name: sha256_bytes_file(path) for path in paths}


def _new_folder(path: str | os.PathLike[str]) -> Path:
    """Make it now, so a run cannot fail on it at the end; one a refused run left
    empty is used again."""
    folder = Path(path)
    if folder.exists() and any(folder.iterdir()):
        raise FileExistsError(f"Refusing to write into a folder in use: {folder}")
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _named(report: Mapping, name: str) -> str:
    return f"synthetic_{name}" if report["synthetic"] else name


def write_rows(path: Path, analyses: Mapping[str, ProtocolAnalysis]) -> None:
    """One line per compared row of the main analysis: its label and the out-of-fold
    prediction of every model. Values of single people."""
    models = list(next(iter(analyses.values())).main.scores.prediction)
    header = ["protocol", "pid", "visit", "row_index", "baseline_row_index", "days"]
    header += [f"baseline_{outcome}" for outcome in OUTCOMES]
    header += [f"delta_{outcome}" for outcome in OUTCOMES]
    header += [f"{model}_delta_{outcome}" for model in models for outcome in OUTCOMES]
    text = io.StringIO()
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(header)
    for protocol, made in analyses.items():
        scores = made.main.scores
        table = scores.table
        values = np.hstack(
            [table.bp_baseline, table.delta_bp, *(scores.prediction[m] for m in models)]
        )
        for i in range(len(table)):
            writer.writerow(
                [
                    protocol,
                    table.subject[i],
                    table.day[i],
                    table.row_index[i],
                    table.baseline_index[i],
                    *(float(v) for v in (table.time_variable[i], *values[i])),
                ]
            )
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(text.getvalue())


# ---------------------------------------------------------------------------
# Runs
# ---------------------------------------------------------------------------


def run_aurora_analysis(
    dataset_dir: str | os.PathLike[str],
    *,
    dev_list_auscultatory: str | os.PathLike[str],
    dev_list_oscillometric: str | os.PathLike[str],
    gate_c_manifest_path: str | os.PathLike[str],
    expected_gate_c_manifest_sha256: str,
    expected_gate_b_manifest_sha256: str,
    release_record_path: str | os.PathLike[str],
    expected_release_sha256: str,
    counts_file_path: str | os.PathLike[str],
    decision_level_path: str | os.PathLike[str],
    expected_decision_level_sha256: str,
    decision_osf_check: OsfCheck | Mapping[str, str],
    audit_log_path: str | os.PathLike[str],
    output_dir: str | os.PathLike[str],
    rows_output_path: str | os.PathLike[str],
    deviations_path: str | os.PathLike[str] | None = None,
    log: Log = lambda line: None,
) -> dict[str, str]:
    """The analysis phase of Aurora-BP, both protocols; {file name: SHA-256}.

    Everything that can be refused without a label is refused first. Both log entries
    are on disk before the first label is read, and another one gives the SHA-256 of
    the numbers as soon as they are written; the tables and figures come after it and
    can be made again from ``report.json``.
    """
    rows_path = Path(rows_output_path)
    if rows_path.exists():
        raise FileExistsError(f"Refusing to overwrite: {rows_path}")
    folder = _new_folder(output_dir)
    if folder.resolve() in rows_path.resolve().parents:
        raise ValueError(
            "the predictions of single rows stay with the data, not beside the report"
        )
    rows_path.parent.mkdir(parents=True, exist_ok=True)
    counts, counts_sha256 = load_external_json(counts_file_path, "counts")
    sha256, by_hand = {}, []
    if deviations_path is not None:
        by_hand, sha256["deviations"] = load_deviations(deviations_path)
        pids = {e["pid"] for block in counts["protocols"].values() for e in block}
        if names_a_person(json.dumps(by_hand), pids):
            raise ValueError(f"{deviations_path} holds the id of a person")
    dataset = "aurora_bp"
    logged = logged_deviations(audit_log_path, dataset)
    dev_lists = {
        "auscultatory": dev_list_auscultatory,
        "oscillometric": dev_list_oscillometric,
    }
    readers = [
        AuroraBPReader(
            dataset_dir,
            protocol,
            dev_list_path=dev_lists[protocol],
            stage=AccessStage.UNBLINDED_ANALYSIS,
            gate_c_manifest_path=gate_c_manifest_path,
            expected_gate_c_manifest_sha256=expected_gate_c_manifest_sha256,
            expected_gate_b_manifest_sha256=expected_gate_b_manifest_sha256,
            release_record_path=release_record_path,
            expected_release_sha256=expected_release_sha256,
            counts_file_path=counts_file_path,
            decision_level_path=decision_level_path,
            expected_decision_level_sha256=expected_decision_level_sha256,
            decision_osf_check=decision_osf_check,
            audit_log_path=audit_log_path,
        )
        for protocol in AURORA_PROTOCOLS
    ]
    gate_c, decision = readers[0].gate_c, readers[0].decision_level
    config = gate_c.rules.config
    if counts_sha256 != decision.counts_file_sha256:
        raise LockManifestError("the counts file changed while the readers were set up")

    def note(event: str, **fields) -> None:
        append_unblind_log(
            audit_log_path,
            {
                "schema_version": UNBLIND_LOG_SCHEMA,
                "event": event,
                "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                "source": dataset,
                "gate_c_manifest_sha256": gate_c.manifest_sha256,
                "counts_file_sha256": counts_sha256,
                "decision_level_sha256": decision.sha256,
                **fields,
            },
        )

    inputs = [reader.load_analysis_input(log) for reader in readers]
    differences = recount_differences(inputs, counts)
    if differences:
        record_path = folder / "recount_mismatch.json"
        record = {
            "schema_version": MISMATCH_SCHEMA,
            "dataset": dataset,
            "git_commit": gate_c.code_commit,
            "counts_file_sha256": counts_sha256,
            "protocols": differences,
        }
        record_sha256 = write_canonical_json(record_path, record)
        note("recount_mismatch", record_sha256=record_sha256)
        raise CountsMismatchError(
            f"The usable rows of {', '.join(differences)} are not those of the counts "
            f"file; no model was learnt. The totals are in {record_path}"
        )

    judgements = {
        protocol: judgement_of(dataset, protocol, decision)
        for protocol in AURORA_PROTOCOLS
    }
    analyses = analyse(inputs, config, judgements, log)
    made_of = provenance(
        config,
        gate_c.code_commit,
        {
            **{name: sha for r in readers for name, sha in r.input_sha256.items()},
            "sap": gate_c.gate_b.sap_sha256,
            **{
                amendment.path: amendment.sha256
                for amendment in gate_c.rules.amendments
            },
            "analysis_config": gate_c.rules.config_sha256,
            "signal_config": gate_c.signal_config_sha256,
            "environment_lock": gate_c.env_lock_sha256,
            "gate_b_manifest": gate_c.gate_b.manifest_sha256,
            "gate_c_manifest": gate_c.manifest_sha256,
            "release_record": readers[0].release_record.sha256,
            "counts_file": counts_sha256,
            "decision_level": decision.sha256,
            **sha256,
        },
    )
    report = build_report(
        analyses,
        config,
        dataset=dataset,
        synthetic=False,
        deviations=[*_described_only(judgements, made_of), *logged, *by_hand],
        made_of=made_of,
    )
    files = write_numbers(report, analyses, folder, rows_path)
    note("analysis_written", files_sha256=files)
    return files | draw(folder / _named(report, "report.json"), folder)


def _described_only(
    judgements: Mapping[str, Judgement], made_of: Mapping
) -> list[dict]:
    """The deviation row for a confirmatory protocol that may not test (SAP sections 7
    and 8)."""
    return [
        {
            "date": made_of["date"],
            "section": "8",
            "what": f"{protocol}: estimates only, no test and no claim",
            "reason": DESCRIBED_ONLY[judgement.reason],
        }
        for protocol, judgement in judgements.items()
        if judgement.reason in DESCRIBED_ONLY
    ]


def _nominal(dataset: str, protocol: str, config: Mapping) -> Judgement:
    """What the SAP means each protocol for, at the nominal level."""
    if protocol != DECISION_PROTOCOL[dataset]:
        return Judgement(None, "descriptive_protocol")
    return Judgement(float(config["inference"]["alpha_one_sided"]))


def run_trial(
    output_dir: str | os.PathLike[str],
    config: Mapping,
    *,
    people: int,
    seed: int,
    git_commit: str,
    config_sha256: str,
    processes: int = 1,
    log: Log = lambda line: None,
) -> dict[str, str]:
    """The analysis on ``people`` made-up people of each protocol, as if the nominal
    level had been kept; {file name: SHA-256}."""
    folder = _new_folder(output_dir)
    inputs = []
    for protocol in AURORA_PROTOCOLS:
        log(f"{protocol}: {people} made-up people")
        inputs.append(synthetic_input(protocol, people, seed, processes))
    dataset = inputs[0].dataset
    judgements = {p: _nominal(dataset, p, config) for p in AURORA_PROTOCOLS}
    analyses = analyse(inputs, config, judgements, log)
    made_of = provenance(config, git_commit, {"analysis_config": config_sha256})
    made_of["seeds"]["synthetic_people"] = seed
    report = build_report(
        analyses, config, dataset=dataset, synthetic=True, made_of=made_of
    )
    files = write_numbers(report, analyses, folder, folder / _named(report, "rows.csv"))
    return files | draw(folder / _named(report, "report.json"), folder)


def rehearse_analysis(data: AnalysisInput, config: Mapping) -> str | None:
    """Run the analysis of one protocol on synthetic labels, tables and figures
    included, and keep nothing: None when it got through, else the name of the error
    that stopped it."""
    judgements = {data.protocol: _nominal(data.dataset, data.protocol, config)}
    try:
        analyses = analyse([data], config, judgements)
        report = build_report(analyses, config, dataset=data.dataset, synthetic=True)
        report = json.loads(json.dumps(report, allow_nan=False))
        tables(report)
        for figure_of in FIGURES.values():
            figure_of(report).savefig(io.BytesIO())
    except Exception as exc:
        return type(exc).__name__
    return None
