from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, EmailStr


def normalize_email(email: str) -> str:
    return email.strip().lower()


# Use for every email that comes from outside: one spelling per account.
Email = Annotated[EmailStr, AfterValidator(normalize_email)]


class EmailMessage(BaseModel):
    title: str
    template_path: str
    data: dict  # type: ignore[type-arg]
    to: list[str]


class EmailRequest(BaseModel):
    email: Email


class EmailCheck(BaseModel):
    email: Email
    code: int


class CheckResult(BaseModel):
    id: UUID
