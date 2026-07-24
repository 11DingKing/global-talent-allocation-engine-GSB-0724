from datetime import datetime, date
from pydantic import BaseModel, Field, field_validator, model_validator, ConfigDict
from typing import Optional, Any
from enum import Enum


class LanguageDirection(BaseModel):
    source_language: str = Field(..., min_length=2, max_length=10)
    target_language: str = Field(..., min_length=2, max_length=10)
    certification_level: str = "none"
    certification_score: int = Field(0, ge=0, le=100)


class Domain(BaseModel):
    domain_name: str = Field(..., min_length=1, max_length=100)
    experience_years: float = Field(0, ge=0)


class BlockedClient(BaseModel):
    client_name: str = Field(..., min_length=1, max_length=200)


class TalentCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    native_language: str = Field(..., min_length=2, max_length=10)
    timezone: str = Field(..., min_length=1, max_length=64)
    hourly_rate_cents: int = Field(..., ge=0)
    weekly_capacity_hours: float = Field(..., gt=0, le=168)
    historical_rating: int = Field(80, ge=0, le=100)
    language_directions: list[LanguageDirection] = []
    domains: list[Domain] = []
    blocked_clients: list[BlockedClient] = []


class TalentUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=200)
    timezone: Optional[str] = Field(None, min_length=1, max_length=64)
    hourly_rate_cents: Optional[int] = Field(None, ge=0)
    weekly_capacity_hours: Optional[float] = Field(None, gt=0, le=168)
    historical_rating: Optional[int] = Field(None, ge=0, le=100)
    is_active: Optional[bool] = None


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


class WeightsConfig(BaseModel):
    domain: int = Field(25, ge=0, le=100)
    timezone: int = Field(20, ge=0, le=100)
    budget: int = Field(20, ge=0, le=100)
    rating: int = Field(20, ge=0, le=100)
    load: int = Field(15, ge=0, le=100)

    @model_validator(mode="after")
    def check_weights_sum(self):
        total = self.domain + self.timezone + self.budget + self.rating + self.load
        if total != 100:
            raise ValueError(f"weights must sum to 100, got {total}")
        return self

    def total(self) -> int:
        return self.domain + self.timezone + self.budget + self.rating + self.load

    def validate_sum(self) -> bool:
        return self.total() == 100


class ProjectCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=300)
    client_name: str = Field(..., min_length=1, max_length=200)
    source_language: str = Field(..., min_length=2, max_length=10)
    target_language: str = Field(..., min_length=2, max_length=10)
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

    @field_validator("end_date")
    @classmethod
    def check_dates(cls, v: date, info) -> date:
        start = info.data.get("start_date")
        if start and v < start:
            raise ValueError("end_date must be >= start_date")
        return v

    @field_validator("weights_config")
    @classmethod
    def check_weights(cls, v: Optional[WeightsConfig]) -> Optional[WeightsConfig]:
        if v is not None and not v.validate_sum():
            raise ValueError(f"weights must sum to 100, got {v.total()}")
        return v


class ProjectUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=300)
    client_name: Optional[str] = Field(None, min_length=1, max_length=200)
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    estimated_hours: Optional[float] = Field(None, gt=0)
    budget_cents: Optional[int] = Field(None, ge=0)
    status: Optional[str] = None
    min_daily_overlap_hours: Optional[float] = Field(None, ge=0, le=24)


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


class ScoreBreakdown(BaseModel):
    domain: int = 0
    timezone: int = 0
    budget: int = 0
    rating: int = 0
    load: int = 0
    total: int = 0


class CandidateResult(BaseModel):
    talent_id: int
    talent_name: str
    passed: bool
    score: int = 0
    score_breakdown: ScoreBreakdown = Field(default_factory=ScoreBreakdown)
    reasons: list[str] = []


class MatchTaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    project_id: int
    status: str
    results: Optional[list[dict[str, Any]]] = None
    unmet_conditions: Optional[list[str]] = None
    error_message: Optional[str] = None
    created_at: datetime
    completed_at: Optional[datetime] = None


class PublishPlanRequest(BaseModel):
    talent_id: int
    match_task_id: Optional[int] = None


class PublishPlanResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    project_id: int
    talent_id: int
    total_hours: float
    status: str
    published_at: datetime


class CapacityWeekEntry(BaseModel):
    week_start: date
    hours_allocated: float
    project_id: int
    project_name: str


class CapacityWeekSummary(BaseModel):
    week_start: date
    total_used: float
    entries: list[CapacityWeekEntry] = []


class CapacityCalendarResponse(BaseModel):
    talent_id: int
    talent_name: str
    weekly_capacity_hours: float
    weeks: list[CapacityWeekSummary]


class AdjustProjectRequest(BaseModel):
    new_start_date: Optional[date] = None
    new_end_date: Optional[date] = None
    new_estimated_hours: Optional[float] = Field(None, gt=0)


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
