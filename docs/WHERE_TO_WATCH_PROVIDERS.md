# CineMate Where to Watch — Provider Attribution & Licensing Notes

CineMate uses a hybrid streaming availability pipeline:

1. **Primary Provider — Watchmode API**
   - Used for country-specific streaming availability (`IN` default, user-selectable regions) and verified title-specific `web_url` links across `subscription`, `free`, `free_with_ads`, `rent`, and `buy` categories.
   - **Free Plan Restrictions:** Watchmode's free developer tier is **non-commercial**, subject to monthly request quotas (`x-account-quota` / `x-account-quota-used`), and requires visible Watchmode attribution (`Data powered by Watchmode.com`). Commercial deployment requires an appropriate Watchmode commercial license.

2. **Automatic Fallback — TMDB Watch Providers**
   - When Watchmode quota is exhausted, returns HTTP `429`, times out, or is unavailable, CineMate automatically falls back to TMDB `/watch/providers` (cached in MongoDB).
   - TMDB fallback results preserve provider names, logos, and availability categories, but set `destination_url: null` and `direct_link_available: false` so users are never redirected through TMDB or JustWatch intermediary pages.
   - **Attribution:** TMDB data and logos require TMDB attribution and compliance with TMDB API Terms of Use (commercial use requires explicit TMDB commercial licensing).
