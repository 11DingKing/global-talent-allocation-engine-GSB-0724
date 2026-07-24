from fastapi import FastAPI
from app.core.config import settings
from app.api.talents import router as talents_router
from app.api.projects import router as projects_router
from app.api.matches import router as matches_router
from app.api.plans import router as plans_router

app = FastAPI(
    title=settings.PROJECT_NAME,
    version="1.0.0",
    description="Global Language Talent Pool - Intelligent Matching Service",
)

app.include_router(talents_router, prefix=settings.API_V1_STR)
app.include_router(projects_router, prefix=settings.API_V1_STR)
app.include_router(matches_router, prefix=settings.API_V1_STR)
app.include_router(plans_router, prefix=settings.API_V1_STR)


@app.get("/health")
def health():
    return {"status": "ok", "service": settings.PROJECT_NAME}
