from pydantic import EmailStr, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PLACEHOLDER = "CHANGE_ME"
MIN_JWT_SECRET_LENGTH = 32
MIN_ADMIN_PASSWORD_LENGTH = 12
POSTGRES_URL_PREFIXES = ("postgresql://", "postgresql+psycopg://")


class Settings(BaseSettings):
    # hide_input_in_errors keeps secret values out of ValidationError messages.
    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        frozen=True,
        hide_input_in_errors=True,
    )

    database_url: SecretStr
    jwt_secret: SecretStr
    jwt_issuer: str = "quizapp"
    jwt_access_ttl_minutes: int = Field(default=15, ge=1, le=15)
    admin_email: EmailStr
    admin_password: SecretStr
    mock_email_fail: bool = False
    web_concurrency: int = Field(default=2, ge=1, le=16)

    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=5, ge=0, le=50)
    db_pool_timeout_seconds: int = Field(default=10, ge=1, le=60)

    max_request_body_bytes: int = Field(default=16_384, gt=0, le=1_048_576)
    auth_rate_limit_per_minute: int = Field(default=10, ge=1, le=1000)

    notification_worker_threads: int = Field(default=2, ge=1, le=16)
    outbox_max_attempts: int = Field(default=5, ge=1, le=20)
    outbox_backoff_base_seconds: float = Field(default=2.0, gt=0, le=300)
    outbox_sending_ttl_seconds: int = Field(default=300, ge=10, le=3600)

    @field_validator("database_url")
    @classmethod
    def _require_postgres(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().startswith(POSTGRES_URL_PREFIXES):
            raise ValueError("DATABASE_URL must be a PostgreSQL URL")
        return value

    @field_validator("jwt_secret")
    @classmethod
    def _strong_jwt_secret(cls, value: SecretStr) -> SecretStr:
        secret = value.get_secret_value()
        if PLACEHOLDER in secret:
            raise ValueError("JWT_SECRET must be replaced from its placeholder")
        if len(secret) < MIN_JWT_SECRET_LENGTH:
            raise ValueError(f"JWT_SECRET must be at least {MIN_JWT_SECRET_LENGTH} characters")
        return value

    @field_validator("admin_password")
    @classmethod
    def _strong_admin_password(cls, value: SecretStr) -> SecretStr:
        password = value.get_secret_value()
        if PLACEHOLDER in password:
            raise ValueError("ADMIN_PASSWORD must be replaced from its placeholder")
        if len(password) < MIN_ADMIN_PASSWORD_LENGTH:
            raise ValueError(f"ADMIN_PASSWORD must be at least {MIN_ADMIN_PASSWORD_LENGTH} characters")
        if not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
            raise ValueError("ADMIN_PASSWORD must contain at least one letter and one digit")
        return value

    def sensitive_values(self) -> list[str]:
        return [
            self.database_url.get_secret_value(),
            self.jwt_secret.get_secret_value(),
            self.admin_password.get_secret_value(),
        ]
