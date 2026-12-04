from collections.abc import Callable, Iterator
from concurrent.futures import Executor, Future
from pathlib import Path
from typing import Any

import pytest
from flask import Flask
from sqlalchemy.engine import Engine

from quizapp.app import create_app
from quizapp.config import Settings
from quizapp.container import Container, build_container
from quizapp.infrastructure.bootstrap import run_bootstrap
from quizapp.infrastructure.db.engine import create_db_engine

ADMIN_EMAIL = "admin@example.com"
ADMIN_PASSWORD = "Admin-Strong-Pass-2024"


class SynchronousExecutor(Executor):
    """Runs notification delivery inline so tests observe its effects immediately."""

    def submit(self, fn: Callable[..., Any], /, *args: Any, **kwargs: Any) -> Future[Any]:
        future: Future[Any] = Future()
        try:
            future.set_result(fn(*args, **kwargs))
        except BaseException as exc:  # noqa: BLE001 - mirror Executor semantics
            future.set_exception(exc)
        return future


class DeferredExecutor(Executor):
    """Records delivery requests without running them, leaving outbox rows pending."""

    def __init__(self) -> None:
        self.submitted: list[tuple[Callable[..., Any], tuple[Any, ...]]] = []

    def submit(self, fn: Callable[..., Any], /, *args: Any, **kwargs: Any) -> Future[Any]:
        self.submitted.append((fn, args))
        return Future()


def make_settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "database_url": "postgresql://quizapp:quizapp@localhost:5432/quizapp",
        "jwt_secret": "test-secret-key-that-is-long-enough-123",
        "admin_email": ADMIN_EMAIL,
        "admin_password": ADMIN_PASSWORD,
        "auth_rate_limit_per_minute": 1000,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    db = create_db_engine(f"sqlite:///{tmp_path / 'quizapp.db'}")
    run_bootstrap(db, ADMIN_EMAIL, ADMIN_PASSWORD)
    yield db
    db.dispose()


@pytest.fixture
def build_app(engine: Engine) -> Callable[..., tuple[Flask, Container]]:
    def _build(executor: Executor | None = None, **overrides: Any) -> tuple[Flask, Container]:
        settings = make_settings(**overrides)
        container = build_container(settings, engine=engine, executor=executor or SynchronousExecutor())
        return create_app(settings, container), container

    return _build


@pytest.fixture
def deferred_executor() -> DeferredExecutor:
    return DeferredExecutor()
