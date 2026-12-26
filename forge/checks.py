"""Acceptance runner. Never persist raw process streams or credentials."""

import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from contextvars import ContextVar
from pathlib import Path

from . import planning
from . import project as k

TRACE = ContextVar("trace", default=None)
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
    r'(?:(?<![A-Za-z0-9])sk-|AKLT|AKIA|AKID)[A-Za-z0-9_-]{16,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|(?im:^\s*[\w-]*(?:SECRET|PASSWORD|TOKEN|API_KEY|PRIVATE_KEY)[ \t]*[:=][ \t]*["\x27]?[A-Za-z0-9+_./-]{16,}(?![A-Za-z0-9+_./(-]))'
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
        log = TRACE.get()
        if log is not None:
            detail = r.stdout.decode("utf-8", "replace")
            # Only record structural results. Upstream errors may contain secrets.
            failures = re.findall(r"(?m)^FAILED ([\w./:-]+)", detail)
            if failures:
                log.append("失败用例 " + " / ".join(failures[:40]))
            counts = re.findall(
                r"\b\d+ (?:failed|passed|skipped|errors?|xfailed|deselected|warnings?)\b",
                detail,
            )
            log.append(
                f"{folder.name} · {Path(args[0]).name} {args[1] if len(args) > 1 else ''} · exit {r.returncode} "
                + ", ".join(counts)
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
    for d in (".next", "out", "dist", "build"):
        public.update(
            k.walk(p / "frontend" / d, {"node_modules", ".git", "cache", "dev"})
        )
    public.update(k.walk(p / "backend/dist"))
    public.update(k.walk(p / "backend/build"))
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
    return f"进程 {a} → {b} · 随机记录读回一致"


def source_id(p):
    files = sorted(
        f
        for f in k.inputs(p)
        if f.relative_to(p).parts[0] == "backend"
        and "tests" not in f.relative_to(p).parts
        and f.suffix not in (".md", ".example")
    )
    env = {
        key: v
        for key, v in os.environ.items()
        if key.startswith(("MODEL_", "REST_", "DB_", "COST_", "TOKEN_"))
        or key in ("MODE", "TABLE_PREFIX", "INPUT_PER_MILLION", "OUTPUT_PER_MILLION")
    }
    return hashlib.sha256(
        (k.fingerprint(p, files) + json.dumps(env, sort_keys=True)).encode()
    ).hexdigest()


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
    hint = bool(meta.get("review_hint"))
    meta = {key: meta.get(key) for key in fields}
    meta["needs_metric_review"] = hint
    if not isinstance(meta["estimated_cost"], (int, float)):
        meta["estimated_cost"] = None
    path = p / "docs/evidence" / s / "冒烟记录.md"
    k.atomic(
        path,
        (path.read_text() + "\n\n" if path.exists() else "")
        + "# 调用核验 · "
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
    return "已验证结构并读回记录" + ("。指标可能不具体，须人工复核" if hint else "")


def live_check(p, s):
    stamp = source_id(p)
    for stage in dict.fromkeys([s, *reversed(k.state(p)["accepted"])]):
        path = p / "docs/evidence" / stage / "冒烟记录.md"
        f = p / ".kit" / (stage + ".json")
        if not f.is_file() or not path.is_file() or f.is_symlink() or path.is_symlink():
            continue
        r = json.loads(f.read_text())
        if (
            valid(r.get("meta"))
            and r.get("source") == stamp
            and r.get("digest") == k.fingerprint(p, [path])
            and 0 < r.get("at", 0) <= time.time()
        ):
            return stage + " 实测 · " + r["meta"]["request_id"]
        if stage == s:
            break
    raise ValueError(
        "实测缺失、记录变动或后端配置变化。确认费用后运行 bash kit.sh 冒烟 " + p.name
    )


def tests(p):
    cases, _ = k.rules(p)
    if not cases:
        raise ValueError("请在 docs/验收规则.json 指定核心路径和失败边界的 pytest 用例")
    output = procedure(
        p / "backend",
        [
            python(p),
            "-m",
            "pytest",
            "-v",
            "--color=no",
            "-o",
            "console_output_style=classic",
        ],
    )
    passed = set(re.findall(r"(?m)^(.+?::.+?) PASSED(?:\s|$)", output))
    missing = [name for name, test in cases.items() if test not in passed]
    if missing:
        raise ValueError("关键场景未通过：" + "、".join(missing))
    return f"{len(passed)} 条后端测试通过，覆盖 " + "、".join(cases)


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
            if TRACE.get() is not None:
                TRACE.get().append("前端 " + " ".join(cmd))
            procedure(front, cmd, 420, {**os.environ, "NEXT_TELEMETRY_DISABLED": "1"})
        except ValueError:
            raise ValueError("前端 " + name + " 失败") from None
    return "前端验证和构建成功"


def release_ready(p):
    report = p / "docs/评审.json"
    if not report.exists():
        raise ValueError("请先同步项目评审，缺少 docs/评审.json")
    data = json.loads(report.read_text())
    if data.get("name") != p.name:
        raise ValueError("评审与产品名不一致")
    try:
        procedure(k.ROOT, ["node", "tools/evaluate.js", str(report), "--check"])
    except ValueError as err:
        raise ValueError("评审有阻断、演示数据或人工项未确认，发布已停止") from err
    scores = p / "docs/生成质量.json"
    if scores.is_file():
        scored = json.loads(scores.read_text())
        if not scored.get("通过") or not planning.grade(scored.get("样本"))["通过"]:
            raise ValueError("生成质量评分未通过")
    return "评审条件满足"


def release_guard(p):
    st = k.state(p)
    if (
        st["stage"] != "阶段4"
        or st["status"] != "等待验收"
        or st.get("stamp") != k.revision(p)
    ):
        raise ValueError("必须先通过阶段4自检，修改后需要重验")
    release_ready(p)
    live_check(p, "阶段4")
    manual(p, "阶段4")
    secret_scan(p)
    return st["stamp"]


def layout(p, s):
    last = None
    accepted = k.state(p)["accepted"]
    for prev in accepted:
        if prev == s:
            break
        if prev not in (["阶段0"] if last is None else k.options(last, p)):
            raise ValueError("历史阶段顺序有误")
        for path in k.requirements(prev):
            if (
                prev in k.state(p).get("imported", [])
                and not path.endswith("是否表.md")
                and path != k.mdpath(prev)
            ):
                continue
            if (
                not (p / path).is_file()
                or (p / path).is_symlink()
                or not (p / path).read_text().strip()
            ):
                raise ValueError("缺少前序文件 " + path)
        last = prev
    if s not in (["阶段0"] if last is None else k.options(last, p)):
        raise ValueError("前序阶段尚未验收")
    for target in k.requirements(s):
        f = p / target
        if not f.is_file() or f.is_symlink() or len(f.read_text().strip()) < 8:
            raise ValueError("请补全 " + target)
    planning.brief(p)
    if "[阻断]" in (p / k.mdpath(s)).read_text():
        raise ValueError("请处理当前文档的阻断项")
    for name in (
        "app.py",
        "main.py",
        "backend",
        "frontend",
        "docs/PRD",
        "docs/阶段文档",
        "docs/项目状态.md",
        "docs/评审.json",
        "docs/验收规则.json",
        "docs/evidence",
    ):
        if (k.ROOT / name).exists():
            raise ValueError("产品材料位置错误 " + name)
    if s not in k.SKIP:

        def screen(f):
            if (
                f.suffix.lower() not in {".png", ".jpg", ".jpeg"}
                or f.stat().st_size < 100
            ):
                return False
            with f.open("rb") as fd:
                return fd.read(8).startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff"))

        def evidence(f):
            if not f.is_file() or f.is_symlink():
                return False
            if screen(f):
                return True
            if (
                k.needs_ui(p, s)
                or f.name
                in {"是否表.md", "照着做清单.md", "冒烟记录.md", "verify-输出.txt"}
                or f.suffix.lower() not in {".json", ".txt", ".md", ".log"}
            ):
                return False
            value = f.read_text(errors="replace")
            return bool(
                re.search(r"/[\w/-]+", value)
                and re.search(r"\b[2-5]\d\d\b|PASSED|断言", value)
            )

        if not any(evidence(f) for f in k.walk(p / "docs/evidence" / s)):
            raise ValueError(
                "需要本轮操作截图"
                if k.needs_ui(p, s)
                else "请附接口记录，含路径和响应状态码或断言结果"
            )
    if s == "阶段4":
        release_ready(p)
    return "交付物、位置和阶段已检查"


def sheet(p, s, results=None):
    path = p / "docs/evidence" / s / "是否表.md"
    lines = path.read_text().splitlines()
    expected = k.checklist(p, s)
    items = {}
    for i, line in enumerate(lines):
        fields = [v.strip() for v in line.split("|")]
        if len(fields) < 6 or not fields[1].isdigit():
            continue
        n = int(fields[1])
        if n in items:
            raise ValueError("验收表编号重复")
        if expected.get(n) != fields[2]:
            raise ValueError("检查项已变更，请重新生成任务")
        items[n] = fields[3]
        if results and n in results:
            decision, note = results[n]
            lines[i] = f"| {n} | {k.CHECKS[n - 1]} | {decision} | {note} |"
    if set(items) != set(expected):
        raise ValueError("是否表与验收规则不一致")
    if results:
        k.atomic(path, "\n".join(lines))
    return items


def manual(p, s):
    for n, answer in sheet(p, s).items():
        if (n in (1, 7, 8, 9) or n >= 11) and answer not in ("通过", "是"):
            raise ValueError(f"请由验收人填写第 {n} 项后重新自检")


def verify(p, s=None):
    st = k.state(p)
    if st.get("legacy"):
        raise ValueError("请先迁移，旧文件保持不变")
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
            code
            and not k.api_only(p)
            and (
                kind in ("阶段3", "阶段4", "阶段5")
                or (p / "frontend/package.json").exists()
            ),
            lambda: web(p),
        ),
        5: (True, lambda: secret_scan(p)),
        10: (True, lambda: layout(p, s)),
    }
    trace = []
    token = TRACE.set(trace)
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
    TRACE.reset(token)
    lines = [k.now() + " " + s] + [
        f"{k.CHECKS[i - 1]}  {v[0]}  {v[1]}" for i, v in sorted(out.items())
    ]
    if s == st["stage"]:
        try:
            sheet(p, s, out)
        except (OSError, ValueError):
            errors.append("请用 任务 刷新项目验收表，核对格式")
        st.update(
            errors=errors,
            status="需修正" if errors else "等待验收",
            checks=out,
            stamp="" if errors else k.revision(p),
        )
        k.record(p, st, "自检 · " + st["status"])
    log = "\n".join(lines + errors + ["脱敏执行记录", *trace])
    k.atomic(p / "docs/evidence" / s / "verify-输出.txt", log)
    k.atomic(p / ".kit/checks" / s / (str(time.time_ns()) + ".txt"), log)
    print("\n".join(lines + errors))
    return not errors


def advance(p, target=None):
    st = k.state(p)
    s = st["stage"]
    allowed = k.options(s, p)
    if st["status"] != "等待验收" or st.get("stamp") != k.revision(p):
        raise ValueError("请先通过自检，修改文件后需重新自检")
    if s not in k.SKIP:
        live_check(p, s)
    if not target and len(allowed) == 1:
        target = allowed[0]
    if target not in allowed:
        raise ValueError("请选择下一阶段 " + ", ".join(allowed))
    manual(p, s)
    if target == "阶段4":
        release_ready(p)
    if s == "阶段4":
        path = p / ".kit/published.json"
        if (
            not path.exists()
            or json.loads(path.read_text()).get("stamp") != st["stamp"]
        ):
            raise ValueError("本轮缺少与自检版本一致的发布记录")
    st["starts"] = 0
    if target == "阶段3-0":
        st["route"] = "web"
    if k.phase(s) == "阶段2" and target in ("阶段4", "阶段5"):
        st["route"] = "api"
    st["accepted"].append(s)
    st.update(
        stage=target,
        status="已交付" if target == "完成" else "待启动",
        checks={},
        errors=[],
        stamp="",
    )
    k.record(p, st, "人工验收 " + s + " · docs/evidence/" + s + "/")
    k.atomic(p / "docs/本阶段任务.md", "当前阶段 " + target + "。请生成本轮任务。")
    return target


def back(p, s):
    st = k.state(p)
    if s not in st["accepted"] + [st["stage"]] or s == "完成":
        raise ValueError("只能回到已到达的开发阶段")
    reopen = (st["accepted"] + [st["stage"]])[
        (st["accepted"] + [st["stage"]]).index(s) :
    ]
    archive = p / ".kit/rounds" / str(time.time_ns())
    for stage in reopen:
        if stage == "完成":
            continue
        evidence = p / "docs/evidence" / stage
        if evidence.is_dir():
            archive.mkdir(parents=True, exist_ok=True)
            shutil.move(str(evidence), str(archive / stage))
        if (p / ".kit" / (stage + ".json")).exists():
            archive.mkdir(parents=True, exist_ok=True)
            shutil.move(
                str(p / ".kit" / (stage + ".json")), str(archive / (stage + ".json"))
            )
    (p / ".kit/published.json").unlink(missing_ok=True)
    st["accepted"] = st["accepted"][: (st["accepted"] + [s]).index(s)]
    st["starts"] = 0
    st.update(stage=s, status="待启动", errors=[], checks={}, stamp="")
    k.record(p, st, "重新打开 " + s)
    k.task(p)
    return s


def reject(p, reason):
    if not reason or not reason.strip():
        raise ValueError("请记录退回原因")
    back(p, k.state(p)["stage"])
    st = k.state(p)
    st["errors"] = [reason.strip()]
    k.record(p, st, "人工退回 · " + reason.strip())
    k.task(p)
    return "已退回并归档原有证据"
