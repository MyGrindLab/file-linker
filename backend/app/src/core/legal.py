"""Terms of Service versioning and how long upload records are kept.

TERMS_VERSION must match frontend/src/data/legal.js; CI checks the two agree.
Bump it whenever the Terms change: everyone has to accept the new version.
"""

from fastapi import Request

TERMS_VERSION = "2026-12-24"

# Upload records outlive their file by this long, for abuse and legal requests.
AUDIT_RETENTION_DAYS = 90

_USER_AGENT_MAX_LENGTH = 512


def user_agent(request: Request) -> str:
    """The caller's User-Agent, cut to a sane length for storage."""
    return request.headers.get("user-agent", "")[:_USER_AGENT_MAX_LENGTH]
