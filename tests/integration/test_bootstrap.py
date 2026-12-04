from pathlib import Path

from sqlalchemy import func, select

from quizapp.infrastructure.bootstrap import run_bootstrap
from quizapp.infrastructure.db.engine import create_db_engine, make_session_factory
from quizapp.infrastructure.db.models import QuizRow, UserRow
from quizapp.infrastructure.security import Argon2PasswordHasher

ADMIN_PASSWORD = "admin-pass-123"


def test_bootstrap_is_idempotent_and_stores_admin_safely(tmp_path: Path) -> None:
    engine = create_db_engine(f"sqlite:///{tmp_path / 'boot.db'}")
    try:
        run_bootstrap(engine, " Admin@Example.com ", ADMIN_PASSWORD)
        run_bootstrap(engine, "admin@example.com", ADMIN_PASSWORD)

        with make_session_factory(engine)() as session:
            assert session.scalar(select(func.count()).select_from(QuizRow)) == 2
            admins = session.scalars(select(UserRow)).all()
            assert len(admins) == 1
            admin = admins[0]
            assert admin.email == "admin@example.com"
            assert admin.role == "admin"
            assert admin.password_hash != ADMIN_PASSWORD
            assert Argon2PasswordHasher().verify(ADMIN_PASSWORD, admin.password_hash)
    finally:
        engine.dispose()
