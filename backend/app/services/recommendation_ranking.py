"""Modular recommendation ranking, diversification, and novelty scoring (Phase 3, Step 3.3)."""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

from flask import current_app

from app.utils.errors import ValidationError

_FRANCHISE_SUFFIX_RE = re.compile(
    r"(?:"
    r"\s*[:\-–—]\s*(?:part|chapter|vol(?:ume)?|episode|book)?\s*[ivxlcdm0-9]+.*$"
    r"|\s+(?:part|chapter|vol(?:ume)?|episode|book)\s+[ivxlcdm0-9]+.*$"
    r"|\s+(?:[2-9]|1[0-9]|[ivxlcdm]{2,})$"
    r")",
    re.IGNORECASE,
)
_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slugify(value: str) -> str:
    return _SLUG_RE.sub("_", value.strip().lower()).strip("_")


def extract_franchise_key(title: str) -> str:
    """Derive a conservative franchise/series stem from a title for diversification."""
    cleaned = " ".join((title or "").strip().split())
    if not cleaned:
        return ""
    stem = _FRANCHISE_SUFFIX_RE.sub("", cleaned).strip()
    if ":" in stem:
        prefix = stem.split(":", 1)[0].strip()
        if len(prefix) >= 4:
            stem = prefix
    return _slugify(stem)


def resolve_ranking_config(
    *,
    diversity_strength: float | None = None,
    novelty_strength: float | None = None,
) -> dict[str, float]:
    """Load and validate ranking, diversification, and novelty parameters."""
    cfg = current_app.config
    relevance_weight = float(cfg.get("REC_RANK_RELEVANCE_WEIGHT", 0.75))
    default_novelty_weight = float(cfg.get("REC_RANK_NOVELTY_WEIGHT", 0.15))
    quality_weight = float(cfg.get("REC_RANK_QUALITY_WEIGHT", 0.10))
    default_diversity = float(cfg.get("REC_DIVERSITY_STRENGTH", 0.35))
    novelty_pivot = max(10.0, float(cfg.get("REC_NOVELTY_POPULARITY_PIVOT", 120.0)))

    eff_diversity = default_diversity if diversity_strength is None else diversity_strength
    if (
        isinstance(eff_diversity, bool)
        or not isinstance(eff_diversity, (int, float))
        or not math.isfinite(float(eff_diversity))
        or float(eff_diversity) < 0.0
        or float(eff_diversity) > 1.0
    ):
        raise ValidationError(
            message="Validation failed",
            errors={"diversity_strength": "Must be a finite number between 0.0 and 1.0."},
        )

    if novelty_strength is not None:
        if (
            isinstance(novelty_strength, bool)
            or not isinstance(novelty_strength, (int, float))
            or not math.isfinite(float(novelty_strength))
            or float(novelty_strength) < 0.0
            or float(novelty_strength) > 1.0
        ):
            raise ValidationError(
                message="Validation failed",
                errors={"novelty_strength": "Must be a finite number between 0.0 and 1.0."},
            )
        eff_novelty_weight = float(novelty_strength)
    else:
        eff_novelty_weight = default_novelty_weight

    return {
        "relevance_weight": max(0.0, relevance_weight),
        "novelty_weight": max(0.0, eff_novelty_weight),
        "quality_weight": max(0.0, quality_weight),
        "diversity_strength": float(eff_diversity),
        "novelty_pivot": novelty_pivot,
    }


def compute_novelty_score(
    feature: dict[str, Any],
    *,
    content_score: float,
    has_taste_signal: bool,
    novelty_pivot: float,
) -> float:
    """Compute a bounded novelty score in [0.0, 1.0] gated by genuine relevance.

    Low-popularity titles without positive taste relevance receive 0.0 novelty so
    irrelevant obscure titles are never promoted merely for being unpopular.
    """
    if has_taste_signal and content_score <= 0.0:
        return 0.0

    popularity = feature.get("popularity")
    vote_average = feature.get("vote_average")

    if isinstance(popularity, (int, float)) and not isinstance(popularity, bool) and popularity > 0:
        pop_ratio = min(1.0, math.log1p(float(popularity)) / math.log1p(novelty_pivot))
        raw_novelty = max(0.0, 1.0 - pop_ratio)
    else:
        # Missing or zero popularity gets a conservative mid-low baseline rather than 1.0
        raw_novelty = 0.35

    quality_gate = 1.0
    if isinstance(vote_average, (int, float)) and not isinstance(vote_average, bool) and vote_average > 0:
        quality_gate = min(1.0, max(0.25, float(vote_average) / 8.0))

    if has_taste_signal:
        relevance_gate = min(1.0, max(0.0, content_score / 0.75))
    else:
        # Cold-start: still avoid promoting unrated/zero-popularity stubs
        relevance_gate = 0.5 if quality_gate >= 0.75 else 0.0

    return round(raw_novelty * quality_gate * relevance_gate, 4)


def _extract_diversity_attributes(item: dict[str, Any], feature: dict[str, Any]) -> dict[str, Any]:
    genres = {
        _slugify(str(g["name"]))
        for g in (feature.get("genres") or [])
        if isinstance(g, dict) and g.get("name")
    }
    if not genres:
        genres = {
            t.split(":", 1)[1]
            for t in (feature.get("normalized_tags") or [])
            if isinstance(t, str) and t.startswith("genre:")
        }

    themes = {
        _slugify(str(t))
        for t in (feature.get("themes") or [])
        if isinstance(t, str) and t.strip()
    }

    directors: set[str] = set()
    for d in feature.get("directors") or []:
        if isinstance(d, dict):
            if d.get("id") is not None and str(d["id"]).isdigit():
                directors.add(f"person:{int(d['id'])}")
            elif d.get("name"):
                directors.add(f"director:{_slugify(str(d['name']))}")

    actors: set[str] = set()
    for a in (feature.get("cast") or [])[:3]:
        if isinstance(a, dict):
            if a.get("id") is not None and str(a["id"]).isdigit():
                actors.add(f"person:{int(a['id'])}")
            elif a.get("name"):
                actors.add(f"actor:{_slugify(str(a['name']))}")
    actors -= directors

    franchise = extract_franchise_key(item.get("title") or "")
    return {
        "genres": genres,
        "themes": themes,
        "directors": directors,
        "actors": actors,
        "franchise": franchise,
        "media_type": item.get("media_type", "movie"),
    }


def _enrich_explanation(
    item: dict[str, Any],
    *,
    novelty_bonus: float,
    diversity_penalty: float,
    selection_reason: str,
) -> str:
    base_explanation = item.get("explanation") or ""
    if selection_reason == "novel_discovery" and novelty_bonus >= 0.03:
        return f"{base_explanation} Also surfaced as a lesser-known discovery that fits your taste."
    if selection_reason == "diverse_pick" and diversity_penalty == 0.0:
        return f"{base_explanation} Selected to broaden variety across genres and creators."
    return base_explanation


def diversify_and_rank_candidates(
    scored_candidates: list[dict[str, Any]],
    *,
    features_by_key: dict[tuple[str, int], dict[str, Any]],
    ranking_config: dict[str, float],
    has_taste_signal: bool,
    media_type_filter: str = "all",
) -> list[dict[str, Any]]:
    """Apply relevance + novelty + bounded quality scoring and deterministic MMR diversification.

    Operates on the full filtered candidate pool before pagination.
    """
    if not scored_candidates:
        return []

    w_rel = ranking_config["relevance_weight"]
    w_nov = ranking_config["novelty_weight"]
    w_qual = ranking_config["quality_weight"]
    diversity_strength = ranking_config["diversity_strength"]
    novelty_pivot = ranking_config["novelty_pivot"]

    prepared: list[dict[str, Any]] = []
    attrs_by_key: dict[tuple[str, int], dict[str, Any]] = {}

    for item in scored_candidates:
        key = (item["media_type"], int(item["tmdb_id"]))
        feature = features_by_key.get(key) or {}
        content_score = float(item.get("content_score", 0.0))
        quality_unit = float(item.get("quality_unit", 0.0))

        novelty_score = compute_novelty_score(
            feature,
            content_score=content_score,
            has_taste_signal=has_taste_signal,
            novelty_pivot=novelty_pivot,
        )
        novelty_bonus = round(w_nov * novelty_score, 4)
        base_score = round(w_rel * content_score + novelty_bonus + w_qual * quality_unit, 4)

        enriched = dict(item)
        enriched.pop("quality_unit", None)
        enriched["relevance_score"] = round(content_score, 4)
        enriched["novelty_score"] = novelty_score
        enriched["base_score"] = base_score
        prepared.append(enriched)
        attrs_by_key[key] = _extract_diversity_attributes(enriched, feature)

    if len(prepared) == 1 or diversity_strength == 0.0:
        prepared.sort(
            key=lambda x: (
                -float(x["base_score"]),
                -float(x.get("popularity") or 0.0),
                x["media_type"],
                int(x["tmdb_id"]),
            )
        )
        for idx, item in enumerate(prepared):
            nov_bonus = round(w_nov * item["novelty_score"], 4)
            reason = "novel_discovery" if nov_bonus >= 0.03 and idx > 0 else "top_match"
            item["score"] = item["base_score"]
            item["diversity_penalty"] = 0.0
            item["ranking_details"] = {
                "base_score": item["base_score"],
                "novelty_bonus": nov_bonus,
                "diversity_penalty": 0.0,
                "franchise_key": attrs_by_key[(item["media_type"], int(item["tmdb_id"]))]["franchise"],
                "selection_reason": reason,
            }
            item["explanation"] = _enrich_explanation(
                item,
                novelty_bonus=nov_bonus,
                diversity_penalty=0.0,
                selection_reason=reason,
            )
        return prepared

    # Deterministic greedy concentration-aware re-ranking over the full candidate pool
    remaining = list(prepared)
    selected: list[dict[str, Any]] = []

    genre_counts: Counter[str] = Counter()
    theme_counts: Counter[str] = Counter()
    director_counts: Counter[str] = Counter()
    actor_counts: Counter[str] = Counter()
    franchise_counts: Counter[str] = Counter()
    recent_media_types: list[str] = []

    available_media_types = {attrs["media_type"] for attrs in attrs_by_key.values()}
    mixed_media_available = media_type_filter == "all" and len(available_media_types) > 1

    while remaining:
        best_idx = 0
        best_tuple: tuple[float, float, float, str, int] | None = None
        best_penalty = 0.0

        selected_count = len(selected)
        for idx, cand in enumerate(remaining):
            key = (cand["media_type"], int(cand["tmdb_id"]))
            attrs = attrs_by_key[key]

            penalty = 0.0
            if selected_count > 0:
                if attrs["franchise"] and franchise_counts[attrs["franchise"]] > 0:
                    penalty += 0.65 * diversity_strength * math.log1p(franchise_counts[attrs["franchise"]])

                if attrs["directors"]:
                    dir_overlap = sum(director_counts[d] for d in attrs["directors"])
                    if dir_overlap > 0:
                        penalty += 0.45 * diversity_strength * math.log1p(dir_overlap)

                if attrs["actors"]:
                    actor_overlap = sum(actor_counts[a] for a in attrs["actors"])
                    if actor_overlap > 0:
                        penalty += 0.25 * diversity_strength * math.log1p(actor_overlap)

                if attrs["genres"]:
                    genre_sat = sum(genre_counts[g] for g in attrs["genres"]) / (
                        len(attrs["genres"]) * selected_count
                    )
                    penalty += 0.45 * diversity_strength * genre_sat

                if attrs["themes"]:
                    theme_sat = sum(theme_counts[t] for t in attrs["themes"]) / (
                        len(attrs["themes"]) * selected_count
                    )
                    penalty += 0.30 * diversity_strength * theme_sat

                if (
                    mixed_media_available
                    and len(recent_media_types) >= 2
                    and recent_media_types[-1] == attrs["media_type"]
                    and recent_media_types[-2] == attrs["media_type"]
                ):
                    other_exists = any(
                        (r["media_type"] != attrs["media_type"]) for r in remaining
                    )
                    if other_exists:
                        penalty += 0.20 * diversity_strength

                # Scale concentration penalty relative to candidate score so diversification
                # remains effective across different preference-weight magnitudes.
                score_scale = max(1.0, float(cand["base_score"]))
                penalty *= score_scale

                # Never let diversification push a positively relevant title below a small positive floor
                if float(cand["relevance_score"]) > 0.0 and float(cand["base_score"]) > 0.15:
                    penalty = min(penalty, float(cand["base_score"]) - 0.15)

            final_score = round(float(cand["base_score"]) - penalty, 4)
            # Invert string fields cleanly by sorting ascending on tie-breakers via separate key?
            # Since we maximize score & popularity, keep deterministic tie-break on negative tmdb_id.
            cand_tuple = (
                final_score,
                float(cand["base_score"]),
                float(cand.get("popularity") or 0.0),
                "" if cand["media_type"] == "movie" else "1",
                -int(cand["tmdb_id"]),
            )
            if best_tuple is None or cand_tuple > best_tuple:
                best_tuple = cand_tuple
                best_idx = idx
                best_penalty = round(penalty, 4)

        chosen = remaining.pop(best_idx)
        chosen_key = (chosen["media_type"], int(chosen["tmdb_id"]))
        chosen_attrs = attrs_by_key[chosen_key]

        nov_bonus = round(w_nov * chosen["novelty_score"], 4)
        if len(selected) == 0:
            selection_reason = "top_match"
        elif nov_bonus >= 0.03:
            selection_reason = "novel_discovery"
        elif best_penalty == 0.0 and diversity_strength > 0:
            selection_reason = "diverse_pick"
        else:
            selection_reason = "top_match"

        chosen["score"] = round(float(chosen["base_score"]) - best_penalty, 4)
        chosen["diversity_penalty"] = best_penalty
        chosen["ranking_details"] = {
            "base_score": chosen["base_score"],
            "novelty_bonus": nov_bonus,
            "diversity_penalty": best_penalty,
            "franchise_key": chosen_attrs["franchise"],
            "selection_reason": selection_reason,
        }
        chosen["explanation"] = _enrich_explanation(
            chosen,
            novelty_bonus=nov_bonus,
            diversity_penalty=best_penalty,
            selection_reason=selection_reason,
        )

        selected.append(chosen)
        for g in chosen_attrs["genres"]:
            genre_counts[g] += 1
        for t in chosen_attrs["themes"]:
            theme_counts[t] += 1
        for d in chosen_attrs["directors"]:
            director_counts[d] += 1
        for a in chosen_attrs["actors"]:
            actor_counts[a] += 1
        if chosen_attrs["franchise"]:
            franchise_counts[chosen_attrs["franchise"]] += 1
        recent_media_types.append(chosen_attrs["media_type"])

    return selected
