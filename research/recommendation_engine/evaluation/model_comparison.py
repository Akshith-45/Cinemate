"""Reproducible multi-model training, validation tuning, and test benchmarking."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from research.recommendation_engine.advanced_models import (
    BPRRecommender,
    BiasedMatrixFactorization,
    FactorizationMachineRecommender,
    GMFRecommender,
    ImplicitALSRecommender,
    MLPRecommender,
    NeuMFRecommender,
    TruncatedSVDRecommender,
)
from research.recommendation_engine.collaborative_filtering import ItemBasedCF, UserBasedCF
from research.recommendation_engine.content_based import TfidfContentRecommender
from research.recommendation_engine.evaluation.metrics import (
    catalog_coverage,
    f1_at_k,
    hit_rate_at_k,
    intra_list_diversity,
    mae,
    map_at_k,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
    rmse,
)
from research.recommendation_engine.hybrid import HybridRecommender, HybridWeights
from research.recommendation_engine.hybrid.hybrid_engine import compute_train_popularity_scores
from research.recommendation_engine.preprocessing.feature_engineering import EngineeredFeatures


def _select_hybrid_weights_on_validation(
    *,
    user_cf: UserBasedCF,
    item_cf: ItemBasedCF,
    mf_model: BiasedMatrixFactorization,
    content_model: TfidfContentRecommender,
    features: EngineeredFeatures,
    ordered_movies: pd.DataFrame,
    released_indices: set[int],
    unreleased_indices: set[int],
    top_k: int,
) -> tuple[HybridWeights, float]:
    """Tune HybridWeights strictly on val_df (never touching test_df)."""
    candidates = [
        HybridWeights(user_cf=0.20, item_cf=0.20, mf=0.25, content=0.25, popularity=0.10),
        HybridWeights(user_cf=0.10, item_cf=0.10, mf=0.20, content=0.50, popularity=0.10),
        HybridWeights(user_cf=0.15, item_cf=0.15, mf=0.20, content=0.40, popularity=0.10),
        HybridWeights(user_cf=0.25, item_cf=0.25, mf=0.25, content=0.15, popularity=0.10),
    ]
    u2i = features.user_to_idx
    m2i = features.movie_to_idx
    i2m = features.idx_to_movie
    train_by_user = {uid: grp for uid, grp in features.train_df.groupby("user_id")}
    val_by_user = {uid: grp for uid, grp in features.val_df.groupby("user_id")}

    best_w = candidates[0]
    best_ndcg = -1.0

    for w in candidates:
        engine = HybridRecommender(
            user_cf=user_cf,
            item_cf=item_cf,
            mf_model=mf_model,
            content_model=content_model,
            train_rating_matrix=features.train_rating_matrix,
            movies_df=ordered_movies,
            movie_to_idx=m2i,
            idx_to_movie=i2m,
            weights=w,
        )
        ndcgs: list[float] = []
        for uid, val_grp in sorted(val_by_user.items()):
            u_idx = u2i.get(uid)
            if u_idx is None:
                continue
            train_grp = train_by_user.get(uid, features.train_df.iloc[0:0])
            seen = {m2i[int(m)] for m in train_grp["movie_id"].tolist() if int(m) in m2i}
            rel = {
                m2i[int(r["movie_id"])]
                for _, r in val_grp.iterrows()
                if int(r["movie_id"]) in m2i and float(r["rating"]) >= 6.0 and m2i[int(r["movie_id"])] in released_indices
            }
            if not rel:
                continue
            recs = engine.recommend(u_idx, train_grp, top_k=top_k, exclude_item_indices=seen | unreleased_indices)
            ndcgs.append(ndcg_at_k([idx for idx, _ in recs], rel, top_k))
        mean_ndcg = sum(ndcgs) / len(ndcgs) if ndcgs else 0.0
        if mean_ndcg > best_ndcg:
            best_ndcg = mean_ndcg
            best_w = w

    return best_w, round(best_ndcg, 4)


def run_model_comparison(
    movies_df: pd.DataFrame,
    features: EngineeredFeatures,
    *,
    top_k: int = 10,
    seed: int = 42,
    output_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """Train on train_df, tune Hybrid on val_df, and benchmark strictly on untouched test_df."""
    train_mat = features.train_rating_matrix
    imp_mat = features.train_implicit_matrix
    item_feat_mat = features.item_feature_matrix
    u2i = features.user_to_idx
    m2i = features.movie_to_idx
    i2m = features.idx_to_movie

    ordered_movies = movies_df.set_index("movie_id").loc[[i2m[i] for i in range(len(i2m))]].reset_index()
    released_indices = {idx for idx, rel in enumerate(ordered_movies["is_released"].tolist()) if rel}
    unreleased_indices = set(range(len(i2m))) - released_indices

    t_models: dict[str, tuple[Any, float]] = {}

    def _time_fit(name: str, fn):
        t0 = time.perf_counter()
        obj = fn()
        t_models[name] = (obj, round((time.perf_counter() - t0) * 1000.0, 2))

    # Leak-free popularity baseline computed strictly from train_rating_matrix
    _time_fit("Popularity Baseline (Train)", lambda: compute_train_popularity_scores(train_mat))
    _time_fit("User-Based CF (Pearson)", lambda: UserBasedCF(metric="pearson", n_neighbors=15).fit(train_mat))
    _time_fit("Item-Based CF (Adj. Cosine)", lambda: ItemBasedCF(metric="adjusted_cosine", n_neighbors=15).fit(train_mat))
    _time_fit("Truncated SVD", lambda: TruncatedSVDRecommender(n_factors=16).fit(train_mat))
    _time_fit("Biased Matrix Factorization", lambda: BiasedMatrixFactorization(n_factors=16, n_epochs=25, seed=seed).fit(train_mat))
    _time_fit("Implicit ALS", lambda: ImplicitALSRecommender(n_factors=16, n_iters=10, seed=seed).fit(imp_mat))
    _time_fit("BPR-MF", lambda: BPRRecommender(n_factors=16, n_epochs=25, seed=seed).fit(imp_mat))
    _time_fit("Factorization Machine", lambda: FactorizationMachineRecommender(n_factors=10, n_epochs=15, seed=seed).fit(train_mat, item_feat_mat))
    _time_fit("Neural CF - GMF (NumPy)", lambda: GMFRecommender(n_factors=10, n_epochs=25, neg_ratio=3, seed=seed).fit(imp_mat))
    _time_fit("Neural CF - MLP (NumPy)", lambda: MLPRecommender(emb_dim=8, hidden_dim=16, n_epochs=25, neg_ratio=3, seed=seed).fit(imp_mat))
    _time_fit("Neural CF - NeuMF (NumPy)", lambda: NeuMFRecommender(gmf_dim=8, mlp_dim=8, hidden_dim=16, n_epochs=25, neg_ratio=3, seed=seed).fit(imp_mat))
    _time_fit("Content-Based (TF-IDF)", lambda: TfidfContentRecommender().fit(ordered_movies))

    # Tune HybridWeights strictly on val_df
    best_weights, val_ndcg = _select_hybrid_weights_on_validation(
        user_cf=t_models["User-Based CF (Pearson)"][0],
        item_cf=t_models["Item-Based CF (Adj. Cosine)"][0],
        mf_model=t_models["Biased Matrix Factorization"][0],
        content_model=t_models["Content-Based (TF-IDF)"][0],
        features=features,
        ordered_movies=ordered_movies,
        released_indices=released_indices,
        unreleased_indices=unreleased_indices,
        top_k=top_k,
    )

    t0_h = time.perf_counter()
    hybrid_engine = HybridRecommender(
        user_cf=t_models["User-Based CF (Pearson)"][0],
        item_cf=t_models["Item-Based CF (Adj. Cosine)"][0],
        mf_model=t_models["Biased Matrix Factorization"][0],
        content_model=t_models["Content-Based (TF-IDF)"][0],
        train_rating_matrix=train_mat,
        movies_df=ordered_movies,
        movie_to_idx=m2i,
        idx_to_movie=i2m,
        weights=best_weights,
    )
    hybrid_init_ms = (time.perf_counter() - t0_h) * 1000.0
    component_ms = (
        t_models["User-Based CF (Pearson)"][1]
        + t_models["Item-Based CF (Adj. Cosine)"][1]
        + t_models["Biased Matrix Factorization"][1]
        + t_models["Content-Based (TF-IDF)"][1]
    )
    t_models["Hybrid Engine"] = (hybrid_engine, round(component_ms + hybrid_init_ms, 2))

    content_sim = t_models["Content-Based (TF-IDF)"][0].item_sim_matrix

    # Evaluate ALL models strictly on untouched test_df
    train_by_user: dict[str, pd.DataFrame] = {uid: grp for uid, grp in features.train_df.groupby("user_id")}
    val_by_user: dict[str, pd.DataFrame] = {uid: grp for uid, grp in features.val_df.groupby("user_id")}
    test_by_user: dict[str, pd.DataFrame] = {uid: grp for uid, grp in features.test_df.groupby("user_id")}

    pop_scores = t_models["Popularity Baseline (Train)"][0]
    results: list[dict[str, Any]] = []

    for name, (model, train_ms) in t_models.items():
        precs, recs, f1s, maps, ndcgs, hits, diversities = [], [], [], [], [], [], []
        y_true, y_pred = [], []
        rec_catalog: set[int] = set()

        for uid, test_grp in sorted(test_by_user.items()):
            u_idx = u2i.get(uid)
            if u_idx is None:
                continue
            train_grp = train_by_user.get(uid, features.train_df.iloc[0:0])
            val_grp = val_by_user.get(uid, features.val_df.iloc[0:0])
            # Exclude both train and val seen items so we never re-recommend known items
            seen_indices = {
                m2i[int(m)]
                for m in pd.concat([train_grp, val_grp])["movie_id"].tolist()
                if int(m) in m2i
            }
            exclude = seen_indices | unreleased_indices
            relevant_indices = {
                m2i[int(r["movie_id"])]
                for _, r in test_grp.iterrows()
                if int(r["movie_id"]) in m2i and float(r["rating"]) >= 6.0 and m2i[int(r["movie_id"])] in released_indices
            }
            if not relevant_indices:
                continue

            if name == "Popularity Baseline (Train)":
                ranked = [
                    (int(i), float(pop_scores[i]))
                    for i in np.argsort(pop_scores)[::-1]
                    if int(i) not in exclude
                ][:top_k]
            elif name == "Content-Based (TF-IDF)":
                ranked = model.recommend(train_grp, top_k=top_k, exclude_item_indices=exclude)
            elif name == "Hybrid Engine":
                ranked = model.recommend(u_idx, train_grp, top_k=top_k, exclude_item_indices=exclude)
            else:
                ranked = model.recommend(u_idx, top_k=top_k, exclude_item_indices=exclude)

            rec_indices = [idx for idx, _ in ranked]
            rec_catalog.update(rec_indices)

            p = precision_at_k(rec_indices, relevant_indices, top_k)
            r = recall_at_k(rec_indices, relevant_indices, top_k)
            precs.append(p)
            recs.append(r)
            f1s.append(f1_at_k(p, r))
            maps.append(map_at_k(rec_indices, relevant_indices, top_k))
            ndcgs.append(ndcg_at_k(rec_indices, relevant_indices, top_k))
            hits.append(hit_rate_at_k(rec_indices, relevant_indices, top_k))
            diversities.append(intra_list_diversity(rec_indices, content_sim))

            if hasattr(model, "predict_rating"):
                for _, row in test_grp.iterrows():
                    m_idx = m2i.get(int(row["movie_id"]))
                    if m_idx is not None:
                        y_true.append(float(row["rating"]))
                        y_pred.append(float(model.predict_rating(u_idx, m_idx)))

        def _avg(vals: list[float]) -> float:
            return round(sum(vals) / len(vals), 4) if vals else 0.0

        results.append(
            {
                "model": name,
                "evaluated_users": len(precs),
                "top_k": top_k,
                "precision_at_k": _avg(precs),
                "recall_at_k": _avg(recs),
                "f1_at_k": _avg(f1s),
                "map_at_k": _avg(maps),
                "ndcg_at_k": _avg(ndcgs),
                "hit_rate_at_k": _avg(hits),
                "rmse": rmse(y_true, y_pred),
                "mae": mae(y_true, y_pred),
                "catalog_coverage": catalog_coverage(rec_catalog, len(released_indices)),
                "diversity": _avg(diversities),
                "train_time_ms": train_ms,
            }
        )

    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(results).to_csv(output_dir / "model_comparison.csv", index=False)
        (output_dir / "model_comparison.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
        meta = {
            "seed": seed,
            "top_k": top_k,
            "split_sizes": {
                "train_rows": int(len(features.train_df)),
                "val_rows": int(len(features.val_df)),
                "test_rows": int(len(features.test_df)),
            },
            "selected_hybrid_weights_on_val": best_weights.__dict__,
            "best_val_ndcg_at_k": val_ndcg,
        }
        (output_dir / "experiment_metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        convergence = {
            name: list(getattr(model, "loss_history"))
            for name, (model, _) in t_models.items()
            if getattr(model, "loss_history", None)
        }
        (output_dir / "convergence_curves.json").write_text(json.dumps(convergence, indent=2), encoding="utf-8")

    return results
