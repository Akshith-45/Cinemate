# RAID — Security Test Report

## 1. CORS & Origin Enforcement (Live Verified)
- `OPTIONS /api/catalog/theatrical-spotlight` and `GET /api/catalog/theatrical-spotlight` from `https://raid-movies.vercel.app` return `Access-Control-Allow-Origin: https://raid-movies.vercel.app` and `Access-Control-Allow-Credentials: true` (no wildcard `*`).
- `OPTIONS /api/catalog/theatrical-spotlight` from `https://evil.example.com` returns `Access-Control-Allow-Origin: None`.

## 2. Authentication & Session Enforcement (Live Verified)
- Unauthenticated API calls to `/api/auth/me`, `/api/notifications`, `/api/chat/conversations`, `/api/gist`, `/api/wrapped`, `/api/achievements`, and `/api/admin/overview` all returned `HTTP 401` (`UNAUTHORIZED`).
- Invalid login credentials on `POST /api/auth/login` returned `HTTP 401` (`INVALID_CREDENTIALS`) without leaking account existence.
- Unauthenticated browser navigation to `/profile`, `/messages`, and `/friends` redirected to `/login`; `/admin` redirected to `/admin/login`.
- Logging out destroyed the session and immediately re-enforced redirects on protected routes.

## 3. Secrets & Data Isolation
- `/api/health/config` exposes only safe readiness metadata (`status: "ready"`, `database_name`, `frontend_origin`) with zero secrets, API keys, or tokens.
- No real user accounts were accessed, modified, or exposed during QA.

## 4. Untested Security Areas (Live)
- **Google OAuth on `https://raid-movies.vercel.app`:** Not tested live; requires verifying `https://raid-movies.vercel.app` is registered in Google Cloud Console Authorized JavaScript Origins.
- **Admin RBAC Dashboard (`/admin`):** Authenticated admin views were not tested live to avoid using/exposing production admin credentials (verified `401` + redirect when unauthenticated, and covered by `Phase54Admin.test.jsx` + `test_users_and_authz.py`).
