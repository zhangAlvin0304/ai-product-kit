"""Acceptance runner. Never persist raw process streams or credentials."""

import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import project as k

SKIP_DIRS = {
    ".git",
    ".kit",
    ".next",
    "dist",
    "out",
    "__pycache__",
    ".venv",
    "node_modules",
    ".pytest_cache",
    ".ruff_cache",
    "data",
}
VALUE = re.compile(
    r'(?:sk-|AKLT|AKIA|AKID)[A-Za-z0-9_-]{16,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|(?im:^\s*[\w-]*(?:SECRET|PASSWORD|TOKEN|API_KEY|PRIVATE_KEY)[ \t]*[:=][ \t]*["\x27]?[A-Za-z0-9+_./-]{16,}(?![A-Za-z0-9+_./(-]))'
)


def procedure(folder, args, timeout=120, env=None):
    try:
        r = subprocess.run(
            args,
            cwd=folder,
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            env=env,
        )
        if r.returncode:
            raise ValueError("执行失败，请单独运行 " + Path(args[0]).name + " 检查")
        return r.stdout.decode("utf-8", "replace").strip()
    except subprocess.TimeoutExpired:
        raise ValueError("执行超时 " + Path(args[0]).name) from None


def python(p):
    v = p / "backend/.venv/bin/python"
    return str(v) if v.is_file() else sys.executable


def private_file(f):
    return (
        f.name.startswith(".env") and f.name != ".env.example"
    ) or f.suffix.lower() in {".key", ".p12", ".pem"}


def secret_scan(p):
    root = k.ROOT
    public = set()
    if (root / ".git").exists():
        files = subprocess.check_output(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            cwd=root,
        )
        public = {root / os.fsdecode(v) for v in files.split(b"\0") if v}
        if any(private_file(f) for f in public):
            raise ValueError("提交范围含凭据文件")
    known = set()
    for f in k.walk(root, SKIP_DIRS):
        if private_file(f):
            if f.name.startswith(".env"):
                for line in f.read_text(errors="ignore").splitlines():
                    var, _, v = line.partition("=")
                    if re.search(
                        "KEY|INVITE|TOKEN|PASSWORD|SECRET", var, re.IGNORECASE
                    ):
                        known.update(
                            x.strip(" \"'")
                            for x in v.split(",")
                            if len(x.strip(" \"'")) >= 8
                        )
        elif f.suffix not in (".pyc", ".tsbuildinfo"):
            public.add(f)
    for name in ("MODEL_API_KEY", "SESSION_SECRET", "PROXY_SECRET", "REST_TOKEN"):
        if len(os.getenv(name, "")) >= 8:
            known.add(os.environ[name])
    for d in (".next/static", "out", "dist", "build"):
        public.update(k.walk(p / "frontend" / d))
    for f in public:
        if not f.is_file() or f.is_symlink():
            continue
        with f.open("rb") as reader:
            tail = ""
            while True:
                data = reader.read(1024 * 1024)
                if not data:
                    break
                text = tail + data.decode("utf8", "ignore")
                if VALUE.search(text) or any(v in text for v in known):
                    raise ValueError(
                        "检测到疑似凭据，请检查 " + os.path.relpath(f, root)
                    )
                tail = text[-2048:]
    return "源码与浏览器产物已检查"


def restart(p):
    if not (p / "scripts/restart-check.sh").is_file():
        raise ValueError("缺少 scripts/restart-check.sh")
    with tempfile.TemporaryDirectory() as tmp:
        env = {**os.environ, "RESTART_LAB": tmp, "BACKEND_PYTHON": python(p)}

        def call(*args):
            out = procedure(p, ["bash", "scripts/restart-check.sh", *args], 35, env)
            return out.splitlines()[-1].strip() if out else ""

        marker = secrets.token_hex(20)
        try:
            a = call("start")
            item = call("write", marker)
            call("stop")
            b = call("start")
            if not (
                a.isdigit()
                and b.isdigit()
                and a != b
                and item
                and call("read", item) == marker
            ):
                raise ValueError("进程或数据未通过重启验证")
        finally:
            call("stop")
    return "两个进程读写同一条记录"


def source_id(p):
    return k.fingerprint(p, k.inputs(p))


def valid(meta):
    return (
        isinstance(meta, dict)
        and all(meta.get(x) is True for x in ["persisted", "schema_ok"])
        and meta.get("demo") is False
        and all(
            isinstance(meta.get(x), str) and re.fullmatch(r"[\w./:-]{1,128}", meta[x])
            for x in ("model", "request_id")
        )
        and all(
            isinstance(meta.get(x), int) and meta[x] >= 0
            for x in ("ms", "retries", "input_tokens", "output_tokens")
        )
        and meta["output_tokens"] > 0
    )


def smoke(p):
    s = k.state(p)["stage"]
    if s in k.SKIP or s == "完成":
        raise ValueError("当前阶段无需调用模型")
    stamp = source_id(p)
    meta = json.loads(procedure(p / "backend", [python(p), "smoke.py"], 150))
    if not valid(meta) or source_id(p) != stamp:
        raise ValueError("需要包含用量、请求 ID 和读回结果的真实调用")
    fields = [
        "model",
        "request_id",
        "input_tokens",
        "output_tokens",
        "estimated_cost",
        "ms",
        "retries",
        "schema_ok",
        "persisted",
        "demo",
    ]
    meta = {key: meta.get(key) for key in fields}
    if not isinstance(meta["estimated_cost"], (int, float)):
        meta["estimated_cost"] = None
    path = p / "docs/evidence" / s / "冒烟记录.md"
    k.atomic(
        path,
        "# 调用核验 · "
        + k.now()
        + "\n\n"
        + "\n".join(f"- {key} = {value}" for key, value in meta.items()),
    )
    k.atomic(
        p / ".kit" / f"{s}.json",
        json.dumps(
            {
                "at": time.time(),
                "source": stamp,
                "digest": k.fingerprint(p, [path]),
                "meta": meta,
            }
        ),
    )
    return "已验证结构并读回记录"


def live_check(p, s):
    path = p / "docs/evidence" / s / "冒烟记录.md"
    f = p / ".kit" / f"{s}.json"
    if not f.exists() or not path.exists():
        raise ValueError("缺少实测，确认费用后运行 bash kit.sh 冒烟 " + p.name)
    r = json.loads(f.read_text())
    if not (
        valid(r.get("meta"))
        and r.get("source") == source_id(p)
        and r.get("digest") == k.fingerprint(p, [path])
        and 0 <= time.time() - r.get("at", 0) < 86400
    ):
        raise ValueError("调用记录不完整、超过 24 小时或代码已变")
    return "结构、读回与用量齐全"


def tests(p):
    output = procedure(p / "backend", [python(p), "-m", "pytest", "-q"])
    n = re.search(r"(\d+) passed", output)
    if not n or int(n[1]) < 5:
        raise ValueError("至少需要 5 条通过的后端用例")
    return n[1] + " 条后端测试"


def web(p):
    front = p / "frontend"
    cfg = json.loads((front / "package.json").read_text())["scripts"]
    for name in ("test", "lint", "typecheck", "build"):
        if name == "test" and name not in cfg:
            continue
        cmd = (
            ["npx", "--no-install", "tsc", "--noEmit"]
            if name == "typecheck" and name not in cfg
            else ["npm", "run", name]
        )
        try:
            procedure(front, cmd, 420, {**os.environ, "NEXT_TELEMETRY_DISABLED": "1"})
        except ValueError:
            raise ValueError("前端 " + name + " 失败") from None
    return "前端验证和构建成功"


def layout(p, s):
    last = None
    accepted = k.state(p)["accepted"]
    for prev in accepted:
        if prev == s:
            break
        if prev not in (["阶段0"] if last is None else k.options(last)):
            raise ValueError("历史阶段顺序有误")
        for path in k.requirements(prev):
            if not (p / path).is_file():
                raise ValueError("缺少前序文件 " + path)
        last = prev
    if s not in (["阶段0"] if last is None else k.options(last)):
        raise ValueError("前序阶段尚未验收")
    for target in k.requirements(s):
        f = p / target
        if not f.is_file() or f.is_symlink() or len(f.read_text().strip()) < 8:
            raise ValueError("请补全 " + target)
    if not any(
        f.name != "说明.md" and f.stat().st_size for f in k.walk(p / "docs/PRD")
    ):
        raise ValueError("请先导入需求或完成访谈")
    if any(
        (k.ROOT / v).exists()
        for v in (
            "backend",
            "frontend",
            "scripts",
            "docs/PRD",
            "docs/阶段文档",
            "docs/evidence",
            "docs/项目状态.md",
            "docs/设计参考",
        )
    ):
        raise ValueError("请把产品材料移至项目内")
    if s not in k.SKIP:

        def screen(f):
            if (
                f.suffix.lower() not in {".png", ".jpg", ".jpeg"}
                or f.stat().st_size < 100
            ):
                return False
            with f.open("rb") as fd:
                return fd.read(8).startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff"))

        if not any(screen(f) for f in k.walk(p / "docs/evidence" / s)):
            raise ValueError("需要本轮操作截图")
    if s == "阶段4" and (p / "docs/评审.json").exists():
        procedure(
            k.ROOT, ["node", "tools/evaluate.js", str(p / "docs/评审.json"), "--check"]
        )
    return "交付物、位置和阶段已检查"


def sheet(p, s, results=None):
    path = p / "docs/evidence" / s / "是否表.md"
    lines = path.read_text().splitlines()
    items = {}
    for i, line in enumerate(lines):
        fields = [v.strip() for v in line.split("|")]
        if len(fields) < 6 or not fields[1].isdigit():
            continue
        n = int(fields[1])
        if n in items:
            raise ValueError("验收表编号重复")
        items[n] = fields[3]
        if results and n in results:
            decision, note = results[n]
            lines[i] = f"| {n} | {k.CHECKS[n - 1]} | {decision} | {note} |"
    if set(items) != set(range(1, 11)):
        raise ValueError("是否表必须包含十个检查项")
    if results:
        k.atomic(path, "\n".join(lines))
    return items


def verify(p, s=None):
    st = k.state(p)
    s = s or st["stage"]
    kind = k.phase(s)
    if s == "完成":
        raise ValueError("请指定已完成的具体阶段复核")
    code = s not in k.SKIP
    plan = {
        2: (code, lambda: tests(p)),
        3: (code, lambda: live_check(p, s)),
        6: (code, lambda: restart(p)),
        4: (
            kind in ("阶段3", "阶段4", "阶段5")
            or (kind == "阶段2" and (p / "frontend/package.json").exists()),
            lambda: web(p),
        ),
        5: (True, lambda: secret_scan(p)),
        10: (True, lambda: layout(p, s)),
    }
    errors = []
    out = {}
    for n, (applies, run) in plan.items():
        if not applies:
            out[n] = ("N/A", "无此项")
            continue
        try:
            out[n] = ("通过", run())
        except (ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
            note = str(exc) if type(exc) == ValueError else "检查环境和所需文件"
            out[n] = ("不通过", note)
            errors.append(k.CHECKS[n - 1] + " · " + note)
    lines = [k.now() + " " + s] + [
        f"{k.CHECKS[i - 1]}  {v[0]}  {v[1]}" for i, v in sorted(out.items())
    ]
    if s == st["stage"]:
        try:
            sheet(p, s, out)
        except (OSError, ValueError):
            errors.append("请用 任务 生成十项验收表，核对格式")
        st.update(
            errors=errors,
            status="需修正" if errors else "等待验收",
            checks=out,
            stamp="" if errors else k.revision(p),
        )
        k.record(p, st, "自检 · " + st["status"])
    k.atomic(p / "docs/evidence" / s / "verify-输出.txt", "\n".join(lines + errors))
    print("\n".join(lines + errors))
    return not errors


def advance(p, target=None):
    st = k.state(p)
    s = st["stage"]
    allowed = k.options(s)
    if st["status"] != "等待验收" or st.get("stamp") != k.revision(p):
        raise ValueError("请先通过自检，修改文件后需重新自检")
    if s not in k.SKIP:
        live_check(p, s)
    if not target and len(allowed) == 1:
        target = allowed[0]
    if target not in allowed:
        raise ValueError("请选择下一阶段 " + ", ".join(allowed))
    answers = sheet(p, s)
    for n in (1, 7, 8, 9):
        if answers[n] not in ("通过", "是") and not (
            answers[n] == "N/A"
            and (s in k.SKIP or k.phase(s) == "阶段2")
            and n in (7, 8)
        ):
            raise ValueError(f"请由验收人填写第 {n} 项后重新自检")
    st["accepted"].append(s)
    st.update(
        stage=target,
        status="已交付" if target == "完成" else "待启动",
        checks={},
        errors=[],
        stamp="",
    )
    k.record(p, st, "人工验收 " + s)
    return target


def back(p, s):
    st = k.state(p)
    if s not in st["accepted"] + [st["stage"]] or s == "完成":
        raise ValueError("只能回到已到达的开发阶段")
    st["accepted"] = st["accepted"][: (st["accepted"] + [s]).index(s)]
    st.update(stage=s, status="待启动", errors=[], checks={}, stamp="")
    k.record(p, st, "重新打开 " + s)
    return s
