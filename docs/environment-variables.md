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
| `MONGO_URI` | Yes (for DB health & Stage 2+) | `""` | MongoDB Atlas SRV connection string (`mongodb+srv://...`) |
| `DATABASE_NAME` | Yes | `cinemate_db` | Target MongoDB database name |
| `FRONTEND_URL` | Yes | `http://localhost:5173` | Allowed CORS origin for the React app |
| `GEMINI_API_KEY` | Future stage | `""` | Google Gemini API key (backend-only) |
| `TMDB_ACCESS_TOKEN` | Future stage | `""` | TMDB API Read Access Token (backend-only) |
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
