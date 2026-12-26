"""Feedback experiments. One service process per deployment."""

import hmac
import json
import os
import re
import secrets
import threading
import time
from collections import defaultdict
from typing import Annotated

from dotenv import load_dotenv
from engine import ProviderError, generate
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from store import Store

load_dotenv()
prod = os.getenv("MODE", "local") == "production"
key = os.getenv("SESSION_SECRET") or ("" if prod else secrets.token_hex(32))
proxy = os.getenv("PROXY_SECRET", "")
codes = [c.strip() for c in os.getenv("INVITES", "").split(",") if c.strip()]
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
lock = threading.Lock()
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
                hmac.compare_digest(digest("access/" + code), owner) for code in codes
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


class Feedback(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=2000)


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
    owner = digest("access/" + data.code)
    with lock:
        tries.pop(address, None)
    db.touch(owner)
    rid = db.write(owner, {}, "session")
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
    payload = {"text": text, **result, "demo": usage["demo"]}
    return {"id": db.write(owner, payload), **payload}


@app.post("/api/generate")
def submit(data: Feedback, user: User):
    reserve(user[0])
    try:
        return run(user[0], data.text)
    except ProviderError as e:
        raise HTTPException(502, str(e)) from None


@app.post("/api/stream")
def stream(data: Feedback, user: User):
    reserve(user[0])

    def events():
        yield 'event: progress\ndata: {"step":"生成实验中"}\n\n'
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
