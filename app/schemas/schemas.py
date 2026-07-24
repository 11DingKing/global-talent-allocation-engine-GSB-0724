from datetime import date, datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.constants import CERT_LEVELS, ROLE_CHOICES, SCORE_DIMENSIONS
from app.services.timezone_utils import validate_iana_timezone


# --------------------------------------------------------------------------- #
# Talent
# --------------------------------------------------------------------------- #
class LanguageDirection(BaseModel):
    source_language: str = Field(..., min_length=2, max_length=16)
    target_language: str = Field(..., min_length=2, max_length=16)
    certification_level: str = "none"
    certification_score: int = Field(0, ge=0, le=100)

    @field_validator("certification_level")
    @classmethod
    def _cert_known(cls, v: str) -> str:
        if v.lower() not in CERT_LEVELS:
            raise ValueError(f"unknown certification_level '{v}', expected one of {sorted(CERT_LEVELS)}")
        return v.lower()

    @model_validator(mode="after")
    def _distinct_langs(self):
        if self.source_language == self.target_language:
            raise ValueError("source_language and target_language must differ")
        return self


class Domain(BaseModel):
    domain_name: str = Field(..., min_length=1, max_length=100)
    experience_years: float = Field(0, ge=0)


class BlockedClient(BaseModel):
    client_name: str = Field(..., min_length=1, max_length=200)


class TalentCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    native_language: str = Field(..., min_length=2, max_length=16)
    timezone: str = Field(..., min_length=1, max_length=64)
    hourly_rate_cents: int = Field(..., ge=0)
    weekly_capacity_hours: float = Field(..., gt=0, le=168)
    historical_rating: int = Field(80, ge=0, le=100)
    language_directions: list[LanguageDirection] = []
    domains: list[Domain] = []
    blocked_clients: list[BlockedClient] = []

    @field_validator("timezone")
    @classmethod
    def _tz_valid(cls, v: str) -> str:
        if not validate_iana_timezone(v):
            raise ValueError(f"'{v}' is not a valid IANA timezone")
        return v


class TalentUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=200)
    timezone: Optional[str] = Field(None, min_length=1, max_length=64)
    hourly_rate_cents: Optional[int] = Field(None, ge=0)
    weekly_capacity_hours: Optional[float] = Field(None, gt=0, le=168)
    historical_rating: Optional[int] = Field(None, ge=0, le=100)
    is_active: Optional[bool] = None

    @field_validator("timezone")
    @classmethod
    def _tz_valid(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and not validate_iana_timezone(v):
            raise ValueError(f"'{v}' is not a valid IANA timezone")
        return v


class LanguageDirectionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    source_language: str
    target_language: str
    certification_level: str
    certification_score: int


class DomainResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    domain_name: str
    experience_years: float


class BlockedClientResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    client_name: str


class TalentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    native_language: str
    timezone: str
    hourly_rate_cents: int
    weekly_capacity_hours: float
    historical_rating: int
    is_active: bool
    created_at: datetime
    updated_at: datetime
    language_directions: list[LanguageDirectionResponse] = []
    domains: list[DomainResponse] = []
    blocked_clients: list[BlockedClientResponse] = []


# --------------------------------------------------------------------------- #
# Weights
# --------------------------------------------------------------------------- #
class WeightsConfig(BaseModel):
    """Scoring weights. The five dimensions must sum to exactly 100."""

    domain: int = Field(25, ge=0, le=100)
    timezone: int = Field(20, ge=0, le=100)
    budget: int = Field(20, ge=0, le=100)
    rating: int = Field(20, ge=0, le=100)
    load: int = Field(15, ge=0, le=100)

    @model_validator(mode="after")
    def _sum_is_100(self):
        if self.total() != 100:
            raise ValueError(f"weights must sum to 100, got {self.total()}")
        return self

    def total(self) -> int:
        return sum(getattr(self, dim) for dim in SCORE_DIMENSIONS)


# --------------------------------------------------------------------------- #
# Project
# --------------------------------------------------------------------------- #
class ProjectCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=300)
    client_name: str = Field(..., min_length=1, max_length=200)
    source_language: str = Field(..., min_length=2, max_length=16)
    target_language: str = Field(..., min_length=2, max_length=16)
    domain: str = Field(..., min_length=1, max_length=100)
    start_date: date
    end_date: date
    estimated_hours: float = Field(..., gt=0)
    budget_cents: int = Field(..., ge=0)
    required_role: str = "translator"
    min_certification_level: str = "none"
    min_daily_overlap_hours: float = Field(2.0, ge=0, le=24)
    timezone: str = "Asia/Shanghai"
    weights_config: Optional[WeightsConfig] = None

    @field_validator("timezone")
    @classmethod
    def _tz_valid(cls, v: str) -> str:
        if not validate_iana_timezone(v):
            raise ValueError(f"'{v}' is not a valid IANA timezone")
        return v

    @field_validator("min_certification_level")
    @classmethod
    def _cert_known(cls, v: str) -> str:
        if v.lower() not in CERT_LEVELS:
            raise ValueError(f"unknown min_certification_level '{v}'")
        return v.lower()

    @field_validator("required_role")
    @classmethod
    def _role_known(cls, v: str) -> str:
        if v not in ROLE_CHOICES:
            raise ValueError(f"unknown required_role '{v}', expected one of {sorted(ROLE_CHOICES)}")
        return v

    @model_validator(mode="after")
    def _dates_and_langs(self):
        if self.end_date < self.start_date:
            raise ValueError("end_date must be >= start_date")
        if self.source_language == self.target_language:
            raise ValueError("source_language and target_language must differ")
        return self


class ProjectUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=300)
    client_name: Optional[str] = Field(None, min_length=1, max_length=200)
    domain: Optional[str] = Field(None, min_length=1, max_length=100)
    budget_cents: Optional[int] = Field(None, ge=0)
    min_daily_overlap_hours: Optional[float] = Field(None, ge=0, le=24)
    min_certification_level: Optional[str] = None
    weights_config: Optional[WeightsConfig] = None


class ProjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    client_name: str
    source_language: str
    target_language: str
    domain: str
    start_date: date
    end_date: date
    estimated_hours: float
    budget_cents: int
    required_role: str
    min_certification_level: str
    min_daily_overlap_hours: float
    timezone: str
    status: str
    weights_config: Optional[dict[str, Any]] = None
    created_at: datetime
    updated_at: datetime


class AdjustProjectRequest(BaseModel):
    new_start_date: Optional[date] = None
    new_end_date: Optional[date] = None
    new_estimated_hours: Optional[float] = Field(None, gt=0)

    @model_validator(mode="after")
    def _at_least_one(self):
        if self.new_start_date is None and self.new_end_date is None and self.new_estimated_hours is None:
            raise ValueError("provide at least one of new_start_date, new_end_date, new_estimated_hours")
        return self


# --------------------------------------------------------------------------- #
# Matching results
# --------------------------------------------------------------------------- #
class ScoreBreakdown(BaseModel):
    domain: int = 0
    timezone: int = 0
    budget: int = 0
    rating: int = 0
    load: int = 0
    total: int = 0
    weights: Optional[dict[str, int]] = None


class CandidateResult(BaseModel):
    talent_id: int
    talent_name: str
    passed: bool
    score: int = 0
    score_breakdown: ScoreBreakdown = Field(default_factory=ScoreBreakdown)
    reasons: list[str] = []
    week_allocations: dict[str, float] = {}


class MatchTaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    project_id: int
    status: str
    results: Optional[list[dict[str, Any]]] = None
    unmet_conditions: Optional[list[str]] = None
    weights_used: Optional[dict[str, Any]] = None
    total_evaluated: int = 0
    total_passed: int = 0
    error_message: Optional[str] = None
    created_at: datetime
    completed_at: Optional[datetime] = None


# --------------------------------------------------------------------------- #
# Plans / capacity
# --------------------------------------------------------------------------- #
class PublishPlanRequest(BaseModel):
    talent_id: int
    match_task_id: Optional[int] = None


class PublishPlanResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    project_id: int
    talent_id: int
    total_hours: float
    score: Optional[int] = None
    status: str
    published_at: datetime
    released_at: Optional[datetime] = None
    release_reason: Optional[str] = None


class CapacityWeekEntry(BaseModel):
    hours_allocated: float
    project_id: int
    project_name: str


class CapacityWeekSummary(BaseModel):
    week_start: date
    total_used: float
    remaining: float
    entries: list[CapacityWeekEntry] = []


class CapacityCalendarResponse(BaseModel):
    talent_id: int
    talent_name: str
    weekly_capacity_hours: float
    weeks: list[CapacityWeekSummary]


# --------------------------------------------------------------------------- #
# Audit / misc
# --------------------------------------------------------------------------- #
class AuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    entity_type: str
    entity_id: int
    action: str
    old_values: Optional[dict[str, Any]] = None
    new_values: Optional[dict[str, Any]] = None
    created_at: datetime


class MessageResponse(BaseModel):
    message: str
