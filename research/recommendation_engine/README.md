# CineMate Research Recommendation Engine

> **Standalone Research & Benchmarking Subsystem** — Completely isolated from CineMate's production backend, MongoDB Atlas, APIs, and React frontend. All datasets (`data/raw/`, `data/sample/`, `data/processed/`) and benchmark reports (`reports/`, `experiments/results/`) are generated from synthetic research data (`synthetic_data.py`), not live CineMate user records.

## Objectives
Demonstrate a complete, reproducible end-to-end AI recommendation-engine workflow:
1. **Data Preprocessing (`preprocessing/dataframe_pipeline.py`):** Pandas/NumPy loading, schema inspection, missing-value imputation, duplicate removal, dtype correction, domain/outlier clamping, ID normalization, ISO timestamp parsing, and rating normalization.
2. **Data Filtering (`preprocessing/filtering.py`):** 7 collaborative-filtering data filters (min user/item interactions, user/item-based, iterative k-core sparse pruning, rating threshold, implicit feedback) + 7 content/temporal/post-ranking filters.
3. **Feature Engineering (`preprocessing/feature_engineering.py`):** Leak-free `MultiLabelBinarizer`, `OneHotEncoder`, `StandardScaler`, SciPy `csr_matrix` user-item rating & implicit matrices, and chronological train/val/test splitting.
4. **Traditional & Advanced Models (`collaborative_filtering/`, `advanced_models/`, `content_based/`, `hybrid/`):** User-Based CF, Item-Based CF, Truncated SVD, Biased MF (SGD), Implicit ALS, BPR-MF, 2-Way Factorization Machine, Neural CF (GMF + MLP + NeuMF in pure NumPy), TF-IDF Content Recommender, and Confidence-Aware MMR Hybrid Engine.
5. **Evaluation & Reporting (`evaluation/`):** Precision@K, Recall@K, F1@K, MAP@K, NDCG@K, HitRate@K, RMSE, MAE, Catalog Coverage, and Intra-List Diversity.

## Quickstart & Execution Commands

```powershell
# From CineMate/
.\research\recommendation_engine\.venv\Scripts\python.exe -m research.recommendation_engine.main --movies 120 --users 40 --top-k 10 --seed 42

# Run all automated research tests
.\research\recommendation_engine\.venv\Scripts\python.exe -m pytest -q research/recommendation_engine/tests

# Legacy stdlib pipeline (preserved)
.\research\recommendation_engine\.venv\Scripts\python.exe -m research.recommendation_engine.runner
```

## Actual Measured Experiment Results (`seed=42`, `top_k=10`, Untouched Test Split: 33 Evaluated Users)

> `train=409`, `val=40` (used for Hybrid weight tuning), `test=40` (untouched held-out evaluation).

| Model | Precision@10 | Recall@10 | NDCG@10 | HitRate@10 | RMSE | MAE | Coverage | Diversity |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Popularity Baseline (Train) | 0.0091 | 0.0909 | 0.0909 | 0.0909 | — | — | 0.1228 | 0.7996 |
| User-Based CF (Pearson) | 0.0061 | 0.0606 | 0.0239 | 0.0606 | 1.1390 | 0.9541 | 0.6140 | 0.7833 |
| Item-Based CF (Adj. Cosine) | 0.0152 | 0.1515 | 0.0509 | 0.1515 | 1.3318 | 1.1447 | 0.8772 | 0.7657 |
| Truncated SVD | 0.0152 | 0.1515 | 0.0500 | 0.1515 | **0.9281** | **0.8197** | 0.7368 | 0.8352 |
| Biased Matrix Factorization | 0.0121 | 0.1212 | 0.0561 | 0.1212 | 1.0580 | 0.9576 | 0.2719 | 0.8178 |
| Implicit ALS | 0.0061 | 0.0606 | 0.0253 | 0.0606 | — | — | 0.8333 | 0.8027 |
| BPR-MF | 0.0061 | 0.0606 | 0.0253 | 0.0606 | — | — | 0.2982 | **0.8470** |
| Factorization Machine | 0.0061 | 0.0606 | 0.0191 | 0.0606 | 0.9954 | 0.9037 | 0.2105 | 0.7287 |
| Neural CF - GMF (NumPy) | 0.0182 | 0.1818 | **0.1088** | 0.1818 | — | — | 0.5877 | 0.7437 |
| Neural CF - MLP (NumPy) | 0.0152 | 0.1515 | 0.0552 | 0.1515 | — | — | 0.7456 | 0.7622 |
| Neural CF - NeuMF (NumPy) | 0.0091 | 0.0909 | 0.0541 | 0.0909 | — | — | 0.8070 | 0.7777 |
| Content-Based (TF-IDF) | **0.0273** | **0.2727** | 0.1067 | **0.2727** | — | — | **0.9912** | 0.3908 |
| Hybrid Engine | 0.0182 | 0.1818 | 0.0790 | 0.1818 | — | — | 0.9561 | 0.4598 |

*Generated reports:* [preprocessing_report.md](reports/preprocessing_report.md), [filtering_report.md](reports/filtering_report.md), [model_evaluation_report.md](reports/model_evaluation_report.md).
*Architecture & math:* [architecture.md](docs/architecture.md), [algorithms.md](docs/algorithms.md), [methodology.md](docs/methodology.md).

## Current Issues
1. **Synthetic Dataset Scale:** On a 120-movie / 40-user synthetic dataset, collaborative-filtering overlap is sparser than real-world MovieLens-1M data, giving TF-IDF content matching a structural advantage on ranking metrics while NeuMF/BPR underfit relative to larger datasets.
2. **CPU-Only NumPy NeuMF:** PyTorch/TensorFlow are not installed in this environment, so `NeuralCFRecommender` uses a pure-NumPy SGD loop suitable for small/medium research datasets rather than GPU-batched training.

## Future Enhancements
1. Benchmark on public MovieLens 100K / 1M datasets under `data/raw/` for larger-scale collaborative signal density.
2. Add optional PyTorch GPU/mini-batch DataLoader backend for `NeuralCFRecommender` and hyperparameter grid-search configs under `experiments/configurations/`.
