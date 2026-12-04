from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID

from flask import Flask
from flask.testing import FlaskClient
from sqlalchemy import update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from quizapp.container import Container, build_container
from quizapp.infrastructure.db.models import NotificationRow
from tests.conftest import (
    ADMIN_EMAIL,
    ADMIN_PASSWORD,
    DeferredExecutor,
    SynchronousExecutor,
    make_settings,
)

LEARNER_PASSWORD = "Learner-Password-2024"


def _bearer(client: FlaskClient, email: str, password: str) -> dict[str, str]:
    token = client.post("/auth/login", json={"email": email, "password": password}).get_json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _submit_correct(client: FlaskClient, container: Container, quiz_id: str, headers: dict[str, str]) -> str:
    attempt_id = client.post("/attempts", json={"quiz_id": quiz_id}, headers=headers).get_json()["attempt_id"]
    quiz = container.services.get_quiz.execute(UUID(quiz_id))
    answers = [{"question_id": str(q.id), "option_id": str(q.correct_option_id)} for q in quiz.questions]
    response = client.post(f"/attempts/{attempt_id}/submit", json={"answers": answers}, headers=headers)
    assert response.status_code == 200
    return response.get_json()["notification"]["id"]


def test_recover_resends_stale_sending_rows_and_leaves_fresh_ones(
    build_app: Callable[..., tuple[Flask, Container]],
    deferred_executor: DeferredExecutor,
    engine: Engine,
) -> None:
    app, container = build_app(executor=deferred_executor)
    client = app.test_client()
    admin = _bearer(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    quiz_id = client.post(
        "/quizzes",
        json={
            "title": "Recovery",
            "questions": [{"text": "Pick", "options": [{"text": "yes", "is_correct": True}, {"text": "no"}]}],
        },
        headers=admin,
    ).get_json()["id"]
    client.post("/auth/register", json={"email": "outbox@example.com", "password": LEARNER_PASSWORD})
    learner = _bearer(client, "outbox@example.com", LEARNER_PASSWORD)

    stale_id = _submit_correct(client, container, quiz_id, learner)
    fresh_id = _submit_correct(client, container, quiz_id, learner)

    now = datetime.now(UTC)
    with Session(engine) as session, session.begin():
        session.execute(
            update(NotificationRow)
            .where(NotificationRow.id == UUID(stale_id))
            .values(status="sending", locked_at=now - timedelta(hours=1))
        )
        session.execute(
            update(NotificationRow)
            .where(NotificationRow.id == UUID(fresh_id))
            .values(status="sending", locked_at=now)
        )

    recovering = build_container(make_settings(), engine=engine, executor=SynchronousExecutor())
    recovering.notifications.recover()

    with Session(engine) as session:
        assert session.get(NotificationRow, UUID(stale_id)).status == "sent"
        assert session.get(NotificationRow, UUID(fresh_id)).status == "sending"
