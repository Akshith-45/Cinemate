# RAID — Production Database Cleanup Pre-Audit (READ ONLY)

**Date:** 2026-12-24
**Database:** `cinemate_db` (MongoDB Atlas)
**Audit Mode:** Strictly Read-Only (zero writes, deletions, backups, or code/Git changes performed)

---

## 1. Executive Summary

- `cinemate_db` currently contains **40 collections**.
- The `users` collection contains **18 accounts**:
  - **1** administrator account: `cinemate_admin` (`role: "admin"`, `account_status: "active"`, `auth_provider: "password"`) — **MUST BE PRESERVED**.
  - **17** non-admin user accounts (`role: "user"`, `account_status: "active"`):
    - **10** Google OAuth-linked RAID accounts (`has_google_id: true`, `has_password_hash: false`, `email_verified: true`).
    - **3** personal email/password RAID accounts (`auth_provider: "password"`, `has_password_hash: true`, `has_google_id: false`).
    - **4** synthetic QA test accounts (`qa_*` username prefix, `auth_provider: "password"`).
- **Zero** other admin, moderator, or system user accounts exist.
- **Zero** orphaned user references were found across all 40 collections (`orphan_ref_docs = 0` everywhere).
- Deleting a user's RAID `users` document **never** affects their actual Google account and **frees** `uq_users_email`, `uq_users_username_lower`, and `uq_users_google_id` so the same email/Google account can immediately register or sign in as a brand-new RAID user.

---

## 2. Complete Collection Inventory (`cinemate_db` — 40 Collections)

| Collection | Docs | Key Indexes | Category |
| :--- | ---: | :--- | :--- |
| `achievement_definitions` | 20 | `_id_`, `uq_achievement_def_id`, `idx_achievement_def_active_cat` | Shared Catalog / Rules |
| `activity_events` | 30 | `_id_`, `idx_activity_events_user_occurred`, `idx_activity_events_user_type_occurred`, `idx_activity_events_media_occurred` | User Activity |
| `admin_audit_logs` | 5 | `_id_`, `idx_admin_audit_created`, `idx_admin_audit_admin_created`, `idx_admin_audit_action_created`, `idx_admin_audit_target` | Admin Audit Trail |
| `app_cache` | 0 | `_id_`, `uq_app_cache_key`, `ttl_app_cache_expires_at`, `idx_app_cache_ns_owner` | Ephemeral Cache |
| `background_jobs` | 394 | `_id_`, `idx_bg_jobs_status_created`, `uq_bg_jobs_active_idempotency`, `idx_bg_jobs_created_desc` | Background Worker Queue |
| `chat_realtime_events` | 111* | `_id_`, `idx_chat_events_conv_id`, `ttl_chat_events_expires` | Ephemeral Chat SSE Events |
| `collections` | 1 | `_id_`, `idx_collections_user_updated`, `idx_collections_visibility_updated`, `uq_collections_share_slug`, `idx_collections_user_title_lower` | User Lists / Watchlists |
| `comment_likes` | 0 | `_id_`, `uq_comment_likes_user_comment`, `idx_comment_likes_comment_created` | User Social Reactions |
| `communities` | 3 | `_id_`, `idx_communities_visibility_members`, `idx_communities_owner` | User-Created Communities |
| `community_members` | 4 | `_id_`, `uq_community_members_comm_user`, `idx_community_members_user` | Community Memberships |
| `community_membership_requests` | 0 | `_id_`, `uq_community_requests_comm_user`, `idx_community_requests_status` | Community Join Requests |
| `content_reports` | 0 | `_id_`, `idx_content_reports_status_created`, `idx_content_reports_target`, `idx_content_reports_reporter` | Moderation Reports |
| `conversation_members` | 17 | `_id_`, `uq_conv_members_conv_user`, `idx_conv_members_user_joined` | Chat Membership State |
| `conversations` | 12 | `_id_`, `uq_conversations_direct_key`, `idx_conversations_participants_last_msg`, `idx_conversations_community_channel` | DM / Group / Channel Threads |
| `follow_requests` | 0 | `_id_`, `uq_follow_requests_pair`, `idx_follow_requests_target_status` | Social Follow Requests |
| `integration_configs` | 0 | `_id_`, `uq_integration_provider`, `idx_integration_updated_at` | Admin Integrations Config |
| `messages` | 26 | `_id_`, `idx_messages_conv_created`, `idx_messages_sender_created` | Chat Messages |
| `monthly_challenges` | 5 | `_id_`, `uq_challenges_id_period`, `idx_challenges_period_active` | Shared Catalog / Challenges |
| `movie_cache` | 70 | `_id_`, `uq_movie_cache_key`, `ttl_movie_cache_expires_at` | Shared TMDB/Media Cache |
| `movie_features` | 91 | `_id_`, `uq_movie_features_media_tmdb`, `idx_movie_features_media_genres`, `idx_movie_features_normalized_tags`, `idx_movie_features_year_popularity`, `idx_movie_features_updated_at` | Shared Catalog Metadata |
| `notifications` | 46 | `_id_`, `idx_notifications_recipient_created`, `idx_notifications_recipient_unread`, `uq_notifications_dedup` | User Notifications |
| `oauth_transactions` | 2–4* | `_id_`, `uq_oauth_tx_state_hash`, `ttl_oauth_tx_expires_at` | Ephemeral OAuth Nonce/State |
| `quiz_questions` | 31 | `_id_`, `uq_quiz_question_id`, `idx_quiz_questions_media_status_diff`, `idx_quiz_questions_related_status`, `idx_quiz_questions_created`, `idx_quiz_questions_status_created` | Shared Quiz Question Bank |
| `quiz_rooms` | 7 | `_id_`, `uq_quiz_room_code`, `idx_quiz_rooms_host_created`, `idx_quiz_rooms_invited_status`, `idx_quiz_rooms_participant_status`, `idx_quiz_rooms_participant_completed` | User Quiz Battle Sessions |
| `recommendation_feedback` | 18 | `_id_`, `uq_rec_feedback_user_media_tmdb`, `idx_rec_feedback_user_type_updated` | User Recommendation Signals |
| `review_comments` | 2 | `_id_`, `idx_review_comments_review_parent_created`, `idx_review_comments_parent_status_created`, `idx_review_comments_user_created` | User Review Comments |
| `review_likes` | 1 | `_id_`, `uq_review_likes_user_review`, `idx_review_likes_review_created` | User Review Likes |
| `reviews` | 4 | `_id_`, `idx_reviews_user_media_status`, `idx_reviews_media_created`, `idx_reviews_user_created`, `uq_reviews_active_lock` | User Reviews & Ratings |
| `sessions` | 65 | `_id_`, `uq_sessions_token_hash`, `idx_sessions_user_id`, `ttl_sessions_expires_at` | Auth Sessions |
| `system_settings` | 3 | `_id_` | Shared Platform Settings |
| `user_achievements` | 270 | `_id_`, `uq_user_achievements_pair`, `idx_user_achievements_unlocked` | User Unlocked Achievements |
| `user_challenges` | 0 | `_id_`, `uq_user_challenges_pair`, `idx_user_challenges_period_completed` | User Challenge Progress |
| `user_follows` | 10 | `_id_`, `uq_follows_pair`, `idx_follows_following_created`, `idx_follows_follower_created` | Social Follow Graph |
| `user_gists` | 8 | `_id_`, `uq_user_gists_user_id`, `idx_user_gists_updated_at` | User Gist 6.0 Summaries |
| `user_movie_states` | 21 | `_id_`, `uq_user_movie_state_item`, `idx_user_movie_state_watched`, `idx_user_movie_state_watchlist`, `idx_user_movie_state_liked`, `idx_user_movie_state_media_rating` | User Watched / Watchlist / Likes / Ratings |
| `user_preferences` | 3 | `_id_`, `uq_user_preferences_user_id`, `idx_user_preferences_updated_at` | User Onboarding & Taste Preferences |
| `user_taste_contributions` | 0 | `_id_`, `uq_user_taste_contribs_user_media_tmdb`, `idx_user_taste_contribs_user_baseline` | User Taste Contributions |
| `user_taste_profiles` | 18 | `_id_`, `uq_user_taste_profiles_user_id`, `idx_user_taste_profiles_updated_at` | User Taste Profiles |
| `users` | 18 | `_id_`, `uq_users_email`, `uq_users_username_lower`, `idx_users_account_status`, `uq_users_google_id` | User Accounts |
| `verdicts` | 4 | `_id_`, `uq_verdicts_verdict_id`, `idx_verdicts_active_order` | Shared Verdict Definitions |

*\*`chat_realtime_events` and `oauth_transactions` have TTL indexes and fluctuate naturally during active traffic.*

---

## 3. Account Classification & Counts (`users`: 18 Total)

| Classification | Count | Role | Auth Provider / Credentials | Action |
| :--- | ---: | :--- | :--- | :--- |
| `cinemate_admin` (`6b23a88333e6f103b78946ad`) | 1 | `admin` | `password` (`has_pw=true`, `has_google_id=false`, `status=active`) | **PRESERVE** |
| Other Admin / Moderator / System Accounts | 0 | — | — | None exist |
| Google OAuth-linked RAID Accounts | 10 | `user` | `google` (7 explicit, 3 legacy `None` with `google_id`, `email_verified=true`) | **DELETE** |
| Personal Email/Password RAID Accounts | 3 | `user` | `password` (`has_pw=true`, `has_google_id=false`) | **DELETE** |
| QA Synthetic Accounts (`qa_*`) | 4 | `user` | `password` (`has_pw=true`, `has_google_id=false`) | **DELETE** |
| **Total** | **18** | — | — | **1 Preserve / 17 Delete** |

- **External Assets:** `1` non-admin user has a `profile_picture_public_id` in Cloudinary (`admin_pic = 0`).

---

## 4. Admin Authentication & `cinemate_admin` Preservation Verification

Verified against `backend/app/services/auth_service.py`, `backend/app/models/user_model.py`, `backend/app/routes/admin_routes.py`, and `backend/app/middleware/`:
- **Admin Role Storage:** Stored directly on the `users` document (`role: "admin"`, `account_status: "active"`, `password_hash`, `username_lower: "cinemate_admin"`). `VALID_ROLES` is `frozenset({"user", "admin"})`.
- **Route & Login Enforcement:**
  - `authenticate_password_user(..., require_admin=True)` verifies `user_doc.get("role") == "admin"` and `account_status == "active"`, then issues a `sessions` document (`user_id`, `token_hash`, `csrf_token_hash`).
  - Admin endpoints in `admin_routes.py` are guarded by `require_auth` + `require_roles("admin")`.
- **Admin-Linked Records in `cinemate_db` (Must Be Preserved):**
  - `users`: `1` (`cinemate_admin`, `6b23a88333e6f103b78946ad`)
  - `sessions`: `9` (sessions belonging to `cinemate_admin`; optionally keep active or let natural TTL handle them)
  - `user_achievements`: `20` (for `cinemate_admin`)
  - `user_gists`: `1` (for `cinemate_admin`)
  - `user_taste_profiles`: `1` (for `cinemate_admin`)
  - `admin_audit_logs`: `5` (`admin_id == 6b23a88333e6f103b78946ad`, `target_type == "system"`)
  - `system_settings`: `3` total (`ai_config` and `featured_catalog` have `updated_by == 6b23a88333e6f103b78946ad`; `maintenance_lease` has `updated_by: None`)
- `cinemate_admin` has **0** communities, **0** conversations/messages, **0** quiz rooms, **0** reviews, **0** collections, and **0** user_movie_states.

---

## 5. User-Data Dependency Map & Proposed Deletion Scope

Every record below is keyed to the **17 non-admin `users` IDs** (strictly excluding `cinemate_admin` `6b23a88333e6f103b78946ad`):

| Collection | Total Docs | Preserve (`cinemate_admin` / Shared) | Delete (Non-Admin User Scope) | Reference Fields Checked |
| :--- | ---: | ---: | ---: | :--- |
| `users` | 18 | 1 (`cinemate_admin`) | **17** | `_id != 6b23a88333e6f103b78946ad` |
| `activity_events` | 30 | 0 | **30** | `user_id` |
| `collections` | 1 | 0 | **1** | `user_id` |
| `communities` | 3 | 0 | **3** | `owner_id` |
| `community_members` | 4 | 0 | **4** | `user_id` / `community_id` |
| `conversations` | 12 | 0 | **12** | `6` DM/group (`participant_ids`/`creator_id`), `6` community channels (`community_id`/`creator_id`) |
| `conversation_members` | 17 | 0 | **17** | `user_id` / `conversation_id` |
| `messages` | 26 | 0 | **26** | `sender_id` / `conversation_id` |
| `chat_realtime_events` | ~104–111 | 0 | **All (`~104–111`)** | `conversation_id` / `actor_id` (0 admin actor events) |
| `notifications` | 46 | 0 | **46** | `recipient_id` / `sender_id` |
| `quiz_rooms` | 7 | 0 | **7** | `host_id` / `participant_ids` |
| `recommendation_feedback` | 18 | 0 | **18** | `user_id` |
| `review_comments` | 2 | 0 | **2** | `user_id` |
| `review_likes` | 1 | 0 | **1** | `user_id` |
| `reviews` | 4 | 0 | **4** | `user_id` |
| `sessions` | 65 | **9** (`cinemate_admin`) | **56** | `user_id != 6b23a88333e6f103b78946ad` |
| `user_achievements` | 270 | **20** (`cinemate_admin`) | **250** | `user_id != 6b23a88333e6f103b78946ad` |
| `user_follows` | 10 | 0 | **10** | `follower_id` / `following_id` |
| `user_gists` | 8 | **1** (`cinemate_admin`) | **7** | `user_id != 6b23a88333e6f103b78946ad` |
| `user_movie_states` | 21 | 0 | **21** | `user_id` |
| `user_preferences` | 3 | 0 | **3** | `user_id` |
| `user_taste_profiles` | 18 | **1** (`cinemate_admin`) | **17** | `user_id != 6b23a88333e6f103b78946ad` |
| `oauth_transactions` | 2–4 | 0 | **2–4** (optional; TTL auto-expires) | Ephemeral OAuth state |
| *Empty user-scoped collections* (`comment_likes`, `community_membership_requests`, `content_reports`, `follow_requests`, `user_challenges`, `user_taste_contributions`) | 0 | 0 | **0** | Verified empty |
| **Cloudinary Assets** | 1 | 0 | **1** (`profile_picture_public_id` on 1 non-admin user) | `users.profile_picture_public_id` |

---

## 6. Shared-Data Preservation Scope

These collections contain **zero** non-admin user-owned records and **must remain untouched**:
- `achievement_definitions` (20)
- `monthly_challenges` (5)
- `movie_cache` (70)
- `movie_features` (91)
- `quiz_questions` (31)
- `verdicts` (4)
- `system_settings` (3 — including `ai_config`, `featured_catalog`, `maintenance_lease`)
- `admin_audit_logs` (5)
- `background_jobs` (394)
- `integration_configs` (0)
- `app_cache` (0)

---

## 7. Re-Registration, Cascading Logic & Risk Assessment

1. **Can deleted emails/Google accounts register again cleanly?**
   - **Yes.** On `users`, uniqueness is enforced by `uq_users_email`, `uq_users_username_lower`, and `uq_users_google_id` (`sparse: True`). `register_user()` (`auth_service.py`) and Google OAuth (`google_oauth_service.py`) only check `users` for existing `email` / `username_lower` / `google_id`. Deleting the `users` document completely frees those keys for fresh registration or Google Sign-In.
   - **Google Account Safety:** RAID only stores a `google_id` (`sub`) and `email` in `users`. Deleting the MongoDB document never deletes or modifies the user's Google account.
2. **Cascading Deletion & Background Jobs:**
   - Verified `backend/app/services/job_service.py`: the background worker only executes `expired_quiz_cleanup` (cancels expired `lobby` quiz rooms), `cache_cleanup` (deletes expired `movie_cache` and `app_cache`), `spotlight_prewarm`, `taste_recalculate`, and `gist_regenerate`.
   - **No** automated cascading user-deletion job exists that could accidentally wipe shared catalog/settings data.
   - **Risk:** If a `taste_recalculate` or `gist_regenerate` job were queued for a deleted user, it would fail harmlessly; currently `0` pending jobs exist in `background_jobs` (all 394 are `completed`).
3. **Orphaned Records:**
   - Verified **0** orphaned user references across all 40 collections and **0** orphaned `conversation_id` entries in `chat_realtime_events`.
   - **Risk if partial cleanup is run:** Deleting `users` without deleting `communities`, `conversations` (including `channel` conversations linked via `community_id`), `quiz_rooms`, or `reviews` would leave orphaned references. Using the full scoped deletion list above prevents any orphans.

---

## 8. Exact Proposed Cleanup Procedure (For Future Authorized Execution)

1. **Pre-Cleanup Backup (Mandatory):**
   - Export all `17` target `users` documents and all target child documents (grouped by collection, using `bson.json_util` to preserve `ObjectId` and `datetime` types) into a timestamped backup directory outside the Git repository.
   - Download and back up the `1` non-admin Cloudinary avatar asset (`profile_picture_public_id`) with its metadata.
2. **Safety Assertions Before Any Delete:**
   - Re-verify `cinemate_admin` ObjectId (`6b23a88333e6f103b78946ad`) is explicitly excluded from every delete query (`{"_id": {"$ne": admin_oid}}` / `{"user_id": {"$nin": [admin_oid, str(admin_oid)]}}`).
   - Re-verify shared collections (`achievement_definitions`, `monthly_challenges`, `movie_cache`, `movie_features`, `quiz_questions`, `verdicts`, `system_settings`, `admin_audit_logs`, `background_jobs`) are not in the deletion list.
3. **Scoped Deletion:**
   - Delete non-admin child records across the collections listed in Section 5 (handling both `ObjectId` and string `user_id` representations where applicable, and deleting community channels via `community_id`).
   - Delete the `1` non-admin Cloudinary profile image asset.
   - Delete the `17` non-admin documents from `users`.

---

## 9. Post-Cleanup Verification Steps

1. Confirm `db.users.count_documents({}) == 1` and the sole remaining document is `cinemate_admin` (`role: "admin"`, `account_status: "active"`).
2. Confirm `cinemate_admin` records remain intact (`sessions: 9`, `user_achievements: 20`, `user_gists: 1`, `user_taste_profiles: 1`, `admin_audit_logs: 5`, `system_settings: 3`).
3. Confirm all shared catalog/config collections retain exact pre-cleanup counts (`achievement_definitions: 20`, `monthly_challenges: 5`, `movie_cache: 70`, `movie_features: 91`, `quiz_questions: 31`, `verdicts: 4`).
4. Confirm `0` orphaned user references remain across all 40 collections.
5. Verify `cinemate_admin` login and `/admin` dashboard access still succeed, and verify a fresh user registration / Google OAuth sign-in creates a clean new account with onboarding.

---

*Awaiting explicit user authorization before creating backups or executing any database cleanup.*
