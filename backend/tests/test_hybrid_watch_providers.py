"""Tests for Watchmode-primary + TMDB-fallback Where-to-Watch integration."""

from __future__ import annotations

from datetime import datetime, timezone
import logging
from unittest.mock import MagicMock

import requests

from app.extensions import mongo
from app.models import MOVIE_CACHE_COLLECTION
from app.services import watch_provider_service, watchmode_service


def _mock_resp(status_code: int = 200, json_data: dict | None = None, headers: dict | None = None):
    resp = MagicMock()
    resp.status_code = status_code
    resp.headers = headers if headers is not None else {}
    resp.json.return_value = json_data if json_data is not None else {}
    resp.text = str(json_data or "")
    return resp


def test_direct_url_validator_rejects_placeholders_homepages_and_intermediaries():
    # Valid direct title URLs pass
    assert (
        watchmode_service.is_verified_direct_provider_url("https://www.netflix.com/title/80057281")
        == "https://www.netflix.com/title/80057281"
    )
    assert (
        watchmode_service.is_verified_direct_provider_url("https://www.hotstar.com/in/movies/rrr/1260105302")
        == "https://www.hotstar.com/in/movies/rrr/1260105302"
    )
    assert (
        watchmode_service.is_verified_direct_provider_url("https://www.primevideo.com/detail/0ABC123")
        == "https://www.primevideo.com/detail/0ABC123"
    )

    # Free-tier placeholder strings, generic homepages, TMDB/JustWatch/Watchmode, XSS rejected
    for invalid in (
        None,
        "",
        "Deeplinks available for paid plans only.",
        "TV links available for paid plans only.",
        "https://www.netflix.com",
        "https://www.netflix.com/",
        "https://www.primevideo.com/in",
        "https://www.hotstar.com/browse",
        "https://www.netflix.com/search?q=inception",
        "https://www.youtube.com/results?search_query=rrr",
        "https://www.themoviedb.org/movie/550/watch?locale=IN",
        "https://click.justwatch.com/a?r=https://netflix.com",
        "https://www.watchmode.com/title/123",
        "javascript:alert(1)",
    ):
        assert watchmode_service.is_verified_direct_provider_url(invalid) is None


def test_watchmode_primary_priority_cache_isolation_and_secret_redaction(
    db_app, db_client, monkeypatch, caplog
):
    watchmode_service.reset_watchmode_runtime_state()
    secret_wm_key = "watchmode-super-secret-key-123"
    db_app.config["TMDB_ACCESS_TOKEN"] = "tmdb-secret-token"
    db_app.config["WATCHMODE_API_KEY"] = secret_wm_key
    db_app.config["WATCH_PROVIDERS_DEFAULT_COUNTRY"] = "IN"
    caplog.set_level(logging.DEBUG)

    tmdb_provider_calls = []
    wm_calls = []

    def fake_tmdb_get(url, headers=None, params=None, timeout=None, verify=None):
        if url.endswith("/watch/providers"):
            tmdb_provider_calls.append(url)
            return _mock_resp(
                200,
                {
                    "id": 550,
                    "results": {
                        "IN": {
                            "link": "https://www.themoviedb.org/movie/550/watch?locale=IN",
                            "flatrate": [
                                {"provider_id": 999, "provider_name": "TMDB Only Provider", "logo_path": "/tmdb.jpg"},
                            ],
                        }
                    },
                },
            )
        if url.endswith("/movie/550"):
            return _mock_resp(
                200,
                {
                    "id": 550,
                    "title": "Fight Club",
                    "original_title": "Fight Club",
                    "release_date": "1999-10-15",
                },
            )
        if url.endswith("/tv/550"):
            return _mock_resp(
                200,
                {
                    "id": 550,
                    "name": "Same ID TV Series",
                    "original_name": "Same ID TV Series",
                    "first_air_date": "2020-05-01",
                },
            )
        return _mock_resp(200, {})

    def fake_wm_get(url, headers=None, params=None, timeout=None, verify=None):
        wm_calls.append({"url": url, "headers": headers, "params": params})
        assert headers["X-API-Key"] == secret_wm_key
        assert secret_wm_key not in url
        assert "apiKey" not in (params or {})
        region = (params or {}).get("regions")
        wm_headers = {
            "x-account-quota": "2500",
            "x-account-quota-used": str(len(wm_calls)),
            "x-ratelimit-limit": "1000",
            "x-ratelimit-remaining": str(1000 - len(wm_calls)),
        }
        if url.endswith("/sources/"):
            return _mock_resp(
                200,
                [
                    {
                        "id": 447,
                        "name": "JioHotstar",
                        "logo_100px": "https://cdn.watchmode.com/provider_logos/447_generic_v4.png",
                    },
                    {
                        "id": 203,
                        "name": "Netflix",
                        "logo_100px": "https://cdn.watchmode.com/provider_logos/netflix_100px.png",
                    },
                    {
                        "id": 24,
                        "name": "Amazon",
                        "logo_100px": "https://cdn.watchmode.com/provider_logos/amazon_100px.png",
                    },
                    {
                        "id": 349,
                        "name": "AppleTV",
                        "logo_100px": "https://cdn.watchmode.com/provider_logos/apple_100px.png",
                    },
                ],
                headers=wm_headers,
            )
        if "/movie-550/" in url and region == "IN":
            return _mock_resp(
                200,
                {
                    "id": 1111,
                    "tmdb_id": 550,
                    "tmdb_type": "movie",
                    "type": "movie",
                    "title": "Fight Club",
                    "year": 1999,
                    "sources": [
                        {
                            "source_id": 444,
                            "name": "JioHotstar",
                            "type": "sub",
                            "region": "IN",
                            "web_url": "https://www.hotstar.com/in/movies/fight-club/1770000926",
                            "ios_url": "hotstar://content/1770000926",
                            "android_url": "Deeplinks available for paid plans only.",
                        },
                        {
                            "source_id": 203,
                            "name": "Netflix",
                            "type": "sub",
                            "region": "IN",
                            "web_url": "Deeplinks available for paid plans only.",
                        },
                        {
                            "source_id": 24,
                            "name": "Amazon Prime Video",
                            "type": "sub",
                            "region": "IN",
                            "web_url": "https://www.primevideo.com/detail/0FIGHTCLUBIN",
                        },
                        {
                            "source_id": 300,
                            "name": "YouTube",
                            "type": "free",
                            "region": "IN",
                            "web_url": "https://www.youtube.com/watch?v=fcfree",
                        },
                        {
                            "source_id": 310,
                            "name": "MX Player",
                            "type": "ads",
                            "region": "IN",
                            "web_url": "https://www.mxplayer.in/movie/watch-fight-club-123",
                        },
                        {
                            "source_id": 371,
                            "name": "AppleTV",
                            "type": "rent",
                            "region": "IN",
                            "web_url": "https://tv.apple.com/in/movie/fight-club/umc.cmc.123",
                        },
                        {
                            "source_id": 99,
                            "name": "Google Play Movies",
                            "type": "buy",
                            "region": "IN",
                            "web_url": "https://play.google.com/store/movies/details/Fight_Club?id=fc1",
                        },
                    ],
                },
                headers=wm_headers,
            )
        if "/movie-550/" in url and region == "US":
            return _mock_resp(
                200,
                {
                    "id": 1111,
                    "tmdb_id": 550,
                    "tmdb_type": "movie",
                    "type": "movie",
                    "title": "Fight Club",
                    "year": 1999,
                    "sources": [
                        {
                            "source_id": 203,
                            "name": "Netflix",
                            "type": "sub",
                            "region": "US",
                            "web_url": "https://www.netflix.com/title/26004747",
                        }
                    ],
                },
                headers=wm_headers,
            )
        if "/tv-550/" in url and region == "IN":
            return _mock_resp(
                200,
                {
                    "id": 2222,
                    "tmdb_id": 550,
                    "tmdb_type": "tv",
                    "type": "tv_series",
                    "title": "Same ID TV Series",
                    "year": 2020,
                    "sources": [
                        {
                            "source_id": 445,
                            "name": "JioCinema",
                            "type": "sub",
                            "region": "IN",
                            "web_url": "https://www.jiocinema.com/tv-shows/same-id/3742599",
                        }
                    ],
                },
                headers=wm_headers,
            )
        return _mock_resp(404, {}, headers=wm_headers)

    def fake_requests_get(url, headers=None, params=None, timeout=None, verify=None):
        if "watchmode" in url:
            return fake_wm_get(url, headers=headers, params=params, timeout=timeout, verify=verify)
        return fake_tmdb_get(url, headers=headers, params=params, timeout=timeout, verify=verify)

    monkeypatch.setattr("requests.get", fake_requests_get)

    # 1. Watchmode succeeds and takes priority over TMDB (0 calls to TMDB /watch/providers!)
    res_in = db_client.get("/api/movies/550/watch-providers")
    assert res_in.status_code == 200
    data_in = res_in.get_json()["data"]
    assert data_in["country"] == "IN"
    assert data_in["tmdb_link"] is None
    assert data_in["selected_source"] == "watchmode"
    assert data_in["sources_used"] == ["watchmode"]
    assert data_in["fallback"]["triggered"] is False
    assert data_in["attribution"]["watchmode"]["used"] is True
    assert data_in["attribution"]["tmdb"]["used"] is False
    assert len(tmdb_provider_calls) == 0

    sub_by_name = {p["provider_name"]: p for p in data_in["providers"]["subscription"]}
    assert "TMDB Only Provider" not in sub_by_name
    assert sub_by_name["JioHotstar"]["destination_url"] == (
        "https://www.hotstar.com/in/movies/fight-club/1770000926"
    )
    assert sub_by_name["JioHotstar"]["ios_url"] == "hotstar://content/1770000926"
    assert sub_by_name["JioHotstar"]["android_url"] is None
    assert sub_by_name["JioHotstar"]["source"] == "watchmode"

    # Unverified/placeholder Watchmode offer stays non-clickable (source="watchmode")
    assert sub_by_name["Netflix"]["destination_url"] is None
    assert sub_by_name["Netflix"]["direct_link_available"] is False
    assert sub_by_name["Netflix"]["source"] == "watchmode"
    assert (
        sub_by_name["Netflix"]["logo_url"]
        == "https://cdn.watchmode.com/provider_logos/netflix_100px.png"
    )
    assert sub_by_name["Netflix"]["logo_source"] == "watchmode"

    # All 5 Watchmode categories normalized properly
    assert sub_by_name["Amazon Prime Video"]["destination_url"] == (
        "https://www.primevideo.com/detail/0FIGHTCLUBIN"
    )
    assert data_in["providers"]["free"][0]["destination_url"] == "https://www.youtube.com/watch?v=fcfree"
    assert (
        data_in["providers"]["free_with_ads"][0]["destination_url"]
        == "https://www.mxplayer.in/movie/watch-fight-club-123"
    )
    assert (
        data_in["providers"]["rent"][0]["destination_url"]
        == "https://tv.apple.com/in/movie/fight-club/umc.cmc.123"
    )
    assert (
        data_in["providers"]["buy"][0]["destination_url"]
        == "https://play.google.com/store/movies/details/Fight_Club?id=fc1"
    )

    # 2. Cached repeat IN request consumes 0 Watchmode credits & 0 TMDB calls
    wm_calls_after_first = len(wm_calls)
    res_repeat = db_client.get("/api/movies/550/watch-providers?country=IN")
    assert res_repeat.status_code == 200
    assert res_repeat.get_json()["data"]["cache_hit"] is True
    assert len(wm_calls) == wm_calls_after_first
    assert len(tmdb_provider_calls) == 0

    # 3. Country cache isolation: US query fetches US offers separately
    res_us = db_client.get("/api/movies/550/watch-providers?country=US")
    data_us = res_us.get_json()["data"]
    assert data_us["country"] == "US"
    assert data_us["providers"]["subscription"][0]["destination_url"] == "https://www.netflix.com/title/26004747"

    # 4. Media-type cache isolation: same TMDB ID (550) as TV hits TV endpoint cleanly
    res_tv = db_client.get("/api/tv/550/watch-providers?country=IN")
    data_tv = res_tv.get_json()["data"]
    assert data_tv["media_type"] == "tv"
    assert (
        data_tv["providers"]["subscription"][0]["destination_url"]
        == "https://www.jiocinema.com/tv-shows/same-id/3742599"
    )

    # 5. Safe debug status endpoint exposes quota without leaking secrets
    status_res = db_client.get("/api/movies/watch-providers/status")
    assert status_res.status_code == 200
    status_data = status_res.get_json()["data"]
    assert status_data["provider_priority"] == ["watchmode", "tmdb"]
    assert status_data["expected_source"] == "watchmode"
    assert status_data["watchmode"]["account_quota"] == 2500
    assert status_data["watchmode"]["account_quota_used"] == len(wm_calls)
    assert status_data["watchmode"]["account_quota_remaining"] == 2500 - len(wm_calls)
    assert [c for c in wm_calls if c["url"].endswith("/sources/")] != []
    assert len([c for c in wm_calls if c["url"].endswith("/sources/")]) == 1  # cached across IN, US, TV!
    assert secret_wm_key not in status_res.get_data(as_text=True)

    # 6. API key never leaked in responses, MongoDB cache documents, or logs
    assert secret_wm_key not in res_in.get_data(as_text=True)
    assert secret_wm_key not in caplog.text
    with db_app.app_context():
        for doc in mongo.get_db()[MOVIE_CACHE_COLLECTION].find():
            assert secret_wm_key not in str(doc)


def test_watchmode_quota_exhausted_triggers_tmdb_fallback_and_resumes_on_reset(
    db_app, db_client, monkeypatch
):
    watchmode_service.reset_watchmode_runtime_state()
    db_app.config["TMDB_ACCESS_TOKEN"] = "tmdb-secret-token"
    db_app.config["WATCHMODE_API_KEY"] = "wm-quota-test-key"
    db_app.config["WATCH_PROVIDERS_DEFAULT_COUNTRY"] = "IN"
    db_app.config["WATCHMODE_FETCH_SOURCE_LOGOS"] = False

    clock_state = {"now": datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc)}
    monkeypatch.setattr("app.services.watchmode_service.utc_now", lambda: clock_state["now"])

    wm_calls = []
    tmdb_wp_calls = []

    def fake_requests_get(url, headers=None, params=None, timeout=None, verify=None):
        if "watchmode" in url:
            wm_calls.append(url)
            if "/movie-701/" in url:
                # Uses the last remaining credit (2500/2500)
                return _mock_resp(
                    200,
                    {
                        "id": 7010,
                        "tmdb_id": 701,
                        "tmdb_type": "movie",
                        "type": "movie",
                        "title": "Movie 701",
                        "year": 2024,
                        "sources": [
                            {
                                "source_id": 203,
                                "name": "Netflix",
                                "type": "sub",
                                "region": "IN",
                                "web_url": "https://www.netflix.com/title/701",
                            }
                        ],
                    },
                    headers={"X-Account-Quota": "2500", "X-Account-Quota-Used": "2500"},
                )
            if "/movie-703/" in url:
                return _mock_resp(
                    200,
                    {
                        "id": 7030,
                        "tmdb_id": 703,
                        "tmdb_type": "movie",
                        "type": "movie",
                        "title": "Movie 703",
                        "year": 2025,
                        "sources": [
                            {
                                "source_id": 203,
                                "name": "Netflix",
                                "type": "sub",
                                "region": "IN",
                                "web_url": "https://www.netflix.com/title/703",
                            }
                        ],
                    },
                    headers={"X-Account-Quota": "2500", "X-Account-Quota-Used": "1"},
                )
            raise AssertionError(f"Unexpected Watchmode call while quota exhausted: {url}")

        if url.endswith("/watch/providers"):
            tmdb_wp_calls.append(url)
            return _mock_resp(
                200,
                {
                    "id": 702,
                    "results": {
                        "IN": {
                            "link": "https://www.themoviedb.org/movie/702/watch?locale=IN",
                            "flatrate": [
                                {"provider_id": 122, "provider_name": "JioHotstar", "logo_path": "/jh.jpg"}
                            ],
                        }
                    },
                },
            )
        if "/movie/701" in url:
            return _mock_resp(200, {"id": 701, "title": "Movie 701", "release_date": "2024-01-01"})
        if "/movie/703" in url:
            return _mock_resp(200, {"id": 703, "title": "Movie 703", "release_date": "2025-01-01"})
        return _mock_resp(200, {})

    monkeypatch.setattr("requests.get", fake_requests_get)

    # 1. Request consumes last credit -> Watchmode primary succeeds cleanly & caches movie 701
    res_701 = db_client.get("/api/movies/701/watch-providers")
    d701 = res_701.get_json()["data"]
    assert d701["selected_source"] == "watchmode"
    assert d701["quota_status"]["quota_exhausted"] is True
    assert d701["quota_status"]["account_quota_remaining"] == 0
    assert len(wm_calls) == 1

    # 2. Next uncached movie (702) skips Watchmode automatically (0 HTTP calls) and uses TMDB fallback
    res_702 = db_client.get("/api/movies/702/watch-providers")
    d702 = res_702.get_json()["data"]
    assert len(wm_calls) == 1  # No wasted Watchmode request!
    assert len(tmdb_wp_calls) == 1
    assert d702["selected_source"] == "tmdb"
    assert d702["sources_used"] == ["tmdb"]
    assert d702["fallback"]["triggered"] is True
    assert d702["fallback"]["reason"] == "quota_exhausted"
    assert d702["tmdb_link"] is None
    assert d702["providers"]["subscription"][0]["provider_name"] == "JioHotstar"
    assert d702["providers"]["subscription"][0]["logo_path"] == "/jh.jpg"
    assert d702["providers"]["subscription"][0]["destination_url"] is None
    assert d702["providers"]["subscription"][0]["direct_link_available"] is False
    assert d702["providers"]["subscription"][0]["source"] == "tmdb"
    assert d702["attribution"]["tmdb"]["used"] is True
    assert d702["attribution"]["watchmode"]["used"] is False

    # 3. Cached movie 701 still serves Watchmode links without consuming credits even during quota exhaustion
    res_701_cached = db_client.get("/api/movies/701/watch-providers")
    d701_cached = res_701_cached.get_json()["data"]
    assert d701_cached["selected_source"] == "watchmode"
    assert d701_cached["cache_hit"] is True
    assert len(wm_calls) == 1

    # 4. Month rolls over (Jan 1 UTC) -> Watchmode quota automatically resets and Watchmode resumes!
    clock_state["now"] = datetime(2027, 1, 1, 0, 1, tzinfo=timezone.utc)
    res_703 = db_client.get("/api/movies/703/watch-providers")
    d703 = res_703.get_json()["data"]
    assert len(wm_calls) == 2
    assert d703["selected_source"] == "watchmode"
    assert d703["fallback"]["triggered"] is False
    assert d703["providers"]["subscription"][0]["destination_url"] == "https://www.netflix.com/title/703"
    assert d703["quota_status"]["quota_exhausted"] is False
    assert d703["quota_status"]["account_quota_remaining"] == 2499


def test_watchmode_429_timeout_mismatch_cooldown_and_resume(db_app, monkeypatch):
    watchmode_service.reset_watchmode_runtime_state()
    db_app.config["TMDB_ACCESS_TOKEN"] = "tmdb-secret-token"
    db_app.config["WATCHMODE_API_KEY"] = "wm-cooldown-key"
    db_app.config["WATCHMODE_ERROR_COOLDOWN_SECONDS"] = 30

    mono_clock = {"t": 1000.0}
    monkeypatch.setattr("app.services.watchmode_service.time.monotonic", lambda: mono_clock["t"])

    def fake_tmdb_get(url, **kwargs):
        if url.endswith("/movie/101"):
            return _mock_resp(200, {"id": 101, "title": "Leon: The Professional", "release_date": "1994-09-14"})
        if url.endswith("/movie/102"):
            return _mock_resp(200, {"id": 102, "title": "Inception", "release_date": "2010-07-16"})
        if url.endswith("/movie/103"):
            return _mock_resp(200, {"id": 103, "title": "Matrix", "release_date": "1999-03-31"})
        if "/watch/providers" in url:
            return _mock_resp(
                200,
                {
                    "id": 102,
                    "results": {
                        "IN": {
                            "link": "https://www.themoviedb.org/movie/102/watch?locale=IN",
                            "rent": [{"provider_id": 2, "provider_name": "Apple TV", "logo_path": "/ap.jpg"}],
                        }
                    },
                },
            )
        return _mock_resp(200, {})

    wm_mode = {"state": "mismatch"}
    wm_calls = []

    def fake_wm_get(url, **kwargs):
        wm_calls.append(url)
        if url.endswith("/sources/"):
            return _mock_resp(
                200,
                [{"id": 203, "name": "Netflix", "logo_100px": "https://cdn.watchmode.com/provider_logos/netflix_100px.png"}],
            )
        if "/movie-101/" in url:
            return _mock_resp(
                200,
                {
                    "id": 999,
                    "tmdb_id": 101,
                    "tmdb_type": "movie",
                    "type": "movie",
                    "title": "Completely Unrelated Documentary",
                    "year": 2024,
                    "sources": [
                        {
                            "source_id": 203,
                            "name": "Netflix",
                            "type": "sub",
                            "region": "IN",
                            "web_url": "https://www.netflix.com/title/wrong",
                        }
                    ],
                },
            )
        if wm_mode["state"] == "429":
            return _mock_resp(429, {"message": "Too many requests"}, headers={"Retry-After": "15"})
        if wm_mode["state"] == "timeout":
            raise requests.exceptions.Timeout("watchmode timed out")
        return _mock_resp(
            200,
            {
                "id": 888,
                "tmdb_id": 102,
                "tmdb_type": "movie",
                "type": "movie",
                "title": "Inception",
                "year": 2010,
                "sources": [
                    {
                        "source_id": 203,
                        "name": "Netflix",
                        "type": "sub",
                        "region": "IN",
                        "web_url": "https://www.netflix.com/title/70131314",
                    }
                ],
            },
        )

    def fake_requests_get(url, **kwargs):
        if "watchmode" in url:
            return fake_wm_get(url, **kwargs)
        return fake_tmdb_get(url, **kwargs)

    monkeypatch.setattr("requests.get", fake_requests_get)

    with db_app.app_context():
        # 1. Title/year mismatch rejects Watchmode URL and falls back to TMDB cleanly
        res_mismatch = watch_provider_service.get_movie_watch_providers(101, country="IN")
        assert res_mismatch["selected_source"] == "tmdb"
        assert res_mismatch["fallback"]["reason"] == "metadata_mismatch"
        assert res_mismatch["providers"]["rent"][0]["destination_url"] is None

        # 2. HTTP 429 triggers 15s cooldown (via Retry-After) and automatic TMDB fallback
        wm_mode["state"] = "429"
        calls_before_429 = len(wm_calls)
        res_429 = watch_provider_service.get_movie_watch_providers(102, country="IN")
        assert len(wm_calls) == calls_before_429 + 1
        assert res_429["selected_source"] == "tmdb"
        assert res_429["fallback"]["reason"] == "rate_limited"
        assert res_429["quota_status"]["cooldown_active"] is True

        # Different movie (103) during active cooldown skips Watchmode without making HTTP calls
        res_during_cd = watch_provider_service.get_movie_watch_providers(103, country="IN")
        assert len(wm_calls) == calls_before_429 + 1
        assert res_during_cd["selected_source"] == "tmdb"
        assert res_during_cd["fallback"]["reason"] == "cooldown_active"

        # 3. After Retry-After cooldown expires (+16s) -> Watchmode resumes; timeout triggers new 30s cooldown
        mono_clock["t"] += 16.0
        wm_mode["state"] = "timeout"
        res_timeout = watch_provider_service.get_movie_watch_providers(102, country="IN")
        assert len(wm_calls) == calls_before_429 + 2
        assert res_timeout["selected_source"] == "tmdb"
        assert res_timeout["fallback"]["reason"] == "timeout"
        assert res_timeout["quota_status"]["cooldown_active"] is True
        assert res_timeout["quota_status"]["cooldown_reason"] == "timeout"

        # Call during timeout cooldown still blocked (0 new Watchmode requests)
        res_blocked_2 = watch_provider_service.get_movie_watch_providers(102, country="IN")
        assert len(wm_calls) == calls_before_429 + 2
        assert res_blocked_2["fallback"]["reason"] == "cooldown_active"

        # 4. After 30s timeout cooldown expires -> Watchmode automatically resumes and succeeds!
        mono_clock["t"] += 31.0
        wm_mode["state"] = "ok"
        res_resumed = watch_provider_service.get_movie_watch_providers(102, country="IN")
        wm_title_calls = [u for u in wm_calls if "/title/" in u]
        assert len(wm_title_calls) == calls_before_429 + 3
        assert res_resumed["selected_source"] == "watchmode"
        assert res_resumed["fallback"]["triggered"] is False
        assert (
            res_resumed["providers"]["subscription"][0]["destination_url"]
            == "https://www.netflix.com/title/70131314"
        )
        assert (
            res_resumed["providers"]["subscription"][0]["logo_url"]
            == "https://cdn.watchmode.com/provider_logos/netflix_100px.png"
        )
        assert res_resumed["quota_status"]["cooldown_active"] is False


def test_watchmode_404_falls_back_for_missing_title_without_blocking_other_titles(
    db_app, monkeypatch
):
    watchmode_service.reset_watchmode_runtime_state()
    db_app.config["TMDB_ACCESS_TOKEN"] = "tmdb-secret-token"
    db_app.config["WATCHMODE_API_KEY"] = "wm-404-key"
    db_app.config["WATCHMODE_ERROR_COOLDOWN_SECONDS"] = 120

    def fake_requests_get(url, **kwargs):
        if "watchmode" in url:
            if "/movie-4040/" in url:
                return _mock_resp(404, {"statusMessage": "Title not found"})
            return _mock_resp(
                200,
                {
                    "id": 5050,
                    "tmdb_id": 5050,
                    "tmdb_type": "movie",
                    "type": "movie",
                    "title": "Existing Watchmode Movie",
                    "year": 2023,
                    "sources": [
                        {
                            "source_id": 203,
                            "name": "Netflix",
                            "type": "sub",
                            "region": "IN",
                            "web_url": "https://www.netflix.com/title/5050",
                        }
                    ],
                },
            )
        if url.endswith("/movie/4040/watch/providers"):
            return _mock_resp(
                200,
                {
                    "id": 4040,
                    "results": {
                        "IN": {
                            "link": "https://www.themoviedb.org/movie/4040/watch?locale=IN",
                            "flatrate": [{"provider_id": 8, "provider_name": "Netflix", "logo_path": "/nf.jpg"}],
                        }
                    },
                },
            )
        if url.endswith("/movie/4040"):
            return _mock_resp(200, {"id": 4040, "title": "TMDB Only", "release_date": "2023-01-01"})
        if url.endswith("/movie/5050"):
            return _mock_resp(200, {"id": 5050, "title": "Existing Watchmode Movie", "release_date": "2023-01-01"})
        return _mock_resp(200, {})

    monkeypatch.setattr("requests.get", fake_requests_get)

    with db_app.app_context():
        r_missing = watch_provider_service.get_movie_watch_providers(4040, country="IN")
        assert r_missing["selected_source"] == "tmdb"
        assert r_missing["fallback"]["reason"] == "not_found"
        assert r_missing["providers"]["subscription"][0]["destination_url"] is None
        assert r_missing["quota_status"]["cooldown_active"] is False

        # Subsequent valid title immediately uses Watchmode primary (not blocked by 404 on 4040)
        r_found = watch_provider_service.get_movie_watch_providers(5050, country="IN")
        assert r_found["selected_source"] == "watchmode"
        assert r_found["providers"]["subscription"][0]["destination_url"] == "https://www.netflix.com/title/5050"


def test_provider_logos_tmdb_fallback_validation_and_category_deduplication(db_app, monkeypatch):
    watchmode_service.reset_watchmode_runtime_state()
    db_app.config["TMDB_ACCESS_TOKEN"] = "tmdb-secret-token"
    db_app.config["WATCHMODE_API_KEY"] = "wm-logo-key"
    db_app.config["TMDB_IMAGE_BASE_URL"] = "https://image.tmdb.org/t/p"
    db_app.config["WATCH_PROVIDERS_DEFAULT_COUNTRY"] = "IN"

    def fake_requests_get(url, **kwargs):
        if "watchmode" in url:
            if url.endswith("/sources/"):
                # Watchmode returns logo for Netflix, invalid placeholder for Zee5, omits Prime Video & YouTube
                return _mock_resp(
                    200,
                    [
                        {
                            "id": 203,
                            "name": "Netflix",
                            "logo_100px": "https://cdn.watchmode.com/provider_logos/netflix_100px.png",
                        },
                        {
                            "id": 450,
                            "name": "Zee5",
                            "logo_100px": "javascript:alert(1)",
                        },
                    ],
                )
            if "/movie-808/" in url:
                return _mock_resp(
                    200,
                    {
                        "id": 8080,
                        "tmdb_id": 808,
                        "tmdb_type": "movie",
                        "type": "movie",
                        "title": "Logo Test Film",
                        "year": 2024,
                        "sources": [
                            # 1. Watchmode logo works + verified link
                            {
                                "source_id": 203,
                                "name": "Netflix",
                                "type": "sub",
                                "region": "IN",
                                "web_url": "https://www.netflix.com/title/808",
                            },
                            # 2. Duplicate provider variant within SAME category -> deduplicated cleanly
                            {
                                "source_id": 26,
                                "name": "Prime Video",
                                "type": "sub",
                                "region": "IN",
                                "web_url": "Deeplinks available for paid plans only.",
                            },
                            {
                                "source_id": 26,
                                "name": "Amazon Prime Video",
                                "type": "sub",
                                "region": "IN",
                                "web_url": "https://www.primevideo.com/detail/0PRIME808",
                            },
                            # 3. Invalid Watchmode logo -> falls back to TMDB provider catalog logo
                            {
                                "source_id": 450,
                                "name": "Zee5",
                                "type": "sub",
                                "region": "IN",
                                "web_url": "https://www.zee5.com/movies/details/logo-test/0-0-1z808",
                            },
                            # 4. Same provider in TWO categories (rent AND buy) -> kept in both categories
                            {
                                "source_id": 349,
                                "name": "AppleTV",
                                "type": "rent",
                                "region": "IN",
                                "web_url": "https://tv.apple.com/in/movie/logo-test/umc.cmc.808",
                            },
                            {
                                "source_id": 349,
                                "name": "Apple TV Store",
                                "type": "buy",
                                "region": "IN",
                                "web_url": "https://tv.apple.com/in/movie/logo-test/umc.cmc.808",
                            },
                            # 5. Free category without Watchmode logo -> TMDB YouTube logo fallback
                            {
                                "source_id": 9901,
                                "name": "YouTube",
                                "type": "free",
                                "region": "IN",
                                "web_url": "https://www.youtube.com/watch?v=yt808",
                            },
                            # 6. Unknown indie platform with broken logo URL and no TMDB logo -> clean None
                            {
                                "source_id": 9902,
                                "name": "IndieVault",
                                "type": "ads",
                                "region": "IN",
                                "logo_100px": "Deeplinks available for paid plans only.",
                                "web_url": None,
                            },
                        ],
                    },
                )
            return _mock_resp(404, {})

        if "/watch/providers/movie" in url:
            return _mock_resp(
                200,
                {
                    "results": [
                        {"provider_id": 8, "provider_name": "Netflix", "logo_path": "/tmdb_nf.png"},
                        {"provider_id": 119, "provider_name": "Amazon Prime Video", "logo_path": "/prime.png"},
                        {"provider_id": 232, "provider_name": "Zee5", "logo_path": "/zee5.png"},
                        {"provider_id": 2, "provider_name": "Apple TV Store", "logo_path": "/apple.png"},
                        {"provider_id": 192, "provider_name": "YouTube", "logo_path": "/yt.png"},
                    ]
                },
            )
        if url.endswith("/movie/808"):
            return _mock_resp(200, {"id": 808, "title": "Logo Test Film", "release_date": "2024-02-01"})
        return _mock_resp(200, {})

    monkeypatch.setattr("requests.get", fake_requests_get)

    with db_app.app_context():
        result = watch_provider_service.get_movie_watch_providers(808, country="IN")
        assert result["selected_source"] == "watchmode"
        assert result["attribution"]["watchmode"]["used"] is True
        assert result["attribution"]["tmdb"]["used"] is True  # Honest attribution for TMDB logo fallback

        subs = result["providers"]["subscription"]
        # Prime Video + Amazon Prime Video deduplicated into 1 subscription entry with verified URL & TMDB logo!
        assert [p["canonical_id"] for p in subs] == ["netflix", "primevideo", "zee5"]
        sub_map = {p["canonical_id"]: p for p in subs}

        assert sub_map["netflix"]["logo_source"] == "watchmode"
        assert sub_map["netflix"]["logo_url"] == "https://cdn.watchmode.com/provider_logos/netflix_100px.png"

        assert sub_map["primevideo"]["logo_source"] == "tmdb"
        assert sub_map["primevideo"]["logo_url"] == "https://image.tmdb.org/t/p/w92/prime.png"
        assert sub_map["primevideo"]["destination_url"] == "https://www.primevideo.com/detail/0PRIME808"

        assert sub_map["zee5"]["logo_source"] == "tmdb"
        assert sub_map["zee5"]["logo_url"] == "https://image.tmdb.org/t/p/w92/zee5.png"

        # Apple TV kept in BOTH rent and buy categories with valid TMDB fallback logo
        assert result["providers"]["rent"][0]["canonical_id"] == "appletv"
        assert result["providers"]["rent"][0]["logo_url"] == "https://image.tmdb.org/t/p/w92/apple.png"
        assert result["providers"]["buy"][0]["canonical_id"] == "appletv"
        assert result["providers"]["buy"][0]["logo_url"] == "https://image.tmdb.org/t/p/w92/apple.png"

        # YouTube free category matched TMDB YouTube logo
        assert result["providers"]["free"][0]["canonical_id"] == "youtube"
        assert result["providers"]["free"][0]["logo_url"] == "https://image.tmdb.org/t/p/w92/yt.png"

        # Invalid placeholder logo rejected cleanly (never fabricated)
        ads_item = result["providers"]["free_with_ads"][0]
        assert ads_item["provider_name"] == "IndieVault"
        assert ads_item["logo_url"] is None
        assert ads_item["logo_source"] == "none"
        assert ads_item["destination_url"] is None

    # Validate image URL helper rejects fake / dangerous inputs
    assert watchmode_service.is_verified_image_url("https://cdn.watchmode.com/logo.png")
    assert watchmode_service.is_verified_image_url("/valid_logo.png") == "/valid_logo.png"
    for bad in (None, "", "javascript:alert(1)", "Deeplinks available for paid plans only.", "https://site.com/"):
        assert watchmode_service.is_verified_image_url(bad) is None
