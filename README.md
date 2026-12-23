# RAID

RAID (formerly CineMate) is a full-stack movie & TV discovery, recommendation, social networking, quiz battle, and AI-powered platform built with a **React (Vite)** frontend and **Python Flask** REST API backend backed by **MongoDB Atlas**.

---

## Core Capabilities

- **Movie & TV Discovery**: Trending Spotlight (currently playing theatrical releases), Discover filters, Genre discovery, People/Cast/Director pages, Watchmode + TMDB hybrid **Where to Watch** streaming availability (default `IN`).
- **Unified Intelligent Recommendations**: Relationship-aware feed (Prequels, Direct Sequels, Same Franchise/Universe, Related Characters, Same Language, Same Director, Combined Cast Similarity) with strict release-eligibility filtering (excluding unreleased titles from regular recommendations) and personalised homepage shelves (`For You`, `Your Next Obsession`, `Hidden Gems`, `Because You Love These Genres`).
- **Social, Reviews & Collections**: Watched/Rewatch/Watchlist/Likes, 1–10 ratings, RAID Verdicts, reviews & nested comments, custom shareable Collections, Friends (Instagram-style follow & private follow requests) & Activity Feed, real-time Notifications.
- **RAID AI, Gist & Wrapped**: Gemini-powered Cinematic Gist (5 humour levels, English/Hindi/Hinglish, Groq fallback, shareable PNG/text card), RAID AI Assistant, RAID Wrapped, Achievements & Monthly Challenges, and Multiplayer Movie Battles (Quiz Rooms).
- **Security & Admin Console**: HttpOnly cookie sessions (`cm_session`), double-submit CSRF (`cm_csrf` + `X-CSRF-Token`), Google OAuth 2.0 (`state` + `nonce`), password auth + reset, NoSQL/XSS/file-upload validation, sliding-window rate limiting, and dedicated Admin Dashboard (`/admin/login` -> `/admin`).

---

## Project Structure

```text
CineMate/
├── backend/
│   ├── app/
│   │   ├── middleware/       # Session auth, CSRF, RBAC, ownership, security headers
│   │   ├── models/           # MongoDB collections, schemas, TTL/unique indexes
│   │   ├── routes/           # REST API blueprints (/api/*)
│   │   ├── services/         # TMDB, Watchmode, Gemini/Groq, recommendations, social, quiz
│   │   └── utils/            # Validators, DB index guard, errors, logging, rate limiting
│   ├── tests/                # Pytest suite (unit, API, security, failure handling)
│   ├── .env.example
│   ├── requirements.txt
│   └── run.py
├── frontend/
│   ├── src/
│   │   ├── api/              # Credentialed fetch client, request cache, domain APIs
│   │   ├── components/       # Layout, AdminLayout, MovieCard, DatePill, Gist/Wrapped/Quiz UI
│   │   ├── context/          # AuthContext
│   │   ├── pages/            # Route pages
│   │   ├── routes/           # AppRouter
│   │   └── styles/           # Centralised dark-teal design tokens & global.css
│   ├── .env.example
│   ├── package.json
│   └── vite.config.js
├── docs/
├── .gitignore
├── Procfile
└── README.md
```

---

## Local Setup & Running

### 1. Backend (Flask + MongoDB)

```powershell
cd CineMate\backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# Populate SECRET_KEY, MONGO_URI, TMDB_ACCESS_TOKEN, GEMINI_API_KEY, etc. in .env
python run.py
```

Backend runs at `http://127.0.0.1:5000`.

To create or promote an admin account locally:

```powershell
cd CineMate\backend
.\.venv\Scripts\flask.exe --app run:app bootstrap-admin
```

### 2. Frontend (React + Vite)

```powershell
cd CineMate\frontend
npm install
Copy-Item .env.example .env
npm run dev
```

Frontend runs at `http://localhost:5173`.

---

## Automated Testing & Build

### Backend Tests (`pytest`)

```powershell
cd CineMate\backend
.\.venv\Scripts\python.exe -m pytest -q
```

### Frontend Tests (`vitest`) & Production Build (`vite build`)

```powershell
cd CineMate\frontend
npm test -- --run --maxWorkers=2
npm run build
```

---

## Environment & Security Notes

- Never commit `.env` files or real API keys (`TMDB_ACCESS_TOKEN`, `WATCHMODE_API_KEY`, `GEMINI_API_KEY`, `GROQ_API_KEY`, `MONGO_URI`, `SECRET_KEY`, `GOOGLE_CLIENT_SECRET`, `CLOUDINARY_API_SECRET`).
- Frontend `VITE_*` variables only hold public client configuration (`VITE_API_BASE_URL`). All external API keys remain strictly server-side in Flask.
