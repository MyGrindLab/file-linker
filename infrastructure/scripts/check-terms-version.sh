#!/bin/sh
# Fails unless the backend and the frontend declare the same TERMS_VERSION.
#
# The backend records which terms a user accepted; the frontend shows them and
# sends the version back. If the two drift, every consent is recorded against
# the wrong text — so this is part of `make check`.
#
# Run via `make check-terms-version` (inside a throwaway container, repo
# mounted read-only at the working directory). Plain POSIX sh + sed: no toolchain.
set -eu

BACKEND=backend/app/src/core/legal.py
FRONTEND=frontend/src/data/legal.js

# Matches, on one line:
#   TERMS_VERSION = "2026-12-24"                (Python, optional `: Final[str]`)
#   export const TERMS_VERSION = '2026-12-24';  (JS)
PATTERN='^[[:space:]]*(export[[:space:]]+)?((const|let|var)[[:space:]]+)?TERMS_VERSION[^=]*=[[:space:]]*["'"'"']([^"'"'"']+)["'"'"'].*$'

fail() { echo "check-terms-version: $*" >&2; exit 1; }

version_of() {
  [ -f "$1" ] || fail "missing $1 (it must define TERMS_VERSION as a string literal)"
  n=$(sed -nE "s/$PATTERN/\\4/p" "$1" | wc -l | tr -d ' ')
  [ "$n" = 1 ] || fail "expected exactly one TERMS_VERSION string literal in $1, found $n"
  sed -nE "s/$PATTERN/\\4/p" "$1"
}

be=$(version_of "$BACKEND")
fe=$(version_of "$FRONTEND")

[ "$be" = "$fe" ] || fail "TERMS_VERSION mismatch: $BACKEND has '$be', $FRONTEND has '$fe' — bump both together"

echo "check-terms-version: OK ($be)"
