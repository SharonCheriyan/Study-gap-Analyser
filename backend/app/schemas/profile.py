import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class StudentProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    email: str
    full_name: str
    university: str | None
    degree_program: str | None
    semester_or_year: str | None
    study_preferences: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class StudentProfileUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    university: str | None = Field(default=None, max_length=200)
    degree_program: str | None = Field(default=None, max_length=200)
    semester_or_year: str | None = Field(default=None, max_length=60)
    study_preferences: dict[str, Any] | None = None

    @field_validator("full_name")
    @classmethod
    def strip_full_name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("Full name must be at least 2 characters")
        return cleaned


class DeleteDataRequest(BaseModel):
    delete_account: bool = False
