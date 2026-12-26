"""Loopback deployment. One writer at a time, persistent data, image rollback."""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from . import checks, cloud
from . import project as k


def build(src, tag, docker, cache=None):
    with tempfile.TemporaryDirectory() as d:
        folder = Path(d)
        cloud.prepare(src, folder, [])
        file = folder / "Dockerfile"
        if cache:
            name = "wheels" if src.name == "backend" else "npm"
            shutil.copytree(Path(cache) / name, folder / "offline")
            text = file.read_text()
            if name == "wheels":
                text = text.replace(
                    "RUN pip install",
                    "COPY offline /offline\nRUN pip install --no-index --find-links=/offline",
                )
            else:
                text = text.replace(
                    "RUN npm ci",
                    "COPY offline /offline\nRUN npm ci --cache /offline --offline --no-audit",
                )
            file.write_text(text)
        docker("build", "-t", tag, d)


def ready(port, path):
    for _ in range(75):
        try:
            with urllib.request.urlopen(
                f"http://127.0.0.1:{port}" + path, timeout=3
            ) as r:
                if isinstance(json.load(r).get("items"), list):
                    return
        except (OSError, ValueError):
            pass
        time.sleep(0.4)
    raise ValueError("容器未通过历史读取检查")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["publish", "rollback", "check", "stop"])
    parser.add_argument("product")
    parser.add_argument("--context")
    parser.add_argument("--cache")
    parser.add_argument("--api", type=int, default=18000)
    parser.add_argument("--web", type=int, default=13000)
    a = parser.parse_args()
    p = k.select(a.product)
    if not (1024 <= a.api <= 65535 and 1024 <= a.web <= 65535 and a.api != a.web):
        raise ValueError("请选择不同的本地端口")
    prefix = "kit-" + hashlib.sha256(str(p.resolve()).encode()).hexdigest()[:14]
    state = p / ".kit/docker.json"
    receipt = p / ".kit/published.json"
    history = json.loads(state.read_text()) if state.exists() else []

    def docker(*args, optional=False):
        cmd = ["docker"] + (["--context", a.context] if a.context else []) + list(args)
        result = subprocess.run(cmd, text=True, capture_output=True, timeout=1500)
        if result.returncode and not optional:
            raise ValueError("Docker " + args[0] + " 失败，请核对引擎、依赖源和端口")
        return "" if result.returncode else result.stdout.strip()

    endpoint = docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
    if not endpoint.startswith("unix://"):
        raise ValueError("只允许本机 Unix 套接字")

    def stop():
        for side in ("frontend", "backend"):
            name = prefix + "-" + side
            if (
                docker(
                    "inspect",
                    "--format",
                    '{{index .Config.Labels "kit"}}',
                    name,
                    optional=True,
                )
                == prefix
            ):
                docker("rm", "-f", name)

    def check(t):
        ready(t["api"], "/api/history")
        if t["web"]:
            ready(t["web"], "/api/history")
        print(
            "已读取历史 http://127.0.0.1:"
            + str(t["web"] or t["api"])
            + ("/" if t["web"] else "/api/history")
        )

    def launch(t):
        if not docker("network", "inspect", prefix, optional=True):
            docker("network", "create", prefix)
        for side, port in [("backend", 8000), ("frontend", 3000)]:
            public = t["api" if port == 8000 else "web"]
            if not public:
                continue
            args = (
                ["-e", "MODE=local", "-v", prefix + "-data:/srv/data"]
                if port == 8000
                else ["-e", "BACKEND_URL=http://" + prefix + "-backend:8000"]
            )
            docker(
                "run",
                "-d",
                "--network",
                prefix,
                "--label",
                "kit=" + prefix,
                "--name",
                prefix + "-" + side,
                "-p",
                f"127.0.0.1:{public}:{port}",
                *args,
                prefix + "-" + side + ":" + t["tag"],
            )
        check(t)

    if a.action == "stop":
        stop()
        docker("network", "rm", prefix, optional=True)
        receipt.unlink(missing_ok=True)
        print("服务已停止。保留数据卷", prefix + "-data")
        return
    if a.action == "check":
        if not history:
            raise ValueError("尚无部署记录")
        return check(history[-1])
    if a.action == "rollback":
        if len(history) < 2:
            raise ValueError("没有上一个镜像")
        target = history[-2]
    else:
        stamp = checks.release_guard(p)
        target = dict(
            stamp=stamp,
            api=a.api,
            web=None if k.api_only(p) else a.web,
            tag=str(time.time_ns()),
        )
        for side in ["backend"] + (["frontend"] if target["web"] else []):
            build(p / side, prefix + "-" + side + ":" + target["tag"], docker, a.cache)
        if stamp != k.revision(p):
            raise ValueError("构建期间项目有变化，请重新自检")
    receipt.unlink(missing_ok=True)
    stop()
    try:
        launch(target)
    except (ValueError, OSError, subprocess.SubprocessError):
        stop()
        if history:
            launch(history[-1])
        raise
    k.atomic(state, json.dumps([*history, target]))
    if a.action == "publish":
        k.atomic(receipt, json.dumps(dict(target, mode="local", at=k.now())))
    print("当前镜像版本", target["tag"], "· 本机隔离演示，不载入业务凭据")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError) as err:
        sys.exit(str(err))
