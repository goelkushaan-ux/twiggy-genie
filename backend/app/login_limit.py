"""Slows down password guessing: a few wrong tries lock that email for a short time.

Kept in memory, so it resets on restart and counts per server instance.
Trade-off: someone can lock out another person's email for a few minutes."""
import time

MAX_FAILURES = 5
WINDOW_SECONDS = 300

_failures: dict[str, list[float]] = {}


def is_blocked(email: str) -> bool:
    cutoff = time.monotonic() - WINDOW_SECONDS
    recent = [t for t in _failures.get(email, []) if t > cutoff]
    _failures[email] = recent
    return len(recent) >= MAX_FAILURES


def record_failure(email: str) -> None:
    _failures.setdefault(email, []).append(time.monotonic())


def reset(email: str) -> None:
    _failures.pop(email, None)
