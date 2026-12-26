"""Local project connector with a fixed set of resources and actions."""

import json
import secrets
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlsplit

from . import project as k
from .cli import assessment, version
from .migration import overview


def snapshot(p):
    st = overview(p)
    doc = p / "docs/评审.json"
    return {
        "name": p.name,
        "stage": st["stage"],
        "status": st["status"],
        "accepted": st["accepted"],
        "events": st["events"][-6:],
        "errors": st.get("errors", []),
        "version": version(p),
        "modified": int(doc.stat().st_mtime * 1000) if doc.exists() else None,
        "review": json.loads(doc.read_text()) if doc.is_file() else None,
        "task": (p / "docs/本阶段任务.md").exists(),
        "brief": [f.name for f in k.walk(p / "docs/PRD") if f.name != "说明.md"],
    }


def all_products():
    result = []
    for name in k.products():
        try:
            result.append(snapshot(k.select(name)))
        except (OSError, ValueError, KeyError):
            continue
    return result


class Handler(BaseHTTPRequestHandler):
    timeout = 8

    def log_message(self, *args):
        pass

    def reply(self, value, status=200, kind="application/json"):
        data = (
            json.dumps(value, ensure_ascii=False)
            if kind == "application/json"
            else value
        ).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        )
        self.end_headers()
        self.wfile.write(data)

    def host(self):
        return self.headers.get("Host") == "127.0.0.1:" + str(self.server.server_port)

    def do_GET(self):
        if not self.host():
            return self.reply({}, 403)
        path = urlsplit(self.path).path.lstrip("/") or "index.html"
        if path == "state":
            return self.reply(
                {
                    "token": str(self.server.token),
                    "products": all_products(),
                }
            )
        types = {
            ".css": "text/css",
            ".js": "text/javascript",
            ".html": "text/html",
            ".md": "text/plain",
        }
        allowed = {
            "index.html",
            "review.html",
            "app/lifecycle.js",
            "app/lifecycle.css",
            "app/workspace.js",
            "app/ui.css",
            "app/core.js",
        }
        allowed.update(v[2] for v in k.STEPS.values())
        if path not in allowed:
            return self.reply({}, 404)
        f = k.ROOT / path
        self.reply(f.read_text(), kind=types[f.suffix])

    def do_POST(self):
        if (
            not self.host()
            or self.path != "/action"
            or self.headers.get("Origin") != "http://" + self.headers["Host"]
            or self.headers.get("X-Kit") != self.server.token
            or self.headers.get("Content-Type") != "application/json"
        ):
            return self.reply({}, 403)
        try:
            size = int(self.headers["Content-Length"])
            if not 0 < size <= 24 * 1024 * 1024 + 1024:
                return self.reply({}, 413)
            args = json.loads(self.rfile.read(size))
            name = args["name"]
            op = args["op"]
            p = k.create(name) if op == "create" else k.select(name)
            if op == "task":
                msg = k.task(p)
            elif op == "review":
                if args.get("base") != version(p):
                    return self.reply(
                        {"error": "项目评审已变化，请导出本地备份并重新打开"}, 409
                    )
                msg = assessment(
                    p, json.dumps(args["data"], ensure_ascii=False), args.get("base")
                )
            elif op == "create":
                msg = "已创建"
            else:
                return self.reply({}, 400)
            return self.reply({"msg": msg, "product": snapshot(p)})
        except (ValueError, TypeError, OSError, KeyError) as exc:
            return self.reply(
                {
                    "error": str(exc)
                    if type(exc) == ValueError
                    else "请检查项目名和资料格式"
                },
                400,
            )


def serve(port):
    with HTTPServer(("127.0.0.1", port), Handler) as server:
        server.token = secrets.token_urlsafe(32)
        print(
            "请打开 http://127.0.0.1:" + str(server.server_port) + "  ·  Ctrl+C 结束",
            flush=True,
        )
        server.serve_forever()
