# Model Evaluation & Benchmark Report

> **Experiment Setup:** Synthetic research dataset (`seed=42`, `top_k=10`), chronological per-user train/val/test split, leak-free feature scaling and training-only popularity priors.
> **Split Sizes:** `train=409`, `val=40` (used for Hybrid weight tuning, best val NDCG@K=0.284), `test=40` (untouched held-out benchmark). Selected Hybrid weights: `{'user_cf': 0.1, 'item_cf': 0.1, 'mf': 0.2, 'content': 0.5, 'popularity': 0.1}`.
> *Note:* GMF, MLP, and NeuMF are implemented in pure NumPy (educational CPU-portable mode) because PyTorch/TensorFlow are not installed in this environment.

| Model | Users | Precision@K | Recall@K | F1@K | MAP@K | NDCG@K | HitRate@K | RMSE | MAE | Coverage | Diversity | Train (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Popularity Baseline (Train) | 33 | 0.0091 | 0.0909 | 0.0165 | 0.0909 | 0.0909 | 0.0909 | — | — | 0.1228 | 0.7996 | 0.45 |
| User-Based CF (Pearson) | 33 | 0.0061 | 0.0606 | 0.0110 | 0.0131 | 0.0239 | 0.0606 | 1.1390 | 0.9541 | 0.6140 | 0.7833 | 1.70 |
| Item-Based CF (Adj. Cosine) | 33 | 0.0152 | 0.1515 | 0.0275 | 0.0223 | 0.0509 | 0.1515 | 1.3318 | 1.1447 | 0.8772 | 0.7657 | 21.51 |
| Truncated SVD | 33 | 0.0152 | 0.1515 | 0.0275 | 0.0213 | 0.0500 | 0.1515 | 0.9281 | 0.8197 | 0.7368 | 0.8352 | 10.82 |
| Biased Matrix Factorization | 33 | 0.0121 | 0.1212 | 0.0220 | 0.0356 | 0.0561 | 0.1212 | 1.0580 | 0.9576 | 0.2719 | 0.8178 | 889.89 |
| Implicit ALS | 33 | 0.0061 | 0.0606 | 0.0110 | 0.0144 | 0.0253 | 0.0606 | — | — | 0.8333 | 0.8027 | 243.96 |
| BPR-MF | 33 | 0.0061 | 0.0606 | 0.0110 | 0.0144 | 0.0253 | 0.0606 | — | — | 0.2982 | 0.8470 | 1623.35 |
| Factorization Machine | 33 | 0.0061 | 0.0606 | 0.0110 | 0.0076 | 0.0191 | 0.0606 | 0.9954 | 0.9037 | 0.2105 | 0.7287 | 1313.14 |
| Neural CF - GMF (NumPy) | 33 | 0.0182 | 0.1818 | 0.0331 | 0.0875 | 0.1088 | 0.1818 | — | — | 0.5877 | 0.7437 | 2903.87 |
| Neural CF - MLP (NumPy) | 33 | 0.0152 | 0.1515 | 0.0275 | 0.0268 | 0.0552 | 0.1515 | — | — | 0.7456 | 0.7622 | 4828.43 |
| Neural CF - NeuMF (NumPy) | 33 | 0.0091 | 0.0909 | 0.0165 | 0.0429 | 0.0541 | 0.0909 | — | — | 0.8070 | 0.7777 | 6105.80 |
| Content-Based (TF-IDF) | 33 | 0.0273 | 0.2727 | 0.0496 | 0.0584 | 0.1067 | 0.2727 | — | — | 0.9912 | 0.3908 | 36.60 |
| Hybrid Engine | 33 | 0.0182 | 0.1818 | 0.0331 | 0.0502 | 0.0790 | 0.1818 | — | — | 0.9561 | 0.4598 | 954.88 |

## Visualizations (Generated from Execution Outputs)

### Ranking Metrics (Precision@K, Recall@K, NDCG@K)
![Ranking Metrics Comparison](../experiments/charts/ranking_metrics_comparison.svg)

### Catalog Coverage vs. Intra-List Diversity
![Coverage vs Diversity](../experiments/charts/coverage_vs_diversity.svg)

### Explicit Rating Prediction Error (RMSE & MAE)
![Rating Error Comparison](../experiments/charts/rating_error_comparison.svg)

### Training Time Comparison
![Training Time Comparison](../experiments/charts/training_time_comparison.svg)

### Training Loss Convergence Curves
![Convergence Curves](../experiments/charts/convergence_curves.svg)
