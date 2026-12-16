# CineMate — Production Deployment, Backup & Operations Guide (Phase 6.4)

## 1. Production Architecture
- **Frontend:** React + Vite static bundle (`npm --prefix CineMate/frontend run build` → `dist/`), served over HTTPS via CDN/static host (e.g., Vercel/Cloudflare Pages) with `VITE_API_BASE_URL` pointing to the HTTPS backend origin.
- **Backend:** Python Flask WSGI (`CineMate/backend/wsgi.py`) served via **Gunicorn** (Linux: `gunicorn wsgi:application --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 60`) or **Waitress** (Windows: `python wsgi.py`). Never use Flask's development server in production.
- **Background Worker & Scheduler:** Automated job processing runs either via the standalone worker (`cd CineMate/backend && python worker.py`, defined as `worker:` in `Procfile`) with `ENABLE_EMBEDDED_WORKER=false` on the web process, or automatically inside `wsgi.py` (`ENABLE_EMBEDDED_WORKER=true`) using a distributed MongoDB maintenance lease (`maintenance_lease`).
- **Database:** MongoDB Atlas (`cinemate_db`) with `maxPoolSize=50`, `serverSelectionTimeoutMS=5000`, `connectTimeoutMS=5000`, `socketTimeoutMS=10000`.

## 2. Required Production Environment Variables
Set in the hosting provider's secret manager (never commit `.env`):
- `FLASK_ENV=production`
- `SECRET_KEY` (64+ char cryptographically random hex string — rotate any previously exposed dev keys)
- `COOKIE_SECURE=true`
- `COOKIE_SAMESITE=Lax` (or `None` if frontend and backend are on different domains over HTTPS)
- `FRONTEND_URL` (exact HTTPS origin, no trailing slash)
- `MONGO_URI` (Atlas SRV connection string with least-privilege DB user)
- `DATABASE_NAME=cinemate_db`
- `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` (with production OAuth authorized origins/callbacks configured)
- `TMDB_ACCESS_TOKEN`
- `WATCHMODE_API_KEY`, `WATCH_PROVIDERS_DEFAULT_COUNTRY=IN`
- `GEMINI_API_KEY`, `GROQ_API_KEY`, `PRIMARY_AI_PROVIDER=gemini`, `FALLBACK_AI_PROVIDER=groq`
- `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET`

## 3. Health, Readiness & Observability
- **Liveness:** `GET /api/health`
- **Database connectivity:** `GET /api/health/database`
- **Readiness probe:** `GET /api/health/ready` (verifies core config + MongoDB ping)
- **Safe config check:** `GET /api/health/config` (no secrets exposed)
- **Correlation & Logs:** Every response includes `X-Request-ID`; structured JSON logs emit `method`, `path`, `status_code`, `duration_ms`, `error_code`, and security/admin events without logging passwords, OAuth tokens, or API keys.
- **Admin Monitoring:** `/admin` (`GET /api/admin/overview`, `GET /api/admin/ai`, `GET /api/admin/jobs`, `GET /api/admin/audit-logs`).

## 4. Backup, Disaster Recovery & Rollback
- **MongoDB Atlas Backups:** Enable Atlas Continuous Cloud Backup (or scheduled M10+ snapshots with minimum 7-day retention).
- **Restore Procedure:**
  1. Enable `maintenance_mode: true` via `PATCH /api/admin/settings` to halt writes.
  2. Restore target snapshot in MongoDB Atlas to a staging cluster or point-in-time target.
  3. Verify critical collections (`users`, `user_movie_states`, `reviews`, `collections`, `user_gists`, `quiz_rooms`, `admin_audit_logs`) and run `GET /api/health/ready`.
  4. Disable `maintenance_mode` after verification.
- **Deployment Rollback:** Redeploy the previous tagged release image/commit on the backend and frontend hosts; all Phase 6 schema additions (`app_cache`, `background_jobs`, `admin_audit_logs`, `content_reports`) are backward-compatible.
