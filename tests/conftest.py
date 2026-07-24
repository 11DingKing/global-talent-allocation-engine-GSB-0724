import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool

from app.db.session import Base
from app.models.models import (
    Talent, TalentLanguageDirection, TalentDomain, TalentBlockedClient,
    Project, CapacityAllocation, MatchTask, PublishedPlan, AuditLog,
)


def _sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


@pytest.fixture(scope="function")
def db_engine():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    event.listen(engine, "connect", _sqlite_pragma)
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture(scope="function")
def db(db_engine):
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=db_engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "integration: marks tests as integration tests (require Docker)"
    )


def pytest_addoption(parser):
    parser.addoption(
        "--run-integration",
        action="store_true",
        default=False,
        help="run integration tests (require Docker with PostgreSQL 16 and Redis 7 containers)",
    )


def pytest_collection_modifyitems(config, items):
    if not config.getoption("--run-integration"):
        skip_integration = pytest.mark.skip(reason="need --run-integration option to run")
        for item in items:
            if "integration" in item.keywords:
                item.add_marker(skip_integration)


@pytest.fixture(scope="session")
def docker_available():
    try:
        import docker
        client = docker.from_env()
        client.ping()
        return True
    except Exception:
        return False


@pytest.fixture(scope="session")
def pg_container(docker_available):
    if not docker_available:
        pytest.skip("Docker not available")
    from testcontainers.postgres import PostgresContainer
    with PostgresContainer("postgres:16", driver="psycopg2") as container:
        yield container


@pytest.fixture(scope="session")
def redis_container(docker_available):
    if not docker_available:
        pytest.skip("Docker not available")
    from testcontainers.redis import RedisContainer
    with RedisContainer("redis:7-alpine") as container:
        yield container


@pytest.fixture(scope="function")
def pg_engine(pg_container):
    url = pg_container.get_connection_url()
    engine = create_engine(url, pool_pre_ping=True, future=True)
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture(scope="function")
def pg_db(pg_engine):
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=pg_engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(scope="function")
def redis_client(redis_container):
    import redis
    host = redis_container.get_container_host_ip()
    port = redis_container.get_exposed_port(6379)
    r = redis.Redis(host=host, port=int(port), decode_responses=True)
    r.ping()
    yield r
    r.flushall()
    r.close()


@pytest.fixture(scope="function")
def celery_worker(redis_container, pg_engine):
    from app.workers.celery_app import celery_app as capp
    host = redis_container.get_container_host_ip()
    port = redis_container.get_exposed_port(6379)
    broker = f"redis://{host}:{port}/0"
    capp.conf.update(
        broker_url=broker,
        result_backend=broker,
        task_always_eager=False,
        task_eager_propagates=False,
        worker_prefetch_multiplier=1,
        task_acks_late=True,
    )
    import app.workers.tasks as tasks_mod
    tasks_mod.engine = pg_engine
    tasks_mod.SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=pg_engine)

    from celery.contrib.testing.worker import start_worker
    with start_worker(capp, perform_ping_check=False, loglevel="error"):
        import time
        time.sleep(1)
        yield capp

    capp.conf.update(
        broker_url="memory://",
        result_backend="cache+memory://",
    )
