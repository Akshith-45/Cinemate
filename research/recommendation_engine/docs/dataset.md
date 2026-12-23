# Synthetic Research Dataset Documentation

> **Important:** All datasets in `research/recommendation_engine/data/` are **100% synthetic** and generated deterministically by `synthetic_data.py` and `preprocessing/data_loader.py`. They do **not** contain any real CineMate user data, production MongoDB records, or TMDB API exports.

## 1. Dataset Generation & Files

| File | Description |
|---|---|
| `data/raw/synthetic_movies_raw.csv` | Raw synthetic movie catalog (including intentional duplicates, missing values, and outliers for cleaning verification) |
| `data/raw/synthetic_interactions_raw.csv` | Raw synthetic user-movie interactions (explicit ratings, watch/watchlist/like flags, ISO timestamps) |
| `data/processed/synthetic_movies_clean.csv` | Cleaned, deduplicated, imputed, and clamped movie catalog (`119` movies for `seed=42`, `120` raw) |
| `data/processed/synthetic_interactions_clean.csv` | Cleaned interactions (`489` valid rows after removing `2` invalid and `1` duplicate interaction) |
| `data/sample/sample_movies.csv` | Compact sample slice for quick inspection |
| `data/sample/sample_interactions.csv` | Compact interaction sample slice |

## 2. Schema

### Movies (`movies_df`)
- `movie_id` (int): Unique synthetic movie identifier
- `title` (str): Synthetic title
- `genres` (list[str] / pipe-delimited in CSV): Multi-label genre tags (used for `MultiLabelBinarizer` & TF-IDF)
- `overview` (str): Synthetic plot synopsis
- `cast` (list[str]), `director` (str): Synthetic credits for content similarity
- `release_year` (int), `runtime_minutes` (float), `vote_average` (float), `popularity` (float), `is_released` (bool)

### Interactions (`interactions_df`)
- `user_id` (str): Synthetic user ID (`u_001` .. `u_040`)
- `movie_id` (int): Target movie ID
- `rating` (float): Explicit rating on `[1.0, 10.0]` scale (relevance threshold `>= 6.0` for positive test ground truth)
- `watched` (bool), `in_watchlist` (bool), `liked` (bool)
- `implicit_score` (float): Weighted engagement signal (`1.0` for strong positive/watched, `0.2` for weak watchlist-only signal)
- `timestamp` (ISO-8601 UTC): Used for chronological per-user train/validation/test splitting

## 3. Chronological Split & Sparsity (`seed=42`)

- **Total clean interactions**: `489` across `40` users and `119` movies (`114` released, `5` unreleased)
- **Split sizes**: `train = 409`, `val = 40`, `test = 40` (`33` users with released relevant test items `rating >= 6.0`)
- **Filtered CF density (`min_user >= 3`, `min_item >= 2`)**: `0.091071` (`357` retained interactions)
