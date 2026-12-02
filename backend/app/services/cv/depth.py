import numpy as np

NOTE = (
    "Relative depth is an estimate from a monocular image. It is never a "
    "measured physical distance and no metric XYZ coordinates are invented."
)


def status() -> dict:
    return {
        "status": "disabled",
        "enabled": False,
        "note": NOTE,
    }


def estimate(image: "np.ndarray") -> dict:
    return {
        "status": "unavailable",
        "enabled": True,
        "error": "No monocular depth model is configured.",
        "note": NOTE,
    }
