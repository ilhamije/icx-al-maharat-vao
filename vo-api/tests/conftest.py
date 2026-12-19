import os

# Must be set before the app is imported. Tests never touch Postgres, the network or a model.
os.environ["VO_DATABASE_URL"] = "sqlite+aiosqlite://"
os.environ["VO_JWT_SECRET"] = "test-secret-test-secret-test-secret-0123456789"
os.environ["VO_COOKIE_SECURE"] = "false"
# Never from a developer's own vo-api/.env (2026-12-18, review): with the sync mirror, the source or a model key there, a test could reach the
# real mirror or a paid model, and a test that expects "not configured" failed for a reason unrelated to the code. Environment variables win
# over the .env file, so these are blank and off whatever it says; a test that needs one sets it on the settings object itself.
for _key in ("VO_SYNC_SOURCE_URL", "VO_SYNC_SOURCE_DB", "VO_SYNC_SOURCE_KEY", "VO_SYNC_MIRROR_URL", "VO_SYNC_MIRROR_DB", "VO_SYNC_MIRROR_KEY",
             "VO_ANTHROPIC_API_KEY", "VO_SMTP_HOST"):
    os.environ[_key] = ""
for _key in ("VO_CHAT_ENABLED", "VO_CHAT_DOCUMENTS_ENABLED", "VO_ALERTS_ENABLED", "VO_ROUTINES_ENABLED"):
    os.environ[_key] = "false"

import socket  # noqa: E402

import httpx  # noqa: E402
import pytest  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import NullPool, StaticPool  # noqa: E402

from app.db import Base, get_session  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402
from app.permissions import Role  # noqa: E402
from app.security import hash_password  # noqa: E402

PASSWORD = "correct horse battery"


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """No test opens a network connection (2026-12-18, review): the fakes and mock transports answer everything, so a connection is a bug
    that would reach a real mirror, Odoo or model. Local pipes (AF_UNIX, the event loop's own) are left alone."""
    real_connect, real_connect_ex = socket.socket.connect, socket.socket.connect_ex

    def refuse(sock, address):
        if sock.family in (socket.AF_INET, socket.AF_INET6):
            raise RuntimeError(f"a test tried to open a network connection to {address!r}")

    def connect(sock, address):
        refuse(sock, address)
        return real_connect(sock, address)

    def connect_ex(sock, address):
        refuse(sock, address)
        return real_connect_ex(sock, address)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)


# Opt-in, for a developer only (2026-12-18): VO_TEST_PG_URL runs the database tests on a THROWAWAY Postgres instead of SQLite, because
# SQLite lets through what production refuses (a run's "scheduled" did not fit String(8); savepoints and time zones differ too). Every test
# drops and recreates all tables, so never point it at a database you care about. Use a Unix socket, e.g.
# postgresql+asyncpg://vo@/vo?host=/path/to/socket/dir : the network guard above blocks TCP, also to 127.0.0.1.
TEST_PG_URL = os.environ.get("VO_TEST_PG_URL", "")


@pytest.fixture
async def sessionmaker():
    if TEST_PG_URL:
        engine = create_async_engine(TEST_PG_URL, poolclass=NullPool)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
    else:
        engine = create_async_engine(
            "sqlite+aiosqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
        )
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    sm = async_sessionmaker(engine, expire_on_commit=False)

    async def _override():
        async with sm() as s:
            yield s

    app.dependency_overrides[get_session] = _override
    yield sm
    app.dependency_overrides.clear()
    await engine.dispose()


@pytest.fixture
async def client(sessionmaker):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.fixture
def make_user(sessionmaker):
    async def _make(role: Role, email: str | None = None, **kw) -> User:
        async with sessionmaker() as s:
            u = User(
                email=email or f"{role.value}@example.com",
                full_name=f"Test {role.value}",
                password_hash=hash_password(PASSWORD),
                role=role.value,
                **kw,
            )
            s.add(u)
            await s.commit()
            return u

    return _make


@pytest.fixture
def login(client):
    async def _login(email: str, password: str = PASSWORD) -> httpx.Response:
        return await client.post("/auth/login", json={"email": email, "password": password})

    return _login


def bearer(resp: httpx.Response) -> dict[str, str]:
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}
