from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, field_validator

from src.domain.schemas.email import Email


class ReportReason(StrEnum):
    ILLEGAL = "illegal"
    SEXUAL = "sexual"
    CSAM = "csam"
    MALWARE = "malware"
    COPYRIGHT = "copyright"
    OTHER = "other"


class ReportCreate(BaseModel):
    reason: ReportReason = Field(..., description="Why the file is reported")
    details: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None
    ) = Field(default=None, description="Free-text details")
    reporter_email: Email | None = Field(
        default=None, description="Where to reach the reporter, if they want"
    )

    @field_validator("details")
    @classmethod
    def blank_is_none(cls, v: str | None) -> str | None:
        return v or None
