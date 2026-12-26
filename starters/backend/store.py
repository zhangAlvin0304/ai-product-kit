"""One ownership boundary shared by SQLite and PostgREST."""

import json
import os
import re
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

import httpx


class Store:
    def __init__(self):
        self.path = Path(os.getenv("DB_FILE", "data/tasks.db"))
        self.url = os.getenv("REST_BASE", "").rstrip("/")
        self.prefix = os.getenv("TABLE_PREFIX", "pilot")
        self.token = os.getenv("REST_TOKEN", "")
        if not re.fullmatch("[a-z][a-z0-9_]{1,30}", self.prefix):
            raise ValueError("TABLE_PREFIX 无效")
        if self.url:
            local = os.getenv("MODE", "local") == "local" and re.fullmatch(
                r"http://(?:127\.0\.0\.1|localhost|rest):[0-9]{1,5}", self.url
            )
            if not self.token or not (local or self.url.startswith("https://")):
                raise ValueError("请配置 REST_TOKEN 和 HTTPS 地址")
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.db() as db:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS records(id TEXT PRIMARY KEY, owner TEXT, kind TEXT, created INTEGER, payload TEXT)"
                )
                db.execute(
                    "CREATE INDEX IF NOT EXISTS lookup ON records(owner,kind,created)"
                )

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def remote(self, method, **kwargs):
        r = httpx.request(
            method,
            self.url + "/" + self.prefix + "_records",
            headers={
                "Authorization": "Bearer " + self.token,
                "Prefer": "return=minimal",
            },
            timeout=10,
            **kwargs,
        )
        r.raise_for_status()
        return r.json() if method == "GET" else None

    def write(self, owner, payload, kind="task", rid=None):
        row = {
            "id": rid or uuid.uuid4().hex,
            "owner": owner,
            "kind": kind,
            "created": int(time.time() * 1000),
            "payload": payload,
        }
        if self.url:
            self.remote("POST", json=row)
        else:
            with self.db() as db:
                db.execute(
                    "INSERT INTO records VALUES(:id,:owner,:kind,:created,:payload)",
                    {**row, "payload": json.dumps(payload)},
                )
        return row["id"]

    def rows(self, owner, rid=None, kind="task", since=0, limit=30):
        if self.url:
            params = {
                "owner": "eq." + owner,
                "kind": "eq." + kind,
                "order": "created.desc,id.desc",
                "created": "gte." + str(since),
                "limit": str(limit),
            }
            if rid:
                params["id"] = "eq." + rid
            return self.remote("GET", params=params)
        with self.db() as db:
            rows = db.execute(
                "SELECT * FROM records WHERE owner=? AND kind=? AND created>=? AND (? IS NULL OR id=?) ORDER BY created DESC,id DESC LIMIT ?",
                (owner, kind, since, rid, rid, limit),
            )
            return [{**r, "payload": json.loads(r["payload"])} for r in rows]

    def revoke(self, owner, rid):
        if self.url:
            self.remote(
                "DELETE",
                params={
                    "owner": "eq." + owner,
                    "kind": "eq.session",
                    "id": "eq." + rid,
                },
            )
        else:
            with self.db() as db:
                db.execute(
                    "DELETE FROM records WHERE owner=? AND kind='session' AND id=?",
                    (owner, rid),
                )

    def ping(self):
        if self.url:
            self.remote("GET", params={"select": "id", "limit": "1"})
        else:
            with self.db() as db:
                db.execute("SELECT 1").fetchone()
        return True

    def daily(self, owner, kind="task", maximum=500):
        midnight = int(time.time() // 86400) * 86400000
        return len(self.rows(owner, kind=kind, since=midnight, limit=maximum))

    def touch(self, owner):
        if not self.rows(owner, kind="profile", limit=1):
            self.write(owner, {"first_seen": int(time.time())}, "profile")

    def get(self, owner, rid):
        rows = self.rows(owner, rid)
        return rows[0] if rows else None

    def internal_lookup(self, rid):
        if not re.fullmatch("[0-9a-f]{32}", rid):
            return None
        if self.url:
            rows = self.remote(
                "GET", params={"id": "eq." + rid, "kind": "eq.task", "limit": "1"}
            )
            return rows[0] if rows else None
        with self.db() as db:
            row = db.execute(
                "SELECT * FROM records WHERE id=? AND kind='task'", (rid,)
            ).fetchone()
            return {**row, "payload": json.loads(row["payload"])} if row else None

    def update_job(self, owner, rid, payload):
        if self.url:
            self.remote(
                "PATCH",
                params={"id": "eq." + rid, "kind": "eq.job", "owner": "eq." + owner},
                json={"payload": payload},
            )
        else:
            with self.db() as db:
                db.execute(
                    "UPDATE records SET payload=? WHERE id=? AND kind='job' AND owner=?",
                    (json.dumps(payload), rid, owner),
                )
