from types import TracebackType
from typing import Self

from sqlalchemy.orm import Session, sessionmaker

from quizapp.infrastructure.db.repositories import (
    SqlAttemptRepository,
    SqlNotificationOutbox,
    SqlQuizRepository,
    SqlUserRepository,
)


class SqlAlchemyUnitOfWork:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory
        self._session: Session | None = None
        self.users: SqlUserRepository
        self.quizzes: SqlQuizRepository
        self.attempts: SqlAttemptRepository
        self.notifications: SqlNotificationOutbox

    def __enter__(self) -> Self:
        session = self._session_factory()
        self._session = session
        self.users = SqlUserRepository(session)
        self.quizzes = SqlQuizRepository(session)
        self.attempts = SqlAttemptRepository(session)
        self.notifications = SqlNotificationOutbox(session)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if self._session is None:
            return
        try:
            self._session.rollback()
        finally:
            self._session.close()
            self._session = None

    def commit(self) -> None:
        if self._session is None:
            raise RuntimeError("unit of work is not active")
        self._session.commit()
