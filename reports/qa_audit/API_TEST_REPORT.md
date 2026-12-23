# RAID — Live API & Backend Verification Report

- **Target Backend:** `https://cinemate-backend-prod.onrender.com`
- **Test Origin:** `https://raid-movies.vercel.app`

## 1. CORS & Preflight Verification (Commit `18862d4`)

| Method | Endpoint | Origin | HTTP Status | `Access-Control-Allow-Origin` | `Allow-Credentials` | Latency |
|---|---|---|---:|---|---|---:|
| `OPTIONS` | `/api/catalog/theatrical-spotlight` | `https://raid-movies.vercel.app` | `200` | `https://raid-movies.vercel.app` | `true` | `305.0 ms` |
| `GET` | `/api/catalog/theatrical-spotlight?region=IN` | `https://raid-movies.vercel.app` | `200` | `https://raid-movies.vercel.app` | `true` | `326.5 ms` |
| `GET` | `/api/movies/trending?media_type=movie&time_window=day&page=1` | `https://raid-movies.vercel.app` | `200` | `https://raid-movies.vercel.app` | `true` | `1595.1 ms` |
| `OPTIONS` | `/api/catalog/theatrical-spotlight` | `https://evil.example.com` | `200` | `None` (blocked) | `None` | `285.6 ms` |

## 2. Public & Catalog Endpoints

| Method | Endpoint | Status | Latency | Result |
|---|---|---:|---:|---|
| `GET` | `/api/health` | `200` | `637.8 ms` | `service: "RAID API"`, `status: "healthy"`, `environment: "production"` |
| `GET` | `/api/health/ready` | `200` | `408.2 ms` | `config: "ready"`, `database: true`, `status: "ready"` |
| `GET` | `/api/movies/genres` | `200` | `1624.2 ms` | Returns TMDB genre list |
| `GET` | `/api/movies/popular?page=1` | `200` | `1742.3 ms` | Returns popular movies |
| `GET` | `/api/movies/now-playing?page=1` | `200` | `1302.1 ms` | Returns now-playing movies |
| `GET` | `/api/movies/upcoming?page=1` | `200` | `1409.3 ms` | Returns upcoming movies |
| `GET` | `/api/catalog/curated` | `200` | `256.2 ms` | Returns Editor's Picks & Talk of the Town |
| `GET` | `/api/movies/search?query=Inception` | `200` | `1538.4 ms` | Returns Inception results |
| `GET` | `/api/movies/search/tv?query=Stranger%20Things` | `200` | — | Returns Stranger Things results |
| `GET` | `/api/movies/search/multi?query=Stranger%20Things` | `200` | — | Returns multi-search results |
| `GET` | `/api/people/search?q=Nolan` | `200` | — | Returns Christopher Nolan results |
| `GET` | `/api/movies/299534` | `200` | `1531.1 ms` | Returns Avengers: Endgame details |
| `GET` | `/api/tv/1399` | `200` | `1530.5 ms` | Returns Game of Thrones details |
| `GET` | `/api/collections` | `200` | `809.4 ms` | Returns public collections |

## 3. Protected & Auth Endpoints (Unauthenticated)

| Method | Endpoint | Status | Error Code | Result |
|---|---|---:|---|---|
| `GET` | `/api/auth/me` | `401` | `UNAUTHORIZED` | Properly rejected |
| `GET` | `/api/notifications` | `401` | `UNAUTHORIZED` | Properly rejected |
| `GET` | `/api/chat/conversations` | `401` | `UNAUTHORIZED` | Properly rejected |
| `GET` | `/api/gist` | `401` | `UNAUTHORIZED` | Properly rejected |
| `GET` | `/api/wrapped` | `401` | `UNAUTHORIZED` | Properly rejected |
| `GET` | `/api/achievements` | `401` | `UNAUTHORIZED` | Properly rejected |
| `GET` | `/api/admin/overview` | `401` | `UNAUTHORIZED` | Properly rejected |
| `POST` | `/api/auth/login` (bad creds) | `401` | `INVALID_CREDENTIALS` | Properly rejected |
