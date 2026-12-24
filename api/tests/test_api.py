"""The API as a client sees it, with a real database behind it."""

import time
from typing import Any
from uuid import uuid4

import jwt
import psycopg
import pytest
from evals.stand_in import StandIn
from fastapi.testclient import TestClient

from rewindroom.app import create_app
from rewindroom.auth import DEMO_PASSWORD
from rewindroom.config import Settings
from tests.models import BrokenModel, EndlessModel

Headers = dict[str, str]


def sign_in(client: TestClient, name: str) -> Headers:
    response = client.post("/v1/sessions", json={"email": f"{name}@demo.example", "password": DEMO_PASSWORD})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


@pytest.fixture
def asha(client: TestClient) -> Headers:
    return sign_in(client, "asha")


@pytest.fixture
def meera(client: TestClient) -> Headers:
    return sign_in(client, "meera")


@pytest.fixture
def run(client: TestClient, asha: Headers) -> str:
    response = client.post("/v1/runs", headers=asha)
    assert response.status_code == 201
    address = f"/v1/runs/{response.json()['id']}"
    # The model of these tests is broken, so the run pauses at once. Its events are 1 "started" and 2 "paused".
    wait_until_paused(client, address, asha)
    return address


def wait_until_paused(client: TestClient, run: str, headers: Headers) -> None:
    for _ in range(100):
        if client.get(run, headers=headers).json()["status"] == "paused":
            return
        time.sleep(0.05)
    pytest.fail("The run did not pause")


def correction(loan_id: str = "LN-0001", version: int = 1, **patch: Any) -> dict[str, Any]:
    return {"loan_id": loan_id, "expected_version": version, "patch": patch or {"outstanding_minor": 1}}


# --- Who may do what -----------------------------------------------------------------------------

PUBLIC = {("get", "/healthz"), ("post", "/v1/sessions")}
# Read from the app itself, so a new route is checked without anybody remembering to add it here.
ROUTES = [
    (method, path)
    for path, methods in create_app(Settings()).openapi()["paths"].items()
    for method in methods
    if (method, path) not in PUBLIC
]
COMMANDS = [(method, path) for method, path in ROUTES if method != "get"]


def test_the_list_of_routes_is_not_empty() -> None:
    assert ("post", "/v1/runs/{run_id}/rewinds") in COMMANDS
    assert len(ROUTES) > len(COMMANDS) >= 5


@pytest.mark.parametrize(("method", "path"), ROUTES)
def test_every_route_needs_a_sign_in(client: TestClient, method: str, path: str) -> None:
    response = client.request(method, path.replace("{run_id}", str(uuid4())))
    assert (response.status_code, response.json()["code"]) == (401, "NOT_SIGNED_IN")


@pytest.mark.parametrize(("method", "path"), COMMANDS)
def test_a_viewer_cannot_use_any_command(
    client: TestClient, asha: Headers, meera: Headers, run: str, method: str, path: str
) -> None:
    address = path.replace("/v1/runs/{run_id}", run)
    response = client.request(method, address, headers=meera, json=correction())
    assert (response.status_code, response.json()["code"]) == (403, "NOT_ALLOWED")
    assert client.get(run, headers=asha).json()["head_seq"] == 2


def test_a_viewer_can_watch(client: TestClient, meera: Headers, run: str) -> None:
    view = client.get(run, headers=meera).json()
    assert len(view["rows"]) == 2_000
    started, paused = client.get(f"{run}/events", headers=meera).json()
    assert (started["type"], started["actor"]["name"]) == ("run_started", "Asha")
    assert (paused["type"], paused["reason"], paused["actor"]) == ("paused", "model_unavailable", None)


def test_a_changed_role_counts_at_once(client: TestClient, settings: Settings) -> None:
    headers = sign_in(client, "kabir")
    url = settings.database_url.get_secret_value()
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("UPDATE users SET role = 'viewer' WHERE name = 'Kabir'")
        try:
            assert client.post("/v1/runs", headers=headers).status_code == 403
        finally:
            conn.execute("UPDATE users SET role = 'operator' WHERE name = 'Kabir'")


# --- Sign-in -------------------------------------------------------------------------------------


def test_a_wrong_password_and_an_unknown_address_get_the_same_answer(client: TestClient) -> None:
    answers = [
        client.post("/v1/sessions", json={"email": email, "password": password})
        for email, password in (("asha@demo.example", "wrong"), ("nobody@demo.example", DEMO_PASSWORD))
    ]
    assert [answer.status_code for answer in answers] == [401, 401]
    assert answers[0].json() == answers[1].json()


def test_me(client: TestClient, meera: Headers) -> None:
    me = client.get("/v1/me", headers=meera).json()
    assert (me["name"], me["role"]) == ("Meera", "viewer")


@pytest.mark.parametrize(
    ("claims", "key"),
    [
        ({"exp": 1}, "right"),
        ({"exp": 4_000_000_000}, "wrong"),
        ({}, "right"),
        ({"exp": 4_000_000_000, "sub": "not-an-id"}, "right"),
        ({"exp": 4_000_000_000, "sub": str(uuid4())}, "right"),
    ],
    ids=["expired", "signed by someone else", "never expires", "broken id", "deleted user"],
)
def test_bad_tokens(client: TestClient, asha: Headers, settings: Settings, claims: dict[str, Any], key: str) -> None:
    user_id = client.get("/v1/me", headers=asha).json()["id"]
    secret = settings.token_secret.get_secret_value() if key == "right" else "another-secret-of-enough-length!"
    token = jwt.encode({"sub": user_id, **claims}, secret, "HS256")
    assert client.get("/v1/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


# --- Corrections and rewinds over HTTP -----------------------------------------------------------


def test_correct_then_rewind(client: TestClient, asha: Headers, run: str) -> None:
    before = client.get(run, headers=asha).json()["rows"]
    corrected = client.post(f"{run}/corrections", headers=asha, json=correction(currency="EUR"))
    assert corrected.status_code == 200
    assert corrected.json()["changes"][0]["after"]["loan"]["currency"] == "EUR"

    request: dict[str, Any] = {"to_seq": 2, "head_seq": 3}
    conflict = client.post(f"{run}/rewinds", headers=asha, json=request)
    assert (conflict.status_code, conflict.json()["code"]) == (409, "REWIND_CONFLICT")
    assert conflict.json()["conflicts"][0]["edited_by"] == "Asha"

    request["resolutions"] = [{"loan_id": "LN-0001", "action": "restore"}]
    assert client.post(f"{run}/rewinds", headers=asha, json=request).status_code == 200
    after = client.get(run, headers=asha).json()["rows"]
    assert [row["loan"] for row in after] == [row["loan"] for row in before]


def test_a_stale_correction_names_who_was_first(client: TestClient, asha: Headers, run: str) -> None:
    client.post(f"{run}/corrections", headers=asha, json=correction())
    kabir = sign_in(client, "kabir")
    response = client.post(f"{run}/corrections", headers=kabir, json=correction(outstanding_minor=2))
    problem = response.json()
    assert (response.status_code, problem["code"], problem["changed_by"]) == (409, "VERSION_CONFLICT", "Asha")
    assert problem["current"]["version"] == 2


@pytest.mark.parametrize(
    "patch",
    [{"currency": "XXX"}, {"borrower": "Someone Else"}, {"status": "merged"}, {"currency": None}, {}],
    ids=["unknown currency", "a field nobody may change", "merging by hand", "only null", "nothing"],
)
def test_corrections_that_make_no_sense(client: TestClient, asha: Headers, run: str, patch: dict[str, Any]) -> None:
    body = {"loan_id": "LN-0001", "expected_version": 1, "patch": patch}
    response = client.post(f"{run}/corrections", headers=asha, json=body)
    assert (response.status_code, response.json()["code"]) == (422, "INVALID_INPUT")
    assert response.json()["fields"][0]["path"].startswith("patch")


def test_things_that_do_not_exist(client: TestClient, asha: Headers, run: str) -> None:
    nowhere = f"/v1/runs/{uuid4()}"
    answers = [
        client.get(nowhere, headers=asha),
        client.get(f"{nowhere}/events", headers=asha),
        client.post(f"{nowhere}/corrections", headers=asha, json=correction()),
        client.post(f"{nowhere}/rewinds", headers=asha, json={"to_seq": 1, "head_seq": 2}),
        client.post(f"{run}/corrections", headers=asha, json=correction("LN-9999")),
    ]
    assert [(answer.status_code, answer.json()["code"]) for answer in answers] == [(404, "NOT_FOUND")] * 5


def test_the_daily_limit_has_its_own_code(settings: Settings) -> None:
    with TestClient(create_app(settings.model_copy(update={"runs_per_day": 1}), model=BrokenModel())) as client:
        headers = sign_in(client, "asha")
        assert client.post("/v1/runs", headers=headers).status_code == 201
        response = client.post("/v1/runs", headers=headers)
    assert (response.status_code, response.json()["code"]) == (429, "QUOTA_EXHAUSTED")


def test_the_ledger_travels_compressed(client: TestClient, asha: Headers, run: str) -> None:
    response = client.get(run, headers=asha)
    assert response.headers["content-encoding"] == "gzip"


# --- Pause and resume over HTTP ------------------------------------------------------------------


def test_pause_and_resume_check_the_state(client: TestClient, asha: Headers, run: str) -> None:
    response = client.post(f"{run}/pause", headers=asha)
    assert (response.status_code, response.json()["code"]) == (409, "RUN_NOT_RUNNING")
    assert client.post(f"{run}/resume", headers=asha).status_code == 202
    wait_until_paused(client, run, asha)
    kinds = [event["type"] for event in client.get(f"{run}/events", headers=asha).json()]
    assert kinds == ["run_started", "paused", "resumed", "paused"]


def test_without_a_model_there_are_no_live_runs(settings: Settings) -> None:
    with TestClient(create_app(settings)) as client:
        response = client.post("/v1/runs", headers=sign_in(client, "asha"))
    assert (response.status_code, response.json()["code"]) == (503, "MODEL_UNAVAILABLE")


def test_a_run_cut_off_by_a_restart_can_go_on(settings: Settings) -> None:
    with TestClient(create_app(settings, model=EndlessModel())) as client:
        headers = sign_in(client, "asha")
        run = f"/v1/runs/{client.post('/v1/runs', headers=headers).json()['id']}"
        assert client.get(run, headers=headers).json()["status"] == "running"
    with TestClient(create_app(settings, model=StandIn())) as client:
        headers = sign_in(client, "asha")
        assert client.get(f"{run}/events?after=1", headers=headers).json()[0]["reason"] == "server_restarted"
        assert client.post(f"{run}/resume", headers=headers).status_code == 202
