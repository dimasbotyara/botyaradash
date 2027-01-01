"""UI widgets: bars, sparklines, gauges for botyaradash."""

import math
from typing import Any

from ui.themes import Theme


SPARKLINE_CHARS = "▁▂▃▄▅▆▇█"
BLOCK_FULL = "█"
BLOCK_EMPTY = "░"


def _finite(value: Any, default: float = 0.0) -> float:
    """Return value as a finite float, or default when not possible."""
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return number if math.isfinite(number) else default


def _percent(value: Any) -> float:
    """Sanitized percent clamped to [0, 100] (NaN/None become 0)."""
    return max(0.0, min(100.0, _finite(value)))


def _width(value: Any) -> int:
    """Sanitized non-negative int width."""
    try:
        return max(0, int(value))
    except (TypeError, ValueError, OverflowError):
        return 0


def progress_bar(
    percent: float,
    theme: Theme,
    width: int = 20,
    show_percent: bool = False,
) -> str:
    """Create a colored progress bar string."""
    percent = _percent(percent)
    width = _width(width)
    filled = int(width * percent / 100)

    color = _get_bar_color(percent, theme)

    bar = f"[{color}]{BLOCK_FULL * filled}{BLOCK_EMPTY * (width - filled)}[/{color}]"

    if show_percent:
        bar += f" [{color}]{percent:.0f}%[/{color}]"

    return bar


def _get_bar_color(percent: float, theme: Theme) -> str:
    """Get bar color based on percentage."""
    percent = _percent(percent)
    if percent < 60:
        return theme.bar_low
    if percent < 85:
        return theme.bar_mid
    return theme.bar_high


def sparkline(values: list[float], width: int = 20, color: str = "cyan") -> str:
    """Create a sparkline from values."""
    width = _width(width)
    if width == 0:
        return f"[{color}][/{color}]"

    clean = [_finite(v) for v in (values or [])]
    if not clean:
        return f"[{color}]{' ' * width}[/{color}]"

    # Trim to the most recent `width` values (width > 0 here, so
    # values[-0:] style slicing bugs cannot happen).
    if len(clean) > width:
        clean = clean[-width:]

    min_val = min(clean) if clean else 0
    max_val = max(clean) if clean else 0
    val_range = max_val - min_val

    chars = []
    for v in clean:
        if val_range == 0:
            idx = 0
        else:
            idx = int((v - min_val) / val_range * (len(SPARKLINE_CHARS) - 1))
            idx = max(0, min(len(SPARKLINE_CHARS) - 1, idx))
        chars.append(SPARKLINE_CHARS[idx])

    # Pad with spaces if shorter than width
    line = "".join(chars)
    if len(line) < width:
        line = " " * (width - len(line)) + line

    return f"[{color}]{line}[/{color}]"


def gauge_icon(percent: float) -> str:
    """Return an emoji gauge based on percentage."""
    percent = _finite(percent)
    if percent < 20:
        return "🟢"
    if percent < 40:
        return "🟢"
    if percent < 60:
        return "🟡"
    if percent < 80:
        return "🟠"
    return "🔴"


def temp_icon(temp: float) -> str:
    """Return temperature emoji."""
    temp = _finite(temp)
    if temp < 50:
        return "🌡️"
    if temp < 70:
        return "🔥"
    if temp < 85:
        return "🔥🔥"
    return "🔥🔥🔥"


def battery_icon(percent: float, plugged: bool) -> str:
    """Return battery emoji."""
    percent = _finite(percent)
    if plugged:
        return "🔌"
    if percent > 75:
        return "🔋"
    if percent > 25:
        return "🪫"
    return "⚠️🪫"


def format_bytes(value: float, suffix: str = "B") -> str:
    """Format bytes to human readable string."""
    value = _finite(value)
    for unit in ("", "K", "M", "G", "T"):
        if abs(value) < 1024:
            return f"{value:.1f} {unit}{suffix}"
        value /= 1024
    return f"{value:.1f} P{suffix}"


def format_speed(mb_per_sec: float) -> str:
    """Format network speed."""
    mb_per_sec = max(0.0, _finite(mb_per_sec))
    if mb_per_sec < 1:
        return f"{mb_per_sec * 1024:.0f} KB/s"
    return f"{mb_per_sec:.2f} MB/s"


def status_dot(percent: float, theme: Theme) -> str:
    """Colored status dot."""
    color = _get_bar_color(percent, theme)
    return f"[{color}]●[/{color}]"


def colored_percent(percent: float, theme: Theme) -> str:
    """Return percentage with appropriate color."""
    percent = _percent(percent)
    color = _get_bar_color(percent, theme)
    return f"[{color}]{percent:.1f}%[/{color}]"


def mini_bar(percent: float, theme: Theme, width: int = 10) -> str:
    """Smaller progress bar for inline use."""
    return progress_bar(percent, theme, width=width)
