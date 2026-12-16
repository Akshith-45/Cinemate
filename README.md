# CineMate

CineMate is a modular full-stack movie platform built with an independent **React (Vite)** frontend and **Python Flask** REST API backend backed by **MongoDB Atlas**.

> **Implemented Stages**
> - **Stage 1 — Project Foundation**: Monorepo layout, Flask app factory, PyMongo lifecycle (`cinemate_db`), structured logging, centralised error handling, health endpoints, React + Vite setup.
> - **Stage 2 — Authentication, Validation & Security**: Google OAuth 2.0 ID token verification (`state` + `nonce`), HttpOnly cookie sessions with server-side invalidation & CSRF protection, MongoDB user/session schemas & unique indexes, central validation & sanitisation utilities, Cloudinary profile image uploads, RBAC & ownership checks, rate limiting, and React login/onboarding/profile flows.

---

## Project Structure

```text
CineMate/
├── backend/
│   ├── app/
│   │   ├── __init__.py               # Flask application factory & CORS (credentials enabled)
│   │   ├── config.py                 # Centralised configuration & security/rate-limit defaults
│   │   ├── extensions.py             # PyMongo lifecycle & CORS extension instances
│   │   ├── middleware/
│   │   │   ├── auth.py               # Session auth, CSRF, RBAC, ownership checks
│   │   │   └── request_context.py    # Request ID, security headers, structured access logs
│   │   ├── models/
│   │   │   ├── session_model.py      # Server-side sessions, OAuth transactions, TTL indexes
│   │   │   └── user_model.py         # Users schema, unique indexes, safe serialisers
│   │   ├── routes/
│   │   │   ├── admin_routes.py       # Admin-only system settings endpoints
│   │   │   ├── auth_routes.py        # Google OAuth, /me, refresh, logout
│   │   │   ├── health_routes.py      # Health, database, and config endpoints
│   │   │   └── user_routes.py        # Profile, username, privacy, picture, ownership routes
│   │   ├── services/
│   │   │   ├── auth_service.py       # OAuth + session orchestration
│   │   │   ├── cloudinary_service.py # Profile image upload & deletion
│   │   │   ├── google_oauth_service.py # OAuth state/nonce & Google ID token verification
│   │   │   ├── health_service.py     # Health & diagnostics logic
│   │   │   ├── session_service.py    # Server-side session & cookie management
│   │   │   └── user_service.py       # User CRUD, safe linking, profile & image updates
│   │   └── utils/
│   │       ├── errors.py             # Typed HTTP/domain errors & global handlers
│   │       ├── logging.py            # Structured JSON logger
│   │       ├── rate_limit.py         # Sliding-window rate limiter decorator
│   │       ├── responses.py          # Standard JSON success & error envelopes
│   │       └── validators.py         # Central input, ID, NoSQL, XSS, and image validators
│   ├── tests/
│   │   ├── conftest.py
│   │   ├── test_app.py
│   │   ├── test_auth.py
│   │   ├── test_database.py
│   │   ├── test_health.py
│   │   ├── test_users_and_authz.py
│   │   └── test_validators.py
│   ├── .env.example
│   ├── requirements.txt
│   └── run.py
├── docs/
│   ├── api-reference.md
│   ├── environment-variables.md
│   ├── google-oauth-setup.md
│   └── mongodb-atlas-setup.md
├── frontend/
│   ├── src/
│   │   ├── api/                      # Centralised credentialed fetch client, authApi, userApi, healthApi
│   │   ├── components/               # ErrorBoundary, GoogleLoginButton, Layout, ProtectedRoute, StatusCard
│   │   ├── context/                  # AuthContext (session persistence & signOut)
│   │   ├── pages/                    # FoundationStatusPage, LoginPage, OnboardingPage, ProfilePage, NotFoundPage
│   │   ├── routes/                   # AppRouter with protected & onboarding routes
│   │   ├── styles/
│   │   ├── App.jsx
│   │   └── main.jsx
│   ├── .env.example
│   ├── index.html
│   ├── package.json
│   └── vite.config.js
├── .gitignore
└── README.md
```

---

## Quick Start

### 1. Backend

```powershell
cd CineMate\backend
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# Populate SECRET_KEY, MONGO_URI, GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, CLOUDINARY_* in .env
python run.py
```

### 2. Frontend

```powershell
cd CineMate\frontend
npm install
Copy-Item .env.example .env
npm run dev
```

### 3. Automated Tests

```powershell
cd CineMate\backend
.\.venv\Scripts\python.exe -m pytest -v
```

---

## Guides

- [MongoDB Atlas Setup](docs/mongodb-atlas-setup.md)
- [Google OAuth & Cloudinary Setup](docs/google-oauth-setup.md)
- [Environment Variables Reference](docs/environment-variables.md)
- [REST API Reference](docs/api-reference.md)
