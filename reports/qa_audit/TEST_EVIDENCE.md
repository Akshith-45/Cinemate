# RAID — Test Evidence

## 1. Automated Verification (Post-Fix Local Workspace)
- **Backend (`CineMate/backend/.venv/Scripts/python.exe -m pytest -q`):** `220 passed, 0 failed, 0 skipped` (`64.51s`)
- **Frontend (`npm test -- --maxWorkers=2`):** `25 test files passed, 91 tests passed, 0 failed, 0 skipped` (`38.99s`) — includes 6 new regression tests for `BUG-001`–`BUG-006`
- **Production Build (`npm run build`):** `vite build` succeeded (`140 modules transformed`, `2.22s`)
- **Standalone Research (`research/recommendation_engine/.venv/Scripts/python.exe -m pytest -q`):** `13 passed, 0 failed, 0 skipped` (`14.34s`, verified on `18862d4`)

## 2. Local Browser Re-Verification (`http://localhost:5173/`, Synthetic `@qa_fix_dbv1n9`)
- **Visited Origin (Host-Verified):** `http://localhost:5173` (`blocked_origins: none`)
- **Verified Fixes:** `BUG-001` (`← Back` in Communities Discover & Create), `BUG-002` (`"RAID history"` prompt + `"R"` rail icon), `BUG-003` (`"doesn't exist on RAID"` + `"Back to Discover"`), `BUG-004` (`0` empty-state flashes on `/genres`), `BUG-005` (`TV Shows` mode hides movie-only lower shelves), `BUG-006` (`Suggested Taste Matches` hides immediately on search input).
- **Console Errors:** `0`; **Failed API Requests:** `0`.

## 2. Live Browser Console, Network & Image Integrity
- **Visited Origin (Host-Verified):** `https://raid-movies.vercel.app` (`blocked_origins: none`)
- **Browser Console Errors:** `0` across all tested public and authenticated pages.
- **Failed Network Requests:** `0` (0 CORS errors, 0 timeouts, 0 unexpected 4xx/5xx responses).
- **Image Integrity:**
  - Home (`/`): `48/48` images rendered with non-zero dimensions.
  - Movie Details (`/movies/299534`): `15/15` images rendered.
  - TV Details (`/tv/1399`): `15/15` images rendered.
- **Mobile Viewport (`375x812`):** `document.documentElement.scrollWidth = 360px <= 375px` (`0px` horizontal overflow); header Menu button visible and functional.

## 3. Live API Probe Timings (Against `https://cinemate-backend-prod.onrender.com`)
- `GET /api/health` → `200` (`637.8ms`)
- `GET /api/health/ready` → `200` (`408.2ms`)
- `OPTIONS /api/catalog/theatrical-spotlight` (`Origin: https://raid-movies.vercel.app`) → `200` (`305.0ms`)
- `GET /api/catalog/theatrical-spotlight?region=IN` → `200` (`326.5ms`)
- `GET /api/movies/trending?media_type=movie&time_window=day&page=1` → `200` (`1595.1ms`)
