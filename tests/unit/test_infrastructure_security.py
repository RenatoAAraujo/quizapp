from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from quizapp.application.errors import InvalidTokenError
from quizapp.domain.user import User
from quizapp.infrastructure.security import (
    Argon2PasswordHasher,
    JwtTokenService,
    SystemClock,
)


@dataclass(frozen=True)
class FixedClock:
    current: datetime

    def now(self) -> datetime:
        return self.current


def test_argon2_roundtrip_and_rejects_wrong_or_malformed_hash() -> None:
    hasher = Argon2PasswordHasher()
    stored = hasher.hash("correct-horse-1")

    assert stored != "correct-horse-1"
    assert hasher.verify("correct-horse-1", stored) is True
    assert hasher.verify("wrong-password", stored) is False
    assert hasher.verify("correct-horse-1", "not-a-real-hash") is False


def test_jwt_roundtrip_returns_user_id() -> None:
    user = User(id=uuid4(), email="ada@example.com", password_hash="h")
    service = JwtTokenService("s" * 32, "quizapp", timedelta(minutes=15), SystemClock())

    assert service.decode_user_id(service.issue(user)) == user.id


def test_expired_jwt_is_rejected() -> None:
    user = User(id=uuid4(), email="ada@example.com", password_hash="h")
    issued_long_ago = JwtTokenService(
        "s" * 32,
        "quizapp",
        timedelta(minutes=1),
        FixedClock(datetime(2020, 1, 1, tzinfo=UTC)),
    )
    token = issued_long_ago.issue(user)
    service = JwtTokenService("s" * 32, "quizapp", timedelta(minutes=1), SystemClock())

    with pytest.raises(InvalidTokenError):
        service.decode_user_id(token)


@pytest.mark.parametrize(
    ("secret", "issuer"),
    [("x" * 32, "quizapp"), ("s" * 32, "someone-else")],
    ids=["wrong-secret", "wrong-issuer"],
)
def test_jwt_with_wrong_secret_or_issuer_is_rejected(secret: str, issuer: str) -> None:
    user = User(id=uuid4(), email="ada@example.com", password_hash="h")
    token = JwtTokenService("s" * 32, "quizapp", timedelta(minutes=15), SystemClock()).issue(user)
    verifier = JwtTokenService(secret, issuer, timedelta(minutes=15), SystemClock())

    with pytest.raises(InvalidTokenError):
        verifier.decode_user_id(token)
