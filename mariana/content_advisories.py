"""Declared content advisories for recordings, with listener notes kept separate."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .models import MediaRef, MediaSource


def declared_flag(value: object, *, positive: str, negative: str) -> bool | None:
    """Accept only a declared value. A missing or unfamiliar token is unknown."""
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return bool(value) if value in (0, 1) else None
    if not isinstance(value, str):
        return None
    token = value.strip().casefold()
    if token in ("1", "yes", "true", positive):
        return True
    if token in ("0", "no", "false", negative):
        return False
    return None


def declared_metadata(explicit: object, nsfw: object, minimum_age: object = None) -> dict[str, str | int]:
    data: dict[str, str | int] = {}
    content = declared_flag(explicit, positive="explicit", negative="clean")
    suitability = declared_flag(nsfw, positive="flagged", negative="unflagged")
    if content is not None:
        data["content_advisory"] = "explicit" if content else "clean"
    if suitability is not None:
        data["nsfw_advisory"] = "flagged" if suitability else "unflagged"
    if isinstance(minimum_age, int) and not isinstance(minimum_age, bool) and 1 <= minimum_age <= 99:
        data["minimum_age"] = minimum_age
    return data


def source_advisories(media: MediaRef | None, indexed: Mapping[str, Any] | None = None) -> dict[str, Any]:
    raw: Any = {}
    source = "unknown"
    if media is not None:
        hints = media.resolver_data
        if media.source == MediaSource.LOCAL:
            raw = indexed if indexed and ("content_advisory" in indexed or "nsfw_advisory" in indexed) else hints.get("embedded_advisories")
            source = "embedded-tag"
        elif media.source == MediaSource.PODCAST and hints.get("explicit") is not None:
            raw = {"content_advisory": hints["explicit"]}
            source = "publisher-feed"
        else:
            raw = hints.get("provider_metadata")
            source = "provider-metadata"
    facts = (declared_metadata(raw.get("content_advisory"), raw.get("nsfw_advisory"), raw.get("minimum_age"))
             if isinstance(raw, Mapping) else {})
    return {"explicit": facts.get("content_advisory", "unknown"), "nsfw": facts.get("nsfw_advisory", "unknown"),
            "minimum_age": facts.get("minimum_age"), "provenance": source if facts else "unknown"}


LISTENER_VALUES = {"explicit": ("explicit", "clean"), "nsfw": ("flagged", "unflagged")}
ADVISORY_USAGE = ("media advisory [current|index|indexed-path] or "
                  "media advisory set explicit <explicit|clean|clear> [target] or "
                  "media advisory set nsfw <flagged|unflagged|clear> [target]")


def listener_key(media_id: str, axis: str) -> str:
    return f"media_advisory.{axis}.{media_id}"


def save_listener_advisory(database, media_id: str, axis: str, value: str) -> None:
    if axis not in LISTENER_VALUES or value not in (*LISTENER_VALUES[axis], "clear"):
        raise ValueError(ADVISORY_USAGE)
    key = listener_key(media_id, axis)
    if value == "clear":
        database.delete_state(key)
    else:
        database.set_state(key, value)


def advisory_rows(database, media, info) -> list[tuple[str, str]]:
    data = source_advisories(media, info.get("metadata"))
    media_id = str(info.get("library_id") or media.stable_id)
    declared = str(data["provenance"])
    rows = [
        ("Explicit content", str(data["explicit"])),
        ("NSFW", str(data["nsfw"])),
        ("Advisory source", declared),
    ]
    if data["minimum_age"] is not None:
        rows.append(("Provider minimum age", str(data["minimum_age"])))
    for axis, values in LISTENER_VALUES.items():
        note = database.get_state(listener_key(media_id, axis))
        if note in values:
            rows.append(("My explicit-content label" if axis == "explicit" else "My NSFW label", note))
    return rows
