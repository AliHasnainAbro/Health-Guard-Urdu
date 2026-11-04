"""Privacy and abuse controls that do not persist submitted claim content."""

from collections import defaultdict
import hmac
import os
from threading import Lock
from time import monotonic
from uuid import uuid4

MAX_CLAIM_LENGTH = 2_000
MAX_TRANSLITERATION_LENGTH = 2_000
RATE_LIMIT_WINDOW_SECONDS = 600
RATE_LIMIT_REQUESTS = 30

_rate_lock = Lock()
_requests_by_client: dict[str, list[float]] = defaultdict(list)
_metrics_lock = Lock()
_metrics = {
    "classifications": 0,
    "clarifications": 0,
    "knowledge_base_matches": 0,
    "knowledge_base_misses": 0,
    "classification_failures": 0,
    "audio_failures": 0,
}


def new_request_id() -> str:
    return uuid4().hex[:12]


def allow_request(client_id: str) -> bool:
    """Allow a bounded number of requests without storing request content."""
    now = monotonic()
    cutoff = now - RATE_LIMIT_WINDOW_SECONDS
    with _rate_lock:
        recent = [timestamp for timestamp in _requests_by_client[client_id] if timestamp > cutoff]
        if len(recent) >= RATE_LIMIT_REQUESTS:
            _requests_by_client[client_id] = recent
            return False
        recent.append(now)
        _requests_by_client[client_id] = recent
        return True


def record_classification(result: dict) -> None:
    """Record aggregate counters only; never retain claim or response content."""
    with _metrics_lock:
        _metrics["classifications"] += 1
        if result.get("needs_clarification"):
            _metrics["clarifications"] += 1
        if result.get("knowledge_base_match"):
            _metrics["knowledge_base_matches"] += 1
        else:
            _metrics["knowledge_base_misses"] += 1


def record_failure(kind: str) -> None:
    if kind not in {"classification_failures", "audio_failures"}:
        raise ValueError("Unsupported metric")
    with _metrics_lock:
        _metrics[kind] += 1


def get_summary() -> dict:
    """Return process-local aggregate counters with no request content."""
    with _metrics_lock:
        return {**_metrics, "persistence": "none; counters reset on process restart"}


def summary_token_matches(candidate: str | None) -> bool:
    configured = os.environ.get("SUMMARY_TOKEN", "")
    return bool(configured and candidate and hmac.compare_digest(candidate, configured))
