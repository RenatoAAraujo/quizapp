import logging

import pytest
from pydantic import ValidationError

from quizapp.config import Settings
from quizapp.redaction import REDACTED, SecretRedactionFilter

JWT_SECRET = "j" * 40
ADMIN_PASSWORD = "Admin-pass-1234"
DATABASE_URL = "postgresql+psycopg://user:dbpass@localhost:5432/quizapp"


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "database_url": DATABASE_URL,
        "jwt_secret": JWT_SECRET,
        "admin_email": "admin@example.com",
        "admin_password": ADMIN_PASSWORD,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_valid_settings_load_with_defaults() -> None:
    settings = make_settings()

    assert settings.jwt_access_ttl_minutes == 15
    assert settings.mock_email_fail is False


@pytest.mark.parametrize(
    "overrides",
    [
        {"jwt_secret": "short"},
        {"jwt_secret": "CHANGE_ME" + "x" * 40},
        {"admin_password": "short1"},
        {"admin_password": "CHANGE_ME-password1"},
        {"admin_password": "onlyletterslong"},
        {"database_url": "sqlite:///tmp.db"},
        {"jwt_access_ttl_minutes": 16},
        {"max_request_body_bytes": 0},
        {"auth_rate_limit_per_minute": 0},
        {"outbox_max_attempts": 0},
        {"db_pool_size": 0},
        {"notification_worker_threads": 0},
        {"outbox_backoff_base_seconds": 0},
        {"outbox_sending_ttl_seconds": 5},
    ],
)
def test_invalid_values_are_rejected(overrides: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        make_settings(**overrides)


def test_settings_are_frozen() -> None:
    settings = make_settings()

    with pytest.raises(ValidationError):
        settings.jwt_issuer = "other"  # type: ignore[misc]


def test_secrets_are_masked_in_repr() -> None:
    settings = make_settings()
    rendered = repr(settings)

    assert JWT_SECRET not in rendered
    assert ADMIN_PASSWORD not in rendered
    assert DATABASE_URL not in rendered


def test_validation_error_does_not_echo_secret() -> None:
    bad_secret = "tooshort-but-sensitive"

    with pytest.raises(ValidationError) as exc_info:
        make_settings(jwt_secret=bad_secret)

    assert bad_secret not in str(exc_info.value)


def test_redaction_filter_removes_secrets_from_log_output(caplog: pytest.LogCaptureFixture) -> None:
    logger = logging.getLogger("quizapp.test_redaction")
    logger.addFilter(SecretRedactionFilter(make_settings().sensitive_values()))

    with caplog.at_level(logging.INFO, logger=logger.name):
        logger.info("connecting to %s with secret %s", DATABASE_URL, JWT_SECRET)

    assert DATABASE_URL not in caplog.text
    assert JWT_SECRET not in caplog.text
    assert REDACTED in caplog.text
