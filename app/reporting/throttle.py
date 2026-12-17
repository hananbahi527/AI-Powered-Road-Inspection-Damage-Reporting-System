"""How many reports one device may send, and when it has to wait.

The citizen page has no accounts, so "the same device" is the best the app can
know about who is sending: a hash of the address the request came from and the
browser it came from. This module counts those sends in a sliding window and
answers one question - may this one through, and if not, how long until it can.

Two rules keep it from punishing a real person:

* it counts reports, never what is in them, so a second report of the same
  pothole and a report of a different pothole are treated the same;
* the allowance is per window, not per defect, so a citizen who sends one
  report, gets it wrong and sends another is nowhere near the limit.

The counts live in a small JSON file beside the database. On a host whose disk
is wiped on restart the file goes with it, which resets the counts rather than
blocking anybody - the safe direction for a demo.

Nothing here imports Streamlit: the rules run the same way in a test.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

# Ten reports in ten minutes is a survey done by hand on one phone, not spam.
DEFAULT_LIMIT = 10
DEFAULT_WINDOW_MINUTES = 10.0

ENV_LIMIT = "MATAB_REPORT_LIMIT"
ENV_WINDOW = "MATAB_REPORT_WINDOW_MINUTES"
ENV_STORE = "MATAB_THROTTLE_PATH"

ALLOWED = "allowed"
BLOCKED = "blocked"


@dataclass(frozen=True)
class Decision:
    """Whether this report may be saved, and how long a blocked one must wait."""

    allowed: bool
    used: int
    limit: int
    retry_after_seconds: int

    @property
    def status(self) -> str:
        return ALLOWED if self.allowed else BLOCKED


def limit_from_env() -> int:
    try:
        value = int(os.environ.get(ENV_LIMIT, DEFAULT_LIMIT))
    except (TypeError, ValueError):
        return DEFAULT_LIMIT
    return value if value > 0 else DEFAULT_LIMIT


def window_from_env() -> float:
    try:
        value = float(os.environ.get(ENV_WINDOW, DEFAULT_WINDOW_MINUTES))
    except (TypeError, ValueError):
        return DEFAULT_WINDOW_MINUTES
    return value if value > 0 else DEFAULT_WINDOW_MINUTES


def device_key(*parts: Any) -> str:
    """A short, stable key for "this device", from whatever the request carries.

    The parts are hashed, so the stored key never contains the address itself.
    An empty set of parts still produces a key, so a request with no headers is
    counted like any other rather than escaping the limit.
    """
    text = "|".join(str(part or "").strip().lower() for part in parts)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def store_path() -> Path:
    configured = os.environ.get(ENV_STORE)
    if configured:
        return Path(configured)
    data_dir = Path(os.environ.get("MATAB_DATA_DIR", "data"))
    return data_dir / "report-throttle.json"


def _read(path: Path) -> dict[str, list[float]]:
    try:
        raw = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    clean: dict[str, list[float]] = {}
    for key, stamps in raw.items():
        if isinstance(key, str) and isinstance(stamps, list):
            clean[key] = [float(value) for value in stamps if isinstance(value, (int, float))]
    return clean


def _write(path: Path, counts: Mapping[str, list[float]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(counts), encoding="utf-8")


def _recent(stamps: list[float], now: float, window_seconds: float) -> list[float]:
    return sorted(value for value in stamps if 0 <= now - value < window_seconds)


def check(
    key: str,
    *,
    limit: int | None = None,
    window_minutes: float | None = None,
    path: Path | None = None,
    now: float | None = None,
) -> Decision:
    """May this device send one more report right now?"""
    allowed_limit = limit if limit is not None else limit_from_env()
    window = window_minutes if window_minutes is not None else window_from_env()
    moment = time.time() if now is None else now
    seconds = window * 60.0
    counts = _read(path or store_path())
    recent = _recent(counts.get(key, []), moment, seconds)
    if len(recent) < allowed_limit:
        return Decision(True, len(recent), allowed_limit, 0)
    # The oldest send inside the window is the one that has to age out first.
    wait = int(round(seconds - (moment - recent[0]))) if recent else int(round(seconds))
    return Decision(False, len(recent), allowed_limit, max(1, wait))


def record(
    key: str,
    *,
    window_minutes: float | None = None,
    path: Path | None = None,
    now: float | None = None,
) -> int:
    """Count one send. Returns how many sends the device has in the window."""
    window = window_minutes if window_minutes is not None else window_from_env()
    moment = time.time() if now is None else now
    target = path or store_path()
    counts = _read(target)
    recent = _recent(counts.get(key, []), moment, window * 60.0)
    recent.append(moment)
    counts[key] = recent
    # Forget devices whose last send is outside the window, so the file cannot
    # grow forever on a server that never restarts.
    for other in list(counts):
        kept = _recent(counts[other], moment, window * 60.0)
        if kept:
            counts[other] = kept
        else:
            counts.pop(other)
    try:
        _write(target, counts)
    except OSError:
        # Losing a count must never lose a citizen's report.
        return len(recent)
    return len(recent)


def reset(path: Path | None = None) -> None:
    """Forget every count. Used by the tests and by a specialist starting over."""
    try:
        (path or store_path()).unlink()
    except OSError:
        pass


__all__ = [
    "ALLOWED",
    "BLOCKED",
    "DEFAULT_LIMIT",
    "DEFAULT_WINDOW_MINUTES",
    "Decision",
    "check",
    "device_key",
    "limit_from_env",
    "record",
    "reset",
    "store_path",
    "window_from_env",
]
