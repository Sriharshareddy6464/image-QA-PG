"""Device discovery for local CV models.

CUDA is only selected when the installed framework reports a usable CUDA
runtime. A GPU appearing on the host is not enough. Explicit requests that
cannot be satisfied fall back to CPU and say why.
"""

import importlib.util
import threading
import time
from typing import Any

from app.config import CV_DEVICE

_CACHE_TTL_SECONDS = 60.0
_lock = threading.Lock()
_cache: dict[str, Any] | None = None
_cached_at = 0.0


def _torch_probe() -> dict[str, Any]:
    probe: dict[str, Any] = {
        "framework": "torch",
        "installed": False,
        "version": None,
        "cuda_available": False,
        "cuda_runtime": None,
        "device_count": 0,
        "devices": [],
        "reason": None,
    }
    try:
        installed = importlib.util.find_spec("torch") is not None
    except (ImportError, ValueError):
        installed = False
    if not installed:
        probe["reason"] = "torch is not installed; running on CPU."
        return probe

    try:
        import torch

        probe["installed"] = True
        probe["version"] = getattr(torch, "__version__", None)
        probe["cuda_runtime"] = getattr(getattr(torch, "version", None), "cuda", None)
        if not torch.cuda.is_available():
            probe["reason"] = "torch is installed but CUDA is not available."
            return probe

        count = int(torch.cuda.device_count())
        probe["device_count"] = count
        for index in range(count):
            try:
                name = torch.cuda.get_device_name(index)
            except Exception:
                name = None
            try:
                capability = torch.cuda.get_device_capability(index)
                capability_text = ".".join(str(part) for part in capability)
            except Exception:
                capability_text = None
            probe["devices"].append(
                {"index": index, "name": name, "capability": capability_text}
            )
        probe["cuda_available"] = count > 0
        if not probe["cuda_available"]:
            probe["reason"] = "torch reports CUDA available but no devices were found."
    except Exception as exc:
        probe["reason"] = (
            f"torch probe failed ({exc.__class__.__name__}: {str(exc)[:160]})."
        )
    return probe


def _probe(refresh: bool = False) -> dict[str, Any]:
    global _cache, _cached_at
    with _lock:
        now = time.monotonic()
        if not refresh and _cache is not None and now - _cached_at < _CACHE_TTL_SECONDS:
            return _cache
        _cache = _torch_probe()
        _cached_at = now
        return _cache


def _parse_index(value: str) -> int | None:
    text = value.lower().removeprefix("cuda").lstrip(":").strip()
    if not text:
        return 0
    try:
        return int(text)
    except ValueError:
        return None


def status(
    preference: str | None = None, *, refresh: bool = False
) -> dict[str, Any]:
    requested = (preference or CV_DEVICE or "auto").strip().lower()
    probe = _probe(refresh)
    selected = "cpu"
    fallback = False
    reason: str | None = None

    if requested == "cpu":
        reason = "CPU requested."
    elif not probe["cuda_available"]:
        fallback = requested not in {"auto", ""}
        reason = probe["reason"] or "CUDA is not available; using CPU."
    elif requested in {"auto", "cuda", "gpu", ""}:
        selected = "0"
    else:
        index = _parse_index(requested)
        if index is None:
            fallback = True
            reason = f"Unrecognised device preference '{requested}'; using CPU."
        elif index >= probe["device_count"]:
            fallback = True
            reason = (
                f"GPU index {index} is not available "
                f"({probe['device_count']} device(s)); using CPU."
            )
        else:
            selected = str(index)

    return {
        "preference": CV_DEVICE,
        "requested": requested,
        "selected": selected,
        "fallback": fallback,
        "reason": reason,
        "framework": probe["framework"],
        "framework_version": probe["version"],
        "cuda_available": probe["cuda_available"],
        "cuda_runtime": probe["cuda_runtime"],
        "device_count": probe["device_count"],
        "devices": probe["devices"],
    }


def resolve_device(preference: str | None = None) -> str:
    """Return the ultralytics-style device string ('cpu' or a GPU index)."""
    return str(status(preference)["selected"])
