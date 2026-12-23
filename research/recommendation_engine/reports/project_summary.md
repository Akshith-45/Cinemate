# Project Summary — CineMate Research Recommendation Engine

> **Standalone Research & Benchmarking Subsystem** — Independent from CineMate's production backend, MongoDB Atlas, APIs, and React frontend. Uses synthetic dirty datasets (`120` movies, `40` users) to demonstrate end-to-end data engineering, algorithm design, and offline evaluation.

## Delivered Capabilities
1. **Preprocessing (`preprocessing/`):** Pandas/NumPy ingestion, schema validation, duplicate removal, median imputation, domain/outlier clamping, ID normalization, UTC timestamp parsing, and rating normalization (`124 -> 120` movies, `492 -> 489` interactions).
2. **Filtering (`preprocessing/filtering.py`):** 7 collaborative-filtering data filters (including iterative k-core sparse pruning `489 -> 357`, density `0.091071`) + 7 content/temporal/post-ranking filters.
3. **Feature Engineering (`preprocessing/feature_engineering.py`):** Leak-free `MultiLabelBinarizer`, `OneHotEncoder`, `StandardScaler` fit strictly on training items, SciPy `csr_matrix` rating and implicit feedback matrices, and chronological per-user `train` (`409`) / `val` (`40`) / `test` (`40`) splits.
4. **Models Implemented & Benchmarked (13 Total):**
   - Popularity Baseline (Train-only Bayesian-smoothed prior)
   - User-Based CF (Co-rated Pearson + significance weighting)
   - Item-Based CF (Co-rated Adjusted Cosine + baseline-centred prediction)
   - Truncated SVD (`scipy.sparse.linalg.svds`, best `RMSE=0.9281`, `MAE=0.8197`)
   - Biased Matrix Factorization (SGD)
   - Implicit ALS (`P = (dense >= 1.0)` preference threshold + confidence `1 + alpha * r`)
   - BPR-MF (Pairwise triplet SGD)
   - Factorization Machine (2-way SGD over user/item/content features)
   - Neural CF: `GMFRecommender`, `MLPRecommender`, `NeuMFRecommender` (pure-NumPy BCE SGD with per-epoch 3:1 negative resampling)
   - Content-Based TF-IDF (`TfidfVectorizer` + user preference profile)
   - Hybrid Engine (validation-tuned weights, confidence-aware cold-start fallback, MMR diversity reranking)
5. **Verification:** `12/12` automated tests pass (`pytest -q research/recommendation_engine/tests`), bit-for-bit reproducible (`REPRODUCIBILITY_DIFFS: []`).
