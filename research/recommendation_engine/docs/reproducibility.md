# Reproducibility & Verification Guide

> **Scope:** Instructions for reproducing all synthetic-data experiments, SVG charts, Markdown reports, and automated tests in `research/recommendation_engine/` without touching CineMate production code.

## 1. Environment

- **Python**: `3.14` (via `research/recommendation_engine/.venv`)
- **Dependencies** (`requirements.txt`): `numpy>=2.0.0`, `pandas>=2.2.0`, `scipy>=1.13.0`, `scikit-learn>=1.5.0`, `pytest>=8.0.0` (no PyTorch/TensorFlow/matplotlib required).

## 2. Reproducing the Full Benchmark

Run from `CineMate/`:

```powershell
.\research\recommendation_engine\.venv\Scripts\python.exe -m research.recommendation_engine.main --movies 120 --users 40 --top-k 10 --seed 42
```

### Generated Artifacts
- **Tabular & JSON metrics**: `experiments/results/model_comparison.csv`, `experiments/results/model_comparison.json`
- **Split & Hybrid tuning metadata**: `experiments/results/experiment_metadata.json`
- **Epoch convergence histories**: `experiments/results/convergence_curves.json`
- **SVG visualizations**: `experiments/charts/ranking_metrics_comparison.svg`, `coverage_vs_diversity.svg`, `rating_error_comparison.svg`, `training_time_comparison.svg`, `convergence_curves.svg`
- **Markdown reports**: `reports/preprocessing_report.md`, `reports/filtering_report.md`, `reports/model_evaluation_report.md`

## 3. Running Automated Tests

```powershell
# From CineMate/
.\research\recommendation_engine\.venv\Scripts\python.exe -m pytest -q research/recommendation_engine/tests
```

The test suite verifies:
- Leak-free preprocessing, k-core filtering, and chronological train/val/test splitting
- Co-rated Pearson and Adjusted Cosine similarities with significance weighting
- All 13 recommendation models (including independent GMF, MLP, NeuMF, Implicit ALS `P = (dense >= 1.0)` preference thresholding, BPR-MF, and FM)
- Deterministic reproducibility across repeated runs with `seed=42`
- Generation of `convergence_curves.json` and all 5 SVG charts
- Legacy stdlib pipeline compatibility (`runner.py`)
