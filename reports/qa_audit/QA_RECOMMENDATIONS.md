# RAID — Prioritised QA Recommendations (Phase 2 Updated)

## Completed in Code (Ready for Commit & Deploy)
- `BUG-001`: Added `← Back` button to Communities `Discover` and `+ Create` headers (`MessagesPage.jsx`, `CommunityDiscoveryPanel.jsx`).
- `BUG-002`: Updated `/assistant` prompt (`"RAID history"`) and `/messages` rail icon (`"R"`).
- `BUG-003`: Updated `NotFoundPage.jsx` copy (`"Back to Discover"`).
- `BUG-004`–`BUG-006`: Added `genresLoading` guard, hid movie-only shelves in `TV Shows` mode, and hid `Suggested Taste Matches` immediately on search input.

## Remaining Manual Configuration & Multi-User Verification
1. **Render `FRONTEND_URL` Environment Variable:** Update `FRONTEND_URL` on Render to `https://raid-movies.vercel.app` (and keep `https://cinemate-opal-xi.vercel.app` in `CORS_ALLOWED_ORIGINS` if legacy domain remains active).
2. **Google Cloud Console OAuth Origins:** Ensure `https://raid-movies.vercel.app` is added to **Authorized JavaScript origins** and verify live Google Sign-In.
3. **2-User Live Testing:** Test private profile follow-request accept/decline and live 2-player Movie Battle gameplay across two concurrent browser sessions.
