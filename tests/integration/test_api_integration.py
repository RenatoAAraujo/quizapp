from collections.abc import Callable
from typing import Any
from uuid import UUID, uuid4

import pytest
from flask import Flask
from flask.testing import FlaskClient

from quizapp.container import Container
from tests.conftest import ADMIN_EMAIL, ADMIN_PASSWORD

ANSWER_KEY_FIELDS = {"is_correct", "correct_option_id", "explanation"}
EXPLANATIONS = ["Basic addition", "Paris is the capital"]
PASSWORD = "Learner-Password-2024"
QUIZ_BODY: dict[str, Any] = {
    "title": "Python basics",
    "questions": [
        {
            "text": "2 + 2?",
            "explanation": "Basic addition",
            "options": [{"text": "3"}, {"text": "4", "is_correct": True}],
        },
        {
            "text": "Capital of France?",
            "explanation": "Paris is the capital",
            "options": [{"text": "Paris", "is_correct": True}, {"text": "Rome"}],
        },
    ],
}


def _walk_keys(value: Any) -> set[str]:
    if isinstance(value, dict):
        found = set(value)
        for child in value.values():
            found |= _walk_keys(child)
        return found
    if isinstance(value, list):
        return set().union(*(_walk_keys(child) for child in value)) if value else set()
    return set()


def assert_no_answer_key(response_json: Any) -> None:
    assert not (_walk_keys(response_json) & ANSWER_KEY_FIELDS)
    serialized = str(response_json)
    for explanation in EXPLANATIONS:
        assert explanation not in serialized


def _login(client: FlaskClient, email: str, password: str) -> dict[str, str]:
    response = client.post("/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.get_json()
    return {"Authorization": f"Bearer {response.get_json()['access_token']}"}


def _register(client: FlaskClient, email: str) -> dict[str, str]:
    response = client.post("/auth/register", json={"email": email, "password": PASSWORD})
    assert response.status_code == 201, response.get_json()
    return _login(client, email, PASSWORD)


def _correct_answers(container: Container, quiz_id: str) -> list[dict[str, str]]:
    quiz = container.services.get_quiz.execute(UUID(quiz_id))
    return [{"question_id": str(q.id), "option_id": str(q.correct_option_id)} for q in quiz.questions]


def _wrong_answers(container: Container, quiz_id: str) -> list[dict[str, str]]:
    quiz = container.services.get_quiz.execute(UUID(quiz_id))
    return [
        {"question_id": str(q.id), "option_id": str(next(o.id for o in q.options if not o.is_correct))}
        for q in quiz.questions
    ]


@pytest.fixture
def api(build_app: Callable[..., tuple[Flask, Container]]) -> tuple[FlaskClient, Container]:
    app, container = build_app()
    return app.test_client(), container


def _create_quiz(client: FlaskClient) -> str:
    admin = _login(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    response = client.post("/quizzes", json=QUIZ_BODY, headers=admin)
    assert response.status_code == 201
    return response.get_json()["id"]


@pytest.fixture
def quiz_id(api: tuple[FlaskClient, Container]) -> str:
    client, _ = api
    return _create_quiz(client)


def test_answer_key_never_leaks_before_or_during_attempt(api: tuple[FlaskClient, Container], quiz_id: str) -> None:
    client, _ = api
    headers = _register(client, "leak@example.com")

    listing = client.get("/quizzes", headers=headers)
    detail = client.get(f"/quizzes/{quiz_id}", headers=headers)
    assert_no_answer_key(listing.get_json())
    assert_no_answer_key(detail.get_json())

    started = client.post("/attempts", json={"quiz_id": quiz_id}, headers=headers)
    assert started.status_code == 201
    attempt_id = started.get_json()["attempt_id"]
    assert_no_answer_key(started.get_json())

    during = client.get(f"/attempts/{attempt_id}", headers=headers)
    assert during.status_code == 409
    assert_no_answer_key(during.get_json())


def test_missing_token_returns_401(api: tuple[FlaskClient, Container]) -> None:
    client, _ = api
    assert client.get("/quizzes").status_code == 401


def test_non_admin_cannot_create_quiz_returns_403(api: tuple[FlaskClient, Container]) -> None:
    client, _ = api
    headers = _register(client, "learner@example.com")
    assert client.post("/quizzes", json=QUIZ_BODY, headers=headers).status_code == 403


def test_unknown_quiz_and_attempt_return_404(api: tuple[FlaskClient, Container]) -> None:
    client, _ = api
    headers = _register(client, "missing@example.com")
    assert client.get(f"/quizzes/{uuid4()}", headers=headers).status_code == 404
    assert client.get(f"/attempts/{uuid4()}", headers=headers).status_code == 404


def test_other_users_attempt_returns_404(api: tuple[FlaskClient, Container], quiz_id: str) -> None:
    client, _ = api
    owner = _register(client, "owner@example.com")
    intruder = _register(client, "intruder@example.com")
    attempt_id = client.post("/attempts", json={"quiz_id": quiz_id}, headers=owner).get_json()["attempt_id"]
    assert client.get(f"/attempts/{attempt_id}", headers=intruder).status_code == 404
    assert client.post(
        f"/attempts/{attempt_id}/submit", json={"answers": []}, headers=intruder
    ).status_code == 404


def test_conflict_on_duplicate_email_and_double_submit(
    api: tuple[FlaskClient, Container], quiz_id: str
) -> None:
    client, container = api
    headers = _register(client, "twice@example.com")
    dup = client.post("/auth/register", json={"email": "twice@example.com", "password": PASSWORD})
    assert dup.status_code == 409

    attempt_id = client.post("/attempts", json={"quiz_id": quiz_id}, headers=headers).get_json()["attempt_id"]
    body = {"answers": _correct_answers(container, quiz_id)}
    assert client.post(f"/attempts/{attempt_id}/submit", json=body, headers=headers).status_code == 200
    assert client.post(f"/attempts/{attempt_id}/submit", json=body, headers=headers).status_code == 409


def test_validation_errors_return_422(api: tuple[FlaskClient, Container], quiz_id: str) -> None:
    client, _ = api
    headers = _register(client, "invalid@example.com")

    assert client.post("/auth/register", json={"email": "not-an-email", "password": PASSWORD}).status_code == 422
    assert client.get("/users/me/attempts?page_size=500", headers=headers).status_code == 422

    attempt_id = client.post("/attempts", json={"quiz_id": quiz_id}, headers=headers).get_json()["attempt_id"]
    bad_option = {"answers": [{"question_id": str(uuid4()), "option_id": str(uuid4())}]}
    assert client.post(f"/attempts/{attempt_id}/submit", json=bad_option, headers=headers).status_code == 422


def test_login_rate_limit_returns_429(build_app: Callable[..., tuple[Flask, Container]]) -> None:
    app, _ = build_app(auth_rate_limit_per_minute=2)
    client = app.test_client()
    statuses = [
        client.post("/auth/login", json={"email": ADMIN_EMAIL, "password": "wrong-password-value"}).status_code
        for _ in range(3)
    ]
    assert statuses == [401, 401, 429]
    limited = client.post("/auth/login", json={"email": ADMIN_EMAIL, "password": "wrong-password-value"})
    assert limited.headers["Retry-After"]


def test_retake_keeps_history(api: tuple[FlaskClient, Container], quiz_id: str) -> None:
    client, container = api
    headers = _register(client, "retake@example.com")
    for _ in range(2):
        attempt_id = client.post("/attempts", json={"quiz_id": quiz_id}, headers=headers).get_json()["attempt_id"]
        body = {"answers": _wrong_answers(container, quiz_id)}
        assert client.post(f"/attempts/{attempt_id}/submit", json=body, headers=headers).status_code == 200

    history = client.get("/users/me/attempts", headers=headers).get_json()
    assert history["total"] == 2
    assert all(item["status"] == "completed" for item in history["items"])
    stats = client.get("/users/me/stats", headers=headers).get_json()
    assert stats["completed"] == 2
    assert stats["best_percentage"] == 0


def test_submit_succeeds_when_email_fails(build_app: Callable[..., tuple[Flask, Container]]) -> None:
    app, container = build_app(mock_email_fail=True, outbox_max_attempts=1)
    client = app.test_client()
    quiz_id = _create_quiz(client)
    headers = _register(client, "mailfail@example.com")
    attempt_id = client.post("/attempts", json={"quiz_id": quiz_id}, headers=headers).get_json()["attempt_id"]

    response = client.post(
        f"/attempts/{attempt_id}/submit",
        json={"answers": _correct_answers(container, quiz_id)},
        headers=headers,
    )
    assert response.status_code == 200
    assert response.get_json()["score"]["correct"] == 2
