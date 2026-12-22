# Environment Variables Guide

## Security Rules

- **Never commit `.env` files** to Git (`.gitignore` excludes `.env` and `.env.*`, while allowing `.env.example`).
- **Never store secrets in `frontend/.env`**. Vite bundles every `VITE_*` variable into client-side JavaScript.
- **Never expose secrets in API responses or logs**. `/api/health/config` reports only boolean `configured` flags.

---

## Backend Variables (`backend/.env`)

| Variable | Required in Stage 1 | Default | Description |
| --- | --- | --- | --- |
| `FLASK_ENV` | Yes | `development` | `development`, `testing`, or `production` |
| `SECRET_KEY` | Yes (fatal in `production`) | `""` | Flask cryptographic signing key (use a random 32+ byte hex string) |
| `INTEGRATION_ENCRYPTION_KEY` | Required for runtime API key replacement | `""` | Dedicated 256-bit master key (`secrets.token_hex(32)`) for AES-256-GCM encryption of runtime provider keys in MongoDB; never reuse `SECRET_KEY` |
| `MONGO_URI` | Yes (for DB health & Stage 2+) | `""` | MongoDB Atlas SRV connection string (`mongodb+srv://...`) |
| `DATABASE_NAME` | Yes | `cinemate_db` | Target MongoDB database name |
| `FRONTEND_URL` | Yes | `http://localhost:5173` | Allowed CORS origin for the React app |
| `GEMINI_API_KEY` | Future stage | `""` | Google Gemini API key (backend-only) |
| `GROQ_API_KEY` | Optional | `""` | Groq API key for Gist/quiz fallback (backend-only) |
| `PRIMARY_AI_PROVIDER` | Optional | `gemini` | Preferred AI provider (`gemini` or `groq`) |
| `FALLBACK_AI_PROVIDER` | Optional | `groq` | Fallback AI provider (`gemini`, `groq`, or `none`) |
| `GIST_PROVIDER_TIMEOUT_SECONDS` | Optional | `20` | Per-request timeout for Gist AI calls (5–120 seconds) |
| `GIST_PROVIDER_MAX_RETRIES` | Optional | `2` | Bounded retry count for transient Gist provider errors (0–4) |
| `GIST_PROVIDER_RETRY_BACKOFF_SECONDS` | Optional | `0.8` | Base exponential backoff for provider retries |
| `GIST_PROVIDER_MAX_RETRY_WAIT_SECONDS` | Optional | `6.0` | Cap for backoff/`Retry-After` before failing over |
| `TMDB_ACCESS_TOKEN` | Future stage | `""` | TMDB API Read Access Token (backend-only) |
| `WATCHMODE_API_KEY` | Optional | `""` | Watchmode API key for streaming availability (backend-only) |
| `WATCHMODE_REQUEST_TIMEOUT` | Optional | `8.0` | Timeout in seconds for Watchmode HTTP requests |
| `WATCHMODE_CACHE_TTL` | Optional | `21600` | MongoDB cache TTL in seconds for Watchmode title availability |
| `WATCH_PROVIDERS_DEFAULT_COUNTRY` | Optional | `IN` | Default ISO-3166-1 country code for Where to Watch |
| `GOOGLE_CLIENT_ID` | Future stage | `""` | Google OAuth 2.0 Client ID |
| `GOOGLE_CLIENT_SECRET` | Future stage | `""` | Google OAuth 2.0 Client Secret |
| `CLOUDINARY_CLOUD_NAME` | Future stage | `""` | Cloudinary cloud identifier |
| `CLOUDINARY_API_KEY` | Future stage | `""` | Cloudinary API key |
| `CLOUDINARY_API_SECRET` | Future stage | `""` | Cloudinary API secret |

### Generating a `SECRET_KEY`

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

---

## Frontend Variables (`frontend/.env`)

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `VITE_API_BASE_URL` | Optional | `http://localhost:5000/api` | Base URL for backend REST requests |
