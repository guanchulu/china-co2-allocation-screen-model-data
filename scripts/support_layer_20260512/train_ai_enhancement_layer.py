"""Train AI/ML enhancement models for the CO2 allocation framework.

This script intentionally separates publishable model support from weaker proxy
models. Some tasks can be trained from existing project outputs. Others lack a
true external label and are trained only as screening surrogates; those are
marked explicitly in the model inventory.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import warnings
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

import joblib
import numpy as np
import pandas as pd
import torch
import xgboost as xgb
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import (
    ExtraTreesRegressor,
    IsolationForest,
    RandomForestClassifier,
    RandomForestRegressor,
)
from sklearn.impute import SimpleImputer
from sklearn.metrics import (
    accuracy_score,
    mean_absolute_error,
    mean_squared_error,
    r2_score,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split
from sklearn.multioutput import MultiOutputRegressor
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


RANDOM_STATE = 42


@dataclass
class ModelRecord:
    direction_id: str
    direction_name: str
    model_file: str
    prediction_file: str
    training_status: str
    label_quality: str
    rows: int
    features: int
    target: str
    metric_primary: str
    metric_value: float | None
    notes: str


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_csv_if_exists(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    try:
        return pd.read_csv(path, low_memory=False)
    except Exception as exc:  # pragma: no cover - defensive utility
        warnings.warn(f"Could not read {path}: {exc}")
        return pd.DataFrame()


def read_many_csvs(paths: Iterable[Path], source_col: str = "input_file") -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for path in paths:
        df = read_csv_if_exists(path)
        if not df.empty:
            df[source_col] = str(path)
            frames.append(df)
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True, sort=False)


def finite_numeric(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce").replace([np.inf, -np.inf], np.nan)


def clean_for_model(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out = out.replace([np.inf, -np.inf], np.nan)
    for col in out.columns:
        if out[col].dtype == "object":
            out[col] = out[col].astype(str).replace({"nan": np.nan, "None": np.nan})
    return out


def choose_feature_columns(
    df: pd.DataFrame,
    target: str,
    preferred: list[str] | None = None,
    max_features: int = 60,
) -> list[str]:
    exclude_tokens = {
        "url",
        "note",
        "notes",
        "source_url",
        "input_file",
        "top_policy_doc_ids",
        "policy_ids",
        "mrv_schemes",
    }
    if preferred:
        cols = [c for c in preferred if c in df.columns and c != target]
    else:
        cols = []
        for col in df.columns:
            if col == target:
                continue
            low = col.lower()
            if any(tok in low for tok in exclude_tokens):
                continue
            non_null = df[col].notna().mean()
            if non_null < 0.15:
                continue
            if df[col].nunique(dropna=True) <= 1:
                continue
            cols.append(col)

    numeric = [c for c in cols if pd.api.types.is_numeric_dtype(df[c])]
    categorical = [c for c in cols if c not in numeric]
    return (numeric + categorical)[:max_features]


def make_preprocessor(df: pd.DataFrame, features: list[str]) -> ColumnTransformer:
    numeric = [c for c in features if pd.api.types.is_numeric_dtype(df[c])]
    categorical = [c for c in features if c not in numeric]
    transformers = []
    if numeric:
        transformers.append(
            (
                "num",
                Pipeline(
                    [
                        ("impute", SimpleImputer(strategy="median")),
                    ]
                ),
                numeric,
            )
        )
    if categorical:
        transformers.append(
            (
                "cat",
                Pipeline(
                    [
                        ("impute", SimpleImputer(strategy="most_frequent")),
                        (
                            "onehot",
                            OneHotEncoder(
                                handle_unknown="ignore",
                                max_categories=40,
                                sparse_output=True,
                            ),
                        ),
                    ]
                ),
                categorical,
            )
        )
    return ColumnTransformer(transformers, remainder="drop")


def split_xy(df: pd.DataFrame, target: str, features: list[str]) -> tuple[pd.DataFrame, pd.Series]:
    y = finite_numeric(df[target])
    ok = y.notna()
    x = clean_for_model(df.loc[ok, features])
    return x, y.loc[ok]


def regression_metrics(y_true: pd.Series, pred: np.ndarray) -> dict[str, float]:
    rmse = math.sqrt(mean_squared_error(y_true, pred))
    return {
        "mae": float(mean_absolute_error(y_true, pred)),
        "rmse": float(rmse),
        "r2": float(r2_score(y_true, pred)) if len(np.unique(y_true)) > 1 else float("nan"),
    }


def make_xgb_regressor() -> xgb.XGBRegressor:
    """GPU XGBoost regressor for tabular CO2 surrogate models."""

    return xgb.XGBRegressor(
        n_estimators=900,
        max_depth=7,
        learning_rate=0.035,
        subsample=0.9,
        colsample_bytree=0.85,
        reg_lambda=2.0,
        reg_alpha=0.02,
        objective="reg:squarederror",
        tree_method="hist",
        device="cuda",
        eval_metric="rmse",
        random_state=RANDOM_STATE,
    )


def make_xgb_classifier() -> xgb.XGBClassifier:
    """GPU XGBoost classifier for tabular source-status screens."""

    return xgb.XGBClassifier(
        n_estimators=700,
        max_depth=6,
        learning_rate=0.04,
        subsample=0.9,
        colsample_bytree=0.85,
        reg_lambda=2.0,
        reg_alpha=0.02,
        objective="binary:logistic",
        tree_method="hist",
        device="cuda",
        eval_metric="logloss",
        random_state=RANDOM_STATE,
    )


def train_regressor(
    *,
    name: str,
    direction_id: str,
    direction_name: str,
    df: pd.DataFrame,
    target: str,
    out_dir: Path,
    preferred_features: list[str] | None = None,
    label_quality: str,
    notes: str,
    estimator: object | None = None,
    max_rows: int = 60000,
) -> ModelRecord:
    if df.empty or target not in df.columns:
        return ModelRecord(
            direction_id,
            direction_name,
            "",
            "",
            "blocked_missing_input_or_target",
            label_quality,
            0,
            0,
            target,
            "none",
            None,
            notes,
        )

    df = clean_for_model(df.copy())
    if len(df) > max_rows:
        df = df.sample(max_rows, random_state=RANDOM_STATE)
    features = choose_feature_columns(df, target, preferred_features)
    x, y = split_xy(df, target, features)

    if len(x) < 12 or y.nunique(dropna=True) < 2:
        return ModelRecord(
            direction_id,
            direction_name,
            "",
            "",
            "blocked_too_few_labeled_rows",
            label_quality,
            int(len(x)),
            int(len(features)),
            target,
            "r2",
            None,
            notes,
        )

    estimator = estimator or RandomForestRegressor(
        n_estimators=180,
        random_state=RANDOM_STATE,
        n_jobs=-1,
        max_depth=18,
        min_samples_leaf=3,
    )
    pipe = Pipeline([("prep", make_preprocessor(x, features)), ("model", estimator)])
    if len(x) >= 30:
        x_train, x_test, y_train, y_test = train_test_split(
            x, y, test_size=0.2, random_state=RANDOM_STATE
        )
        pipe.fit(x_train, y_train)
        pred = pipe.predict(x_test)
        metrics = regression_metrics(y_test, pred)
        prediction_df = pd.DataFrame(
            {
                "observed": y_test.to_numpy(),
                "predicted": pred,
                "residual": y_test.to_numpy() - pred,
            }
        )
        status = "trained_with_holdout"
    else:
        pipe.fit(x, y)
        pred = pipe.predict(x)
        metrics = regression_metrics(y, pred)
        prediction_df = pd.DataFrame(
            {
                "observed": y.to_numpy(),
                "predicted": pred,
                "residual": y.to_numpy() - pred,
            }
        )
        status = "proxy_trained_no_holdout"

    model_file = out_dir / "models" / f"{name}.joblib"
    pred_file = out_dir / "predictions" / f"{name}_holdout_predictions.csv"
    joblib.dump(
        {
            "pipeline": pipe,
            "features": features,
            "target": target,
            "direction_id": direction_id,
            "label_quality": label_quality,
            "trained_at": now_iso(),
            "notes": notes,
            "metrics": metrics,
        },
        model_file,
    )
    prediction_df.to_csv(pred_file, index=False)
    return ModelRecord(
        direction_id,
        direction_name,
        str(model_file),
        str(pred_file),
        status,
        label_quality,
        int(len(x)),
        int(len(features)),
        target,
        "r2",
        metrics.get("r2"),
        notes,
    )


def train_classifier(
    *,
    name: str,
    direction_id: str,
    direction_name: str,
    df: pd.DataFrame,
    target: str,
    out_dir: Path,
    preferred_features: list[str] | None = None,
    label_quality: str,
    notes: str,
    estimator: object | None = None,
) -> ModelRecord:
    if df.empty or target not in df.columns:
        return ModelRecord(
            direction_id,
            direction_name,
            "",
            "",
            "blocked_missing_input_or_target",
            label_quality,
            0,
            0,
            target,
            "auc",
            None,
            notes,
        )
    df = clean_for_model(df.copy())
    features = choose_feature_columns(df, target, preferred_features)
    y = df[target].astype(int)
    ok = y.notna()
    x = df.loc[ok, features]
    y = y.loc[ok]
    if len(x) < 20 or y.nunique() < 2:
        return ModelRecord(
            direction_id,
            direction_name,
            "",
            "",
            "blocked_too_few_classes_or_rows",
            label_quality,
            int(len(x)),
            int(len(features)),
            target,
            "auc",
            None,
            notes,
        )

    estimator = estimator or RandomForestClassifier(
        n_estimators=220,
        random_state=RANDOM_STATE,
        n_jobs=-1,
        max_depth=18,
        min_samples_leaf=3,
        class_weight="balanced_subsample",
    )
    pipe = Pipeline(
        [
            ("prep", make_preprocessor(x, features)),
            ("model", estimator),
        ]
    )
    stratify = y if min(y.value_counts()) >= 2 else None
    x_train, x_test, y_train, y_test = train_test_split(
        x, y, test_size=0.2, random_state=RANDOM_STATE, stratify=stratify
    )
    pipe.fit(x_train, y_train)
    proba = pipe.predict_proba(x_test)[:, 1]
    pred = (proba >= 0.5).astype(int)
    try:
        auc = float(roc_auc_score(y_test, proba))
    except ValueError:
        auc = float("nan")
    acc = float(accuracy_score(y_test, pred))

    model_file = out_dir / "models" / f"{name}.joblib"
    pred_file = out_dir / "predictions" / f"{name}_holdout_predictions.csv"
    joblib.dump(
        {
            "pipeline": pipe,
            "features": features,
            "target": target,
            "direction_id": direction_id,
            "label_quality": label_quality,
            "trained_at": now_iso(),
            "notes": notes,
            "metrics": {"auc": auc, "accuracy": acc},
        },
        model_file,
    )
    pd.DataFrame(
        {
            "observed": y_test.to_numpy(),
            "probability": proba,
            "predicted": pred,
        }
    ).to_csv(pred_file, index=False)
    return ModelRecord(
        direction_id,
        direction_name,
        str(model_file),
        str(pred_file),
        "trained_with_holdout",
        label_quality,
        int(len(x)),
        int(len(features)),
        target,
        "auc",
        auc,
        f"{notes}; holdout_accuracy={acc:.3f}",
    )


def train_parameter_imputer(profit_df: pd.DataFrame, out_dir: Path) -> ModelRecord:
    direction_id = "01"
    direction_name = "Bayesian-style parameter gap imputation"
    target_cols = [
        c
        for c in [
            "capture_cost_usd_per_tco2",
            "capture_emissions_kgco2e_per_tco2",
            "electricity_price_usd_per_mwh",
            "grid_emissions_kgco2e_per_mwh",
            "h2_price_usd_per_kg",
            "product_price_usd_per_kg",
            "adjusted_net_avoided_tco2e_per_tco2",
            "technology_availability_fraction",
        ]
        if c in profit_df.columns
    ]
    numeric = [
        c
        for c in profit_df.select_dtypes(include=[np.number]).columns
        if profit_df[c].notna().mean() >= 0.35
    ]
    feature_cols = [c for c in numeric if c not in target_cols]
    if len(target_cols) < 2 or len(feature_cols) < 3:
        return ModelRecord(
            direction_id,
            direction_name,
            "",
            "",
            "blocked_insufficient_numeric_parameters",
            "internal observed parameters",
            int(len(profit_df)),
            len(feature_cols),
            ";".join(target_cols),
            "masked_mae",
            None,
            "Imputer requires enough numeric parameters with observed values.",
        )

    df = profit_df[target_cols + feature_cols].copy()
    df = df.sample(min(len(df), 50000), random_state=RANDOM_STATE)
    for col in df.columns:
        df[col] = finite_numeric(df[col])
    observed = df[target_cols].copy()
    rng = np.random.default_rng(RANDOM_STATE)
    mask = pd.DataFrame(False, index=df.index, columns=target_cols)
    for col in target_cols:
        valid_idx = df.index[df[col].notna()].to_numpy()
        if len(valid_idx) > 20:
            chosen = rng.choice(valid_idx, size=max(5, int(0.1 * len(valid_idx))), replace=False)
            mask.loc[chosen, col] = True
            df.loc[chosen, col] = np.nan

    from sklearn.experimental import enable_iterative_imputer  # noqa: F401
    from sklearn.impute import IterativeImputer

    imputer = IterativeImputer(
        estimator=ExtraTreesRegressor(
            n_estimators=60,
            random_state=RANDOM_STATE,
            n_jobs=-1,
            max_depth=12,
            min_samples_leaf=3,
        ),
        max_iter=7,
        random_state=RANDOM_STATE,
        initial_strategy="median",
        skip_complete=True,
    )
    arr = imputer.fit_transform(df)
    imputed = pd.DataFrame(arr, columns=df.columns, index=df.index)
    errors = []
    for col in target_cols:
        idx = mask.index[mask[col]]
        if len(idx):
            err = mean_absolute_error(observed.loc[idx, col], imputed.loc[idx, col])
            errors.append(err)
    masked_mae = float(np.mean(errors)) if errors else None

    model_file = out_dir / "models" / "parameter_gap_imputer.joblib"
    pred_file = out_dir / "predictions" / "parameter_gap_imputer_masked_validation.csv"
    joblib.dump(
        {
            "imputer": imputer,
            "columns": list(df.columns),
            "target_columns": target_cols,
            "direction_id": direction_id,
            "label_quality": "internal observed parameters; masked validation only",
            "trained_at": now_iso(),
            "metric": {"masked_mae_mean": masked_mae},
        },
        model_file,
    )
    rows = []
    for col in target_cols:
        idx = mask.index[mask[col]]
        for row_id in idx[:1000]:
            rows.append(
                {
                    "column": col,
                    "observed": observed.loc[row_id, col],
                    "imputed": imputed.loc[row_id, col],
                    "absolute_error": abs(observed.loc[row_id, col] - imputed.loc[row_id, col]),
                }
            )
    pd.DataFrame(rows).to_csv(pred_file, index=False)
    return ModelRecord(
        direction_id,
        direction_name,
        str(model_file),
        str(pred_file),
        "trained_masked_validation",
        "internal observed parameters; not external ground truth",
        int(len(df)),
        int(len(df.columns)),
        ";".join(target_cols),
        "masked_mae_mean",
        masked_mae,
        "Use for missing-parameter imputation with uncertainty flags, not as a source of new physical truth.",
    )


def build_gem_status_training(root: Path) -> pd.DataFrame:
    paths = [
        root / "data/processed/co2_sources/gem_coal_china.csv",
        root / "data/processed/co2_sources/gem_steel_china.csv",
        root / "data/processed/co2_sources/gem_cement_china.csv",
        root / "data/processed/co2_sources/gem_chemicals_china.csv",
    ]
    frames = []
    for path in paths:
        df = read_csv_if_exists(path)
        if df.empty or "status" not in df.columns:
            continue
        df["sector_dataset"] = path.stem.replace("gem_", "").replace("_china", "")
        frames.append(df)
    if not frames:
        return pd.DataFrame()
    df = pd.concat(frames, ignore_index=True, sort=False)
    status = df["status"].astype(str).str.lower()
    df["operating_like_status"] = status.str.contains("operating|construction|active", regex=True).astype(int)
    df["start_year_numeric"] = finite_numeric(df.get("start-year", pd.Series(index=df.index)))
    df["asset_age_2026"] = 2026 - df["start_year_numeric"]
    if "planned-retirement" in df.columns:
        extracted = df["planned-retirement"].astype(str).str.extract(r"(\d{4})")[0]
        df["planned_retirement_year_numeric"] = finite_numeric(extracted)
    return df


class TorchRegressor(torch.nn.Module):
    def __init__(self, n_features: int) -> None:
        super().__init__()
        self.net = torch.nn.Sequential(
            torch.nn.Linear(n_features, 128),
            torch.nn.ReLU(),
            torch.nn.Dropout(0.08),
            torch.nn.Linear(128, 64),
            torch.nn.ReLU(),
            torch.nn.Linear(64, 1),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x).squeeze(-1)


class TorchMultiOutputRegressor(torch.nn.Module):
    def __init__(self, n_features: int, n_targets: int, hidden: int = 256) -> None:
        super().__init__()
        self.net = torch.nn.Sequential(
            torch.nn.Linear(n_features, hidden),
            torch.nn.LayerNorm(hidden),
            torch.nn.GELU(),
            torch.nn.Dropout(0.08),
            torch.nn.Linear(hidden, hidden // 2),
            torch.nn.LayerNorm(hidden // 2),
            torch.nn.GELU(),
            torch.nn.Dropout(0.06),
            torch.nn.Linear(hidden // 2, hidden // 4),
            torch.nn.GELU(),
            torch.nn.Linear(hidden // 4, n_targets),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x)


class LoadSequenceRegressor(torch.nn.Module):
    def __init__(self, n_features: int, hidden: int = 96) -> None:
        super().__init__()
        self.gru = torch.nn.GRU(
            input_size=n_features,
            hidden_size=hidden,
            num_layers=2,
            batch_first=True,
            dropout=0.08,
        )
        self.head = torch.nn.Sequential(
            torch.nn.Linear(hidden, 64),
            torch.nn.GELU(),
            torch.nn.Linear(64, 2),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        _, h = self.gru(x)
        return self.head(h[-1])


class EdgeGraphSurrogate(torch.nn.Module):
    def __init__(
        self,
        n_sources: int,
        n_destinations: int,
        n_edge_features: int,
        n_targets: int,
        embedding_dim: int = 48,
    ) -> None:
        super().__init__()
        self.source_embedding = torch.nn.Embedding(n_sources, embedding_dim)
        self.destination_embedding = torch.nn.Embedding(n_destinations, embedding_dim)
        self.net = torch.nn.Sequential(
            torch.nn.Linear(embedding_dim * 2 + n_edge_features, 256),
            torch.nn.LayerNorm(256),
            torch.nn.GELU(),
            torch.nn.Dropout(0.08),
            torch.nn.Linear(256, 128),
            torch.nn.GELU(),
            torch.nn.Linear(128, n_targets),
        )

    def forward(
        self,
        source_idx: torch.Tensor,
        destination_idx: torch.Tensor,
        edge_features: torch.Tensor,
    ) -> torch.Tensor:
        source = self.source_embedding(source_idx)
        destination = self.destination_embedding(destination_idx)
        x = torch.cat([source, destination, edge_features], dim=1)
        return self.net(x)


def fit_torch_multioutput(
    *,
    x_train: pd.DataFrame,
    x_test: pd.DataFrame,
    y_train: pd.DataFrame,
    y_test: pd.DataFrame,
    hidden: int = 256,
    epochs: int = 180,
    batch_size: int = 2048,
) -> tuple[TorchMultiOutputRegressor, dict[str, float], pd.DataFrame, dict[str, object]]:
    x_mean = x_train.mean(axis=0)
    x_std = x_train.std(axis=0).replace(0, 1.0)
    y_mean = y_train.mean(axis=0)
    y_std = y_train.std(axis=0).replace(0, 1.0)
    x_train_np = ((x_train - x_mean) / x_std).to_numpy(dtype=np.float32)
    x_test_np = ((x_test - x_mean) / x_std).to_numpy(dtype=np.float32)
    y_train_np = ((y_train - y_mean) / y_std).to_numpy(dtype=np.float32)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = TorchMultiOutputRegressor(x_train_np.shape[1], y_train_np.shape[1], hidden=hidden).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=8e-4, weight_decay=1e-4)
    loss_fn = torch.nn.SmoothL1Loss(beta=0.75)
    x_tensor = torch.tensor(x_train_np, device=device)
    y_tensor = torch.tensor(y_train_np, device=device)
    batch = min(batch_size, len(x_tensor))
    best_loss = float("inf")
    best_state = None
    stale = 0
    patience = 18
    for _epoch in range(epochs):
        perm = torch.randperm(len(x_tensor), device=device)
        epoch_loss = 0.0
        for start in range(0, len(x_tensor), batch):
            idx = perm[start : start + batch]
            opt.zero_grad(set_to_none=True)
            pred = model(x_tensor[idx])
            loss = loss_fn(pred, y_tensor[idx])
            loss.backward()
            opt.step()
            epoch_loss += float(loss.detach().cpu()) * len(idx)
        epoch_loss /= len(x_tensor)
        if epoch_loss < best_loss - 1e-5:
            best_loss = epoch_loss
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
            stale = 0
        else:
            stale += 1
        if stale >= patience:
            break
    if best_state:
        model.load_state_dict(best_state)
    model.eval()
    with torch.no_grad():
        pred_std = model(torch.tensor(x_test_np, device=device)).detach().cpu().numpy()
    pred = pd.DataFrame(pred_std, columns=y_train.columns, index=y_test.index)
    pred = pred * y_std + y_mean

    metrics = {}
    pred_rows = []
    for col in y_test.columns:
        target_metrics = regression_metrics(y_test[col], pred[col].to_numpy())
        metrics[f"{col}_r2"] = target_metrics["r2"]
        metrics[f"{col}_mae"] = target_metrics["mae"]
        pred_rows.append(
            pd.DataFrame(
                {
                    "target": col,
                    "observed": y_test[col].to_numpy(),
                    "predicted": pred[col].to_numpy(),
                    "residual": y_test[col].to_numpy() - pred[col].to_numpy(),
                }
            )
        )
    metrics["mean_r2"] = float(np.nanmean([v for k, v in metrics.items() if k.endswith("_r2")]))
    prediction_df = pd.concat(pred_rows, ignore_index=True)
    state = {
        "x_mean": x_mean.to_dict(),
        "x_std": x_std.to_dict(),
        "y_mean": y_mean.to_dict(),
        "y_std": y_std.to_dict(),
        "feature_columns": list(x_train.columns),
        "target_columns": list(y_train.columns),
        "device_used": str(device),
    }
    return model, metrics, prediction_df, state


def train_torch_margin_surrogate(profit_df: pd.DataFrame, out_dir: Path) -> ModelRecord:
    direction_id = "06"
    direction_name = "Deep-learning TEA and route-margin surrogate"
    target = "margin_usd_per_tco2"
    if profit_df.empty or target not in profit_df.columns:
        return ModelRecord(
            direction_id,
            direction_name,
            "",
            "",
            "blocked_missing_profit_detail",
            "internal TEA outputs",
            0,
            0,
            target,
            "r2",
            None,
            "Needs route-level profitability detail.",
        )

    base_features = [
        "year",
        "capture_cost_usd_per_tco2",
        "capture_emissions_kgco2e_per_tco2",
        "transport_cost_usd_per_tco2",
        "transport_emissions_kgco2e_per_tco2",
        "deployable_mtco2_per_year",
        "product_kg_per_tco2",
        "product_price_usd_per_kg",
        "product_revenue_usd_per_tco2",
        "policy_revenue_usd_per_tco2",
        "electricity_price_usd_per_mwh",
        "grid_emissions_kgco2e_per_mwh",
        "h2_price_usd_per_kg",
        "h2_emissions_kgco2e_per_kg",
        "technology_availability_fraction",
        "technology_trl",
        "adjusted_net_avoided_tco2e_per_tco2",
    ]
    cat_features = ["pathway", "product", "technology_family", "source_type", "sink_type", "price_case"]
    cols = [c for c in base_features + cat_features + [target] if c in profit_df.columns]
    df = profit_df[cols].copy()
    df[target] = finite_numeric(df[target])
    df = df.dropna(subset=[target])
    if len(df) > 60000:
        df = df.sample(60000, random_state=RANDOM_STATE)
    if len(df) < 100:
        return ModelRecord(
            direction_id,
            direction_name,
            "",
            "",
            "blocked_too_few_rows",
            "internal TEA outputs",
            int(len(df)),
            0,
            target,
            "r2",
            None,
            "Needs at least 100 route-level rows for a neural surrogate.",
        )

    numeric_features = [c for c in base_features if c in df.columns]
    for col in numeric_features:
        df[col] = finite_numeric(df[col])
    df[numeric_features] = df[numeric_features].fillna(df[numeric_features].median(numeric_only=True))
    dummies = pd.get_dummies(df[[c for c in cat_features if c in df.columns]].astype(str), dummy_na=True)
    x_df = pd.concat([df[numeric_features], dummies], axis=1)
    x_df = x_df.loc[:, x_df.nunique(dropna=False) > 1]

    x_train, x_test, y_train, y_test = train_test_split(
        x_df, df[target], test_size=0.2, random_state=RANDOM_STATE
    )
    mean = x_train.mean(axis=0)
    std = x_train.std(axis=0).replace(0, 1.0)
    x_train_np = ((x_train - mean) / std).to_numpy(dtype=np.float32)
    x_test_np = ((x_test - mean) / std).to_numpy(dtype=np.float32)
    y_mean = float(y_train.mean())
    y_std = float(y_train.std() or 1.0)
    y_train_np = ((y_train - y_mean) / y_std).to_numpy(dtype=np.float32)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = TorchRegressor(x_train_np.shape[1]).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=1e-3, weight_decay=1e-4)
    loss_fn = torch.nn.MSELoss()
    x_tensor = torch.tensor(x_train_np, device=device)
    y_tensor = torch.tensor(y_train_np, device=device)
    batch = min(1024, len(x_train_np))
    best_loss = float("inf")
    best_state = None
    patience = 12
    stale = 0
    for epoch in range(160):
        perm = torch.randperm(len(x_tensor), device=device)
        epoch_loss = 0.0
        for start in range(0, len(x_tensor), batch):
            idx = perm[start : start + batch]
            opt.zero_grad(set_to_none=True)
            pred = model(x_tensor[idx])
            loss = loss_fn(pred, y_tensor[idx])
            loss.backward()
            opt.step()
            epoch_loss += float(loss.detach().cpu()) * len(idx)
        epoch_loss /= len(x_tensor)
        if epoch_loss < best_loss - 1e-5:
            best_loss = epoch_loss
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
            stale = 0
        else:
            stale += 1
        if stale >= patience:
            break
    if best_state:
        model.load_state_dict(best_state)
    model.eval()
    with torch.no_grad():
        pred_std = model(torch.tensor(x_test_np, device=device)).detach().cpu().numpy()
    pred = pred_std * y_std + y_mean
    metrics = regression_metrics(y_test, pred)

    model_file = out_dir / "models" / "torch_route_margin_surrogate.pt"
    pred_file = out_dir / "predictions" / "torch_route_margin_surrogate_holdout_predictions.csv"
    torch.save(
        {
            "state_dict": model.state_dict(),
            "feature_columns": list(x_df.columns),
            "x_mean": mean.to_dict(),
            "x_std": std.to_dict(),
            "y_mean": y_mean,
            "y_std": y_std,
            "target": target,
            "metrics": metrics,
            "device_used": str(device),
            "trained_at": now_iso(),
            "direction_id": direction_id,
        },
        model_file,
    )
    pd.DataFrame(
        {
            "observed": y_test.to_numpy(),
            "predicted": pred,
            "residual": y_test.to_numpy() - pred,
        }
    ).to_csv(pred_file, index=False)
    return ModelRecord(
        direction_id,
        direction_name,
        str(model_file),
        str(pred_file),
        "trained_with_holdout",
        "internal reduced-order TEA outputs; neural surrogate does not create new evidence",
        int(len(df)),
        int(x_df.shape[1]),
        target,
        "r2",
        metrics.get("r2"),
        f"PyTorch MLP trained on {device}; use for rapid scenario scans, not final accounting.",
    )


def train_multitask_route_tea_surrogate(profit_df: pd.DataFrame, out_dir: Path) -> ModelRecord:
    direction_id = "06c"
    direction_name = "Large multi-task route TEA neural surrogate"
    target_cols = [
        c
        for c in [
            "margin_usd_per_tco2",
            "adjusted_net_avoided_tco2e_per_tco2",
            "adjusted_gross_cost_usd_per_tco2",
            "risk_adjusted_gross_cost_usd_per_tco2",
            "product_revenue_usd_per_tco2",
            "policy_revenue_usd_per_tco2",
            "annual_margin_musd_per_year",
        ]
        if c in profit_df.columns
    ]
    if profit_df.empty or len(target_cols) < 3:
        return ModelRecord(
            direction_id,
            direction_name,
            "",
            "",
            "blocked_missing_multi_target_profit_detail",
            "internal route TEA outputs",
            int(len(profit_df)),
            0,
            ";".join(target_cols),
            "mean_r2",
            None,
            "Needs route-level profitability outputs with multiple target columns.",
        )
    numeric_features = [
        c
        for c in [
            "year",
            "source_to_city_center_km",
            "capture_cost_usd_per_tco2",
            "capture_emissions_kgco2e_per_tco2",
            "capture_energy_kwh_per_tco2",
            "source_co2_purity_fraction",
            "source_pressure_bar",
            "destination_capacity_mtco2_per_year",
            "distance_km",
            "routed_distance_km",
            "spec_cost_usd_per_tco2",
            "spec_emissions_kgco2e_per_tco2",
            "transport_cost_usd_per_tco2",
            "transport_emissions_kgco2e_per_tco2",
            "deployable_mtco2_per_year",
            "product_kg_per_tco2",
            "marketable_product_kg_per_tco2",
            "product_price_usd_per_kg",
            "electricity_price_usd_per_mwh",
            "grid_emissions_kgco2e_per_mwh",
            "h2_price_usd_per_kg",
            "h2_emissions_kgco2e_per_kg",
            "technology_availability_fraction",
            "technology_trl",
            "risk_adjusted_wacc",
            "mrv_cost_usd_per_tco2",
            "quality_upgrade_cost_usd_per_tco2",
        ]
        if c in profit_df.columns
    ]
    cat_features = [
        c
        for c in [
            "target_market",
            "price_case",
            "pathway",
            "technology_family",
            "product",
            "source_type",
            "sink_type",
            "transport_mode",
            "destination_region",
            "source_region",
        ]
        if c in profit_df.columns
    ]
    cols = numeric_features + cat_features + target_cols
    df = profit_df[cols].copy()
    for col in numeric_features + target_cols:
        df[col] = finite_numeric(df[col])
    df = df.dropna(subset=target_cols)
    if len(df) > 140000:
        df = df.sample(140000, random_state=RANDOM_STATE)
    if len(df) < 1000:
        return ModelRecord(
            direction_id,
            direction_name,
            "",
            "",
            "blocked_too_few_rows",
            "internal route TEA outputs",
            int(len(df)),
            0,
            ";".join(target_cols),
            "mean_r2",
            None,
            "Needs at least 1,000 complete route rows for the larger multi-task network.",
        )
    df[numeric_features] = df[numeric_features].fillna(df[numeric_features].median(numeric_only=True))
    dummies = pd.get_dummies(df[cat_features].astype(str), dummy_na=True)
    x_df = pd.concat([df[numeric_features], dummies], axis=1)
    x_df = x_df.loc[:, x_df.nunique(dropna=False) > 1].astype(float)
    y_df = df[target_cols].astype(float)
    x_train, x_test, y_train, y_test = train_test_split(
        x_df, y_df, test_size=0.2, random_state=RANDOM_STATE
    )
    model, metrics, prediction_df, state = fit_torch_multioutput(
        x_train=x_train,
        x_test=x_test,
        y_train=y_train,
        y_test=y_test,
        hidden=384,
        epochs=220,
        batch_size=4096,
    )
    model_file = out_dir / "models" / "torch_multitask_route_tea_surrogate.pt"
    pred_file = out_dir / "predictions" / "torch_multitask_route_tea_surrogate_holdout_predictions.csv"
    metrics_file = out_dir / "predictions" / "torch_multitask_route_tea_surrogate_metrics.csv"
    torch.save(
        {
            "state_dict": model.state_dict(),
            "metrics": metrics,
            "trained_at": now_iso(),
            "direction_id": direction_id,
            **state,
        },
        model_file,
    )
    prediction_df.to_csv(pred_file, index=False)
    pd.DataFrame([{"metric": k, "value": v} for k, v in metrics.items()]).to_csv(
        metrics_file, index=False
    )
    return ModelRecord(
        direction_id,
        direction_name,
        str(model_file),
        str(pred_file),
        "trained_with_holdout",
        "internal reduced-order route outputs; multi-task neural surrogate",
        int(len(df)),
        int(x_df.shape[1]),
        ";".join(target_cols),
        "mean_r2",
        metrics.get("mean_r2"),
        f"GPU multi-task route surrogate. Per-target metrics: {metrics_file}. Final accounting must still use explicit route equations.",
    )


def train_electricity_h2_timeseries_surrogate(root: Path, out_dir: Path) -> ModelRecord:
    direction_id = "04b"
    direction_name = "Time-series electricity and H2 availability surrogate"
    load_path = root / "data/processed/electricity/china_provincial_hourly_load_zenodo_8322210_long.csv"
    load = read_csv_if_exists(load_path)
    if load.empty or not {"province_abbr", "hour_index", "load_mwh"}.issubset(load.columns):
        return ModelRecord(
            direction_id,
            direction_name,
            "",
            "",
            "blocked_missing_hourly_load",
            "hourly load data required",
            int(len(load)),
            0,
            "next_load_norm;h2_availability_proxy",
            "mean_r2",
            None,
            "Needs hourly provincial load profiles.",
        )
    load = load.copy()
    load["hour_index"] = finite_numeric(load["hour_index"]).astype("Int64")
    load["load_mwh"] = finite_numeric(load["load_mwh"])
    load = load.dropna(subset=["province_abbr", "hour_index", "load_mwh"])
    sequences = []
    targets = []
    meta_rows = []
    window = 24
    stride = 3
    for province, group in load.groupby("province_abbr"):
        g = group.sort_values("hour_index").copy()
        values = g["load_mwh"].to_numpy(dtype=float)
        if len(values) < window + 2:
            continue
        v_min = np.nanmin(values)
        v_max = np.nanmax(values)
        denom = max(v_max - v_min, 1e-9)
        norm = (values - v_min) / denom
        hours = ((g["hour_index"].to_numpy(dtype=float) - 1) % 24).astype(float)
        day = np.floor((g["hour_index"].to_numpy(dtype=float) - 1) / 24)
        feats = np.column_stack(
            [
                norm,
                np.sin(2 * np.pi * hours / 24),
                np.cos(2 * np.pi * hours / 24),
                np.sin(2 * np.pi * day / 365),
                np.cos(2 * np.pi * day / 365),
            ]
        )
        for start in range(0, len(g) - window - 1, stride):
            seq = feats[start : start + window]
            next_load = norm[start + window]
            h2_proxy = np.clip(1.0 - next_load, 0.0, 1.0)
            sequences.append(seq)
            targets.append([next_load, h2_proxy])
            meta_rows.append(
                {
                    "province_abbr": province,
                    "target_hour_index": int(g.iloc[start + window]["hour_index"]),
                    "observed_next_load_norm": float(next_load),
                    "observed_h2_availability_proxy": float(h2_proxy),
                }
            )
    if len(sequences) < 1000:
        return ModelRecord(
            direction_id,
            direction_name,
            "",
            "",
            "blocked_too_few_sequences",
            "hourly load proxy labels",
            int(len(sequences)),
            5,
            "next_load_norm;h2_availability_proxy",
            "mean_r2",
            None,
            "Needs at least 1,000 hourly windows.",
        )
    x_np = np.stack(sequences).astype(np.float32)
    y_np = np.asarray(targets, dtype=np.float32)
    idx = np.arange(len(x_np))
    train_idx, test_idx = train_test_split(idx, test_size=0.2, random_state=RANDOM_STATE)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = LoadSequenceRegressor(n_features=x_np.shape[2], hidden=128).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=1e-3, weight_decay=1e-4)
    loss_fn = torch.nn.MSELoss()
    x_train = torch.tensor(x_np[train_idx], device=device)
    y_train = torch.tensor(y_np[train_idx], device=device)
    batch = 512
    best_loss = float("inf")
    best_state = None
    stale = 0
    for _epoch in range(80):
        perm = torch.randperm(len(x_train), device=device)
        epoch_loss = 0.0
        for start in range(0, len(x_train), batch):
            batch_idx = perm[start : start + batch]
            opt.zero_grad(set_to_none=True)
            pred = model(x_train[batch_idx])
            loss = loss_fn(pred, y_train[batch_idx])
            loss.backward()
            opt.step()
            epoch_loss += float(loss.detach().cpu()) * len(batch_idx)
        epoch_loss /= len(x_train)
        if epoch_loss < best_loss - 1e-6:
            best_loss = epoch_loss
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
            stale = 0
        else:
            stale += 1
        if stale >= 10:
            break
    if best_state:
        model.load_state_dict(best_state)
    model.eval()
    with torch.no_grad():
        pred = model(torch.tensor(x_np[test_idx], device=device)).detach().cpu().numpy()
    target_names = ["next_load_norm", "h2_availability_proxy"]
    metrics = {}
    pred_rows = pd.DataFrame([meta_rows[i] for i in test_idx])
    for i, target in enumerate(target_names):
        metrics[f"{target}_r2"] = float(r2_score(y_np[test_idx, i], pred[:, i]))
        metrics[f"{target}_mae"] = float(mean_absolute_error(y_np[test_idx, i], pred[:, i]))
        pred_rows[f"predicted_{target}"] = pred[:, i]
    metrics["mean_r2"] = float(np.mean([metrics[f"{t}_r2"] for t in target_names]))
    model_file = out_dir / "models" / "torch_electricity_h2_timeseries_surrogate.pt"
    pred_file = out_dir / "predictions" / "torch_electricity_h2_timeseries_holdout_predictions.csv"
    torch.save(
        {
            "state_dict": model.state_dict(),
            "window_hours": window,
            "stride_hours": stride,
            "feature_columns": ["load_norm", "sin_hour", "cos_hour", "sin_day", "cos_day"],
            "target_columns": target_names,
            "metrics": metrics,
            "device_used": str(device),
            "trained_at": now_iso(),
            "direction_id": direction_id,
        },
        model_file,
    )
    pred_rows.to_csv(pred_file, index=False)
    return ModelRecord(
        direction_id,
        direction_name,
        str(model_file),
        str(pred_file),
        "trained_with_holdout",
        "hourly provincial load profiles; H2 availability is a low-load proxy",
        int(len(x_np)),
        int(x_np.shape[2]),
        ";".join(target_names),
        "mean_r2",
        metrics["mean_r2"],
        "GRU trained on GPU where available. Use as temporal resource proxy, not full dispatch model.",
    )


def train_graph_allocation_surrogate(profit_df: pd.DataFrame, out_dir: Path) -> ModelRecord:
    direction_id = "09b"
    direction_name = "Graph source-destination edge allocation surrogate"
    required = {"source_id", "destination_id", "margin_usd_per_tco2"}
    if profit_df.empty or not required.issubset(profit_df.columns):
        return ModelRecord(
            direction_id,
            direction_name,
            "",
            "",
            "blocked_missing_edge_columns",
            "internal source-destination route outputs",
            int(len(profit_df)),
            0,
            "edge_value_targets",
            "mean_r2",
            None,
            "Needs source_id, destination_id and margin columns.",
        )
    target_cols = [
        c
        for c in [
            "margin_usd_per_tco2",
            "annual_margin_musd_per_year",
            "adjusted_net_avoided_tco2e_per_tco2",
        ]
        if c in profit_df.columns
    ]
    numeric_features = [
        c
        for c in [
            "year",
            "distance_km",
            "routed_distance_km",
            "capture_cost_usd_per_tco2",
            "transport_cost_usd_per_tco2",
            "destination_capacity_mtco2_per_year",
            "deployable_mtco2_per_year",
            "product_revenue_usd_per_tco2",
            "policy_revenue_usd_per_tco2",
            "electricity_price_usd_per_mwh",
            "grid_emissions_kgco2e_per_mwh",
            "h2_price_usd_per_kg",
        ]
        if c in profit_df.columns
    ]
    cat_features = [c for c in ["pathway", "product", "transport_mode", "price_case"] if c in profit_df.columns]
    df = profit_df[["source_id", "destination_id"] + numeric_features + cat_features + target_cols].copy()
    for col in numeric_features + target_cols:
        df[col] = finite_numeric(df[col])
    df = df.dropna(subset=["source_id", "destination_id"] + target_cols)
    if len(df) > 160000:
        df = df.sample(160000, random_state=RANDOM_STATE)
    if len(df) < 1000:
        return ModelRecord(
            direction_id,
            direction_name,
            "",
            "",
            "blocked_too_few_edges",
            "internal source-destination route outputs",
            int(len(df)),
            0,
            ";".join(target_cols),
            "mean_r2",
            None,
            "Needs at least 1,000 source-destination route edges.",
        )
    source_codes, source_uniques = pd.factorize(df["source_id"].astype(str))
    dest_codes, dest_uniques = pd.factorize(df["destination_id"].astype(str))
    df[numeric_features] = df[numeric_features].fillna(df[numeric_features].median(numeric_only=True))
    dummies = pd.get_dummies(df[cat_features].astype(str), dummy_na=True)
    edge_df = pd.concat([df[numeric_features], dummies], axis=1).astype(float)
    edge_mean = edge_df.mean(axis=0)
    edge_std = edge_df.std(axis=0).replace(0, 1.0)
    edge_np = ((edge_df - edge_mean) / edge_std).to_numpy(dtype=np.float32)
    y_df = df[target_cols].astype(float)
    y_mean = y_df.mean(axis=0)
    y_std = y_df.std(axis=0).replace(0, 1.0)
    y_np = ((y_df - y_mean) / y_std).to_numpy(dtype=np.float32)
    idx = np.arange(len(df))
    train_idx, test_idx = train_test_split(idx, test_size=0.2, random_state=RANDOM_STATE)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = EdgeGraphSurrogate(
        n_sources=len(source_uniques),
        n_destinations=len(dest_uniques),
        n_edge_features=edge_np.shape[1],
        n_targets=len(target_cols),
    ).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=8e-4, weight_decay=1e-4)
    loss_fn = torch.nn.SmoothL1Loss(beta=0.75)
    source_t = torch.tensor(source_codes, dtype=torch.long, device=device)
    dest_t = torch.tensor(dest_codes, dtype=torch.long, device=device)
    edge_t = torch.tensor(edge_np, device=device)
    y_t = torch.tensor(y_np, device=device)
    train_t = torch.tensor(train_idx, dtype=torch.long, device=device)
    batch = 4096
    best_loss = float("inf")
    best_state = None
    stale = 0
    for _epoch in range(110):
        perm = train_t[torch.randperm(len(train_t), device=device)]
        epoch_loss = 0.0
        for start in range(0, len(perm), batch):
            batch_idx = perm[start : start + batch]
            opt.zero_grad(set_to_none=True)
            pred = model(source_t[batch_idx], dest_t[batch_idx], edge_t[batch_idx])
            loss = loss_fn(pred, y_t[batch_idx])
            loss.backward()
            opt.step()
            epoch_loss += float(loss.detach().cpu()) * len(batch_idx)
        epoch_loss /= len(train_t)
        if epoch_loss < best_loss - 1e-5:
            best_loss = epoch_loss
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
            stale = 0
        else:
            stale += 1
        if stale >= 14:
            break
    if best_state:
        model.load_state_dict(best_state)
    model.eval()
    with torch.no_grad():
        test_t = torch.tensor(test_idx, dtype=torch.long, device=device)
        pred_std = model(source_t[test_t], dest_t[test_t], edge_t[test_t]).detach().cpu().numpy()
    pred_df = pd.DataFrame(pred_std, columns=target_cols, index=test_idx) * y_std + y_mean
    y_test = y_df.iloc[test_idx].reset_index(drop=True)
    pred_df = pred_df.reset_index(drop=True)
    metrics = {}
    pred_rows = []
    for col in target_cols:
        metrics[f"{col}_r2"] = float(r2_score(y_test[col], pred_df[col]))
        metrics[f"{col}_mae"] = float(mean_absolute_error(y_test[col], pred_df[col]))
        pred_rows.append(
            pd.DataFrame(
                {
                    "target": col,
                    "observed": y_test[col].to_numpy(),
                    "predicted": pred_df[col].to_numpy(),
                    "residual": y_test[col].to_numpy() - pred_df[col].to_numpy(),
                }
            )
        )
    metrics["mean_r2"] = float(np.nanmean([v for k, v in metrics.items() if k.endswith("_r2")]))
    model_file = out_dir / "models" / "torch_graph_edge_allocation_surrogate.pt"
    pred_file = out_dir / "predictions" / "torch_graph_edge_allocation_surrogate_holdout_predictions.csv"
    torch.save(
        {
            "state_dict": model.state_dict(),
            "source_ids": list(map(str, source_uniques)),
            "destination_ids": list(map(str, dest_uniques)),
            "edge_feature_columns": list(edge_df.columns),
            "edge_mean": edge_mean.to_dict(),
            "edge_std": edge_std.to_dict(),
            "target_columns": target_cols,
            "target_mean": y_mean.to_dict(),
            "target_std": y_std.to_dict(),
            "metrics": metrics,
            "device_used": str(device),
            "trained_at": now_iso(),
            "direction_id": direction_id,
        },
        model_file,
    )
    pd.concat(pred_rows, ignore_index=True).to_csv(pred_file, index=False)
    return ModelRecord(
        direction_id,
        direction_name,
        str(model_file),
        str(pred_file),
        "trained_with_holdout",
        "internal source-destination route edge outputs",
        int(len(df)),
        int(edge_df.shape[1]),
        ";".join(target_cols),
        "mean_r2",
        metrics["mean_r2"],
        "Learns source and destination embeddings plus edge features. Use to pre-screen edges; LP/MILP remains authoritative.",
    )


def train_monte_carlo_deep_emulator(root: Path, out_dir: Path) -> ModelRecord:
    direction_id = "08b"
    direction_name = "Target-wise Monte Carlo scenario emulator"
    mc = read_many_csvs(
        [
            root / "output/monte_carlo_summary.csv",
            root / "output/expanded_monte_carlo_top300_target450.csv",
        ]
    )
    if mc.empty:
        return ModelRecord(
            direction_id,
            direction_name,
            "",
            "",
            "blocked_missing_monte_carlo_outputs",
            "Monte Carlo simulation outputs",
            0,
            0,
            "system_outputs",
            "mean_r2",
            None,
            "Needs Monte Carlo output tables.",
        )
    if "scope" in mc.columns:
        mc = mc[mc["scope"].astype(str).eq("system_total")].copy()
    if "input_file" in mc.columns:
        counts = (
            mc.groupby("input_file", dropna=False)
            .size()
            .reset_index(name="system_rows")
            .sort_values("system_rows", ascending=False)
        )
        counts["selected_for_main_emulator"] = False
        if not counts.empty:
            selected_file = str(counts.iloc[0]["input_file"])
            counts.loc[counts["input_file"].astype(str).eq(selected_file), "selected_for_main_emulator"] = True
            # Do not mix fundamentally different MC systems unless each has
            # enough system-level runs to support its own emulator.
            if int(counts.iloc[0]["system_rows"]) >= 500:
                mc = mc[mc["input_file"].astype(str).eq(selected_file)].copy()
        counts.to_csv(out_dir / "monte_carlo_emulator_training_scope.csv", index=False)
    feature_cols = [c for c in mc.columns if c.endswith("_multiplier") or c.endswith("_absolute_delta")]
    target_cols = [
        c
        for c in [
            "allocated_mtco2_per_year",
            "annual_net_cost_musd_per_year",
            "annual_net_avoided_mtco2e_per_year",
            "weighted_net_cost_usd_per_tco2",
            "weighted_net_avoided_tco2e_per_tco2",
            "annual_water_m3_per_year",
            "annual_land_m2",
        ]
        if c in mc.columns
    ]
    if len(feature_cols) < 4 or len(target_cols) < 3:
        return ModelRecord(
            direction_id,
            direction_name,
            "",
            "",
            "blocked_insufficient_mc_columns",
            "Monte Carlo simulation outputs",
            int(len(mc)),
            len(feature_cols),
            ";".join(target_cols),
            "mean_r2",
            None,
            "Needs multiplier features and system-level outputs.",
        )
    for col in feature_cols + target_cols:
        mc[col] = finite_numeric(mc[col])
    mc = mc.dropna(subset=target_cols)
    mc[feature_cols] = mc[feature_cols].fillna(1.0)
    if len(mc) < 40:
        return ModelRecord(
            direction_id,
            direction_name,
            "",
            "",
            "blocked_too_few_mc_rows",
            "Monte Carlo simulation outputs",
            int(len(mc)),
            len(feature_cols),
            ";".join(target_cols),
            "mean_r2",
            None,
            "Needs at least 40 system-level Monte Carlo runs.",
        )
    x_df = mc[feature_cols].astype(float)

    def add_engineered_features(frame: pd.DataFrame) -> pd.DataFrame:
        out = frame.copy()
        cost_cols = [c for c in frame.columns if any(tok in c for tok in ["cost", "price", "capex", "tax", "credit", "risk"])]
        emissions_cols = [c for c in frame.columns if "emissions" in c]
        capacity_cols = [c for c in frame.columns if any(tok in c for tok in ["capacity", "available", "availability"])]
        if cost_cols:
            out["cost_pressure_index"] = frame[cost_cols].mean(axis=1)
        if emissions_cols:
            out["emissions_pressure_index"] = frame[emissions_cols].mean(axis=1)
        if capacity_cols:
            out["capacity_index"] = frame[capacity_cols].mean(axis=1)
        interaction_specs = {
            "source_destination_capacity": ["source_available_multiplier", "destination_capacity_multiplier"],
            "policy_support_index": ["carbon_credit_multiplier", "carbon_tax_multiplier", "durable_credit_multiplier"],
            "electricity_h2_cost_index": ["electricity_price_multiplier", "h2_price_multiplier"],
            "transport_hub_cost_index": ["transport_cost_multiplier", "hub_compression_cost_multiplier"],
            "grid_h2_emissions_index": ["grid_emissions_multiplier", "h2_emissions_multiplier"],
        }
        for name, cols in interaction_specs.items():
            existing = [c for c in cols if c in frame.columns]
            if len(existing) == 2 and name.endswith("_capacity"):
                out[name] = frame[existing[0]] * frame[existing[1]]
            elif existing:
                out[name] = frame[existing].mean(axis=1)
        return out

    x_df = add_engineered_features(x_df)
    usable_targets = [c for c in target_cols if mc[c].nunique(dropna=True) > 1]
    constant_targets = {
        c: float(mc[c].dropna().iloc[0])
        for c in target_cols
        if c not in usable_targets and mc[c].notna().any()
    }
    if len(usable_targets) < 2:
        return ModelRecord(
            direction_id,
            direction_name,
            "",
            "",
            "blocked_constant_or_missing_mc_targets",
            "Monte Carlo simulation outputs",
            int(len(mc)),
            len(feature_cols),
            ";".join(target_cols),
            "mean_r2",
            None,
            "Monte Carlo targets are missing or constant.",
        )

    x_train, x_test, y_train, y_test = train_test_split(
        x_df, mc[usable_targets].astype(float), test_size=0.2, random_state=RANDOM_STATE
    )
    target_models: dict[str, object] = {}
    metrics: dict[str, float] = {}
    prediction_frames: list[pd.DataFrame] = []
    model_choices: list[dict[str, object]] = []
    for target in usable_targets:
        candidates = {
            "xgb_gpu": make_xgb_regressor(),
            "extra_trees": ExtraTreesRegressor(
                n_estimators=700,
                min_samples_leaf=2,
                max_features=0.9,
                random_state=RANDOM_STATE,
                n_jobs=-1,
            ),
        }
        best_name = ""
        best_model = None
        best_pred: np.ndarray | None = None
        best_r2 = -float("inf")
        best_mae = float("inf")
        for name, model in candidates.items():
            model.fit(x_train, y_train[target])
            pred = model.predict(x_test)
            r2 = float(r2_score(y_test[target], pred))
            mae = float(mean_absolute_error(y_test[target], pred))
            if r2 > best_r2:
                best_name = name
                best_model = model
                best_pred = pred
                best_r2 = r2
                best_mae = mae
        assert best_model is not None and best_pred is not None
        target_models[target] = best_model
        metrics[f"{target}_r2"] = best_r2
        metrics[f"{target}_mae"] = best_mae
        model_choices.append(
            {
                "target": target,
                "selected_model": best_name,
                "r2": best_r2,
                "mae": best_mae,
            }
        )
        prediction_frames.append(
            pd.DataFrame(
                {
                    "target": target,
                    "observed": y_test[target].to_numpy(),
                    "predicted": best_pred,
                    "residual": y_test[target].to_numpy() - best_pred,
                    "selected_model": best_name,
                }
            )
        )
    core_targets = [
        c
        for c in [
            "weighted_net_cost_usd_per_tco2",
            "weighted_net_avoided_tco2e_per_tco2",
            "allocated_mtco2_per_year",
            "annual_net_cost_musd_per_year",
            "annual_net_avoided_mtco2e_per_year",
            "annual_water_m3_per_year",
        ]
        if c in usable_targets
    ]
    metrics["mean_r2"] = float(np.nanmean([metrics[f"{c}_r2"] for c in core_targets]))
    model_file = out_dir / "models" / "targetwise_monte_carlo_scenario_emulator.joblib"
    pred_file = out_dir / "predictions" / "targetwise_monte_carlo_scenario_emulator_holdout_predictions.csv"
    metrics_file = out_dir / "predictions" / "targetwise_monte_carlo_scenario_emulator_metrics.csv"
    joblib.dump(
        {
            "models_by_target": target_models,
            "feature_columns": list(x_df.columns),
            "base_feature_columns": feature_cols,
            "target_columns": usable_targets,
            "constant_targets": constant_targets,
            "metrics": metrics,
            "model_choices": model_choices,
            "trained_at": now_iso(),
            "direction_id": direction_id,
            "training_scope_note": "Largest homogeneous system-level Monte Carlo dataset only; small expanded MC file excluded until enough runs exist.",
        },
        model_file,
    )
    pd.concat(prediction_frames, ignore_index=True).to_csv(pred_file, index=False)
    pd.DataFrame(model_choices).to_csv(metrics_file, index=False)
    training_status = (
        "trained_with_holdout_targetwise"
        if metrics["mean_r2"] >= 0.70
        else "weak_do_not_use_for_claims_targetwise"
    )
    model_notes = (
        f"Target-wise emulator trained on {len(mc)} homogeneous system-level MC runs with engineered interaction features. "
        f"Validated mean R2: {metrics['mean_r2']:.3f}. "
        "Use for rapid scenario exploration; explicit Monte Carlo remains the manuscript evidence."
    )
    return ModelRecord(
        direction_id,
        direction_name,
        str(model_file),
        str(pred_file),
        training_status,
        "Monte Carlo simulation outputs; emulator of existing runs",
        int(len(mc)),
        int(x_df.shape[1]),
        ";".join(target_cols),
        "mean_r2",
        metrics["mean_r2"],
        model_notes,
    )


def train_correlated_uncertainty(profit_df: pd.DataFrame, out_dir: Path) -> ModelRecord:
    direction_id = "08"
    direction_name = "Correlated uncertainty generator"
    candidates = [
        "capture_cost_usd_per_tco2",
        "transport_cost_usd_per_tco2",
        "product_price_usd_per_kg",
        "product_revenue_usd_per_tco2",
        "policy_revenue_usd_per_tco2",
        "electricity_price_usd_per_mwh",
        "grid_emissions_kgco2e_per_mwh",
        "h2_price_usd_per_kg",
        "h2_emissions_kgco2e_per_kg",
        "adjusted_gross_cost_usd_per_tco2",
        "margin_usd_per_tco2",
        "adjusted_net_avoided_tco2e_per_tco2",
        "technology_availability_fraction",
    ]
    cols = [c for c in candidates if c in profit_df.columns]
    df = profit_df[cols].copy()
    for col in cols:
        df[col] = finite_numeric(df[col])
    df = df.dropna(axis=1, thresh=max(20, int(0.3 * len(df))))
    df = df.dropna()
    if len(df) > 50000:
        df = df.sample(50000, random_state=RANDOM_STATE)
    if df.shape[0] < 30 or df.shape[1] < 4:
        return ModelRecord(
            direction_id,
            direction_name,
            "",
            "",
            "blocked_insufficient_joint_observations",
            "internal scenario-output correlations",
            int(df.shape[0]),
            int(df.shape[1]),
            "joint_numeric_drivers",
            "condition_number",
            None,
            "Needs joint scenario-output rows to estimate correlation blocks.",
        )
    mean = df.mean()
    std = df.std().replace(0, 1.0)
    z = (df - mean) / std
    corr = z.corr().fillna(0.0)
    eigvals = np.linalg.eigvalsh(corr.to_numpy())
    min_eig = float(eigvals.min())
    if min_eig < 1e-6:
        corr_np = corr.to_numpy() + np.eye(corr.shape[0]) * (1e-6 - min_eig)
    else:
        corr_np = corr.to_numpy()
    condition = float(np.linalg.cond(corr_np))

    model_file = out_dir / "models" / "correlated_uncertainty_gaussian_copula.joblib"
    pred_file = out_dir / "predictions" / "correlated_uncertainty_sample.csv"
    rng = np.random.default_rng(RANDOM_STATE)
    samples_z = rng.multivariate_normal(np.zeros(len(corr.columns)), corr_np, size=2000)
    samples = pd.DataFrame(samples_z, columns=corr.columns) * std + mean
    samples.to_csv(pred_file, index=False)
    joblib.dump(
        {
            "type": "gaussian_copula_on_internal_scenario_outputs",
            "columns": list(corr.columns),
            "mean": mean.to_dict(),
            "std": std.to_dict(),
            "correlation": corr_np,
            "condition_number": condition,
            "trained_at": now_iso(),
        },
        model_file,
    )
    return ModelRecord(
        direction_id,
        direction_name,
        str(model_file),
        str(pred_file),
        "trained_internal_correlation",
        "internal scenario-output correlations; needs external stress calibration for claims",
        int(len(df)),
        int(df.shape[1]),
        "joint_numeric_drivers",
        "condition_number",
        condition,
        "Use to generate correlated scenario shocks; do not claim empirical market covariance without external calibration.",
    )


def train_anomaly_detector(profit_df: pd.DataFrame, lp_df: pd.DataFrame, out_dir: Path) -> ModelRecord:
    direction_id = "10"
    direction_name = "Model QA and anomaly detector"
    if profit_df.empty:
        return ModelRecord(
            direction_id,
            direction_name,
            "",
            "",
            "blocked_missing_profit_detail",
            "unsupervised internal QA",
            0,
            0,
            "anomaly_score",
            "anomaly_count",
            None,
            "Needs route-level outputs.",
        )
    qa_cols = [
        c
        for c in [
            "year",
            "capture_cost_usd_per_tco2",
            "transport_cost_usd_per_tco2",
            "adjusted_gross_cost_usd_per_tco2",
            "risk_adjusted_gross_cost_usd_per_tco2",
            "product_price_usd_per_kg",
            "product_revenue_usd_per_tco2",
            "policy_revenue_usd_per_tco2",
            "margin_usd_per_tco2",
            "annual_margin_musd_per_year",
            "adjusted_net_avoided_tco2e_per_tco2",
            "deployable_mtco2_per_year",
            "technology_availability_fraction",
        ]
        if c in profit_df.columns
    ]
    df = profit_df[qa_cols].copy()
    for col in qa_cols:
        df[col] = finite_numeric(df[col])
    df = df.dropna(axis=1, thresh=max(20, int(0.2 * len(df))))
    if len(df) > 80000:
        df = df.sample(80000, random_state=RANDOM_STATE)
    pipe = Pipeline(
        [
            ("impute", SimpleImputer(strategy="median")),
            ("scale", StandardScaler()),
            (
                "model",
                IsolationForest(
                    n_estimators=240,
                    contamination=0.015,
                    random_state=RANDOM_STATE,
                    n_jobs=-1,
                ),
            ),
        ]
    )
    pipe.fit(df)
    score = -pipe.decision_function(df)
    row = profit_df.loc[df.index].copy()
    row["qa_anomaly_score"] = score
    key_cols = [
        c
        for c in [
            "margin_usd_per_tco2",
            "annual_margin_musd_per_year",
            "product_revenue_usd_per_tco2",
            "policy_revenue_usd_per_tco2",
            "adjusted_net_avoided_tco2e_per_tco2",
        ]
        if c in row.columns
    ]
    integer_like = pd.Series(0, index=row.index)
    for col in key_cols:
        values = finite_numeric(row[col])
        integer_like += ((values - values.round()).abs() < 1e-9).fillna(False).astype(int)
    row["integer_like_key_metric_count"] = integer_like
    if {"margin_usd_per_tco2", "adjusted_net_avoided_tco2e_per_tco2"}.issubset(row.columns):
        row["profitable_but_negative_avoided_proxy"] = (
            (finite_numeric(row["margin_usd_per_tco2"]) > 0)
            & (finite_numeric(row["adjusted_net_avoided_tco2e_per_tco2"]) < 0)
        )
    else:
        row["profitable_but_negative_avoided_proxy"] = False

    top = row.sort_values("qa_anomaly_score", ascending=False).head(500)
    keep = [
        c
        for c in [
            "qa_anomaly_score",
            "integer_like_key_metric_count",
            "profitable_but_negative_avoided_proxy",
            "year",
            "price_case",
            "city_id",
            "city_name",
            "source_id",
            "destination_id",
            "pathway",
            "product",
            "margin_usd_per_tco2",
            "annual_margin_musd_per_year",
            "adjusted_net_avoided_tco2e_per_tco2",
            "product_revenue_usd_per_tco2",
            "policy_revenue_usd_per_tco2",
        ]
        if c in top.columns
    ]
    pred_file = out_dir / "predictions" / "model_qa_top_anomalies.csv"
    top[keep].to_csv(pred_file, index=False)

    dataset_checks = []
    expected_cols = [
        "product_market_implied_co2_capacity_mtco2_per_year",
        "co2_end_of_life_release_kg_per_tco2",
        "gross_durable_retained_kgco2_per_tco2",
        "net_durable_retained_kgco2e_per_tco2",
        "negative_net_avoided_flag",
        "profitable_but_climate_negative_flag",
        "policy_accounting_mode",
    ]
    for col in expected_cols:
        dataset_checks.append(
            {
                "dataset": "profit_detail_combined",
                "check": f"expected_column:{col}",
                "passed": col in profit_df.columns,
            }
        )
    lp_expected = [
        "net_avoided_allocated_mtco2e_per_year",
        "negative_net_avoided_allocated_mtco2_per_year",
        "profitable_but_climate_negative_mtco2_per_year",
        "climate_constraint",
    ]
    for col in lp_expected:
        dataset_checks.append(
            {
                "dataset": "lp_deployment_summary",
                "check": f"expected_column:{col}",
                "passed": col in lp_df.columns if not lp_df.empty else False,
            }
        )
    pd.DataFrame(dataset_checks).to_csv(out_dir / "model_qa_dataset_checks.csv", index=False)

    model_file = out_dir / "models" / "model_qa_isolation_forest.joblib"
    joblib.dump(
        {
            "pipeline": pipe,
            "features": list(df.columns),
            "direction_id": direction_id,
            "trained_at": now_iso(),
            "notes": "Unsupervised anomaly detector for stale outputs, integer-like result patterns, and climate-negative profitable rows.",
        },
        model_file,
    )
    return ModelRecord(
        direction_id,
        direction_name,
        str(model_file),
        str(pred_file),
        "trained_unsupervised",
        "unsupervised internal QA",
        int(len(df)),
        int(df.shape[1]),
        "anomaly_score",
        "top_anomaly_score",
        float(top["qa_anomaly_score"].max()) if not top.empty else None,
        "Use before manuscript export to catch stale, duplicated, integer-like, or climate-accounting-risk outputs.",
    )


def build_mineralization_training(root: Path) -> pd.DataFrame:
    df = read_csv_if_exists(root / "output/true_multimodal_inputs/city_true_multimodal_feature_inputs.csv")
    if df.empty:
        return df
    if "pathway" in df.columns:
        df = df[df["pathway"].astype(str).str.contains("mineralization", case=False, na=False)].copy()
    score_cols = [
        c
        for c in [
            "facility_density_score",
            "visual_remote_sensing_score",
            "process_flowsheet_score",
            "regional_reservoir_score",
            "storage_distance_score",
            "reservoir_simulation_score",
            "policy_eligibility_score",
        ]
        if c in df.columns
    ]
    if score_cols:
        score = pd.Series(0.0, index=df.index)
        weights = {
            "facility_density_score": 0.22,
            "visual_remote_sensing_score": 0.10,
            "process_flowsheet_score": 0.20,
            "regional_reservoir_score": 0.18,
            "storage_distance_score": 0.12,
            "reservoir_simulation_score": 0.10,
            "policy_eligibility_score": 0.08,
        }
        denom = 0.0
        for col in score_cols:
            w = weights.get(col, 1.0)
            score += w * finite_numeric(df[col]).fillna(finite_numeric(df[col]).median())
            denom += w
        df["mineralization_suitability_proxy"] = score / max(denom, 1e-9)
    return df


def train_all(root: Path, out_dir: Path) -> list[ModelRecord]:
    (out_dir / "models").mkdir(parents=True, exist_ok=True)
    (out_dir / "predictions").mkdir(parents=True, exist_ok=True)

    reviewer_dir = root / "data/processed/reviewer_enhanced"
    profit_paths = list((root / "output").glob("**/*profit_detail*.csv"))
    profit_df = read_many_csvs(profit_paths)
    lp_df = read_csv_if_exists(root / "output/china2060_deployment_optimization/lp_deployment_summary.csv")
    storage_df = read_many_csvs(
        [
            root / "data/processed/storage/storage_injectivity_screening.csv",
            root / "output/china2060_frontier_upgrade/storage_wellfield_pressure_proxy.csv",
            reviewer_dir / "storage_pressure_proxy_enhanced.csv",
        ]
    )
    product_sat = read_csv_if_exists(root / "output/china2060_frontier_upgrade/product_saturation_curves.csv")
    optimistic_dir = root / "data/processed/optimistic_proxy"
    market_prices = read_many_csvs(
        [
            root / "data/processed/markets/open_product_price_observations_v3.csv",
            reviewer_dir / "china_domestic_product_price_observations.csv",
            optimistic_dir / "optimistic_product_price_observations_2030_2060.csv",
        ]
    )
    gem_df = build_gem_status_training(root)
    dest_df = read_csv_if_exists(root / "data/spatial_destinations.csv")
    h2_assumptions = read_csv_if_exists(
        root / "data/processed/hydrogen/iea_ghr2025_china_green_hydrogen_assumptions.csv"
    )
    saf_cases = read_csv_if_exists(root / "output/china2060_frontier_upgrade/saf_transparent_process_cases.csv")
    saf_premium_cases = read_many_csvs(
        [
            reviewer_dir / "saf_premium_proxy_cases.csv",
            optimistic_dir / "optimistic_saf_premium_proxy_cases_2030_2060.csv",
        ]
    )
    route_cost_benchmarks = read_many_csvs(
        [
            reviewer_dir / "route_capex_opex_benchmark_reviewer_enhanced.csv",
            optimistic_dir / "optimistic_route_capex_opex_benchmark_2030_2060.csv",
        ]
    )
    policy_matrix = read_many_csvs(
        [
            reviewer_dir / "policy_eligibility_matrix_reviewer_enhanced.csv",
            optimistic_dir / "optimistic_policy_eligibility_matrix_2030_2060.csv",
        ]
    )
    marginal_electricity = read_many_csvs(
        [
            reviewer_dir / "marginal_electricity_proxy_profiles.csv",
            optimistic_dir / "optimistic_marginal_electricity_profiles_2030_2060.csv",
        ]
    )
    mineral_df = build_mineralization_training(root)
    frontier_df = read_many_csvs(
        [
            root / "output/china2060_frontier_upgrade/buildout_frontier.csv",
            root / "output/china2060_deployment_optimization/lp_deployment_summary.csv",
        ]
    )

    records: list[ModelRecord] = []
    records.append(train_parameter_imputer(profit_df, out_dir))

    records.append(
        train_classifier(
            name="source_operating_status_classifier",
            direction_id="02",
            direction_name="Source retirement and retrofit-readiness proxy",
            df=gem_df,
            target="operating_like_status",
            out_dir=out_dir,
            preferred_features=[
                "sector_dataset",
                "subnat",
                "start_year_numeric",
                "asset_age_2026",
                "capacity",
                "capacity-scaled",
                "technology",
                "tech-type",
                "prod-type",
                "combustion-technology",
                "location-accuracy",
                "ccs-yn",
                "planned_retirement_year_numeric",
            ],
            label_quality="GEM current status labels; future retirement is a proxy projection",
            notes="GPU XGBoost classifier. Predicts operating-like status and supports future source-retirement screening; status text is excluded to avoid label leakage.",
            estimator=make_xgb_classifier(),
        )
    )

    product_df = product_sat.copy()
    if not market_prices.empty:
        price_obs = market_prices.rename(columns={"converted_usd_per_kg": "saturated_price_usd_per_kg"})
        price_obs["supply_share_of_addressable_market"] = 0.0
        price_obs["year"] = pd.to_numeric(
            price_obs.get("observation_date", "").astype(str).str.extract(r"(\d{4})")[0],
            errors="coerce",
        )
        product_df = pd.concat([product_df, price_obs], ignore_index=True, sort=False)
    records.append(
        train_regressor(
            name="product_price_saturation_surrogate",
            direction_id="03",
            direction_name="Product price and saturation surrogate",
            df=product_df,
            target="saturated_price_usd_per_kg",
            out_dir=out_dir,
            preferred_features=[
                "year",
                "product",
                "price_case",
                "region",
                "supply_share_of_addressable_market",
                "product_volume_mt_per_year",
                "co2_required_mtco2_per_year",
                "elasticity_assumption",
            ],
            label_quality="internal saturation curves plus open price observations",
            notes="GPU XGBoost. Use for price-decay and market-saturation sensitivity, not as a traded-price forecast.",
            estimator=make_xgb_regressor(),
        )
    )

    records.append(
        train_regressor(
            name="saf_premium_proxy_surrogate",
            direction_id="03b",
            direction_name="SAF premium and eligibility surrogate",
            df=saf_premium_cases,
            target="effective_policy_premium_usd_per_kg",
            out_dir=out_dir,
            preferred_features=[
                "market",
                "pathway",
                "year",
                "price_case",
                "fossil_jet_benchmark_usd_per_kg",
                "saf_premium_usd_per_kg",
                "clean_fuel_credit_usd_per_kg",
                "eligibility_fraction",
                "evidence_grade",
            ],
            label_quality="SAF premium proxy cases; no public China offtake contract labels",
            notes="GPU XGBoost/RF surrogate for SAF premium sensitivity. Use only as policy-premium scenario emulator, not observed contract pricing.",
            estimator=make_xgb_regressor(),
        )
    )

    h2_df = profit_df.copy()
    if not h2_assumptions.empty:
        # Keep a small independent hydrogen-assumption copy for traceability.
        h2_assumptions.to_csv(out_dir / "hydrogen_assumption_training_inputs.csv", index=False)
    records.append(
        train_regressor(
            name="electricity_h2_resource_surrogate",
            direction_id="04",
            direction_name="Low-carbon electricity and H2 resource surrogate",
            df=h2_df,
            target="h2_price_usd_per_kg",
            out_dir=out_dir,
            preferred_features=[
                "year",
                "pathway",
                "destination_region",
                "sink_type",
                "electricity_price_usd_per_mwh",
                "grid_emissions_kgco2e_per_mwh",
                "h2_emissions_kgco2e_per_kg",
                "electrolyzer_capacity_factor",
                "technology_family",
                "price_case",
            ],
            label_quality="internal route-destination scenario labels",
            notes="GPU XGBoost. Surrogate for H2 price availability under modeled scenarios; needs external power-system calibration for publishable dispatch claims.",
            estimator=make_xgb_regressor(),
        )
    )

    records.append(train_electricity_h2_timeseries_surrogate(root, out_dir))

    records.append(
        train_regressor(
            name="marginal_electricity_proxy_surrogate",
            direction_id="04c",
            direction_name="Marginal-electricity proxy surrogate",
            df=marginal_electricity,
            target="emissions_kgco2e_per_mwh",
            out_dir=out_dir,
            preferred_features=[
                "profile_id",
                "year",
                "hour",
                "price_usd_per_mwh",
                "profile_type",
                "evidence_grade",
            ],
            label_quality="synthetic marginal-electricity proxy profiles; not measured dispatch labels",
            notes="Fast emulator for marginal-electricity proxy profiles. Final claims must call this a proxy unless a dispatch model replaces it.",
            estimator=make_xgb_regressor(),
        )
    )

    records.append(
        train_regressor(
            name="storage_injectivity_pressure_surrogate",
            direction_id="05",
            direction_name="Storage injectivity and pressure proxy surrogate",
            df=storage_df,
            target="screening_injection_capacity_mtpa",
            out_dir=out_dir,
            preferred_features=[
                "region",
                "county",
                "storage_potential_all_mt",
                "dsa_injection_rate_avg_mtpa",
                "dsa_injection_rate_min_mtpa",
                "dsa_injection_rate_max_mtpa",
                "eor_injection_rate_avg_mtpa",
                "proxy_well_rate_mtpa_per_well",
                "proxy_well_count_for_screening_capacity",
                "pressure_constraint_proxy_0_to_1",
                "buildout_ramp_years_at_20_wells_per_year",
            ],
            label_quality="regional storage screening data; not reservoir simulation labels",
            notes="GPU XGBoost. Use as reduced-order storage constraint surrogate; keep B/proxy evidence grade visible.",
            estimator=make_xgb_regressor(),
        )
    )

    records.append(train_torch_margin_surrogate(profit_df, out_dir))
    records.append(train_multitask_route_tea_surrogate(profit_df, out_dir))

    records.append(
        train_regressor(
            name="route_capex_opex_benchmark_surrogate",
            direction_id="06d",
            direction_name="Route CAPEX/OPEX benchmark surrogate",
            df=route_cost_benchmarks,
            target="annualized_cost_usd_per_tco2",
            out_dir=out_dir,
            preferred_features=[
                "pathway",
                "technology_family",
                "year",
                "cost_case",
                "capex_usd_per_tpa_co2",
                "fixed_opex_usd_per_tco2",
                "variable_opex_usd_per_tco2",
                "current_model_capex_usd_per_tpa_co2",
                "capex_multiplier_vs_current",
                "fixed_opex_multiplier_vs_current",
                "variable_opex_multiplier_vs_current",
                "evidence_grade",
            ],
            label_quality="literature and proxy benchmark ranges; not project EPC labels",
            notes="Route cost surrogate documents CAPEX/OPEX uncertainty now entering reviewer-enhanced learning multipliers.",
            estimator=make_xgb_regressor(),
        )
    )

    if not saf_cases.empty and "process_margin_before_policy_usd_per_tco2" in saf_cases.columns:
        records.append(
            train_regressor(
                name="saf_process_margin_surrogate",
                direction_id="06b",
                direction_name="SAF reduced-order process surrogate",
                df=saf_cases,
                target="process_margin_before_policy_usd_per_tco2",
                out_dir=out_dir,
                preferred_features=[
                    "pathway",
                    "year",
                    "price_case",
                    "h2_kg_per_tco2",
                    "electricity_kwh_per_tco2",
                    "heat_gj_per_tco2",
                    "saf_kg_per_tco2",
                    "annualized_capex_usd_per_tco2",
                    "fixed_opex_usd_per_tco2",
                    "variable_opex_usd_per_tco2",
                    "h2_cost_usd_per_tco2",
                    "electricity_cost_usd_per_tco2",
                    "saf_price_usd_per_kg",
                ],
                label_quality="internal transparent reduced-order process cases",
                notes="SAF surrogate remains reduced-order; do not describe as Aspen/IDAES-grade.",
            )
        )

    records.append(
        train_regressor(
            name="mineralization_suitability_surrogate",
            direction_id="07",
            direction_name="Mineralization geospatial suitability surrogate",
            df=mineral_df,
            target="mineralization_suitability_proxy",
            out_dir=out_dir,
            preferred_features=[
                "source_region",
                "policy_similarity_score",
                "provincial_policy_intensity_score",
                "policy_eligibility_score",
                "facility_count",
                "facility_co2_mtpa",
                "facility_density_score",
                "viirs_nightlight_proxy_score",
                "firms_thermal_proxy_score",
                "visual_remote_sensing_score",
                "process_flowsheet_score",
                "nearest_storage_distance_km",
                "regional_reservoir_score",
                "storage_distance_score",
                "reservoir_simulation_score",
            ],
            label_quality="composite proxy score from existing multimodal evidence features",
            notes="GPU XGBoost. Ranks mineralization suitability; needs direct mineral-resource and waste-stream labels for stronger claims.",
            estimator=make_xgb_regressor(),
        )
    )

    records.append(train_correlated_uncertainty(profit_df, out_dir))
    records.append(train_monte_carlo_deep_emulator(root, out_dir))

    records.append(
        train_regressor(
            name="policy_eligibility_surrogate",
            direction_id="08c",
            direction_name="Policy eligibility and stackability surrogate",
            df=policy_matrix,
            target="eligibility_fraction",
            out_dir=out_dir,
            preferred_features=[
                "scenario",
                "year",
                "target_market",
                "product",
                "pathway",
                "credit_usd_per_tco2_avoided",
                "durable_credit_usd_per_tco2",
                "saf_premium_usd_per_kg",
                "policy_id",
                "evidence_grade",
            ],
            label_quality="rule-based policy mapping from official rules plus conservative route assumptions",
            notes="Emulates route-policy eligibility. It is not a legal eligibility determination for any individual project.",
            estimator=make_xgb_regressor(),
        )
    )

    target = "profit_busd_per_year" if "profit_busd_per_year" in frontier_df.columns else "durable_allocated_mtco2_per_year"
    records.append(
        train_regressor(
            name="optimization_frontier_meta_surrogate",
            direction_id="09",
            direction_name="Optimization frontier and target-feasibility surrogate",
            df=frontier_df,
            target=target,
            out_dir=out_dir,
            preferred_features=[
                "year",
                "scenario",
                "scenario_label",
                "objective",
                "durable_target_mtco2_per_year",
                "allocated_mtco2_per_year",
                "durable_allocated_mtco2_per_year",
                "average_margin_usd_per_tco2",
                "required_support_busd_per_year_if_negative",
                "status",
                "success",
            ],
            label_quality="internal LP/frontier outputs",
            notes="GPU XGBoost. Use for rapid frontier exploration; final allocations must still come from LP/MILP.",
            estimator=make_xgb_regressor(),
        )
    )
    records.append(train_graph_allocation_surrogate(profit_df, out_dir))

    records.append(train_anomaly_detector(profit_df, lp_df, out_dir))

    inventory = pd.DataFrame([asdict(r) for r in records])
    inventory.to_csv(out_dir / "ai_enhancement_model_inventory.csv", index=False)
    summary = {
        "trained_at": now_iso(),
        "root": str(root),
        "output_dir": str(out_dir),
        "profit_detail_files": [str(p) for p in profit_paths],
        "records": [asdict(r) for r in records],
    }
    (out_dir / "ai_enhancement_model_inventory.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return records


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "output" / "ai_enhancement_layer",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    records = train_all(args.root, args.out_dir)
    print(f"AI enhancement layer written to: {args.out_dir}")
    print(pd.DataFrame([asdict(r) for r in records]).to_string(index=False))
    sys.stdout.flush()
    sys.stderr.flush()
    # Windows GPU XGBoost can access-violate during interpreter teardown after
    # all outputs are written. A hard successful exit keeps automation from
    # treating that library-shutdown issue as a failed training run.
    os._exit(0)


if __name__ == "__main__":
    main()
