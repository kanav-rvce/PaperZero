from datetime import datetime
from typing import Literal
from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

Difficulty = Literal["EASY", "MEDIUM", "HARD"]


class LoginIn(BaseModel):
    username: str = Field(min_length=3, max_length=40)
    password: str = Field(min_length=1, max_length=200)
    device: str | None = Field(default=None, max_length=200)
    location: str | None = Field(default=None, max_length=100)


class UserCreate(BaseModel):
    username: str = Field(pattern=r"^[a-z0-9_.]{3,40}$")
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=10, max_length=128)
    institution_id: int
    roles: list[Literal["ADMIN", "EXAM_AUTHORITY", "SETTER", "REVIEWER", "AUDITOR", "RELEASE_AUTHORITY"]] = Field(min_length=1)


class UserPatch(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    status: Literal["ACTIVE", "LOCKED", "DISABLED"] | None = None
    expected_row_version: int | None = None


class OptionIn(BaseModel):
    label: str = Field(pattern=r"^[A-Za-z]$")
    text: str = Field(min_length=1, max_length=500)


class QuestionIn(BaseModel):
    subject_id: int
    topic_id: int
    question_text: str = Field(min_length=10, max_length=4000)
    question_type: Literal["MCQ_SINGLE", "TRUE_FALSE"] = "MCQ_SINGLE"
    difficulty: Difficulty
    marks: float = Field(gt=0, le=20)
    negative_marks: float = Field(default=0, ge=0)
    language: str = Field(default="en", pattern=r"^[a-z]{2,3}(-[A-Z]{2})?$")
    options: list[OptionIn] = Field(min_length=2, max_length=8)
    correct_label: str = Field(pattern=r"^[A-Za-z]$")
    tags: list[str] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def _chk(self):
        labels = [o.label.upper() for o in self.options]
        if len(set(labels)) != len(labels):
            raise ValueError("option labels must be unique")
        if self.negative_marks > self.marks:
            raise ValueError("negative_marks cannot exceed marks")
        if self.question_type == "TRUE_FALSE" and len(self.options) != 2:
            raise ValueError("TRUE_FALSE needs exactly 2 options")
        return self


class VersionIn(QuestionIn):
    subject_id: int | None = None  # type: ignore[assignment]
    topic_id: int | None = None    # type: ignore[assignment]
    change_note: str | None = Field(default=None, max_length=300)
    expected_row_version: int | None = None


class ReviewIn(BaseModel):
    decision: Literal["APPROVE", "REJECT", "REQUEST_CHANGES"]
    comments: str | None = Field(default=None, max_length=4000)
    rejection_reason: str | None = Field(default=None, max_length=1000)
    technical_observations: str | None = Field(default=None, max_length=4000)

    @model_validator(mode="after")
    def _chk(self):
        if self.decision == "REJECT" and not (self.rejection_reason or "").strip():
            raise ValueError("a rejection reason is required")
        if self.decision == "REQUEST_CHANGES" and not (self.comments or "").strip():
            raise ValueError("comments are required when requesting changes")
        return self


class AssignIn(BaseModel):
    required_per_stage: int = Field(default=1, ge=1, le=3)
    due_days: int = Field(default=7, ge=1, le=60)


class ReassignIn(BaseModel):
    new_reviewer_id: int
    reason: str = Field(min_length=3, max_length=300)


class ExamIn(BaseModel):
    name: str = Field(min_length=3, max_length=150)
    exam_date: datetime
    duration_minutes: int = Field(ge=10, le=600)
    total_marks: float = Field(gt=0)
    num_questions: int = Field(ge=1, le=300)
    negative_marking: bool = True
    max_exposure_score: float = Field(default=60, ge=0, le=100)
    candidate_target: int = Field(default=8, ge=2, le=20)
    auth_threshold: int = Field(default=3, ge=1, le=10)
    auth_pool_size: int = Field(default=4, ge=1, le=10)
    release_not_before: datetime | None = None

    @model_validator(mode="after")
    def _chk(self):
        if self.auth_pool_size < self.auth_threshold:
            raise ValueError("auth_pool_size must be >= auth_threshold")
        return self


class BlueprintRule(BaseModel):
    rule_type: Literal["SUBJECT", "TOPIC", "DIFFICULTY"]
    subject_id: int | None = None
    topic_id: int | None = None
    difficulty: Difficulty | None = None
    required_count: int = Field(ge=1)


class BlueprintIn(BaseModel):
    rules: list[BlueprintRule] = Field(min_length=1)


class GenerateIn(BaseModel):
    count: int | None = Field(default=None, ge=2, le=20)


class AuthorizeIn(BaseModel):
    decision: Literal["APPROVE", "DENY"] = "APPROVE"
    palm_proof: str | None = Field(default=None, description="SIMULATED palm-vein proof from the dev adapter")


class AlertPatch(BaseModel):
    status: Literal["ACKNOWLEDGED", "RESOLVED", "FALSE_POSITIVE"]


class LeakReport(BaseModel):
    token: str = Field(min_length=8, max_length=64)
    context: dict = Field(default_factory=dict)
