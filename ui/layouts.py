"""Layout definitions for botyaradash."""

LAYOUT_NAMES = ["full", "compact", "minimal"]


def next_layout(current: str) -> str:
    """Return the next layout name."""
    normalized = current.strip().lower() if isinstance(current, str) else ""
    idx = LAYOUT_NAMES.index(normalized) if normalized in LAYOUT_NAMES else 0
    return LAYOUT_NAMES[(idx + 1) % len(LAYOUT_NAMES)]
