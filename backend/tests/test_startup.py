import json

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app


@pytest.fixture
def install(tmp_path, monkeypatch):
    """A complete install in a temp dir with the startup checks switched on."""
    cred = tmp_path / "config" / "credentials"
    cred.mkdir(parents=True)
    (cred / "access.json").write_text(json.dumps({"password": "pw"}))
    (cred / "llm.json").write_text(json.dumps({"api_key": "fake-key"}))
    (cred / "session.json").write_text(json.dumps({"secret": "cd" * 32}))
    (tmp_path / "data" / "projects").mkdir(parents=True)
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path / "config")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setenv("FABLEFEST_STARTUP_CHECKS", "on")
    return tmp_path


def test_starts_when_complete(install):
    with TestClient(app) as c:
        assert c.get("/api/health").json() == {"ok": True}


@pytest.mark.parametrize("missing", ["access", "llm", "session"])
def test_refuses_without_a_credential(install, missing):
    (install / "config" / "credentials" / f"{missing}.json").unlink()
    with pytest.raises(RuntimeError, match=f"{missing}.json"):
        with TestClient(app):
            pass


def test_refuses_without_the_database(install):
    (install / "data" / "projects").rmdir()
    with pytest.raises(RuntimeError, match="database"):
        with TestClient(app):
            pass


def test_env_vars_do_not_override_credentials(install, monkeypatch):
    for name in ("LLM_API_KEY", "COMFY_API_KEY", "FABLEFEST_PASSWORD"):
        monkeypatch.setenv(name, "from-env")
    from app import auth

    assert config.llm_config()["api_key"] == "fake-key"
    assert "api_key" not in config.comfy_config()
    assert auth.password() == "pw"


def test_every_route_is_under_api_and_health_is_public(monkeypatch):
    monkeypatch.setenv("FABLEFEST_AUTH", "on")
    assert all(r.path.startswith("/api") for r in app.routes)
    c = TestClient(app)
    assert c.get("/api/health").status_code == 200
    assert c.get("/api/openapi.json").status_code == 401  # docs need the password
    for old in ("/docs", "/openapi.json", "/redoc"):
        assert c.get(old).status_code == 404
