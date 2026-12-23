"""Feature engineering, sparse matrix construction, and leak-free splits (Phase 4)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix, hstack
from sklearn.preprocessing import MultiLabelBinarizer, OneHotEncoder, StandardScaler


@dataclass
class EngineeredFeatures:
    """Leak-free engineered user/item features and sparse interaction matrices."""

    train_df: pd.DataFrame
    val_df: pd.DataFrame
    test_df: pd.DataFrame
    user_to_idx: dict[str, int]
    idx_to_user: dict[int, str]
    movie_to_idx: dict[int, int]
    idx_to_movie: dict[int, int]
    train_rating_matrix: csr_matrix
    train_implicit_matrix: csr_matrix
    item_feature_matrix: csr_matrix
    user_profile_df: pd.DataFrame
    item_profile_df: pd.DataFrame
    genre_classes: tuple[str, ...]
    density: float


def chronological_train_val_test_split(
    interactions_df: pd.DataFrame,
    *,
    min_user_interactions: int = 5,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Per-user chronological split: earliest -> train, second-latest -> val, latest -> test."""
    train_parts: list[pd.DataFrame] = []
    val_parts: list[pd.DataFrame] = []
    test_parts: list[pd.DataFrame] = []

    for _, group in interactions_df.groupby("user_id", sort=True):
        ordered = group.sort_values(["timestamp", "timestamp_order", "movie_id"]).reset_index(drop=True)
        if len(ordered) < min_user_interactions:
            train_parts.append(ordered)
            continue
        train_parts.append(ordered.iloc[:-2])
        val_parts.append(ordered.iloc[-2:-1])
        test_parts.append(ordered.iloc[-1:])

    train_df = pd.concat(train_parts, ignore_index=True) if train_parts else interactions_df.iloc[0:0].copy()
    val_df = pd.concat(val_parts, ignore_index=True) if val_parts else interactions_df.iloc[0:0].copy()
    test_df = pd.concat(test_parts, ignore_index=True) if test_parts else interactions_df.iloc[0:0].copy()
    return train_df, val_df, test_df


def build_feature_pipeline(
    movies_df: pd.DataFrame,
    interactions_df: pd.DataFrame,
    *,
    min_rating_positive: float = 6.5,
) -> EngineeredFeatures:
    """Extract user/item features, sparse matrices, and fit scalers on training split only."""
    train_df, val_df, test_df = chronological_train_val_test_split(interactions_df)

    users = sorted(interactions_df["user_id"].unique().tolist())
    movies = sorted(movies_df["movie_id"].unique().tolist())
    user_to_idx = {u: idx for idx, u in enumerate(users)}
    idx_to_user = {idx: u for u, idx in user_to_idx.items()}
    movie_to_idx = {m: idx for idx, m in enumerate(movies)}
    idx_to_movie = {idx: m for m, idx in movie_to_idx.items()}

    # Build sparse rating and implicit feedback matrices from TRAIN interactions only
    valid_train = train_df[
        train_df["user_id"].isin(user_to_idx) & train_df["movie_id"].isin(movie_to_idx)
    ]
    rows = valid_train["user_id"].map(user_to_idx).to_numpy(dtype=np.int32)
    cols = valid_train["movie_id"].map(movie_to_idx).to_numpy(dtype=np.int32)
    ratings = valid_train["rating"].to_numpy(dtype=np.float32)

    # Implicit confidence signal: binary positive + rewatch boost
    implicit_vals = np.where(
        (valid_train["rating"] >= min_rating_positive) | (valid_train["rewatch_count"] > 0),
        1.0 + 0.5 * valid_train["rewatch_count"].to_numpy(dtype=np.float32),
        0.2,
    ).astype(np.float32)

    shape = (len(users), len(movies))
    train_rating_matrix = csr_matrix((ratings, (rows, cols)), shape=shape)
    train_implicit_matrix = csr_matrix((implicit_vals, (rows, cols)), shape=shape)

    # Item features: fit scalers ONLY on movies observed in training interactions (prevent leakage)
    ordered_movies = movies_df.set_index("movie_id").loc[movies].reset_index()
    train_movie_ids = set(valid_train["movie_id"].unique().tolist())
    train_movie_mask = ordered_movies["movie_id"].isin(train_movie_ids).to_numpy()
    if not train_movie_mask.any():
        train_movie_mask = np.ones(len(ordered_movies), dtype=bool)

    mlb = MultiLabelBinarizer()
    mlb.fit(ordered_movies.loc[train_movie_mask, "genres_list"])
    genre_mat = csr_matrix(mlb.transform(ordered_movies["genres_list"]).astype(np.float32))

    ohe = OneHotEncoder(handle_unknown="ignore", sparse_output=True)
    ohe.fit(ordered_movies.loc[train_movie_mask, ["language", "director"]])
    cat_mat = ohe.transform(ordered_movies[["language", "director"]])

    num_cols = ["release_year", "runtime_minutes", "popularity", "vote_average"]
    scaler = StandardScaler()
    scaler.fit(ordered_movies.loc[train_movie_mask, num_cols])
    num_scaled = scaler.transform(ordered_movies[num_cols]).astype(np.float32)
    num_mat = csr_matrix(num_scaled)

    item_feature_matrix = hstack([genre_mat, cat_mat, num_mat], format="csr")

    # User profile aggregation from TRAIN split only
    if valid_train.empty:
        user_profile_df = pd.DataFrame({"user_id": users, "interaction_count": 0, "mean_rating": 0.0, "rewatch_total": 0})
    else:
        user_profile_df = (
            valid_train.groupby("user_id", as_index=False)
            .agg(
                interaction_count=("movie_id", "count"),
                mean_rating=("rating", "mean"),
                rewatch_total=("rewatch_count", "sum"),
            )
        )
        user_profile_df["mean_rating"] = user_profile_df["mean_rating"].round(4)

    # Item profile aggregation from TRAIN split only
    item_agg = (
        valid_train.groupby("movie_id", as_index=False)
        .agg(train_rating_count=("rating", "count"), train_mean_rating=("rating", "mean"))
        if not valid_train.empty
        else pd.DataFrame(columns=["movie_id", "train_rating_count", "train_mean_rating"])
    )
    item_profile_df = ordered_movies[["movie_id", "title", "release_year", "language", "vote_average", "popularity", "is_released"]].merge(
        item_agg, on="movie_id", how="left"
    )
    item_profile_df["train_rating_count"] = item_profile_df["train_rating_count"].fillna(0).astype(int)
    item_profile_df["train_mean_rating"] = item_profile_df["train_mean_rating"].fillna(ordered_movies["vote_average"]).round(4)

    total_cells = max(1, len(users) * len(movies))
    density = round(float(train_rating_matrix.nnz) / total_cells, 6)

    return EngineeredFeatures(
        train_df=train_df,
        val_df=val_df,
        test_df=test_df,
        user_to_idx=user_to_idx,
        idx_to_user=idx_to_user,
        movie_to_idx=movie_to_idx,
        idx_to_movie=idx_to_movie,
        train_rating_matrix=train_rating_matrix,
        train_implicit_matrix=train_implicit_matrix,
        item_feature_matrix=item_feature_matrix,
        user_profile_df=user_profile_df,
        item_profile_df=item_profile_df,
        genre_classes=tuple(str(c) for c in mlb.classes_),
        density=density,
    )
