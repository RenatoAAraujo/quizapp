from collections.abc import Sequence
from datetime import UTC, datetime
from types import TracebackType
from typing import Self
from uuid import UUID, uuid4

import pytest

from quizapp.application.errors import (
    ConflictError,
    ForbiddenError,
    InvalidCredentialsError,
    NotFoundError,
)
from quizapp.application.models import UserStats
from quizapp.application.use_cases import (
    CreateQuiz,
    LoginUser,
    RegisterUser,
    SubmitAttempt,
)
from quizapp.domain.attempt import Attempt, AttemptStatus
from quizapp.domain.entities import Answer, Option, Question, Quiz
from quizapp.domain.errors import AttemptAlreadyCompletedError, InvalidAnswerError
from quizapp.domain.notification import Notification, NotificationStatus
from quizapp.domain.user import Role, User

NOW = datetime(2025, 1, 1, tzinfo=UTC)
STAGED_NAMES = ("users", "quizzes", "attempts", "notifications")


class FakeStore:
    def __init__(self) -> None:
        self.users: dict[UUID, User] = {}
        self.quizzes: dict[UUID, Quiz] = {}
        self.attempts: dict[UUID, Attempt] = {}
        self.notifications: dict[UUID, Notification] = {}
        self.events: list[str] = []


class FakeUsers:
    def __init__(self, data: dict[UUID, User]) -> None:
        self._data = data

    def get_by_id(self, user_id: UUID) -> User | None:
        return self._data.get(user_id)

    def get_by_email(self, email: str) -> User | None:
        return next((user for user in self._data.values() if user.email == email), None)

    def add(self, user: User) -> None:
        self._data[user.id] = user


class FakeQuizzes:
    def __init__(self, data: dict[UUID, Quiz]) -> None:
        self._data = data

    def get(self, quiz_id: UUID) -> Quiz | None:
        return self._data.get(quiz_id)

    def list_page(self, page: int, page_size: int) -> tuple[list[Quiz], int]:
        items = list(self._data.values())
        start = (page - 1) * page_size
        return items[start : start + page_size], len(items)

    def add(self, quiz: Quiz) -> None:
        self._data[quiz.id] = quiz


class FakeAttempts:
    def __init__(self, data: dict[UUID, Attempt]) -> None:
        self._data = data

    def get_for_update(self, attempt_id: UUID, user_id: UUID) -> Attempt | None:
        attempt = self._data.get(attempt_id)
        if attempt is None or attempt.user_id != user_id:
            return None
        return attempt

    def add(self, attempt: Attempt) -> None:
        self._data[attempt.id] = attempt

    def save(self, attempt: Attempt) -> None:
        self._data[attempt.id] = attempt

    def list_for_user(self, user_id: UUID, page: int, page_size: int) -> tuple[list[Attempt], int]:
        items = [a for a in self._data.values() if a.user_id == user_id]
        start = (page - 1) * page_size
        return items[start : start + page_size], len(items)

    def stats_for_user(self, user_id: UUID) -> UserStats:
        done = [a for a in self._data.values() if a.user_id == user_id and a.is_completed]
        percentages = [a.score.percentage for a in done if a.score is not None]
        return UserStats(
            completed=len(done),
            average_percentage=sum(percentages) / len(percentages) if percentages else 0.0,
            best_percentage=max(percentages, default=0.0),
        )


class FakeNotifications:
    def __init__(self, data: dict[UUID, Notification]) -> None:
        self._data = data

    def add(self, notification: Notification) -> None:
        self._data[notification.id] = notification


class FakeUnitOfWork:
    """Stages copies of the store; merges on commit, discards on exit (rollback)."""

    def __init__(self, store: FakeStore) -> None:
        self._store = store

    def __enter__(self) -> Self:
        staged = {name: dict(getattr(self._store, name)) for name in STAGED_NAMES}
        self.users = FakeUsers(staged["users"])
        self.quizzes = FakeQuizzes(staged["quizzes"])
        self.attempts = FakeAttempts(staged["attempts"])
        self.notifications = FakeNotifications(staged["notifications"])
        self._staged = staged
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._staged = {}

    def commit(self) -> None:
        for name in STAGED_NAMES:
            target = getattr(self._store, name)
            target.clear()
            target.update(self._staged[name])
        self._store.events.append("commit")


class FakeDispatcher:
    def __init__(self, store: FakeStore, fail: bool = False) -> None:
        self._store = store
        self._fail = fail
        self.enqueued: list[UUID] = []

    def enqueue(self, notification_id: UUID) -> None:
        self._store.events.append("enqueue")
        if self._fail:
            raise RuntimeError("broker unavailable")
        self.enqueued.append(notification_id)


class FakeHasher:
    def hash(self, password: str) -> str:
        return f"hashed:{password}"

    def verify(self, password: str, password_hash: str) -> bool:
        return password_hash == f"hashed:{password}"


class FakeTokens:
    def issue(self, user: User) -> str:
        return f"token-for-{user.id}"


class FixedClock:
    def now(self) -> datetime:
        return NOW


@pytest.fixture
def store() -> FakeStore:
    return FakeStore()


@pytest.fixture
def uow_factory(store: FakeStore):
    return lambda: FakeUnitOfWork(store)


@pytest.fixture
def quiz_fixture(store: FakeStore):
    correct = Option(uuid4(), "right", is_correct=True)
    wrong = Option(uuid4(), "wrong")
    question = Question(uuid4(), "Q1?", (correct, wrong))
    quiz = Quiz(uuid4(), "Sample", (question,))
    store.quizzes[quiz.id] = quiz
    return quiz, question, correct, wrong


@pytest.fixture
def started_attempt(store: FakeStore, quiz_fixture):
    quiz, *_ = quiz_fixture
    user_id = uuid4()
    attempt = Attempt(id=uuid4(), user_id=user_id, quiz_id=quiz.id, started_at=NOW)
    store.attempts[attempt.id] = attempt
    return attempt


def _submit(uow_factory, dispatcher, attempt: Attempt, answers: Sequence[Answer]):
    use_case = SubmitAttempt(uow_factory, dispatcher, FixedClock())
    return use_case.execute(attempt.user_id, attempt.id, answers)


def test_submit_commits_before_enqueue_and_scores(store, uow_factory, quiz_fixture, started_attempt):
    _, question, correct, _ = quiz_fixture
    dispatcher = FakeDispatcher(store)

    result = _submit(uow_factory, dispatcher, started_attempt, [Answer(question.id, correct.id)])

    assert result.attempt.status is AttemptStatus.COMPLETED
    assert result.attempt.score is not None and result.attempt.score.percentage == 100.0
    assert result.message == "Excellent"
    assert result.notification_status is NotificationStatus.PENDING
    assert store.events == ["commit", "enqueue"]
    assert dispatcher.enqueued == [result.notification_id]
    assert store.notifications[result.notification_id].status is NotificationStatus.PENDING


def test_double_submission_is_rejected_and_adds_no_notification(store, uow_factory, quiz_fixture, started_attempt):
    _, question, correct, _ = quiz_fixture
    dispatcher = FakeDispatcher(store)
    answers = [Answer(question.id, correct.id)]
    _submit(uow_factory, dispatcher, started_attempt, answers)

    with pytest.raises(AttemptAlreadyCompletedError):
        _submit(uow_factory, dispatcher, started_attempt, answers)

    assert len(store.notifications) == 1
    assert len(dispatcher.enqueued) == 1


def test_other_users_attempt_is_not_found_and_unchanged(store, uow_factory, quiz_fixture, started_attempt):
    _, question, correct, _ = quiz_fixture
    dispatcher = FakeDispatcher(store)
    intruder_id = uuid4()

    with pytest.raises(NotFoundError):
        SubmitAttempt(uow_factory, dispatcher, FixedClock()).execute(
            intruder_id, started_attempt.id, [Answer(question.id, correct.id)]
        )

    assert store.attempts[started_attempt.id].status is AttemptStatus.IN_PROGRESS
    assert store.notifications == {}
    assert dispatcher.enqueued == []


def test_invalid_option_rolls_back_without_notification(store, uow_factory, quiz_fixture, started_attempt):
    _, question, _, _ = quiz_fixture
    dispatcher = FakeDispatcher(store)

    with pytest.raises(InvalidAnswerError):
        _submit(uow_factory, dispatcher, started_attempt, [Answer(question.id, uuid4())])

    assert store.attempts[started_attempt.id].status is AttemptStatus.IN_PROGRESS
    assert store.notifications == {}
    assert dispatcher.enqueued == []
    assert "commit" not in store.events


def test_dispatcher_failure_still_succeeds_with_pending_notification(
    store, uow_factory, quiz_fixture, started_attempt
):
    _, question, correct, _ = quiz_fixture
    dispatcher = FakeDispatcher(store, fail=True)

    result = _submit(uow_factory, dispatcher, started_attempt, [Answer(question.id, correct.id)])

    assert result.attempt.is_completed
    assert store.notifications[result.notification_id].status is NotificationStatus.PENDING
    assert store.events == ["commit", "enqueue"]


def test_register_normalizes_email_and_rejects_duplicates(store, uow_factory):
    register = RegisterUser(uow_factory, FakeHasher())

    user = register.execute("  Ana@Example.COM ", "secret123")

    assert user.email == "ana@example.com"
    assert store.users[user.id].password_hash == "hashed:secret123"
    with pytest.raises(ConflictError):
        register.execute("ana@example.com", "other123")


def test_login_rejects_wrong_password(store, uow_factory):
    RegisterUser(uow_factory, FakeHasher()).execute("ana@example.com", "secret123")
    login = LoginUser(uow_factory, FakeHasher(), FakeTokens())

    assert login.execute("ana@example.com", "secret123").startswith("token-for-")
    with pytest.raises(InvalidCredentialsError):
        login.execute("ana@example.com", "wrong-pass")


def test_non_admin_cannot_create_quiz(store, uow_factory, quiz_fixture):
    quiz, *_ = quiz_fixture
    member = User(id=uuid4(), email="m@example.com", password_hash="x", role=Role.USER)

    with pytest.raises(ForbiddenError):
        CreateQuiz(uow_factory).execute(member, quiz)
