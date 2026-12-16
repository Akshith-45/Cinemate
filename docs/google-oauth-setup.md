# Google OAuth 2.0 Setup Guide (Stage 2)

CineMate authenticates users via **Google Identity Services (ID tokens)** verified server-side with `google-auth`, combined with server-issued single-use `state` and `nonce` challenges and HttpOnly session cookies.

## 1. Create OAuth Credentials in Google Cloud Console

1. Open [Google Cloud Console](https://console.cloud.google.com/).
2. Create or select your **CineMate** project.
3. Navigate to **APIs & Services** -> **OAuth consent screen**:
   - Choose **External** (or Internal for Google Workspace).
   - Set app name to **CineMate**, support email, and developer contact email.
   - Add scopes: `openid`, `email`, `profile`.
   - While in Testing mode, add your Google account(s) under **Test users**.
4. Navigate to **APIs & Services** -> **Credentials** -> **Create Credentials** -> **OAuth client ID**:
   - Application type: **Web application**.
   - Name: `CineMate Web Client`.
   - **Authorized JavaScript origins**:
     - `http://localhost:5173` (local Vite dev server)
     - Your production frontend origin (e.g., `https://cinemate.example.com`)
   - **Authorized redirect URIs**:
     - `http://localhost:5173`
5. Copy the generated **Client ID** and **Client Secret**.

## 2. Configure Environment Variables

In `backend/.env`:

```env
GOOGLE_CLIENT_ID=your-client-id.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=your-client-secret
```

> **Security Note:** Never expose `GOOGLE_CLIENT_SECRET` or `SECRET_KEY` in `frontend/.env`. The frontend fetches only the public `google_client_id` alongside a single-use server `state` and `nonce` from `GET /api/auth/google/init`.

## 3. Configure Cloudinary (Profile Picture Uploads)

1. Sign in to [Cloudinary](https://cloudinary.com/).
2. Copy **Cloud Name**, **API Key**, and **API Secret** from the dashboard.
3. Add them to `backend/.env`:
   ```env
   CLOUDINARY_CLOUD_NAME=your_cloud_name
   CLOUDINARY_API_KEY=your_api_key
   CLOUDINARY_API_SECRET=your_api_secret
   ```

## 4. Local Cookie / Origin Alignment

When running locally, ensure the frontend and backend use matching hostnames (`localhost`) so `SameSite=Lax` cookies work seamlessly:

- `backend/.env`: `FRONTEND_URL=http://localhost:5173`
- `frontend/.env`: `VITE_API_BASE_URL=http://localhost:5000/api`
