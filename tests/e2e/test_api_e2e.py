import json
import os
import urllib.error
import urllib.request
from typing import Any
from uuid import uuid4

import pytest

BASE_URL = os.environ.get("E2E_BASE_URL", "").rstrip("/")
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
LEARNER_PASSWORD = "E2e-Learner-Password-2024"

pytestmark = pytest.mark.skipif(not BASE_URL, reason="set E2E_BASE_URL to run end-to-end tests")


def call(method: str, path: str, body: dict[str, Any] | None = None, token: str | None = None) -> tuple[int, Any]:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(f"{BASE_URL}{path}", data=data, method=method)
    request.add_header("Accept", "application/json")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    if token is not None:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read() or b"null")
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"null")


def login(email: str, password: str) -> str:
    status, payload = call("POST", "/auth/login", {"email": email, "password": password})
    assert status == 200, payload
    return payload["access_token"]


@pytest.fixture(scope="module")
def admin_token() -> str:
    return login(ADMIN_EMAIL, ADMIN_PASSWORD)


@pytest.fixture(scope="module")
def learner_token() -> str:
    email = f"e2e-{uuid4().hex[:12]}@example.com"
    status, payload = call("POST", "/auth/register", {"email": email, "password": LEARNER_PASSWORD})
    assert status == 201, payload
    return login(email, LEARNER_PASSWORD)


@pytest.fixture(scope="module")
def quiz(admin_token: str) -> dict[str, Any]:
    # The first option of every question is correct, so the answer key is known without reading it back.
    body = {
        "title": f"E2E {uuid4().hex[:8]}",
        "questions": [
            {
                "text": "2 + 2?",
                "explanation": "Basic addition",
                "options": [{"text": "4", "is_correct": True}, {"text": "5"}],
            },
            {
                "text": "Capital of France?",
                "explanation": "Paris is the capital",
                "options": [{"text": "Paris", "is_correct": True}, {"text": "Rome"}],
            },
        ],
    }
    status, payload = call("POST", "/quizzes", body, admin_token)
    assert status == 201, payload
    assert "is_correct" not in json.dumps(payload)
    return payload


def test_health_is_ok() -> None:
    status, payload = call("GET", "/health")
    assert status == 200
    assert payload == {"status": "ok"}


def test_learner_sees_quiz_without_answer_key(learner_token: str, quiz: dict[str, Any]) -> None:
    status, listing = call("GET", "/quizzes?page_size=100", token=learner_token)
    assert status == 200
    assert quiz["id"] in [item["id"] for item in listing["items"]]

    status, detail = call("GET", f"/quizzes/{quiz['id']}", token=learner_token)
    assert status == 200
    serialized = json.dumps(detail)
    for field in ("is_correct", "correct_option_id", "explanation"):
        assert field not in serialized


def test_full_attempt_scores_and_history(learner_token: str, quiz: dict[str, Any]) -> None:
    status, started = call("POST", "/attempts", {"quiz_id": quiz["id"]}, learner_token)
    assert status == 201, started
    attempt_id = started["attempt_id"]

    status, _ = call("GET", f"/attempts/{attempt_id}", token=learner_token)
    assert status == 409

    answers = [
        {"question_id": question["id"], "option_id": question["options"][0]["id"]}
        for question in quiz["questions"]
    ]
    status, result = call("POST", f"/attempts/{attempt_id}/submit", {"answers": answers}, learner_token)
    assert status == 200, result
    assert result["score"]["correct"] == 2
    assert result["score"]["percentage"] == 100.0
    assert all(item["is_correct"] for item in result["breakdown"])
    assert result["notification"]["id"]

    status, _ = call("POST", f"/attempts/{attempt_id}/submit", {"answers": answers}, learner_token)
    assert status == 409

    status, fetched = call("GET", f"/attempts/{attempt_id}", token=learner_token)
    assert status == 200
    assert fetched["score"]["correct"] == 2

    status, history = call("GET", "/users/me/attempts", token=learner_token)
    assert status == 200
    assert attempt_id in [item["attempt_id"] for item in history["items"]]

    status, stats = call("GET", "/users/me/stats", token=learner_token)
    assert status == 200
    assert stats["completed"] >= 1
    assert stats["best_percentage"] == 100.0


def test_retake_creates_new_attempt_and_keeps_history(learner_token: str, quiz: dict[str, Any]) -> None:
    _, before = call("GET", "/users/me/attempts?page_size=100", token=learner_token)

    status, started = call("POST", "/attempts", {"quiz_id": quiz["id"]}, learner_token)
    assert status == 201, started

    _, after = call("GET", "/users/me/attempts?page_size=100", token=learner_token)
    assert after["total"] == before["total"] + 1


def test_access_control_is_enforced(learner_token: str, quiz: dict[str, Any]) -> None:
    assert call("GET", "/quizzes")[0] == 401
    assert call("GET", "/quizzes", token="not-a-token")[0] == 401
    assert call("POST", "/quizzes", {"title": "x", "questions": []}, learner_token)[0] == 403
    assert call("GET", f"/quizzes/{uuid4()}", token=learner_token)[0] == 404
    assert call("POST", "/attempts", {"quiz_id": "not-a-uuid"}, learner_token)[0] == 422
