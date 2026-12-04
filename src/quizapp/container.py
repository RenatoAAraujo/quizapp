from concurrent.futures import Executor, ThreadPoolExecutor
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from sqlalchemy.engine import Engine

from quizapp.application.use_cases import (
    CreateQuiz,
    GetAttempt,
    GetQuiz,
    GetStats,
    ListHistory,
    ListQuizzes,
    LoginUser,
    RegisterUser,
    StartAttempt,
    SubmitAttempt,
)
from quizapp.config import Settings
from quizapp.domain.user import User
from quizapp.infrastructure.db.engine import create_db_engine, make_session_factory
from quizapp.infrastructure.db.unit_of_work import SqlAlchemyUnitOfWork
from quizapp.infrastructure.notifications import MockEmailSender, NotificationWorker
from quizapp.infrastructure.security import (
    Argon2PasswordHasher,
    JwtTokenService,
    SystemClock,
)
from quizapp.presentation.services import Services


@dataclass(frozen=True)
class Container:
    services: Services
    notifications: NotificationWorker
    engine: Engine

    def close(self) -> None:
        self.notifications.shutdown()
        self.engine.dispose()


def build_container(
    settings: Settings,
    *,
    engine: Engine | None = None,
    executor: Executor | None = None,
) -> Container:
    db_engine = engine or create_db_engine(
        settings.database_url.get_secret_value(),
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_timeout_seconds=settings.db_pool_timeout_seconds,
    )
    session_factory = make_session_factory(db_engine)

    def uow_factory() -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(session_factory)

    clock = SystemClock()
    hasher = Argon2PasswordHasher()
    tokens = JwtTokenService(
        settings.jwt_secret.get_secret_value(),
        settings.jwt_issuer,
        timedelta(minutes=settings.jwt_access_ttl_minutes),
        clock,
    )

    if executor is None:
        executor = ThreadPoolExecutor(
            max_workers=settings.notification_worker_threads,
            thread_name_prefix="notifier",
        )

    worker = NotificationWorker(
        session_factory,
        MockEmailSender(fail=settings.mock_email_fail),
        clock,
        executor,
        max_attempts=settings.outbox_max_attempts,
        backoff_base_seconds=settings.outbox_backoff_base_seconds,
        sending_ttl_seconds=settings.outbox_sending_ttl_seconds,
    )

    def verify_token(token: str) -> UUID:
        return tokens.decode_user_id(token)

    def load_user(user_id: UUID) -> User | None:
        with uow_factory() as uow:
            return uow.users.get_by_id(user_id)

    services = Services(
        register_user=RegisterUser(uow_factory, hasher),
        login_user=LoginUser(uow_factory, hasher, tokens),
        list_quizzes=ListQuizzes(uow_factory),
        get_quiz=GetQuiz(uow_factory),
        create_quiz=CreateQuiz(uow_factory),
        start_attempt=StartAttempt(uow_factory, clock),
        submit_attempt=SubmitAttempt(uow_factory, worker, clock),
        get_attempt=GetAttempt(uow_factory),
        list_history=ListHistory(uow_factory),
        get_stats=GetStats(uow_factory),
        verify_token=verify_token,
        load_user=load_user,
    )
    return Container(services=services, notifications=worker, engine=db_engine)
