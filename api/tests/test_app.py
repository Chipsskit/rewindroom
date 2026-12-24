from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from rewindroom import openapi
from rewindroom.app import create_app
from rewindroom.config import Settings

PAGE = "https://page.example"


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(Settings(allowed_origins=[PAGE])))


def test_health_needs_no_database(client: TestClient) -> None:
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize(("origin", "allowed"), [(PAGE, PAGE), ("https://other.example", None)])
def test_only_our_page_may_call_the_api(client: TestClient, origin: str, allowed: str | None) -> None:
    response = client.get("/healthz", headers={"Origin": origin})
    assert response.headers.get("access-control-allow-origin") == allowed


def test_the_committed_api_description_is_current() -> None:
    committed = Path(__file__).parents[1] / "openapi.json"
    assert committed.read_text(encoding="utf-8") == openapi.render(), "Run `make types` and commit the result."
