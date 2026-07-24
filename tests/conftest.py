"""Pytest fixtures.

Tests run against a real PostgreSQL 16 database (schema created from the SQLAlchemy
metadata for speed) and execute Celery tasks eagerly in-process, so no broker/worker
is required. Point ``TEST_DATABASE_URL`` at a Postgres 16 instance; it defaults to the
docker test container used during development.
"""
import os

os.environ.setdefault("CELERY_TASK_ALWAYS_EAGER", "true")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg2://postgres:postgres@localhost:55439/talent_engine_test",
)
os.environ["DATABASE_URL"] = TEST_DATABASE_URL

from app.db.session import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.workers import celery_app as celery_module  # noqa: E402

# Force eager execution regardless of load order.
celery_module.celery_app.conf.task_always_eager = True
celery_module.celery_app.conf.task_eager_propagates = True

engine = create_engine(TEST_DATABASE_URL, future=True)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)


@pytest.fixture(scope="session", autouse=True)
def _schema():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture(autouse=True)
def _clean_tables():
    """Truncate all tables between tests for isolation."""
    yield
    with engine.begin() as conn:
        tables = ",".join(t.name for t in reversed(Base.metadata.sorted_tables))
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture
def db():
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def client():
    def _get_db_override():
        session = TestingSessionLocal()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = _get_db_override
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
