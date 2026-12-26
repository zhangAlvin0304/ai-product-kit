"""Run two isolated server processes on loopback. No developer DB or model is used."""

import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import Request, urlopen

root = Path(os.environ["RESTART_LAB"])
control = root / "server.json"
op = sys.argv[1]


def query(path, data=None):
    req = Request(
        f"http://127.0.0.1:{port}{path}",
        data=json.dumps(data).encode() if data else None,
        headers={"Content-Type": "application/json"},
    )
    with urlopen(req, timeout=2) as res:
        return json.load(res)


if op == "start":
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd="backend",
        env={
            "PATH": os.environ["PATH"],
            "MODE": "local",
            "DB_FILE": str(root / "probe.db"),
            "MODEL_API_KEY": "",
            "REST_BASE": "",
            "INVITES": "",
            "SESSION_SECRET": "",
            "PROXY_SECRET": "",
            "DAILY_LIMIT": "10",
            "PYTHON_DOTENV_DISABLED": "1",
        },
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    control.write_text(json.dumps([proc.pid, port]))
    for _ in range(120):
        if proc.poll() is not None:
            control.unlink()
            sys.exit(1)
        try:
            if query("/health")["ok"]:
                print(proc.pid)
                break
        except OSError:
            time.sleep(0.1)
    else:
        proc.terminate()
        control.unlink()
        sys.exit(1)
else:
    if not control.exists() and op == "stop":
        sys.exit(0)
    pid, port = json.loads(control.read_text())
    if op == "write":
        sys.path.insert(0, str(Path.cwd() / "backend"))
        from product import PROBE_INPUTS, encode

        marker = sys.argv[2]
        rid = query("/api/jobs", {"inputs": PROBE_INPUTS, "request_id": marker[:32]})[
            "id"
        ]
        for _ in range(100):
            row = query("/api/jobs/" + rid)
            if row["state"] == "done":
                break
            time.sleep(0.1)
        saved = row["result"]
        if saved["text"] != encode(PROBE_INPUTS):
            sys.exit(1)
        (root / "expected.json").write_text(json.dumps([marker, saved]))
        print(saved["id"])
    elif op == "read":
        marker, saved = json.loads((root / "expected.json").read_text())
        row = query("/api/history/" + sys.argv[2])
        if saved.pop("id") != sys.argv[2] or row != saved:
            sys.exit(1)
        print(marker)
    elif op == "stop":
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        for _ in range(50):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.1)
        else:
            sys.exit("未退出")
        control.unlink()
    else:
        sys.exit(2)
