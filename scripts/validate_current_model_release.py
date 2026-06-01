"""Validate the public model release against current model-facing outputs.

This is a model/data release check. It does not read manuscript, SI, PPT, or
submission-figure files.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
SUMMARY = ROOT / "output" / "optimistic_proxy" / "optimistic_proxy_lp_summary_annual_2030_2060.csv"
AI_DIR = ROOT / "output" / "ai_enhancement_layer_optimistic_proxy_v2"

HEADLINE_ROW_FILTERS = {
    "year": 2060,
    "scenario": "policy_supported_effort",
    "objective": "climate_constrained_profit_max",
    "climate_constraint": "positive_net_avoided",
}

EXPECTED_2060 = {
    "allocated_mtco2_per_year": 86.204393,
    "durable_allocated_mtco2_per_year": 54.616559,
    "net_avoided_allocated_mtco2e_per_year": 72.156832,
    "profit_busd_per_year": 49.715795,
    "negative_net_avoided_allocated_mtco2_per_year": 0.0,
    "profitable_but_climate_negative_mtco2_per_year": 0.0,
}
TOLERANCE = 5e-3


def require_path(path: Path) -> None:
    if not path.exists():
        raise SystemExit(f"missing required release path: {path.relative_to(ROOT)}")


def validate_scope() -> None:
    forbidden_ext = {".docx", ".doc", ".pptx", ".ppt"}
    forbidden = [
        path
        for path in ROOT.rglob("*")
        if path.is_file()
        and ".git" not in path.parts
        and path.suffix.lower() in forbidden_ext
    ]
    if forbidden:
        listed = "\n".join(str(path.relative_to(ROOT)) for path in forbidden[:20])
        raise SystemExit(f"forbidden manuscript/PPT files found in model repo:\n{listed}")


def validate_headline_values() -> None:
    require_path(SUMMARY)
    df = pd.read_csv(SUMMARY)
    selected = pd.Series(True, index=df.index)
    for column, expected in HEADLINE_ROW_FILTERS.items():
        if column not in df.columns:
            raise SystemExit(
                f"missing headline selector column {column!r} in {SUMMARY.relative_to(ROOT)}"
            )
        selected &= df[column].eq(expected)
    selected = df.loc[selected]
    if selected.empty:
        filters = ", ".join(f"{key}={value}" for key, value in HEADLINE_ROW_FILTERS.items())
        raise SystemExit(f"missing headline row in {SUMMARY.relative_to(ROOT)}: {filters}")
    if len(selected) > 1:
        filters = ", ".join(f"{key}={value}" for key, value in HEADLINE_ROW_FILTERS.items())
        raise SystemExit(
            f"headline row is not unique in {SUMMARY.relative_to(ROOT)}: {filters}; rows={len(selected)}"
        )
    row = selected.iloc[0]
    for column, expected in EXPECTED_2060.items():
        actual = float(row[column])
        if abs(actual - expected) > TOLERANCE:
            raise SystemExit(
                f"{column} mismatch: actual={actual:.6f}, expected={expected:.6f}"
            )


def validate_ai_layer() -> None:
    require_path(AI_DIR)
    for filename in [
        "ai_enhancement_model_inventory.csv",
        "ai_enhancement_model_inventory.json",
        "README_AI_ENHANCEMENT_LAYER.md",
    ]:
        require_path(AI_DIR / filename)
    require_path(ROOT / "scripts" / "support_layer_20260512" / "train_ai_enhancement_layer.py")


def main() -> None:
    for required in [
        ROOT / "src",
        ROOT / "scripts",
        ROOT / "tests",
        ROOT / "data" / "real_inputs",
        ROOT / "output" / "final_multiscenario_regression",
    ]:
        require_path(required)
    validate_scope()
    validate_headline_values()
    validate_ai_layer()
    print("CURRENT_MODEL_RELEASE_OK")
    for column, expected in EXPECTED_2060.items():
        print(f"{column}={expected:.6f}")


if __name__ == "__main__":
    main()
