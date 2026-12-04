import logging
from collections.abc import Callable
from uuid import uuid4

from sqlalchemy import Engine

from quizapp.config import Settings
from quizapp.domain.user import Role, User
from quizapp.infrastructure.db.engine import create_db_engine, make_session_factory
from quizapp.infrastructure.db.models import Base
from quizapp.infrastructure.db.unit_of_work import SqlAlchemyUnitOfWork
from quizapp.infrastructure.security import Argon2PasswordHasher
from quizapp.infrastructure.seed import seed_quizzes
from quizapp.redaction import SecretRedactionFilter

logger = logging.getLogger(__name__)


def run_bootstrap(engine: Engine, admin_email: str, admin_password: str) -> None:
    Base.metadata.create_all(engine)
    session_factory = make_session_factory(engine)

    def uow_factory() -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(session_factory)

    added = seed_quizzes(uow_factory)
    logger.info("seeded %d quiz(zes)", added)

    created = ensure_admin(uow_factory, admin_email, admin_password)
    logger.info("admin account %s", "created" if created else "already exists")


def ensure_admin(
    uow_factory: Callable[[], SqlAlchemyUnitOfWork],
    admin_email: str,
    admin_password: str,
) -> bool:
    email = admin_email.strip().lower()
    with uow_factory() as uow:
        if uow.users.get_by_email(email) is not None:
            return False
        uow.users.add(
            User(
                id=uuid4(),
                email=email,
                password_hash=Argon2PasswordHasher().hash(admin_password),
                role=Role.ADMIN,
            )
        )
        uow.commit()
    return True


def main() -> None:
    settings = Settings()
    handler = logging.StreamHandler()
    handler.addFilter(SecretRedactionFilter(settings.sensitive_values()))
    logging.basicConfig(level=logging.INFO, handlers=[handler])

    engine = create_db_engine(
        settings.database_url.get_secret_value(),
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_timeout_seconds=settings.db_pool_timeout_seconds,
    )
    try:
        run_bootstrap(
            engine,
            settings.admin_email,
            settings.admin_password.get_secret_value(),
        )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
