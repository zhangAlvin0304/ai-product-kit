"""One service process per deployment."""

import hashlib
import hmac
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
from collections import defaultdict
from pathlib import Path
from typing import Annotated

from dotenv import load_dotenv
from engine import ProviderError, generate
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from product import Inputs, encode
from pydantic import BaseModel, ConfigDict, Field, model_validator
from store import Store

load_dotenv()
prod = os.getenv("MODE", "local") == "production"


def session_key():
    secret = os.getenv("SESSION_SECRET")
    if secret or prod:
        return secret or ""
    if not os.getenv("INVITES"):
        return secrets.token_hex(32)
    path = Path(os.getenv("DB_FILE", "data/tasks.db")).with_suffix(".session.key")
    path.parent.mkdir(exist_ok=True, parents=True)
    try:
        with os.fdopen(
            os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w"
        ) as f:
            f.write(secrets.token_hex(32))
    except FileExistsError:
        pass
    value = path.read_text().strip()
    if len(value) < 32:
        raise RuntimeError("本地会话密钥损坏，请恢复备份")
    return value


key = session_key()
proxy = os.getenv("PROXY_SECRET", "")
codes = [c.strip() for c in os.getenv("INVITES", "").split(",") if c.strip()]
accounts = (
    [x.strip() for x in os.getenv("ACCOUNT_IDS", "").split(",")]
    if os.getenv("ACCOUNT_IDS")
    else []
)
if (
    len(set(codes)) != len(codes)
    or accounts
    and (
        len(accounts) != len(codes)
        or len(set(accounts)) != len(accounts)
        or not all(re.fullmatch("[A-Za-z0-9_-]{1,64}", a) for a in accounts)
    )
):
    raise RuntimeError("请为邀请码提供一一对应的唯一账号")


def account(code):
    if accounts:
        return hashlib.sha256(
            ("user/" + db.prefix + "/" + accounts[codes.index(code)]).encode()
        ).hexdigest()
    return digest("access/" + code)


limit = int(os.getenv("DAILY_LIMIT", "20"))
if os.getenv("MODE", "local") not in ("local", "production") or not 0 < limit <= 500:
    raise RuntimeError("检查运行模式及每日额度")
if prod and (
    min(len(key), len(proxy)) < 32
    or not codes
    or min(map(len, codes)) < 12
    or not all(
        os.getenv(k) for k in ("REST_BASE", "MODEL_API_KEY", "MODEL_BASE", "MODEL_NAME")
    )
):
    raise RuntimeError("缺少生产配置")
db = Store()
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
lock = threading.RLock()
tries = defaultdict(list)
cookie = "pilot_sid"


def digest(v):
    return hmac.digest(key.encode(), v.encode(), "sha256").hex()


def identity(request: Request):
    if not prod and not codes:
        return ("local", "")
    token = request.cookies.get(cookie, "")
    if re.fullmatch("[0-9a-f]{64}\\.[0-9a-f]{32}\\.[0-9a-f]{64}", token):
        owner, rid, signature = token.split(".")
        if hmac.compare_digest(signature, digest(owner + "." + rid)):
            rows = db.rows(
                owner, rid, "session", since=int((time.time() - 86400) * 1000)
            )
            if rows and any(
                hmac.compare_digest(account(code), owner)
                and hmac.compare_digest(
                    rows[0]["payload"].get("version", ""), digest("version/" + code)
                )
                for code in codes
            ):
                return owner, rid
    raise HTTPException(401, "请登录")


User = Annotated[tuple, Depends(identity)]


@app.middleware("http")
async def boundary(request: Request, call_next):
    if (
        proxy
        and request.url.path != "/health"
        and not hmac.compare_digest(
            request.headers.get("x-proxy-key", "").encode(), proxy.encode()
        )
    ):
        return JSONResponse({"detail": "来源未授权"}, 403)
    if (
        request.method == "POST"
        and request.headers.get("content-type", "").split(";")[0] != "application/json"
    ):
        return JSONResponse({"detail": "需要 JSON"}, 415)
    try:
        r = await call_next(request)
    except Exception:  # noqa: BLE001 - do not expose upstream errors at this public boundary
        return JSONResponse({"detail": "服务暂时不可用"}, 503)
    r.headers["Cache-Control"] = "no-store"
    return r


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"detail": "请检查输入长度与格式"}, 422)


class Login(BaseModel):
    code: str = Field(min_length=1, max_length=128)


@app.get("/api/contract")
def contract(user: User):
    schema = Inputs.model_json_schema()
    return {"fields": schema["properties"], "required": schema.get("required", [])}


class Submission(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    text: str = Field(min_length=1, max_length=8000)

    @model_validator(mode="before")
    @classmethod
    def normalize(cls, value):
        if not isinstance(value, dict):
            raise ValueError("需要输入对象")
        payload = dict(value)
        if "inputs" in payload:
            if "text" in payload:
                raise ValueError("请只选择一种输入格式")
            inputs = payload.pop("inputs")
        else:
            inputs = {"text": payload.get("text")}
        payload["text"] = encode(inputs)
        return payload


@app.get("/health")
def health():
    return {"ok": True, "ready": True}


@app.get("/api/me")
def me(user: User):
    return {
        "authenticated": bool(user[1]),
        "generated": db.daily(user[0]),
        "remaining": max(0, limit - db.daily(user[0], "attempt", limit)),
        "ready": db.ping(),
    }


@app.post("/api/login")
def login(data: Login, request: Request, response: Response):
    address = request.headers.get("x-pilot-client") if proxy else request.client.host
    t = time.monotonic()
    with lock:
        if len(tries) > 512:
            for client in list(tries):
                if not tries[client] or tries[client][-1] < t - 60:
                    tries.pop(client, None)
        tries[address] = [v for v in tries[address] if v > t - 60]
        if len(tries[address]) >= 8:
            raise HTTPException(429, "请稍后再试")
        tries[address].append(t)
    if not any(hmac.compare_digest(data.code.encode(), c.encode()) for c in codes):
        raise HTTPException(403, "邀请码无效")
    owner = account(data.code)
    with lock:
        tries.pop(address, None)
    db.touch(owner)
    rid = db.write(owner, {"version": digest("version/" + data.code)}, "session")
    body = owner + "." + rid
    response.set_cookie(
        cookie,
        body + "." + digest(body),
        httponly=True,
        secure=prod,
        samesite="strict",
        max_age=86400,
        path="/api",
    )
    return {"ok": True}


@app.post("/api/logout")
def logout(user: User, response: Response):
    if user[1]:
        db.revoke(*user)
    response.delete_cookie(cookie, path="/api")
    return {"ok": True}


@app.get("/api/history")
def history(user: User):
    return {
        "items": [
            {"id": r["id"], "created": r["created"], **r["payload"]}
            for r in db.rows(user[0])
        ],
        "login": bool(codes),
    }


@app.get("/api/history/{rid}")
def read(rid: str, user: User):
    if re.fullmatch("[a-f0-9]{32}", rid):
        rows = db.rows(user[0], rid)
        if rows:
            return rows[0]["payload"]
    raise HTTPException(404, "未找到记录")


def reserve(owner):
    with lock:
        if db.daily(owner, "attempt", limit) >= limit:
            raise HTTPException(429, "今日尝试次数已用完")
        db.write(owner, {}, "attempt")


def run(owner, text):
    result, usage = generate(text, live=prod)
    payload = {
        "text": text,
        **result,
        "review_hint": usage.get("review_hint", ""),
        "demo": usage["demo"],
    }
    return {"id": db.write(owner, payload), **payload}


def optional(path):
    if path in os.getenv("EXTRA_APIS", "").split(","):
        return app.post("/api/" + path)
    return lambda func: func


@optional("generate")
def submit(data: Submission, user: User):
    reserve(user[0])
    try:
        return run(user[0], data.text)
    except ProviderError as e:
        raise HTTPException(502, str(e)) from None


@optional("stream")
def stream(data: Submission, user: User):
    reserve(user[0])

    def events():
        yield 'event: progress\ndata: {"step":"处理中"}\n\n'
        try:
            output = run(user[0], data.text)
            yield (
                "event: done\ndata: " + json.dumps(output, ensure_ascii=False) + "\n\n"
            )
        except Exception:  # noqa: BLE001 - do not expose upstream errors at this public boundary
            yield 'event: error\ndata: {"detail":"执行未完成，请先刷新历史再重试"}\n\n'

    return StreamingResponse(
        events(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
    )


class Job(Submission):
    request_id: str = Field(pattern=r"^[0-9a-f]{32}$")


# One worker service per DB. A restart never silently resends a billable request.
running = {}
slots = threading.BoundedSemaphore(4)


def result_id(rid):
    return hashlib.sha256(("result/" + rid).encode()).hexdigest()[:32]


def get_job(owner, rid):
    if not re.fullmatch("[a-f0-9]{32}", rid):
        raise HTTPException(404, "未找到任务")
    records = db.rows(owner, rid, "job")
    if not records:
        raise HTTPException(404, "未找到任务")
    payload = records[0]["payload"]
    if payload["state"] in ("running", "queued") and rid not in running:
        saved = db.get(owner, result_id(rid))
        payload.update(
            state="done", result={"id": saved["id"], **saved["payload"]}
        ) if saved else payload.update(state="interrupted")
        db.update_job(owner, rid, payload)
    return {"id": rid, **payload}


def process(owner, rid, text):
    child = None
    try:
        with slots:
            with lock:
                if rid not in running:
                    return
                child = subprocess.Popen(
                    [sys.executable, str(Path(__file__).with_name("worker.py"))],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                )
                running[rid] = child
                db.update_job(owner, rid, {"state": "running", "text": text})
            stdout, _ = child.communicate(text, timeout=120)
            output = json.loads(stdout)
            with lock:
                if rid not in running:
                    return
                value = {"text": text, **output}
                target = db.write(owner, value, rid=result_id(rid))
                db.update_job(
                    owner, rid, {"state": "done", "result": {"id": target, **value}}
                )
    except Exception:
        with lock:
            if rid in running and not db.get(owner, result_id(rid)):
                db.update_job(owner, rid, {"state": "failed", "text": text})
    finally:
        if child and child.poll() is None:
            child.kill()
            child.wait()
        with lock:
            running.pop(rid, None)


@app.post("/api/jobs")
def create_job(data: Job, user: User):
    owner = user[0]
    rid = hashlib.sha256((owner + "/" + data.request_id).encode()).hexdigest()[:32]
    with lock:
        if db.rows(owner, rid, "job"):
            old = get_job(owner, rid)
            if old.get("text", old.get("result", {}).get("text")) != data.text:
                raise HTTPException(409, "同一编号对应不同输入")
            return old
        if len(running) >= 32:
            raise HTTPException(429, "队列繁忙")
        reserve(owner)
        db.write(owner, {"state": "queued", "text": data.text}, "job", rid)
        running[rid] = None
        threading.Thread(
            target=process, args=(owner, rid, data.text), daemon=True
        ).start()
        return {"id": rid, "state": "queued"}


@app.get("/api/jobs/{rid}")
def progress(rid: str, user: User):
    with lock:
        return get_job(user[0], rid)


@app.post("/api/jobs/{rid}/cancel")
def cancel(rid: str, user: User):
    with lock:
        info = get_job(user[0], rid)
        if rid in running and info["state"] in ("queued", "running"):
            info["state"] = "cancelled"
            db.update_job(user[0], rid, {"state": "cancelled", "text": info["text"]})
            child = running.pop(rid)
            if child and child.poll() is None:
                child.terminate()
        return info
