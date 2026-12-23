# Data Filtering Report

## Collaborative Filtering Pruning Summary

- Initial clean interactions: **489**
- After released-item & rating threshold (`>= 6.0`): **370**
- After implicit engagement filter (`watched == True`): **370**
- After sparse k-core pruning (`min_user >= 3`, `min_item >= 2`): **357**
- Resulting matrix density: **0.091071**

## Implemented Filtering Techniques & Trade-Offs

| Filter | Purpose | Trade-off |
|---|---|---|
| `min_user_interactions` | Retain users with at least N interactions so collaborative similarity has reliable overlap. | Reduces cold-start noise and matrix sparsity, but excludes very new users from CF. |
| `min_item_interactions` | Retain items rated by at least M users to prevent spurious item-item correlations. | Improves CF stability, but suppresses long-tail/niche movies. |
| `user_based` | Select interactions belonging to a target user cohort or active user subset. | Focuses computation on relevant neighbourhoods at the cost of global context. |
| `item_based` | Restrict interactions to released or catalog-eligible target items. | Prevents unreleased/invalid items from leaking into similarity matrices. |
| `sparse_interaction` | Iteratively prune both low-activity users and low-support items (k-core filtering). | Dramatically increases matrix density, but shrinks catalog coverage. |
| `rating_threshold` | Keep only positive explicit feedback (rating >= threshold) for co-occurrence/BPR. | Captures true preference signals, but discards negative-taste information. |
| `implicit_interaction` | Filter by implicit engagement (watched or rewatch_count >= min_rewatches). | Broadens signal volume when explicit ratings are scarce, though watch != liking. |
| `popularity` | Keep items meeting minimum popularity/vote support for reliable priors. | Boosts mainstream reliability, but risks popularity bias. |
| `temporal_recency` | Filter movies/interactions within a recency window to capture current taste. | Adapts to taste drift, but forgets classic/evergreen preferences. |
| `genre` | Restrict candidate movies to one or more target genres. | High topical precision, but lowers cross-genre serendipity. |
| `language` | Restrict candidate movies to preferred audio/original languages. | Matches regional accessibility, but excludes foreign-language discoveries. |
| `content_candidate` | Pre-filter candidates sharing genres, director, or franchise with user seeds. | Fast candidate generation, but narrows exploration. |
| `duplicate_removal` | Deduplicate ranked recommendation lists by movie_id preserving highest rank. | Zero downside; required invariant for clean Top-N presentation. |
| `already_interacted_exclusion` | Exclude movies the user has already watched/rated unless rewatches are desired. | Maximizes discovery novelty, though hides comfort-rewatch titles. |
