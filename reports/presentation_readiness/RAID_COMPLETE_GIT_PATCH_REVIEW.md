# RAID — Complete Pre-Release Git Patch Review

**Date:** 2026-12-24
**Repository:** `C:\Users\akshi\OneDrive\Documents\Movie Agent\CineMate`
**Branch:** `redesign/cinemate-ui-ux`
**Remote (`origin`):** `https://github.com/Akshith-45/Cinemate.git`
**Status:** Read-Only Complete Patch Artifact — **No staging, commits, pushes, deployments, or application edits performed**

---

## 1. Confirmation of No Changes Since Previous Review

Verified against `HEAD` immediately before generating this artifact:
- Modified tracked files: **16** (updated after fixing the pending-DM first-message race condition in `conversation_model.py` + `chat_service.py` + `test_communication_redesign.py`)
- `git diff --check` exit code: **0** (0 whitespace errors)
- Staged files: **0**
- Latest verified tests: **Backend `223 passed`**, **Frontend `95 passed` (26 files)**, **`vite build` succeeded (`0` warnings)**

```text
M backend/app/models/conversation_model.py
 M backend/app/services/attachment_service.py
 M backend/app/services/chat_service.py
 M backend/tests/test_communication_redesign.py
 M backend/tests/test_stage4_interactions.py
 M frontend/index.html
 M frontend/src/CommunicationRedesign.test.jsx
 M frontend/src/Stage2Messages.test.jsx
 M frontend/src/Stage4Interactions.test.jsx
 M frontend/src/components/chat/CompactAttachment.jsx
 M frontend/src/components/chat/ConversationView.jsx
 M frontend/src/components/chat/DirectMessagesSidebar.jsx
 M frontend/src/pages/FriendsPage.jsx
 M frontend/src/pages/MessagesPage.jsx
 M frontend/src/pages/ProfilePage.jsx
 M frontend/src/styles/global.css
?? frontend/src/LayoutMobileHeader.test.jsx
?? reports/presentation_readiness/
```

```text
backend/app/models/conversation_model.py           |    1 +
 backend/app/services/attachment_service.py         |   45 +-
 backend/app/services/chat_service.py               |   98 +-
 backend/tests/test_communication_redesign.py       |  123 +-
 backend/tests/test_stage4_interactions.py          |   60 +
 frontend/index.html                                |    6 +
 frontend/src/CommunicationRedesign.test.jsx        |   48 +
 frontend/src/Stage2Messages.test.jsx               |   37 +
 frontend/src/Stage4Interactions.test.jsx           |   41 +
 frontend/src/components/chat/CompactAttachment.jsx |  105 +-
 frontend/src/components/chat/ConversationView.jsx  |   22 +-
 .../src/components/chat/DirectMessagesSidebar.jsx  |   37 +-
 frontend/src/pages/FriendsPage.jsx                 |   25 +-
 frontend/src/pages/MessagesPage.jsx                |   22 +-
 frontend/src/pages/ProfilePage.jsx                 |   36 +-
 frontend/src/styles/global.css                     | 1895 +++-----------------
 16 files changed, 870 insertions(+), 1731 deletions(-)
```

---

## 2. File-by-File Explanations of Potentially Risky Changes

1. **`frontend/src/styles/global.css` (`+188/-1707`, net `-1,519` lines) — Risk: Low**
   - **Change:** Added Premium Cinematic typography tokens (`--font-heading`, `--font-body`), responsive heading/body scale, `button, input, select, textarea { font-family: inherit; }`, `.cm-nav-rail` / `.cm-composer-form` / `@media (max-width: 360px)` / `.profile-tabs` fixes, and removed the exact `1,519`-line earlier duplicate (`L3418–4936` == `L6559–8077`) while preserving the `@media (max-width: 640px)` closing brace.
   - **Risk & Mitigation:** Large line deletion in a shared stylesheet could break cascade or `@media` balance. Verified `100%` line-for-line equality before removal, preserved final cascade order (`L6559–8077` kept after `L4937–6558`), confirmed `vite build` produces `0` CSS/esbuild warnings (`77.12 kB`), and verified all 9 viewports (`320x740`–`1920x1080`) in browser.

2. **`backend/app/models/conversation_model.py` & `backend/app/services/chat_service.py` — Risk: Low**
   - **Change:** Added `initial_message_sent: False` on new pending direct conversations (`upsert_direct_conversation_record`) and `_claim_pending_initial_message_slot` in `chat_service.py` using atomic `find_one_and_update` (`initial_message_sent: {"$ne": True}` -> `$set: {"initial_message_sent": True}`) plus legacy message-count check (including soft-deleted messages) and rollback on unexpected `create_message_record` failure.
   - **Risk & Mitigation:** Eliminates the TOCTOU race condition and deleted-initial-message bypass. Covered by `test_communication_redesign.py` (`test_pending_dm_deleting_initial_message_and_invalid_payload_slot_handling` and `test_pending_dm_concurrent_first_message_attempts_allow_only_one`).

3. **`backend/app/services/attachment_service.py` (`+40/-5`) — Risk: Low**
   - **Change:** Normalizes full TMDB URLs in `_validate_poster_path` and adds best-effort `movie_cache` metadata hydration (`_lookup_cached_media_metadata`).
   - **Risk & Mitigation:** DB lookup inside attachment validation. Fails gracefully to `{}` outside app context or on error; covered by `test_stage4_interactions.py`.

4. **`frontend/src/components/chat/CompactAttachment.jsx` (`+89/-16`) — Risk: Low**
   - **Change:** Extracts `MediaAttachment` to hydrate missing poster/date/genre via `fetchMovieDetails`/`fetchTvDetails` with `AbortController`.
   - **Risk & Mitigation:** Extra client-side TMDB/backend call only when `poster_path` is absent; aborted on unmount and covered by `Stage4Interactions.test.jsx`.

5. **`frontend/src/pages/MessagesPage.jsx` (`+21/-1`), `ConversationView.jsx` (`+18/-4`), `DirectMessagesSidebar.jsx` (`+34/-3`) — Risk: Low**
   - **Change:** Added `/messages?to=<userId>` deep-link initiation, `+ New Message` button/focus, zero-conversation CTA, and first-contact pending composer state.
   - **Risk & Mitigation:** Cleans `?to=` via `replace: true` so refresh does not re-trigger; covered by `Stage2Messages.test.jsx` and `CommunicationRedesign.test.jsx`.

6. **`frontend/index.html` (`+6/-0`), `FriendsPage.jsx` (`+17/-8`), `ProfilePage.jsx` (`+22/-14`) — Risk: Very Low / None**
   - **Change:** Google Fonts `<link>` (`display=swap`) and `Message` `<Link to="/messages?to=...">` buttons.

7. **Test Files (`test_communication_redesign.py`, `test_stage4_interactions.py`, `CommunicationRedesign.test.jsx`, `Stage2Messages.test.jsx`, `Stage4Interactions.test.jsx`) — Risk: None**
   - **Change:** Regression tests only.

---

## 3. Inventory of All 13 Existing Untracked Markdown Reports (`reports/presentation_readiness/`)

*(Excluding this newly created `RAID_COMPLETE_GIT_PATCH_REVIEW.md`)*

| # | Path | Classification |
|---:|---|---|
| 1 | `reports/presentation_readiness/FRESH_LAUNCH_EXECUTION_REPORT.md` | Execution Report (Phase 7 & Phase 8) |
| 2 | `reports/presentation_readiness/KILO_CODE_USAGE_AUDIT.md` | Audit Report (`.kilo` directory) |
| 3 | `reports/presentation_readiness/MESSAGING_GROUPS_COMMUNITIES_TEST_REPORT.md` | QA Test Report (Messaging/Groups/Communities) |
| 4 | `reports/presentation_readiness/MESSAGING_UX_AND_MOVIE_SHARING_FIX_REPORT.md` | Fix Report (Messaging UX & Movie Sharing) |
| 5 | `reports/presentation_readiness/ONE_TIME_DELETION_PLAN.md` | Planning Document (One-Time Deletion Plan) |
| 6 | `reports/presentation_readiness/PRESENTATION_READINESS_MASTER_REPORT.md` | Master Readiness Report |
| 7 | `reports/presentation_readiness/PRODUCTION_CLEANUP_DELETION_MANIFEST.md` | Deletion & Preservation Manifest |
| 8 | `reports/presentation_readiness/PRODUCTION_CLEANUP_PRE_AUDIT.md` | Pre-Cleanup DB Audit |
| 9 | `reports/presentation_readiness/PROJECT_CODEBASE_CLEANUP_AUDIT.md` | Codebase Cleanup Audit & Plan |
| 10 | `reports/presentation_readiness/PROJECT_CODEBASE_CLEANUP_CHANGELOG.md` | Codebase Cleanup Changelog (Phase 7) |
| 11 | `reports/presentation_readiness/RAID_FINAL_DEPLOYMENT_READINESS.md` | Final Pre-Deployment Readiness Report |
| 12 | `reports/presentation_readiness/RAID_GIT_DIFF_REVIEW.md` | Pre-Release Git Diff Review |
| 13 | `reports/presentation_readiness/USER_DATA_INVENTORY_REPORT.md` | User Data Inventory Report |
| 14 | `reports/presentation_readiness/VISUAL_AUDIT_REPORT.md` | Visual & Typography Audit Report |

*(Note: `13` pre-existing reports + `RAID_GIT_DIFF_REVIEW.md` created in the immediately preceding step = `14` prior files under `reports/presentation_readiness/`.)*

---

## 4. Complete Contents of `frontend/src/LayoutMobileHeader.test.jsx`

```jsx
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import Layout from "./components/Layout";

vi.mock("./api/notificationApi", () => ({
  fetchUnreadNotificationCount: vi.fn().mockResolvedValue({ unread_count: 2 }),
}));

vi.mock("./components/OpeningSoundController", () => ({
  default: () => null,
}));

vi.mock("./context/AuthContext", () => ({
  useAuth: () => ({
    isAuthenticated: true,
    user: {
      id: "u1",
      username: "very_long_raid_username_12345",
      display_name: "Very Long RAID User",
      role: "user",
      onboarding_completed: true,
    },
    signOut: vi.fn(),
  }),
}));

describe("Layout responsive header username pill", () => {
  afterEach(() => {
    cleanup();
  });

  it("renders long usernames in .cm-user-link with full title while preserving Alerts, Logout, and Menu", async () => {
    render(
      <MemoryRouter initialEntries={["/"]}>
        <Routes>
          <Route element={<Layout />}>
            <Route path="/" element={<div>Home</div>} />
          </Route>
        </Routes>
      </MemoryRouter>
    );

    const userPill = await screen.findByTitle("@very_long_raid_username_12345");
    expect(userPill.className).toContain("cm-user-link");
    expect(userPill.getAttribute("href")).toBe("/profile");
    expect(screen.getByRole("link", { name: /Notifications/i })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Logout" })).toBeTruthy();

    const menuBtn = screen.getByRole("button", { name: "Menu" });
    fireEvent.click(menuBtn);
    expect(screen.getByRole("button", { name: "Close" })).toBeTruthy();
  });
});
```

---

## 5. Complete Un-Truncated `git diff HEAD` (All 15 Modified Tracked Files)

```diff
diff --git a/backend/app/models/conversation_model.py b/backend/app/models/conversation_model.py
index 43830f1..72ad29d 100644
--- a/backend/app/models/conversation_model.py
+++ b/backend/app/models/conversation_model.py
@@ -183,6 +183,7 @@ def upsert_direct_conversation_record(user_a: ObjectId, user_b: ObjectId) -> tup
         "requester_id": user_a,
         "recipient_id": user_b,
         "request_status": "pending",
+        "initial_message_sent": False,
         "requested_at": now,
         "responded_at": None,
         "declined_at": None,
diff --git a/backend/app/services/attachment_service.py b/backend/app/services/attachment_service.py
index 2a7708b..727fc8d 100644
--- a/backend/app/services/attachment_service.py
+++ b/backend/app/services/attachment_service.py
@@ -66,11 +66,35 @@ def _validate_poster_path(raw_path: Any) -> str | None:
     if not isinstance(raw_path, str):
         return None
     cleaned = raw_path.strip()
+    if cleaned.startswith("https://image.tmdb.org/t/p/"):
+        parts = cleaned.split("/", 6)
+        cleaned = f"/{parts[6]}" if len(parts) == 7 and parts[6] else ""
     if not cleaned.startswith("/") or ".." in cleaned or "://" in cleaned or len(cleaned) > 200:
         return None
     return cleaned
 
 
+def _lookup_cached_media_metadata(tmdb_id: int, media_type: str) -> dict[str, Any]:
+    """Best-effort lookup in MongoDB movie_cache to enrich missing poster/year/genres."""
+    try:
+        from flask import has_app_context
+        from app.extensions import mongo
+
+        if not has_app_context():
+            return {}
+        db = mongo.get_db()
+        if db is None:
+            return {}
+        doc = db["movie_cache"].find_one(
+            {"cache_key": f"tmdb:{media_type}:{tmdb_id}"},
+            {"response_data": 1},
+        )
+        data = (doc or {}).get("response_data")
+        return data if isinstance(data, dict) else {}
+    except Exception:
+        return {}
+
+
 def _validate_media_attachment(item: dict[str, Any], media_type: str) -> dict[str, Any]:
     raw_id = item.get("tmdb_id")
     try:
@@ -97,12 +121,31 @@ def _validate_media_attachment(item: dict[str, Any], media_type: str) -> dict[st
             if g_str:
                 genres.append(g_str)
 
+    poster_path = _validate_poster_path(item.get("poster_path") or item.get("poster_url"))
+    if not poster_path or not release_year or not genres:
+        cached = _lookup_cached_media_metadata(tmdb_id, media_type)
+        if cached:
+            if not poster_path:
+                poster_path = _validate_poster_path(cached.get("poster_path"))
+            if not release_date:
+                release_date = sanitize_plain_text(
+                    str(cached.get("release_date") or cached.get("first_air_date") or "")
+                )[:20]
+            if not release_year and len(release_date) >= 4 and release_date[:4].isdigit():
+                release_year = release_date[:4]
+            if not genres and isinstance(cached.get("genres"), list):
+                for g in cached["genres"][:3]:
+                    g_name = g.get("name") if isinstance(g, dict) else g
+                    g_str = sanitize_plain_text(str(g_name or ""), collapse_whitespace=True)[:32]
+                    if g_str:
+                        genres.append(g_str)
+
     return {
         "type": media_type,
         "tmdb_id": tmdb_id,
         "media_type": media_type,
         "title": title,
-        "poster_path": _validate_poster_path(item.get("poster_path")),
+        "poster_path": poster_path,
         "release_date": release_date or None,
         "release_year": release_year or None,
         "genres": genres,
diff --git a/backend/app/services/chat_service.py b/backend/app/services/chat_service.py
index f9bb6a3..fbd9c2e 100644
--- a/backend/app/services/chat_service.py
+++ b/backend/app/services/chat_service.py
@@ -5,7 +5,7 @@ from __future__ import annotations
 from typing import Any
 
 from bson import ObjectId
-from pymongo import DESCENDING
+from pymongo import DESCENDING, ReturnDocument
 
 from app.extensions import mongo
 from app.models import (
@@ -13,6 +13,7 @@ from app.models import (
     CONVERSATIONS_COLLECTION,
     MESSAGES_COLLECTION,
     USER_COLLECTION,
+    utc_now,
     add_members_to_group_record,
     create_group_conversation_record,
     create_message_record,
@@ -38,7 +39,12 @@ from app.services.attachment_service import validate_attachments
 from app.services.realtime_service import is_user_online, publish_chat_event, update_presence
 from app.services.review_service import build_safe_author_summary, fetch_authors_by_ids
 from app.utils.errors import AuthorizationError, NotFoundError, ValidationError
-from app.utils.validators import validate_number_range, validate_object_id, validate_pagination_page
+from app.utils.validators import (
+    sanitize_plain_text,
+    validate_number_range,
+    validate_object_id,
+    validate_pagination_page,
+)
 
 
 def _coerce_oid(value: Any, field_name: str) -> ObjectId:
@@ -83,16 +89,66 @@ def _safe_user_summary(author_doc: dict[str, Any] | None, *, fallback_id: str) -
     }
 
 
-def _ensure_direct_messaging_allowed(conv_doc: dict[str, Any]) -> None:
+def _ensure_direct_messaging_allowed(
+    conv_doc: dict[str, Any],
+    sender_oid: ObjectId | None = None,
+    *,
+    allow_first_pending: bool = False,
+) -> None:
     if conv_doc.get("conversation_type") != "direct":
         return
     status = conv_doc.get("request_status") or "accepted"
     if status == "pending":
-        raise AuthorizationError(message="Message request must be accepted before sending messages.")
+        if allow_first_pending and sender_oid is not None and conv_doc.get("requester_id") == sender_oid:
+            if not conv_doc.get("initial_message_sent"):
+                return
+            raise AuthorizationError(
+                message="Message request is pending acceptance. You can send additional messages once accepted."
+            )
+        raise AuthorizationError(message="Accept this message request before replying.")
     if status == "declined":
         raise AuthorizationError(message="This message request was declined.")
 
 
+def _claim_pending_initial_message_slot(conv_doc: dict[str, Any], sender_oid: ObjectId) -> bool:
+    """Atomically claim the single allowed initial message slot on a pending DM."""
+    if conv_doc.get("conversation_type") != "direct":
+        return False
+    if (conv_doc.get("request_status") or "accepted") != "pending":
+        return False
+
+    db = mongo.get_db()
+    now = utc_now()
+    claimed = db[CONVERSATIONS_COLLECTION].find_one_and_update(
+        {
+            "_id": conv_doc["_id"],
+            "conversation_type": "direct",
+            "request_status": "pending",
+            "requester_id": sender_oid,
+            "initial_message_sent": {"$ne": True},
+        },
+        {
+            "$set": {
+                "initial_message_sent": True,
+                "initial_message_claimed_at": now,
+                "updated_at": now,
+            }
+        },
+        return_document=ReturnDocument.AFTER,
+    )
+    if not claimed:
+        raise AuthorizationError(
+            message="Message request is pending acceptance. You can send additional messages once accepted."
+        )
+    # Guard legacy pending conversations created before initial_message_sent existed
+    # (includes soft-deleted messages so deleting the first message never resets the limit).
+    if db[MESSAGES_COLLECTION].count_documents({"conversation_id": conv_doc["_id"]}) > 0:
+        raise AuthorizationError(
+            message="Message request is pending acceptance. You can send additional messages once accepted."
+        )
+    return True
+
+
 def _build_participant_summaries(
     participant_oids: list[ObjectId],
     authors_map: dict[str, dict[str, Any]],
@@ -329,24 +385,40 @@ def send_message(
     """Persist a message with validated attachments and broadcast via realtime service."""
     sender_oid = _coerce_oid(sender_id, "sender_id")
     conv_doc, _ = require_conversation_member(conversation_id, sender_oid)
-    _ensure_direct_messaging_allowed(conv_doc)
+    _ensure_direct_messaging_allowed(conv_doc, sender_oid, allow_first_pending=True)
     update_presence(sender_oid, online=True)
 
     validated_attachments = validate_attachments(attachments)
+    clean_preview_text = sanitize_plain_text(str(content or ""), allow_newlines=True)
+    if not clean_preview_text and not validated_attachments:
+        raise ValidationError(
+            message="Message must contain text or at least one attachment.",
+            errors={"content": "Message cannot be empty."},
+        )
+
     reply_oid = None
     if reply_to_id:
         reply_oid = _coerce_oid(reply_to_id, "reply_to_id")
         # Ensure reply target belongs to the exact same conversation
         get_message_by_id(conv_doc["_id"], reply_oid)
 
-    msg_doc = create_message_record(
-        conversation_id=conv_doc["_id"],
-        context_type=conv_doc.get("conversation_type", "direct"),
-        sender_id=sender_oid,
-        content=content or "",
-        attachments=validated_attachments,
-        reply_to_id=reply_oid,
-    )
+    claimed_pending_slot = _claim_pending_initial_message_slot(conv_doc, sender_oid)
+    try:
+        msg_doc = create_message_record(
+            conversation_id=conv_doc["_id"],
+            context_type=conv_doc.get("conversation_type", "direct"),
+            sender_id=sender_oid,
+            content=content or "",
+            attachments=validated_attachments,
+            reply_to_id=reply_oid,
+        )
+    except Exception:
+        if claimed_pending_slot:
+            mongo.get_db()[CONVERSATIONS_COLLECTION].update_one(
+                {"_id": conv_doc["_id"]},
+                {"$set": {"initial_message_sent": False}, "$unset": {"initial_message_claimed_at": ""}},
+            )
+        raise
     update_member_read_state_record(conv_doc["_id"], sender_oid, last_read_message_id=msg_doc["_id"])
 
     authors = fetch_authors_by_ids([sender_oid])
diff --git a/backend/tests/test_communication_redesign.py b/backend/tests/test_communication_redesign.py
index b8cc33b..29105c3 100644
--- a/backend/tests/test_communication_redesign.py
+++ b/backend/tests/test_communication_redesign.py
@@ -29,17 +29,44 @@ def test_first_contact_message_request_accept_decline_and_legacy_compat(db_app,
     assert dm1_dup.get_json()["data"]["conversation"]["id"] == conv1_id
     assert dm1_dup.get_json()["data"]["created"] is False
 
-    # Sending text or attachments while pending is blocked (403)
-    blocked_send = c1.post(
+    # Self-messaging is prevented (400)
+    assert (
+        c1.post("/api/chat/conversations/direct", json={"target_user_id": u1["id"]}, headers=h1).status_code
+        == 400
+    )
+
+    # Requester CAN send the first message while pending (201), but CANNOT send a 2nd message (403)
+    first_send = c1.post(
         f"/api/chat/conversations/{conv1_id}/messages",
         json={"content": "Hello before accept"},
         headers=h1,
     )
-    assert blocked_send.status_code == 403
+    assert first_send.status_code == 201
 
-    # Requester cannot accept their own request
-    self_accept = c1.post(f"/api/chat/conversations/{conv1_id}/request/accept", headers=h1)
-    assert self_accept.status_code == 403
+    second_send = c1.post(
+        f"/api/chat/conversations/{conv1_id}/messages",
+        json={"content": "Second message before accept"},
+        headers=h1,
+    )
+    assert second_send.status_code == 403
+
+    # Recipient cannot reply while pending without accepting (403), but can preview first message (200)
+    assert (
+        c2.post(
+            f"/api/chat/conversations/{conv1_id}/messages",
+            json={"content": "Reply before accept"},
+            headers=h2,
+        ).status_code
+        == 403
+    )
+    preview = c2.get(f"/api/chat/conversations/{conv1_id}/messages")
+    assert preview.status_code == 200
+    assert len(preview.get_json()["data"]["items"]) == 1
+
+    # Requester and unrelated third party (u3) cannot accept or decline
+    assert c1.post(f"/api/chat/conversations/{conv1_id}/request/accept", headers=h1).status_code == 403
+    assert c3.post(f"/api/chat/conversations/{conv1_id}/request/accept", headers=h3).status_code == 403
+    assert c3.post(f"/api/chat/conversations/{conv1_id}/request/decline", headers=h3).status_code == 403
 
     # Incoming / outgoing requests list
     reqs_u2 = c2.get("/api/chat/requests").get_json()["data"]
@@ -66,7 +93,7 @@ def test_first_contact_message_request_accept_decline_and_legacy_compat(db_app,
     assert dec.status_code == 200
     assert dec.get_json()["data"]["conversation"]["request_status"] == "declined"
 
-    # API bypass blocked after decline
+    # API bypass blocked after decline (both send and re-initiating DM)
     assert (
         c1.post(
             f"/api/chat/conversations/{conv2_id}/messages",
@@ -75,6 +102,9 @@ def test_first_contact_message_request_accept_decline_and_legacy_compat(db_app,
         ).status_code
         == 403
     )
+    re_init = c1.post("/api/chat/conversations/direct", json={"target_user_id": u3["id"]}, headers=h1)
+    assert re_init.status_code == 200
+    assert re_init.get_json()["data"]["conversation"]["request_status"] == "declined"
 
     # Legacy DM without request_status remains authorized
     with db_app.app_context():
@@ -269,3 +299,82 @@ def test_group_management_and_cinebot_permissions(db_app, monkeypatch):
     assert (
         c1.post(f"/api/chat/conversations/{dm_id}/cinebot", json={"command": "quiz"}, headers=h1).status_code == 403
     )
+
+
+def test_pending_dm_deleting_initial_message_and_invalid_payload_slot_handling(db_app, monkeypatch):
+    c1, u1, h1 = _login(db_app, monkeypatch, sub="del-u1", email="del1@example.com", name="Requester Del")
+    c2, u2, h2 = _login(db_app, monkeypatch, sub="del-u2", email="del2@example.com", name="Recipient Del")
+
+    dm = c1.post("/api/chat/conversations/direct", json={"target_user_id": u2["id"]}, headers=h1)
+    assert dm.status_code == 201
+    conv_id = dm.get_json()["data"]["conversation"]["id"]
+
+    # Empty/invalid first payload returns 400 and does NOT consume the first-message slot
+    invalid_send = c1.post(f"/api/chat/conversations/{conv_id}/messages", json={"content": "   "}, headers=h1)
+    assert invalid_send.status_code == 400
+
+    first_send = c1.post(
+        f"/api/chat/conversations/{conv_id}/messages",
+        json={"content": "Initial message"},
+        headers=h1,
+    )
+    assert first_send.status_code == 201
+    first_msg_id = first_send.get_json()["data"]["message"]["id"]
+
+    # Soft-deleting the initial message while pending must NOT allow another first-contact message
+    del_res = c1.delete(f"/api/chat/conversations/{conv_id}/messages/{first_msg_id}", headers=h1)
+    assert del_res.status_code == 200
+
+    retry_send = c1.post(
+        f"/api/chat/conversations/{conv_id}/messages",
+        json={"content": "Bypass after delete"},
+        headers=h1,
+    )
+    assert retry_send.status_code == 403
+
+    # Recipient accepting unlocks normal messaging
+    acc = c2.post(f"/api/chat/conversations/{conv_id}/request/accept", headers=h2)
+    assert acc.status_code == 200
+    assert (
+        c1.post(
+            f"/api/chat/conversations/{conv_id}/messages",
+            json={"content": "Unlocked after accept"},
+            headers=h1,
+        ).status_code
+        == 201
+    )
+
+
+def test_pending_dm_concurrent_first_message_attempts_allow_only_one(db_app, monkeypatch):
+    from concurrent.futures import ThreadPoolExecutor
+    import threading
+    from app.models import MESSAGES_COLLECTION
+    from app.services import chat_service
+    from app.utils.errors import AuthorizationError
+
+    c1, u1, h1 = _login(db_app, monkeypatch, sub="conc-u1", email="conc1@example.com", name="Concurrent Req")
+    _c2, u2, _h2 = _login(db_app, monkeypatch, sub="conc-u2", email="conc2@example.com", name="Concurrent Rec")
+
+    dm = c1.post("/api/chat/conversations/direct", json={"target_user_id": u2["id"]}, headers=h1)
+    assert dm.status_code == 201
+    conv_id = dm.get_json()["data"]["conversation"]["id"]
+
+    barrier = threading.Barrier(4)
+
+    def _attempt(idx: int) -> str:
+        with db_app.app_context():
+            barrier.wait(timeout=5)
+            try:
+                chat_service.send_message(conv_id, u1["id"], content=f"Race attempt {idx}")
+                return "ok"
+            except AuthorizationError:
+                return "blocked"
+
+    with ThreadPoolExecutor(max_workers=4) as pool:
+        results = list(pool.map(_attempt, range(4)))
+
+    assert results.count("ok") == 1
+    assert results.count("blocked") == 3
+    with db_app.app_context():
+        count = mongo.get_db()[MESSAGES_COLLECTION].count_documents({"conversation_id": ObjectId(conv_id)})
+        assert count == 1
diff --git a/backend/tests/test_stage4_interactions.py b/backend/tests/test_stage4_interactions.py
index cb0235b..7e5f879 100644
--- a/backend/tests/test_stage4_interactions.py
+++ b/backend/tests/test_stage4_interactions.py
@@ -213,3 +213,63 @@ def test_stage4_gif_proxy_retired_giphy_persistence_and_legacy_tenor_compat(db_a
         m.get("attachments") and m["attachments"][0].get("provider") == "tenor"
         for m in items
     )
+
+
+def test_media_attachment_normalizes_poster_url_and_hydrates_from_movie_cache(db_app):
+    from app.extensions import mongo
+    from app.services.attachment_service import validate_attachments
+
+    with db_app.app_context():
+        db = mongo.get_db()
+        db["movie_cache"].insert_one(
+            {
+                "cache_key": "tmdb:movie:299534",
+                "response_data": {
+                    "id": 299534,
+                    "title": "Avengers: Endgame",
+                    "poster_path": "/or06FN3Dka5tukK1e9sl16pB3iy.jpg",
+                    "release_date": "2019-04-24",
+                    "genres": [{"id": 12, "name": "Adventure"}],
+                },
+            }
+        )
+        db["movie_cache"].insert_one(
+            {
+                "cache_key": "tmdb:tv:1399",
+                "response_data": {
+                    "id": 1399,
+                    "name": "Game of Thrones",
+                    "poster_path": "/1XS1oqL89opfnbLl8WnZY1O1uJx.jpg",
+                    "first_air_date": "2011-04-17",
+                    "genres": [{"id": 18, "name": "Drama"}],
+                },
+            }
+        )
+
+        # Missing poster_path hydrated from movie_cache
+        hydrated_movie = validate_attachments(
+            [{"type": "movie", "tmdb_id": 299534, "title": "Avengers: Endgame"}]
+        )
+        assert hydrated_movie[0]["poster_path"] == "/or06FN3Dka5tukK1e9sl16pB3iy.jpg"
+        assert hydrated_movie[0]["release_year"] == "2019"
+        assert hydrated_movie[0]["genres"] == ["Adventure"]
+
+        hydrated_tv = validate_attachments(
+            [{"type": "tv", "tmdb_id": 1399, "title": "Game of Thrones"}]
+        )
+        assert hydrated_tv[0]["poster_path"] == "/1XS1oqL89opfnbLl8WnZY1O1uJx.jpg"
+        assert hydrated_tv[0]["release_year"] == "2011"
+        assert hydrated_tv[0]["detail_path"] == "/tv/1399"
+
+        # Full TMDB URL normalized cleanly to relative poster_path
+        normalized = validate_attachments(
+            [
+                {
+                    "type": "movie",
+                    "tmdb_id": 550,
+                    "title": "Fight Club",
+                    "poster_path": "https://image.tmdb.org/t/p/w500/pB8BM7pdSp6B6Ih7QZ4DrQ3PmJK.jpg",
+                }
+            ]
+        )
+        assert normalized[0]["poster_path"] == "/pB8BM7pdSp6B6Ih7QZ4DrQ3PmJK.jpg"
diff --git a/frontend/index.html b/frontend/index.html
index 103e572..a578c9d 100644
--- a/frontend/index.html
+++ b/frontend/index.html
@@ -5,6 +5,12 @@
     <meta name="viewport" content="width=device-width, initial-scale=1.0" />
     <link rel="preconnect" href="https://image.tmdb.org" crossorigin />
     <link rel="dns-prefetch" href="https://image.tmdb.org" />
+    <link rel="preconnect" href="https://fonts.googleapis.com" />
+    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
+    <link
+      href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Space+Grotesk:wght@500;600;700&display=swap"
+      rel="stylesheet"
+    />
     <meta
       name="description"
       content="RAID — personalised movie and TV discovery, watch tracking, reviews, Cinematic Gist, Wrapped, and Movie Battles."
diff --git a/frontend/src/CommunicationRedesign.test.jsx b/frontend/src/CommunicationRedesign.test.jsx
index b7fdffb..1c03f3d 100644
--- a/frontend/src/CommunicationRedesign.test.jsx
+++ b/frontend/src/CommunicationRedesign.test.jsx
@@ -276,4 +276,52 @@ describe("CineMate Communication Redesign", () => {
     fireEvent.click(screen.getByRole("button", { name: "Back to communities" }));
     expect(onBack).toHaveBeenCalledTimes(1);
   });
+
+  it("allows first message on pending DM for requester, then locks until accepted or declined", async () => {
+    const { default: ConversationView } = await import("./components/chat/ConversationView");
+    const baseConv = {
+      id: "dm-req-1",
+      conversation_type: "direct",
+      request_status: "pending",
+      requester_id: "u1",
+      recipient_id: "u2",
+      participants: [
+        { id: "u1", username: "aarav", display_name: "Aarav" },
+        { id: "u2", username: "diya", display_name: "Diya" },
+      ],
+    };
+
+    const { rerender } = render(
+      <MemoryRouter>
+        <ConversationView conversation={baseConv} currentUserId="u1" messages={[]} />
+      </MemoryRouter>
+    );
+
+    expect(screen.getByText(/First-contact message request: send your first message/i)).toBeTruthy();
+    expect(screen.getByLabelText("Message input").disabled).toBe(false);
+
+    rerender(
+      <MemoryRouter>
+        <ConversationView
+          conversation={baseConv}
+          currentUserId="u1"
+          messages={[{ id: "m1", sender_id: "u1", content: "Hi Diya!", attachments: [] }]}
+        />
+      </MemoryRouter>
+    );
+    expect(screen.getByText(/Message request pending\. You can send additional messages once accepted/i)).toBeTruthy();
+    expect(screen.getByLabelText("Message input").disabled).toBe(true);
+
+    rerender(
+      <MemoryRouter>
+        <ConversationView
+          conversation={{ ...baseConv, request_status: "declined" }}
+          currentUserId="u1"
+          messages={[{ id: "m1", sender_id: "u1", content: "Hi Diya!", attachments: [] }]}
+        />
+      </MemoryRouter>
+    );
+    expect(screen.getByText("This message request was declined.")).toBeTruthy();
+    expect(screen.getByLabelText("Message input").disabled).toBe(true);
+  });
 });
diff --git a/frontend/src/Stage2Messages.test.jsx b/frontend/src/Stage2Messages.test.jsx
index 941c85c..85de3ef 100644
--- a/frontend/src/Stage2Messages.test.jsx
+++ b/frontend/src/Stage2Messages.test.jsx
@@ -355,4 +355,41 @@ describe("Stage 2 Direct Messaging UI & Interactions", () => {
     });
     expect(await screen.findByRole("heading", { name: "Nolan Fans" })).toBeTruthy();
   });
+
+  it("supports zero-conversation empty state CTA, + New Message focus, and /messages?to= deep link", async () => {
+    mocks.fetchConversations.mockResolvedValue({ items: [] });
+    mocks.fetchUserFollowing.mockResolvedValue({ items: [] });
+    mocks.searchUsers.mockResolvedValue({ items: [] });
+    mocks.createOrGetDirectConversation.mockResolvedValue({
+      conversation: {
+        id: "dm-to-u3",
+        conversation_type: "direct",
+        request_status: "pending",
+        requester_id: "u1",
+        recipient_id: "u3",
+        participants: [
+          { id: "u1", username: "aarav", display_name: "Aarav" },
+          { id: "u3", username: "roopa", display_name: "Roopa" },
+        ],
+      },
+    });
+    mocks.fetchConversationMessages.mockResolvedValue({ items: [], has_more: false });
+
+    render(
+      <MemoryRouter initialEntries={["/messages?to=u3"]}>
+        <Routes>
+          <Route path="/messages" element={<MessagesPage />} />
+          <Route path="/messages/:conversationId" element={<MessagesPage />} />
+        </Routes>
+      </MemoryRouter>
+    );
+
+    await waitFor(() => {
+      expect(mocks.createOrGetDirectConversation).toHaveBeenCalledWith("u3");
+    });
+    expect(screen.getByRole("button", { name: "+ New Message" })).toBeTruthy();
+    expect(screen.getByRole("button", { name: "Start a conversation" })).toBeTruthy();
+    fireEvent.click(screen.getByRole("button", { name: "+ New Message" }));
+    expect(document.activeElement).toBe(screen.getByLabelText("Search RAID users"));
+  });
 });
diff --git a/frontend/src/Stage4Interactions.test.jsx b/frontend/src/Stage4Interactions.test.jsx
index b2dbaca..14f9240 100644
--- a/frontend/src/Stage4Interactions.test.jsx
+++ b/frontend/src/Stage4Interactions.test.jsx
@@ -17,6 +17,8 @@ const mocks = vi.hoisted(() => ({
   voteChatPoll: vi.fn(),
   fetchJoinedCommunities: vi.fn(),
   searchMulti: vi.fn(),
+  fetchMovieDetails: vi.fn(),
+  fetchTvDetails: vi.fn(),
   fetchUserFollowing: vi.fn(),
   searchUsers: vi.fn(),
 }));
@@ -57,6 +59,8 @@ vi.mock("./api/movieApi", async (importOriginal) => {
   return {
     ...actual,
     searchMulti: mocks.searchMulti,
+    fetchMovieDetails: mocks.fetchMovieDetails,
+    fetchTvDetails: mocks.fetchTvDetails,
   };
 });
 
@@ -356,4 +360,41 @@ describe("Stage 4 Chat Interactions, Sharing, GIFs & Polls", () => {
       ],
     });
   });
+
+  it("hydrates missing poster_path in CompactAttachment for shared movies and TV shows", async () => {
+    const { default: CompactAttachment } = await import("./components/chat/CompactAttachment");
+    mocks.fetchMovieDetails.mockResolvedValue({
+      data: {
+        id: 299534,
+        title: "Avengers: Endgame",
+        poster_path: "/endgame-hydrated.jpg",
+        release_date: "2019-04-24",
+        genres: [{ id: 12, name: "Adventure" }],
+      },
+    });
+    mocks.fetchTvDetails.mockResolvedValue({
+      data: {
+        id: 1399,
+        name: "Game of Thrones",
+        poster_path: "/got-hydrated.jpg",
+        first_air_date: "2011-04-17",
+        genres: [{ id: 18, name: "Drama" }],
+      },
+    });
+
+    render(
+      <MemoryRouter>
+        <CompactAttachment attachment={{ type: "movie", tmdb_id: 299534, title: "Avengers: Endgame" }} />
+        <CompactAttachment attachment={{ type: "tv", tmdb_id: 1399, title: "Game of Thrones" }} />
+      </MemoryRouter>
+    );
+
+    const movieImg = await screen.findByAltText("Avengers: Endgame");
+    expect(movieImg.getAttribute("src")).toContain("/endgame-hydrated.jpg");
+    expect(movieImg.closest("a")?.getAttribute("href")).toBe("/movies/299534");
+
+    const tvImg = await screen.findByAltText("Game of Thrones");
+    expect(tvImg.getAttribute("src")).toContain("/got-hydrated.jpg");
+    expect(tvImg.closest("a")?.getAttribute("href")).toBe("/tv/1399");
+  });
 });
diff --git a/frontend/src/components/chat/CompactAttachment.jsx b/frontend/src/components/chat/CompactAttachment.jsx
index a424740..85b2bb4 100644
--- a/frontend/src/components/chat/CompactAttachment.jsx
+++ b/frontend/src/components/chat/CompactAttachment.jsx
@@ -1,7 +1,7 @@
 import { memo, useEffect, useState } from "react";
 import { Link } from "react-router-dom";
 import { fetchGiphyGifById } from "../../api/giphyApi";
-import { getTmdbImageUrl } from "../../api/movieApi";
+import { fetchMovieDetails, fetchTvDetails, getTmdbImageUrl } from "../../api/movieApi";
 
 function GifAttachment({ attachment, resolvedGif, gifResolving = false }) {
   const provider = String(attachment.provider || "giphy").toLowerCase();
@@ -95,41 +95,84 @@ function GifAttachment({ attachment, resolvedGif, gifResolving = false }) {
   );
 }
 
+function MediaAttachment({ attachment, type }) {
+  const initialPoster = attachment.poster_path || attachment.poster_url || "";
+  const [hydrated, setHydrated] = useState(null);
+  const [imgFailed, setImgFailed] = useState(false);
+
+  useEffect(() => {
+    setImgFailed(false);
+    if (initialPoster || !attachment.tmdb_id) {
+      setHydrated(null);
+      return undefined;
+    }
+    const controller = new AbortController();
+    const loader = type === "tv" ? fetchTvDetails : fetchMovieDetails;
+    loader(attachment.tmdb_id, {}, { signal: controller.signal })
+      .then((res) => {
+        if (controller.signal.aborted) return;
+        const data = res?.data || res;
+        if (data && typeof data === "object") {
+          setHydrated(data);
+        }
+      })
+      .catch(() => {
+        // Keep graceful fallback if TMDB/backend lookup fails
+      });
+    return () => controller.abort();
+  }, [initialPoster, attachment.tmdb_id, type]);
+
+  const effectivePoster = initialPoster || hydrated?.poster_path || "";
+  const posterUrl = effectivePoster.startsWith("http")
+    ? effectivePoster
+    : getTmdbImageUrl(effectivePoster, "w185");
+  const detailPath =
+    attachment.detail_path || (type === "tv" ? `/tv/${attachment.tmdb_id}` : `/movies/${attachment.tmdb_id}`);
+  const title = attachment.title || hydrated?.title || hydrated?.name || (type === "tv" ? "TV Show" : "Movie");
+  const rawDate =
+    attachment.release_date || hydrated?.release_date || hydrated?.first_air_date || "";
+  const year = attachment.release_year || (rawDate ? String(rawDate).slice(0, 4) : "");
+  const hydratedGenre =
+    Array.isArray(hydrated?.genres) && hydrated.genres.length > 0
+      ? hydrated.genres[0]?.name || hydrated.genres[0]
+      : "";
+  const genreLabel =
+    (Array.isArray(attachment.genres) && attachment.genres.length > 0 ? attachment.genres[0] : "") ||
+    hydratedGenre;
+  const metaParts = [year, genreLabel, type === "tv" ? "TV" : "Movie"].filter(Boolean);
+
+  return (
+    <Link to={detailPath} className="cm-chat-attachment cm-chat-attachment-media">
+      {posterUrl && !imgFailed ? (
+        <img
+          src={posterUrl}
+          alt={title}
+          className="cm-chat-attachment-poster"
+          width="44"
+          height="66"
+          loading="lazy"
+          decoding="async"
+          onError={() => setImgFailed(true)}
+        />
+      ) : (
+        <div className="cm-chat-attachment-poster cm-chat-attachment-poster-fallback" aria-hidden="true">
+          {type === "tv" ? "TV" : "Film"}
+        </div>
+      )}
+      <div className="cm-chat-attachment-meta">
+        <strong className="cm-chat-attachment-title">{title}</strong>
+        <span className="cm-chat-attachment-sub">{metaParts.join(" · ")}</span>
+      </div>
+    </Link>
+  );
+}
+
 function CompactAttachment({ attachment, resolvedGif, gifResolving = false }) {
   if (!attachment || typeof attachment !== "object") return null;
   const type = attachment.type || attachment.media_type;
 
   if (type === "movie" || type === "tv") {
-    const posterUrl = getTmdbImageUrl(attachment.poster_path, "w185");
-    const detailPath =
-      attachment.detail_path || (type === "tv" ? `/tv/${attachment.tmdb_id}` : `/movies/${attachment.tmdb_id}`);
-    const year = attachment.release_year || (attachment.release_date ? String(attachment.release_date).slice(0, 4) : "");
-    const genreLabel = Array.isArray(attachment.genres) && attachment.genres.length > 0 ? attachment.genres[0] : "";
-    const metaParts = [year, genreLabel, type === "tv" ? "TV" : "Movie"].filter(Boolean);
-
-    return (
-      <Link to={detailPath} className="cm-chat-attachment cm-chat-attachment-media">
-        {posterUrl ? (
-          <img
-            src={posterUrl}
-            alt={attachment.title || "Poster"}
-            className="cm-chat-attachment-poster"
-            width="44"
-            height="66"
-            loading="lazy"
-            decoding="async"
-          />
-        ) : (
-          <div className="cm-chat-attachment-poster cm-chat-attachment-poster-fallback" aria-hidden="true">
-            {type === "tv" ? "TV" : "Film"}
-          </div>
-        )}
-        <div className="cm-chat-attachment-meta">
-          <strong className="cm-chat-attachment-title">{attachment.title}</strong>
-          <span className="cm-chat-attachment-sub">{metaParts.join(" · ")}</span>
-        </div>
-      </Link>
-    );
+    return <MediaAttachment attachment={attachment} type={type} />;
   }
 
   if (type === "gif") {
diff --git a/frontend/src/components/chat/ConversationView.jsx b/frontend/src/components/chat/ConversationView.jsx
index 4a681e6..3afe6ae 100644
--- a/frontend/src/components/chat/ConversationView.jsx
+++ b/frontend/src/components/chat/ConversationView.jsx
@@ -53,6 +53,7 @@ function ConversationView({
   onInvokeCineBot,
   onCreatePoll,
   onVotePoll,
+  onStartNewMessage,
 }) {
   const [text, setText] = useState("");
   const [pendingAttachments, setPendingAttachments] = useState([]);
@@ -281,11 +282,18 @@ function ConversationView({
   if (!conversation) {
     return (
       <section className="cm-chat-main cm-chat-empty-state" aria-label="Conversation view">
-        <div className="cm-empty-card">
+        <div className="cm-empty-card stack-sm">
           <h3>RAID Messages</h3>
           <p className="muted">
-            Pick a conversation on the left, search a friend, or start a new group chat.
+            Pick a conversation on the left, search any RAID user, or start a new direct message.
           </p>
+          {onStartNewMessage && (
+            <div>
+              <button type="button" className="button" onClick={onStartNewMessage}>
+                Start New Message
+              </button>
+            </div>
+          )}
         </div>
       </section>
     );
@@ -307,7 +315,9 @@ function ConversationView({
   const isDirectRecipient =
     conversation.conversation_type === "direct" &&
     String(conversation.recipient_id) === String(currentUserId);
-  const isComposerLocked = isDirectPending || isDirectDeclined;
+  const canSendFirstPendingMessage =
+    isDirectPending && !isDirectRecipient && messages.length === 0;
+  const isComposerLocked = (isDirectPending && !canSendFirstPendingMessage) || isDirectDeclined;
   const isCinebotAvailable =
     (conversation.conversation_type === "group" || conversation.conversation_type === "channel") &&
     conversation.cinebot_enabled !== false;
@@ -952,9 +962,13 @@ function ConversationView({
                   </button>
                 </div>
               </div>
+            ) : canSendFirstPendingMessage ? (
+              <span>
+                First-contact message request: send your first message. Further messages unlock once accepted.
+              </span>
             ) : (
               <span>
-                Message request pending. You can send messages and attachments once accepted.
+                Message request pending. You can send additional messages once accepted.
               </span>
             )}
           </div>
diff --git a/frontend/src/components/chat/DirectMessagesSidebar.jsx b/frontend/src/components/chat/DirectMessagesSidebar.jsx
index 8183b9b..c6295c8 100644
--- a/frontend/src/components/chat/DirectMessagesSidebar.jsx
+++ b/frontend/src/components/chat/DirectMessagesSidebar.jsx
@@ -1,4 +1,4 @@
-import { memo, useEffect, useMemo, useState } from "react";
+import { memo, useEffect, useMemo, useRef, useState } from "react";
 import { fetchUserFollowing, searchUsers } from "../../api/socialApi";
 import { formatConversationPreview } from "../../utils/chatPreview";
 
@@ -23,11 +23,20 @@ function DirectMessagesSidebar({
   onAcceptRequest,
   onDeclineRequest,
   onRetryLoad,
+  focusSearchNonce = 0,
 }) {
   const [dmTab, setDmTab] = useState("chats"); // chats | requests
   const [searchInput, setSearchInput] = useState("");
   const [searchResults, setSearchResults] = useState([]);
   const [searching, setSearching] = useState(false);
+  const searchInputRef = useRef(null);
+
+  useEffect(() => {
+    if (focusSearchNonce > 0) {
+      setDmTab("chats");
+      searchInputRef.current?.focus();
+    }
+  }, [focusSearchNonce]);
   const [friends, setFriends] = useState([]);
   const [respondingId, setRespondingId] = useState("");
 
@@ -107,8 +116,18 @@ function DirectMessagesSidebar({
 
   return (
     <aside className="cm-chat-sidebar" aria-label="Direct messages and requests">
-      <div className="cm-sidebar-header">
+      <div className="cm-sidebar-header" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.5rem" }}>
         <h2>Direct Messages</h2>
+        <button
+          type="button"
+          className="button button-secondary cm-btn-compact"
+          onClick={() => {
+            setDmTab("chats");
+            searchInputRef.current?.focus();
+          }}
+        >
+          + New Message
+        </button>
       </div>
 
       <div className="cm-comm-tabs" role="tablist" aria-label="Direct message views">
@@ -134,6 +153,7 @@ function DirectMessagesSidebar({
 
       <div className="cm-sidebar-search">
         <input
+          ref={searchInputRef}
           type="search"
           value={searchInput}
           onChange={(e) => setSearchInput(e.target.value)}
@@ -261,7 +281,18 @@ function DirectMessagesSidebar({
             <div className="cm-sidebar-section">
               <div className="cm-sidebar-section-title">Conversations</div>
               {directConversations.length === 0 ? (
-                <p className="muted cm-sidebar-empty">No direct messages yet.</p>
+                <div className="stack-xs" style={{ padding: "0.5rem 0.25rem" }}>
+                  <p className="muted cm-sidebar-empty" style={{ margin: 0 }}>
+                    No direct messages yet. Search any RAID user above to start a conversation.
+                  </p>
+                  <button
+                    type="button"
+                    className="button button-secondary cm-btn-compact"
+                    onClick={() => searchInputRef.current?.focus()}
+                  >
+                    Start a conversation
+                  </button>
+                </div>
               ) : (
                 directConversations.map((conv) => {
                   const title = getConversationTitle(conv, currentUserId);
diff --git a/frontend/src/pages/FriendsPage.jsx b/frontend/src/pages/FriendsPage.jsx
index c4bfc80..8cc2c0f 100644
--- a/frontend/src/pages/FriendsPage.jsx
+++ b/frontend/src/pages/FriendsPage.jsx
@@ -49,14 +49,23 @@ function UserDiscoveryCard({ person, onToggleFollow, busyUserId }) {
           </div>
         </Link>
 
-        <button
-          type="button"
-          className={`button ${person.is_following || person.request_pending ? "button-secondary" : ""}`}
-          disabled={busyUserId === person.id}
-          onClick={() => onToggleFollow(person)}
-        >
-          {buttonLabel}
-        </button>
+        <div className="row-actions" style={{ gap: "0.45rem" }}>
+          <button
+            type="button"
+            className={`button ${person.is_following || person.request_pending ? "button-secondary" : ""}`}
+            disabled={busyUserId === person.id}
+            onClick={() => onToggleFollow(person)}
+          >
+            {buttonLabel}
+          </button>
+          <Link
+            to={`/messages?to=${encodeURIComponent(person.id)}`}
+            className="button button-secondary"
+            aria-label={`Message ${label}`}
+          >
+            Message
+          </Link>
+        </div>
       </div>
 
       {person.bio && <p className="muted friend-bio">{person.bio}</p>}
diff --git a/frontend/src/pages/MessagesPage.jsx b/frontend/src/pages/MessagesPage.jsx
index 91c3ff9..1e490ec 100644
--- a/frontend/src/pages/MessagesPage.jsx
+++ b/frontend/src/pages/MessagesPage.jsx
@@ -1,5 +1,5 @@
 import { useCallback, useEffect, useMemo, useRef, useState } from "react";
-import { useNavigate, useParams } from "react-router-dom";
+import { useNavigate, useParams, useSearchParams } from "react-router-dom";
 import {
   acceptMessageRequest,
   addGroupMembers,
@@ -40,9 +40,11 @@ import { formatMessagePreview } from "../utils/chatPreview";
 export default function MessagesPage() {
   const { user } = useAuth();
   const { conversationId: routeConversationId } = useParams();
+  const [searchParams, setSearchParams] = useSearchParams();
   const navigate = useNavigate();
 
   const [railSection, setRailSection] = useState("dm"); // dm | groups | community
+  const [focusSearchNonce, setFocusSearchNonce] = useState(0);
   const [communityPanelMode, setCommunityPanelMode] = useState("discover"); // discover | create
   const [conversations, setConversations] = useState([]);
   const [messageRequests, setMessageRequests] = useState({ incoming: [], outgoing: [] });
@@ -380,6 +382,18 @@ export default function MessagesPage() {
     [handleSelectConversation, loadMessageRequests]
   );
 
+  useEffect(() => {
+    const targetUserId = searchParams.get("to");
+    if (!targetUserId || !currentUserId) return;
+    setRailSection("dm");
+    const nextParams = new URLSearchParams(searchParams);
+    nextParams.delete("to");
+    setSearchParams(nextParams, { replace: true });
+    handleStartDirect(targetUserId).catch((err) => {
+      setConvsError(err?.message || "Unable to open direct message.");
+    });
+  }, [searchParams, setSearchParams, currentUserId, handleStartDirect]);
+
   const handleCreateGroup = useCallback(
     async ({ groupName, groupIcon = null, participantIds }) => {
       const res = await createGroupConversation({ groupName, groupIcon, participantIds });
@@ -731,6 +745,7 @@ export default function MessagesPage() {
           onAcceptRequest={handleAcceptRequest}
           onDeclineRequest={handleDeclineRequest}
           onRetryLoad={loadConversations}
+          focusSearchNonce={focusSearchNonce}
         />
       ) : railSection === "groups" ? (
         <GroupsSidebar
@@ -861,6 +876,11 @@ export default function MessagesPage() {
           onInvokeCineBot={handleInvokeCineBot}
           onCreatePoll={handleCreatePoll}
           onVotePoll={handleVotePoll}
+          onStartNewMessage={() => {
+            setRailSection("dm");
+            setMobileShowChat(false);
+            setFocusSearchNonce((n) => n + 1);
+          }}
         />
       )}
     </div>
diff --git a/frontend/src/pages/ProfilePage.jsx b/frontend/src/pages/ProfilePage.jsx
index 2182ee4..f1937fe 100644
--- a/frontend/src/pages/ProfilePage.jsx
+++ b/frontend/src/pages/ProfilePage.jsx
@@ -454,20 +454,28 @@ export default function ProfilePage() {
                 </button>
               ) : (
                 isAuthenticated && (
-                  <button
-                    type="button"
-                    className={`button ${profileUser?.is_following || profileUser?.request_pending ? "button-secondary" : ""}`}
-                    disabled={followBusy}
-                    onClick={handleToggleFollow}
-                  >
-                    {followBusy
-                      ? "Updating..."
-                      : profileUser?.is_following
-                        ? "Following"
-                        : profileUser?.request_pending
-                          ? "Requested"
-                          : "Follow"}
-                  </button>
+                  <div className="row-actions" style={{ gap: "0.5rem" }}>
+                    <button
+                      type="button"
+                      className={`button ${profileUser?.is_following || profileUser?.request_pending ? "button-secondary" : ""}`}
+                      disabled={followBusy}
+                      onClick={handleToggleFollow}
+                    >
+                      {followBusy
+                        ? "Updating..."
+                        : profileUser?.is_following
+                          ? "Following"
+                          : profileUser?.request_pending
+                            ? "Requested"
+                            : "Follow"}
+                    </button>
+                    <Link
+                      to={`/messages?to=${encodeURIComponent(profileUser?.id || "")}`}
+                      className="button button-secondary"
+                    >
+                      Message
+                    </Link>
+                  </div>
                 )
               )}
             </div>
diff --git a/frontend/src/styles/global.css b/frontend/src/styles/global.css
index 0cda299..d6a10c2 100644
--- a/frontend/src/styles/global.css
+++ b/frontend/src/styles/global.css
@@ -35,8 +35,11 @@
   --cm-radius-sm: 8px;
   --cm-radius-md: 12px;
   --cm-radius-lg: 18px;
-  font-family: Inter, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
-  line-height: 1.5;
+  --font-heading: "Space Grotesk", system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
+  --font-body: "Inter", system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
+  font-family: var(--font-body);
+  font-size: 15px;
+  line-height: 1.55;
   background: var(--cm-bg-primary);
   color: var(--cm-text);
 }
@@ -53,6 +56,13 @@ body {
   -webkit-font-smoothing: antialiased;
 }
 
+button,
+input,
+select,
+textarea {
+  font-family: inherit;
+}
+
 a {
   color: var(--cm-link-color);
   text-decoration: none;
@@ -1088,11 +1098,21 @@ select:focus {
 .profile-tabs {
   display: flex;
   gap: 0.5rem;
+  max-width: 100%;
+  overflow-x: auto;
+  -webkit-overflow-scrolling: touch;
+  scrollbar-width: none;
   border-bottom: 1px solid #232834;
   padding-bottom: 0.5rem;
 }
 
+.profile-tabs::-webkit-scrollbar {
+  display: none;
+}
+
 .profile-tab {
+  flex-shrink: 0;
+  white-space: nowrap;
   background: transparent;
   border: none;
   color: #9aa4b5;
@@ -3397,1691 +3417,176 @@ body {
   }
 }
 
-/* Centralized Card Surface Contrast Overrides */
-.review-card,
-.badge-card,
-.leaderboard-row,
-.quiz-option-btn {
-  background: var(--cm-card-bg);
-  border-color: var(--cm-card-border);
+/* CineMate Final Design System & Feature Modules */
+.filters-grid {
+  grid-template-columns: 2fr repeat(4, minmax(120px, 1fr));
 }
 
-.review-card:hover,
-.badge-card:hover,
-.leaderboard-row:hover,
-.quiz-option-btn:hover:not(:disabled) {
-  background: var(--cm-card-bg-elevated);
-  border-color: var(--cm-card-border-hover);
+@media (max-width: 960px) {
+  .filters-grid {
+    grid-template-columns: repeat(2, minmax(0, 1fr));
+  }
 }
 
-.cm-google-btn-wrap {
-  display: flex;
-  justify-content: center;
-  width: 100%;
+@media (max-width: 560px) {
+  .filters-grid {
+    grid-template-columns: 1fr;
+  }
 }
 
-.cm-auth-tagline {
-  margin: 0;
-  font-size: clamp(1.5rem, 2.8vw, 2.15rem);
-  font-weight: 800;
-  line-height: 1.2;
-  letter-spacing: -0.02em;
-  color: #DCE9E8;
+.alert-success {
+  background: rgba(34, 197, 94, 0.12);
+  border: 1px solid rgba(34, 197, 94, 0.35);
+  color: #bbf7d0;
+  padding: 0.75rem 1rem;
+  border-radius: 10px;
 }
 
-/* Movie & TV Detail Hero Card */
-.details-hero {
-  position: relative;
-  overflow: hidden;
-  padding: 2rem;
+.auth-divider {
+  display: flex;
+  align-items: center;
+  gap: 0.75rem;
+  color: #8b94a6;
+  font-size: 0.85rem;
 }
 
-.details-backdrop-scrim {
-  position: absolute;
-  inset: 0;
-  background: linear-gradient(
-    95deg,
-    rgba(7, 28, 39, 0.94) 0%,
-    rgba(12, 42, 56, 0.84) 55%,
-    rgba(7, 28, 39, 0.72) 100%
-  );
-  pointer-events: none;
+.auth-divider::before,
+.auth-divider::after {
+  content: "";
+  flex: 1;
+  height: 1px;
+  background: #232834;
 }
 
-.details-tagline {
-  margin: 0.3rem 0 0;
-  font-size: 1rem;
-  font-style: italic;
-  color: var(--cm-accent-light);
+.auth-footer-links {
+  display: flex;
+  justify-content: flex-end;
+  padding-top: 0.25rem;
+  border-top: 1px solid #232834;
 }
 
-.details-meta-pills {
+.gist-controls-bar {
   display: flex;
   flex-wrap: wrap;
   align-items: center;
-  gap: 0.6rem;
+  justify-content: space-between;
+  gap: 1rem;
 }
 
-.details-meta-pill {
-  display: inline-flex;
+.gist-control-group {
+  display: flex;
+  flex-wrap: wrap;
   align-items: center;
-  gap: 0.42rem;
-  padding: 0.34rem 0.72rem;
-  border-radius: 999px;
-  background: rgba(7, 28, 39, 0.62);
-  border: 1px solid var(--cm-card-border);
-  color: var(--cm-text);
-  font-size: 0.84rem;
-  font-weight: 500;
+  gap: 0.65rem;
 }
 
-.details-meta-pill svg {
-  color: var(--cm-accent-light);
-  flex-shrink: 0;
+.assistant-chat-box {
+  min-height: 440px;
+  display: flex;
+  flex-direction: column;
+  justify-content: space-between;
 }
 
-.details-synopsis {
-  margin: 0;
-  padding-top: 0.75rem;
-  border-top: 1px solid var(--cm-border);
-  line-height: 1.68;
-  color: var(--cm-text);
+.assistant-messages {
+  max-height: 540px;
+  overflow-y: auto;
+  padding-right: 0.25rem;
 }
 
-@media (max-width: 720px) {
-  .details-hero {
-    padding: 1.35rem;
-  }
-  .details-hero-content {
-    grid-template-columns: 1fr;
-  }
-  .details-poster-wrap {
-    max-width: 210px;
-  }
+.assistant-bubble {
+  padding: 0.9rem 1rem;
+  border-radius: 12px;
+  border: 1px solid #232834;
+  background: #141820;
 }
 
-.hero-spotlight-meta {
+.assistant-bubble.is-user {
+  background: rgba(139, 92, 246, 0.12);
+  border-color: rgba(139, 92, 246, 0.35);
+  margin-left: auto;
+  max-width: 82%;
+}
+
+.assistant-bubble-header {
   display: flex;
-  flex-wrap: wrap;
+  justify-content: space-between;
   align-items: center;
-  gap: 0.55rem;
+  gap: 0.5rem;
 }
 
-.cm-now-showing-pill {
-  display: inline-flex;
-  align-items: center;
-  padding: 0.2rem 0.65rem;
-  border-radius: 999px;
-  font-size: 0.72rem;
-  font-weight: 700;
-  letter-spacing: 0.08em;
-  text-transform: uppercase;
-  color: #a7f3d0;
-  background: rgba(16, 185, 129, 0.16);
-  border: 1px solid rgba(16, 185, 129, 0.42);
+.assistant-recs-grid {
+  display: grid;
+  grid-template-columns: repeat(auto-fill, minmax(230px, 1fr));
+  gap: 0.75rem;
+  margin-top: 0.9rem;
 }
 
-.cm-spotlight-title-compact {
-  font-size: clamp(1.35rem, 2.3vw, 1.85rem);
-  line-height: 1.2;
+.assistant-rec-card {
+  display: flex;
+  gap: 0.75rem;
+  padding: 0.6rem;
+  border-radius: 10px;
+  background: #0f1115;
+  border: 1px solid #232834;
+  text-decoration: none;
+  color: inherit;
+  transition: border-color 0.15s ease, transform 0.15s ease;
 }
 
-/* Application-wide Alignment, Filter Grid & Gist Consistency */
-.badge {
-  white-space: nowrap;
+.assistant-rec-card:hover {
+  border-color: #8b5cf6;
+  transform: translateY(-2px);
 }
 
-.chip-row {
+.assistant-rec-poster {
+  width: 54px;
+  height: 81px;
+  object-fit: cover;
+  border-radius: 6px;
+  flex-shrink: 0;
+}
+
+.assistant-rec-placeholder {
   display: flex;
-  flex-wrap: wrap;
   align-items: center;
-  gap: 0.45rem;
+  justify-content: center;
+  background: #1b2029;
+  color: #8b94a6;
+  font-size: 0.7rem;
+  text-align: center;
 }
 
-.hero-spotlight {
-  padding: 1.75rem var(--cm-card-pad);
+.assistant-input-row {
+  display: flex;
+  gap: 0.75rem;
+  padding-top: 0.5rem;
+  border-top: 1px solid #232834;
 }
 
-.filters-grid {
-  display: grid;
-  grid-template-columns: minmax(200px, 2fr) repeat(4, minmax(120px, 1fr));
-  gap: 0.85rem;
-  align-items: end;
+.assistant-input-row input {
+  flex: 1;
 }
 
-.filters-grid .field input,
-.filters-grid .field select {
-  width: 100%;
-  height: 42px;
-  min-height: 42px;
+/* Horizontal Movie Carousel & Rating Pills */
+.movie-carousel {
+  display: flex;
+  align-items: stretch;
+  gap: 1rem;
+  overflow-x: auto;
+  scroll-snap-type: x proximity;
+  padding-bottom: 0.65rem;
+  scrollbar-width: thin;
+  scrollbar-color: rgba(139, 92, 246, 0.45) transparent;
 }
 
-@media (max-width: 900px) {
-  .filters-grid {
-    grid-template-columns: repeat(2, minmax(0, 1fr));
-  }
+.movie-carousel > .movie-card {
+  flex: 0 0 176px;
+  scroll-snap-align: start;
 }
 
-@media (max-width: 560px) {
-  .filters-grid {
-    grid-template-columns: 1fr;
-  }
-  :root {
-    --cm-container-pad: 1rem;
-    --cm-card-pad: 1.1rem;
-  }
-}
-
-.gist-insights-grid {
-  display: grid;
-  grid-template-columns: repeat(3, minmax(0, 1fr));
-  gap: 1.25rem;
-  align-items: stretch;
-}
-
-@media (max-width: 860px) {
-  .gist-insights-grid {
-    grid-template-columns: 1fr;
-  }
-}
-
-.gist-share-card {
-  padding: 1.45rem 1.55rem;
-  border-radius: var(--cm-radius-md);
-  background: linear-gradient(135deg, #0d2b3a 0%, #143d51 60%, #071C27 100%);
-  border: 1px solid var(--cm-card-border-hover);
-  box-shadow: var(--cm-card-shadow);
-}
-
-.gist-share-footer {
-  margin-top: 0.35rem;
-  padding-top: 0.65rem;
-  border-top: 1px solid rgba(184, 216, 221, 0.14);
-  font-size: 0.78rem;
-  color: var(--cm-muted);
-}
-
-.cm-gist-share-actions {
-  align-items: center;
-  gap: 0.65rem;
-}
-
-/* Gist Page Card Presentation */
-.cm-gist-main-card {
-  display: flex;
-  flex-direction: column;
-  gap: 1.35rem;
-}
-
-.cm-gist-meta-bar {
-  display: flex;
-  flex-wrap: wrap;
-  align-items: center;
-  justify-content: space-between;
-  gap: 0.5rem 1rem;
-}
-
-.cm-gist-confidence-pill {
-  font-size: 0.76rem;
-  padding: 0.24rem 0.65rem;
-}
-
-.cm-gist-version-label {
-  font-size: 0.8rem;
-  color: var(--cm-muted);
-}
-
-.cm-gist-hero-copy {
-  display: flex;
-  flex-direction: column;
-  gap: 0.7rem;
-}
-
-.cm-gist-title {
-  margin: 0;
-  font-size: clamp(1.45rem, 2.5vw, 1.9rem);
-  font-weight: 800;
-  letter-spacing: -0.02em;
-  line-height: 1.2;
-  color: #f8fafc;
-}
-
-.cm-gist-allegation {
-  margin: 0;
-  font-size: 1.02rem;
-  font-weight: 600;
-  line-height: 1.48;
-  color: var(--cm-accent-light);
-}
-
-.cm-gist-roast {
-  margin: 0;
-  line-height: 1.65;
-  color: var(--cm-text);
-}
-
-.cm-gist-quote {
-  margin: 0.15rem 0 0;
-  padding: 0.55rem 0.9rem;
-  border-left: 3px solid var(--cm-accent);
-  background: rgba(7, 28, 39, 0.35);
-  border-radius: 0 8px 8px 0;
-  font-style: italic;
-  line-height: 1.55;
-  color: #cfe3e6;
-}
-
-.cm-gist-section {
-  padding-top: 1.1rem;
-  border-top: 1px solid rgba(184, 216, 221, 0.14);
-}
-
-.cm-gist-section-title {
-  margin: 0 0 0.25rem;
-  font-size: 1rem;
-  font-weight: 700;
-  color: #f1f5f9;
-}
-
-.cm-gist-insight-card {
-  display: flex;
-  flex-direction: column;
-  justify-content: space-between;
-}
-
-.cm-gist-insight-card h3 {
-  margin: 0;
-  font-size: 1.05rem;
-}
-
-.cm-genre-pill-list {
-  display: flex;
-  flex-wrap: wrap;
-  gap: 0.45rem;
-}
-
-.cm-genre-pill {
-  display: inline-flex;
-  align-items: center;
-  gap: 0.38rem;
-  padding: 0.28rem 0.62rem;
-  border-radius: 999px;
-  background: rgba(7, 28, 39, 0.5);
-  border: 1px solid rgba(184, 216, 221, 0.22);
-  color: var(--cm-text);
-  font-size: 0.8rem;
-  font-weight: 600;
-  white-space: nowrap;
-}
-
-.cm-genre-count {
-  display: inline-flex;
-  align-items: center;
-  justify-content: center;
-  min-width: 1.25rem;
-  height: 1.25rem;
-  padding: 0 0.32rem;
-  border-radius: 999px;
-  background: rgba(71, 124, 139, 0.4);
-  color: var(--cm-accent-light);
-  font-size: 0.72rem;
-  font-weight: 700;
-}
-
-.cm-credits-stack {
-  display: flex;
-  flex-direction: column;
-  gap: 0.75rem;
-}
-
-.cm-credit-group {
-  display: flex;
-  flex-direction: column;
-  gap: 0.2rem;
-}
-
-.cm-credit-label {
-  font-size: 0.72rem;
-  font-weight: 700;
-  letter-spacing: 0.06em;
-  text-transform: uppercase;
-  color: var(--cm-accent-light);
-}
-
-.cm-credit-names {
-  margin: 0;
-  font-size: 0.9rem;
-  font-weight: 600;
-  line-height: 1.48;
-  color: var(--cm-text);
-  overflow-wrap: break-word;
-}
-
-.cm-stat-row {
-  display: grid;
-  grid-template-columns: repeat(3, minmax(0, 1fr));
-  gap: 0.55rem;
-}
-
-.cm-stat-box {
-  display: flex;
-  flex-direction: column;
-  gap: 0.18rem;
-  padding: 0.58rem 0.65rem;
-  border-radius: 10px;
-  background: rgba(7, 28, 39, 0.48);
-  border: 1px solid rgba(184, 216, 221, 0.16);
-}
-
-.cm-stat-value {
-  font-size: 1.22rem;
-  font-weight: 800;
-  line-height: 1.15;
-  color: #f8fafc;
-  font-variant-numeric: tabular-nums;
-}
-
-.cm-stat-label {
-  font-size: 0.72rem;
-  color: var(--cm-muted);
-  font-weight: 600;
-}
-
-.cm-gist-subnote {
-  margin: 0.25rem 0 0;
-  font-size: 0.84rem;
-  color: var(--cm-muted);
-  line-height: 1.45;
-}
-
-/* ============================================================
-   CineMate Motion & Fluidity System (GPU-composited only)
-   ============================================================ */
-:root {
-  --cm-ease-out: cubic-bezier(0.16, 1, 0.3, 1);
-  --cm-ease-std: cubic-bezier(0.2, 0, 0, 1);
-  --cm-dur-fast: 120ms;
-  --cm-dur-base: 200ms;
-  --cm-dur-modal: 220ms;
-}
-
-@keyframes cm-fade-up {
-  from {
-    opacity: 0;
-    transform: translateY(6px);
-  }
-  to {
-    opacity: 1;
-    transform: translateY(0);
-  }
-}
-
-@keyframes cm-modal-in {
-  from {
-    opacity: 0;
-    transform: scale(0.97) translateY(6px);
-  }
-  to {
-    opacity: 1;
-    transform: scale(1) translateY(0);
-  }
-}
-
-@keyframes cm-fade-in {
-  from {
-    opacity: 0;
-  }
-  to {
-    opacity: 1;
-  }
-}
-
-main > .stack-lg,
-main > section,
-.movie-section {
-  animation: cm-fade-up var(--cm-dur-base) var(--cm-ease-out) both;
-}
-
-.movie-section {
-  content-visibility: auto;
-  contain-intrinsic-size: auto 340px;
-}
-
-.movie-card {
-  transition: transform var(--cm-dur-base) var(--cm-ease-std), border-color var(--cm-dur-base) ease;
-}
-
-.movie-card:hover {
-  transform: translateY(-4px);
-}
-
-.movie-card:active {
-  transform: translateY(-1px) scale(0.985);
-}
-
-.button,
-.pill,
-.chip,
-.tab,
-.cm-nav-link {
-  transition: transform var(--cm-dur-fast) var(--cm-ease-std), background-color var(--cm-dur-fast) ease, border-color var(--cm-dur-fast) ease, color var(--cm-dur-fast) ease, opacity var(--cm-dur-fast) ease;
-}
-
-.button:active:not(:disabled),
-.pill:active:not(:disabled),
-.chip:active:not(:disabled),
-.tab:active:not(:disabled) {
-  transform: scale(0.97);
-}
-
-.modal-backdrop {
-  animation: cm-fade-in var(--cm-dur-fast) ease both;
-}
-
-.modal-panel {
-  animation: cm-modal-in var(--cm-dur-modal) var(--cm-ease-out) both;
-}
-
-.cm-nav-dropdown,
-.dropdown-menu {
-  animation: cm-fade-up var(--cm-dur-fast) var(--cm-ease-out) both;
-}
-
-.assistant-bubble,
-.notification-item,
-.alert {
-  animation: cm-fade-up 180ms var(--cm-ease-out) both;
-}
-
-.assistant-rec-card {
-  transition: transform var(--cm-dur-fast) var(--cm-ease-std), border-color var(--cm-dur-fast) ease, background-color var(--cm-dur-fast) ease;
-}
-
-.assistant-rec-card:hover {
-  transform: translateY(-2px);
-}
-
-.cm-typing-row {
-  display: inline-flex;
-  align-items: center;
-  gap: 0.45rem;
-}
-
-.cm-typing-dots {
-  display: inline-flex;
-  gap: 0.22rem;
-  align-items: center;
-}
-
-.cm-typing-dots span {
-  width: 5px;
-  height: 5px;
-  border-radius: 50%;
-  background: var(--cm-accent-light);
-  opacity: 0.35;
-  animation: cm-dot-pulse 1s infinite ease-in-out;
-}
-
-.cm-typing-dots span:nth-child(2) {
-  animation-delay: 0.16s;
-}
-
-.cm-typing-dots span:nth-child(3) {
-  animation-delay: 0.32s;
-}
-
-@keyframes cm-dot-pulse {
-  0%, 80%, 100% {
-    opacity: 0.3;
-    transform: translateY(0);
-  }
-  40% {
-    opacity: 1;
-    transform: translateY(-2px);
-  }
-}
-
-@media (max-width: 768px) {
-  .site-header,
-  .modal-backdrop,
-  .cm-nav-drawer,
-  .cm-glass {
-    backdrop-filter: none !important;
-    -webkit-backdrop-filter: none !important;
-  }
-}
-
-@media (prefers-reduced-motion: reduce) {
-  *,
-  *::before,
-  *::after {
-    animation-duration: 0.01ms !important;
-    animation-iteration-count: 1 !important;
-    transition-duration: 0.01ms !important;
-    scroll-behavior: auto !important;
-  }
-}
-
-/* ============================================================
-   Stage 2: Discord-Inspired 3-Panel Communication & Compact Cards
-   ============================================================ */
-.cm-chat-shell {
-  display: grid;
-  grid-template-columns: 64px 290px minmax(0, 1fr);
-  height: calc(100vh - 118px);
-  min-height: 540px;
-  border: 1px solid var(--cm-border);
-  border-radius: 16px;
-  overflow: hidden;
-  background: rgba(6, 23, 33, 0.94);
-}
-
-.cm-nav-rail {
-  display: flex;
-  flex-direction: column;
-  align-items: center;
-  gap: 0.55rem;
-  padding: 0.75rem 0.45rem;
-  background: rgba(4, 16, 24, 0.96);
-  border-right: 1px solid var(--cm-border);
-  overflow-y: auto;
-}
-
-.cm-rail-item {
-  position: relative;
-  width: 44px;
-  height: 44px;
-  border-radius: 14px;
-  border: 1px solid rgba(184, 216, 221, 0.16);
-  background: rgba(16, 50, 66, 0.7);
-  color: var(--cm-text);
-  display: grid;
-  place-items: center;
-  font-weight: 700;
-  font-size: 0.85rem;
-  cursor: pointer;
-  text-decoration: none;
-  transition: transform 120ms ease, border-radius 150ms ease, background-color 150ms ease, border-color 150ms ease;
-}
-
-.cm-rail-item:hover,
-.cm-rail-item.is-active {
-  border-radius: 12px;
-  background: linear-gradient(135deg, #1d4e63 0%, #3a7587 100%);
-  border-color: var(--cm-accent-light);
-}
-
-.cm-rail-divider {
-  width: 28px;
-  height: 1px;
-  background: var(--cm-border);
-}
-
-.cm-rail-footer {
-  margin-top: auto;
-  display: flex;
-  flex-direction: column;
-  gap: 0.5rem;
-}
-
-.cm-rail-badge {
-  position: absolute;
-  top: -4px;
-  right: -4px;
-  min-width: 18px;
-  height: 18px;
-  padding: 0 4px;
-  border-radius: 999px;
-  background: #ef4444;
-  color: #fff;
-  font-size: 0.68rem;
-  display: grid;
-  place-items: center;
-}
-
-.cm-chat-sidebar {
-  display: flex;
-  flex-direction: column;
-  min-height: 0;
-  background: rgba(9, 31, 43, 0.92);
-  border-right: 1px solid var(--cm-border);
-}
-
-.cm-sidebar-header {
-  display: flex;
-  align-items: center;
-  justify-content: space-between;
-  padding: 0.85rem 0.9rem;
-  border-bottom: 1px solid var(--cm-border);
-}
-
-.cm-sidebar-header h2 {
-  margin: 0;
-  font-size: 1.02rem;
-}
-
-.cm-sidebar-search {
-  padding: 0.65rem 0.75rem;
-  border-bottom: 1px solid rgba(184, 216, 221, 0.08);
-}
-
-.cm-sidebar-search input {
-  width: 100%;
-}
-
-.cm-sidebar-scroll {
-  flex: 1;
-  overflow-y: auto;
-  padding: 0.5rem;
-}
-
-.cm-sidebar-section {
-  margin-bottom: 0.85rem;
-}
-
-.cm-sidebar-section-title {
-  font-size: 0.72rem;
-  text-transform: uppercase;
-  letter-spacing: 0.06em;
-  color: var(--cm-muted);
-  padding: 0.25rem 0.45rem;
-  font-weight: 700;
-}
-
-.cm-sidebar-empty {
-  font-size: 0.82rem;
-  padding: 0.35rem 0.45rem;
-  margin: 0;
-}
-
-.cm-conv-item {
-  width: 100%;
-  display: flex;
-  align-items: center;
-  gap: 0.6rem;
-  padding: 0.55rem 0.6rem;
-  border-radius: 10px;
-  border: 1px solid transparent;
-  background: transparent;
-  color: var(--cm-text);
-  text-align: left;
-  cursor: pointer;
-  transition: background-color 140ms ease, border-color 140ms ease;
-}
-
-.cm-conv-item:hover {
-  background: rgba(25, 70, 90, 0.45);
-}
-
-.cm-conv-item.is-active {
-  background: rgba(36, 85, 104, 0.75);
-  border-color: rgba(184, 216, 221, 0.25);
-}
-
-.cm-conv-main {
-  flex: 1;
-  min-width: 0;
-  display: flex;
-  flex-direction: column;
-}
-
-.cm-conv-name {
-  font-size: 0.88rem;
-  white-space: nowrap;
-  overflow: hidden;
-  text-overflow: ellipsis;
-}
-
-.cm-conv-preview {
-  font-size: 0.76rem;
-  color: var(--cm-muted);
-  white-space: nowrap;
-  overflow: hidden;
-  text-overflow: ellipsis;
-}
-
-.cm-presence-dot {
-  width: 9px;
-  height: 9px;
-  border-radius: 50%;
-  background: rgba(148, 163, 184, 0.45);
-  flex-shrink: 0;
-}
-
-.cm-presence-dot.is-online {
-  background: #22c55e;
-}
-
-.cm-group-avatar {
-  width: 28px;
-  height: 28px;
-  border-radius: 8px;
-  background: rgba(71, 124, 139, 0.45);
-  display: grid;
-  place-items: center;
-  font-size: 0.72rem;
-  font-weight: 700;
-  flex-shrink: 0;
-}
-
-.cm-unread-badge {
-  min-width: 20px;
-  height: 20px;
-  padding: 0 6px;
-  border-radius: 999px;
-  background: var(--cm-accent);
-  color: #fff;
-  font-size: 0.72rem;
-  font-weight: 700;
-  display: grid;
-  place-items: center;
-}
-
-.cm-group-creator {
-  padding: 0.75rem;
-  border-bottom: 1px solid var(--cm-border);
-  background: rgba(7, 25, 36, 0.9);
-}
-
-.cm-group-picker-list {
-  max-height: 120px;
-  overflow-y: auto;
-  display: flex;
-  flex-direction: column;
-  gap: 0.25rem;
-}
-
-.cm-group-picker-item {
-  display: flex;
-  align-items: center;
-  gap: 0.45rem;
-  font-size: 0.82rem;
-  cursor: pointer;
-}
-
-.cm-chat-main {
-  display: flex;
-  flex-direction: column;
-  min-height: 0;
-  min-width: 0;
-}
-
-.cm-chat-empty-state {
-  justify-content: center;
-  align-items: center;
-  padding: 2rem;
-}
-
-.cm-empty-card {
-  text-align: center;
-  max-width: 340px;
-}
-
-.cm-chat-header {
-  display: flex;
-  align-items: center;
-  justify-content: space-between;
-  padding: 0.75rem 1rem;
-  border-bottom: 1px solid var(--cm-border);
-  background: rgba(9, 31, 43, 0.85);
-}
-
-.cm-chat-header-left {
-  display: flex;
-  align-items: center;
-  gap: 0.75rem;
-}
-
-.cm-chat-header-title {
-  margin: 0;
-  font-size: 1rem;
-}
-
-.cm-chat-header-sub {
-  font-size: 0.76rem;
-  color: var(--cm-muted);
-}
-
-.cm-chat-header-sub.is-online {
-  color: #4ade80;
-}
-
-.cm-group-members-panel {
-  padding: 0.75rem 1rem;
-  border-bottom: 1px solid var(--cm-border);
-  background: rgba(7, 24, 34, 0.92);
-  display: flex;
-  flex-direction: column;
-  gap: 0.5rem;
-}
-
-.cm-group-members-list {
-  display: flex;
-  flex-wrap: wrap;
-  gap: 0.5rem;
-}
-
-.cm-group-member-row {
-  display: inline-flex;
-  align-items: center;
-  gap: 0.45rem;
-  padding: 0.25rem 0.55rem;
-  border-radius: 999px;
-  background: rgba(18, 55, 71, 0.7);
-  font-size: 0.8rem;
-}
-
-.cm-group-add-row {
-  display: flex;
-  flex-wrap: wrap;
-  gap: 0.45rem;
-  align-items: center;
-}
-
-.cm-messages-scroll {
-  flex: 1;
-  overflow-y: auto;
-  padding: 1rem;
-  display: flex;
-  flex-direction: column;
-  gap: 0.65rem;
-}
-
-.cm-load-older-wrap {
-  display: flex;
-  justify-content: center;
-  margin-bottom: 0.35rem;
-}
-
-.cm-msg-row {
-  display: flex;
-}
-
-.cm-msg-row.is-own {
-  justify-content: flex-end;
-}
-
-.cm-msg-row.is-other {
-  justify-content: flex-start;
-}
-
-.cm-msg-row.is-optimistic {
-  opacity: 0.75;
-}
-
-.cm-msg-bubble {
-  max-width: min(78%, 540px);
-  padding: 0.6rem 0.8rem;
-  border-radius: 14px;
-  border: 1px solid rgba(184, 216, 221, 0.14);
-  background: rgba(16, 50, 66, 0.78);
-  animation: cm-fade-up 160ms var(--cm-ease-out) both;
-}
-
-.cm-msg-bubble.is-own {
-  background: rgba(31, 83, 104, 0.88);
-  border-color: rgba(184, 216, 221, 0.24);
-}
-
-.cm-msg-bubble.is-failed {
-  border-color: rgba(239, 68, 68, 0.65);
-}
-
-.cm-msg-header {
-  display: flex;
-  align-items: baseline;
-  gap: 0.5rem;
-  margin-bottom: 0.2rem;
-}
-
-.cm-msg-sender {
-  font-size: 0.78rem;
-  color: var(--cm-accent-light);
-}
-
-.cm-msg-time {
-  font-size: 0.7rem;
-  color: var(--cm-muted);
-}
-
-.cm-msg-edited {
-  font-style: italic;
-}
-
-.cm-msg-reply-quote {
-  font-size: 0.76rem;
-  color: var(--cm-muted);
-  border-left: 2px solid var(--cm-accent);
-  padding-left: 0.45rem;
-  margin-bottom: 0.35rem;
-  white-space: nowrap;
-  overflow: hidden;
-  text-overflow: ellipsis;
-}
-
-.cm-msg-text {
-  margin: 0;
-  font-size: 0.92rem;
-  line-height: 1.45;
-  white-space: pre-wrap;
-  word-break: break-word;
-}
-
-.cm-msg-deleted-text {
-  margin: 0;
-  font-size: 0.84rem;
-  font-style: italic;
-  color: var(--cm-muted);
-}
-
-/* Compact WhatsApp-style attachments (max 250px, 44px poster) */
-.cm-msg-attachments {
-  display: flex;
-  flex-wrap: wrap;
-  gap: 0.45rem;
-  margin-top: 0.45rem;
-}
-
-.cm-chat-attachment {
-  display: inline-flex;
-  align-items: center;
-  gap: 0.55rem;
-  max-width: 250px;
-  width: fit-content;
-  padding: 0.38rem 0.5rem;
-  border-radius: 10px;
-  background: rgba(7, 25, 36, 0.72);
-  border: 1px solid rgba(184, 216, 221, 0.16);
-  color: var(--cm-text);
-  text-decoration: none;
-  transition: transform 120ms ease, border-color 140ms ease;
-}
-
-.cm-chat-attachment:hover {
-  transform: translateY(-1px);
-  border-color: var(--cm-accent-light);
-}
-
-.cm-chat-attachment-poster {
-  width: 44px;
-  height: 66px;
-  object-fit: cover;
-  border-radius: 6px;
-  flex-shrink: 0;
-}
-
-.cm-chat-attachment-poster-fallback {
-  display: grid;
-  place-items: center;
-  background: rgba(36, 85, 104, 0.6);
-  font-size: 0.7rem;
-}
-
-.cm-chat-attachment-meta {
-  min-width: 0;
-  display: flex;
-  flex-direction: column;
-  gap: 0.15rem;
-}
-
-.cm-chat-attachment-title {
-  font-size: 0.82rem;
-  line-height: 1.25;
-  display: -webkit-box;
-  -webkit-line-clamp: 2;
-  -webkit-box-orient: vertical;
-  overflow: hidden;
-}
-
-.cm-chat-attachment-sub {
-  font-size: 0.72rem;
-  color: var(--cm-muted);
-  white-space: nowrap;
-  overflow: hidden;
-  text-overflow: ellipsis;
-}
-
-.cm-chat-attachment-gif {
-  position: relative;
-  padding: 0.25rem;
-}
-
-.cm-chat-gif-img {
-  max-width: 230px;
-  max-height: 180px;
-  border-radius: 8px;
-  display: block;
-}
-
-.cm-chat-gif-tag {
-  position: absolute;
-  bottom: 6px;
-  left: 8px;
-  font-size: 0.65rem;
-  font-weight: 700;
-  padding: 1px 5px;
-  border-radius: 4px;
-  background: rgba(0, 0, 0, 0.65);
-  color: #fff;
-}
-
-.cm-msg-reactions {
-  display: flex;
-  flex-wrap: wrap;
-  gap: 0.3rem;
-  margin-top: 0.35rem;
-}
-
-.cm-reaction-pill {
-  display: inline-flex;
-  align-items: center;
-  gap: 0.25rem;
-  padding: 0.12rem 0.42rem;
-  border-radius: 999px;
-  border: 1px solid rgba(184, 216, 221, 0.2);
-  background: rgba(7, 25, 36, 0.65);
-  color: var(--cm-text);
-  font-size: 0.75rem;
-  cursor: pointer;
-}
-
-.cm-reaction-pill.is-active {
-  border-color: var(--cm-accent-light);
-  background: rgba(71, 124, 139, 0.55);
-}
-
-.cm-msg-actions {
-  display: flex;
-  flex-wrap: wrap;
-  gap: 0.45rem;
-  margin-top: 0.3rem;
-  opacity: 0.75;
-}
-
-.cm-msg-bubble:hover .cm-msg-actions,
-.cm-msg-bubble:focus-within .cm-msg-actions {
-  opacity: 1;
-}
-
-.cm-msg-action-btn {
-  background: none;
-  border: none;
-  padding: 0;
-  color: var(--cm-muted);
-  font-size: 0.72rem;
-  cursor: pointer;
-}
-
-.cm-msg-action-btn:hover {
-  color: #fff;
-}
-
-.cm-msg-action-btn.is-danger {
-  color: #fca5a5;
-}
-
-.cm-msg-confirm-delete {
-  display: inline-flex;
-  gap: 0.4rem;
-}
-
-.cm-reaction-picker {
-  display: flex;
-  gap: 0.3rem;
-  margin-top: 0.35rem;
-  padding: 0.25rem 0.4rem;
-  border-radius: 999px;
-  background: rgba(7, 25, 36, 0.92);
-  width: fit-content;
-}
-
-.cm-reaction-choice {
-  background: none;
-  border: none;
-  cursor: pointer;
-  font-size: 0.95rem;
-  padding: 0.1rem;
-}
-
-.cm-typing-indicator {
-  display: inline-flex;
-  align-items: center;
-  gap: 0.45rem;
-  font-size: 0.78rem;
-  color: var(--cm-muted);
-}
-
-.cm-composer-wrap {
-  padding: 0.65rem 0.9rem;
-  border-top: 1px solid var(--cm-border);
-  background: rgba(9, 31, 43, 0.9);
-  display: flex;
-  flex-direction: column;
-  gap: 0.45rem;
-}
-
-.cm-composer-banner {
-  display: flex;
-  align-items: center;
-  justify-content: space-between;
-  padding: 0.3rem 0.6rem;
-  border-radius: 8px;
-  background: rgba(18, 55, 71, 0.7);
-  font-size: 0.78rem;
-}
-
-.cm-composer-form {
-  display: flex;
-  gap: 0.5rem;
-  align-items: center;
-}
-
-.cm-composer-form input {
-  flex: 1;
-}
-
-.cm-pending-attachments {
-  display: flex;
-  flex-wrap: wrap;
-  gap: 0.5rem;
-}
-
-.cm-pending-att-item {
-  display: inline-flex;
-  align-items: center;
-  gap: 0.25rem;
-}
-
-.cm-attach-popover {
-  padding: 0.55rem;
-  border-radius: 10px;
-  background: rgba(7, 25, 36, 0.92);
-  border: 1px solid var(--cm-border);
-}
-
-.cm-attach-link-row {
-  display: flex;
-  flex-wrap: wrap;
-  gap: 0.4rem;
-}
-
-.cm-btn-compact {
-  padding: 0.35rem 0.7rem;
-  font-size: 0.8rem;
-}
-
-.cm-inline-error {
-  color: #fca5a5;
-  font-size: 0.76rem;
-}
-
-.cm-mobile-back {
-  display: none;
-}
-
-@media (max-width: 900px) {
-  .cm-chat-shell {
-    grid-template-columns: 56px minmax(0, 1fr);
-    height: calc(100vh - 96px);
-  }
-
-  .cm-chat-shell.is-mobile-list .cm-chat-main {
-    display: none;
-  }
-
-  .cm-chat-shell.is-mobile-chat {
-    grid-template-columns: minmax(0, 1fr);
-  }
-
-  .cm-chat-shell.is-mobile-chat .cm-nav-rail,
-  .cm-chat-shell.is-mobile-chat .cm-chat-sidebar {
-    display: none;
-  }
-
-  .cm-mobile-back {
-    display: inline-flex;
-  }
-
-  .cm-msg-bubble {
-    max-width: 88%;
-  }
-}
-
-.cm-rail-communities {
-  display: flex;
-  flex-direction: column;
-  gap: 0.45rem;
-}
-
-.cm-comm-tabs {
-  display: flex;
-  gap: 0.25rem;
-  padding: 0.4rem 0.6rem;
-  border-bottom: 1px solid var(--cm-border);
-  overflow-x: auto;
-}
-
-.cm-comm-tab {
-  background: transparent;
-  border: 1px solid transparent;
-  border-radius: 8px;
-  color: var(--cm-muted);
-  font-size: 0.76rem;
-  padding: 0.25rem 0.5rem;
-  cursor: pointer;
-}
-
-.cm-comm-tab.is-active {
-  background: rgba(36, 85, 104, 0.75);
-  border-color: rgba(184, 216, 221, 0.25);
-  color: #fff;
-}
-
-.cm-sidebar-section-header {
-  display: flex;
-  align-items: center;
-  justify-content: space-between;
-  padding-right: 0.4rem;
-}
-
-.cm-channel-select-btn {
-  flex: 1;
-  background: none;
-  border: none;
-  color: inherit;
-  text-align: left;
-  cursor: pointer;
-  padding: 0;
-  font-size: 0.88rem;
-}
-
-.cm-comm-member-card {
-  display: flex;
-  align-items: center;
-  justify-content: space-between;
-  gap: 0.5rem;
-  padding: 0.45rem 0.55rem;
-  border-radius: 8px;
-  background: rgba(16, 50, 66, 0.45);
-}
-
-.cm-comm-member-actions {
-  display: flex;
-  gap: 0.4rem;
-  flex-shrink: 0;
-}
-
-.cm-comm-discover-grid {
-  display: grid;
-  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
-  gap: 0.75rem;
-}
-
-.cm-attach-results-list {
-  display: flex;
-  flex-direction: column;
-  gap: 0.35rem;
-  max-height: 180px;
-  overflow-y: auto;
-}
-
-.cm-attach-result-item {
-  display: flex;
-  align-items: center;
-  gap: 0.55rem;
-  padding: 0.35rem 0.5rem;
-  border-radius: 8px;
-  border: 1px solid transparent;
-  background: rgba(16, 50, 66, 0.5);
-  color: var(--cm-text);
-  text-align: left;
-  cursor: pointer;
-}
-
-.cm-attach-result-item:hover {
-  border-color: var(--cm-accent-light);
-}
-
-.cm-attach-result-item img {
-  border-radius: 4px;
-  object-fit: cover;
-}
-
-.cm-gif-picker-grid {
-  display: grid;
-  grid-template-columns: repeat(auto-fill, minmax(96px, 1fr));
-  gap: 0.4rem;
-  max-height: 180px;
-  overflow-y: auto;
-}
-
-.cm-gif-picker-btn {
-  padding: 0;
-  border: 1px solid var(--cm-border);
-  border-radius: 8px;
-  overflow: hidden;
-  background: transparent;
-  cursor: pointer;
-  height: 76px;
-}
-
-.cm-gif-picker-btn img {
-  width: 100%;
-  height: 100%;
-  object-fit: cover;
-  display: block;
-}
-
-.cm-poll-card {
-  width: min(100%, 300px);
-  display: flex;
-  flex-direction: column;
-  gap: 0.45rem;
-}
-
-.cm-poll-header {
-  display: flex;
-  justify-content: space-between;
-  align-items: flex-start;
-  gap: 0.5rem;
-}
-
-.cm-poll-question {
-  font-size: 0.9rem;
-}
-
-.cm-poll-badge {
-  font-size: 0.68rem;
-  padding: 0.1rem 0.4rem;
-  border-radius: 999px;
-  background: rgba(71, 124, 139, 0.4);
-  color: var(--cm-accent-light);
-}
-
-.cm-poll-options {
-  display: flex;
-  flex-direction: column;
-  gap: 0.35rem;
-}
-
-.cm-poll-option {
-  position: relative;
-  overflow: hidden;
-  display: flex;
-  justify-content: space-between;
-  align-items: center;
-  gap: 0.5rem;
-  padding: 0.42rem 0.6rem;
-  border-radius: 8px;
-  border: 1px solid rgba(184, 216, 221, 0.22);
-  background: rgba(7, 25, 36, 0.7);
-  color: var(--cm-text);
-  font-size: 0.82rem;
-  cursor: pointer;
-  text-align: left;
-}
-
-.cm-poll-option.is-selected {
-  border-color: var(--cm-accent-light);
-}
-
-.cm-poll-bar {
-  position: absolute;
-  left: 0;
-  top: 0;
-  bottom: 0;
-  background: rgba(71, 124, 139, 0.35);
-  transition: width 200ms ease;
-  pointer-events: none;
-}
-
-.cm-poll-opt-text,
-.cm-poll-opt-count {
-  position: relative;
-  z-index: 1;
-}
-
-.cm-poll-opt-count {
-  font-size: 0.74rem;
-  color: var(--cm-muted);
-  flex-shrink: 0;
-}
-
-.cm-poll-footer {
-  display: flex;
-  justify-content: space-between;
-  font-size: 0.72rem;
-  color: var(--cm-muted);
-}
-
-.cm-share-modal-backdrop {
-  z-index: 1000;
-}
-
-.cm-request-card {
-  padding: 0.6rem 0.7rem;
-  border-radius: 10px;
-  border: 1px solid var(--cm-border);
-  background: rgba(16, 50, 66, 0.55);
-  margin: 0.25rem 0.5rem;
-}
-
-.cm-request-banner {
-  padding: 0.55rem 0.75rem;
-  border-radius: 10px;
-  border: 1px solid rgba(184, 216, 221, 0.24);
-  background: rgba(16, 50, 66, 0.85);
-  font-size: 0.84rem;
-  margin-bottom: 0.45rem;
-}
-
-.cm-cinebot-bar {
-  display: flex;
-  flex-wrap: wrap;
-  align-items: center;
-  gap: 0.35rem;
-  padding: 0.25rem 0 0.4rem;
-}
-
-.cm-msg-bubble.is-bot {
-  border-color: rgba(124, 198, 214, 0.38);
-  background: linear-gradient(135deg, rgba(16, 50, 66, 0.92), rgba(22, 68, 88, 0.92));
-}
-
-.cm-bot-badge {
-  display: inline-flex;
-  align-items: center;
-  padding: 0.08rem 0.38rem;
-  border-radius: 999px;
-  font-size: 0.66rem;
-  font-weight: 700;
-  letter-spacing: 0.04em;
-  background: rgba(124, 198, 214, 0.22);
-  color: var(--cm-accent-light);
-}
-
-.cm-msg-handle {
-  font-size: 0.72rem;
-  color: var(--cm-muted);
-}
-
-.cm-bot-actions {
-  display: flex;
-  flex-wrap: wrap;
-  gap: 0.4rem;
-  margin-top: 0.5rem;
-}
-
-/* CineMate Final Design System & Feature Modules */
-.filters-grid {
-  grid-template-columns: 2fr repeat(4, minmax(120px, 1fr));
-}
-
-@media (max-width: 960px) {
-  .filters-grid {
-    grid-template-columns: repeat(2, minmax(0, 1fr));
-  }
-}
-
-@media (max-width: 560px) {
-  .filters-grid {
-    grid-template-columns: 1fr;
-  }
-}
-
-.alert-success {
-  background: rgba(34, 197, 94, 0.12);
-  border: 1px solid rgba(34, 197, 94, 0.35);
-  color: #bbf7d0;
-  padding: 0.75rem 1rem;
-  border-radius: 10px;
-}
-
-.auth-divider {
-  display: flex;
-  align-items: center;
-  gap: 0.75rem;
-  color: #8b94a6;
-  font-size: 0.85rem;
-}
-
-.auth-divider::before,
-.auth-divider::after {
-  content: "";
-  flex: 1;
-  height: 1px;
-  background: #232834;
-}
-
-.auth-footer-links {
-  display: flex;
-  justify-content: flex-end;
-  padding-top: 0.25rem;
-  border-top: 1px solid #232834;
-}
-
-.gist-controls-bar {
-  display: flex;
-  flex-wrap: wrap;
-  align-items: center;
-  justify-content: space-between;
-  gap: 1rem;
-}
-
-.gist-control-group {
-  display: flex;
-  flex-wrap: wrap;
-  align-items: center;
-  gap: 0.65rem;
-}
-
-.assistant-chat-box {
-  min-height: 440px;
-  display: flex;
-  flex-direction: column;
-  justify-content: space-between;
-}
-
-.assistant-messages {
-  max-height: 540px;
-  overflow-y: auto;
-  padding-right: 0.25rem;
-}
-
-.assistant-bubble {
-  padding: 0.9rem 1rem;
-  border-radius: 12px;
-  border: 1px solid #232834;
-  background: #141820;
-}
-
-.assistant-bubble.is-user {
-  background: rgba(139, 92, 246, 0.12);
-  border-color: rgba(139, 92, 246, 0.35);
-  margin-left: auto;
-  max-width: 82%;
-}
-
-.assistant-bubble-header {
-  display: flex;
-  justify-content: space-between;
-  align-items: center;
-  gap: 0.5rem;
-}
-
-.assistant-recs-grid {
-  display: grid;
-  grid-template-columns: repeat(auto-fill, minmax(230px, 1fr));
-  gap: 0.75rem;
-  margin-top: 0.9rem;
-}
-
-.assistant-rec-card {
-  display: flex;
-  gap: 0.75rem;
-  padding: 0.6rem;
-  border-radius: 10px;
-  background: #0f1115;
-  border: 1px solid #232834;
-  text-decoration: none;
-  color: inherit;
-  transition: border-color 0.15s ease, transform 0.15s ease;
-}
-
-.assistant-rec-card:hover {
-  border-color: #8b5cf6;
-  transform: translateY(-2px);
-}
-
-.assistant-rec-poster {
-  width: 54px;
-  height: 81px;
-  object-fit: cover;
-  border-radius: 6px;
-  flex-shrink: 0;
-}
-
-.assistant-rec-placeholder {
-  display: flex;
-  align-items: center;
-  justify-content: center;
-  background: #1b2029;
-  color: #8b94a6;
-  font-size: 0.7rem;
-  text-align: center;
-}
-
-.assistant-input-row {
-  display: flex;
-  gap: 0.75rem;
-  padding-top: 0.5rem;
-  border-top: 1px solid #232834;
-}
-
-.assistant-input-row input {
-  flex: 1;
-}
-
-/* Horizontal Movie Carousel & Rating Pills */
-.movie-carousel {
-  display: flex;
-  align-items: stretch;
-  gap: 1rem;
-  overflow-x: auto;
-  scroll-snap-type: x proximity;
-  padding-bottom: 0.65rem;
-  scrollbar-width: thin;
-  scrollbar-color: rgba(139, 92, 246, 0.45) transparent;
-}
-
-.movie-carousel > .movie-card {
-  flex: 0 0 176px;
-  scroll-snap-align: start;
-}
-
-@media (max-width: 640px) {
-  .movie-carousel > .movie-card {
-    flex: 0 0 144px;
+@media (max-width: 640px) {
+  .movie-carousel > .movie-card {
+    flex: 0 0 144px;
   }
 }
 
@@ -5896,10 +4401,12 @@ main > section,
   }
   .cm-user-link {
     height: 30px;
-    max-width: 78px;
+    line-height: 28px;
+    display: inline-block;
+    max-width: 132px;
     min-width: 0;
     flex: 0 1 auto;
-    padding: 0 0.45rem;
+    padding: 0 0.48rem;
     font-size: 0.73rem;
   }
   .cm-mobile-drawer {
@@ -5936,10 +4443,12 @@ main > section,
   }
   .cm-user-link {
     height: 28px;
-    max-width: 68px;
+    line-height: 26px;
+    display: inline-block;
+    max-width: 112px;
     min-width: 0;
     flex: 0 1 auto;
-    padding: 0 0.4rem;
+    padding: 0 0.42rem;
     font-size: 0.7rem;
   }
 }
@@ -6394,26 +4903,111 @@ main > section,
   padding: 2rem;
 }
 
-/* Foundational Consistency: Typography, Overflow Guards, Control Heights & Reduced Motion */
+/* Foundational Consistency: Premium Cinematic Typography, Overflow Guards & Control Heights */
 html,
 body {
   overflow-x: hidden;
+  font-family: var(--font-body);
+  font-size: 15px;
+  line-height: 1.55;
+}
+
+h1,
+h2,
+h3,
+h4,
+.cm-brand-name,
+.profile-display-name,
+.hero-title {
+  font-family: var(--font-heading);
+}
+
+.hero-title,
+.spotlight-title {
+  font-size: 3rem;
+  font-weight: 700;
+  letter-spacing: -0.025em;
+  line-height: 1.12;
 }
 
-h1 {
-  font-size: clamp(1.55rem, 2.4vw, 2.05rem);
-  font-weight: 750;
+h1,
+.page-header h1 {
+  font-size: 2rem;
+  font-weight: 700;
   letter-spacing: -0.02em;
   line-height: 1.2;
 }
 
-h2 {
-  font-size: clamp(1.15rem, 1.7vw, 1.38rem);
-  font-weight: 700;
+h2,
+.section-header h2 {
+  font-size: 1.5rem;
+  font-weight: 600;
   letter-spacing: -0.015em;
   line-height: 1.25;
 }
 
+h3,
+.movie-card-title {
+  font-size: 1.125rem;
+  font-weight: 600;
+  letter-spacing: -0.01em;
+  line-height: 1.3;
+}
+
+.button,
+button.button,
+.cm-nav-link,
+.cm-comm-tab {
+  font-family: var(--font-body);
+  font-size: 14px;
+  font-weight: 600;
+  text-transform: none;
+}
+
+@media (max-width: 640px) {
+  html,
+  body {
+    font-size: 14px;
+  }
+  .hero-title,
+  .spotlight-title {
+    font-size: 2.125rem;
+  }
+  h1,
+  .page-header h1 {
+    font-size: 1.625rem;
+  }
+  h2,
+  .section-header h2 {
+    font-size: 1.3125rem;
+  }
+  h3,
+  .movie-card-title {
+    font-size: 1rem;
+  }
+}
+
+@media (max-width: 360px) {
+  :root {
+    --cm-container-pad: 0.75rem;
+  }
+  .cm-header-right {
+    gap: 0.2rem;
+  }
+  .notif-nav-btn,
+  .cm-logout-btn,
+  .cm-signin-btn,
+  .cm-mobile-menu-btn {
+    padding: 0 0.34rem;
+    font-size: 0.68rem;
+  }
+  .cm-user-link {
+    max-width: 78px;
+    padding: 0 0.36rem;
+    font-size: 0.68rem;
+  }
+}
+
 .card,
 .cm-auth-hero,
 .cm-auth-panel,
@@ -7034,6 +5628,7 @@ main > section,
   background: rgba(4, 16, 24, 0.96);
   border-right: 1px solid var(--cm-border);
   overflow-y: auto;
+  overflow-x: hidden;
 }
 
 .cm-rail-item {
@@ -7623,10 +6218,12 @@ main > section,
   display: flex;
   gap: 0.5rem;
   align-items: center;
+  min-width: 0;
 }
 
 .cm-composer-form input {
-  flex: 1;
+  flex: 1 1 auto;
+  min-width: 0;
 }
 
 .cm-pending-attachments {
```
