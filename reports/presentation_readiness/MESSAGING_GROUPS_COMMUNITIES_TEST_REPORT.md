# RAID — Messaging, Groups & Communities Two-Account E2E Test Report

**Test Accounts (Live Production Synthetic):**
- Account A: `@qa_e2e_a_047404` (`qa_e2e_a_047404@example.com`)
- Account B: `@qa_e2e_b_047404` (`qa_e2e_b_047404@example.com`)

## 1. Live Production API E2E Results (`https://cinemate-backend-prod.onrender.com`)

| Area | Check | HTTP / Result | Status |
|---|---|---|---|
| Registration | Register A & B via `POST /api/auth/register` | `201`, `201` | PASS |
| User Search | `GET /api/users/search?q=qa_e2e_b_047404` | `200`, `1` match | PASS |
| DM & Request | `POST /api/chat/conversations/direct` -> `POST .../request/accept` | `201 (pending)` -> `200` | PASS |
| DM Messages | Text (`Hello B from A`) + Movie attachment (`299534`) | `201`, `201` | PASS |
| Read Receipt | `POST /api/chat/conversations/<id>/read` | `200` | PASS |
| Validation & AuthZ | Invalid attachment -> `400`; Unauthenticated `GET .../messages` -> `401` | `400`, `401` | PASS |
| Group Chat | `POST /api/chat/conversations/group` + A & B messages (`msgs=2`) | `201`, `201`, `201` | PASS |
| Communities | Create (`201`, 2 channels), B discovers (`200`), B joins (`200`), A & B channel messages (`201`, `201`, `count=2`), B forbidden delete (`403`), B leaves (`200`) | All expected codes | PASS |

## 2. Live Browser Two-Account E2E Results (`https://raid-movies.vercel.app/`)

- **Account A Browser Session (`23fd6ad6-95e0-422f-b19f-9f34b2cd6a86`):**
  - Verified persisted DM messages & `Avengers: Endgame` attachment, sent `"Browser A DM check"`, added `👍` reaction (`👍 1`).
  - Verified persisted group messages in `"QA Group 7404"`, sent `"Browser A Group check"`.
  - Created public community `"QA Live Browser Club"`, sent `"Hello from Browser A in channel!"` in `#general`, reloaded and verified persistence.
  - **0 console errors, 0 failed network requests.**
- **Account B Browser Session (`820afa9f-28d2-4957-92f5-c29c66e294cb`):**
  - Logged in as `qa_e2e_b_047404`, verified A's DM & `👍` reaction, replied `"Browser B DM reply"`, reloaded to confirm persistence.
  - Verified A's group message in `"QA Group 7404"`, replied `"Browser B Group reply"`, reloaded to confirm persistence.
  - Discovered and joined `"QA Live Browser Club"`, verified A's channel message, replied `"Hello A from Browser B!"`, added `👍 1` reaction, reloaded to confirm persistence.
  - Verified `/notifications` (`Alerts 3`: message request, DM message, group message).
  - **0 console errors, 0 failed network requests.**

## 3. Issues Discovered During Live Two-Account Browser Testing

1. **Email Login Rejected on `/login`:** `qa_e2e_a_047404@example.com` returned `"Invalid username/email or password."` while username `qa_e2e_a_047404` succeeded. (Requires investigation before presentation if email login is expected for newly registered accounts.)
2. **Mobile (`375x812`) Conversation `Send` Button Clipped:** Inside `#general` on mobile, the `Send` button (`right=399px`) overflows past the `375px` viewport edge.
3. **5.5-Hour Timestamp Shift:** Optimistic newly sent messages show local IST time (`11:09 PM`) and shift `-5.5h` (`05:36 PM`) on reload from server (naive UTC timestamp missing `Z` suffix when serialized).
4. **Stale URL & Reload Behavior on Communities:** Navigating into Communities/channels does not update `/messages/<convId>`, so reloading resets the right pane or leaves an empty prompt at `862x818`.
5. **Left Icon Rail Horizontal Scrollbar & Mobile Username Truncation:** `Communication navigation` rail shows a horizontal scrollbar; mobile header truncates long usernames (`@qa_e2e_a_`).
6. **Attachment Poster Placeholder:** `Avengers: Endgame` attachment in DM showed `"Film"` placeholder instead of TMDB poster image.
