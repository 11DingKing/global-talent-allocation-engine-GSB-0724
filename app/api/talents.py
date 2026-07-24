from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.models import (
    Talent,
    TalentBlockedClient,
    TalentDomain,
    TalentLanguageDirection,
)
from app.schemas.schemas import MessageResponse, TalentCreate, TalentResponse, TalentUpdate
from app.services import audit

router = APIRouter(prefix="/talents", tags=["talents"])


@router.post("", response_model=TalentResponse, status_code=status.HTTP_201_CREATED)
def create_talent(data: TalentCreate, db: Session = Depends(get_db)):
    talent = Talent(
        name=data.name,
        native_language=data.native_language,
        timezone=data.timezone,
        hourly_rate_cents=data.hourly_rate_cents,
        weekly_capacity_hours=data.weekly_capacity_hours,
        historical_rating=data.historical_rating,
    )
    db.add(talent)
    db.flush()

    for ld in data.language_directions:
        db.add(
            TalentLanguageDirection(
                talent_id=talent.id,
                source_language=ld.source_language,
                target_language=ld.target_language,
                certification_level=ld.certification_level,
                certification_score=ld.certification_score,
            )
        )
    for dm in data.domains:
        db.add(TalentDomain(talent_id=talent.id, domain_name=dm.domain_name, experience_years=dm.experience_years))
    for bc in data.blocked_clients:
        db.add(TalentBlockedClient(talent_id=talent.id, client_name=bc.client_name))

    audit.record(db, "talent", talent.id, "talent_created", new_values={"name": talent.name})
    db.commit()
    db.refresh(talent)
    return talent


@router.get("", response_model=list[TalentResponse])
def list_talents(skip: int = 0, limit: int = 100, active_only: bool = False, db: Session = Depends(get_db)):
    q = db.query(Talent)
    if active_only:
        q = q.filter(Talent.is_active.is_(True))
    return q.order_by(Talent.id).offset(skip).limit(limit).all()


@router.get("/{talent_id}", response_model=TalentResponse)
def get_talent(talent_id: int, db: Session = Depends(get_db)):
    talent = db.query(Talent).filter(Talent.id == talent_id).first()
    if not talent:
        raise HTTPException(status_code=404, detail="talent not found")
    return talent


@router.put("/{talent_id}", response_model=TalentResponse)
def update_talent(talent_id: int, data: TalentUpdate, db: Session = Depends(get_db)):
    talent = db.query(Talent).filter(Talent.id == talent_id).first()
    if not talent:
        raise HTTPException(status_code=404, detail="talent not found")

    update_data = data.model_dump(exclude_unset=True)
    old_values = {k: getattr(talent, k) for k in update_data}
    for k, v in update_data.items():
        setattr(talent, k, v)

    audit.record(db, "talent", talent.id, "talent_updated", old_values=old_values, new_values=update_data)
    db.commit()
    db.refresh(talent)
    return talent


@router.delete("/{talent_id}", response_model=MessageResponse)
def deactivate_talent(talent_id: int, db: Session = Depends(get_db)):
    talent = db.query(Talent).filter(Talent.id == talent_id).first()
    if not talent:
        raise HTTPException(status_code=404, detail="talent not found")
    talent.is_active = False
    audit.record(db, "talent", talent.id, "talent_deactivated")
    db.commit()
    return MessageResponse(message=f"talent {talent_id} deactivated")
