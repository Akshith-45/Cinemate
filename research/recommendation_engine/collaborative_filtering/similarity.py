"""Vectorized co-rated similarity matrices for User-Based and Item-Based CF (Phase 5)."""

from __future__ import annotations

import numpy as np
from scipy.sparse import csr_matrix


def cosine_similarity_matrix(mat: csr_matrix) -> np.ndarray:
    """Compute dense cosine similarity matrix across rows of a sparse matrix."""
    dense = mat.toarray().astype(np.float64)
    if dense.size == 0:
        return np.empty((0, 0), dtype=np.float64)
    norms = np.linalg.norm(dense, axis=1, keepdims=True)
    norms = np.where(norms == 0.0, 1.0, norms)
    normed = dense / norms
    sim = normed @ normed.T
    np.fill_diagonal(sim, 0.0)
    return np.clip(sim, -1.0, 1.0)


def _corated_centered_similarity(
    centered: np.ndarray,
    mask: np.ndarray,
    *,
    min_overlap: int = 1,
    significance_threshold: int = 0,
) -> np.ndarray:
    """Compute Pearson/Adjusted-Cosine similarity strictly over co-rated entries."""
    n = centered.shape[0]
    if n == 0:
        return np.empty((0, 0), dtype=np.float64)
    mask_f = mask.astype(np.float64)
    overlap = mask_f @ mask_f.T

    numer = centered @ centered.T
    sq = centered * centered
    # For pair (a, b), sum of squared deviations restricted to items/users rated by BOTH
    co_sq_a = sq @ mask_f.T
    co_sq_b = mask_f @ sq.T
    denom = np.sqrt(np.maximum(co_sq_a * co_sq_b, 0.0))

    valid = (denom > 1e-12) & (overlap >= max(1, int(min_overlap)))
    sim = np.zeros((n, n), dtype=np.float64)
    sim[valid] = numer[valid] / denom[valid]

    if significance_threshold > 0:
        sig_weight = np.minimum(overlap / float(significance_threshold), 1.0)
        sim = sim * sig_weight

    np.fill_diagonal(sim, 0.0)
    return np.clip(sim, -1.0, 1.0)


def pearson_similarity_matrix(
    rating_matrix: csr_matrix,
    *,
    min_overlap: int = 1,
    significance_threshold: int = 5,
) -> np.ndarray:
    """Compute co-rated mean-centered Pearson correlation across users."""
    dense = rating_matrix.toarray().astype(np.float64)
    if dense.size == 0:
        return np.empty((0, 0), dtype=np.float64)
    mask = dense > 0.0
    counts = np.maximum(mask.sum(axis=1, keepdims=True), 1)
    means = (dense * mask).sum(axis=1, keepdims=True) / counts
    centered = np.where(mask, dense - means, 0.0)
    return _corated_centered_similarity(
        centered,
        mask,
        min_overlap=min_overlap,
        significance_threshold=significance_threshold,
    )


def adjusted_cosine_item_similarity(
    rating_matrix: csr_matrix,
    *,
    min_overlap: int = 1,
    significance_threshold: int = 5,
) -> np.ndarray:
    """Compute co-rated Adjusted Cosine item-item similarity subtracting user means."""
    dense = rating_matrix.toarray().astype(np.float64)
    if dense.size == 0:
        return np.empty((0, 0), dtype=np.float64)
    mask = dense > 0.0
    user_counts = np.maximum(mask.sum(axis=1, keepdims=True), 1)
    user_means = (dense * mask).sum(axis=1, keepdims=True) / user_counts
    centered_items = np.where(mask, dense - user_means, 0.0).T
    return _corated_centered_similarity(
        centered_items,
        mask.T,
        min_overlap=min_overlap,
        significance_threshold=significance_threshold,
    )
