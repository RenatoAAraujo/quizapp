from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from quizapp.application.errors import NotFoundError
from quizapp.application.use_cases import (
    CreateQuiz,
    GetStats,
    ListHistory,
    RegisterUser,
    StartAttempt,
    SubmitAttempt,
)
from quizapp.domain.attempt import AttemptStatus
from quizapp.domain.entities import Answer, Option, Question, Quiz
from quizapp.domain.errors import AttemptAlreadyCompletedError
from quizapp.domain.notification import NotificationStatus
from quizapp.domain.user import Role, User
from quizapp.infrastructure.db.engine import create_db_engine, make_session_factory
from quizapp.infrastructure.db.models import (
    AttemptAnswerRow,
    AttemptRow,
    Base,
    NotificationRow,
    OptionRow,
    QuestionRow,
    QuizRow,
    UserRow,
)
from quizapp.infrastructure.db.unit_of_work import SqlAlchemyUnitOfWork
from quizapp.infrastructure.security import Argon2PasswordHasher, SystemClock


class FailingDispatcher:
    def __init__(self) -> None:
        self.enqueued: list = []

    def enqueue(self, notification_id) -> None:
        self.enqueued.append(notification_id)
        raise ConnectionError("queue unavailable")


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    engine = create_db_engine(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def uow_factory(engine: Engine):
    session_factory = make_session_factory(engine)

    def factory() -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(session_factory)

    return factory


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    with make_session_factory(engine)() as session:
        yield session


def _quiz() -> Quiz:
    questions = tuple(
        Question(
            id=uuid4(),
            text=f"question {index}",
            explanation=f"because {index}",
            options=(
                Option(id=uuid4(), text="right", is_correct=True),
                Option(id=uuid4(), text="wrong a"),
                Option(id=uuid4(), text="wrong b"),
            ),
        )
        for index in range(2)
    )
    return Quiz(id=uuid4(), title="Sample", questions=questions)


def _raw_quiz_row(correct_flags: list[bool]) -> QuizRow:
    question_id = uuid4()
    return QuizRow(
        id=uuid4(),
        title="Raw",
        questions=[
            QuestionRow(
                id=question_id,
                position=0,
                text="q",
                options=[
                    OptionRow(id=uuid4(), position=i, text=f"o{i}", is_correct=flag)
                    for i, flag in enumerate(correct_flags)
                ],
            )
        ],
    )


def test_partial_index_rejects_two_correct_options(session: Session) -> None:
    session.add(_raw_quiz_row([True, True, False]))
    with pytest.raises(IntegrityError):
        session.commit()


def test_partial_index_allows_one_correct_and_many_wrong(session: Session) -> None:
    session.add(_raw_quiz_row([False, True, False, False]))
    session.commit()


def test_composite_key_rejects_second_answer_for_same_question(session: Session) -> None:
    quiz = _raw_quiz_row([True, False])
    user = UserRow(id=uuid4(), email="a@example.com", password_hash="x", role="user")
    attempt = AttemptRow(
        id=uuid4(),
        user_id=user.id,
        quiz_id=quiz.id,
        started_at=datetime(2024, 1, 1, tzinfo=UTC),
        status="in_progress",
    )
    option_ids = [option.id for option in quiz.questions[0].options]
    question_id = quiz.questions[0].id
    session.add_all([quiz, user])
    session.flush()
    session.add(attempt)
    session.flush()
    session.add_all(
        [
            AttemptAnswerRow(attempt_id=attempt.id, question_id=question_id, option_id=option_ids[0]),
            AttemptAnswerRow(attempt_id=attempt.id, question_id=question_id, option_id=option_ids[1]),
        ]
    )
    with pytest.raises(IntegrityError):
        session.commit()


def test_quiz_roundtrip_preserves_order_and_explanations(uow_factory) -> None:
    quiz = _quiz()
    with uow_factory() as uow:
        uow.quizzes.add(quiz)
        uow.commit()
    with uow_factory() as uow:
        assert uow.quizzes.get(quiz.id) == quiz


def test_unit_of_work_rolls_back_without_commit(uow_factory) -> None:
    user = User(id=uuid4(), email="ghost@example.com", password_hash="h")
    with pytest.raises(RuntimeError), uow_factory() as uow:
        uow.users.add(user)
        raise RuntimeError("boom")
    with uow_factory() as uow:
        assert uow.users.get_by_email("ghost@example.com") is None


def _register(uow_factory, hasher, email: str) -> User:
    return RegisterUser(uow_factory, hasher).execute(email, "correct-horse-1")


def test_submit_flow_persists_outbox_row_even_when_dispatcher_fails(uow_factory, session) -> None:
    hasher = Argon2PasswordHasher()
    clock = SystemClock()
    dispatcher = FailingDispatcher()
    quiz = _quiz()
    admin = User(id=uuid4(), email="admin@example.com", password_hash="h", role=Role.ADMIN)
    CreateQuiz(uow_factory).execute(admin, quiz)
    user = _register(uow_factory, hasher, "ada@example.com")

    attempt, _ = StartAttempt(uow_factory, clock).execute(user.id, quiz.id)
    answers = [Answer(question_id=q.id, option_id=q.correct_option_id) for q in quiz.questions]
    result = SubmitAttempt(uow_factory, dispatcher, clock).execute(user.id, attempt.id, answers)

    assert result.attempt.status is AttemptStatus.COMPLETED
    assert result.attempt.score is not None
    assert result.attempt.score.percentage == 100.0
    assert result.notification_status is NotificationStatus.PENDING
    assert len(dispatcher.enqueued) == 1

    session.expire_all()
    notification = session.get(NotificationRow, result.notification_id)
    assert notification is not None
    assert notification.status == NotificationStatus.PENDING.value

    stats = GetStats(uow_factory).execute(user.id)
    assert stats.completed == 1
    assert stats.best_percentage == 100.0
    history = ListHistory(uow_factory).execute(user.id, 1, 10)
    assert [item.id for item in history.items] == [attempt.id]


def test_second_submit_and_other_users_attempt_are_rejected(uow_factory) -> None:
    hasher = Argon2PasswordHasher()
    clock = SystemClock()
    dispatcher = FailingDispatcher()
    quiz = _quiz()
    admin = User(id=uuid4(), email="admin@example.com", password_hash="h", role=Role.ADMIN)
    CreateQuiz(uow_factory).execute(admin, quiz)
    owner = _register(uow_factory, hasher, "owner@example.com")
    other = _register(uow_factory, hasher, "other@example.com")

    attempt, _ = StartAttempt(uow_factory, clock).execute(owner.id, quiz.id)
    answers = [Answer(question.id, question.correct_option_id) for question in quiz.questions]
    submit = SubmitAttempt(uow_factory, dispatcher, clock)

    with pytest.raises(NotFoundError):
        submit.execute(other.id, attempt.id, answers)

    submit.execute(owner.id, attempt.id, answers)
    with pytest.raises(AttemptAlreadyCompletedError):
        submit.execute(owner.id, attempt.id, answers)
