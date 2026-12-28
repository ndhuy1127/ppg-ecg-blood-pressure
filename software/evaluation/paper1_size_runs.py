"""The two runs of the type I error check of paper 1 and the files around them
(SAP paper 1 sections 2 and 7).

At Gate C, with the locked signal configuration and before any label is opened:

- ``aurora_dry_run``: ``paper1-dry-run-v1``, the totals of the dry run; its number of
  scored people is n_C.
- ``build_aurora_source_pool``: ``paper1-source-pool-v1``, the signal features of the
  development people, used by both runs, so their waveforms are opened only here.
  Usable means usable signals: no cuff of a development person is read. The file
  holds values of single people and stays with the data.
- ``gate_c_report``: ``paper1-gate-c-size-v1``, the check at n_C and ceil(0.6 n_C)
  people, the rates deep in H0, the power table and the share of development people
  with usable signals. Totals only, posted on OSF.

After the count phase:

- ``write_decision_level``: ``paper1-decision-level-v1``, the check at the people,
  folds, rows and shared cuffs of the counts file, read back the way the analysis
  phase will.

The first three come from one commit, which the pool and the dry run name; the decision
run accepts only the pool whose SHA-256 is in the Gate C manifest, made at the commit
locked there.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, fields
import math
import os

import numpy as np

from software.data_io.aurora_bp import (
    AccessStage,
    AuroraBPFormatError,
    AuroraBPReader,
    DryRunSummary,
    primary_candidates,
    select_scored_rows,
)
from software.data_io.paper1_guard import (
    DECISION_LEVEL_SCHEMA,
    DECISION_PROTOCOL,
    EXPECTED_SEEDS,
    EffectiveRules,
    LockManifestError,
    VerifiedDecisionLevel,
    VerifiedGateC,
    check_unmask_counts,
    clean_head_commit,
    count_sizes,
    cuff_pairs_ok,
    is_count,
    is_hex_sha256,
    load_external_json,
    rows_by_day_ok,
    verify_decision_level,
    write_canonical_json,
)
from software.evaluation.paper1_config import check_analysis_config
from software.evaluation.paper1_simulation import (
    CUFFS_PER_LABEL,
    N_FEATURES,
    Simulation,
    SourcePerson,
    Workers,
    not_run,
    null_side_check,
    person_rows,
    power_table,
    share_of,
    signal_retention,
    size_check,
)

DRY_RUN_SCHEMA = "paper1-dry-run-v1"
DRY_RUN_TOTALS = tuple(field.name for field in fields(DryRunSummary))
DRY_RUN_KEYS = {*DRY_RUN_TOTALS, "schema_version", "dataset", "git_commit"}
SOURCE_POOL_SCHEMA = "paper1-source-pool-v1"
GATE_C_SIZE_SCHEMA = "paper1-gate-c-size-v1"
# Stands in for every cuff of the pool: valid, so the selection depends on signals only.
STAND_IN_CUFF = (120.0, 80.0)


@dataclass(frozen=True)
class SourcePool:
    """A checked source pool file."""

    dataset: str
    sha256: str
    signal_config_sha256: str
    git_commit: str
    n_development: int  # people on the development list of the protocol
    usable: tuple[bool, ...]  # one per person with a pair in the file structure
    sources: tuple[SourcePerson, ...]


def feature_names(config: Mapping) -> list[str]:
    """Columns of a source row: the inputs of PPG + delta PAT but the baseline."""
    models = config["models"]
    names = []
    for name in models["inputs"]["ppg_pat"]:
        names += models["ppg_features"] if name == "ppg_features" else [name]
    return [name for name in names if name != "bp_baseline"]


def aurora_dry_run(reader: AuroraBPReader, *, seed: int) -> dict:
    """The totals of the dry run of one protocol, with the commit that made them."""
    commit = clean_head_commit()  # before the waveforms, not after
    summary = reader.run_gate_c_dry_run(seed=seed)
    return {
        "schema_version": DRY_RUN_SCHEMA,
        "dataset": "aurora_bp",
        "git_commit": commit,
        **summary.to_dict(),
    }


def build_aurora_source_pool(reader: AuroraBPReader) -> dict:
    """The source pool of one Aurora-BP protocol.

    ``people`` holds every development person with a baseline and a later row in the
    file structure; ``rows_by_day`` is [0] when their signals give no such pair. The
    rows are picked by ``select_scored_rows``, the selection of the count phase.
    """
    if reader.stage != AccessStage.GATE_B_TO_GATE_C or reader.signal_config is None:
        raise LockManifestError(
            "The source pool is built between Gate B and Gate C with the locked "
            "signal configuration (SAP paper 1 section 7)"
        )
    commit = clean_head_commit()
    names = feature_names(reader.rules.config)

    def features_of(record):
        try:
            return reader.read_window_features(record)
        except (AuroraBPFormatError, FileNotFoundError):  # as in the count phase
            return None

    people = []
    participants = reader.load_catalog().participants.values()
    for person in sorted(participants, key=lambda p: p.pid):
        if not person.is_dev:
            continue
        candidates, returns = primary_candidates(person)
        if not any(r.date_time > b.date_time for b in candidates for r in returns):
            continue
        selected = select_scored_rows(
            person, features_of=features_of, cuff_of=lambda record: STAND_IN_CUFF
        )
        people.append(
            {
                "pid": person.pid,
                "rows_by_day": [len(selected.rows)],
                "features": [
                    [
                        row.days
                        if name == "time_variable"
                        else getattr(row.delta, name)
                        for name in names
                    ]
                    for row in selected.rows
                ],
            }
        )
    return {
        "schema_version": SOURCE_POOL_SCHEMA,
        "dataset": "aurora_bp",
        "protocol": reader.protocol,
        "git_commit": commit,
        "signal_config_sha256": reader.signal_config_sha256,
        "dev_list_sha256": reader.dev_list_sha256,
        "n_development": len(reader.dev_pids),
        "features": names,
        "people": people,
    }


def _check_fields(payload: Mapping, expected: Mapping, label: str) -> None:
    for field, value in expected.items():
        if payload.get(field) != value:
            raise LockManifestError(
                f"{label} {field}: {payload.get(field)!r}, not {value!r}"
            )


def _source(entry: object, dataset: str) -> SourcePerson | None:
    """One entry of ``people`` as a source; None when it has no usable row."""
    fields = {"pid", "rows_by_day", "features"} | (
        {"shared_cuff_pairs"} if dataset == "cas_bp" else set()
    )
    if not isinstance(entry, Mapping) or set(entry) != fields:
        raise ValueError(f"needs exactly the fields {sorted(fields)}")
    pairs = entry.get("shared_cuff_pairs", [])
    if (
        not isinstance(entry["pid"], str)
        or not rows_by_day_ok(entry["rows_by_day"], dataset)
        or not cuff_pairs_ok(pairs, entry["rows_by_day"])
    ):
        raise ValueError("its rows are not those of this dataset")
    rows = person_rows(
        entry["rows_by_day"], pairs, cuffs_per_label=CUFFS_PER_LABEL[dataset]
    )
    try:
        features = np.array(entry["features"], dtype=float).reshape(-1, N_FEATURES)
    except (TypeError, ValueError):
        features = None  # said below, without the value
    if (
        features is None
        or len(features) != len(rows.day)
        or not np.isfinite(features).all()
    ):
        raise ValueError(f"needs {N_FEATURES} finite features for each of its rows")
    return SourcePerson(entry["pid"], rows, features) if len(features) else None


def load_source_pool(
    path: str | os.PathLike[str],
    config: Mapping,
    *,
    dataset: str,
    signal_config_sha256: str,
    git_commit: str,
    expected_sha256: str | None = None,
) -> SourcePool:
    """Read and check the source pool of the confirmatory protocol of ``dataset``.

    ``git_commit`` is the commit that runs, ``expected_sha256`` the value in the Gate C
    manifest. Messages give the place of a person, never the id or a value.
    """
    payload, sha256 = load_external_json(path, "source pool")
    if expected_sha256 is not None and sha256 != expected_sha256:
        raise LockManifestError(
            f"Source pool SHA-256 mismatch: expected {expected_sha256}, got {sha256}"
        )
    expected = {
        "schema_version": SOURCE_POOL_SCHEMA,
        "dataset": dataset,
        "protocol": DECISION_PROTOCOL[dataset],
        "git_commit": git_commit,
        "signal_config_sha256": signal_config_sha256,
        "features": feature_names(config),
    }
    _check_fields(payload, expected, "Source pool")
    if set(payload) != {*expected, "dev_list_sha256", "n_development", "people"}:
        raise LockManifestError(f"Source pool has other fields: {sorted(payload)}")
    people, n_development = payload["people"], payload["n_development"]
    if (
        not is_hex_sha256(payload["dev_list_sha256"])
        or not is_count(n_development, 1)
        or not isinstance(people, list)
        or len(people) > n_development
    ):
        raise LockManifestError(
            "Source pool: dev_list_sha256, n_development or people is not possible"
        )
    sources = []
    for place, entry in enumerate(people):
        try:
            sources.append(_source(entry, dataset))
        except ValueError as exc:
            raise LockManifestError(f"Source pool, entry {place}: {exc}") from None
    pids = [entry["pid"] for entry in people]
    if pids != sorted(set(pids)):
        raise LockManifestError("Source pool: people must be sorted by id, once each")
    return SourcePool(
        dataset=dataset,
        sha256=sha256,
        signal_config_sha256=signal_config_sha256,
        git_commit=git_commit,
        n_development=n_development,
        usable=tuple(source is not None for source in sources),
        sources=tuple(source for source in sources if source is not None),
    )


def gate_c_report(
    rules: EffectiveRules,
    pool: SourcePool,
    dry_run: Mapping,
    *,
    technical_acceptance: str,
    workers: Workers,
    log: Callable[[str], None] = print,
) -> dict:
    """The size check before the labels are opened, at two numbers of people.

    With a failed technical acceptance nothing is simulated: RQ-A is descriptive
    whatever the check says.
    """
    config = rules.config
    check_analysis_config(config)
    protocol = DECISION_PROTOCOL[pool.dataset]
    if set(dry_run) != DRY_RUN_KEYS:  # it goes whole into a report that is posted
        raise LockManifestError(
            f"Dry run fields differ: {sorted(set(dry_run) ^ DRY_RUN_KEYS)}"
        )
    _check_fields(
        dry_run,
        {
            "schema_version": DRY_RUN_SCHEMA,
            "dataset": pool.dataset,
            "protocol": protocol,
            "git_commit": pool.git_commit,
            "signal_config_sha256": pool.signal_config_sha256,
        },
        "Dry run",
    )
    if dry_run["analysis_error_type"] is not None:
        raise LockManifestError(
            "The analysis did not get through the synthetic labels of this dry run "
            f"({dry_run['analysis_error_type']}); mend the code and run it again"
        )
    n_c = DryRunSummary(**{key: dry_run[key] for key in DRY_RUN_TOTALS}).subjects_scored
    fraction = config["type_one_error"]["gate_c_second_size_fraction"]
    at_n_c, fewer = (
        Simulation.of_size(config, pool.dataset, pool.sources, n)
        for n in (n_c, share_of(fraction, n_c, math.ceil))
    )
    passed = technical_acceptance == "passed"
    checks = [
        size_check(people, workers, source_pool_sha256=pool.sha256, log=log)
        if passed
        else not_run("technical_acceptance_failed")
        for people in (at_n_c, fewer)
    ]
    null_side = power = None
    if checks[0].p_values:
        null_side = null_side_check(at_n_c, checks[0], workers)
    if passed and pool.sources and pool.dataset == config["power"]["dataset"]:
        power = power_table(at_n_c, checks[0], workers, log)
    return {
        "schema_version": GATE_C_SIZE_SCHEMA,
        "dataset": pool.dataset,
        "protocol": protocol,
        "git_commit": pool.git_commit,
        "config_sha256": rules.config_sha256,
        "signal_config_sha256": pool.signal_config_sha256,
        "technical_acceptance": technical_acceptance,
        "source_pool_sha256": pool.sha256,
        "seeds": {**EXPECTED_SEEDS, "power": config["seeds"]["power"]},
        "dry_run": dict(dry_run),
        "size_checks": [
            {"n_subjects": len(people.ids), **check.fields}
            for people, check in zip((at_n_c, fewer), checks)
        ],
        "null_side": null_side,
        "power": power,
        "signal_retention": signal_retention(pool.usable, config),
    }


def write_decision_level(
    path: str | os.PathLike[str],
    *,
    gate_c: VerifiedGateC,
    counts_file_path: str | os.PathLike[str],
    source_pool_path: str | os.PathLike[str],
    workers: Workers,
    log: Callable[[str], None] = print,
) -> VerifiedDecisionLevel:
    """Run the check at the real structure and write the decision file. The source pool
    is the one the Gate C manifest names."""
    config, dataset = gate_c.rules.config, gate_c.dataset
    protocol = DECISION_PROTOCOL[dataset]
    check_analysis_config(config)
    pool = load_source_pool(
        source_pool_path,
        config,
        dataset=dataset,
        signal_config_sha256=gate_c.signal_config_sha256,
        git_commit=gate_c.code_commit,
        expected_sha256=gate_c.source_pool_sha256,
    )
    counts, counts_sha256 = load_external_json(counts_file_path, "counts")
    check_unmask_counts(counts, gate_c)
    if os.path.exists(path):  # before minutes of simulation, not after
        raise FileExistsError(f"Refusing to overwrite existing file: {path}")
    if gate_c.signal_config.technical_acceptance == "passed":
        people = Simulation.from_counts(
            config, dataset, pool.sources, counts["protocols"][protocol]
        )
        check = size_check(people, workers, source_pool_sha256=pool.sha256, log=log)
    else:
        check = not_run("technical_acceptance_failed")
    sha256 = write_canonical_json(
        path,
        {
            "schema_version": DECISION_LEVEL_SCHEMA,
            "dataset": dataset,
            "protocol": protocol,
            "counts_file_sha256": counts_sha256,
            "gate_c_manifest_sha256": gate_c.manifest_sha256,
            "git_commit": gate_c.code_commit,
            "seeds": EXPECTED_SEEDS,
            **count_sizes(counts, protocol),
            **check.fields,
        },
    )
    return verify_decision_level(
        path,
        expected_sha256=sha256,
        gate_c=gate_c,
        counts_file_path=counts_file_path,
        n_development=pool.n_development,
    )
