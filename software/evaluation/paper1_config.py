"""The locked analysis config of paper 1 against the values the code runs with
(SAP paper 1 sections 2, 5 to 9 and 12).

``configs/analysis/paper1_analysis_v1.json`` is locked by SHA-256 at Gate B; the
signal, model, inference and unblinding code each hold their own constants. A lock
on the file says nothing about the code, so ``check_analysis_config`` compares the
two value by value and refuses the config in force when one differs. The Aurora-BP
reader calls it from Gate B on.

Values that the code reads from the config in force (``EffectiveRules.config``: the
simulation of section 7, delta), and those that no code uses yet (the endpoints of
section 4.3), have no constant here on purpose, so they exist once.
"""

from collections.abc import Mapping
import dataclasses
import math
import re

from software.data_io import aurora_bp, paper1_guard
from software.data_io.paper1_guard import LockManifestError
from software.evaluation import (
    mean_intervals,
    paper1_boundary,
    paper1_marking_page,
    paper1_models,
    paper1_tuning,
)
from software.feature_extraction import paper1_aurora

ANALYSIS_CONFIG_PATH = "configs/analysis/paper1_analysis_v1.json"
BLOCKS = frozenset(
    {
        "version",
        "note",
        "seeds",
        "unblinding",
        "labels",
        "development_group",
        "aurora_bp",
        "cas_bp",
        "signal",
        "annotation",
        "technical_acceptance",
        "models",
        "ridge",
        "cross_validation",
        "xgboost_sensitivity",
        "inference",
        "delta_mmhg",
        "type_one_error",
        "power",
        "secondary_endpoints",
    }
)


def _changes(base: Mapping, other: Mapping) -> dict:
    """The entries of the nested dict ``other`` that differ from ``base``."""
    return {
        block: {
            key: value for key, value in values.items() if value != base[block][key]
        }
        for block, values in other.items()
        if values != base[block]
    }


def code_values() -> dict:
    """Every registered value the code holds as a constant, laid out as the config."""
    c0, *others = (
        (config.config_id, paper1_aurora.signal_config_parameters(config))
        for config in paper1_aurora.PAPER1_CONFIGS
    )
    size_seeds = paper1_guard.EXPECTED_SEEDS
    return {
        "seeds": {
            "outer": aurora_bp.SEED_OUTER,
            "tune": paper1_aurora.SEED_TUNE,
            "size_boundary": size_seeds["boundary"],
            "size_check": size_seeds["check"],
            "size_confirm": size_seeds["confirm"],
        },
        "unblinding": {
            "cas_bp_cutoff_date": paper1_guard.CAS_BP_CUTOFF_DATE.isoformat(),
            "cas_bp_gate_c_deadline": paper1_guard.CAS_BP_GATE_C_DEADLINE.isoformat(),
        },
        "labels": {
            "sensitivity_range_mmhg": {
                "sbp": list(aurora_bp.EXTREME_SBP_RANGE),
                "dbp": list(aurora_bp.EXTREME_DBP_RANGE),
            },
        },
        "aurora_bp": {
            "confirmatory_protocol": paper1_guard.DECISION_PROTOCOL["aurora_bp"],
            "baseline_candidates": {
                protocol: list(names)
                for protocol, names in aurora_bp.PRIMARY_BASELINE_CANDIDATES.items()
            },
            "scored_measurements": {
                protocol: sorted(names)
                for protocol, names in aurora_bp.PRIMARY_RETURN_MEASUREMENTS.items()
            },
        },
        "signal": {
            "dataset": "aurora_bp",
            "order": [c0[0], *(config_id for config_id, _ in others)],
            c0[0]: c0[1],
            "changes_from_C0": {
                config_id: _changes(c0[1], parameters)
                for config_id, parameters in others
            },
        },
        "annotation": {
            "start_range_s": list(paper1_aurora.ANNOTATION_START_RANGE_S),
            "beats_per_recording": paper1_aurora.ANNOTATION_BEATS,
            "r_match_max_error_s": paper1_aurora.R_MATCH_MAX_ERROR_S,
            "r_match_min_fraction": paper1_aurora.R_MATCH_MIN_FRACTION,
            "review_r_gap_s": paper1_tuning.REVIEW_R_GAP_S,
            "rise_overlap_min_fraction": paper1_tuning.OVERLAP_FRACTION_MIN,
            "display_max_ms_per_pixel": paper1_marking_page.MAX_MS_PER_PIXEL,
        },
        "technical_acceptance": {
            "protocol": paper1_guard.DECISION_PROTOCOL["aurora_bp"],
            "polarity_rate_min": paper1_tuning.POLARITY_RATE_MIN,
            "r_median_abs_error_max_ms": paper1_tuning.R_MEDIAN_ABS_ERR_MAX_MS,
            "rise_correct_rate_min": paper1_tuning.RISE_CORRECT_RATE_MIN,
            "coverage_rate_min": paper1_tuning.COVERAGE_RATE_MIN,
            "min_subjects": paper1_tuning.MIN_SUBJECTS,
            "min_agreed_beats_per_subject": paper1_tuning.MIN_AGREED_BEATS_PER_SUBJECT,
            "bootstrap_draws": paper1_tuning.BOOTSTRAP_DRAWS,
        },
        "ridge": {
            "alpha_log10": [
                round(math.log10(alpha), 12) for alpha in paper1_models.ALPHA_GRID
            ],
            "alpha_tie_tolerance": paper1_models.ALPHA_TIE_TOLERANCE,
        },
        "cross_validation": {
            "outer_folds": paper1_models.FOLDS,
            "inner_folds": paper1_models.FOLDS,
            "inner_folds_needed": paper1_models.FOLDS,
            "n_train_min": paper1_models.N_TRAIN,
        },
        "inference": {
            "alpha_one_sided": paper1_guard.NOMINAL_ALPHA_STR,
            "holm_levels": [
                paper1_guard.NOMINAL_HALF_ALPHA_STR,
                paper1_guard.NOMINAL_ALPHA_STR,
            ],
        },
        "type_one_error": {
            "rho": list(paper1_guard.EXPECTED_RHOS),
            "runs_per_check": paper1_guard.SIZE_N_RUNS,
            "grid_extensions": paper1_boundary.GRID_EXTENSIONS,
            "ceiling_upper_bound": paper1_guard.SIZE_CEILING,
            "ceiling_point_estimate": paper1_guard.POINT_CEILING,
            "alpha_prime_grid": [alpha for alpha, _ in paper1_guard.ALPHA_PRIME_GRID],
        },
    }


def _compare(code: object, config: object, path: str, problems: list[str]) -> None:
    if isinstance(code, Mapping):
        if not isinstance(config, Mapping):
            problems.append(f"{path}: must be an object")
            return
        for key, value in code.items():
            if key not in config:
                problems.append(f"{path}.{key}: missing (code: {value!r})")
            else:
                _compare(value, config[key], f"{path}.{key}", problems)
        # Inside a parameter table every entry must be known, not only at least the
        # ones the code has: an extra one would look locked and change nothing.
        if path.startswith("signal."):
            problems.extend(
                f"{path}.{key}: not a parameter of the code"
                for key in config
                if key not in code
            )
    elif isinstance(code, bool) != isinstance(config, bool) or code != config:
        problems.append(f"{path}: config {config!r}, code {code!r}")


def _model_input_problems(config: Mapping) -> list[str]:
    """Feature names the code does not produce, and interval methods it lacks."""
    known = {
        field.name for field in dataclasses.fields(paper1_aurora.DeltaFeatureResult)
    }
    known |= {"bp_baseline", "time_variable", "ppg_features"}
    models = config["models"]
    names = {
        "models.ppg_features": models["ppg_features"],
        "secondary_endpoints.e14_extra_ppg_features": config["secondary_endpoints"][
            "e14_extra_ppg_features"
        ],
        **{
            f"models.inputs.{name}": inputs for name, inputs in models["inputs"].items()
        },
    }
    problems = [
        f"{path}: {name!r} is not a feature of the code"
        for path, listed in names.items()
        for name in listed
        if name not in known
    ]
    inference = config["inference"]
    for method in (inference["ci_method"], *inference["ci_sensitivity"]):
        if method not in mean_intervals.CI_METHODS:
            problems.append(f"inference: {method!r} is not an interval of the code")
    return problems


def check_analysis_config(config: Mapping[str, object]) -> None:
    """Raise ``LockManifestError`` naming every value of ``config`` that differs from
    the one the code runs with; return nothing when all agree."""
    if not isinstance(config, Mapping) or set(config) != BLOCKS:
        found = set(config) if isinstance(config, Mapping) else set()
        raise LockManifestError(
            f"Analysis config blocks differ: missing {sorted(BLOCKS - found)}, "
            f"unknown {sorted(found - BLOCKS)}"
        )
    problems: list[str] = []
    if not re.fullmatch(r"paper1-analysis-v[1-9]\d*", str(config["version"])):
        problems.append(f"version: {config['version']!r}")
    for block, values in code_values().items():
        _compare(values, config[block], block, problems)
    try:
        problems.extend(_model_input_problems(config))
    except (KeyError, TypeError, AttributeError) as exc:
        problems.append(f"models, inference or secondary_endpoints incomplete: {exc!r}")
    if problems:
        raise LockManifestError(
            "Analysis config differs from the code (SAP paper 1 sections 2 and 12): "
            + "; ".join(problems)
        )
