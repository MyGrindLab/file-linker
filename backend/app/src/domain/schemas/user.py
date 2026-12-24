from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from src.domain.schemas.email import Email


class User(BaseModel):
    id: str
    email: str
    is_paid: bool
    # The Terms version the account accepted; None if it never did.
    terms_version: str | None = None


class UserProfile(BaseModel):
    id: str
    email: str
    is_paid: bool
    oauth_provider: str | None
    created_at: datetime
    terms_version: str | None
    terms_accepted_at: datetime | None


class UserCreate(BaseModel):
    email: Email
    password: str
    # Must be the current TERMS_VERSION; checked by AuthService.register.
    terms_version: str | None = Field(default=None, max_length=32)

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("Password must be at least 8 characters")

        if not any(c.isalpha() for c in v):
            raise ValueError("Password must contain at least one letter")

        if not any(c.isdigit() for c in v):
            raise ValueError("Password must contain at least one number")

        return v


class UserLogin(BaseModel):
    email: Email
    password: str


class PasswordChange(BaseModel):
    old_password: str
    new_password: str

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("Password must be at least 8 characters")
        if not any(c.isalpha() for c in v):
            raise ValueError("Password must contain at least one letter")
        if not any(c.isdigit() for c in v):
            raise ValueError("Password must contain at least one number")
        return v


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
