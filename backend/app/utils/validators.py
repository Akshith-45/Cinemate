"""Central reusable validation and sanitisation utilities for CineMate."""

from __future__ import annotations

import io
import math
import re
from datetime import date, datetime, timezone
from typing import Any, Iterable

from bson import ObjectId
from bson.errors import InvalidId
from flask import Request
from PIL import Image, UnidentifiedImageError
from werkzeug.datastructures import FileStorage

from app.utils.errors import ValidationError

EMAIL_REGEX = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$")
USERNAME_REGEX = re.compile(r"^[A-Za-z0-9_]{3,20}$")
LANGUAGE_REGEX = re.compile(r"^[a-z]{2}(?:-[A-Z]{2})?$")
COUNTRY_REGEX = re.compile(r"^[A-Z]{2}$")
HTML_TAG_REGEX = re.compile(r"<[^>]*>")
SCRIPT_PROTOCOL_REGEX = re.compile(r"(?i)\b(?:javascript|vbscript|data)\s*:")

RESERVED_USERNAMES: frozenset[str] = frozenset(
    {
        "admin",
        "administrator",
        "root",
        "system",
        "support",
        "help",
        "api",
        "auth",
        "login",
        "logout",
        "register",
        "signup",
        "signin",
        "settings",
        "profile",
        "user",
        "users",
        "cinemate",
    "raid",
        "moderator",
        "mod",
        "staff",
        "official",
        "null",
        "undefined",
        "me",
        "health",
        "movies",
        "movie",
        "reviews",
        "review",
        "gist",
        "ai",
        "tmdb",
        "cloudinary",
        "oauth",
        "static",
        "assets",
        "public",
        "security",
        "privacy",
    }
)

ALLOWED_PRIVACY_VISIBILITIES: frozenset[str] = frozenset({"public", "followers", "private"})
PRIVACY_BOOL_FIELDS: tuple[str, ...] = (
    "show_watchlist",
    "show_reviews",
    "show_gist",
    "allow_recommendations",
)

APPROVED_IMAGE_FORMATS: dict[str, dict[str, Any]] = {
    "JPEG": {
        "mime": "image/jpeg",
        "extensions": {".jpg", ".jpeg"},
    },
    "PNG": {
        "mime": "image/png",
        "extensions": {".png"},
    },
    "WEBP": {
        "mime": "image/webp",
        "extensions": {".webp"},
    },
}

MAX_IMAGE_DIMENSION_PX = 4096

MIN_MOVIE_RELEASE_YEAR = 1888
MAX_TMDB_PAGE = 500
MAX_GENRE_FILTER_ITEMS = 10
MAX_MOVIE_SEARCH_QUERY_LENGTH = 100

SUPPORTED_MEDIA_TYPES: frozenset[str] = frozenset({"movie", "tv"})
SUPPORTED_REVIEW_STATUSES: frozenset[str] = frozenset({"active", "removed"})
SUPPORTED_ACTIVITY_EVENT_TYPES: frozenset[str] = frozenset(
    {
        "watched",
        "rewatched",
        "watchlist_added",
        "watchlist_removed",
        "liked",
        "unliked",
        "rated",
        "reviewed",
        "detail_viewed",
    }
)
MAX_REVIEW_TITLE_LENGTH = 120
MAX_REVIEW_BODY_LENGTH = 2000
MAX_COMMENT_BODY_LENGTH = 1000

SUPPORTED_TMDB_SORT_OPTIONS: frozenset[str] = frozenset(
    {
        "popularity.desc",
        "popularity.asc",
        "vote_average.desc",
        "vote_average.asc",
        "vote_count.desc",
        "vote_count.asc",
        "primary_release_date.desc",
        "primary_release_date.asc",
        "revenue.desc",
        "revenue.asc",
        "title.asc",
        "title.desc",
    }
)

_DANGEROUS_FILE_SIGNATURES: tuple[bytes, ...] = (
    b"MZ",              # Windows PE executable / DLL
    b"\x7fELF",         # Linux ELF binary
    b"\xca\xfe\xba\xbe",  # Mach-O / Java class
    b"\xcf\xfa\xed\xfe",  # Mach-O 64-bit
    b"#!",              # Shell / script shebang
    b"<svg",            # SVG (XSS vector)
    b"<html",           # HTML document
    b"<!doctype",       # HTML document
    b"<?xml",           # XML / SVG
    b"<?php",           # PHP script
)


def sanitize_plain_text(
    value: str,
    *,
    collapse_whitespace: bool = False,
    allow_newlines: bool = False,
) -> str:
    """Strip HTML tags, script protocols, and unsafe control characters."""
    cleaned = HTML_TAG_REGEX.sub("", value)
    cleaned = SCRIPT_PROTOCOL_REGEX.sub("", cleaned)

    if allow_newlines:
        cleaned = "".join(
            ch for ch in cleaned if ch in ("\n", "\t") or (ord(ch) >= 32 and ord(ch) != 127)
        )
        cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    else:
        cleaned = "".join(ch for ch in cleaned if ord(ch) >= 32 and ord(ch) != 127)

    cleaned = cleaned.strip()
    if collapse_whitespace:
        cleaned = " ".join(cleaned.split())
    return cleaned



def check_no_nosql_operators(payload: Any, path: str = "body") -> None:
    """Reject MongoDB query operators ('$' prefixes or dotted keys) recursively."""
    if isinstance(payload, dict):
        for key, value in payload.items():
            if not isinstance(key, str):
                raise ValidationError(
                    errors={path: "JSON object keys must be strings."},
                )
            if key.startswith("$") or "." in key:
                raise ValidationError(
                    errors={path: f"Disallowed operator or key '{key}'."},
                )
            check_no_nosql_operators(value, f"{path}.{key}")
    elif isinstance(payload, list):
        for idx, item in enumerate(payload):
            check_no_nosql_operators(item, f"{path}[{idx}]")


def validate_json_body(
    req: Request,
    *,
    required_fields: Iterable[str] | None = None,
    allowed_fields: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Parse and structurally validate a JSON object request body."""
    if not req.is_json:
        raise ValidationError(
            message="Content-Type must be application/json.",
            errors={"body": "Request body must be valid JSON."},
        )

    data = req.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValidationError(
            errors={"body": "JSON payload must be an object."},
        )

    check_no_nosql_operators(data)

    if allowed_fields is not None:
        allowed_set = set(allowed_fields)
        unexpected = sorted(set(data.keys()) - allowed_set)
        if unexpected:
            raise ValidationError(
                errors={
                    field: "Field is not permitted on this endpoint."
                    for field in unexpected
                },
            )

    if required_fields is not None:
        missing_errors = validate_required_fields(data, required_fields)
        if missing_errors:
            raise ValidationError(errors=missing_errors)

    return data


def validate_required_fields(
    data: dict[str, Any],
    required_fields: Iterable[str],
) -> dict[str, str]:
    """Return field-level errors for missing or blank required values."""
    errors: dict[str, str] = {}
    for field in required_fields:
        value = data.get(field)
        if value is None:
            errors[field] = f"{field} is required."
        elif isinstance(value, str) and not value.strip():
            errors[field] = f"{field} cannot be blank."
    return errors


def validate_string_length(
    value: Any,
    field_name: str,
    *,
    min_len: int = 0,
    max_len: int | None = None,
    trim: bool = True,
) -> str:
    """Validate that value is a string within the configured character bounds."""
    if not isinstance(value, str):
        raise ValidationError(errors={field_name: f"{field_name} must be a string."})

    normalized = value.strip() if trim else value
    if len(normalized) < min_len:
        raise ValidationError(
            errors={field_name: f"{field_name} must be at least {min_len} characters."}
        )
    if max_len is not None and len(normalized) > max_len:
        raise ValidationError(
            errors={field_name: f"{field_name} must be at most {max_len} characters."}
        )
    return normalized


def validate_email(value: Any, field_name: str = "email") -> str:
    """Validate and normalize an email address."""
    email = validate_string_length(value, field_name, min_len=3, max_len=254, trim=True).lower()
    if not EMAIL_REGEX.match(email):
        raise ValidationError(errors={field_name: "Enter a valid email address."})
    return email


def validate_username(value: Any, field_name: str = "username") -> str:
    """Validate username length, allowed characters, and reserved-word rules."""
    if not isinstance(value, str):
        raise ValidationError(errors={field_name: "Username must be a string."})

    trimmed = value.strip()
    if trimmed != value or " " in trimmed:
        raise ValidationError(errors={field_name: "Username cannot contain spaces."})
    if len(trimmed) < 3:
        raise ValidationError(errors={field_name: "Username must be at least 3 characters."})
    if len(trimmed) > 20:
        raise ValidationError(errors={field_name: "Username must be at most 20 characters."})
    if not USERNAME_REGEX.match(trimmed):
        raise ValidationError(
            errors={field_name: "Username may contain only letters, numbers, and underscores."}
        )
    if trimmed.lower() in RESERVED_USERNAMES:
        raise ValidationError(errors={field_name: "This username is reserved."})
    return trimmed


def validate_display_name(value: Any, field_name: str = "display_name") -> str:
    """Validate, trim, and sanitise a user's display name."""
    if not isinstance(value, str):
        raise ValidationError(errors={field_name: "Display name must be a string."})

    cleaned = sanitize_plain_text(value, collapse_whitespace=True, allow_newlines=False)
    if not cleaned:
        raise ValidationError(errors={field_name: "Display name is required."})
    if len(cleaned) > 50:
        raise ValidationError(errors={field_name: "Display name must be at most 50 characters."})
    return cleaned



def validate_bio(value: Any, field_name: str = "bio") -> str:
    """Validate and sanitise a user biography."""
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValidationError(errors={field_name: "Bio must be a string."})

    cleaned = sanitize_plain_text(value, collapse_whitespace=False, allow_newlines=True)
    if len(cleaned) > 250:
        raise ValidationError(errors={field_name: "Bio must be at most 250 characters."})
    return cleaned



def validate_language_code(value: Any, field_name: str = "preferred_language") -> str:
    """Validate ISO 639-1 language code (e.g., 'en' or 'en-US')."""
    raw = validate_string_length(value, field_name, min_len=2, max_len=5, trim=True)
    parts = raw.split("-")
    normalized = parts[0].lower() + (f"-{parts[1].upper()}" if len(parts) == 2 else "")
    if not LANGUAGE_REGEX.match(normalized):
        raise ValidationError(errors={field_name: "Invalid language code (expected e.g. 'en')."})
    return normalized


def validate_country_code(value: Any, field_name: str = "preferred_country") -> str:
    """Validate ISO 3166-1 alpha-2 country code (e.g., 'US')."""
    normalized = validate_string_length(value, field_name, min_len=2, max_len=2, trim=True).upper()
    if not COUNTRY_REGEX.match(normalized):
        raise ValidationError(errors={field_name: "Invalid country code (expected 2-letter ISO code)."})
    return normalized


def validate_iso_date(value: Any, field_name: str = "date") -> date:
    """Validate an ISO-8601 calendar date string (YYYY-MM-DD)."""
    raw = validate_string_length(value, field_name, min_len=10, max_len=10, trim=True)
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise ValidationError(
            errors={field_name: "Invalid date format. Expected YYYY-MM-DD."}
        ) from exc


def validate_iso_datetime(value: Any, field_name: str = "timestamp") -> datetime:
    """Validate an ISO-8601 datetime string."""
    raw = validate_string_length(value, field_name, min_len=10, max_len=64, trim=True)
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValidationError(
            errors={field_name: "Invalid ISO datetime format."}
        ) from exc


def validate_number_range(
    value: Any,
    field_name: str,
    *,
    min_val: float | None = None,
    max_val: float | None = None,
    integer_only: bool = False,
) -> int | float:
    """Validate a numeric value within optional inclusive bounds."""
    if isinstance(value, bool):
        raise ValidationError(errors={field_name: f"{field_name} must be a number."})

    if integer_only:
        if not isinstance(value, int):
            raise ValidationError(errors={field_name: f"{field_name} must be an integer."})
        num: int | float = value
    else:
        if not isinstance(value, (int, float)):
            raise ValidationError(errors={field_name: f"{field_name} must be a number."})
        num = value

    if min_val is not None and num < min_val:
        raise ValidationError(errors={field_name: f"{field_name} must be at least {min_val}."})
    if max_val is not None and num > max_val:
        raise ValidationError(errors={field_name: f"{field_name} must be at most {max_val}."})
    return num


def validate_object_id(value: Any, field_name: str = "id") -> ObjectId:
    """Validate a 24-character hex MongoDB ObjectId."""
    if not isinstance(value, str):
        raise ValidationError(errors={field_name: f"Invalid {field_name} identifier."})
    try:
        return ObjectId(value.strip())
    except (InvalidId, TypeError) as exc:
        raise ValidationError(errors={field_name: f"Invalid {field_name} identifier."}) from exc


def validate_tmdb_id(value: Any, field_name: str = "tmdb_id") -> int:
    """Validate a positive TMDB numeric identifier."""
    if isinstance(value, str) and value.strip().isdigit():
        parsed = int(value.strip())
    elif isinstance(value, int) and not isinstance(value, bool):
        parsed = value
    else:
        raise ValidationError(errors={field_name: "TMDB ID must be a positive integer."})

    return int(
        validate_number_range(
            parsed,
            field_name,
            min_val=1,
            max_val=10_000_000_000,
            integer_only=True,
        )
    )


def validate_movie_search_query(
    value: Any,
    field_name: str = "query",
    *,
    min_len: int = 1,
    max_len: int = MAX_MOVIE_SEARCH_QUERY_LENGTH,
) -> str:
    """Validate and sanitise a TMDB movie search query string."""
    if not isinstance(value, str):
        raise ValidationError(errors={field_name: "Search query must be a string."})

    cleaned = sanitize_plain_text(value, collapse_whitespace=True, allow_newlines=False)
    if len(cleaned) < min_len:
        raise ValidationError(
            errors={field_name: f"Search query must be at least {min_len} character(s)."}
        )
    if len(cleaned) > max_len:
        raise ValidationError(
            errors={field_name: f"Search query must be at most {max_len} characters."}
        )
    return cleaned



def validate_pagination_page(
    value: Any,
    field_name: str = "page",
    *,
    default: int | None = 1,
    min_page: int = 1,
    max_page: int = MAX_TMDB_PAGE,
) -> int:
    """Validate a pagination page number within TMDB bounds (1..500)."""
    if value is None or (isinstance(value, str) and not value.strip()):
        if default is not None:
            return default
        raise ValidationError(errors={field_name: f"{field_name} is required."})

    if isinstance(value, str) and value.strip().isdigit():
        parsed = int(value.strip())
    elif isinstance(value, int) and not isinstance(value, bool):
        parsed = value
    else:
        raise ValidationError(errors={field_name: f"{field_name} must be a positive integer."})

    return int(
        validate_number_range(
            parsed,
            field_name,
            min_val=min_page,
            max_val=max_page,
            integer_only=True,
        )
    )


def validate_release_year(
    value: Any,
    field_name: str = "year",
    *,
    required: bool = False,
) -> int | None:
    """Validate an optional or required movie release year."""
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise ValidationError(errors={field_name: f"{field_name} is required."})
        return None

    if isinstance(value, str) and value.strip().isdigit():
        parsed = int(value.strip())
    elif isinstance(value, int) and not isinstance(value, bool):
        parsed = value
    else:
        raise ValidationError(errors={field_name: f"{field_name} must be a valid 4-digit year."})

    max_year = datetime.now(timezone.utc).year + 5
    return int(
        validate_number_range(
            parsed,
            field_name,
            min_val=MIN_MOVIE_RELEASE_YEAR,
            max_val=max_year,
            integer_only=True,
        )
    )


def validate_genre_ids(
    value: Any,
    field_name: str = "genre_ids",
    *,
    required: bool = False,
    max_items: int = MAX_GENRE_FILTER_ITEMS,
) -> list[int]:
    """Validate TMDB genre IDs from a comma-separated string or list of integers."""
    if value is None:
        if required:
            raise ValidationError(errors={field_name: f"{field_name} is required."})
        return []

    raw_items: list[Any]
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            if required:
                raise ValidationError(errors={field_name: f"{field_name} is required."})
            return []
        raw_items = [part.strip() for part in stripped.split(",")]
    elif isinstance(value, (list, tuple)):
        if not value:
            if required:
                raise ValidationError(errors={field_name: f"{field_name} is required."})
            return []
        raw_items = list(value)
    else:
        raise ValidationError(
            errors={field_name: f"{field_name} must be a comma-separated string or list of IDs."}
        )

    if len(raw_items) > max_items:
        raise ValidationError(
            errors={field_name: f"{field_name} must contain at most {max_items} genre IDs."}
        )

    deduped: list[int] = []
    seen: set[int] = set()
    for item in raw_items:
        if isinstance(item, str) and item.strip().isdigit():
            parsed = int(item.strip())
        elif isinstance(item, int) and not isinstance(item, bool):
            parsed = item
        else:
            raise ValidationError(
                errors={field_name: "All genre IDs must be positive integers."}
            )

        gid = int(
            validate_number_range(
                parsed,
                field_name,
                min_val=1,
                max_val=1_000_000,
                integer_only=True,
            )
        )
        if gid not in seen:
            seen.add(gid)
            deduped.append(gid)

    return deduped


def validate_movie_sort_by(
    value: Any,
    field_name: str = "sort_by",
    *,
    default: str | None = "popularity.desc",
) -> str:
    """Validate a supported TMDB movie discovery sort_by parameter."""
    if value is None or (isinstance(value, str) and not value.strip()):
        if default is not None:
            return default
        raise ValidationError(errors={field_name: f"{field_name} is required."})

    if not isinstance(value, str):
        raise ValidationError(errors={field_name: f"{field_name} must be a string."})

    normalized = value.strip().lower()
    if normalized not in SUPPORTED_TMDB_SORT_OPTIONS:
        raise ValidationError(
            errors={
                field_name: (
                    "Unsupported sort_by option. Supported values: "
                    + ", ".join(sorted(SUPPORTED_TMDB_SORT_OPTIONS))
                )
            }
        )
    return normalized


def validate_privacy_settings(data: dict[str, Any]) -> dict[str, Any]:
    """Validate privacy settings fields and types."""
    allowed = {"profile_visibility", *PRIVACY_BOOL_FIELDS}
    unexpected = sorted(set(data.keys()) - allowed)
    if unexpected:
        raise ValidationError(
            errors={key: "Unknown privacy setting." for key in unexpected}
        )

    errors: dict[str, str] = {}
    cleaned: dict[str, Any] = {}

    if "profile_visibility" in data:
        vis = data["profile_visibility"]
        if not isinstance(vis, str) or vis.strip().lower() not in ALLOWED_PRIVACY_VISIBILITIES:
            errors["profile_visibility"] = (
                "profile_visibility must be one of: public, followers, private."
            )
        else:
            cleaned["profile_visibility"] = vis.strip().lower()

    for flag in PRIVACY_BOOL_FIELDS:
        if flag in data:
            val = data[flag]
            if not isinstance(val, bool):
                errors[flag] = f"{flag} must be a boolean."
            else:
                cleaned[flag] = val

    if errors:
        raise ValidationError(errors=errors)
    if not cleaned:
        raise ValidationError(errors={"privacy": "Provide at least one privacy setting to update."})
    return cleaned



def _has_approved_magic_bytes(raw: bytes, fmt: str) -> bool:
    if fmt == "JPEG":
        return raw.startswith(b"\xff\xd8\xff")
    if fmt == "PNG":
        return raw.startswith(b"\x89PNG\r\n\x1a\n")
    if fmt == "WEBP":
        return len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"
    return False


def validate_image_upload(
    file_storage: FileStorage | None,
    *,
    max_bytes: int = 5 * 1024 * 1024,
    field_name: str = "image",
) -> tuple[bytes, str, str]:
    """Validate an uploaded profile image by size, magic bytes, extension, and Pillow decoding."""
    if file_storage is None or not file_storage.filename:
        raise ValidationError(errors={field_name: "An image file is required."})

    filename = file_storage.filename.strip()
    dot_idx = filename.rfind(".")
    ext = filename[dot_idx:].lower() if dot_idx != -1 else ""

    raw = file_storage.stream.read(max_bytes + 1)
    if not raw:
        raise ValidationError(errors={field_name: "Uploaded image file is empty."})
    if len(raw) > max_bytes:
        max_mb = round(max_bytes / (1024 * 1024), 1)
        raise ValidationError(
            errors={field_name: f"Image file exceeds the {max_mb} MB size limit."}
        )

    leading = raw[:64].lstrip().lower()
    for sig in _DANGEROUS_FILE_SIGNATURES:
        if raw.startswith(sig) or leading.startswith(sig.lower()):
            raise ValidationError(
                errors={field_name: "Executable, script, or markup files are not permitted."}
            )

    try:
        with Image.open(io.BytesIO(raw)) as img:
            img_format = (img.format or "").upper()
            img.verify()
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise ValidationError(
            errors={field_name: "Invalid or corrupted image file."}
        ) from exc

    if img_format not in APPROVED_IMAGE_FORMATS:
        raise ValidationError(
            errors={field_name: "Unsupported image format. Allowed formats: JPEG, PNG, WEBP."}
        )

    if not _has_approved_magic_bytes(raw, img_format):
        raise ValidationError(
            errors={field_name: "Image file signature does not match an approved format."}
        )

    spec = APPROVED_IMAGE_FORMATS[img_format]
    if ext and ext not in spec["extensions"]:
        raise ValidationError(
            errors={field_name: "File extension does not match the actual image content."}
        )

    with Image.open(io.BytesIO(raw)) as decoded:
        width, height = decoded.size
        if width <= 0 or height <= 0 or width > MAX_IMAGE_DIMENSION_PX or height > MAX_IMAGE_DIMENSION_PX:
            raise ValidationError(
                errors={
                    field_name: (
                        f"Image dimensions must not exceed {MAX_IMAGE_DIMENSION_PX}x{MAX_IMAGE_DIMENSION_PX}px."
                    )
                }
            )

    return raw, img_format, spec["mime"]


def validate_media_type(
    value: Any,
    field_name: str = "media_type",
    *,
    default: str | None = None,
) -> str:
    """Validate a supported media type ('movie' or 'tv')."""
    if value is None or (isinstance(value, str) and not value.strip()):
        if default is not None:
            return default
        raise ValidationError(errors={field_name: f"{field_name} is required."})

    if not isinstance(value, str):
        raise ValidationError(errors={field_name: f"{field_name} must be a string."})

    normalized = value.strip().lower()
    if normalized not in SUPPORTED_MEDIA_TYPES:
        raise ValidationError(
            errors={field_name: "media_type must be one of: movie, tv."}
        )
    return normalized


def validate_rating(
    value: Any,
    field_name: str = "rating",
    *,
    allow_none: bool = False,
) -> float | None:
    """Validate a half-star movie/TV rating between 0.5 and 10.0 in 0.5 increments."""
    if value is None:
        if allow_none:
            return None
        raise ValidationError(errors={field_name: f"{field_name} is required."})

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(errors={field_name: f"{field_name} must be a number."})

    numeric = float(value)
    if math.isnan(numeric) or math.isinf(numeric):
        raise ValidationError(errors={field_name: f"{field_name} must be a finite number."})

    validate_number_range(numeric, field_name, min_val=0.5, max_val=10.0, integer_only=False)

    doubled = numeric * 2.0
    if abs(doubled - round(doubled)) > 1e-9:
        raise ValidationError(
            errors={field_name: f"{field_name} must be in increments of 0.5 (0.5 to 10.0)."}
        )

    return round(doubled) / 2.0


def validate_review_title(
    value: Any,
    field_name: str = "title",
    *,
    required: bool = False,
) -> str:
    """Validate and sanitise an optional or required review title."""
    if value is None:
        if required:
            raise ValidationError(errors={field_name: f"{field_name} is required."})
        return ""

    if not isinstance(value, str):
        raise ValidationError(errors={field_name: "Review title must be a string."})

    cleaned = sanitize_plain_text(value, collapse_whitespace=True, allow_newlines=False)
    if required and not cleaned:
        raise ValidationError(errors={field_name: "Review title cannot be blank."})
    if len(cleaned) > MAX_REVIEW_TITLE_LENGTH:
        raise ValidationError(
            errors={field_name: f"Review title must be at most {MAX_REVIEW_TITLE_LENGTH} characters."}
        )
    return cleaned



def validate_review_body(value: Any, field_name: str = "body") -> str:
    """Validate and sanitise a review body."""
    if not isinstance(value, str):
        raise ValidationError(errors={field_name: "Review body must be a string."})

    cleaned = sanitize_plain_text(value, collapse_whitespace=False, allow_newlines=True)
    if not cleaned:
        raise ValidationError(errors={field_name: "Review body is required."})
    if len(cleaned) > MAX_REVIEW_BODY_LENGTH:
        raise ValidationError(
            errors={field_name: f"Review body must be at most {MAX_REVIEW_BODY_LENGTH} characters."}
        )
    return cleaned



def validate_comment_body(value: Any, field_name: str = "body") -> str:
    """Validate and sanitise a review comment or reply body."""
    if not isinstance(value, str):
        raise ValidationError(errors={field_name: "Comment body must be a string."})

    cleaned = sanitize_plain_text(value, collapse_whitespace=False, allow_newlines=True)
    if not cleaned:
        raise ValidationError(errors={field_name: "Comment body is required."})
    if len(cleaned) > MAX_COMMENT_BODY_LENGTH:
        raise ValidationError(
            errors={field_name: f"Comment body must be at most {MAX_COMMENT_BODY_LENGTH} characters."}
        )
    return cleaned



def validate_activity_event_type(value: Any, field_name: str = "event_type") -> str:
    """Validate a supported user activity event type."""
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(errors={field_name: f"{field_name} is required."})

    normalized = value.strip().lower()
    if normalized not in SUPPORTED_ACTIVITY_EVENT_TYPES:
        raise ValidationError(
            errors={
                field_name: (
                    "Unsupported event_type. Supported values: "
                    + ", ".join(sorted(SUPPORTED_ACTIVITY_EVENT_TYPES))
                )
            }
        )
    return normalized


def validate_movie_snapshot(
    value: Any,
    field_name: str = "movie_snapshot",
) -> dict[str, Any]:
    """Validate and sanitise lightweight cached media metadata on activity records."""
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValidationError(errors={field_name: f"{field_name} must be an object."})

    check_no_nosql_operators(value, path=field_name)
    allowed = {"title", "release_year", "poster_path", "genre_ids"}
    unexpected = sorted(set(value.keys()) - allowed)
    if unexpected:
        raise ValidationError(
            errors={f"{field_name}.{key}": "Unsupported snapshot field." for key in unexpected}
        )

    cleaned: dict[str, Any] = {}
    if "title" in value and value["title"] is not None:
        if not isinstance(value["title"], str):
            raise ValidationError(errors={f"{field_name}.title": "title must be a string."})
        cleaned["title"] = sanitize_plain_text(
            value["title"], collapse_whitespace=True, allow_newlines=False
        )[:200]

    if "release_year" in value and value["release_year"] is not None:
        cleaned["release_year"] = validate_release_year(
            value["release_year"], field_name=f"{field_name}.release_year", required=False
        )

    if "poster_path" in value and value["poster_path"] is not None:
        if not isinstance(value["poster_path"], str):
            raise ValidationError(
                errors={f"{field_name}.poster_path": "poster_path must be a string."}
            )
        cleaned["poster_path"] = value["poster_path"].strip()[:255]

    if "genre_ids" in value and value["genre_ids"] is not None:
        cleaned["genre_ids"] = validate_genre_ids(
            value["genre_ids"], field_name=f"{field_name}.genre_ids", required=False
        )

    return cleaned


def validate_email(value: Any, *, field_name: str = "email") -> str:
    """Validate and normalize an email address."""
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(errors={field_name: "Email is required."})
    cleaned = value.strip().lower()
    if len(cleaned) > 254 or not EMAIL_REGEX.fullmatch(cleaned):
        raise ValidationError(errors={field_name: "Enter a valid email address."})
    return cleaned


def validate_password(value: Any, *, field_name: str = "password") -> str:
    """Validate password strength (8-128 chars, at least one letter and one number)."""
    if not isinstance(value, str) or not value:
        raise ValidationError(errors={field_name: "Password is required."})
    if "\x00" in value:
        raise ValidationError(errors={field_name: "Password contains invalid characters."})
    if len(value) < 8 or len(value) > 128:
        raise ValidationError(
            errors={field_name: "Password must be between 8 and 128 characters."}
        )
    if not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value):
        raise ValidationError(
            errors={field_name: "Password must include at least one letter and one number."}
        )
    return value


def validate_query_params(raw_args: dict[str, Any], allowed_keys: set[str]) -> None:
    """Reject NoSQL operators and unsupported query parameter names."""
    check_no_nosql_operators(raw_args, path="query")
    unexpected = sorted(set(raw_args.keys()) - allowed_keys)
    if unexpected:
        raise ValidationError(
            message="Validation failed",
            errors={key: "Unsupported query parameter." for key in unexpected},
        )


def parse_optional_int(raw: str | None, field_name: str) -> int | None:
    """Parse an optional query integer string or raise ValidationError."""
    if raw is None or not raw.strip():
        return None
    stripped = raw.strip()
    if not stripped.lstrip("+-").isdigit():
        raise ValidationError(
            message="Validation failed",
            errors={field_name: f"{field_name} must be an integer."},
        )
    return int(stripped)
