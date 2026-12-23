# Algorithms & Mathematical Formulations

## 1. Traditional Collaborative Filtering (`collaborative_filtering/`)
- **User-Based CF (Co-Rated Pearson / Cosine):** Mean-centered rating prediction over Top-K positive neighbours, with Pearson denominators restricted strictly to co-rated items and optional significance weighting $\min(|I_u \cap I_v| / \tau, 1)$:
  $$\hat{r}_{u,i} = \bar{r}_u + \frac{\sum_{v \in N_K(u)} \text{sim}(u,v)\,(r_{v,i} - \bar{r}_v)}{\sum_{v \in N_K(u)} |\text{sim}(u,v)|}$$
- **Item-Based CF (Co-Rated Adjusted Cosine & Baseline-Centred Scoring):** Subtracts each user's mean rating over co-rated users with significance weighting, and predicts using regularized user/item baselines $b_{u,i} = \mu + b_u + b_i$:
  $$\hat{r}_{u,i} = b_{u,i} + \frac{\sum_{j \in R(u)} \text{sim}(i,j)\,(r_{u,j} - b_{u,j})}{\sum_{j \in R(u)} |\text{sim}(i,j)|}$$

## 2. Advanced Collaborative Filtering (`advanced_models/`)
- **Truncated SVD:** Low-rank decomposition $R_{\text{centered}} \approx U_k \Sigma_k V_k^T$ via `scipy.sparse.linalg.svds` (with safe fallback on zero/ultra-sparse matrices).
- **Biased Matrix Factorization (SGD):** Minimizes $\sum_{(u,i)\in\mathcal{K}} (r_{u,i} - \mu - b_u - b_i - p_u^T q_i)^2 + \lambda(\|p_u\|^2 + \|q_i\|^2 + b_u^2 + b_i^2)$.
- **Implicit ALS:** Confidence-weighted alternating least squares with $c_{u,i} = 1 + \alpha r_{u,i}^{\text{imp}}$ and binary preference $p_{u,i} = \mathbb{I}[r_{u,i}^{\text{imp}} \ge 1.0]$ (so weak explicit ratings encoded as `0.2` remain $p_{u,i}=0$ with elevated confidence).
- **Bayesian Personalized Ranking (BPR-MF):** Pairwise ranking optimization maximizing $\sum_{(u,i,j)} \ln \sigma(\hat{x}_{u,i} - \hat{x}_{u,j}) - \lambda \|\Theta\|^2$.
- **Factorization Machines (2-way):** Captures linear terms and all pairwise feature interactions across user, item, and side-feature vectors.
- **Neural Collaborative Filtering (`GMFRecommender`, `MLPRecommender`, `NeuMFRecommender`):** Three independently trainable pure-NumPy architectures trained via binary cross-entropy SGD with deterministic **per-epoch negative resampling** (`neg_ratio=3`, `n_epochs=25`):
  - `GMFRecommender`: element-wise product $p_u \odot q_i \to \sigma(h^T z + b)$
  - `MLPRecommender`: 2-layer ReLU MLP over $[p_u, q_i]$
  - `NeuMFRecommender`: fused GMF + MLP output layer

## 3. Content-Based & Hybrid (`content_based/`, `hybrid/`)
- **Content-Based (TF-IDF):** Builds weighted user preference profiles from positively rated/rewatched items over TF-IDF vectors of genres, director, cast, franchise, and language.
- **Hybrid Engine:** Min-max normalizes User-CF, Item-CF, MF, Content, and Popularity priors, scales CF weight by user interaction confidence $c_u = \min(1, |I_u|/10)$ for cold-start safety, and applies Maximal Marginal Relevance (MMR) re-ranking for diversity.
