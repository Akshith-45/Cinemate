# Architecture — CineMate Research Recommendation Engine

> **Production Isolation:** This subsystem is a standalone research and benchmarking project under `research/recommendation_engine/`. It has zero imports, routes, or database connections to CineMate's production Flask backend, MongoDB Atlas, or React frontend.

## Layered Pipeline Architecture

```text
synthetic_data.py (Synthetic Dirty Movies & Interactions)
        │
        ▼
preprocessing/
  ├── data_loader.py          (Pandas DataFrame loading, schema inspection, CSV export)
  ├── dataframe_pipeline.py   (Cleaning, deduplication, imputation, IQR/domain clamping, timestamps)
  ├── filtering.py            (7 CF filters + 7 content/temporal/post-ranking filters)
  └── feature_engineering.py  (Leak-free sklearn scalers/encoders, SciPy CSR matrices, train/val/test)
        │
        ├──► collaborative_filtering/ (User-Based CF, Item-Based CF, Cosine/Pearson/Adj-Cosine)
        ├──► advanced_models/         (Truncated SVD, Biased MF, Implicit ALS, BPR-MF, FM, NeuMF NumPy)
        └──► content_based/           (TF-IDF Vectorizer + User Preference Profile + Item Similarity)
                │
                ▼
         hybrid/hybrid_engine.py (Min-Max Normalization, Confidence Weighting, Cold-Start Fallback, MMR)
                │
                ▼
         evaluation/ (Precision, Recall, F1, MAP, NDCG, HitRate, RMSE, MAE, Coverage, Diversity)
```

## Preserved Legacy Subsystem
The original stdlib-only prototype (`config.py`, `exceptions.py`, `models.py`, `pipeline/*`, `engine/*`, `runner.py`) is preserved intact for backward compatibility alongside the upgraded Pandas/NumPy/SciPy/scikit-learn research architecture (`main.py`).
