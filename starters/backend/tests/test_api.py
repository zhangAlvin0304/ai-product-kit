import json
import os
import tempfile
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

sandbox = tempfile.TemporaryDirectory()
os.environ.update(
    MODE="local",
    REST_BASE="",
    DB_FILE=str(Path(sandbox.name) / "db"),
    SESSION_SECRET="",
    MODEL_API_KEY="",
    INVITES="",
    ACCOUNT_IDS="",
    MODEL_FORMAT="",
    PROXY_SECRET="",
    DAILY_LIMIT="20",
    PYTHON_DOTENV_DISABLED="1",
)
import main
import smoke


@pytest.fixture
def c(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_FILE", str(tmp_path / "db"))
    monkeypatch.setattr(main, "db", main.Store())
    main.tries.clear()
    return TestClient(main.app)


def send(c, text="找不到导出"):
    return c.post("/api/generate", json={"text": text})


def test_saved(c):
    rid = send(c).json()["id"]
    assert c.get("/api/history/" + rid).json()["demo"]
    assert len(c.get("/api/history").json()["items"]) == 1


def test_bad_input(c):
    for invalid in ["  ", "x" * 2001]:
        assert send(c, invalid).status_code == 422
    assert c.post("/api/generate", content=b"test").status_code == 415


def test_invites(c, monkeypatch):
    monkeypatch.setattr(main, "codes", ["a", "b"])
    assert send(c).status_code == 401
    assert c.post("/api/login", json={"code": "a"}).status_code == 200
    rid = send(c).json()["id"]
    old = c.cookies.get(main.cookie)
    assert c.post("/api/logout", json={}).status_code == 200
    c.cookies.set(main.cookie, old)
    assert send(c).status_code == 401
    c.cookies.clear()
    c.post("/api/login", json={"code": "b"})
    assert c.get("/api/history/" + rid).status_code == 404
    assert c.get("/api/history").json()["items"] == []


def test_throttle(c):
    for i in range(8):
        assert c.post("/api/login", json={"code": "wrong"}).status_code == 403
    assert c.post("/api/login", json={"code": "wrong"}).status_code == 429


def test_origin(c, monkeypatch):
    monkeypatch.setattr(main, "proxy", "bridge")
    assert send(c).status_code == 403
    assert c.get("/api/history", headers={"x-proxy-key": "bridge"}).status_code == 200


def test_budget(c, monkeypatch):
    monkeypatch.setattr(main, "limit", 1)
    assert send(c).status_code == 200
    assert send(c).status_code == 429


def test_events(c, monkeypatch):
    def stream():
        return c.post("/api/stream", json={"text": "a"}).text

    assert "event: done" in stream()
    monkeypatch.setenv("MODEL_API_KEY", "invalid")
    assert "event: error" in stream()


def test_model_contract(c, monkeypatch):
    for k, v in {
        "MODEL_BASE": "https://unit.invalid/v1",
        "MODEL_NAME": "test",
        "MODEL_API_KEY": "dummy",
    }.items():
        monkeypatch.setenv(k, v)
    attempts = []

    def provider(url, **kw):
        attempts.append(url)
        if len(attempts) == 1:
            raise httpx.ConnectError("busy")
        data = {
            "id": "fixture",
            "choices": [
                {
                    "message": {
                        "content": json.dumps({"action": "test", "measure": "try"})
                    }
                }
            ],
            "usage": {"completion_tokens": 7},
        }
        return httpx.Response(200, request=httpx.Request("POST", url), json=data)

    monkeypatch.setattr(httpx, "post", provider)
    meta = smoke.probe()
    assert meta["retries"] == 1 and meta["persisted"] and meta["output_tokens"] == 7
    monkeypatch.setattr(
        httpx,
        "post",
        lambda url, **kw: httpx.Response(
            200, request=httpx.Request("POST", url), json={}
        ),
    )
    assert send(c).status_code == 502


def test_postgrest_filters(c, monkeypatch):
    monkeypatch.setenv("REST_BASE", "https://db.invalid/rest")
    monkeypatch.setenv("REST_TOKEN", "dummy")
    store = main.Store()
    requests = []

    def remote(method, url, **kw):
        requests.append(kw)
        return httpx.Response(200, request=httpx.Request(method, url), json=[])

    monkeypatch.setattr(httpx, "request", remote)
    rid = store.write("one", {})
    store.rows("two", rid)
    assert requests[-1]["params"]["owner"] == "eq.two"
    store.revoke("two", rid)
    assert requests[-1]["params"]["kind"] == "eq.session"


def test_me_and_storage(c):
    rid = send(c).json()["id"]
    info = c.get("/api/me").json()
    assert info["generated"] == 1 and info["remaining"] == 19 and info["ready"]
    assert main.db.internal_lookup(rid)["owner"] == "local"
    assert main.db.get("unrelated", rid) is None


def test_revoke_code(c, monkeypatch):
    monkeypatch.setattr(main, "codes", ["first"])
    c.post("/api/login", json={"code": "first"})
    monkeypatch.setattr(main, "codes", ["second"])
    assert c.get("/api/me").status_code == 401


def test_local_stable_key(c, monkeypatch):
    monkeypatch.setenv("INVITES", "test")
    assert main.session_key() == main.session_key()


def test_interrupted(c):
    rid = main.db.write("local", {"state": "running", "text": "恢复"}, "job")
    assert c.get("/api/jobs/" + rid).json()["state"] == "interrupted"
    assert c.get("/api/me").json()["remaining"] == 20


def test_hint(c):
    from engine import Plan, review_hint

    assert review_hint(Plan(action="优化入口位置", measure="用户找不到入口"))
    assert not review_hint(
        Plan(action="将入口放到顶部栏", measure="比较首次找到入口的时长")
    )
