"""Run one HTTP contract against disposable local SQLite and PostgreSQL."""

import argparse
import base64
import hashlib
import hmac
import os
import secrets
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]


def wait(url):
    for _ in range(100):
        try:
            if httpx.get(url, timeout=2, trust_env=False).is_success:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.2)
    raise RuntimeError("服务未就绪 " + url)


def contract(base, env, folder):
    import socket

    with socket.socket() as sk:
        sk.bind(("127.0.0.1", 0))
        port = sk.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    code = secrets.token_hex(14)
    other = secrets.token_hex(14)
    prev = None

    def post(c, path, **data):
        return c.post("/api/" + path, json=data)

    for i in range(3):
        if i == 2:
            code = secrets.token_hex(14)
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "service:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--log-level",
                "error",
            ],
            cwd=ROOT / "starters/backend",
            env=dict(
                env,
                INVITES=code + "," + other,
                ACCOUNT_IDS="primary,secondary",
                DB_FILE=str(folder / "data.db"),
                MODE="local",
                DAILY_LIMIT="3",
                PYTHON_DOTENV_DISABLED="1",
                PATH=os.environ["PATH"],
            ),
        )
        try:
            wait(url + "/health")
            with httpx.Client(base_url=url, trust_env=False) as client:
                if prev:
                    client.cookies.update(prev)
                    assert client.get("/api/me").status_code == (401 if i == 2 else 200)
                assert post(client, "login", code=code).is_success
                if not i:
                    assert post(client, "generate", text="关闭").status_code == 404
                    rid = (
                        post(
                            client,
                            "jobs",
                            text="导出",
                            request_id=secrets.token_hex(16),
                        )
                        .raise_for_status()
                        .json()["id"]
                    )
                    for _ in range(80):
                        value = client.get("/api/jobs/" + rid).raise_for_status().json()
                        if value["state"] == "done":
                            break
                        time.sleep(0.1)
                    item = value["result"]
                    data = dict(text="登录", request_id=secrets.token_hex(16))
                    job = post(client, "jobs", **data).raise_for_status().json()["id"]
                    assert post(client, "jobs", **data).json()["id"] == job
                    for _ in range(80):
                        value = client.get("/api/jobs/" + job).raise_for_status().json()
                        if value["state"] == "done":
                            break
                        time.sleep(0.1)
                    assert value["state"] == "done"
                    cancelled = post(
                        client, "jobs", request_id=secrets.token_hex(16), text="取消"
                    ).json()["id"]
                    assert (
                        post(client, "jobs/" + cancelled + "/cancel").json()["state"]
                        == "cancelled"
                    )
                assert client.get("/api/me").json()["remaining"] == 0
                assert (
                    post(
                        client,
                        "jobs",
                        request_id=secrets.token_hex(16),
                        text="超过限额",
                    ).status_code
                    == 429
                )
                assert len(client.get("/api/history").json()["items"]) == 2
                assert client.get("/api/history/" + item["id"]).json()["text"] == "导出"
                assert (
                    client.get("/api/jobs/" + cancelled).json()["state"] == "cancelled"
                )
                prev = httpx.Cookies(client.cookies)
                with httpx.Client(base_url=url, trust_env=False) as second:
                    post(second, "login", code=other).raise_for_status()
                    assert second.get("/api/history/" + item["id"]).status_code == 404
                    assert second.get("/api/jobs/" + job).status_code == 404
                    assert post(second, "jobs/" + job + "/cancel").status_code == 404
                    old = httpx.Cookies(second.cookies)
                    post(second, "logout").raise_for_status()
                    second.cookies.update(old)
                    assert second.get("/api/me").status_code == 401
        finally:
            proc.terminate()
            proc.wait(timeout=15)
    print(base, "✓ 读写、任务、取消、幂等、额度、越权、退出、重启和换码", flush=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--context")
    p.add_argument("--sqlite-only", action="store_true")
    args = p.parse_args()

    def docker(*cmd, stdin=None, optional=False):
        pr = subprocess.run(
            ["docker"]
            + (["--context", args.context] if args.context else [])
            + list(cmd),
            input=stdin,
            text=True,
            capture_output=True,
            timeout=150,
        )
        if pr.returncode and not optional:
            raise RuntimeError("Docker 操作未完成 " + cmd[0])
        return pr.stdout.strip()

    with tempfile.TemporaryDirectory() as folder:
        contract("SQLite", {}, Path(folder))
    if args.sqlite_only:
        return
    assert docker(
        "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"
    ).startswith("unix://")
    net = "kit-test-" + secrets.token_hex(6)
    db = net + "-pg"
    api = net + "-rest"
    password = secrets.token_hex(16)
    key = secrets.token_hex(32)
    docker("network", "create", net)
    try:
        docker(
            "run",
            "--name",
            db,
            "--network",
            net,
            "--rm",
            "-d",
            "-e",
            "POSTGRES_PASSWORD=" + password,
            "postgres:16-alpine",
        )
        for _ in range(100):
            if "accepting connections" in docker(
                "exec", db, "pg_isready", "-U", "postgres", optional=True
            ):
                break
            time.sleep(0.3)
        sql = (
            (ROOT / "starters/backend/init.sql").read_text()
            + """
create role guest nologin;
create role kit_service nologin;
grant usage on schema public to kit_service, guest;
grant select,insert,update,delete on public.pilot_records to kit_service;
create policy backend_only on public.pilot_records to kit_service using (true) with check (true);
"""
        )
        docker(
            "exec",
            "-i",
            db,
            "psql",
            "-U",
            "postgres",
            "-v",
            "ON_ERROR_STOP=1",
            stdin=sql,
        )
        docker(
            "run",
            "--name",
            api,
            "--network",
            net,
            "--rm",
            "-d",
            "-p",
            "127.0.0.1::3000",
            "-e",
            "PGRST_DB_URI=postgres://postgres:"
            + password
            + "@"
            + db
            + ":5432/postgres",
            "-e",
            "PGRST_DB_ANON_ROLE=guest",
            "-e",
            "PGRST_JWT_SECRET=" + key,
            "postgrest/postgrest:v12.2.8",
        )
        url = "http://" + docker("port", api, "3000/tcp")
        wait(url + "/")
        assert httpx.get(url + "/pilot_records").status_code in (401, 403, 404)

        def enc(v):
            return base64.urlsafe_b64encode(v).decode().rstrip("=")

        body = (
            enc(b'{"alg":"HS256","typ":"JWT"}') + "." + enc(b'{"role":"kit_service"}')
        )
        token = (
            body + "." + enc(hmac.digest(key.encode(), body.encode(), hashlib.sha256))
        )
        with tempfile.TemporaryDirectory() as folder:
            contract(
                "PostgreSQL + PostgREST",
                dict(REST_BASE=url, REST_TOKEN=token),
                Path(folder),
            )
    finally:
        docker("rm", "-f", api, db, optional=True)
        docker("network", "rm", net, optional=True)


if __name__ == "__main__":
    main()
