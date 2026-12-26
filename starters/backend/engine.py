import json
import os
import re
import time

import httpx
from product import DEMO, PROMPT, Plan, review_hint, validate
from pydantic import ValidationError


class ProviderError(Exception):
    pass


def generate(text, live=False):
    base = os.getenv("MODEL_BASE", "").rstrip("/")
    key = os.getenv("MODEL_API_KEY", "")
    model = os.getenv("MODEL_NAME", "")
    if not key and not live and os.getenv("MODE", "local") == "local":
        return Plan.model_validate(DEMO).model_dump(), {
            "model": "offline",
            "demo": True,
        }
    local = os.getenv("MODE", "local") == "local" and re.fullmatch(
        r"http://(?:localhost|127\.0\.0\.1|host\.docker\.internal):[0-9]{1,5}(?:/v1)?",
        base,
    )
    if not all((base.startswith("https://") or local, key, model)):
        raise ProviderError("请先配置模型")
    request = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": PROMPT,
            },
            {"role": "user", "content": text},
        ],
        "max_tokens": 400,
        "response_format": {"type": "json_object"},
    }
    if local and key != "local":
        raise ProviderError("回环推理请使用占位值 local，禁止发送真实凭据")
    if os.getenv("MODEL_FORMAT") == "schema":
        request["response_format"] = {
            "type": "json_schema",
            "json_schema": {
                "name": "product_output",
                "strict": True,
                "schema": Plan.model_json_schema(),
            },
        }
    start = time.monotonic()
    for attempt in range(3):
        try:
            resp = httpx.post(
                base + "/chat/completions",
                headers={"Authorization": "Bearer " + key},
                json=request,
                timeout=httpx.Timeout(30, connect=5),
            )
            if resp.status_code in (429, 500, 502, 503, 504):
                raise httpx.ConnectError("retry")
            resp.raise_for_status()
            reply = resp.json()
            plan = Plan.model_validate_json(reply["choices"][0]["message"]["content"])
            validate(plan)
            usage = reply.get("usage") or {}
            i, o = (
                int(usage.get("prompt_tokens", 0)),
                int(usage.get("completion_tokens", 0)),
            )
            prices = [
                float(os.getenv(k, "0"))
                for k in ("INPUT_PER_MILLION", "OUTPUT_PER_MILLION")
            ]
            cost = (
                (i * prices[0] + o * prices[1]) / 1e6
                if min(prices) > 0 and i + o > 0
                else None
            )
            return plan.model_dump(), {
                "model": model,
                "demo": False,
                "review_hint": review_hint(plan),
                "request_id": str(
                    reply.get("id") or resp.headers.get("x-request-id", "")
                )[:128],
                "input_tokens": i,
                "output_tokens": o,
                "estimated_cost": cost,
                "ms": round((time.monotonic() - start) * 1000),
                "retries": attempt,
            }
        except (httpx.ConnectError, httpx.ConnectTimeout):
            if attempt == 2:
                break
            time.sleep(0.3 * 2**attempt)
        except (
            httpx.HTTPError,
            KeyError,
            ValueError,
            IndexError,
            TypeError,
            ValidationError,
            json.JSONDecodeError,
        ):
            break
    raise ProviderError("调用失败或格式不合要求，请检查服务状态")
