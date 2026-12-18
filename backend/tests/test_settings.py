"""Outside DEBUG the app must not start on default or missing secrets."""

from typing import Any

import pytest
from pydantic import ValidationError

from src.core.settings import Settings

GOOD: dict[str, Any] = {
    "DEBUG": False,
    "JWT_SECRET": "x" * 32,
    "STORAGE_USER": "app",
    "STORAGE_PASS": "s3cret",
    "STRIPE_WEBHOOK_SECRET": "whsec_1",
}


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in GOOD:
        monkeypatch.delenv(name, raising=False)


def test_real_secrets_are_accepted() -> None:
    assert Settings(**GOOD).JWT_SECRET == GOOD["JWT_SECRET"]


@pytest.mark.parametrize("name", [n for n in GOOD if n != "DEBUG"])
def test_missing_secret_stops_startup(name: str) -> None:
    values = {k: v for k, v in GOOD.items() if k != name}
    with pytest.raises(ValidationError, match=f"{name} is not set"):
        Settings(**values)


def test_short_jwt_secret_stops_startup_without_printing_it() -> None:
    with pytest.raises(ValidationError, match="at least 16 characters") as error:
        Settings(**{**GOOD, "JWT_SECRET": "tooshort"})
    assert "tooshort" not in str(error.value)


def test_debug_allows_defaults() -> None:
    assert Settings(DEBUG=True).DEBUG
