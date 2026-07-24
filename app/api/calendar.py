from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.schemas import CapacityCalendarResponse
from app.services.capacity import CapacityError, get_capacity_calendar

router = APIRouter(prefix="/calendar", tags=["capacity"])


@router.get("/talents/{talent_id}", response_model=CapacityCalendarResponse)
def talent_calendar(
    talent_id: int,
    weeks_back: int = Query(4, ge=0, le=52),
    weeks_forward: int = Query(12, ge=0, le=104),
    db: Session = Depends(get_db),
):
    try:
        return get_capacity_calendar(db, talent_id, weeks_back, weeks_forward)
    except CapacityError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
