from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.talent import (
    Certification,
    ClientBlacklist,
    DomainExperience,
    LanguageDirection,
    Talent,
)
from app.schemas import TalentCreate, TalentOut, TalentUpdate
from app.services.audit import write_audit

router = APIRouter(prefix="/talents", tags=["talents"])


def _snapshot(t: Talent) -> dict:
    return {
        "id": t.id,
        "name": t.name,
        "timezone": t.timezone,
        "weekly_capacity_hours": t.weekly_capacity_hours,
        "hourly_rate_cents": t.hourly_rate_cents,
        "historical_rating": t.historical_rating,
        "active": t.active,
    }


@router.post("", response_model=TalentOut, status_code=status.HTTP_201_CREATED)
def create_talent(payload: TalentCreate, db: Session = Depends(get_db)):
    t = Talent(
        name=payload.name,
        native_language=payload.native_language,
        timezone=payload.timezone,
        weekly_capacity_hours=payload.weekly_capacity_hours,
        hourly_rate_cents=payload.hourly_rate_cents,
        historical_rating=payload.historical_rating,
    )
    for ld in payload.language_directions:
        t.language_directions.append(LanguageDirection(**ld.model_dump()))
    for de in payload.domain_experiences:
        t.domain_experiences.append(DomainExperience(**de.model_dump()))
    for c in payload.certifications:
        t.certifications.append(Certification(**c.model_dump()))
    for b in payload.blacklisted_clients:
        t.blacklisted_clients.append(ClientBlacklist(**b.model_dump()))
    db.add(t)
    db.flush()
    write_audit(db, "talent", t.id, "created", after=_snapshot(t))
    db.commit()
    db.refresh(t)
    return t


@router.get("", response_model=List[TalentOut])
def list_talents(active: bool | None = None, db: Session = Depends(get_db)):
    stmt = select(Talent)
    if active is not None:
        stmt = stmt.where(Talent.active.is_(active))
    return list(db.scalars(stmt).all())


@router.get("/{talent_id}", response_model=TalentOut)
def get_talent(talent_id: str, db: Session = Depends(get_db)):
    t = db.get(Talent, talent_id)
    if t is None:
        raise HTTPException(404, "talent_not_found")
    return t


@router.patch("/{talent_id}", response_model=TalentOut)
def update_talent(talent_id: str, payload: TalentUpdate, db: Session = Depends(get_db)):
    t = db.get(Talent, talent_id)
    if t is None:
        raise HTTPException(404, "talent_not_found")
    before = _snapshot(t)
    data = payload.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(t, k, v)
    write_audit(db, "talent", talent_id, "updated", before=before, after=_snapshot(t))
    db.commit()
    db.refresh(t)
    return t


@router.delete("/{talent_id}", status_code=status.HTTP_204_NO_CONTENT)
def deactivate_talent(talent_id: str, db: Session = Depends(get_db)):
    t = db.get(Talent, talent_id)
    if t is None:
        raise HTTPException(404, "talent_not_found")
    before = _snapshot(t)
    t.active = False
    write_audit(db, "talent", talent_id, "deactivated", before=before, after=_snapshot(t))
    db.commit()
    return None
