# RAID Production Functional QA — Stage 1 (Read-Only)

**Date:** 2026-12-24
**Frontend:** `https://raid-movies.vercel.app/`
**Backend:** `https://cinemate-backend-prod.onrender.com`
**Target Release:** `b33d01e`
**Mode:** Strictly Read-Only (zero accounts created, zero messages/requests sent, zero production data modified)

---

## Summary Matrix

| # | Area | Status | Notes |
|---|---|---|---|
| 1 | Authentication Pages (`/login`, `/admin/login`, GIS Init) | **PARTIAL** | UI tabs, forms, `/admin/login`, `GET /api/auth/google/init` (`200`), and GIS iframe all **PASS**. Live form submission / OAuth sign-in **NOT TESTED** (read-only rule). |
| 2 | Discover (`/`) | **PASS** | Spotlight, Trending, Popular, Now Playing, Upcoming, `All`/`Movies`/`TV Shows` tabs, Genre pills, and Search (`Inception`, `Game of Thrones`) all work cleanly. |
| 3 | Movie Details (`/movies/299534`) | **PASS** | Metadata, poster, `Where to Watch (IN/US)`, `Trailer`, `Top Cast` (12), and `Similar Movies` (33) all render cleanly. |
| 4 | TV Details (`/tv/1399`) | **PARTIAL** | Metadata, poster, `Where to Watch`, `Trailer`, `Top Cast` (12), `Similar TV Shows` (8), and `Related Content` (9) **PASS**. **Seasons/Episodes UI: FAIL** (backend returns `number_of_seasons=8`, `number_of_episodes=73`, `seasons_len=9`, but the UI does not display a seasons/episodes section). |
| 5 | Navigation & Deep Links | **PARTIAL** | Primary nav links and direct reloads on `/movies/299534`, `/tv/1399`, `/genres` **PASS**. `/nonexistent-qa-route` renders `Page Not Found` UI with HTTP `200` (expected SPA rewrite behavior). |
| 6 | Responsive UI (`320px`, `375px`, `768px`, `1024px`, `1440px`) | **PASS** | `0` horizontal overflow on `/`, `/movies/299534`, and `/login` across all 5 viewports; mobile `Menu` drawer verified at `320x740`. |
| 7 | Browser Health | **PASS** | `0` console errors, `0` failed requests (`status >= 400`), `0` broken images, `0` horizontal overflow. |
| 8 | Backend Health & CORS | **PASS** | All 12 public API endpoints + `OPTIONS` preflight returned `200 OK` with `Access-Control-Allow-Origin: https://raid-movies.vercel.app`. |

---

## 1. Authentication Pages (`/login`, `/admin/login`) — PARTIAL

- **`/login` (`200 OK`) — PASS (UI & GIS Init):**
  - `Sign In`: `Username or Email`, `Password *` (`Show` toggle), `Sign In` button.
  - `Create Account`: `Display Name`, `Username`, `Email`, `Password (8+ chars, letter + number) *`, `Confirm Password *`, `Create Account` button.
  - `Reset Password`: `Email or Username`, `Request Reset Token` button.
  - Google Sign-In: `GET /api/auth/google/init` returned `200 OK` (`nonce` issued) and `/login` mounted `iframe "Sign in with Google Button"` (`https://accounts.google.com`).
  - `Administrator Sign In →` links cleanly to `/admin/login`.
- **`/admin/login` (`200 OK`) — PASS (UI):** Renders `RAID Administration Console`, `Admin Username or Email *`, `Password *`, `Sign In to Admin Dashboard`, and `← Back to Member Sign In`.
- **Live Account Creation / Login / OAuth Completion — NOT TESTED:** Intentionally skipped per strict read-only restrictions.

---

## 2. Discover (`/`) — PASS

- **Sections Loaded:** Featured Spotlight (`Dune: Part Three` + `Next Spotlight` cycling to `The Hunger Games: Sunrise on the Reaping`), `Trending Now` (`Today` / `This Week`), `Editor's Picks` (`Hostel`), `Popular Movies` (12), `Now Playing` (12), `Upcoming Movies` (12).
- **Media-Type Tabs:** `All`, `Movies`, and `TV Shows` (`Trending TV Shows` shows `Eshref Tek`, `12 12 12`, `Harry Potter`, `Signal`, etc.).
- **Filters & Search:** Genre pill `Action` filtered results to `Action Movies & TV`; `Clear All` restored Discover. Search for `Inception` returned `Inception (2010)` + related movies; search for `Game of Thrones` returned `Game of Thrones` (`/tv/1399`) + related titles.

---

## 3. Movie Details (`/movies/299534` — *Avengers: Endgame*) — PASS

- Metadata (`24 April 2019 · 3h 1m`, Anthony & Joe Russo, genres, tagline, overview) and TMDB poster (`228.4x343.4`) rendered cleanly.
- `Where to Watch (IN)` (`Hotstar`, `VI movies and tv` via Watchmode) and `US` country switch (`Disney+`, `AppleTV`, `Amazon`, `Google Play`, etc.) worked cleanly.
- `Trailer` (`youtube-nocookie.com/embed/L2NAh3CIdig`), `Top Cast` (12 cards), and `Similar Movies` (33 ranked cards) all rendered.

---

## 4. TV Details (`/tv/1399` — *Game of Thrones*) — PARTIAL

- **PASS:** Title, tagline (`Winter is coming.`), date (`17 April 2011`), creators (`David Benioff`, `D.B. Weiss`), genres, poster, `Where to Watch (IN)`, `Trailer`, `Top Cast` (12), `Similar TV Shows` (8), and `Related Content` (9).
- **FAIL (Seasons & Episodes UI Missing):**
  - **URL:** `https://raid-movies.vercel.app/tv/1399`
  - **Reproduction:** Navigate to `/tv/1399` and inspect the page sections.
  - **Observed:** Backend `GET /api/tv/1399` returns `number_of_seasons=8`, `number_of_episodes=73`, and `seasons_len=9`, but the frontend TV detail page does not render a seasons or episodes breakdown/selector.

---

## 5. Navigation & Deep Links — PARTIAL

- **PASS:** Top nav links (`Discover`, `Genres`, `Sign In`) and direct URL loads/refreshes on `/movies/299534`, `/tv/1399`, and `/genres` all returned `200 OK` and rendered cleanly.
- **PARTIAL (404 Status Code):** `/nonexistent-qa-route` renders the client-side `Page Not Found` view with `Back to Discover`, while Vercel's SPA rewrite returns HTTP `200` (standard static SPA behavior).

---

## 6. Responsive UI (`320px`, `375px`, `768px`, `1024px`, `1440px`) — PASS

Verified `/`, `/movies/299534`, and `/login` across `320x740`, `375x812`, `768x1024`, `1024x768`, and `1440x900`:
- **Horizontal Overflow:** `0` across all 5 viewports (`body` width `<= innerWidth`: `304.8<=320`, `360<=375`, `752.8<=768`, `1008.8<=1024`, `1424.8<=1440`).
- **Header / Mobile Drawer:** Desktop nav bar visible at `1024px` and `1440px`; collapses to `Menu` button at `<=768px`, opening the mobile drawer cleanly at `320x740`.

---

## 7. Browser Health — PASS

- **Console Errors:** `0` across all inspected routes.
- **Failed Network Requests (`status >= 400`):** `0` observed.
- **Broken Images:** `0` (`Pocket Rockkets` intentionally renders the `"No Poster"` fallback card because TMDB has no poster).
- **Evidence Screenshots (Browser Sandbox):**
  - Desktop (`1440x900`): `C:\Users\akshi\.gemini\antigravity\brain\fb3cd108-142f-4393-a703-fea599ef262e\browser_sandbox\screenshots\step_16_shot_1.png` (`/`), `step_6_shot_1.png` (`/login`)
  - Mobile (`375x812`, `320x740`): `step_16_shot_2.png`, `step_16_shot_3.png`, `step_16_shot_4.png`, `step_18_shot_2.png`, `step_18_shot_3.png`, `step_18_shot_5.png`

---

## 8. Backend Health & CORS — PASS

All tested from `Origin: https://raid-movies.vercel.app`:

| Method & Endpoint | Status | CORS (`ACAO`) |
|---|---:|---|
| `GET /api/health` | `200` | `https://raid-movies.vercel.app` |
| `GET /api/movies/genres` | `200` | `https://raid-movies.vercel.app` |
| `GET /api/movies/trending?media_type=all&time_window=week` | `200` | `https://raid-movies.vercel.app` |
| `GET /api/movies/popular` | `200` | `https://raid-movies.vercel.app` |
| `GET /api/movies/now-playing` | `200` | `https://raid-movies.vercel.app` |
| `GET /api/movies/upcoming` | `200` | `https://raid-movies.vercel.app` |
| `GET /api/movies/theatrical-spotlight` | `200` | `https://raid-movies.vercel.app` |
| `GET /api/movies/search?query=Inception` | `200` | `https://raid-movies.vercel.app` |
| `GET /api/movies/search/tv?query=Game%20of%20Thrones` | `200` | `https://raid-movies.vercel.app` |
| `GET /api/movies/search/intelligent?query=Game%20of%20Thrones&media_type=tv` | `200` | `https://raid-movies.vercel.app` |
| `GET /api/movies/299534` | `200` | `https://raid-movies.vercel.app` |
| `GET /api/tv/1399` | `200` | `https://raid-movies.vercel.app` (`number_of_seasons=8`, `number_of_episodes=73`) |
| `GET /api/auth/google/init` | `200` | `https://raid-movies.vercel.app` |
| `OPTIONS /api/movies/theatrical-spotlight` | `200` | `https://raid-movies.vercel.app` (`DELETE, GET, OPTIONS, PATCH, POST, PUT`) |
