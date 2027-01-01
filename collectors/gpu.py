"""GPU data collector."""

import math
from typing import Any

from collectors.base import BaseCollector


def _num(value: Any) -> float:
    """Finite float or 0.0 (GPUtil fields may be None)."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return number if math.isfinite(number) else 0.0


class GPUCollector(BaseCollector):
    """Collects GPU data using GPUtil (NVIDIA) or fallback."""

    def __init__(self) -> None:
        self._available = False
        self._gputil = None

        try:
            import GPUtil  # type: ignore
            gpus = GPUtil.getGPUs()
            if gpus:
                self._available = True
                self._gputil = GPUtil
        except Exception:
            pass

    @property
    def name(self) -> str:
        return "gpu"

    @property
    def available(self) -> bool:
        return self._available

    def collect(self) -> dict[str, Any]:
        if not self._available or self._gputil is None:
            return {"gpus": [], "available": False}

        gpus_data: list[dict[str, Any]] = []

        try:
            gpus = self._gputil.getGPUs()
        except Exception:
            return {"gpus": [], "available": False}

        for gpu in gpus or []:
            # One broken GPU reading must not discard the others.
            try:
                memory_total = _num(gpu.memoryTotal)
                memory_used = _num(gpu.memoryUsed)
                temperature = gpu.temperature
                if not isinstance(temperature, (int, float)) or isinstance(temperature, bool):
                    temperature = None
                gpus_data.append({
                    "id": gpu.id,
                    "name": gpu.name,
                    "load_percent": round(_num(gpu.load) * 100, 1),
                    "memory_used_mb": round(memory_used, 0),
                    "memory_total_mb": round(memory_total, 0),
                    "memory_percent": round(memory_used / memory_total * 100, 1)
                    if memory_total > 0
                    else 0,
                    "temperature": temperature,
                    "driver": gpu.driver,
                })
            except Exception:
                continue

        return {"gpus": gpus_data, "available": True}
