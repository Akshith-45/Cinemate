# CineMate — Third-Party API Licensing & Compliance Audit

**Date Checked:** 2026-12-16

## 1. TMDB API
- **Commercial Use:** TMDB's free API is strictly for non-commercial projects. Commercial deployment (ads, subscriptions, or revenue-generating apps) requires a paid commercial license (`sales@themoviedb.org`).
- **Attribution:** Mandatory official TMDB logo (less prominent than CineMate's own brand) and required notice: *"This product uses the TMDB API but is not endorsed or certified by TMDB."*
- **Action Required Before Commercial Launch:** Obtain TMDB commercial license if monetizing; verify attribution footer/page remains visible.

## 2. Watchmode API (Primary Where-to-Watch)
- **Plan Status:** Free Developer Plan ($0, 2,500 credits/month, up to 3 countries) is **non-commercial only** and **requires clickable attribution to Watchmode.com**.
- **Commercial Launch Requirement:** Must upgrade to a paid plan (Startup $349/mo or Business $599/mo) for commercial use (paid plans also remove attribution requirement and unlock 54 countries).

## 3. Google Gemini API
- **Commercial Use:** Allowed on Google AI Studio API, **EXCEPT** the Free Tier **prohibits serving end-users in the EEA, UK, or Switzerland** and **allows Google to use inputs/responses for model training/human review**.
- **Commercial Launch Requirement:** Link billing and move to Paid Tier before production launch to protect user privacy and support EEA/UK/Switzerland users. Never send PII or private user credentials in prompts.

## 4. Groq API (Fallback AI Provider)
- **Commercial Use & Privacy:** GroqCloud API permits commercial use; customer API inputs are not used to train Groq's foundational models. Production traffic requires upgrading from Free Developer rate limits to Developer/Performance paid tiers.

## 5. Cloudinary, Google OAuth & UGC
- **Cloudinary:** Free tier suitable for prototyping; production media volume requires Plus/Advanced plan as traffic grows.
- **Google OAuth:** Configure production HTTPS authorized JavaScript origins and redirect URIs in Google Cloud Console; rotate `GOOGLE_CLIENT_SECRET` before launch.
- **User-Generated Content (Reviews/Comments):** Publish Terms of Service, Privacy Policy, and user support contact; enforce moderation + `content_reports` workflow already built in Phase 5.4.
