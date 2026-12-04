import logging
from collections.abc import Sequence
from uuid import UUID, uuid4

from quizapp.application.errors import (
    ConflictError,
    ForbiddenError,
    InvalidCredentialsError,
    InvalidPageError,
    NotFoundError,
)
from quizapp.application.models import Page, SubmitResult, UserStats
from quizapp.application.ports import (
    Clock,
    NotificationDispatcher,
    PasswordHasher,
    TokenIssuer,
    UnitOfWorkFactory,
)
from quizapp.domain.attempt import Attempt
from quizapp.domain.entities import Answer, Quiz
from quizapp.domain.errors import AttemptAlreadyCompletedError
from quizapp.domain.notification import Notification, NotificationStatus
from quizapp.domain.scoring import performance_message, pure_score
from quizapp.domain.user import User

MAX_PAGE_SIZE = 100

logger = logging.getLogger(__name__)


def _validate_page(page: int, page_size: int) -> None:
    if page < 1 or not 1 <= page_size <= MAX_PAGE_SIZE:
        raise InvalidPageError(f"page must be >= 1 and page_size must be between 1 and {MAX_PAGE_SIZE}")


def _normalize_email(email: str) -> str:
    return email.strip().lower()


class RegisterUser:
    def __init__(self, uow_factory: UnitOfWorkFactory, hasher: PasswordHasher) -> None:
        self._uow_factory = uow_factory
        self._hasher = hasher

    def execute(self, email: str, password: str) -> User:
        normalized = _normalize_email(email)
        with self._uow_factory() as uow:
            if uow.users.get_by_email(normalized) is not None:
                raise ConflictError("email is already registered")
            user = User(id=uuid4(), email=normalized, password_hash=self._hasher.hash(password))
            uow.users.add(user)
            uow.commit()
        return user


class LoginUser:
    def __init__(self, uow_factory: UnitOfWorkFactory, hasher: PasswordHasher, tokens: TokenIssuer) -> None:
        self._uow_factory = uow_factory
        self._hasher = hasher
        self._tokens = tokens

    def execute(self, email: str, password: str) -> str:
        with self._uow_factory() as uow:
            user = uow.users.get_by_email(_normalize_email(email))
        if user is None or not self._hasher.verify(password, user.password_hash):
            raise InvalidCredentialsError("invalid email or password")
        return self._tokens.issue(user)


class ListQuizzes:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def execute(self, page: int, page_size: int) -> Page[Quiz]:
        _validate_page(page, page_size)
        with self._uow_factory() as uow:
            items, total = uow.quizzes.list_page(page, page_size)
        return Page(items=items, page=page, page_size=page_size, total=total)


class GetQuiz:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def execute(self, quiz_id: UUID) -> Quiz:
        with self._uow_factory() as uow:
            quiz = uow.quizzes.get(quiz_id)
        if quiz is None:
            raise NotFoundError("quiz not found")
        return quiz


class CreateQuiz:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def execute(self, actor: User, quiz: Quiz) -> Quiz:
        if not actor.is_admin:
            raise ForbiddenError("only admins can create quizzes")
        with self._uow_factory() as uow:
            uow.quizzes.add(quiz)
            uow.commit()
        return quiz


class StartAttempt:
    def __init__(self, uow_factory: UnitOfWorkFactory, clock: Clock) -> None:
        self._uow_factory = uow_factory
        self._clock = clock

    def execute(self, user_id: UUID, quiz_id: UUID) -> tuple[Attempt, Quiz]:
        with self._uow_factory() as uow:
            quiz = uow.quizzes.get(quiz_id)
            if quiz is None:
                raise NotFoundError("quiz not found")
            attempt = Attempt(id=uuid4(), user_id=user_id, quiz_id=quiz_id, started_at=self._clock.now())
            uow.attempts.add(attempt)
            uow.commit()
        return attempt, quiz


class SubmitAttempt:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        dispatcher: NotificationDispatcher,
        clock: Clock,
    ) -> None:
        self._uow_factory = uow_factory
        self._dispatcher = dispatcher
        self._clock = clock

    def execute(self, user_id: UUID, attempt_id: UUID, answers: Sequence[Answer]) -> SubmitResult:
        with self._uow_factory() as uow:
            attempt = uow.attempts.get_for_update(attempt_id, user_id)
            if attempt is None:
                raise NotFoundError("attempt not found")
            if attempt.is_completed:
                raise AttemptAlreadyCompletedError("attempt is already completed")
            quiz = uow.quizzes.get(attempt.quiz_id)
            if quiz is None:
                raise NotFoundError("quiz not found")
            now = self._clock.now()
            score = pure_score(quiz, answers)
            completed = attempt.complete(answers, score, now)
            notification = Notification(id=uuid4(), attempt_id=attempt.id, user_id=user_id, created_at=now)
            uow.attempts.save(completed)
            uow.notifications.add(notification)
            uow.commit()

        try:
            self._dispatcher.enqueue(notification.id)
        except Exception:
            logger.exception("Failed to enqueue notification %s; the recovery sweep will pick it up", notification.id)

        return SubmitResult(
            attempt=completed,
            quiz=quiz,
            message=performance_message(score.percentage),
            notification_id=notification.id,
            notification_status=NotificationStatus.PENDING,
        )


class GetAttempt:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def execute(self, user_id: UUID, attempt_id: UUID) -> tuple[Attempt, Quiz]:
        with self._uow_factory() as uow:
            attempt = uow.attempts.get(attempt_id, user_id)
            if attempt is None:
                raise NotFoundError("attempt not found")
            if not attempt.is_completed:
                raise ConflictError("attempt is not completed yet")
            quiz = uow.quizzes.get(attempt.quiz_id)
            if quiz is None:
                raise NotFoundError("quiz not found")
        return attempt, quiz


class ListHistory:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def execute(self, user_id: UUID, page: int, page_size: int) -> Page[Attempt]:
        _validate_page(page, page_size)
        with self._uow_factory() as uow:
            items, total = uow.attempts.list_for_user(user_id, page, page_size)
        return Page(items=items, page=page, page_size=page_size, total=total)


class GetStats:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def execute(self, user_id: UUID) -> UserStats:
        with self._uow_factory() as uow:
            return uow.attempts.stats_for_user(user_id)
