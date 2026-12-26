"""Review-only by default. Send configuration via stdin, never echo its values."""

import fnmatch
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from argparse import ArgumentParser
from pathlib import Path

from . import checks as c
from . import project as k

SENSITIVE = re.compile(r"KEY|TOKEN|SECRET|PASSWORD|INVITE|CODES", re.IGNORECASE)


def read_env(paths):
    result = {}
    for path in paths:
        for raw in Path(path).read_text().splitlines():
            if not raw.strip() or raw.lstrip().startswith("#"):
                continue
            name, eq, value = raw.partition("=")
            if not eq or not re.fullmatch("[A-Z][A-Z0-9_]*", name.strip()):
                raise ValueError("配置文件需要 KEY=value，每行一项")
            result[name.strip()] = value.strip().strip("\"'")
    return result


def clipboard(path, name, length):
    f = Path(path)
    if (
        f.is_symlink()
        or not re.fullmatch(r"\.env(?:\.(?:local|production|development))?", f.name)
        or not re.fullmatch("[A-Z][A-Z0-9_]+", name)
    ):
        raise ValueError("变量名或文件名不合法")
    if (k.ROOT / ".git").exists() and subprocess.call(
        ["git", "check-ignore", "-q", "--", str(f.resolve())], cwd=k.ROOT
    ):
        raise ValueError("目标必须位于 Git 忽略范围内")
    if shutil.which("pbpaste"):
        read, clear = ["pbpaste"], ["pbcopy"]
    elif shutil.which("wl-paste"):
        read, clear = ["wl-paste", "-n"], ["wl-copy", "--clear"]
    else:
        raise ValueError("需要系统剪贴板工具")
    secret = c.procedure(f.parent, read)
    if not re.fullmatch(r"[A-Za-z0-9_.,~+/=:!@%-]+", secret) or len(secret) < max(
        length, 12
    ):
        raise ValueError("剪贴板内容长度或格式不合要求")
    lines = (f.read_text() if f.exists() else "").splitlines()
    lines = [line for line in lines if line.partition("=")[0].strip() != name]
    k.atomic(f, "\n".join([*lines, name + "=" + secret]))
    f.chmod(stat.S_IRUSR | stat.S_IWUSR)
    subprocess.run(clear, input=b"", check=True)
    print("已保存并清空剪贴板", name)


def prepare(src, target, secret_paths):
    if not (src / "Dockerfile").is_file() or src.is_symlink():
        raise ValueError("请选择包含 Dockerfile 的服务目录")
    rules = (
        (src / ".dockerignore").read_text().splitlines()
        if (src / ".dockerignore").exists()
        else []
    )
    local = [
        v
        for v in k.walk(src, c.SKIP_DIRS)
        if v.name.startswith(".env") and v.name != ".env.example"
    ]
    known = [
        s
        for key, value in read_env([*secret_paths, *local]).items()
        if SENSITIVE.search(key)
        for s in value.split(",")
        if len(s) >= 8
    ]
    count = 0
    for f in k.walk(
        src, c.SKIP_DIRS | {"venv", ".mypy_cache", ".idea", ".vscode", "coverage"}
    ):
        rel = f.relative_to(src)
        if (
            c.private_file(f)
            or f.name.startswith(".env")
            or f.suffix
            in (".pyc", ".log", ".tsbuildinfo", ".sql", ".db", ".sqlite", ".zip")
            or f.name in [".DS_Store", "next-env.d.ts"]
            or any(f.resolve() == Path(x).resolve() for x in secret_paths)
        ):
            continue
        ignore = False
        for entry in rules:
            rule = entry.strip()
            if not rule or rule.startswith("#"):
                continue
            pat = rule.lstrip("!").strip("/")
            if any(
                fnmatch.fnmatchcase(item, pat)
                for item in [
                    *rel.parts,
                    rel.as_posix(),
                    *(par.as_posix() for par in rel.parents),
                ]
            ):
                ignore = not rule.startswith("!")
        if ignore and f.name not in ["Dockerfile", ".dockerignore"]:
            continue
        text = f.read_bytes().decode("utf-8", "ignore")
        if (
            c.VALUE.search(text)
            or any(v in text for v in known)
            or re.search(
                r"https?://\S+[?&](?:q-sign|q-ak|signature|sign|token)=",
                text,
                re.IGNORECASE,
            )
        ):
            raise ValueError("上传内容疑似包含凭据 " + str(rel))
        (target / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(f, target / rel)
        count += 1
    if not (target / "Dockerfile").is_file():
        raise ValueError("缺少可上传的 Dockerfile")
    return count


def invoke(action, params):
    # The npm CLI expects --body as an argument. Populate its JS argv in memory.
    cli = shutil.which("tcb")
    if not cli:
        raise ValueError("请安装 npm 版 CloudBase CLI")
    bridge = """const data=require('fs').readFileSync(0,'utf8');
 process.argv.push('--body',data,'--json');
 require(process.argv[1])"""
    for i in range(3 if action.startswith("Describe") else 1):
        result = subprocess.run(
            [
                "node",
                "-e",
                bridge,
                os.path.realpath(cli),
                "api",
                "tcbr",
                action,
                "--api-version",
                "2022-02-17",
            ],
            input=json.dumps(params),
            check=False,
            capture_output=True,
            text=True,
            timeout=90,
        )
        try:
            data = json.JSONDecoder().raw_decode(
                result.stdout[result.stdout.index("{") :]
            )[0]
            if (
                not result.returncode
                and isinstance(data.get("data"), dict)
                and not data["data"].get("Error")
            ):
                return data["data"]
        except (ValueError, TypeError):
            pass
        if i < 2 and action.startswith("Describe"):
            time.sleep(2**i)
    raise ValueError("云端调用未确认 " + action + "，请检查账号和发布记录")


def tcb_json(*args):
    response = subprocess.run(
        ["tcb", *args, "--json"],
        capture_output=True,
        text=True,
        timeout=80,
        stdin=subprocess.DEVNULL,
    )
    if response.returncode:
        raise ValueError("无法读取环境，请检查登录、权限或网络")
    data = json.loads(response.stdout)
    return data.get("data", data) if isinstance(data, dict) else data


def visible(env):
    def ids(data):
        if isinstance(data, dict):
            for key, item in data.items():
                if key.lower() == "envid" and isinstance(item, str):
                    yield item
                else:
                    yield from ids(item)
        if isinstance(data, list):
            for item in data:
                yield from ids(item)

    if env not in set(ids(tcb_json("env", "list"))):
        raise ValueError("当前账号不可见此环境，已停止")
    print("已核对环境", env)


def usage(env):
    try:
        data = tcb_json("env", "usage", "--env-id", env, "--yes")["summary"]
        used = float(data["totalCreditsValue"])
        total = float(data["totalCredits"])
        if total <= 0:
            raise ValueError()
        print(
            f"本期资源点 {used:g}/{total:g} · {used / total:.1%}",
            "达到 70% 预警，请核对预算" if used >= total * 0.7 else "",
        )
    except (TypeError, ValueError, KeyError, OSError, subprocess.SubprocessError):
        print("资源点不可读，请在控制台复核。本次发布无需因此重试。")


def batch(folder, warn):
    rows = [(f.stat().st_size, f.relative_to(folder)) for f in k.walk(folder)]
    total = sum(size for size, _ in rows)
    print("包内文件共", total, "字节", "超过预警线" if total >= warn else "")
    for size, path in sorted(rows, reverse=True):
        if size >= min(warn, 5 * 1024 * 1024):
            print("大文件", path, size)
    return total


def guard(a):
    p = k.select(a.project) if a.project else None
    if p is None:
        raise ValueError("应用变更请指定 --project 对应的阶段4产品")
    if a.mode == "deploy" and Path(a.source).resolve() not in [
        p.resolve() / "backend",
        p.resolve() / "frontend",
    ]:
        raise ValueError("发布目录与评审项目不匹配")
    stamp = c.release_guard(p)
    visible(a.env_id)
    return p, stamp


def traffic(a):
    args = ["tcb", "cloudrun", "traffic"]
    if a.change in ("rollback", "promote"):
        args += [a.change]
    elif a.change.isdigit() and 0 < int(a.change) < 100:
        args += ["--stable", str(100 - int(a.change)), "--canary", a.change]
    else:
        raise ValueError("使用 1 至 99、promote 或 rollback")
    args += ["--service-name", a.service, "--env-id", a.env_id]
    print("流量计划", " ".join(args))
    if a.apply:
        r = subprocess.run(
            args, timeout=180, capture_output=True, stdin=subprocess.DEVNULL
        )
        if r.returncode:
            raise ValueError("流量调整未确认，请检查版本及服务流量")


def configure(a):
    contents = read_env(a.from_file)
    values = {
        n.strip(): contents.get(n.strip()) for n in a.keys.split(",") if n.strip()
    }
    for pair in a.set:
        key, eq, value = pair.partition("=")
        if not eq or SENSITIVE.search(key) or not re.fullmatch("[A-Z][A-Z0-9_]*", key):
            raise ValueError("敏感字段只允许从文件加载")
        values[key] = value
    if not values or not all(values.values()):
        raise ValueError("需要完整的非空环境参数")
    print("即将整组替换配置，变量名", *sorted(values))
    if not a.apply:
        return
    base = {"EnvId": a.env_id, "ServerName": a.service}
    rows = invoke("DescribeCloudRunDeployRecord", base)["DeployRecords"]
    if not rows:
        raise ValueError("请先发布镜像")
    url = a.image or max(rows, key=lambda v: v["DeployTime"])["ImageUrl"]
    items = [
        dict(Key=key, **{typ + "Value": val})
        for key, typ, val in [
            ("CpuSpecs", "Float", a.cpu),
            ("MemSpecs", "Float", a.mem),
            ("MinNum", "Int", a.min),
            ("MaxNum", "Int", a.max),
            ("Port", "Int", a.port),
        ]
    ]
    items.append({"Key": "EnvParam", "Value": json.dumps(values, ensure_ascii=False)})
    task = invoke(
        "UpdateCloudRunServer",
        {
            **base,
            "Items": items,
            "DeployInfo": {
                "DeployType": "image",
                "ReleaseType": "FULL",
                "ImageUrl": url,
            },
        },
    )["TaskId"]
    for _ in range(60):
        response = invoke("DescribeServerManageTask", {**base, "TaskId": task})
        state = response.get("Task", response).get("Status")
        if state == "finished":
            print("云端任务完成，请做业务验收")
            return
        if state == "failed":
            raise ValueError("更新失败，请到控制台查看任务")
        time.sleep(10)
    raise ValueError("等待超时，请核对任务再决定是否重试")


def deploy(a):
    src = Path(a.source).absolute()
    with tempfile.TemporaryDirectory() as d:
        target = Path(d)
        count = prepare(src, target, a.secret_file)
        batch(target, a.warn_bytes)
        print("已筛选", count, "个文件。服务", a.service, "端口", a.port)
        if not a.apply:
            return
        args = [
            "tcb",
            "cloudrun",
            "deploy",
            "--service-name",
            a.service,
            "--env-id",
            a.env_id,
            "--port",
            str(a.port),
            "--source",
            d,
            "--min-num",
            str(a.min),
            "--max-num",
            str(a.max),
            "--force",
            "--traffic" if a.canary else "--wait",
        ]
        if a.access:
            args += ["--open-access-types", ",".join(a.access)]
        for n in range(a.retries + 1):
            r = subprocess.run(
                args, cwd=d, check=False, capture_output=True, timeout=1200
            )
            if r.returncode == 0:
                print(
                    "已提交灰度，等待构建后核对流量"
                    if a.canary
                    else "发布任务完成，请检查服务健康状态和开放范围"
                )
                return
            if n == a.retries or not re.search(
                b"ENOTFOUND|EAI_AGAIN|ECONNREFUSED", r.stderr + r.stdout
            ):
                msg = (r.stderr + r.stdout).lower()
                hint = (
                    "访问权限"
                    if b"permission" in msg
                    else "镜像构建"
                    if b"build" in msg
                    else "网络与登录状态"
                )
                raise ValueError(
                    "发布未确认，请检查" + hint + "，退出码 " + str(r.returncode)
                )
            time.sleep(2**n)


def main():
    parser = ArgumentParser()
    sub = parser.add_subparsers(dest="mode", required=True)
    s = sub.add_parser("secret")
    s.add_argument("--file", required=True)
    s.add_argument("--key", required=True)
    s.add_argument("--min-length", type=int, default=20)
    for name in ["deploy", "configure", "traffic"]:
        b = sub.add_parser(name)
        for arg in ["--service", "--env-id"]:
            b.add_argument(arg, required=True)
        b.add_argument("--port", type=int, required=name != "traffic", default=8000)
        b.add_argument("--project")
        b.add_argument("--min", type=int, default=0)
        b.add_argument("--max", type=int, default=1)
        flags = b.add_mutually_exclusive_group()
        flags.add_argument("--apply", action="store_true")
        flags.add_argument("--dry-run", action="store_true")
        if name == "deploy":
            b.add_argument("--source", required=True)
            b.add_argument(
                "--access", choices=["PUBLIC", "OA", "MINIAPP", "VPC"], action="append"
            )
            b.add_argument("--canary", action="store_true")
            b.add_argument("--warn-bytes", type=int, default=50 * 1024 * 1024)
            b.add_argument("--secret-file", action="append", default=[])
            b.add_argument("--retries", type=int, choices=range(5), default=2)
        elif name == "traffic":
            b.add_argument("--change", required=True)
        else:
            b.add_argument("--from-file", action="append", default=[])
            b.add_argument("--keys", default="")
            b.add_argument("--set", action="append", default=[])
            b.add_argument("--image")
            b.add_argument("--cpu", type=float, default=0.25)
            b.add_argument("--mem", type=float, default=0.5)
    a = parser.parse_args()
    if a.mode == "secret":
        return clipboard(a.file, a.key, a.min_length)
    if (
        not 1 <= a.port <= 65535
        or not 0 <= a.min <= a.max
        or a.max < 1
        or not all(
            re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]*", x) for x in [a.env_id, a.service]
        )
    ):
        raise ValueError("核对端口、环境、实例数和服务名")
    if a.apply:
        p, stamp = guard(a)
    {"deploy": deploy, "configure": configure, "traffic": traffic}[a.mode](a)
    if a.apply:
        evidence = p / ".kit/cloud" / stamp
        identity = [a.env_id, a.service]
        if a.mode == "deploy" and a.canary:
            k.atomic(
                evidence / (Path(a.source).resolve().name + ".candidate"),
                json.dumps(identity),
            )
            (p / ".kit/published.json").unlink(missing_ok=True)
        if a.mode == "traffic" and a.change in ("promote", "rollback"):
            for side in ("frontend", "backend"):
                candidate = evidence / (side + ".candidate")
                if (
                    candidate.is_file()
                    and json.loads(candidate.read_text()) == identity
                ):
                    if a.change == "promote":
                        k.atomic(evidence / side, json.dumps(identity))
                    candidate.unlink()
                if (
                    a.change == "rollback"
                    and (evidence / side).exists()
                    and json.loads((evidence / side).read_text()) == identity
                ):
                    (evidence / side).unlink()
        if (
            (a.mode == "deploy" and not a.canary)
            or a.mode == "configure"
            or (a.mode == "traffic" and a.change == "promote")
        ):
            evidence = p / ".kit/cloud" / stamp
            if a.mode == "deploy":
                k.atomic(
                    evidence / Path(a.source).resolve().name,
                    json.dumps([a.env_id, a.service]),
                )
            targets = ["backend"] + ([] if k.api_only(p) else ["frontend"])
            if all(
                not (evidence / (t + ".candidate")).exists()
                and (evidence / t).exists()
                and json.loads((evidence / t).read_text())[0] == a.env_id
                for t in targets
            ):
                k.atomic(
                    p / ".kit/published.json",
                    json.dumps(
                        dict(stamp=stamp, mode="cloud", env=a.env_id, at=k.now())
                    ),
                )
        if a.mode == "traffic" and a.change == "rollback":
            (p / ".kit/published.json").unlink(missing_ok=True)
        usage(a.env_id)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as e:
        sys.exit(
            str(e) if type(e) == ValueError else "命令未完成，请核对环境与服务状态"
        )
