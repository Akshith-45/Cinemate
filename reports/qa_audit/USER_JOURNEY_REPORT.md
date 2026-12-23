# RAID — User Journey Report

All authenticated journeys were executed in a live browser against `https://raid-movies.vercel.app/` using a dedicated synthetic QA account (`@qa_raid_9471`), without modifying any real user accounts.

## Journey A — Discover → Movie Details → Watchlist → Watch → Review → Unreleased Gate
- **Status:** **PASS**
- **Steps Verified:**
  1. Registered `@qa_raid_9471` via `/login` → Create Account.
  2. Opened `/movies/299534` (*Avengers: Endgame*), added to Watchlist (`In Watchlist`) and marked `Watched`. Reloaded page and verified persistence.
  3. Submitted a review, reloaded `/movies/299534` to confirm persistence, then deleted the test review.
  4. Opened unreleased `/movies/1003598` (*Avengers: Secret Wars*, `2027-12-15`) and verified `Mark Watched` / `+ Rewatch` are disabled and `Write a Review` is replaced by `Reviews unlock after release (2027-12-15)`.

## Journey B — Find Friends → Search → Follow → Profile → Unfollow
- **Status:** **PASS** (Minor UX note: Suggested Taste Matches stay visible during search)
- **Steps Verified:**
  1. Opened `/friends`, searched `"Nalla"`, located `@Nalla_kamalam`.
  2. Opened profile `/users/6b2a9a39a78b8e791217d057` and toggled `Follow` → `Following` → `Unfollow` → `Follow`.

## Journey C — Collections Create → Edit → Add Movie → Remove Movie → Delete
- **Status:** **PASS**
- **Steps Verified:**
  1. Created private collection `"QA Audit Collection"`, edited title to `"QA Audit Collection Edited"`.
  2. Added *Avengers: Endgame*, reloaded `/collections/uwcjqafeok` to verify `1 title` persisted, removed the movie (`0 titles`), and deleted the test collection.

## Journey D — AI Assistant Recommendations
- **Status:** **PASS** (Minor legacy `"CineMate history"` prompt text)
- **Steps Verified:**
  1. Asked for sci-fi recommendations on `/assistant`.
  2. Received Groq-powered response with 3 clickable links (*Blade Runner 2049*, *Edge of Tomorrow*, *Arrival*) and navigated to `/movies/335984`.

## Journey E — Messages, Communities, Reactions & Movie Sharing
- **Status:** **PARTIAL**
- **Steps Verified:**
  1. Created Private Community `"QA Test Club"`, opened `#general`, sent `"Hello QA Test message"`, added reaction, and attached *Inception (2010 · Movie)* via `+ Attach content` → `Movies & TV`.
  2. **UX Bug Found:** Clicking `Discover` or `+ Create` under Communities hides the left navigation rail and sidebar with no Back button.

## Journey F — Gist, Wrapped, Achievements, Battles & Notifications
- **Status:** **PASS**
- **Steps Verified:**
  1. `/gist`: Verified `1 / 3 signals logged` progress gate, 5 humour levels, and 3 language options.
  2. `/wrapped`: Verified 10-chapter 2026 Wrapped reel and `Next ->` chapter navigation.
  3. `/achievements`: Verified monthly challenges and `35 pts` leaderboard entry for `@qa_raid_9471`.
  4. `/battles`: Verified room creator and match history rendering.
  5. `/notifications`: Verified delivery of `First Watch (+15 pts)` and `First Review (+20 pts)` notifications.
