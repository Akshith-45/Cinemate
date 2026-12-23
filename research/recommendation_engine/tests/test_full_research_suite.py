"""Comprehensive automated tests for Phases 2-9 of the Research Recommendation Engine."""

from __future__ import annotations

import numpy as np
import pytest
from scipy.sparse import csr_matrix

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
from research.recommendation_engine.collaborative_filtering import (
    ItemBasedCF,
    UserBasedCF,
    adjusted_cosine_item_similarity,
    pearson_similarity_matrix,
)
from research.recommendation_engine.content_based import TfidfContentRecommender
from research.recommendation_engine.evaluation import (
    f1_at_k,
    hit_rate_at_k,
    mae,
    map_at_k,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
    rmse,
    run_model_comparison,
)
from research.recommendation_engine.hybrid import HybridRecommender
from research.recommendation_engine.hybrid.hybrid_engine import (
    _minmax,
    compute_train_popularity_scores,
)
from research.recommendation_engine.preprocessing import (
    apply_all_collaborative_filters,
    build_feature_pipeline,
    exclude_already_interacted,
    filter_by_genre,
    filter_by_language,
    filter_content_candidates,
    filter_popularity,
    filter_temporal_recency,
    filter_user_based,
    load_synthetic_dataframes,
    remove_duplicate_recommendations,
    run_dataframe_preprocessing,
)


@pytest.fixture(scope="module")
def prepared_data():
    raw_m, raw_i = load_synthetic_dataframes(num_movies=80, num_users=25, seed=7)
    prep = run_dataframe_preprocessing(raw_m, raw_i)
    feats = build_feature_pipeline(prep.movies_df, prep.interactions_df)
    return prep, feats


def test_pandas_preprocessing_cleaning_and_normalization(prepared_data):
    prep, _ = prepared_data
    assert prep.steps_summary["invalid_movies_removed"] >= 1
    assert prep.steps_summary["movie_duplicates_removed"] >= 1
    assert prep.steps_summary["missing_values_imputed"] > 0
    assert prep.steps_summary["outliers_clamped"] > 0
    assert prep.movies_df["vote_average"].between(0.0, 10.0).all()
    assert prep.interactions_df["rating"].between(1.0, 10.0).all()
    assert prep.interactions_df["rating_normalized"].between(0.0, 1.0).all()


def test_filtering_modules_and_post_ranking_filters(prepared_data):
    prep, _ = prepared_data
    filtered_df, audit = apply_all_collaborative_filters(prep.interactions_df, prep.movies_df)
    assert len(filtered_df) <= audit.initial_interactions
    assert 0.0 <= audit.final_density <= 1.0

    first_user = prep.interactions_df["user_id"].iloc[0]
    u_sub = filter_user_based(prep.interactions_df, user_ids=[first_user])
    assert (u_sub["user_id"] == first_user).all()

    cand_sub = filter_content_candidates(prep.movies_df, seed_genres={"Science Fiction"})
    assert not cand_sub.empty

    sci_fi = filter_by_genre(prep.movies_df, allowed_genres=["Science Fiction"])
    assert not sci_fi.empty
    en_only = filter_by_language(prep.movies_df, languages=["en"])
    assert (en_only["language"] == "en").all()
    assert len(filter_popularity(prep.movies_df, min_popularity=10.0)) <= len(prep.movies_df)
    assert len(filter_temporal_recency(prep.movies_df, min_year=2005, max_year=2026)) <= len(prep.movies_df)

    deduped = remove_duplicate_recommendations([1, 2, 2, 3, 1])
    assert deduped == [1, 2, 3]
    assert exclude_already_interacted(deduped, {2}) == [1, 3]


def test_feature_engineering_and_val_test_separation(prepared_data):
    _, feats = prepared_data
    assert feats.train_rating_matrix.shape[0] == len(feats.user_to_idx)
    assert feats.train_rating_matrix.shape[1] == len(feats.movie_to_idx)
    assert feats.train_implicit_matrix.shape == feats.train_rating_matrix.shape
    assert feats.item_feature_matrix.shape[0] == len(feats.movie_to_idx)
    assert len(feats.val_df) > 0
    assert len(feats.test_df) > 0

    train_pairs = set(zip(feats.train_df["user_id"], feats.train_df["movie_id"]))
    val_pairs = set(zip(feats.val_df["user_id"], feats.val_df["movie_id"]))
    test_pairs = set(zip(feats.test_df["user_id"], feats.test_df["movie_id"]))
    assert train_pairs.isdisjoint(val_pairs)
    assert train_pairs.isdisjoint(test_pairs)
    assert val_pairs.isdisjoint(test_pairs)


def test_corated_similarity_math_and_baseline_centered_item_cf():
    # Known small 3x3 rating matrix:
    # u0: [10, 6, 0], u1: [8, 4, 0], u2: [0, 0, 9]
    mat = csr_matrix(np.array([[10.0, 6.0, 0.0], [8.0, 4.0, 0.0], [0.0, 0.0, 9.0]]))
    p_sim = pearson_similarity_matrix(mat, min_overlap=1, significance_threshold=0)
    # u0 and u1 have identical deviations (+2, -2) on co-rated items 0 and 1 -> Pearson = 1.0
    assert p_sim[0, 1] == pytest.approx(1.0, abs=1e-6)
    # u0 and u2 have zero co-rated overlap -> similarity = 0.0
    assert p_sim[0, 2] == 0.0

    # Significance weighting with threshold=4 scales 2 co-rated items by 2/4 = 0.5
    p_sig = pearson_similarity_matrix(mat, min_overlap=1, significance_threshold=4)
    assert p_sig[0, 1] == pytest.approx(0.5, abs=1e-6)

    adj_sim = adjusted_cosine_item_similarity(mat, min_overlap=1, significance_threshold=0)
    # Item 0 and Item 1 have opposite user-centered deviations (+2/+2 vs -2/-2) -> -1.0
    assert adj_sim[0, 1] == pytest.approx(-1.0, abs=1e-6)
    assert adj_sim[0, 2] == 0.0

    icf = ItemBasedCF(metric="adjusted_cosine", n_neighbors=5, significance_threshold=0).fit(mat)
    # Baseline-centered prediction for user 2 (only rated item 2) falls back safely to baseline
    pred_u2 = icf.predict_rating(2, 0)
    assert 1.0 <= pred_u2 <= 10.0


def test_implicit_als_weak_vs_positive_and_empty_matrix():
    # User 0 rated item 0 positively (1.5) and item 1 weakly/negatively (0.2); item 2 is zero.
    # User 1 rated item 0 positively (1.5) and item 2 positively (1.0).
    mat = csr_matrix(np.array([[1.5, 0.2, 0.0], [1.5, 0.0, 1.0]]))
    als = ImplicitALSRecommender(n_factors=4, alpha=15.0, reg=0.1, n_iters=10, seed=42).fit(mat)
    scores_u0 = als.predict_user_scores(0)
    # Positive item 0 should score higher than weak-negative item 1
    assert scores_u0[0] > scores_u0[1]

    # Empty matrix should not crash
    empty_als = ImplicitALSRecommender(n_factors=4).fit(csr_matrix((0, 0)))
    assert empty_als.predict_user_scores(0).size == 0
    assert empty_als.recommend(0, top_k=5) == []


def test_standalone_gmf_mlp_and_neumf_are_distinct_and_deterministic(prepared_data):
    _, feats = prepared_data
    gmf_a = GMFRecommender(n_factors=8, n_epochs=20, neg_ratio=3, seed=11).fit(feats.train_implicit_matrix)
    gmf_b = GMFRecommender(n_factors=8, n_epochs=20, neg_ratio=3, seed=11).fit(feats.train_implicit_matrix)
    mlp = MLPRecommender(emb_dim=8, hidden_dim=12, n_epochs=20, neg_ratio=3, seed=11).fit(feats.train_implicit_matrix)
    neumf = NeuMFRecommender(gmf_dim=8, mlp_dim=8, hidden_dim=12, n_epochs=20, neg_ratio=3, seed=11).fit(feats.train_implicit_matrix)

    assert gmf_a.recommend(0, top_k=5) == gmf_b.recommend(0, top_k=5)
    assert len(mlp.recommend(0, top_k=5)) == 5
    assert len(neumf.recommend(0, top_k=5)) == 5
    # Distinct architectures produce distinct score vectors
    assert not np.allclose(gmf_a.predict_user_scores(0), mlp.predict_user_scores(0))
    assert not np.allclose(mlp.predict_user_scores(0), neumf.predict_user_scores(0))

    # Verify per-epoch loss tracking, genuine convergence, and positive > unobserved separation
    dense = feats.train_implicit_matrix.toarray()
    for model in (gmf_a, mlp, neumf):
        assert len(model.loss_history) == 20
        assert model.loss_history[-1] < model.loss_history[0]
        pos_scores = []
        neg_scores = []
        for u in range(min(10, dense.shape[0])):
            preds = model.predict_user_scores(u)
            pos_idx = np.where(dense[u] >= 1.0)[0]
            neg_idx = np.where(dense[u] == 0.0)[0]
            if len(pos_idx) > 0 and len(neg_idx) > 0:
                pos_scores.append(float(preds[pos_idx].mean()))
                neg_scores.append(float(preds[neg_idx].mean()))
        assert np.mean(pos_scores) > np.mean(neg_scores)


def test_train_only_popularity_cold_start_and_ultra_sparse_matrices(prepared_data):
    prep, feats = prepared_data
    # Popularity depends only on train_rating_matrix, not movies_df metadata
    pop_a = compute_train_popularity_scores(feats.train_rating_matrix)
    shuffled_movies = prep.movies_df.copy()
    shuffled_movies["popularity"] = 0.0
    shuffled_movies["vote_average"] = 1.0

    u_cf = UserBasedCF(metric="pearson", n_neighbors=10).fit(feats.train_rating_matrix)
    i_cf = ItemBasedCF(metric="adjusted_cosine", n_neighbors=10).fit(feats.train_rating_matrix)
    mf = BiasedMatrixFactorization(n_factors=8, n_epochs=8, seed=7).fit(feats.train_rating_matrix)
    tfidf = TfidfContentRecommender().fit(shuffled_movies)

    hybrid = HybridRecommender(
        user_cf=u_cf,
        item_cf=i_cf,
        mf_model=mf,
        content_model=tfidf,
        train_rating_matrix=feats.train_rating_matrix,
        movies_df=shuffled_movies,
        movie_to_idx=feats.movie_to_idx,
        idx_to_movie=feats.idx_to_movie,
    )
    assert np.allclose(hybrid.popularity_prior, pop_a)

    # Constant / zero score normalization safety
    assert np.allclose(_minmax(np.zeros(4)), np.zeros(4))
    assert np.allclose(_minmax(np.full(4, 3.5)), np.full(4, 0.5))

    # Cold-start user & empty candidate exclusion
    cold_recs = hybrid.recommend_with_breakdown(None, feats.train_df.iloc[0:0], top_k=5)
    assert len(cold_recs) == 5
    all_items = set(range(len(feats.idx_to_movie)))
    assert hybrid.recommend(0, feats.train_df.iloc[0:0], top_k=5, exclude_item_indices=all_items) == []

    # Ultra-sparse 3x3 matrix with single rating should not crash any model
    ultra_sparse = csr_matrix(np.array([[8.0, 0.0, 0.0], [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]]))
    for cls in (UserBasedCF, ItemBasedCF, TruncatedSVDRecommender, BiasedMatrixFactorization):
        m = cls().fit(ultra_sparse)
        assert len(m.recommend(1, top_k=2)) == 2
    for cls in (ImplicitALSRecommender, BPRRecommender, GMFRecommender, MLPRecommender, NeuMFRecommender):
        m = cls().fit(ultra_sparse)
        assert len(m.recommend(1, top_k=2)) == 2


def test_metrics_and_full_13_model_comparison(prepared_data):
    assert precision_at_k([1, 2, 3, 4], {2, 4}, 4) == 0.5
    assert recall_at_k([1, 2, 3, 4], {2, 4, 6}, 4) == pytest.approx(2 / 3)
    assert f1_at_k(0.5, 0.5) == 0.5
    assert hit_rate_at_k([1, 2], {2}, 2) == 1.0
    assert map_at_k([2, 1, 4], {2, 4}, 3) == pytest.approx((1.0 + 2 / 3) / 2)
    assert 0.0 < ndcg_at_k([1, 2], {2}, 2) < 1.0
    assert rmse([8.0, 6.0], [7.0, 7.0]) == 1.0
    assert mae([8.0, 6.0], [7.0, 7.0]) == 1.0

    prep, feats = prepared_data
    results = run_model_comparison(prep.movies_df, feats, top_k=5, seed=7)
    assert len(results) == 13
    names = {r["model"] for r in results}
    assert {"Neural CF - GMF (NumPy)", "Neural CF - MLP (NumPy)", "Neural CF - NeuMF (NumPy)", "Hybrid Engine"} <= names
    hybrid_row = next(r for r in results if r["model"] == "Hybrid Engine")
    assert hybrid_row["train_time_ms"] > 0.0
    assert all(r["evaluated_users"] > 0 for r in results)


def test_convergence_history_and_svg_chart_generation(prepared_data, tmp_path):
    import json
    from pathlib import Path
    from research.recommendation_engine.evaluation import generate_all_charts

    prep, feats = prepared_data
    bpr = BPRRecommender(n_factors=6, n_epochs=6, seed=7).fit(feats.train_implicit_matrix)
    fm = FactorizationMachineRecommender(n_factors=6, n_epochs=6, seed=7).fit(
        feats.train_rating_matrix,
        feats.item_feature_matrix,
    )
    assert len(bpr.loss_history) == 6
    assert len(fm.loss_history) == 6

    out_dir = tmp_path / "results"
    charts_dir = tmp_path / "charts"
    results = run_model_comparison(prep.movies_df, feats, top_k=5, seed=7, output_dir=out_dir)
    conv_file = out_dir / "convergence_curves.json"
    assert conv_file.exists()
    conv = json.loads(conv_file.read_text(encoding="utf-8"))
    assert "BPR-MF" in conv and "Factorization Machine" in conv and "Neural CF - NeuMF (NumPy)" in conv

    written = generate_all_charts(results, conv, charts_dir)
    assert len(written) == 5
    for path_str in written.values():
        svg_text = Path(path_str).read_text(encoding="utf-8")
        assert svg_text.startswith("<svg ")
        assert "</svg>" in svg_text
