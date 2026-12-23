# RAID Research Recommendation Engine

> **Standalone AI Recommendation-Engine Research Project** — Completely isolated from RAID's (formerly CineMate) production backend, MongoDB Atlas, APIs, and React frontend. All datasets (`data/raw/`, `data/sample/`, `data/processed/`), benchmark metrics (`experiments/results/`), charts (`experiments/charts/`), and reports (`reports/`) are generated strictly from **synthetic research data** (`synthetic_data.py`), not live RAID user records.

## 1. Research Objectives & Problem Statement

Modern movie recommendation platforms must balance **ranking relevance**, **rating accuracy**, **catalog coverage**, **intra-list diversity**, and **cold-start robustness** under sparse user-item interaction matrices. This standalone research subsystem implements and benchmarks **13 distinct recommendation models** across a reproducible, leak-free pipeline:

1. **Data Preprocessing & Cleaning (`preprocessing/dataframe_pipeline.py`):** Schema validation, duplicate removal, missing-value imputation, domain/outlier clamping, ID normalization, and ISO timestamp parsing.
2. **Filtering Strategies (`preprocessing/filtering.py`):** 7 collaborative-filtering data filters (min user/item interactions, iterative k-core pruning, rating threshold, implicit engagement) + 7 content/temporal/post-ranking filters (unreleased-title exclusion, diversity/MMR, seen-item filtering).
3. **Leak-Free Feature Engineering (`preprocessing/feature_engineering.py`):** Chronological per-user `train` / `val` / `test` split, train-only `StandardScaler`, `MultiLabelBinarizer`, `OneHotEncoder`, and SciPy `csr_matrix` explicit/implicit matrices.
4. **13 Recommendation Models (`collaborative_filtering/`, `advanced_models/`, `content_based/`, `hybrid/`):** Traditional neighborhood CF, matrix factorization, pairwise/implicit ranking, factorization machines, pure-NumPy neural CF (GMF, MLP, NeuMF), TF-IDF content filtering, and a validation-tuned Hybrid Engine.
5. **Evaluation & Visualization (`evaluation/`):** Precision@K, Recall@K, F1@K, MAP@K, NDCG@K, HitRate@K, RMSE, MAE, Catalog Coverage, Intra-List Diversity, training time, and epoch convergence curves rendered as vector SVGs.

## 2. System Architecture

```mermaid
flowchart LR
    A["Synthetic Data Generator"] --> B["Preprocessing & Cleaning"]
    B --> C["Collaborative & Content Filtering"]
    C --> D["Chronological Split (Train / Val / Test)"]
    D --> E["Feature Engineering (Train-Only Fit)"]
    E --> F["13 Recommendation Models"]
    F --> G["Val Tuning (Hybrid Weights)"]
    G --> H["Untouched Test Benchmark"]
    H --> I["CSV / JSON / SVG Charts / Reports"]
```

See [architecture.md](docs/architecture.md), [algorithms.md](docs/algorithms.md), [methodology.md](docs/methodology.md), [dataset.md](docs/dataset.md), and [reproducibility.md](docs/reproducibility.md) for full technical details.

## 3. Complete 13-Model Inventory

| # | Model | Module | Paradigm |
|---|---|---|---|
| 1 | Popularity Baseline (Train) | `hybrid/hybrid_engine.py` | Non-personalized popularity prior |
| 2 | User-Based CF (Pearson) | `collaborative_filtering/user_based_cf.py` | Co-rated Pearson + significance weighting |
| 3 | Item-Based CF (Adj. Cosine) | `collaborative_filtering/item_based_cf.py` | Baseline-centred Adjusted Cosine |
| 4 | Truncated SVD | `advanced_models/svd.py` | Low-rank SVD reconstruction |
| 5 | Biased Matrix Factorization | `advanced_models/matrix_factorization.py` | Explicit SGD with user/item biases |
| 6 | Implicit ALS | `advanced_models/implicit_als.py` | Confidence-weighted ALS (`P = dense >= 1.0`) |
| 7 | BPR-MF | `advanced_models/bpr.py` | Pairwise Bayesian Personalized Ranking |
| 8 | Factorization Machine | `advanced_models/factorization_machines.py` | 2-way FM with item side features |
| 9 | Neural CF - GMF (NumPy) | `advanced_models/neural_cf.py` | Generalized Matrix Factorization |
| 10 | Neural CF - MLP (NumPy) | `advanced_models/neural_cf.py` | Multi-Layer Perceptron CF |
| 11 | Neural CF - NeuMF (NumPy) | `advanced_models/neural_cf.py` | Combined GMF + MLP fusion |
| 12 | Content-Based (TF-IDF) | `content_based/tfidf_recommender.py` | Genre/overview/cast/director cosine |
| 13 | Hybrid Engine | `hybrid/hybrid_engine.py` | Validation-tuned weighted blend + cold-start fallback |

## 4. Cold-Start & Hybrid Ranking Strategy

- **New / Sparse Users**: `HybridRecommender` scales collaborative weights by user interaction confidence and shifts weight toward `Content-Based (TF-IDF)` + `Popularity Baseline (Train)` when user history is sparse or absent.
- **Unseen / Unreleased Items**: Unreleased titles (`is_released=False`) are excluded from candidate generation via `unreleased_indices` filtering, while new released items receive non-zero content scores from TF-IDF metadata.

## 5. Actual Synthetic Benchmark Results (`seed=42`, `top_k=10`)

> **Dataset Split:** `train=409`, `val=40` (used strictly for Hybrid weight tuning: best val `NDCG@10 = 0.2840`), `test=40` (untouched held-out evaluation across `33` users with relevant items).

| Model | Precision@10 | Recall@10 | NDCG@10 | HitRate@10 | RMSE | MAE | Coverage | Diversity | Train (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Popularity Baseline (Train) | 0.0091 | 0.0909 | 0.0909 | 0.0909 | — | — | 0.1228 | 0.7996 | 0.45 |
| User-Based CF (Pearson) | 0.0061 | 0.0606 | 0.0239 | 0.0606 | 1.1390 | 0.9541 | 0.6140 | 0.7833 | 1.70 |
| Item-Based CF (Adj. Cosine) | 0.0152 | 0.1515 | 0.0509 | 0.1515 | 1.3318 | 1.1447 | 0.8772 | 0.7657 | 21.51 |
| Truncated SVD | 0.0152 | 0.1515 | 0.0500 | 0.1515 | **0.9281** | **0.8197** | 0.7368 | 0.8352 | 10.82 |
| Biased Matrix Factorization | 0.0121 | 0.1212 | 0.0561 | 0.1212 | 1.0580 | 0.9576 | 0.2719 | 0.8178 | 889.89 |
| Implicit ALS | 0.0061 | 0.0606 | 0.0253 | 0.0606 | — | — | 0.8333 | 0.8027 | 243.96 |
| BPR-MF | 0.0061 | 0.0606 | 0.0253 | 0.0606 | — | — | 0.2982 | **0.8470** | 1623.35 |
| Factorization Machine | 0.0061 | 0.0606 | 0.0191 | 0.0606 | 0.9954 | 0.9037 | 0.2105 | 0.7287 | 1313.14 |
| Neural CF - GMF (NumPy) | 0.0182 | 0.1818 | **0.1088** | 0.1818 | — | — | 0.5877 | 0.7437 | 2903.87 |
| Neural CF - MLP (NumPy) | 0.0152 | 0.1515 | 0.0552 | 0.1515 | — | — | 0.7456 | 0.7622 | 4828.43 |
| Neural CF - NeuMF (NumPy) | 0.0091 | 0.0909 | 0.0541 | 0.0909 | — | — | 0.8070 | 0.7777 | 6105.80 |
| Content-Based (TF-IDF) | **0.0273** | **0.2727** | 0.1067 | **0.2727** | — | — | **0.9912** | 0.3908 | 36.60 |
| Hybrid Engine | 0.0182 | 0.1818 | 0.0790 | 0.1818 | — | — | 0.9561 | 0.4598 | 954.88 |

### Comparative Analysis
- **Ranking Quality**: `Content-Based (TF-IDF)` achieved the highest `Precision@10` (`0.0273`), `Recall@10` (`0.2727`), and `Catalog Coverage` (`0.9912`), while `Neural CF - GMF` achieved the highest `NDCG@10` (`0.1088`).
- **Rating Error**: `Truncated SVD` achieved the lowest explicit rating error (`RMSE 0.9281`, `MAE 0.8197`).
- **Coverage vs. Diversity Trade-Off**: `BPR-MF` produced the highest intra-list diversity (`0.8470`) with lower catalog coverage (`0.2982`), whereas `Hybrid Engine` balanced strong coverage (`0.9561`) and recall (`0.1818`) while lifting diversity (`0.4598` vs. `0.3908` for pure TF-IDF).
- **Convergence**: All 6 iterative SGD models showed monotonic or steady epoch-loss reduction (`Biased MF`: `1.478 -> 0.840` RMSE, `BPR-MF`: `0.689 -> 0.471`, `FM`: `1.476 -> 1.230` RMSE, `GMF`: `0.571 -> 0.433` BCE, `MLP`: `0.576 -> 0.331` BCE, `NeuMF`: `0.573 -> 0.353` BCE).

### Generated Visualizations & Reports
- Charts: [ranking_metrics_comparison.svg](experiments/charts/ranking_metrics_comparison.svg) | [coverage_vs_diversity.svg](experiments/charts/coverage_vs_diversity.svg) | [rating_error_comparison.svg](experiments/charts/rating_error_comparison.svg) | [training_time_comparison.svg](experiments/charts/training_time_comparison.svg) | [convergence_curves.svg](experiments/charts/convergence_curves.svg)
- Reports: [preprocessing_report.md](reports/preprocessing_report.md) | [filtering_report.md](reports/filtering_report.md) | [model_evaluation_report.md](reports/model_evaluation_report.md) | [final_independent_validation.md](reports/final_independent_validation.md) | [project_summary.md](reports/project_summary.md)

## 6. Quickstart

```powershell
# Run full pipeline (from CineMate/)
.\research\recommendation_engine\.venv\Scripts\python.exe -m research.recommendation_engine.main --movies 120 --users 40 --top-k 10 --seed 42

# Run all research tests
.\research\recommendation_engine\.venv\Scripts\python.exe -m pytest -q research/recommendation_engine/tests
```

## 7. Limitations & Future Work

1. **Synthetic Dataset Scale**: With `120` movies and `40` users (`33` evaluated test users), collaborative overlap is sparser than real-world benchmarks (e.g. MovieLens-1M), giving content-based TF-IDF an advantage on top-K recall.
2. **CPU-Only Pure-NumPy Neural CF**: `GMF`, `MLP`, and `NeuMF` use pure-NumPy SGD because PyTorch/TensorFlow are not installed in this environment.
3. **Future Work**: Benchmark against public MovieLens-100K/1M splits and add optional PyTorch GPU mini-batch training for neural models.
