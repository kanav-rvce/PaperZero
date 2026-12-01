"""Test infrastructure.  Two isolated databases are built from the real SQL files:
   paperzero_test : fully seeded (same seed as the demo)       -> database / API / security tests
   paperzero_e2e  : reference data + 1 admin only               -> the end-to-end lifecycle scenario
"""
import os, tempfile, random
import pytest

_KS = tempfile.mkdtemp(prefix="pz-keystore-")
os.environ["PZ_KEYSTORE_DIR"] = _KS


def use_db(name: str):
    os.environ["PZ_DB_NAME"] = name
    from app.core import config
    config.get_settings.cache_clear()
    from app.db import session
    session.reset_engines()


@pytest.fixture(scope="session")
def seeded():
    use_db("paperzero_test")
    from app import seed
    seed.main(reset=True)
    yield "paperzero_test"


@pytest.fixture(scope="session")
def client(seeded):
    use_db("paperzero_test")
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app)


@pytest.fixture(scope="session")
def tokens(client):
    from app.core.demo_accounts import demo_password
    out = {}
    for u in ["admin", "auth1", "auth2", "setter1", "setter2", "setter3", "setter4", "setter5", "reviewer1", "reviewer2", "reviewer3", "reviewer4",
             "reviewer5", "reviewer6", "reviewer7", "reviewer8", "auditor1", "auditor2", "release1", "release2", "release3", "release4"]:
        r = client.post("/api/auth/login", json={"username": u, "password": demo_password(u), "device": f"pytest-{u}"})
        if r.status_code == 200:
            out[u] = r.json()["access_token"]
    return out


@pytest.fixture
def H(tokens):
    return lambda u: {"Authorization": f"Bearer {tokens[u]}"}


@pytest.fixture
def owner(seeded):
    """Raw owner-role transaction that is ALWAYS rolled back (test isolation for pure-SQL tests)."""
    use_db("paperzero_test")
    from app.db.session import engine
    from sqlalchemy import text
    with engine("owner").connect() as conn:
        trans = conn.begin()
        conn.execute(text("SELECT set_config('paperzero.seed_clock','',false)"))
        yield conn
        trans.rollback()


@pytest.fixture(scope="session")
def uid(seeded):
    use_db("paperzero_test")
    from app.db.session import engine
    from sqlalchemy import text
    with engine("owner").connect() as c:
        return {r[0]: r[1] for r in c.execute(text("SELECT username, id FROM users"))}
