"""
Incident fingerprinting and deduplication.

A fingerprint is a stable hash of (service_id, error_pattern).
The error_pattern is extracted from the log message so that similar
errors from the same service produce the same fingerprint — preventing
duplicate incidents for the same root cause.

Design:
- Hash is SHA-256 truncated to 16 hex chars (64-bit) for compact storage.
- Pattern extraction strips variable parts (UUIDs, IPs, numbers, timestamps)
  so that "timeout connecting to 10.0.0.1:5432" and
         "timeout connecting to 10.0.0.2:5432" share one fingerprint.
- The fingerprint key space is per-service to avoid cross-service collisions.
"""
import hashlib
import re
import uuid


# Patterns that make log messages non-deterministic
_VARIABLE_RE = re.compile(
    r"""
    # UUIDs
    [0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}
    # IPv4 addresses
    | \b(?:\d{1,3}\.){3}\d{1,3}\b
    # Port numbers that follow a colon
    | (?<=:)\d{2,5}\b
    # Long numbers (IDs, timestamps, etc.)
    | \b\d{4,}\b
    # ISO timestamps
    | \d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?
    # Hex strings (e.g. memory addresses, hashes)
    | 0x[0-9a-fA-F]{4,}
    """,
    re.VERBOSE | re.IGNORECASE,
)

# Severity levels mapped to incident severity
LEVEL_TO_SEVERITY = {
    "critical": "critical",
    "error": "high",
    "warning": "medium",
    "info": "low",
    "debug": "low",
}


def extract_error_pattern(message: str) -> str:
    """
    Strip variable parts from a log message to produce a stable pattern
    suitable for fingerprinting.
    """
    normalized = message.lower().strip()
    normalized = _VARIABLE_RE.sub("<VAR>", normalized)
    # Collapse whitespace
    normalized = re.sub(r"\s+", " ", normalized)
    # Truncate to prevent excessively long keys
    return normalized[:200]


def build_fingerprint(service_id: uuid.UUID, message: str) -> str:
    """
    Return a 16-character hex fingerprint for an (service, error_pattern) pair.
    """
    pattern = extract_error_pattern(message)
    raw = f"{service_id}::{pattern}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def classify_level(level: str) -> tuple[str, bool]:
    """
    Map a log level to (incident_severity, should_create_incident).

    Only ERROR and CRITICAL levels trigger incident creation.
    """
    level = level.lower()
    should_create = level in ("error", "critical")
    severity = LEVEL_TO_SEVERITY.get(level, "medium")
    return severity, should_create
