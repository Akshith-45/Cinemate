"""Reusable collaborative and content/business data filtering modules (Phase 3)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd


FILTER_CATALOG: dict[str, dict[str, str]] = {
    "min_user_interactions": {
        "purpose": "Retain users with at least N interactions so collaborative similarity has reliable overlap.",
        "tradeoff": "Reduces cold-start noise and matrix sparsity, but excludes very new users from CF.",
    },
    "min_item_interactions": {
        "purpose": "Retain items rated by at least M users to prevent spurious item-item correlations.",
        "tradeoff": "Improves CF stability, but suppresses long-tail/niche movies.",
    },
    "user_based": {
        "purpose": "Select interactions belonging to a target user cohort or active user subset.",
        "tradeoff": "Focuses computation on relevant neighbourhoods at the cost of global context.",
    },
    "item_based": {
        "purpose": "Restrict interactions to released or catalog-eligible target items.",
        "tradeoff": "Prevents unreleased/invalid items from leaking into similarity matrices.",
    },
    "sparse_interaction": {
        "purpose": "Iteratively prune both low-activity users and low-support items (k-core filtering).",
        "tradeoff": "Dramatically increases matrix density, but shrinks catalog coverage.",
    },
    "rating_threshold": {
        "purpose": "Keep only positive explicit feedback (rating >= threshold) for co-occurrence/BPR.",
        "tradeoff": "Captures true preference signals, but discards negative-taste information.",
    },
    "implicit_interaction": {
        "purpose": "Filter by implicit engagement (watched or rewatch_count >= min_rewatches).",
        "tradeoff": "Broadens signal volume when explicit ratings are scarce, though watch != liking.",
    },
    "popularity": {
        "purpose": "Keep items meeting minimum popularity/vote support for reliable priors.",
        "tradeoff": "Boosts mainstream reliability, but risks popularity bias.",
    },
    "temporal_recency": {
        "purpose": "Filter movies/interactions within a recency window to capture current taste.",
        "tradeoff": "Adapts to taste drift, but forgets classic/evergreen preferences.",
    },
    "genre": {
        "purpose": "Restrict candidate movies to one or more target genres.",
        "tradeoff": "High topical precision, but lowers cross-genre serendipity.",
    },
    "language": {
        "purpose": "Restrict candidate movies to preferred audio/original languages.",
        "tradeoff": "Matches regional accessibility, but excludes foreign-language discoveries.",
    },
    "content_candidate": {
        "purpose": "Pre-filter candidates sharing genres, director, or franchise with user seeds.",
        "tradeoff": "Fast candidate generation, but narrows exploration.",
    },
    "duplicate_removal": {
        "purpose": "Deduplicate ranked recommendation lists by movie_id preserving highest rank.",
        "tradeoff": "Zero downside; required invariant for clean Top-N presentation.",
    },
    "already_interacted_exclusion": {
        "purpose": "Exclude movies the user has already watched/rated unless rewatches are desired.",
        "tradeoff": "Maximizes discovery novelty, though hides comfort-rewatch titles.",
    },
}


@dataclass(frozen=True)
class FilteringAudit:
    """Audit summary of rows before and after collaborative filtering."""

    initial_interactions: int
    after_rating_threshold: int
    after_implicit_filter: int
    after_sparse_kcore: int
    final_density: float


# --- Collaborative-Filtering Data Filters ---

def filter_min_user_interactions(interactions_df: pd.DataFrame, *, min_interactions: int = 3) -> pd.DataFrame:
    counts = interactions_df["user_id"].value_counts()
    keep_users = counts[counts >= min_interactions].index
    return interactions_df[interactions_df["user_id"].isin(keep_users)].copy()


def filter_min_item_interactions(interactions_df: pd.DataFrame, *, min_interactions: int = 3) -> pd.DataFrame:
    counts = interactions_df["movie_id"].value_counts()
    keep_items = counts[counts >= min_interactions].index
    return interactions_df[interactions_df["movie_id"].isin(keep_items)].copy()


def filter_user_based(interactions_df: pd.DataFrame, *, user_ids: set[str] | list[str]) -> pd.DataFrame:
    allowed = {str(u).strip().lower() for u in user_ids}
    return interactions_df[interactions_df["user_id"].isin(allowed)].copy()


def filter_item_based(
    interactions_df: pd.DataFrame,
    movies_df: pd.DataFrame,
    *,
    released_only: bool = True,
) -> pd.DataFrame:
    eligible = movies_df[movies_df["is_released"]] if released_only else movies_df
    allowed_ids = set(eligible["movie_id"].tolist())
    return interactions_df[interactions_df["movie_id"].isin(allowed_ids)].copy()


def filter_sparse_interactions(
    interactions_df: pd.DataFrame,
    *,
    min_user_interactions: int = 3,
    min_item_interactions: int = 3,
    max_iters: int = 5,
) -> pd.DataFrame:
    """Iterative k-core pruning to remove sparse users and items together."""
    df = interactions_df.copy()
    for _ in range(max_iters):
        prev_len = len(df)
        df = filter_min_user_interactions(df, min_interactions=min_user_interactions)
        df = filter_min_item_interactions(df, min_interactions=min_item_interactions)
        if len(df) == prev_len or df.empty:
            break
    return df.reset_index(drop=True)


def filter_rating_threshold(interactions_df: pd.DataFrame, *, min_rating: float = 6.5) -> pd.DataFrame:
    return interactions_df[interactions_df["rating"] >= min_rating].copy()


def filter_implicit_interactions(
    interactions_df: pd.DataFrame,
    *,
    require_watched: bool = True,
    min_rewatches: int = 0,
) -> pd.DataFrame:
    mask = interactions_df["rewatch_count"] >= min_rewatches
    if require_watched and "watched" in interactions_df.columns:
        mask = mask & interactions_df["watched"].astype(bool)
    return interactions_df[mask].copy()


def apply_all_collaborative_filters(
    interactions_df: pd.DataFrame,
    movies_df: pd.DataFrame,
    *,
    min_rating: float = 6.0,
    min_user_interactions: int = 3,
    min_item_interactions: int = 2,
) -> tuple[pd.DataFrame, FilteringAudit]:
    """Run collaborative-filtering pruning pipeline and return audit metrics."""
    initial_n = len(interactions_df)
    step_item = filter_item_based(interactions_df, movies_df, released_only=True)
    step_rating = filter_rating_threshold(step_item, min_rating=min_rating)
    step_implicit = filter_implicit_interactions(step_rating, require_watched=True, min_rewatches=0)
    step_kcore = filter_sparse_interactions(
        step_implicit,
        min_user_interactions=min_user_interactions,
        min_item_interactions=min_item_interactions,
    )
    n_u = max(1, int(step_kcore["user_id"].nunique()))
    n_i = max(1, int(step_kcore["movie_id"].nunique()))
    density = round(len(step_kcore) / (n_u * n_i), 6) if len(step_kcore) else 0.0
    return step_kcore, FilteringAudit(
        initial_interactions=initial_n,
        after_rating_threshold=len(step_rating),
        after_implicit_filter=len(step_implicit),
        after_sparse_kcore=len(step_kcore),
        final_density=density,
    )


# --- Content, Popularity, Temporal & Post-Ranking Filters ---

def filter_popularity(movies_df: pd.DataFrame, *, min_popularity: float = 25.0) -> pd.DataFrame:
    return movies_df[movies_df["popularity"] >= min_popularity].copy()


def filter_temporal_recency(movies_df: pd.DataFrame, *, min_year: int = 2010, max_year: int = 2026) -> pd.DataFrame:
    return movies_df[(movies_df["release_year"] >= min_year) & (movies_df["release_year"] <= max_year)].copy()


def filter_by_genre(movies_df: pd.DataFrame, *, allowed_genres: set[str] | list[str]) -> pd.DataFrame:
    targets = {g.strip().lower() for g in allowed_genres if g.strip()}
    if not targets:
        return movies_df.copy()
    mask = movies_df["genres_list"].apply(lambda gs: any(g.lower() in targets for g in gs))
    return movies_df[mask].copy()


def filter_by_language(movies_df: pd.DataFrame, *, languages: set[str] | list[str]) -> pd.DataFrame:
    targets = {lang.strip().lower() for lang in languages if lang.strip()}
    if not targets:
        return movies_df.copy()
    return movies_df[movies_df["language"].str.lower().isin(targets)].copy()


def filter_content_candidates(
    movies_df: pd.DataFrame,
    *,
    seed_genres: set[str],
    seed_directors: set[str] | None = None,
) -> pd.DataFrame:
    targets = {g.lower() for g in seed_genres}
    dirs = {d.lower() for d in (seed_directors or set())}
    mask = movies_df["genres_list"].apply(lambda gs: any(g.lower() in targets for g in gs))
    if dirs:
        mask = mask | movies_df["director"].str.lower().isin(dirs)
    return movies_df[mask].copy()


def remove_duplicate_recommendations(movie_ids: list[int]) -> list[int]:
    return list(dict.fromkeys(int(mid) for mid in movie_ids))


def exclude_already_interacted(candidate_ids: list[int], seen_movie_ids: set[int]) -> list[int]:
    return [int(mid) for mid in candidate_ids if int(mid) not in seen_movie_ids]
