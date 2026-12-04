from collections.abc import Callable
from datetime import datetime
from types import TracebackType
from typing import Protocol, Self
from uuid import UUID

from quizapp.application.models import UserStats
from quizapp.domain.attempt import Attempt
from quizapp.domain.entities import Quiz
from quizapp.domain.notification import Notification
from quizapp.domain.user import User


class UserRepository(Protocol):
    def get_by_id(self, user_id: UUID) -> User | None: ...
    def get_by_email(self, email: str) -> User | None: ...
    def add(self, user: User) -> None: ...


class QuizRepository(Protocol):
    def get(self, quiz_id: UUID) -> Quiz | None: ...
    def list_page(self, page: int, page_size: int) -> tuple[list[Quiz], int]: ...
    def add(self, quiz: Quiz) -> None: ...


class AttemptRepository(Protocol):
    def get(self, attempt_id: UUID, user_id: UUID) -> Attempt | None: ...
    def get_for_update(self, attempt_id: UUID, user_id: UUID) -> Attempt | None: ...
    def add(self, attempt: Attempt) -> None: ...
    def save(self, attempt: Attempt) -> None: ...
    def list_for_user(self, user_id: UUID, page: int, page_size: int) -> tuple[list[Attempt], int]: ...
    def stats_for_user(self, user_id: UUID) -> UserStats: ...


class NotificationOutbox(Protocol):
    def add(self, notification: Notification) -> None: ...


class UnitOfWork(Protocol):
    users: UserRepository
    quizzes: QuizRepository
    attempts: AttemptRepository
    notifications: NotificationOutbox

    def __enter__(self) -> Self: ...
    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...
    def commit(self) -> None: ...


class PasswordHasher(Protocol):
    def hash(self, password: str) -> str: ...
    def verify(self, password: str, password_hash: str) -> bool: ...


class TokenIssuer(Protocol):
    def issue(self, user: User) -> str: ...


class NotificationDispatcher(Protocol):
    def enqueue(self, notification_id: UUID) -> None: ...


class Clock(Protocol):
    def now(self) -> datetime: ...


UnitOfWorkFactory = Callable[[], UnitOfWork]
