# CineMate Recommendation Engine — Independent Research Subsystem

> **Production Isolation Notice:** This package (`CineMate/research/recommendation_engine`) is a **self-contained research & benchmarking subsystem** using **synthetic datasets only**. It has **zero imports** from or into `CineMate/backend/app` or `CineMate/frontend/src`, registers no Flask blueprints, touches no MongoDB collections, and is never executed during production CineMate startup.

---

## 1. System Architecture

```mermaid
flowchart TD
    Config["PipelineConfig (Seed, Weights, Top-K)"] --> Syn["Synthetic Data Generator"]
    Syn --> Ing["1. Ingestion & Schema Validation"]
    Ing --> Clean["2-3. Cleaning, Deduplication & Imputation"]
    Clean --> Norm["4. Normalization & Min-Max Scaling"]
    Norm --> Feat["5-6. TF-IDF & L2 Sparse Feature Engineering"]
    Feat --> Qual["7-8. Data-Quality & Optimization Reporting"]
    Feat --> Sim["9. Sparse Cosine & Item Co-Occurrence Similarity"]
    Norm --> Sim
    Sim --> Rank["10. Hybrid Scorer, Release Filter & MMR Re-Ranker"]
    Rank --> Eval["11. Chronological Holdout Benchmark (P@K, R@K, NDCG@K, MAP@K)"]
```

---

## 2. Data-Flow Pipeline

```mermaid
flowchart LR
    Raw["Raw Dirty Records (Duplicates, Nulls, Outliers, Unreleased)"] --> Quar["Quarantined Malformed Records"]
    Raw --> Valid["Valid Records"]
    Valid --> Dedup["Deduplicated + Median-Imputed + Clamped"]
    Dedup --> Scaled["Canonical CleanMovieRecord & CleanInteractionRecord"]
    Scaled --> Sparse["L2-Normalized Sparse FeatureVectors + Item-Item Matrix"]
    Sparse --> Recs["Explainable Top-K Recommendations (Released Only)"]
```

---

## 3. Mathematical Scoring & Evaluation Methodology

### 3.1 TF-IDF Weighted Content Vectors
For each movie $m$ and categorical token $t$ (genre, director, cast, franchise, language, release era):

$$
w_{m,t} = \mathrm{tf}_{m,t} \cdot \left(\ln\left(\frac{1 + N}{1 + \mathrm{df}_t}\right) + 1\right), \qquad \hat{\mathbf{v}}_m = \frac{\mathbf{w}_m}{\|\mathbf{w}_m\|_2}
$$

### 3.2 Hybrid Scoring & MMR Re-Ranking
For candidate released movie $c \notin \mathcal{H}_u$ and user $u$'s weighted positive history $\{(s, \omega_s)\}$:

$$
\mathrm{Sim}_{\mathrm{content}}(u, c) = \sum_{s} \tilde{\omega}_s \langle \hat{\mathbf{v}}_c, \hat{\mathbf{v}}_s \rangle, \qquad
\mathrm{Sim}_{\mathrm{collab}}(u, c) = \sum_{s} \tilde{\omega}_s \frac{\mathrm{co}(s, c)}{\sqrt{f_s f_c}}
$$

$$
\mathrm{Score}(u, c) = w_c \cdot \mathrm{Sim}_{\mathrm{content}}(u, c) + w_k \cdot \mathrm{Sim}_{\mathrm{collab}}(u, c) + w_q \cdot \mathrm{QualityPrior}(c) + \mathbb{I}[\mathrm{franchise}(c) \in \mathcal{F}_u] \cdot b_f
$$

Diversity re-ranking selects candidates greedily via Maximal Marginal Relevance (MMR):

$$
\mathrm{MMR}(c) = \lambda \cdot \mathrm{Score}(u, c) - (1 - \lambda) \max_{s \in S} \langle \hat{\mathbf{v}}_c, \hat{\mathbf{v}}_s \rangle
$$

### 3.3 Offline Holdout Metrics
For each evaluated user's last 2 chronologically held-out relevant titles ($r \ge 7.0$):
- **Precision@K** $= \frac{|\mathrm{Rec}_K \cap \mathrm{Rel}|}{K}$
- **Recall@K** $= \frac{|\mathrm{Rec}_K \cap \mathrm{Rel}|}{|\mathrm{Rel}|}$
- **NDCG@K** $= \frac{\mathrm{DCG}@K}{\mathrm{IDCG}@K}$, where $\mathrm{DCG}@K = \sum_{i=1}^{K} \frac{\mathbb{I}[r_i \in \mathrm{Rel}]}{\log_2(i + 1)}$
- **MAP@K** $= \frac{1}{|\mathrm{Rel}|} \sum_{i=1}^{K} \mathrm{Precision}@i \cdot \mathbb{I}[r_i \in \mathrm{Rel}]$

---

## 4. Running & Testing in Isolation

From `CineMate/`:

```powershell
# Run reproducible synthetic pipeline demonstration
.\backend\.venv\Scripts\python.exe -m research.recommendation_engine.runner

# Run isolated research unit & integration tests
.\backend\.venv\Scripts\python.exe -m pytest research/recommendation_engine/tests -v
```
