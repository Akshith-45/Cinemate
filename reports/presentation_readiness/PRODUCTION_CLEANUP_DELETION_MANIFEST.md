# RAID — Complete Fresh-Launch Reset: Deletion & Preservation Manifest

**Date:** 2026-12-24
**Database:** `cinemate_db` (MongoDB Atlas)
**External Storage:** Cloudinary (`cinemate/profile_pictures`)
**Status:** **PENDING EXPLICIT FINAL APPROVAL** (No writes, deletions, backups, commits, pushes, or deployments performed)

---

## 1. Storage Systems Discovered

Inspected the entire `CineMate/backend/app/` codebase and `cinemate_db`:
1. **MongoDB Atlas (`cinemate_db`):** 40 collections total.
2. **Cloudinary (`cloudinary_service.py`):** Used exclusively for user profile pictures (`folder: "cinemate/profile_pictures"`).
3. **No other external storage:** No AWS S3 (`boto3`), Redis, MongoDB GridFS, or persistent local upload directories are used.

---

## 2. Complete 40-Collection Deletion & Preservation Manifest

**Preserved Admin Account:** `cinemate_admin` (`_id: ObjectId("6b23a88333e6f103b78946ad")`, `role: "admin"`, `account_status: "active"`).

| # | Collection | Live Count | Delete Count | Preserve Count | Ownership / Classification | Exact Deletion Rule |
|---:|---|---:|---:|---:|---|---|
| 1 | `users` | 18 | **17** | **1** | 1 `cinemate_admin` + 10 Google OAuth + 3 personal password + 4 `qa_*` | `_id != ObjectId("6b23a88333e6f103b78946ad")` |
| 2 | `activity_events` | 30 | **30** | 0 | 100% non-admin user watch/activity events | `user_id` not `cinemate_admin` |
| 3 | `collections` | 1 | **1** | 0 | 100% non-admin user collection | `user_id` not `cinemate_admin` |
| 4 | `communities` | 3 | **3** | 0 | 100% non-admin user-created communities | `owner_id` not `cinemate_admin` |
| 5 | `community_members` | 4 | **4** | 0 | 100% non-admin community memberships | `user_id` not `cinemate_admin` |
| 6 | `community_membership_requests` | 0 | 0 | 0 | Empty user-scoped collection | Safe no-op / delete non-admin |
| 7 | `conversations` | 12 | **12** | 0 | 6 DM/group + 6 community channel threads (0 admin) | `participant_ids` / `creator_id` / `community_id` not `cinemate_admin` |
| 8 | `conversation_members` | 17 | **17** | 0 | 100% non-admin chat member state | `user_id` not `cinemate_admin` |
| 9 | `messages` | 26 | **26** | 0 | 100% non-admin messages (incl. 9 with embedded media/GIF attachments) | `sender_id` / `conversation_id` not `cinemate_admin` |
| 10 | `chat_realtime_events` | 75* | **75*** | 0 | Ephemeral SSE events for non-admin conversations | `conversation_id` in deleted conversations |
| 11 | `notifications` | 46 | **46** | 0 | 100% non-admin notifications | `recipient_id` / `sender_id` not `cinemate_admin` |
| 12 | `quiz_rooms` | 7 | **7** | 0 | 100% non-admin Quiz Battle rooms/history | `host_id` / `participant_ids` not `cinemate_admin` |
| 13 | `recommendation_feedback` | 18 | **18** | 0 | 100% non-admin recommendation signals | `user_id` not `cinemate_admin` |
| 14 | `reviews` | 4 | **4** | 0 | 100% non-admin reviews & ratings | `user_id` not `cinemate_admin` |
| 15 | `review_comments` | 2 | **2** | 0 | 100% non-admin review comments | `user_id` not `cinemate_admin` |
| 16 | `review_likes` | 1 | **1** | 0 | 100% non-admin review likes | `user_id` not `cinemate_admin` |
| 17 | `comment_likes` | 0 | 0 | 0 | Empty user-scoped collection | Safe no-op / delete non-admin |
| 18 | `sessions` | 65 | **56** | **9** | 9 `cinemate_admin` sessions + 56 non-admin sessions | `user_id` not `cinemate_admin` |
| 19 | `user_achievements` | 270 | **250** | **20** | 20 `cinemate_admin` + 250 non-admin | `user_id` not `cinemate_admin` |
| 20 | `user_challenges` | 0 | 0 | 0 | Empty user-scoped collection | Safe no-op / delete non-admin |
| 21 | `user_follows` | 10 | **10** | 0 | 100% non-admin follow graph | `follower_id` / `following_id` not `cinemate_admin` |
| 22 | `follow_requests` | 0 | 0 | 0 | Empty user-scoped collection | Safe no-op / delete non-admin |
| 23 | `user_gists` | 8 | **7** | **1** | 1 `cinemate_admin` + 7 non-admin | `user_id` not `cinemate_admin` |
| 24 | `user_movie_states` | 21 | **21** | 0 | 100% non-admin watched/watchlist/likes/ratings | `user_id` not `cinemate_admin` |
| 25 | `user_preferences` | 3 | **3** | 0 | 100% non-admin onboarding/taste preferences | `user_id` not `cinemate_admin` |
| 26 | `user_taste_contributions` | 0 | 0 | 0 | Empty user-scoped collection | Safe no-op / delete non-admin |
| 27 | `user_taste_profiles` | 18 | **17** | **1** | 1 `cinemate_admin` + 17 non-admin | `user_id` not `cinemate_admin` |
| 28 | `content_reports` | 0 | 0 | 0 | Empty moderation reports collection | Safe no-op / delete non-admin |
| 29 | `oauth_transactions` | 0* | 0* | 0 | Ephemeral OAuth state/nonce (TTL) | Optional: delete expired/all before cutover |
| 30 | `app_cache` | 0 | 0 | 0 | Ephemeral app cache (TTL) | Optional: delete user-scoped `owner_id` entries |
| 31 | `achievement_definitions` | 20 | 0 | **20** | Shared achievement rules | **PRESERVE 100%** |
| 32 | `monthly_challenges` | 5 | 0 | **5** | Shared challenge definitions | **PRESERVE 100%** |
| 33 | `movie_cache` | 70 | 0 | **70** | Shared TMDB/media cache | **PRESERVE 100%** |
| 34 | `movie_features` | 91 | 0 | **91** | Shared catalog & recommendation features | **PRESERVE 100%** |
| 35 | `quiz_questions` | 31 | 0 | **31** | Shared Quiz Battle question bank | **PRESERVE 100%** |
| 36 | `verdicts` | 4 | 0 | **4** | Shared verdict definitions | **PRESERVE 100%** |
| 37 | `system_settings` | 3 | 0 | **3** | `ai_config`, `featured_catalog`, `maintenance_lease` | **PRESERVE 100%** |
| 38 | `admin_audit_logs` | 5 | 0 | **5** | Admin audit trail (`admin_id = cinemate_admin`) | **PRESERVE 100%** |
| 39 | `background_jobs` | 394 | 0 | **394** | Completed operational maintenance/prewarm jobs | **PRESERVE** (see Section 4) |
| 40 | `integration_configs` | 0 | 0 | 0 | Admin integration configuration | **PRESERVE 100%** |

*\*TTL-backed collections (`chat_realtime_events`, `oauth_transactions`) vary naturally with live traffic.*

---

## 3. External Assets (Cloudinary)

- **Found:** **1** non-admin user (`6b2049e467fcfd89df1ac947`) has a `profile_picture_public_id` stored in Cloudinary under `cinemate/profile_pictures`.
- **Admin:** `cinemate_admin` has **0** Cloudinary profile images.
- **Communities:** `0` community `icon_url` / `banner_url` assets.
- **Action:** Back up the 1 non-admin Cloudinary image locally first, then delete it via `cloudinary.uploader.destroy(public_id, resource_type="image", invalidate=True)`.

---

## 4. Ambiguous / Review Items Before Execution

1. **`cinemate_admin` Derived Records (`user_achievements: 20`, `user_gists: 1`, `user_taste_profiles: 1`, `sessions: 9`):**
   - **Recommended:** Preserve all of `cinemate_admin`'s records so admin sessions and admin state remain untouched. (None of these are visible to new users.)
2. **`background_jobs` (`394` completed jobs):**
   - All `394` jobs are `status: "completed"` (`expired_quiz_cleanup`: 151, `cache_cleanup`: 151, `spotlight_prewarm`: 92). Safe to **preserve** as operational history, or optionally purge old completed jobs while keeping the collection & indexes intact.
3. **`movie_cache` (`70`) & `app_cache` (`0`):**
   - `movie_cache` holds shared TMDB catalog data — **preserve**. `app_cache` is currently `0` docs; safe to leave or clear user-owned entries (`owner_id != admin`).
4. **Deleted-Email & Google OAuth Re-Registration:**
   - Deleting the `17` non-admin `users` documents immediately frees `uq_users_email`, `uq_users_username_lower`, and `uq_users_google_id`, so previous email/password and Google OAuth users can re-register or sign in cleanly as brand-new first-time users. Actual Google accounts are never touched.

---

## 5. Exact Execution Sequence & Rollback Plan

1. **Pre-Reset Backup (Mandatory):**
   - Create a timestamped backup directory outside the Git repository.
   - Export all `17` target `users` documents and all target child documents (using `bson.json_util` to preserve `ObjectId` and `datetime` BSON types).
   - Download and archive the `1` non-admin Cloudinary profile image and its metadata.
2. **Pre-Delete Safety Guards:**
   - Assert `cinemate_admin` (`6b23a88333e6f103b78946ad`) exists, has `role == "admin"`, and is excluded from every delete filter.
   - Assert shared collections (`achievement_definitions`, `monthly_challenges`, `movie_cache`, `movie_features`, `quiz_questions`, `verdicts`, `system_settings`, `admin_audit_logs`, `integration_configs`) are not modified.
3. **Ordered Deletion:**
   - Delete non-admin child records in dependency order:
     1. `chat_realtime_events`, `messages`, `conversation_members`, `conversations`
     2. `community_membership_requests`, `community_members`, `communities`
     3. `review_likes`, `comment_likes`, `review_comments`, `reviews`, `collections`
     4. `notifications`, `user_follows`, `follow_requests`, `activity_events`
     5. `quiz_rooms`, `recommendation_feedback`, `user_movie_states`, `user_preferences`, `user_taste_contributions`, `user_taste_profiles`, `user_gists`, `user_achievements`, `user_challenges`, `content_reports`
     6. `sessions` (excluding `cinemate_admin`), `oauth_transactions` (if any)
   - Delete the `1` non-admin Cloudinary asset.
   - Delete the `17` non-admin `users` documents (`_id != ObjectId("6b23a88333e6f103b78946ad")`).
4. **Rollback Plan:**
   - Restore any or all exported BSON-JSON collection backups via `bson.json_util.loads` + `insert_many`, and re-upload the backed-up Cloudinary image if rollback is ever needed.

---

## 6. Post-Reset Verification Tests

1. `db.users.count_documents({}) == 1` and sole document is `cinemate_admin` (`role: "admin"`, `account_status: "active"`).
2. All user-scoped collections have `0` non-admin documents and `0` orphaned user references across all 40 collections.
3. Shared catalog/config counts match pre-reset baseline (`achievement_definitions: 20`, `monthly_challenges: 5`, `movie_cache: 70`, `movie_features: 91`, `quiz_questions: 31`, `verdicts: 4`, `system_settings: 3`, `admin_audit_logs: 5`).
4. `cinemate_admin` can log in and access `/admin` dashboard & settings.
5. A previously used email / Google account can register or sign in cleanly as a first-time user with onboarding, empty watchlist/reviews/messages, and full Discover catalog.

---

*STOPPED: Awaiting explicit final user approval before creating backups or executing the reset.*
