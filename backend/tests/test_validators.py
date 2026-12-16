"""Unit tests for the central validation and sanitisation system."""

from __future__ import annotations

from datetime import datetime, timezone
import io

import pytest
from bson import ObjectId
from werkzeug.datastructures import FileStorage

from app.utils.errors import ValidationError
from app.utils.validators import (
    check_no_nosql_operators,
    validate_bio,
    validate_country_code,
    validate_display_name,
    validate_email,
    validate_genre_ids,
    validate_image_upload,
    validate_iso_date,
    validate_language_code,
    validate_movie_search_query,
    validate_movie_sort_by,
    validate_number_range,
    validate_object_id,
    validate_pagination_page,
    validate_release_year,
    validate_tmdb_id,
    validate_username,
)
from tests.conftest import make_test_image_bytes


def test_username_validation_rules():
    assert validate_username("Cine_Fan_2026") == "Cine_Fan_2026"

    for bad in ("ab", "a" * 21, "bad name", "bad-name", "bad@name", "admin", "System", "root"):
        with pytest.raises(ValidationError):
            validate_username(bad)


def test_display_name_and_bio_sanitisation():
    assert validate_display_name("  Alice   <script>alert(1)</script>  Smith  ") == "Alice alert(1) Smith"

    with pytest.raises(ValidationError):
        validate_display_name("   ")

    with pytest.raises(ValidationError):
        validate_display_name("x" * 51)

    cleaned_bio = validate_bio("  <b>Film</b> lover\njavascript:alert(1)  ")
    assert "<b>" not in cleaned_bio
    assert "javascript:" not in cleaned_bio.lower()

    with pytest.raises(ValidationError):
        validate_bio("a" * 251)


def test_nosql_injection_protection():
    with pytest.raises(ValidationError):
        check_no_nosql_operators({"username": {"$ne": ""}})

    with pytest.raises(ValidationError):
        check_no_nosql_operators({"nested": {"user.role": "admin"}})


def test_scalar_identifier_date_and_range_validators():
    assert validate_email("  User@Example.COM ") == "user@example.com"
    with pytest.raises(ValidationError):
        validate_email("not-an-email")

    assert validate_language_code("EN-us") == "en-US"
    assert validate_country_code("in") == "IN"
    assert validate_iso_date("2026-12-14").isoformat() == "2026-12-14"
    with pytest.raises(ValidationError):
        validate_iso_date("2026-99-99")

    assert validate_number_range(8.5, "rating", min_val=0.5, max_val=10.0) == 8.5
    with pytest.raises(ValidationError):
        validate_number_range(True, "rating", min_val=0, max_val=10)

    oid = ObjectId()
    assert validate_object_id(str(oid)) == oid
    with pytest.raises(ValidationError):
        validate_object_id("not-an-object-id")

    assert validate_tmdb_id("550") == 550
    with pytest.raises(ValidationError):
        validate_tmdb_id(0)


def test_image_upload_validation_accepts_real_images_and_rejects_fakes():
    png_bytes = make_test_image_bytes("PNG")
    valid_file = FileStorage(stream=io.BytesIO(png_bytes), filename="avatar.png")
    raw, fmt, mime = validate_image_upload(valid_file, max_bytes=1024 * 1024)
    assert raw == png_bytes
    assert fmt == "PNG"
    assert mime == "image/png"

    # Executable MZ header disguised as .png
    fake_exe = FileStorage(stream=io.BytesIO(b"MZ\x90\x00fake-exe-payload"), filename="evil.png")
    with pytest.raises(ValidationError):
        validate_image_upload(fake_exe)

    # SVG XSS payload disguised as .png
    svg_xss = FileStorage(
        stream=io.BytesIO(b"<svg onload=alert(1)></svg>"),
        filename="xss.png",
    )
    with pytest.raises(ValidationError):
        validate_image_upload(svg_xss)

    # Extension mismatch (JPEG bytes named .png)
    jpg_bytes = make_test_image_bytes("JPEG")
    mismatch = FileStorage(stream=io.BytesIO(jpg_bytes), filename="wrong.png")
    with pytest.raises(ValidationError):
        validate_image_upload(mismatch)

    # Oversized upload
    oversized = FileStorage(stream=io.BytesIO(png_bytes), filename="avatar.png")
    with pytest.raises(ValidationError):
        validate_image_upload(oversized, max_bytes=10)


def test_movie_search_query_validator():
    assert validate_movie_search_query("  Inception   <b>2010</b>  ") == "Inception 2010"
    assert validate_movie_search_query("a") == "a"
    assert validate_movie_search_query("x" * 100) == "x" * 100

    for bad in (None, 123, "", "   ", "<script></script>", "x" * 101):
        with pytest.raises(ValidationError) as exc_info:
            validate_movie_search_query(bad)
        assert "query" in exc_info.value.errors


def test_pagination_page_validator():
    assert validate_pagination_page(None) == 1
    assert validate_pagination_page("   ") == 1
    assert validate_pagination_page("1") == 1
    assert validate_pagination_page(500) == 500

    with pytest.raises(ValidationError):
        validate_pagination_page(None, default=None)

    for bad in (0, -1, 501, "0", "501", "abc", 1.5, True):
        with pytest.raises(ValidationError) as exc_info:
            validate_pagination_page(bad)
        assert "page" in exc_info.value.errors


def test_release_year_validator():
    max_year = datetime.now(timezone.utc).year + 5
    assert validate_release_year(None) is None
    assert validate_release_year(" ") is None
    assert validate_release_year(1888) == 1888
    assert validate_release_year(str(max_year)) == max_year

    with pytest.raises(ValidationError):
        validate_release_year(None, required=True)

    for bad in (1887, max_year + 1, "1800", "abcd", True, 2020.5):
        with pytest.raises(ValidationError) as exc_info:
            validate_release_year(bad)
        assert "year" in exc_info.value.errors


def test_genre_ids_validator():
    assert validate_genre_ids(None) == []
    assert validate_genre_ids("  ") == []
    assert validate_genre_ids([]) == []
    assert validate_genre_ids("28, 12, 28, 878") == [28, 12, 878]
    assert validate_genre_ids([28, "12", 878]) == [28, 12, 878]

    with pytest.raises(ValidationError):
        validate_genre_ids("", required=True)

    for bad in ("28,,12", "0", "-5", "28,abc", [True], list(range(1, 12)), 28):
        with pytest.raises(ValidationError) as exc_info:
            validate_genre_ids(bad)
        assert "genre_ids" in exc_info.value.errors


def test_movie_sort_by_validator():
    assert validate_movie_sort_by(None) == "popularity.desc"
    assert validate_movie_sort_by(" ") == "popularity.desc"
    assert validate_movie_sort_by("Vote_Average.DESC") == "vote_average.desc"
    assert validate_movie_sort_by("primary_release_date.asc") == "primary_release_date.asc"

    with pytest.raises(ValidationError):
        validate_movie_sort_by(None, default=None)

    for bad in ("rating.desc", "$ne", 123, "popularity.sideways"):
        with pytest.raises(ValidationError) as exc_info:
            validate_movie_sort_by(bad)
        assert "sort_by" in exc_info.value.errors
