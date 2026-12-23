# Evaluation & Experiment Methodology

## Reproducibility & Leakage Prevention
1. **Deterministic Seed:** All dataset generation, SGD shuffling, negative sampling, and weight initialization use explicit seeds (`seed=42`).
2. **Chronological Splitting (`train_df`, `val_df`, `test_df`):** Per user, interactions are sorted by `(timestamp, timestamp_order, movie_id)`: earliest interactions form `train_df`, second-latest forms `val_df` (used strictly for Hybrid weight tuning), and latest forms `test_df` (untouched held-out benchmark).
3. **Leak-Free Feature & Popularity Fitting:** `MultiLabelBinarizer`, `OneHotEncoder`, and `StandardScaler` in `preprocessing/feature_engineering.py` are fit strictly on movies observed in `train_df`. Popularity priors (`compute_train_popularity_scores`) are computed strictly from `train_rating_matrix` using Bayesian-smoothed rating + `log1p(count)`.
4. **Release Eligibility:** Unreleased movies (`release_year > reference_year`) are excluded from candidate pools at inference and evaluation time.

## Metrics
- **Ranking Quality:** `Precision@K`, `Recall@K`, `F1@K`, `MAP@K`, `NDCG@K`, `HitRate@K`
- **Rating Error:** `RMSE`, `MAE` (computed for explicit rating predictors)
- **Catalog Health:** `Catalog Coverage` (fraction of released catalog recommended) and `Intra-List Diversity` (average pairwise TF-IDF cosine dissimilarity).
