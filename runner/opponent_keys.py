"""Normalize Blizzard AI race/build strings for runner dict lookup.

``RACE_DICT`` and ``BUILD_DICT`` keys are lowercase (``protoss``, ``macro``).
API and form callers may pass capitalized values such as ``Protoss`` / ``Macro``.
"""

from __future__ import annotations


def normalize_opponent_key(value: str | None) -> str | None:
    """Return *value* lowercased for race/build dict lookup.

    ``None`` is preserved so a missing env var still hits the Random /
    RandomBuild fallback keys.
    """
    if value is None:
        return None
    return value.lower()


def resolve_opponent_race_build(
    race: str | None, build: str | None,
) -> tuple[str | None, str | None]:
    """Return lowercase ``(race, build)`` keys for ``RACE`` / ``BUILD`` env vars."""
    return normalize_opponent_key(race), normalize_opponent_key(build)
