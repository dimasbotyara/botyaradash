"""Battery data collector."""

from typing import Any

import psutil

from collectors.base import BaseCollector


class BatteryCollector(BaseCollector):
    """Collects battery information."""

    @property
    def name(self) -> str:
        return "battery"

    @property
    def available(self) -> bool:
        try:
            b = psutil.sensors_battery()
            return b is not None
        except Exception:
            return False

    def collect(self) -> dict[str, Any]:
        try:
            battery = psutil.sensors_battery()
        except Exception:
            battery = None

        if battery is None:
            return {"available": False}

        # psutil may report percent/secsleft as None on some platforms;
        # never let that propagate into comparisons/formatting downstream.
        percent = battery.percent
        if not isinstance(percent, (int, float)) or isinstance(percent, bool):
            percent = 0
        else:
            percent = max(0, min(100, percent))

        raw_secsleft = battery.secsleft
        valid_secsleft = (
            raw_secsleft
            if isinstance(raw_secsleft, (int, float))
            and not isinstance(raw_secsleft, bool)
            and raw_secsleft > 0
            else None
        )

        # Calculate time left
        time_left: str
        if valid_secsleft is not None:
            total_seconds = int(valid_secsleft)
            hours = total_seconds // 3600
            minutes = (total_seconds % 3600) // 60
            time_left = f"{hours}h {minutes}m"
        elif raw_secsleft == psutil.POWER_TIME_UNLIMITED:
            time_left = "∞"
        elif raw_secsleft == psutil.POWER_TIME_UNKNOWN:
            time_left = "?"
        else:
            time_left = "?"

        plugged = bool(battery.power_plugged)
        if plugged:
            status = "charging" if percent < 100 else "full"
        else:
            status = "discharging"

        return {
            "available": True,
            "percent": percent,
            "plugged": plugged,
            "status": status,
            "time_left": time_left,
            "seconds_left": int(valid_secsleft) if valid_secsleft is not None else None,
        }
