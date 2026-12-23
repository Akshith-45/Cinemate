# Final Independent Validation Report — `research/recommendation_engine`

> **Audit Scope:** Read-only code inspection, mathematical verification, convergence profiling, and multi-run reproducibility testing of `research/recommendation_engine/`. Zero production CineMate files were inspected for modification or changed.

---

## 1. Verified Corrections (Section A)

| Area | Status | Evidence & Notes |
|---|---|---|
| Co-rated Pearson & Adjusted Cosine | **VERIFIED** | `_corated_centered_similarity` in `collaborative_filtering/similarity.py` computes `co_sq_a = sq @ mask_f.T` and `co_sq_b = mask_f @ sq.T`, restricting denominators strictly to co-rated pairs and returning `0.0` when `overlap < min_overlap` or `denom <= 1e-12`. |
| Significance Weighting | **VERIFIED** | `sim = sim * np.minimum(overlap / float(significance_threshold), 1.0)` verified both in code and numerically (`1.0 -> 0.5` for overlap 2 with threshold 4). |
| Baseline-Centred Item-CF | **VERIFIED** | `ItemBasedCF` in `collaborative_filtering/item_based_cf.py` fits regularized `global_mean`, `user_biases`, and `item_biases` (`+ 5.0` damping) and predicts `baselines + (pos_sim @ residuals) / denom`, reducing test RMSE from `1.6668` to `1.3318`. |
| Independent GMF, MLP, NeuMF | **VERIFIED** | `GMFRecommender`, `MLPRecommender`, and `NeuMFRecommender` in `advanced_models/neural_cf.py` are separate classes with distinct forward passes, independent `.fit()` / `.predict_user_scores()` / `.recommend()`, and distinct score vectors. |
| Train-Only Popularity Calculation | **VERIFIED** | `compute_train_popularity_scores(train_rating_matrix)` in `hybrid/hybrid_engine.py` uses only `train_rating_matrix` (Bayesian-smoothed rating + `log1p(count)`), invariant to `movies_df` metadata changes. |
| Validation-Only Hybrid Weight Selection | **VERIFIED** | `_select_hybrid_weights_on_validation` in `evaluation/model_comparison.py` evaluates 4 `HybridWeights` presets strictly on `val_df` (`40` rows) before final evaluation. |
| Untouched Test-Set Evaluation | **VERIFIED** | Final benchmark loops strictly over `features.test_df` (`40` rows), excluding `train_df` + `val_df` seen items and unreleased movies. |
| Hybrid Score Normalization & Cumulative Time | **VERIFIED** | `_minmax` handles constant (`0.5`) and zero (`0.0`) ranges; `Hybrid Engine` reports cumulative component fit time + wrapper init (`395.72 ms` in latest run, no longer `0.0 ms`). |

---

### 2. Mathematical Correctness Findings
- **Co-Rated CF & Metrics:** **VERIFIED.** Hand-verified small 3x3 matrix (`Pearson = 1.0`, `0.0` on disjoint users, `Adj. Cosine = -1.0`), and hand-verified `precision_at_k`, `recall_at_k`, `f1_at_k`, `map_at_k`, `ndcg_at_k`, `hit_rate_at_k`, `rmse`, and `mae` in `tests/test_full_research_suite.py`.
- **Implicit ALS Binary Preference Bug:** **PARTIALLY VERIFIED (Weakness Found).** In `preprocessing/feature_engineering.py`, interactions with `rating < 6.5` and `rewatch_count == 0` are encoded as `0.2` in `train_implicit_matrix`. However, `ImplicitALSRecommender.fit` (`advanced_models/implicit_als.py`) sets `P = (dense > 0.0).astype(np.float64)`, which treats `0.2` (negative explicit ratings) as `P = 1.0` (positive preference).
- **BPR-MF Objective:** **VERIFIED.** Pairwise logistic loss gradient `1 / (1 + exp(x_uij))` and L2 updates on `(u, i, j)` triplets in `advanced_models/bpr.py` are mathematically sound.

---

### 3. Evaluation Methodology Findings
- **Leak-Free Splits & Exclusions:** **VERIFIED.** `train_df` (`409`), `val_df` (`40`), and `test_df` (`40`) are strictly disjoint per user; `MultiLabelBinarizer`, `OneHotEncoder`, and `StandardScaler` fit only on `train_movie_mask`.
- **Metric Stability (1 Held-Out Item / User):** **PARTIALLY VERIFIED (Limitation).** Holding out `1` item per user in `val_df` and `1` item per user in `test_df` (with `33` evaluated users having `rating >= 6.0` in `test_df`) makes per-user `Recall@10` and `HitRate@10` binary (`0.0` or `1.0`), increasing variance across small hyperparameter changes.
- **Sample Size (`33` Evaluated Users):** **PARTIALLY VERIFIED (Limitation).** `33` users on a `120`-movie synthetic catalog is sufficient for unit/pipeline verification and smoke benchmarking, but too small for statistically significant model-ranking claims on real-world data.
- **Validation Overfitting Risk:** **PARTIALLY VERIFIED.** Selecting among 4 `HybridWeights` presets on `40` single-item validation rows (`best_val_ndcg_at_k = 0.284`) picks `content=0.5`, which is reasonable, though a larger validation fold (or 2+ held-out items) would reduce selection noise.

---

### 4. Model-Specific Weaknesses
- **GMF / MLP / NeuMF Convergence:** **NOT VERIFIED for full convergence (Weakness Found).** Empirical BCE loss progression over 12 epochs:
  - `GMF`: `0.695798 -> 0.695907`
  - `MLP`: `0.695144 -> 0.694941`
  - `NeuMF`: `0.695433 -> 0.694009`
  - *(Compare `BiasedMatrixFactorization` RMSE: `1.477729 -> 0.840496`.)*
  - **Root causes:** (1) `_sample_bce_pairs` in `advanced_models/neural_cf.py` samples 1:1 negatives **once before the epoch loop** (static negatives) instead of resampling per epoch (`4:1` ratio); (2) small `N(0, 0.1)` embedding initialization with `lr=0.02` over only `12` epochs yields tiny gradients, keeping predictions near `0.5` (`BCE ≈ ln(2) = 0.6931`).
- **Why Content-Based (TF-IDF) Outperforms Hybrid on `test_df` (`0.1067` vs `0.0790` NDCG@10):**
  - On this sparse synthetic dataset (`120` movies, `40` users, `0.091` k-core density), `synthetic_data.py` assigns users strong genre-cluster affinities, giving `TF-IDF` high test-set precision (`0.0273`, `Recall@10=0.2727`).
  - Meanwhile, the CF/MF components (`User-CF NDCG=0.0239`, `Item-CF NDCG=0.0509`, `Biased MF NDCG=0.0561`) have weaker ranking accuracy on sparse data; blending them with `content=0.5` dilutes `TF-IDF`'s ranking score while improving diversity (`0.4598` vs `0.3908`).

---

### 5. Reproducibility Findings
- **Two-Run Exact Comparison (`seed=42`):** **VERIFIED.** Running `run_full_research_workflow(write_outputs=False)` twice in succession produced `REPRODUCIBILITY_DIFFS: []` — **zero differences** across all 13 models and all 12 quality/ranking/error metrics. Only wall-clock `train_time_ms` varies as expected.

---

### 6. Issues Requiring Correction (Pending Approval)
1. **Fix `ImplicitALSRecommender` Preference Threshold:** Use `P = (dense >= 1.0)` (or adjust `feature_engineering.py` implicit matrix) so low explicit ratings encoded as `0.2` are not treated as positive preferences (`P=1.0`).
2. **Improve `GMF` / `MLP` / `NeuMF` Training Convergence:** Resample negatives each epoch (`3`–`4` negatives per positive) and tune `lr` / `n_epochs` so BCE loss decreases meaningfully below `0.6931`.
3. **(Optional) Multi-Item Holdout for Stability:** Consider holding out 2 items in `test_df` for users with `>= 7` interactions to reduce binary `Recall@K`/`HitRate@K` variance.

---

### 7. Final Readiness Assessment
- **Engineering & Isolation:** **VERIFIED** — Cleanly modular, 11/11 tests pass, bit-for-bit reproducible, zero CineMate production impact.
- **Research Rigor:** **PARTIALLY VERIFIED** — Evaluation splits, CF math, and reporting are sound, but `ImplicitALS` preference thresholding and `GMF`/`MLP`/`NeuMF` BCE convergence should be corrected before treating neural/implicit benchmarks as converged.
