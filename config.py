"""Configuration management for botyaradash."""

import math
import sys
from pathlib import Path
from typing import Any

try:
    import toml
except ImportError:
    toml = None  # type: ignore

from i18n import SUPPORTED_LANGUAGES
from platform_utils import get_config_dir
from ui.layouts import LAYOUT_NAMES
from ui.themes import THEME_NAMES


# Default configuration
DEFAULTS: dict[str, Any] = {
    "theme": "default",
    "language": "en",
    "layout": "full",
    "refresh_rate": 2.0,
    "bar_width": 20,
    "warn_percent": 60,
    "crit_percent": 85,
    "alerts_enabled": True,
    "alert_cpu_threshold": 90,
    "alert_ram_threshold": 90,
    "alert_disk_threshold": 95,
    "alert_temp_threshold": 85,
    "export_format": "json",
    "export_interval": 60,
    "history_length": 60,
    "show_per_core_cpu": False,
    "show_gpu": True,
    "show_battery": True,
    "show_processes": True,
    "process_count": 8,
    "sparkline_width": 20,
}

_BOOL_KEYS = {
    "alerts_enabled",
    "show_per_core_cpu",
    "show_gpu",
    "show_battery",
    "show_processes",
}

_PERCENT_KEYS = {
    "warn_percent",
    "crit_percent",
    "alert_cpu_threshold",
    "alert_ram_threshold",
    "alert_disk_threshold",
}

# key -> (min, max) allowed range for integer settings
_INT_RANGES: dict[str, tuple[int, int]] = {
    "bar_width": (0, 500),
    "sparkline_width": (0, 500),
    "history_length": (1, 100_000),
    "process_count": (0, 10_000),
    "export_interval": (0, 31_536_000),
}


def _is_number(value: Any) -> bool:
    """True for real, finite int/float values (bools are not numbers here)."""
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def validate_value(key: str, value: Any) -> Any:
    """Validate/normalize a config value, falling back to the default.

    A hand-edited ``config.toml`` (or a programmatic ``set``) must never be
    able to crash the dashboard with e.g. ``refresh_rate = 0``,
    ``bar_width = "wide"`` or ``language = "RU"``.
    """
    default = DEFAULTS.get(key)

    if key in _BOOL_KEYS:
        if isinstance(value, bool):
            return value
        if isinstance(value, int) and value in (0, 1):
            return bool(value)
        return default

    if key in ("theme", "layout", "language", "export_format"):
        if not isinstance(value, str):
            return default
        normalized = value.strip().lower()
        if key == "language":
            # Accept "en-US"/"ru_RU" style locales.
            normalized = normalized.replace("_", "-").split("-")[0]
            return normalized if normalized in SUPPORTED_LANGUAGES else default
        allowed = {
            "theme": THEME_NAMES,
            "layout": LAYOUT_NAMES,
            "export_format": ("json", "csv"),
        }[key]
        return normalized if normalized in allowed else default

    if key == "refresh_rate":
        # Seconds between collections; must be a positive finite number.
        if _is_number(value) and float(value) > 0:
            return float(value)
        return default

    if key in _PERCENT_KEYS:
        if _is_number(value):
            return max(0, min(100, value))
        return default

    if key == "alert_temp_threshold":
        if _is_number(value):
            return max(0, min(200, value))
        return default

    if key in _INT_RANGES:
        low, high = _INT_RANGES[key]
        # Accept ints and integral floats (TOML may give either).
        if isinstance(value, bool):
            return default
        if isinstance(value, int):
            return max(low, min(high, value))
        if isinstance(value, float) and math.isfinite(value) and value.is_integer():
            return max(low, min(high, int(value)))
        return default

    return value


class Config:
    """Application configuration with persistence."""

    def __init__(self) -> None:
        self._data: dict[str, Any] = dict(DEFAULTS)
        self._config_path: Path = get_config_dir() / "config.toml"
        self._loaded = False

    @property
    def config_path(self) -> Path:
        return self._config_path

    def load(self) -> None:
        """Load config from file."""
        if not self._config_path.exists():
            self._loaded = True
            return

        if toml is None:
            self._loaded = True
            return

        try:
            with open(self._config_path, "r", encoding="utf-8") as f:
                data = toml.load(f)
            for key, value in data.items():
                if key in DEFAULTS:
                    self._data[key] = validate_value(key, value)
        except Exception as e:
            print(f"Warning: Could not load config: {e}", file=sys.stderr)

        self._loaded = True

    def save(self) -> bool:
        """Save config to file. Returns True on success."""
        if toml is None:
            print(
                "Warning: Could not save config: 'toml' package is not installed",
                file=sys.stderr,
            )
            return False

        try:
            self._config_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self._config_path, "w", encoding="utf-8") as f:
                toml.dump(self._data, f)
            return True
        except Exception as e:
            print(f"Warning: Could not save config: {e}", file=sys.stderr)
            return False

    def get(self, key: str) -> Any:
        """Get config value."""
        return self._data.get(key, DEFAULTS.get(key))

    def set(self, key: str, value: Any) -> None:
        """Set config value (validated; unknown keys are ignored)."""
        if key in DEFAULTS:
            self._data[key] = validate_value(key, value)

    def update(self, data: dict[str, Any]) -> None:
        """Update multiple config values."""
        for key, value in data.items():
            if key in DEFAULTS and value is not None:
                self._data[key] = validate_value(key, value)

    def to_dict(self) -> dict[str, Any]:
        """Return config as dictionary."""
        return dict(self._data)

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        if name in self._data:
            return self._data[name]
        raise AttributeError(f"Config has no attribute '{name}'")

    def __repr__(self) -> str:
        return f"Config({self._data})"
