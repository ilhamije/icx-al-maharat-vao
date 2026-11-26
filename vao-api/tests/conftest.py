import os

# Must be set before the app is imported. Tests never touch Postgres, the network or a model.
os.environ["VAO_DATABASE_URL"] = "sqlite+aiosqlite://"
os.environ["VAO_JWT_SECRET"] = "test-secret-test-secret-test-secret-0123456789"
os.environ["VAO_COOKIE_SECURE"] = "false"

import httpx  # noqa: E402
import pytest  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.db import Base, get_session  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402
from app.permissions import Role  # noqa: E402
from app.security import hash_password  # noqa: E402

PASSWORD = "correct horse battery"


@pytest.fixture
async def sessionmaker():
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
