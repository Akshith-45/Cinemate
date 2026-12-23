# RAID — Bug Report (Phase 2 Updated)

No **P0** (critical outage/security) or **P1** (major feature broken) bugs were observed. **All six P2/P3 defects (`BUG-001`–`BUG-006`) have been fixed and verified locally** (code fixes pending commit/deploy; Render `FRONTEND_URL` env var update remains a manual production dashboard step).

## P2 — Partial Functionality / Significant Usability Issues

### BUG-001: Communities "Discover" and "+ Create" views hide navigation rail & sidebar with no Back button
- **Status:** **FIXED & VERIFIED LOCALLY** (`MessagesPage.jsx`, `CommunityDiscoveryPanel.jsx`, `CommunicationRedesign.test.jsx`, local browser at `http://localhost:5173/messages`)
- **Feature/Page:** `/messages` (Communities tab)
- **Severity:** **P2**
- **Fix Applied:** Passed `onBack={() => setMobileShowChat(false)}` from `MessagesPage.jsx` to `CommunityDiscoveryPanel.jsx` and rendered an explicit `← Back` (`aria-label="Back to communities"`) button in both `Discover Communities` and `Create Movie Community` headers.

### BUG-002: Residual legacy "CineMate" branding & config leaks in 3 places
- **Status:** **FIXED IN CODE & VERIFIED LOCALLY; RENDER ENV VAR PENDING MANUAL UPDATE** (`AssistantPage.jsx`, `NavigationRail.jsx`, `AssistantPage.test.jsx`, `CommunicationRedesign.test.jsx`)
- **Feature/Page:** `/assistant`, `/messages`, `/status`
- **Severity:** **P2**
- **Fix Applied:**
  1. Updated `/assistant` example prompt in `AssistantPage.jsx` to `"What should I watch next based on my RAID history?"`.
  2. Updated `/messages` left navigation rail icon in `NavigationRail.jsx` from `"CM"` to `"R"`.
  3. `/status` Safe Config `"Frontend Origin: https://cinemate-opal-xi.vercel.app"` reflects Render's `FRONTEND_URL` environment variable — **manual Render dashboard update required** (set `FRONTEND_URL=https://raid-movies.vercel.app` and keep `https://cinemate-opal-xi.vercel.app` in `CORS_ALLOWED_ORIGINS` if needed).

### BUG-003: 404 Page displays stale Stage 1 scaffolding copy
- **Status:** **FIXED & VERIFIED LOCALLY** (`NotFoundPage.jsx`, `CollectionsAndFriends.test.jsx`, local browser at `http://localhost:5173/nonexistent-qa-route`)
- **Feature/Page:** `*` (`NotFoundPage`)
- **Severity:** **P2**
- **Fix Applied:** Updated `NotFoundPage.jsx` copy to `"The page you're looking for doesn't exist on RAID."` with `"Back to Discover"` linking to `/`.

## P3 — Minor UI / Non-Critical Issues

### BUG-004: `/genres` briefly flashes empty state before data loads
- **Status:** **FIXED & VERIFIED LOCALLY** (`GenreDiscoveryPage.jsx`, `GenreDiscovery.test.jsx`, local browser at `http://localhost:5173/genres`)
- **Feature/Page:** `/genres`
- **Severity:** **P3**
- **Fix Applied:** Added `genresLoading` state so `MovieGridSkeleton` stays rendered until initial genres and titles resolve.

### BUG-005: Discover `TV Shows` mode keeps movie-only lower shelves
- **Status:** **FIXED & VERIFIED LOCALLY** (`DiscoverPage.jsx`, `TvAndUpcomingFixes.test.jsx`, local browser at `http://localhost:5173/`)
- **Feature/Page:** `/` (`DiscoverPage`)
- **Severity:** **P3**
- **Fix Applied:** Gated movie-only lower shelves (`Editor's Picks`, `Talk Of The Town`, `Popular Movies`, `Now Playing`, `Upcoming Movies`) with `mediaType !== "tv"` so `TV Shows` mode shows TV-focused content cleanly.

### BUG-006: `/friends` keeps non-matching Suggested Taste Matches visible during search
- **Status:** **FIXED & VERIFIED LOCALLY** (`FriendsPage.jsx`, `CollectionsAndFriends.test.jsx`, local browser at `http://localhost:5173/friends`)
- **Feature/Page:** `/friends`
- **Severity:** **P3**
- **Fix Applied:** Updated guard to `{!searchInput.trim() && !debouncedQuery && (...)}` so `Suggested Taste Matches` hides immediately upon typing a search query.
