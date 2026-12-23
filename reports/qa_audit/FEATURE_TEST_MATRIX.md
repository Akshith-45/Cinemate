# RAID — Feature Test Matrix

| # | Feature / Route | Evidence Type | Status | Notes |
|---|---|---|---|---|
| 1 | RAID Branding & Metadata (`/`) | Live + Local Browser | PARTIAL | UI leaks fixed locally (`AssistantPage`, `NavigationRail`); Render `FRONTEND_URL` env var update pending |
| 2 | Theatrical Spotlight (`/` + `/api/catalog/theatrical-spotlight`) | Live Browser + API | PASS | Loads with CORS headers (`200`, `326.5ms`), Next Spotlight cycles titles |
| 3 | Trending, Popular, Now Playing, Upcoming (`/`) | Live Browser + API | PASS | All 4 sections populate with posters and link to details |
| 4 | All / Movies / TV Shows Mode Toggle (`/`) | Local Browser + Suite | PASS | Fixed: `TV Shows` mode hides movie-only lower shelves (`Popular Movies`, `Now Playing`, `Upcoming Movies`) |
| 5 | Movie & TV Search (`/`, `/api/movies/search*`) | Live Browser + API | PASS | `"Inception"` and `"Stranger Things"` return accurate results |
| 6 | Genre Discovery (`/genres`, `/genres/:genreId`) | Local Browser + Suite | PASS | Fixed: `genresLoading` prevents initial `"No titles found"` flash before load |
| 7 | People Search & Details (`/people`, `/people/:personId`) | Live Browser + API | PASS | `"Christopher Nolan"` search and cards work |
| 8 | Movie Details (`/movies/299534`) | Live Browser + API | PASS | Metadata, 12 cast, Watchmode providers, trailer, Similar Movies |
| 9 | TV Details (`/tv/1399`) | Live Browser + API | PASS | Metadata, 12 cast, Watchmode providers, trailer, Similar TV Shows |
| 10 | Personalised Recommendations & Explanations (`/`) | Automated + Source | PASS | Verified in backend/frontend suites; live homepage shelves render |
| 11 | Unreleased Title Restriction (`/movies/1003598`) | Live Browser | PASS | `Mark Watched` & `+ Rewatch` disabled; review locked until `2027-12-15` |
| 12 | Watchlist, Watched & Rewatch Tracking | Live Browser | PASS | Persists across full page reload on `/movies/299534` |
| 13 | Ratings, Reviews & Verdicts | Live Browser | PASS | Create review, reload persistence, and delete verified |
| 14 | Registration (`/login` Create Account) | Live Browser | PASS | Created synthetic `@qa_raid_9471` and signed in |
| 15 | Password Login & Invalid Credentials (`/login`) | Live API + Browser | PASS | Invalid credentials return `401 INVALID_CREDENTIALS` |
| 16 | Logout & Session Destruction | Live Browser | PASS | Redirects to `/login`, protected routes redirect afterward |
| 17 | Google OAuth (`/login`) | Automated + Browser UI | NOT TESTED | Button renders; live Google account OAuth flow not executed |
| 18 | User Onboarding (`/onboarding`) | Automated + Route | NOT TESTED | Registration redirected directly to `/profile` |
| 19 | User Profiles (`/profile`, `/users/:userId`) | Live Browser | PASS | Own profile & other user profiles render with stats |
| 20 | Find Friends & User Search (`/friends`) | Local Browser + Suite | PASS | Fixed: typing in search immediately hides `Suggested Taste Matches` |
| 21 | Public Follow & Unfollow | Live Browser | PASS | `Follow -> Following -> Unfollow -> Follow` verified on `@Nalla_kamalam` |
| 22 | Private Follow Requests (Send/Accept/Decline/Cancel) | Automated Suite | NOT TESTED | Verified in backend (`220/220`) & frontend (`88/88`), not 2-user live |
| 23 | Followers & Following Lists | Automated + Profile | PASS | Count updates and modal endpoints verified |
| 24 | Collections CRUD & Item Management (`/collections`) | Live Browser | PASS | Create, edit, add item, reload persistence, remove item, delete verified |
| 25 | Social Activity Feed (`/feed`) | Automated + Route | NOT TESTED | Route protected; feed logic covered by automated tests |
| 26 | Direct Messages & Groups (`/messages`) | Live Browser | PASS | DM/Groups tabs, conversation view, and movie sharing work |
| 27 | Communities & Channels (`/messages`) | Local Browser + Suite | PASS | Fixed: `← Back` button added to Communities `Discover` and `+ Create` headers |
| 28 | Notifications & Alerts (`/notifications`) | Live Browser | PASS | Achievement notifications (`First Watch`, `First Review`) delivered |
| 29 | AI Assistant (`/assistant`) | Local Browser + Suite | PASS | Fixed: example prompt updated to `"What should I watch next based on my RAID history?"` |
| 30 | My Gist (`/gist`) | Live Browser | PASS | Humour levels (1–5), languages, `1 / 3` progress gate verified |
| 31 | Wrapped (`/wrapped`) | Live Browser | PASS | 10-chapter 2026 Wrapped reel & chapter navigation verified |
| 32 | Achievements & Leaderboards (`/achievements`) | Live Browser | PASS | Monthly challenges & `35 pts` leaderboard verified |
| 33 | Movie Battles (`/battles`, `/battles/:roomId`) | Live Browser | PASS | Lobby room creator & match history render; 2-player live match not run |
| 34 | System Status (`/status`) & 404 Page | Local Browser + Suite | PARTIAL | 404 copy fixed (`"Back to Discover"`); `/status` `Frontend Origin` awaits Render `FRONTEND_URL` update |
| 35 | Admin Dashboard (`/admin`, `/admin/integrations`) | Live API + Redirect | BLOCKED | Unauthenticated `/admin` -> `/admin/login` & `401` verified; admin login requires admin credentials |

**Totals (35 features):** `27 PASS`, `2 PARTIAL` (awaiting Render `FRONTEND_URL` env update), `1 BLOCKED`, `5 NOT TESTED` (live; covered by automated suites).
