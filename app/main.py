from fastapi import FastAPI

from app.api import allocations, audit, calendar, matches, projects, talents
from app.config import get_settings

settings = get_settings()

app = FastAPI(
    title="Global Talent Allocation Engine",
    version="1.0.0",
    description="Intelligent matching service for global language talent serving Chinese enterprises going overseas.",
)

app.include_router(talents.router, prefix=settings.api_prefix)
app.include_router(projects.router, prefix=settings.api_prefix)
app.include_router(matches.router, prefix=settings.api_prefix)
app.include_router(allocations.router, prefix=settings.api_prefix)
app.include_router(calendar.router, prefix=settings.api_prefix)
app.include_router(audit.router, prefix=settings.api_prefix)


@app.get("/healthz", tags=["meta"])
def healthz():
    return {"status": "ok"}


@app.get("/", tags=["meta"])
def root():
    return {
        "service": "global-talent-allocation-engine",
        "version": "1.0.0",
        "docs": "/docs",
        "api_prefix": settings.api_prefix,
    }
