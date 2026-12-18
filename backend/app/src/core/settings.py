from typing import Self

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_INSECURE_JWT_SECRET = "change-me-in-production"
_MIN_JWT_SECRET_LENGTH = 16


class Settings(BaseSettings):
    # A failed validation must not print the secrets it was given.
    model_config = SettingsConfigDict(hide_input_in_errors=True)

    APP_NAME: str = "File Linker"
    DEBUG: bool = False

    DOMAIN: str = "http://path"

    STORAGE_PATH: str = "path"
    STORAGE_USER: str = "user"
    STORAGE_PASS: str = "pass"
    STORAGE_BUCKET: str = "bucket"

    REDIS_HOST: str = "redis"
    REDIS_PORT: int = 6379
    REDIS_USERNAME: str = ""
    REDIS_PASSWORD: str = ""

    MONGODB_URL: str = "mongodb://localhost:27017"
    MONGODB_DB: str = "file_linker"

    JWT_SECRET: str = _INSECURE_JWT_SECRET
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 10080  # 7 days

    SALT_LENGTH: int = 12

    STRIPE_SECRET_KEY: str = ""
    STRIPE_WEBHOOK_SECRET: str = ""
    STRIPE_SUCCESS_URL: str = ""
    STRIPE_CANCEL_URL: str = ""

    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""

    GITHUB_CLIENT_ID: str = ""
    GITHUB_CLIENT_SECRET: str = ""

    FRONTEND_URL: str = "http://localhost:3000"

    MAIL_USERNAME: str = "username"
    MAIL_PASSWORD: SecretStr = SecretStr("password")
    MAIL_FROM: str = "from@mail.com"
    MAIL_PORT: int = 25
    MAIL_SERVER: str = "mail-server.com"
    MAIL_STARTTLS: bool = False
    MAIL_SSL_TLS: bool = False

    EMAIL_VERIFY_TTL_SECONDS: int = 3600  # 1 hour

    # Signed-in callers, per user and endpoint
    USER_RATE_LIMIT: int = 60
    USER_RATE_INTERVAL_SECONDS: int = 60

    # Wrong passwords / codes allowed per window before a lockout
    ATTEMPT_LIMIT: int = 5
    ATTEMPT_LIMIT_ALL_IPS: int = 50
    ATTEMPT_WINDOW_SECONDS: int = 900

    CLEANUP_INTERVAL_HOURS: int = 1

    ANON_MAX_SIZE_BYTES: int = 10 * 1024 * 1024
    REGISTERED_MAX_SIZE_BYTES: int = 10 * 1024 * 1024
    PAID_MAX_SIZE_BYTES: int = 100 * 1024 * 1024
    ANON_TTL_DAYS: int = 1
    REGISTERED_TTL_DAYS: int = 10

    @model_validator(mode="after")
    def _require_real_secrets(self) -> Self:
        """Outside DEBUG, refuse to start on secrets anyone can read in the repo."""
        if self.DEBUG:
            return self

        problems = []
        if self.JWT_SECRET == _INSECURE_JWT_SECRET:
            problems.append("JWT_SECRET is not set")
        elif len(self.JWT_SECRET) < _MIN_JWT_SECRET_LENGTH:
            problems.append(
                f"JWT_SECRET must be at least {_MIN_JWT_SECRET_LENGTH} characters"
            )
        if self.STORAGE_USER in ("", "user"):
            problems.append("STORAGE_USER is not set")
        if self.STORAGE_PASS in ("", "pass"):
            problems.append("STORAGE_PASS is not set")
        if not self.STRIPE_WEBHOOK_SECRET:
            problems.append("STRIPE_WEBHOOK_SECRET is not set")

        if problems:
            raise ValueError(
                "Insecure configuration: " + "; ".join(problems) + ". "
                "Set these, or DEBUG=true for local development."
            )
        return self


settings: Settings = Settings()
