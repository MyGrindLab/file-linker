"""Smoke tests: the real app (all routers and middleware) starts and serves
its schema.

They catch dependency upgrades (FastAPI, Pydantic, Starlette...) that break
the app as a whole.
The lifespan (Mongo, Redis, scheduler) is not run.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

# main.py mounts "static" relative to the working directory. In the Docker
# image the tests sit next to it in /app; in a checkout it is backend/app.
ROOT = Path(__file__).resolve().parents[1]
APP_DIR = ROOT / "app" if (ROOT / "app" / "main.py").exists() else ROOT


@pytest.fixture(scope="module")
def app() -> Iterator[FastAPI]:
    cwd = os.getcwd()
    os.chdir(APP_DIR)
    try:
        from main import app

        yield app
    finally:
        os.chdir(cwd)


def test_openapi_schema_builds(app: FastAPI) -> None:
    res = TestClient(app).get("/api/openapi.json")
    assert res.status_code == 200
    assert "/api/health/" in res.json()["paths"]


def test_health(app: FastAPI) -> None:
    res = TestClient(app).get("/api/health/")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}
