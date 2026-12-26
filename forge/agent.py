"""Offline, read-only research and review agents. No outbound connections."""

import argparse
import fcntl
import hashlib
import json
import re
import sys
import time
from datetime import datetime

from . import project as k
from .planning import inputs


def search(p, query):
    if not isinstance(query, str) or not 1 <= len(query.strip()) <= 240:
        raise ValueError("问题长度为 1 至 240")
    words = re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]", query.lower())
    grams = set(words + ["".join(a) for a in zip(words, words[1:])])
    hits = []
    for f in inputs(p):
        for i, line in enumerate(k.material(f).splitlines(), 1):
            matches = [word for word in grams if word in line.lower()]
            if matches:
                pos = max(0, line.lower().find(max(matches, key=len)) - 60)
                hits.append(
                    dict(
                        source=f.name,
                        line=i,
                        quote=line[pos : pos + 240],
                        score=sum(len(word) ** 2 for word in matches),
                    )
                )
    return sorted(hits, key=lambda d: -d["score"])[:4]


def research(sources):
    return "\n".join(f"[{h['source']}#{h['line']}] {h['quote']}" for h in sources)


def reviewer(answer, sources):
    if not sources or any(h["quote"] not in answer for h in sources):
        return "缺少引用"
    if re.search(r"待确认|待补充|阻断|TBD", answer):
        return "存在未决项"
    return "已核对引用，需人工判断相关性"


def run(p, query, skill="product-api", lookup=search):
    if skill not in ("product-api", "product-ui"):
        raise ValueError("未知技能")
    rule = (
        k.ROOT
        / "plugins/product-engineering/skills"
        / skill
        / "references"
        / ("states.md" if skill == "product-ui" else "review.md")
    )
    text = rule.read_text()
    key = hashlib.sha256(text.encode()).hexdigest()[:12]
    job = {
        "query": query,
        "skill": skill,
        "version": key,
        "guidance": text[:420],
        "steps": [],
    }
    pref = p / ".kit/research/preference.json"
    if pref.exists():
        memory = json.loads(pref.read_text())
        if memory["until"] > time.time():
            job["preference"] = memory["value"]
        else:
            pref.unlink()
    start = time.monotonic()
    hits = []
    for n, q in enumerate([query, job.get("preference", "")]):
        if not q or time.monotonic() - start > 5:
            break
        job["steps"].append({"event": "before", "tool": "search", "step": n})
        hits = lookup(p, q)
        job["steps"].append(
            {
                "event": "after",
                "hits": len(hits),
                "ms": int((time.monotonic() - start) * 1000),
            }
        )
        if hits:
            break
    answer = research(hits)
    return dict(job, answer=answer, review=reviewer(answer, hits))


def schedule(p, query, skill, when):
    instant = datetime.fromisoformat(when)
    if instant.tzinfo is None:
        raise ValueError("必须指定时区")
    data = json.dumps(
        dict(at=instant.timestamp(), query=query, skill=skill), ensure_ascii=False
    )
    dest = (
        p / ".kit/research" / (hashlib.sha256(data.encode()).hexdigest()[:24] + ".job")
    )
    k.put(dest, data)
    return dest.stem


def due(p):
    out = []
    for f in (p / ".kit/research").glob("*.job"):
        with f.open() as reader:
            fcntl.flock(reader, fcntl.LOCK_EX)
            data = json.load(reader)
            dest = f.with_suffix(".json")
            if data["at"] > time.time() or dest.exists():
                continue
            result = run(p, data["query"], data["skill"])
            k.atomic(dest, json.dumps(result, ensure_ascii=False, indent=2))
            out.append(f.stem)
    return out


def rpc(p, data):
    method = data["method"]
    if method == "initialize":
        return {
            "protocolVersion": "2024-11-05",
            "serverInfo": {"name": "kit-prd", "version": "1.0"},
            "capabilities": {"tools": {}},
        }
    if method == "ping":
        return {}
    if method == "tools/list":
        return {
            "tools": [
                {
                    "name": "search",
                    "description": "查询本项目需求文件",
                    "inputSchema": {
                        "type": "object",
                        "required": ["query"],
                        "additionalProperties": False,
                        "properties": {"query": {"type": "string", "maxLength": 240}},
                    },
                }
            ]
        }
    if method == "tools/call" and data["params"]["name"] == "search":
        args = data["params"]["arguments"]
        if set(args) == {"query"}:
            return {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(
                            search(p, args["query"]), ensure_ascii=False
                        ),
                    }
                ]
            }
    raise ValueError("不支持的调用")


def serve(p):
    for line in sys.stdin:
        data = {}
        try:
            data = json.loads(line)
            if not isinstance(data, dict):
                raise ValueError()
            if "id" not in data:
                continue
            value = {"result": rpc(p, data)}
        except (TypeError, ValueError, KeyError, OSError):
            value = {
                "error": {"code": -32602, "message": "请求未完成，请核对工具和参数"}
            }
        print(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": data.get("id") if isinstance(data, dict) else None,
                    **value,
                },
                ensure_ascii=False,
            ),
            flush=True,
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("product")
    parser.add_argument(
        "action",
        choices=["search", "run", "schedule", "due", "remember", "forget", "mcp"],
    )
    parser.add_argument("query", nargs="?", default="")
    parser.add_argument("--at")
    parser.add_argument(
        "--skill", choices=["product-api", "product-ui"], default="product-api"
    )
    a = parser.parse_args()
    p = k.select(a.product)
    pref = p / ".kit/research/preference.json"
    if a.action == "mcp":
        return serve(p)
    if (
        a.action in ("search", "run", "schedule", "remember")
        and not 1 <= len(a.query.strip()) <= 240
    ):
        parser.error("请提供 1 至 240 字")
    if a.action == "schedule" and not a.at:
        parser.error("需要 --at")
    if a.action == "remember":
        return k.atomic(
            pref, json.dumps({"value": a.query, "until": time.time() + 86400})
        )
    if a.action == "forget":
        return pref.unlink(missing_ok=True)
    value = {
        "run": lambda: run(p, a.query, a.skill),
        "search": lambda: search(p, a.query),
        "due": lambda: due(p),
        "schedule": lambda: schedule(p, a.query, a.skill, a.at),
    }[a.action]()
    print(json.dumps(value, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
