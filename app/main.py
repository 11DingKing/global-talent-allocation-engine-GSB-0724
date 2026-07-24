from fastapi import FastAPI

from app.api import audit, calendar, matches, plans, projects, talents
from app.core.config import settings

app = FastAPI(
    title=settings.PROJECT_NAME,
    version="1.0.0",
    description=(
        "Backend intelligent matching service for a global language talent pool. "
        "Hard filters + weighted scoring, atomic capacity reservation, and full auditing."
    ),
)

for router in (
    talents.router,
    projects.router,
    matches.router,
    plans.router,
    calendar.router,
    audit.router,
):
    app.include_router(router, prefix=settings.API_V1_STR)


@app.get("/health", tags=["health"])
def health():
    return {"status": "ok", "service": settings.PROJECT_NAME}
