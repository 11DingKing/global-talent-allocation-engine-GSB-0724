from datetime import date, datetime
from typing import Optional, List, Dict, Any
from uuid import UUID

from pydantic import BaseModel, Field, ConfigDict, field_validator, model_validator


# ------------------------------------------------------------------
# Talent
# ------------------------------------------------------------------
class LanguageDirectionIn(BaseModel):
    source_language: str = Field(..., min_length=2, max_length=16)
    target_language: str = Field(..., min_length=2, max_length=16)


class LanguageDirectionOut(LanguageDirectionIn):
    model_config = ConfigDict(from_attributes=True)
    id: str


class DomainExperienceIn(BaseModel):
    domain: str = Field(..., min_length=1, max_length=64)
    years: float = Field(..., ge=0, le=80)
    level: int = Field(..., ge=1, le=5)


class DomainExperienceOut(DomainExperienceIn):
    model_config = ConfigDict(from_attributes=True)
    id: str


class CertificationIn(BaseModel):
    cert_type: str = Field(..., min_length=1, max_length=64)
    level: int = Field(..., ge=1, le=5)
    expires_at: Optional[date] = None


class CertificationOut(CertificationIn):
    model_config = ConfigDict(from_attributes=True)
    id: str


class BlacklistIn(BaseModel):
    client_id: str = Field(..., min_length=1, max_length=64)
    reason: Optional[str] = None


class BlacklistOut(BlacklistIn):
    model_config = ConfigDict(from_attributes=True)
    id: str


class TalentCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    native_language: str
    timezone: str
    weekly_capacity_hours: float = Field(..., gt=0, le=168)
    hourly_rate_cents: int = Field(..., ge=0)
    historical_rating: float = Field(0.0, ge=0.0, le=5.0)
    language_directions: List[LanguageDirectionIn] = Field(default_factory=list)
    domain_experiences: List[DomainExperienceIn] = Field(default_factory=list)
    certifications: List[CertificationIn] = Field(default_factory=list)
    blacklisted_clients: List[BlacklistIn] = Field(default_factory=list)

    @field_validator("timezone")
    @classmethod
    def _validate_tz(cls, v: str) -> str:
        try:
            from zoneinfo import ZoneInfo
            ZoneInfo(v)
        except Exception as exc:
            raise ValueError(f"Invalid IANA timezone: {v}") from exc
        return v


class TalentUpdate(BaseModel):
    name: Optional[str] = None
    timezone: Optional[str] = None
    weekly_capacity_hours: Optional[float] = Field(None, gt=0, le=168)
    hourly_rate_cents: Optional[int] = Field(None, ge=0)
    historical_rating: Optional[float] = Field(None, ge=0.0, le=5.0)
    active: Optional[bool] = None


class TalentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    native_language: str
    timezone: str
    weekly_capacity_hours: float
    hourly_rate_cents: int
    historical_rating: float
    active: bool
    created_at: datetime
    language_directions: List[LanguageDirectionOut] = Field(default_factory=list)
    domain_experiences: List[DomainExperienceOut] = Field(default_factory=list)
    certifications: List[CertificationOut] = Field(default_factory=list)
    blacklisted_clients: List[BlacklistOut] = Field(default_factory=list)


# ------------------------------------------------------------------
# Project
# ------------------------------------------------------------------
class ProjectCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    client_id: str
    source_language: str
    target_language: str
    domain: str
    start_date: date
    end_date: date
    estimated_hours: float = Field(..., gt=0)
    budget_cents: int = Field(..., ge=0)
    required_role: str
    min_certification_level: int = Field(1, ge=1, le=5)
    min_daily_overlap_hours: float = Field(0.0, ge=0, le=24)
    project_timezone: str = "Asia/Shanghai"

    @model_validator(mode="after")
    def _validate(self):
        if self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date")
        if self.estimated_hours <= 0:
            raise ValueError("estimated_hours must be positive")
        try:
            from zoneinfo import ZoneInfo
            ZoneInfo(self.project_timezone)
        except Exception as exc:
            raise ValueError(f"Invalid IANA project_timezone: {self.project_timezone}") from exc
        return self


class ProjectUpdate(BaseModel):
    name: Optional[str] = None
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    estimated_hours: Optional[float] = Field(None, gt=0)
    budget_cents: Optional[int] = Field(None, ge=0)
    min_daily_overlap_hours: Optional[float] = Field(None, ge=0, le=24)
    min_certification_level: Optional[int] = Field(None, ge=1, le=5)
    project_timezone: Optional[str] = None


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    client_id: str
    source_language: str
    target_language: str
    domain: str
    start_date: date
    end_date: date
    estimated_hours: float
    budget_cents: int
    required_role: str
    min_certification_level: int
    min_daily_overlap_hours: float
    project_timezone: str
    status: str
    created_at: datetime
    cancelled_at: Optional[datetime] = None


# ------------------------------------------------------------------
# Match weights & task
# ------------------------------------------------------------------
DEFAULT_WEIGHTS = {
    "domain": 25,
    "timezone": 20,
    "budget": 20,
    "rating": 20,
    "load_balance": 15,
}

ALLOWED_WEIGHT_KEYS = set(DEFAULT_WEIGHTS.keys())


class MatchWeights(BaseModel):
    domain: int = Field(25, ge=0, le=100)
    timezone: int = Field(20, ge=0, le=100)
    budget: int = Field(20, ge=0, le=100)
    rating: int = Field(20, ge=0, le=100)
    load_balance: int = Field(15, ge=0, le=100)

    @model_validator(mode="after")
    def _sum_to_100(self):
        total = self.domain + self.timezone + self.budget + self.rating + self.load_balance
        if total != 100:
            raise ValueError(f"weights must sum to 100, got {total}")
        return self


class MatchRequest(BaseModel):
    project_id: str
    weights: Optional[MatchWeights] = None


class MatchResultOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    talent_id: str
    talent_name: str
    passed: bool
    total_score: float
    sub_scores: Dict[str, float]
    filter_failures: List[str]
    reason: str


class MatchTaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    project_id: str
    status: str
    weights: Dict[str, int]
    error: Optional[str] = None
    no_candidate_reason: Optional[Dict[str, Any]] = None
    created_at: datetime
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    results: List[MatchResultOut] = Field(default_factory=list)


# ------------------------------------------------------------------
# Allocation / Plan publishing
# ------------------------------------------------------------------
class PublishPlanItem(BaseModel):
    talent_id: str
    weekly_hours: Optional[Dict[str, float]] = None
    total_hours: Optional[float] = None


class PublishPlanRequest(BaseModel):
    project_id: str
    match_task_id: Optional[str] = None
    allocations: List[PublishPlanItem]
    override_conflicts: bool = False


class AllocationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    project_id: str
    talent_id: str
    match_task_id: Optional[str]
    start_date: date
    end_date: date
    weekly_hours: Dict[str, float]
    total_hours: float
    status: str
    created_at: datetime
    cancelled_at: Optional[datetime] = None
    cancel_reason: Optional[str] = None


# ------------------------------------------------------------------
# Calendar
# ------------------------------------------------------------------
class CalendarEntry(BaseModel):
    week: str
    capacity_hours: float
    allocated_hours: float
    available_hours: float
    allocations: List[Dict[str, Any]]


class TalentCalendar(BaseModel):
    talent_id: str
    timezone: str
    weeks: List[CalendarEntry]


# ------------------------------------------------------------------
# Adjustments / cancellation
# ------------------------------------------------------------------
class ProjectAdjustRequest(BaseModel):
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    estimated_hours: Optional[float] = Field(None, gt=0)


# ------------------------------------------------------------------
# Audit
# ------------------------------------------------------------------
class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    entity_type: str
    entity_id: str
    action: str
    before_state: Optional[Dict[str, Any]] = None
    after_state: Optional[Dict[str, Any]] = None
    actor: Optional[str] = None
    created_at: datetime
