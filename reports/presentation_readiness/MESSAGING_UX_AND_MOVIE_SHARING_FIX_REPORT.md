# RAID — Messaging UX & Movie Sharing Fix Report

## 1. Root Causes

### Issue 1: First-Contact DM Experience
- `DirectMessagesSidebar.jsx` lacked a visible **+ New Message** button and had a passive `"No direct messages yet."` empty state with no CTA.
- `ConversationView.jsx` empty state had no `"Start New Message"` action button.
- `ProfilePage.jsx` and `FriendsPage.jsx` (`UserDiscoveryCard`) had no **Message** button/link to initiate a DM directly from a discovered user's card or profile.
- `MessagesPage.jsx` did not handle `/messages?to=<userId>` deep links.

### Issue 2: Movie Sharing Title Card Showing `"Film"` Fallback
- In `backend/app/services/attachment_service.py`:
  1. `_validate_media_attachment` stored `poster_path: None` whenever a request omitted `poster_path`, without checking `movie_cache` for cached TMDB metadata.
  2. `_validate_poster_path` rejected full TMDB URLs (`https://image.tmdb.org/t/p/...`) because of `"://"` instead of extracting the relative `/poster.jpg` path.
- In `frontend/src/components/chat/CompactAttachment.jsx`:
  - When an attachment had `poster_path: null` (or omitted `release_year`/`genres`), `CompactAttachment` immediately rendered the `"Film"` / `"TV"` placeholder instead of lazily hydrating metadata from `fetchMovieDetails` / `fetchTvDetails` (via the shared `requestCache`).

## 2. Files Changed
- **Frontend Source (`6` files):**
  - `frontend/src/components/chat/DirectMessagesSidebar.jsx` (`+ New Message` header button, empty-state `"Start a conversation"` CTA, `focusSearchNonce` focus handling)
  - `frontend/src/components/chat/ConversationView.jsx` (`"Start New Message"` empty-state CTA)
  - `frontend/src/pages/MessagesPage.jsx` (`/messages?to=<userId>` deep-link handler + `focusSearchNonce` wiring)
  - `frontend/src/pages/ProfilePage.jsx` (`Message` link button on other users' profiles)
  - `frontend/src/pages/FriendsPage.jsx` (`Message` link button on `UserDiscoveryCard`)
  - `frontend/src/components/chat/CompactAttachment.jsx` (`MediaAttachment` component with cached lazy TMDB hydration + `onError` fallback)
- **Backend Source (`1` file):**
  - `backend/app/services/attachment_service.py` (TMDB URL normalization in `_validate_poster_path` + `movie_cache` hydration in `_validate_media_attachment`)
- **Regression Tests (`3` files):**
  - `backend/tests/test_stage4_interactions.py`
  - `frontend/src/Stage4Interactions.test.jsx`
  - `frontend/src/Stage2Messages.test.jsx`

## 3. Automated & Local Browser Verification Results
- **Backend (`.\.venv\Scripts\python.exe -m pytest -q`):** **221 passed, 0 failed, 0 skipped** (`66.63s`)
- **Frontend (`npm test -- --maxWorkers=2`):** **25 test files passed, 93 tests passed, 0 failed, 0 skipped** (`38.44s`)
- **Production Build (`npm run build`):** **Passed** (`140 modules transformed`, `2.29s`)
- **Local Two-Account Browser Verification (`http://localhost:5173/`, `@qa_e2e_a_047404` & `@qa_e2e_b_047404`):**
  - **Issue 1 (`PASS`):** `/friends` `Message` button -> `/messages?to=` -> DM reuse + reload persistence; `+ New Message` focus on desktop (`1280x800`) and mobile (`375x812`).
  - **Issue 2 (`PASS`):** Previously stored `Avengers: Endgame` card hydrated real TMDB poster (`2019 · Adventure · Movie`, links to `/movies/299534`); newly shared `Game of Thrones` TV card persisted across reload with real TMDB poster (`2011 · TV`, links to `/tv/1399`); verified on both Account A and Account B with `0` console errors and `0` failed API requests.

## 4. Remaining Limitations
- Changes are verified locally only and have **not** yet been committed, pushed, or deployed to Vercel/Render (live production verification awaits your deployment approval).
- On mobile (`375x812`), the top navbar username pill still slightly truncates long usernames (`@qa_e2e_a_...`), though the DM sidebar, `+ New Message`, and user search operate cleanly.
