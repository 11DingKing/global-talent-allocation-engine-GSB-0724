from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.models import (
    Talent, TalentLanguageDirection, TalentDomain, TalentBlockedClient, AuditLog
)
from app.schemas.schemas import (
    TalentCreate, TalentUpdate, TalentResponse, MessageResponse
)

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
        db.add(TalentLanguageDirection(
            talent_id=talent.id,
            source_language=ld.source_language,
            target_language=ld.target_language,
            certification_level=ld.certification_level,
            certification_score=ld.certification_score,
        ))
    for dm in data.domains:
        db.add(TalentDomain(
            talent_id=talent.id,
            domain_name=dm.domain_name,
            experience_years=dm.experience_years,
        ))
    for bc in data.blocked_clients:
        db.add(TalentBlockedClient(
            talent_id=talent.id,
            client_name=bc.client_name,
        ))

    db.add(AuditLog(
        entity_type="talent",
        entity_id=talent.id,
        action="talent_created",
        new_values={"name": talent.name},
    ))
    db.commit()
    db.refresh(talent)
    return talent


@router.get("", response_model=list[TalentResponse])
def list_talents(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    return db.query(Talent).offset(skip).limit(limit).all()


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

    old_values = {}
    update_data = data.model_dump(exclude_unset=True)
    for k, v in update_data.items():
        old_values[k] = getattr(talent, k)
        setattr(talent, k, v)

    db.add(AuditLog(
        entity_type="talent",
        entity_id=talent.id,
        action="talent_updated",
        old_values=old_values,
        new_values=update_data,
    ))
    db.commit()
    db.refresh(talent)
    return talent


@router.delete("/{talent_id}", response_model=MessageResponse)
def deactivate_talent(talent_id: int, db: Session = Depends(get_db)):
    talent = db.query(Talent).filter(Talent.id == talent_id).first()
    if not talent:
        raise HTTPException(status_code=404, detail="talent not found")
    talent.is_active = False
    db.add(AuditLog(
        entity_type="talent",
        entity_id=talent.id,
        action="talent_deactivated",
    ))
    db.commit()
    return MessageResponse(message=f"talent {talent_id} deactivated")
