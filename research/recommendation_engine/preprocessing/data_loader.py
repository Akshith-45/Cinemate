"""Dataset loading, inspection, and synthetic sample persistence (Phase 2)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from research.recommendation_engine.synthetic_data import generate_synthetic_dataset


def load_synthetic_dataframes(
    *,
    num_movies: int = 120,
    num_users: int = 40,
    seed: int = 42,
    reference_year: int = 2026,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Load synthetic movies and interactions into Pandas DataFrames with ISO timestamps."""
    raw_movies, raw_interactions = generate_synthetic_dataset(
        num_movies=num_movies,
        num_users=num_users,
        seed=seed,
        reference_year=reference_year,
    )
    movies_df = pd.DataFrame(raw_movies)

    base_dt = datetime(reference_year, 1, 1, tzinfo=timezone.utc)
    enriched_interactions: list[dict[str, Any]] = []
    for row in raw_interactions:
        item = dict(row)
        order = item.get("timestamp_order", 0)
        if isinstance(order, int):
            item["timestamp"] = (base_dt + timedelta(hours=order * 6)).isoformat()
        else:
            item["timestamp"] = None
        enriched_interactions.append(item)
    interactions_df = pd.DataFrame(enriched_interactions)
    return movies_df, interactions_df


def inspect_dataframe(df: pd.DataFrame, name: str) -> dict[str, Any]:
    """Return schema, shape, null counts, and duplicate count for a DataFrame."""
    null_counts = {col: int(cnt) for col, cnt in df.isna().sum().items() if int(cnt) > 0}
    hashable_cols = [
        col for col in df.columns if not df[col].apply(lambda v: isinstance(v, (list, dict, set))).any()
    ]
    dup_count = int(df.duplicated(subset=hashable_cols).sum()) if hashable_cols else 0
    return {
        "name": name,
        "rows": int(len(df)),
        "columns": list(df.columns),
        "dtypes": {col: str(dtype) for col, dtype in df.dtypes.items()},
        "null_counts": null_counts,
        "duplicate_rows": dup_count,
    }


def export_sample_datasets(
    raw_movies_df: pd.DataFrame,
    raw_interactions_df: pd.DataFrame,
    clean_movies_df: pd.DataFrame,
    clean_interactions_df: pd.DataFrame,
    base_dir: Path,
) -> dict[str, str]:
    """Persist synthetic raw, sample, and processed CSVs under data/."""
    raw_dir = base_dir / "data" / "raw"
    proc_dir = base_dir / "data" / "processed"
    sample_dir = base_dir / "data" / "sample"
    for d in (raw_dir, proc_dir, sample_dir):
        d.mkdir(parents=True, exist_ok=True)

    paths = {
        "raw_movies": raw_dir / "synthetic_movies_raw.csv",
        "raw_interactions": raw_dir / "synthetic_interactions_raw.csv",
        "clean_movies": proc_dir / "synthetic_movies_clean.csv",
        "clean_interactions": proc_dir / "synthetic_interactions_clean.csv",
        "sample_movies": sample_dir / "sample_movies.csv",
        "sample_interactions": sample_dir / "sample_interactions.csv",
    }
    raw_movies_df.to_csv(paths["raw_movies"], index=False)
    raw_interactions_df.to_csv(paths["raw_interactions"], index=False)
    clean_movies_df.to_csv(paths["clean_movies"], index=False)
    clean_interactions_df.to_csv(paths["clean_interactions"], index=False)
    clean_movies_df.head(25).to_csv(paths["sample_movies"], index=False)
    clean_interactions_df.head(100).to_csv(paths["sample_interactions"], index=False)
    return {k: str(v) for k, v in paths.items()}
