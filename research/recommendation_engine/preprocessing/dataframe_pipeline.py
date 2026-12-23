"""Realistic Pandas/NumPy data preprocessing and quality auditing (Phase 2)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from research.recommendation_engine.preprocessing.data_loader import inspect_dataframe


@dataclass(frozen=True)
class DataframePreprocessingResult:
    """Outputs and before/after quality metrics from Pandas preprocessing."""

    movies_df: pd.DataFrame
    interactions_df: pd.DataFrame
    before_stats: dict[str, Any]
    after_stats: dict[str, Any]
    steps_summary: dict[str, int]


def _normalize_genres(raw_val: Any) -> list[str]:
    if isinstance(raw_val, (list, tuple)):
        items = [str(g).strip().title() for g in raw_val if str(g).strip()]
        return list(dict.fromkeys(items)) or ["Drama"]
    if isinstance(raw_val, str) and raw_val.strip():
        parts = [p.strip().title() for p in raw_val.split(",") if p.strip()]
        return list(dict.fromkeys(parts)) or ["Drama"]
    return ["Drama"]


def _normalize_cast(raw_val: Any) -> list[str]:
    if isinstance(raw_val, (list, tuple)):
        return [str(c).strip() for c in raw_val if str(c).strip()]
    return []


def run_dataframe_preprocessing(
    raw_movies_df: pd.DataFrame,
    raw_interactions_df: pd.DataFrame,
    *,
    reference_year: int = 2026,
) -> DataframePreprocessingResult:
    """Execute 10-step Pandas/NumPy preprocessing pipeline with full audit statistics."""
    before_stats = {
        "movies": inspect_dataframe(raw_movies_df, "raw_movies"),
        "interactions": inspect_dataframe(raw_interactions_df, "raw_interactions"),
    }

    mdf = raw_movies_df.copy()
    idf = raw_interactions_df.copy()

    # 1. Data-type correction & ID validation for movies
    mdf["movie_id"] = pd.to_numeric(mdf["movie_id"], errors="coerce")
    mdf["title"] = mdf["title"].fillna("").astype(str).str.strip()
    invalid_movie_mask = mdf["movie_id"].isna() | (mdf["movie_id"] <= 0) | (mdf["title"] == "")
    invalid_movies_removed = int(invalid_movie_mask.sum())
    mdf = mdf.loc[~invalid_movie_mask].copy()
    mdf["movie_id"] = mdf["movie_id"].astype(int)

    # 2. Duplicate movie removal (keep first valid record per movie_id)
    before_m_dedup = len(mdf)
    mdf = mdf.drop_duplicates(subset=["movie_id"], keep="first").reset_index(drop=True)
    movie_duplicates_removed = int(before_m_dedup - len(mdf))

    # 3. Missing-value detection & imputation + normalization
    missing_imputed = 0
    mdf["release_year"] = pd.to_numeric(mdf["release_year"], errors="coerce")
    missing_years = int(mdf["release_year"].isna().sum())
    missing_imputed += missing_years
    median_year = int(mdf["release_year"].median()) if not mdf["release_year"].dropna().empty else reference_year
    mdf["release_year"] = mdf["release_year"].fillna(median_year).astype(int)

    mdf["runtime_minutes"] = pd.to_numeric(mdf["runtime_minutes"], errors="coerce")
    missing_runtime = int(mdf["runtime_minutes"].isna().sum())
    missing_imputed += missing_runtime
    median_runtime = float(mdf["runtime_minutes"].median()) if not mdf["runtime_minutes"].dropna().empty else 115.0
    mdf["runtime_minutes"] = mdf["runtime_minutes"].fillna(median_runtime)

    mdf["vote_average"] = pd.to_numeric(mdf["vote_average"], errors="coerce")
    missing_votes = int(mdf["vote_average"].isna().sum())
    missing_imputed += missing_votes
    median_vote = float(mdf["vote_average"].median()) if not mdf["vote_average"].dropna().empty else 7.0
    mdf["vote_average"] = mdf["vote_average"].fillna(median_vote)

    mdf["popularity"] = pd.to_numeric(mdf["popularity"], errors="coerce").fillna(50.0)
    mdf["director"] = mdf["director"].fillna("Unknown").astype(str).str.strip().replace("", "Unknown")
    mdf["language"] = mdf["language"].fillna("en").astype(str).str.strip().str.lower().replace("", "en")
    mdf["title_normalized"] = mdf["title"].str.lower().str.replace(r"\s+", " ", regex=True)
    mdf["genres_list"] = mdf["genres"].apply(_normalize_genres)
    mdf["genres_text"] = mdf["genres_list"].apply(lambda gs: "|".join(gs))
    mdf["cast_list"] = mdf["cast"].apply(_normalize_cast)
    mdf["cast_text"] = mdf["cast_list"].apply(lambda cs: "|".join(cs))
    mdf["franchise"] = mdf["franchise"].fillna("").astype(str).str.strip()

    # 4. Outlier detection & clamping (domain bounds + IQR reporting)
    runtime_outliers = int(((mdf["runtime_minutes"] < 40) | (mdf["runtime_minutes"] > 240)).sum())
    vote_outliers = int(((mdf["vote_average"] < 0.0) | (mdf["vote_average"] > 10.0)).sum())
    pop_outliers = int(((mdf["popularity"] < 0.0) | (mdf["popularity"] > 1000.0)).sum())
    outliers_clamped = runtime_outliers + vote_outliers + pop_outliers

    mdf["runtime_minutes"] = np.clip(mdf["runtime_minutes"], 40.0, 240.0)
    mdf["vote_average"] = np.clip(mdf["vote_average"], 0.0, 10.0)
    mdf["popularity"] = np.clip(mdf["popularity"], 0.0, 1000.0)
    mdf["is_released"] = mdf["release_year"] <= reference_year

    # 5. Interaction-event cleaning, ID normalization & consistency checks
    idf["user_id"] = idf["user_id"].fillna("").astype(str).str.strip().str.lower()
    idf["movie_id"] = pd.to_numeric(idf["movie_id"], errors="coerce")
    idf["rating"] = pd.to_numeric(idf["rating"], errors="coerce")
    idf["rewatch_count"] = pd.to_numeric(idf.get("rewatch_count", 0), errors="coerce").fillna(0).astype(int)
    idf["watched"] = idf.get("watched", True).fillna(True).astype(bool)

    valid_movie_ids = set(mdf["movie_id"].tolist())
    invalid_inter_mask = (
        (idf["user_id"] == "")
        | idf["movie_id"].isna()
        | idf["rating"].isna()
        | (~idf["movie_id"].isin(valid_movie_ids))
    )
    invalid_interactions_removed = int(invalid_inter_mask.sum())
    idf = idf.loc[~invalid_inter_mask].copy()
    idf["movie_id"] = idf["movie_id"].astype(int)

    # 6. Timestamp parsing & chronological sorting
    idf["timestamp"] = pd.to_datetime(idf["timestamp"], errors="coerce", utc=True)
    missing_ts = int(idf["timestamp"].isna().sum())
    if missing_ts > 0:
        fallback_ts = pd.Timestamp(f"{reference_year}-01-01T00:00:00Z")
        idf["timestamp"] = idf["timestamp"].fillna(fallback_ts)
    idf["timestamp_order"] = pd.to_numeric(idf.get("timestamp_order", 0), errors="coerce").fillna(0).astype(int)
    idf = idf.sort_values(["timestamp", "timestamp_order", "user_id", "movie_id"]).reset_index(drop=True)

    # 7. Rating validation & normalization (1.0..10.0 -> [0.0, 1.0])
    rating_outliers = int(((idf["rating"] < 1.0) | (idf["rating"] > 10.0)).sum())
    outliers_clamped += rating_outliers
    idf["rating"] = np.clip(idf["rating"], 1.0, 10.0)
    idf["rating_normalized"] = np.round((idf["rating"] - 1.0) / 9.0, 6)
    idf["rewatch_count"] = np.clip(idf["rewatch_count"], 0, 50)

    # 8. Duplicate interaction removal (keep latest interaction per user_id, movie_id)
    before_i_dedup = len(idf)
    idf = idf.drop_duplicates(subset=["user_id", "movie_id"], keep="last").reset_index(drop=True)
    interaction_duplicates_removed = int(before_i_dedup - len(idf))

    after_stats = {
        "movies": inspect_dataframe(mdf, "clean_movies"),
        "interactions": inspect_dataframe(idf, "clean_interactions"),
        "released_movies": int(mdf["is_released"].sum()),
        "unreleased_movies": int((~mdf["is_released"]).sum()),
        "unique_users": int(idf["user_id"].nunique()),
        "unique_interacted_movies": int(idf["movie_id"].nunique()),
        "rating_mean": round(float(idf["rating"].mean()), 4) if len(idf) else 0.0,
        "rating_std": round(float(idf["rating"].std(ddof=0)), 4) if len(idf) else 0.0,
    }

    steps_summary = {
        "invalid_movies_removed": invalid_movies_removed,
        "movie_duplicates_removed": movie_duplicates_removed,
        "missing_values_imputed": missing_imputed,
        "outliers_clamped": outliers_clamped,
        "invalid_interactions_removed": invalid_interactions_removed,
        "interaction_duplicates_removed": interaction_duplicates_removed,
    }

    return DataframePreprocessingResult(
        movies_df=mdf,
        interactions_df=idf,
        before_stats=before_stats,
        after_stats=after_stats,
        steps_summary=steps_summary,
    )
