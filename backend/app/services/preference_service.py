"""Service layer for explicit user taste preferences and Step 3.3 blending."""

from __future__ import annotations

import math
import re
from typing import Any

from flask import current_app

from app.models.user_preference_model import (
    PREFERENCE_DIMENSIONS,
    delete_user_preferences,
    empty_preference_dimensions,
    get_user_preferences,
    reset_user_preferences_record,
    upsert_user_preferences,
)
from app.services.taste_profile_service import get_or_build_taste_profile
from app.utils.errors import ValidationError
from app.utils.validators import check_no_nosql_operators, validate_object_id

_POLARITIES = ("positive", "negative")
_MAX_ITEMS_PER_POLARITY = 50
_MAX_LABEL_LENGTH = 100
_SLUG_RE = re.compile(r"[^a-z0-9]+")
_DECADE_RE = re.compile(r"^(\d{4})s?$")
_LANGUAGE_RE = re.compile(r"^[a-z]{2,3}(?:-[a-z0-9]{2,4})?$", re.IGNORECASE)

_DIMENSION_TAG_PREFIXES: dict[str, str] = {
    "genres": "genre",
    "themes": "theme",
    "keywords": "kw",
    "storytelling_patterns": "pattern",
    "tones": "tone",
    "directors": "director",
    "actors": "actor",
    "languages": "lang",
    "decades": "decade",
}


def _slugify(value: str) -> str:
    slug = _SLUG_RE.sub("_", value.strip().lower()).strip("_")
    return slug


def _clean_text(value: Any, *, field_name: str, max_length: int = _MAX_LABEL_LENGTH) -> str:
    if not isinstance(value, str):
        raise ValidationError(
            message="Validation failed",
            errors={field_name: "Must be a non-empty string."},
        )
    cleaned = " ".join(value.strip().split())
    if not cleaned:
        raise ValidationError(
            message="Validation failed",
            errors={field_name: "Must not be empty."},
        )
    if len(cleaned) > max_length:
        raise ValidationError(
            message="Validation failed",
            errors={field_name: f"Must not exceed {max_length} characters."},
        )
    return cleaned


def _validate_weight(raw_weight: Any, *, field_name: str) -> float:
    if raw_weight is None:
        return 1.0
    if isinstance(raw_weight, bool) or not isinstance(raw_weight, (int, float)):
        raise ValidationError(
            message="Validation failed",
            errors={field_name: "Weight must be a number between 0 (exclusive) and 1 (inclusive)."},
        )
    weight = float(raw_weight)
    if not math.isfinite(weight) or weight <= 0.0 or weight > 1.0:
        raise ValidationError(
            message="Validation failed",
            errors={field_name: "Weight must be greater than 0 and at most 1.0."},
        )
    return weight


def _normalize_dimension_item(
    dimension: str,
    raw_item: Any,
    *,
    field_name: str,
) -> dict[str, Any]:
    if isinstance(raw_item, str):
        raw_key: Any = raw_item
        raw_label: Any = raw_item
        raw_weight: Any = 1.0
    elif isinstance(raw_item, dict):
        check_no_nosql_operators(raw_item, path=field_name)
        allowed_keys = {"key", "id", "name", "label", "weight"}
        unexpected = sorted(set(raw_item.keys()) - allowed_keys)
        if unexpected:
            raise ValidationError(
                message="Validation failed",
                errors={field_name: f"Unsupported item fields: {', '.join(unexpected)}."},
            )
        raw_key = raw_item.get("key")
        if raw_key is None:
            raw_key = raw_item.get("id")
        if raw_key is None:
            raw_key = raw_item.get("name") or raw_item.get("label")
        raw_label = raw_item.get("label") or raw_item.get("name") or raw_key
        raw_weight = raw_item.get("weight")
    else:
        raise ValidationError(
            message="Validation failed",
            errors={field_name: "Preference entry must be a string or object."},
        )

    if raw_key is None:
        raise ValidationError(
            message="Validation failed",
            errors={field_name: "Preference entry must include key, id, name, or label."},
        )

    weight = _validate_weight(raw_weight, field_name=f"{field_name}.weight")

    if dimension == "decades":
        text_key = str(raw_key).strip()
        match = _DECADE_RE.match(text_key)
        if not match:
            raise ValidationError(
                message="Validation failed",
                errors={field_name: "Decade must be formatted like '1990s' or '1990'."},
            )
        year = int(match.group(1))
        if year < 1880 or year > 2100 or year % 10 != 0:
            raise ValidationError(
                message="Validation failed",
                errors={field_name: "Decade must be a valid 10-year boundary between 1880s and 2100s."},
            )
        normalized_key = f"{year}s"
        label = normalized_key
    elif dimension == "languages":
        text_key = _clean_text(str(raw_key), field_name=field_name, max_length=16).lower()
        if not _LANGUAGE_RE.match(text_key):
            raise ValidationError(
                message="Validation failed",
                errors={field_name: "Language must be a valid ISO language code (e.g., 'en', 'hi', 'ja')."},
            )
        normalized_key = text_key
        label = _clean_text(str(raw_label), field_name=field_name, max_length=40)
    elif dimension in {"directors", "actors"}:
        if isinstance(raw_key, int) and not isinstance(raw_key, bool):
            if raw_key <= 0:
                raise ValidationError(
                    message="Validation failed",
                    errors={field_name: "Person ID must be a positive integer."},
                )
            normalized_key = str(raw_key)
            label = _clean_text(str(raw_label), field_name=field_name)
        else:
            text_key = _clean_text(str(raw_key), field_name=field_name)
            normalized_key = text_key if text_key.isdigit() else _slugify(text_key)
            if not normalized_key:
                raise ValidationError(
                    message="Validation failed",
                    errors={field_name: "Preference key must contain alphanumeric characters."},
                )
            label = _clean_text(str(raw_label), field_name=field_name)
    else:
        text_key = _clean_text(str(raw_key), field_name=field_name)
        normalized_key = _slugify(text_key)
        if not normalized_key:
            raise ValidationError(
                message="Validation failed",
                errors={field_name: "Preference key must contain alphanumeric characters."},
            )
        label = _clean_text(str(raw_label), field_name=field_name)

    return {
        "key": normalized_key,
        "label": label,
        "weight": weight,
    }


def _normalize_polarity_list(
    dimension: str,
    polarity: str,
    raw_items: Any,
) -> list[dict[str, Any]]:
    field_name = f"{dimension}.{polarity}"
    if raw_items is None:
        return []
    if not isinstance(raw_items, list):
        raise ValidationError(
            message="Validation failed",
            errors={field_name: "Must be a list of preference items."},
        )
    if len(raw_items) > _MAX_ITEMS_PER_POLARITY:
        raise ValidationError(
            message="Validation failed",
            errors={field_name: f"Cannot exceed {_MAX_ITEMS_PER_POLARITY} items."},
        )

    deduped: dict[str, dict[str, Any]] = {}
    for index, raw_item in enumerate(raw_items):
        item = _normalize_dimension_item(
            dimension,
            raw_item,
            field_name=f"{field_name}[{index}]",
        )
        existing = deduped.get(item["key"])
        if existing is None or item["weight"] > existing["weight"]:
            deduped[item["key"]] = item

    items = list(deduped.values())
    if not items:
        return []

    total_weight = sum(item["weight"] for item in items)
    if total_weight <= 0.0:
        raise ValidationError(
            message="Validation failed",
            errors={field_name: "Total weight must be greater than zero."},
        )

    normalized_items: list[dict[str, Any]] = []
    running_sum = 0.0
    for index, item in enumerate(items):
        if index == len(items) - 1:
            norm_weight = round(max(1e-6, 1.0 - running_sum), 6)
        else:
            norm_weight = round(item["weight"] / total_weight, 6)
            running_sum += norm_weight
        normalized_items.append(
            {
                "key": item["key"],
                "label": item["label"],
                "weight": norm_weight,
            }
        )
    return normalized_items


def _normalize_dimension_payload(dimension: str, raw_dimension: Any) -> dict[str, list[dict[str, Any]]]:
    if raw_dimension is None:
        return {"positive": [], "negative": []}
    if not isinstance(raw_dimension, dict):
        raise ValidationError(
            message="Validation failed",
            errors={dimension: "Dimension must be an object with 'positive' and/or 'negative' lists."},
        )
    check_no_nosql_operators(raw_dimension, path=dimension)
    unexpected = sorted(set(raw_dimension.keys()) - set(_POLARITIES))
    if unexpected:
        raise ValidationError(
            message="Validation failed",
            errors={dimension: f"Unsupported keys: {', '.join(unexpected)}."},
        )

    positive = _normalize_polarity_list(dimension, "positive", raw_dimension.get("positive"))
    negative = _normalize_polarity_list(dimension, "negative", raw_dimension.get("negative"))

    pos_keys = {item["key"] for item in positive}
    neg_keys = {item["key"] for item in negative}
    conflicts = sorted(pos_keys & neg_keys)
    if conflicts:
        raise ValidationError(
            message="Validation failed",
            errors={
                dimension: (
                    "Items cannot appear in both positive and negative preferences: "
                    f"{', '.join(conflicts)}."
                )
            },
        )

    return {"positive": positive, "negative": negative}


def _has_any_preferences(preference_data: dict[str, dict[str, list[dict[str, Any]]]]) -> bool:
    for dimension in PREFERENCE_DIMENSIONS:
        bucket = preference_data.get(dimension) or {}
        if bucket.get("positive") or bucket.get("negative"):
            return True
    return False


def _validate_preferences_payload(
    payload: Any,
    *,
    partial: bool,
    existing_data: dict[str, dict[str, list[dict[str, Any]]]] | None = None,
) -> dict[str, dict[str, list[dict[str, Any]]]]:
    if not isinstance(payload, dict):
        raise ValidationError(
            message="Validation failed",
            errors={"body": "Request body must be a JSON object."},
        )
    check_no_nosql_operators(payload, path="preferences")

    allowed = set(PREFERENCE_DIMENSIONS)
    unexpected = sorted(set(payload.keys()) - allowed)
    if unexpected:
        raise ValidationError(
            message="Validation failed",
            errors={key: "Unsupported preference dimension." for key in unexpected},
        )

    if partial and not payload:
        raise ValidationError(
            message="Validation failed",
            errors={"body": "At least one preference dimension must be provided."},
        )

    base = empty_preference_dimensions()
    if partial and existing_data:
        for dimension in PREFERENCE_DIMENSIONS:
            dim_val = existing_data.get(dimension) or {}
            base[dimension] = {
                "positive": list(dim_val.get("positive") or []),
                "negative": list(dim_val.get("negative") or []),
            }

    for dimension, raw_dim in payload.items():
        base[dimension] = _normalize_dimension_payload(dimension, raw_dim)

    return base


def _empty_preferences_response(user_id: str) -> dict[str, Any]:
    return {
        "id": None,
        "user_id": user_id,
        "has_explicit_preferences": False,
        **empty_preference_dimensions(),
        "created_at": None,
        "updated_at": None,
    }


def _explicit_to_tag_key(dimension: str, item_key: str) -> str:
    if dimension in {"directors", "actors"} and item_key.isdigit():
        return f"person:{item_key}"
    prefix = _DIMENSION_TAG_PREFIXES[dimension]
    return f"{prefix}:{item_key}"


def _build_explicit_tag_scores(
    preferences: dict[str, Any],
) -> tuple[dict[str, float], dict[str, dict[str, float]]]:
    tag_scores: dict[str, float] = {}
    dimension_scores: dict[str, dict[str, float]] = {}

    for dimension in PREFERENCE_DIMENSIONS:
        bucket = preferences.get(dimension) or {}
        dim_map: dict[str, float] = {}
        for item in bucket.get("positive") or []:
            key = item["key"]
            weight = float(item["weight"])
            dim_map[key] = round(dim_map.get(key, 0.0) + weight, 6)
            tag = _explicit_to_tag_key(dimension, key)
            tag_scores[tag] = round(tag_scores.get(tag, 0.0) + weight, 6)
        for item in bucket.get("negative") or []:
            key = item["key"]
            weight = float(item["weight"])
            dim_map[key] = round(dim_map.get(key, 0.0) - weight, 6)
            tag = _explicit_to_tag_key(dimension, key)
            tag_scores[tag] = round(tag_scores.get(tag, 0.0) - weight, 6)
        dimension_scores[dimension] = dim_map

    return tag_scores, dimension_scores


def _resolve_blend_weights(
    *,
    explicit_weight: float | None,
    behavioural_weight: float | None,
    has_explicit: bool,
    has_behavioural: bool,
) -> dict[str, float]:
    cfg_explicit = float(current_app.config.get("PREFERENCE_EXPLICIT_WEIGHT", 0.6))
    cfg_behavioural = float(current_app.config.get("PREFERENCE_BEHAVIOURAL_WEIGHT", 0.4))

    raw_explicit = cfg_explicit if explicit_weight is None else explicit_weight
    raw_behavioural = cfg_behavioural if behavioural_weight is None else behavioural_weight

    for name, val in (("explicit_weight", raw_explicit), ("behavioural_weight", raw_behavioural)):
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(float(val)) or float(val) < 0.0:
            raise ValidationError(
                message="Validation failed",
                errors={name: "Blend weight must be a non-negative finite number."},
            )

    raw_explicit = float(raw_explicit)
    raw_behavioural = float(raw_behavioural)

    if raw_explicit == 0.0 and raw_behavioural == 0.0:
        raise ValidationError(
            message="Validation failed",
            errors={"weights": "At least one blend weight must be greater than zero."},
        )

    if has_explicit and has_behavioural:
        total = raw_explicit + raw_behavioural
        eff_explicit = round(raw_explicit / total, 6)
        eff_behavioural = round(raw_behavioural / total, 6)
    elif has_explicit:
        eff_explicit = 1.0 if raw_explicit > 0.0 else 0.0
        eff_behavioural = 0.0
    elif has_behavioural:
        eff_explicit = 0.0
        eff_behavioural = 1.0 if raw_behavioural > 0.0 else 0.0
    else:
        eff_explicit = 0.0
        eff_behavioural = 0.0

    return {
        "configured_explicit_weight": round(raw_explicit, 6),
        "configured_behavioural_weight": round(raw_behavioural, 6),
        "effective_explicit_weight": eff_explicit,
        "effective_behavioural_weight": eff_behavioural,
    }


def _coerce_user_object_id(user_id: Any) -> Any:
    from bson import ObjectId

    if isinstance(user_id, ObjectId):
        return user_id
    return validate_object_id(user_id, "user_id")


def get_preferences(user_id: Any) -> dict[str, Any]:
    """Retrieve explicit preferences for a user, returning an empty structure if unset."""
    oid = _coerce_user_object_id(user_id)
    record = get_user_preferences(oid)
    if record is None:
        return _empty_preferences_response(str(oid))
    return record


def create_or_replace_preferences(user_id: Any, payload: Any) -> dict[str, Any]:
    """Create or fully replace explicit user preferences across all supported dimensions."""
    oid = _coerce_user_object_id(user_id)
    normalized = _validate_preferences_payload(payload, partial=False)
    tag_scores, _ = _build_explicit_tag_scores(normalized)
    return upsert_user_preferences(
        oid,
        preference_data={
            **normalized,
            "has_explicit_preferences": _has_any_preferences(normalized),
            "normalized_tag_weights": tag_scores,
        },
    )


def update_preferences(user_id: Any, payload: Any) -> dict[str, Any]:
    """Partially update explicit user preferences without overwriting unspecified dimensions."""
    oid = _coerce_user_object_id(user_id)
    existing = get_user_preferences(oid)
    normalized = _validate_preferences_payload(
        payload,
        partial=True,
        existing_data=existing,
    )
    tag_scores, _ = _build_explicit_tag_scores(normalized)
    return upsert_user_preferences(
        oid,
        preference_data={
            **normalized,
            "has_explicit_preferences": _has_any_preferences(normalized),
            "normalized_tag_weights": tag_scores,
        },
    )


def reset_preferences(user_id: Any) -> dict[str, Any]:
    """Reset all explicit preferences to empty lists while keeping the preference record."""
    oid = _coerce_user_object_id(user_id)
    return reset_user_preferences_record(oid)


def delete_preferences(user_id: Any) -> dict[str, Any]:
    """Delete the user's explicit preference document permanently."""
    oid = _coerce_user_object_id(user_id)
    deleted = delete_user_preferences(oid)
    return {
        "deleted": deleted,
        "user_id": str(oid),
    }


def get_combined_taste_vector(
    user_id: Any,
    *,
    explicit_weight: float | None = None,
    behavioural_weight: float | None = None,
) -> dict[str, Any]:
    """Blend explicit preferences and behavioural taste profile without mutating either source."""
    oid = _coerce_user_object_id(user_id)
    explicit = get_preferences(oid)
    behavioural = get_or_build_taste_profile(oid)

    has_explicit = bool(explicit.get("has_explicit_preferences")) and _has_any_preferences(explicit)
    behavioural_tag_scores = dict(behavioural.get("net_tag_scores") or {})
    has_behavioural = bool(behavioural_tag_scores)

    weights = _resolve_blend_weights(
        explicit_weight=explicit_weight,
        behavioural_weight=behavioural_weight,
        has_explicit=has_explicit,
        has_behavioural=has_behavioural,
    )

    explicit_tag_scores, explicit_dimension_scores = _build_explicit_tag_scores(explicit)
    eff_explicit = weights["effective_explicit_weight"]
    eff_behavioural = weights["effective_behavioural_weight"]

    all_tags = sorted(set(explicit_tag_scores.keys()) | set(behavioural_tag_scores.keys()))
    combined_tag_scores: dict[str, float] = {}
    for tag in all_tags:
        score = (
            eff_explicit * float(explicit_tag_scores.get(tag, 0.0))
            + eff_behavioural * float(behavioural_tag_scores.get(tag, 0.0))
        )
        rounded = round(score, 6)
        if rounded != 0.0:
            combined_tag_scores[tag] = rounded

    positive_tags = [
        {"tag": tag, "score": score}
        for tag, score in sorted(combined_tag_scores.items(), key=lambda kv: (-kv[1], kv[0]))
        if score > 0
    ]
    negative_tags = [
        {"tag": tag, "score": score}
        for tag, score in sorted(combined_tag_scores.items(), key=lambda kv: (kv[1], kv[0]))
        if score < 0
    ]

    return {
        "user_id": str(oid),
        "has_explicit_preferences": has_explicit,
        "has_behavioural_profile": has_behavioural,
        "ready_for_recommendations": bool(combined_tag_scores),
        "weights": weights,
        "explicit_preferences": explicit,
        "explicit_dimension_scores": explicit_dimension_scores,
        "explicit_tag_scores": explicit_tag_scores,
        "behavioural_profile_summary": {
            "confidence": float(behavioural.get("confidence", 0.0)),
            "insufficient_history": bool(behavioural.get("insufficient_history", True)),
            "supporting_activity": dict(behavioural.get("supporting_activity") or {}),
            "last_calculated_at": behavioural.get("last_calculated_at"),
        },
        "combined_tag_scores": combined_tag_scores,
        "positive_tags": positive_tags,
        "negative_tags": negative_tags,
    }
