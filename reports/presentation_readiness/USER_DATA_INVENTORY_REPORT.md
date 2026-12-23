# RAID — Production MongoDB User Data Inventory (Read-Only)

- **Database:** `cinemate_db` on MongoDB Atlas (inspected read-only; zero modifications performed)
- **Total Collections:** `40`

## 1. Registered User Accounts (`users`: 15 total)

| Category | Count | Usernames / Roles | Auth Provider | Notes |
|---|---:|---|---|---|
| Personal / Legacy Non-Google | 3 | `actshit`, `Billu_Backchodh`, `Akshith_Garipally` | `None` (password/legacy) | `actshit` has 1 Cloudinary avatar (`cinemate/profile_pictures/user_6b2049e467fcfd89df1ac947`) |
| Google-Linked Personal | 7 | `Rufaaah`, `Nalla_kamalam`, `kishore`, `Rakshith`, `Mamatha`, `None` (`pra***@gmail.com`), `Frameflow` | `google` (`google_sub` stored) | Real Gmail identities linked in `users` |
| Admin Account | 1 | `cinemate_admin` (`adm***@cinemate.local`) | `password` (`role=admin`) | **Confirm before deletion:** delete & re-bootstrap or preserve admin |
| Synthetic QA Accounts | 4 | `qa_raid_9471`, `qa_fix_dbv1n9`, `qa_e2e_a_047404`, `qa_e2e_b_047404` | `password` | Created during QA & two-account E2E tests |

## 2. Collection-by-Collection Classification & Counts

### A. User-Owned / User-Generated Collections (Target for Reset)
| Collection | Documents | Ownership / Relationship |
|---|---:|---|
| `users` | 15 | User profiles, credentials, `google_sub` mappings |
| `sessions` | 53 | Active/expired session & CSRF tokens |
| `oauth_transactions` | 3 | Ephemeral OAuth state/nonce records |
| `user_preferences` | 3 | Genre/language/region onboarding preferences |
| `user_taste_profiles` | 15 | Computed user taste vectors |
| `user_taste_contributions` | 0 | Taste contribution records |
| `user_movie_states` | 21 | Watched, rewatch, watchlist, like flags |
| `user_gists` | 7 | Generated Gist 6.0 personalities |
| `user_achievements` | 210 | Unlocked user achievement progress |
| `user_challenges` | 0 | Joined monthly challenge records |
| `user_follows` | 10 | Follower/following edges |
| `follow_requests` | 0 | Pending private follow requests |
| `collections` | 1 | User-created movie/TV collections |
| `reviews` | 4 | User reviews & ratings |
| `review_comments` | 2 | Comments on reviews |
| `review_likes` | 1 | Likes on reviews |
| `comment_likes` | 0 | Likes on comments |
| `verdicts` | 4 | User movie/TV verdicts |
| `activity_events` | 30 | Social feed activity events |
| `notifications` | 40 | User notifications |
| `recommendation_feedback` | 18 | Thumbs/feedback on recommendations |
| `quiz_rooms` | 7 | Movie Battle rooms & scores |
| `conversations` | 10 | DM, group, and community channel conversations |
| `conversation_members` | 13 | Participant memberships & read markers |
| `messages` | 21 | Chat messages, attachments, reactions |
| `chat_realtime_events` | 60 | Ephemeral SSE event log |
| `communities` | 3 | User-created communities |
| `community_members` | 4 | Community memberships |
| `community_membership_requests` | 0 | Pending private community join requests |
| `content_reports` | 0 | Moderation reports |
| `admin_audit_logs` | 5 | Admin audit trail |
| **Subtotal (User-Owned)** | **560** | Across 31 user/social/admin collections |

### B. Shared Platform / Catalog / Config Collections (TO PRESERVE)
| Collection | Documents | Purpose |
|---|---:|---|
| `movie_cache` | 20 | Cached TMDB movie/TV metadata |
| `movie_features` | 91 | Extracted movie/TV feature vectors |
| `quiz_questions` | 31 | Cached Movie Battle trivia questions |
| `achievement_definitions` | 20 | Platform achievement definitions |
| `monthly_challenges` | 5 | Platform monthly challenges |
| `system_settings` | 3 | Opening sound & platform settings |
| `integration_configs` | 0 | Encrypted API integration configs |
| `app_cache` | 0 | Shared app cache |
| `background_jobs` | 382 | Worker job records (preserve or prune completed user jobs only) |
| **Subtotal (Preserved)** | **552** | Catalog, definitions & config preserved intact |

### C. External Storage Assets (Cloudinary)
- `1` user-uploaded avatar (`cinemate/profile_pictures/user_6b2049e467fcfd89df1ac947` on user `actshit`).
