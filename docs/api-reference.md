# CineMate REST API Reference (Stages 1 & 2)

Base URL (local development): `http://localhost:5000/api`

All responses include an `X-Request-ID` header and security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`).

For authenticated state-changing requests (`POST`, `PUT`, `PATCH`, `DELETE`), include:
- Session cookies (`credentials: "include"` in `fetch`)
- `X-CSRF-Token` header matching the `cm_csrf` cookie

---

## Health & Diagnostics (Stage 1)

| Method | Endpoint | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/api/health` | Public | Backend runtime status |
| `GET` | `/api/health/database` | Public | Live MongoDB ping (`cinemate_db`) |
| `GET` | `/api/health/config` | Public | Safe boolean configuration readiness |

---

## Authentication (Stage 2)

| Method | Endpoint | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/api/auth/google/init` | Public (rate-limited) | Issue single-use `state` & `nonce` challenge |
| `POST` | `/api/auth/google` | Public (rate-limited) | Verify Google ID token, register/login user, set HttpOnly `cm_session` & `cm_csrf` cookies |
| `GET` | `/api/auth/me` | Session | Return authenticated user profile & session metadata |
| `POST` | `/api/auth/refresh` | Session + CSRF (rate-limited) | Rotate session token & extend expiry |
| `POST` | `/api/auth/logout` | Session + CSRF | Invalidate server-side session & clear cookies |

---

## User Profile & Preferences (Stage 2)

| Method | Endpoint | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/api/users/profile` | Session | Retrieve own full profile |
| `PUT` | `/api/users/profile` | Session + CSRF | Update `display_name`, `bio`, `preferred_language`, `preferred_country`, optional onboarding `username` |
| `PATCH` | `/api/users/username` | Session + CSRF | Set/update unique case-insensitive `username` (3–20 alphanumeric/underscore chars) |
| `GET` | `/api/users/username-available?username=...` | Session (rate-limited) | Validate username & check availability |
| `PATCH` | `/api/users/privacy` | Session + CSRF | Update `profile_visibility` and profile visibility toggles |
| `POST` | `/api/users/profile-picture` | Session + CSRF (rate-limited) | Upload validated JPEG/PNG/WEBP image (<= 5 MB) to Cloudinary |
| `DELETE` | `/api/users/profile-picture` | Session + CSRF | Delete Cloudinary image & clear `profile_picture_url` |
| `GET` | `/api/users/<user_id>` | Session | View user profile filtered by `privacy_settings` |
| `PUT` | `/api/users/<user_id>/profile` | Session + CSRF + Ownership | Ownership-checked profile update (`403` for other users) |

---

## Administration (Stage 2 RBAC)

| Method | Endpoint | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/api/admin/settings` | Session + `admin` role | Read system-wide settings |
| `PATCH` | `/api/admin/settings` | Session + CSRF + `admin` role | Update `registration_enabled` / `maintenance_mode` |

---

## Standard Validation Error Shape

```json
{
  "success": false,
  "status": "error",
  "message": "Validation failed",
  "errors": {
    "username": "Username already exists"
  },
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Validation failed"
  },
  "timestamp": "2026-12-14T10:00:00+00:00",
  "meta": {
    "request_id": "..."
  }
}
```
