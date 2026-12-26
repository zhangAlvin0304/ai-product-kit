"""Offline, read-only PRD lookup. No outbound connections."""

import argparse
import json
import re
import sys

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
    parser.add_argument("action", choices=["search", "mcp"])
    parser.add_argument("query", nargs="?", default="")
    a = parser.parse_args()
    p = k.select(a.product)
    if a.action == "mcp":
        return serve(p)
    value = search(p, a.query)
    print(json.dumps(value, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
