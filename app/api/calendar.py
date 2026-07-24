from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.talent import Talent
from app.services.capacity import get_talent_calendar
from app.services.timeutil import weeks_in_range

router = APIRouter(prefix="/calendar", tags=["calendar"])


@router.get("/talent/{talent_id}")
def talent_calendar(
    talent_id: str,
    weeks: int = 8,
    start: date | None = None,
    db: Session = Depends(get_db),
):
    t = db.get(Talent, talent_id)
    if t is None:
        raise HTTPException(404, "talent_not_found")
    start_date = start or date.today()
    end_date = start_date + timedelta(weeks=weeks)
    entries = get_talent_calendar(db, t, start=start_date, end=end_date)
    return {
        "talent_id": t.id,
        "timezone": t.timezone,
        "weekly_capacity_hours": t.weekly_capacity_hours,
        "weeks": entries,
    }
