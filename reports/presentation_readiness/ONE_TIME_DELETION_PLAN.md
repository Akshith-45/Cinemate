# RAID — One-Time Permanent Deletion Plan (Awaiting Final Approval)

> **STRICT BOUNDARY:** **NO production users or data have been deleted.** This plan is a one-time manual reset procedure to be executed **only after explicit user approval**. No recurring cleanup or automatic deletion logic will be added.

## 1. Scope of Permanent Deletion (No Backup Retained)
When approved, execute a one-time Python/PyMongo script deleting **all documents** from the **31 user-owned collections** (`560` documents as of latest inventory, plus any new activity between now and execution):
- **Accounts & Auth:** `users`, `sessions`, `oauth_transactions` (Wait: confirm whether `cinemate_admin` should be **deleted and re-bootstrapped** or **preserved**).
- **Profiles, Preferences & Gist:** `user_preferences`, `user_taste_profiles`, `user_taste_contributions`, `user_gists`, `user_achievements`, `user_challenges`.
- **Activity, Social & Recommendations:** `user_movie_states`, `user_follows`, `follow_requests`, `collections`, `reviews`, `review_comments`, `review_likes`, `comment_likes`, `verdicts`, `activity_events`, `notifications`, `recommendation_feedback`, `quiz_rooms`.
- **Messaging & Communities:** `conversations`, `conversation_members`, `messages`, `chat_realtime_events`, `communities`, `community_members`, `community_membership_requests`, `content_reports`.
- **Audit Logs:** `admin_audit_logs` (optional — confirm whether to clear or retain).
- **Cloudinary Asset:** Delete `cinemate/profile_pictures/user_6b2049e467fcfd89df1ac947` via `cloudinary_service.delete_profile_image`.

## 2. Preserved Platform Data (Untouched)
- Database `cinemate_db` and all collection indexes remain intact (do **not** drop the database).
- Preserved collections: `movie_cache` (`20`), `movie_features` (`91`), `quiz_questions` (`31`), `achievement_definitions` (`20`), `monthly_challenges` (`5`), `system_settings` (`3`), `integration_configs`, `app_cache`, `background_jobs` (and `environment` API keys / Render / Vercel config).

## 3. Post-Reset Google & Email Re-Registration Verification
- In `backend/app/services/auth_service.py` (`authenticate_with_google` -> `upsert_google_user`), Google identity is matched strictly against `users.google_sub` and `users.email`.
- Because `users`, `oauth_transactions`, and `sessions` are cleared without touching any real Google accounts, **the exact same Gmail addresses** will be treated as brand-new users (`is_new_user = True`), trigger `/onboarding`, and create fresh RAID accounts cleanly.
- Post-reset verification steps (after approval & execution):
  1. Confirm `users` count = `0` (or `1` if `cinemate_admin` is preserved).
  2. Confirm `movie_cache`, `movie_features`, `quiz_questions`, `achievement_definitions`, `system_settings` counts are unchanged.
  3. Register a test account / sign in with Google and confirm fresh onboarding works cleanly.

## 4. Decisions Required Before Execution
1. Should `cinemate_admin` (`role=admin`) be **preserved** or **deleted**?
2. Should `admin_audit_logs` (`5` docs) be **cleared** or **preserved**?
3. Do you authorize executing the permanent one-time deletion now (no backup)?
