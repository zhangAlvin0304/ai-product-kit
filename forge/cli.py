"""Interactive and noninteractive entry points."""

import fcntl
import json
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

from . import checks as c
from . import migration, planning
from . import project as k

HELP = """bash kit.sh 列表 | 新建 名称 | 工作台 [端口]
bash kit.sh 访谈 | 状态 | 任务 | 自检 | 换工具 | 冒烟  后接产品名
bash kit.sh 导入 [产品名] 需求文件
bash kit.sh 生成 [产品名] [backend|frontend|all]
仅在空项目试用独立案例时，使用 生成 产品名 example
bash kit.sh 通过 [产品名] [下一阶段]
bash kit.sh 回到 [产品名] 阶段名
bash kit.sh 评审 [产品名] 工作台导出的.json
bash verify.sh [产品名] [阶段名]
bash kit.sh 迁移 产品名 [阶段名] | 退回 产品名 原因
bash kit.sh 方案 [产品名] | 路径 产品名 api或web | 评分 产品名 文件.json
bash kit.sh 归档 [产品名] | 提醒 产品名 YYYY-MM-DD
单产品可省略产品名。冒烟会使用配置的模型并可能产生费用。"""


def version(p):
    doc = p / "docs/评审.json"
    return k.fingerprint(p, [doc]) if doc.exists() else None


def assessment(p, raw, base=...):
    if migration.legacy(p):
        raise ValueError("迁移后才能写入评审")
    (p / ".kit").mkdir(exist_ok=True)
    with (p / ".kit/review.lock").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        if base is not ... and base != version(p):
            raise ValueError("项目已有新版本。请导出浏览器草稿并重新打开比较。")
        return write_assessment(p, raw)


def write_assessment(p, raw):
    if len(raw.encode()) > 24 * 1024 * 1024:
        raise ValueError("评审内容超过 24 MB")
    doc = p / "docs/评审.json"
    draft = p / ".kit/评审输入.json"
    k.atomic(draft, raw)
    try:

        def run(mode):
            return c.procedure(k.ROOT, ["node", "tools/evaluate.js", str(draft), mode])

        project = json.loads(run("--project"))
        if project["demo"]:
            raise ValueError("请新建项目录入业务数据，示例不能写作项目验收。")
        if project["name"] != p.name:
            raise ValueError("工作台名称需与产品目录名一致")
        if not project["problem"].strip() or not project["goal"].strip():
            raise ValueError("问题和目标均为必填，未更改项目文件")
        report = run("--markdown")
        summary = json.loads(run("--json"))
        targets = [doc, p / "docs/评审报告.md", p / "docs/PRD/工作台需求.md"]
        before = {f: f.read_text() if f.exists() else None for f in targets}
        archive = p / ".kit/assessments" / str(time.time_ns())
        for target, old in before.items():
            if old is not None:
                k.atomic(archive / target.name, old)
        k.atomic(doc, json.dumps(project, ensure_ascii=False, indent=2))
        k.atomic(p / "docs/评审报告.md", report)
        if project["problem"] and project["goal"]:
            k.atomic(
                p / "docs/PRD/工作台需求.md",
                "\n\n".join(
                    "## " + name + "\n\n" + project[field]
                    for name, field in [
                        ("用户", "audience"),
                        ("问题", "problem"),
                        ("目标", "goal"),
                        ("范围", "scope"),
                        ("暂缓", "excluded"),
                        ("人工处理", "fallback"),
                        ("灰度", "rollout"),
                    ]
                ),
            )
        return summary["state"]
    except OSError:
        if "before" in locals():
            for target, old in before.items():
                if old is None:
                    target.unlink(missing_ok=True)
                elif not target.exists() or target.read_text() != old:
                    k.atomic(target, old)
        raise
    finally:
        draft.unlink(missing_ok=True)


def status(p):
    st = migration.overview(p)
    print(p.name, st["stage"], st["status"], st["tool"] or "尚未选择工具")
    for row in st["events"][-8:]:
        print(*row)
    for issue in st.get("errors", []):
        print("·", issue)
    if st.get("legacy"):
        print('请先运行 bash kit.sh 迁移 "产品名"')
        return
    if st["stage"] != "完成":
        print("开工次数", st.get("starts", 0), *planning.prompts(p, st["stage"])[:4])
        print("交付材料", *k.requirements(st["stage"]))
    print("后续", *k.options(st["stage"], p))


def programs():
    tools = {
        name: shutil.which(name)
        for name in [
            "claude",
            "codex",
            "pi",
            "gemini",
            "opencode",
            "kimi",
            "mimo",
            "zcode",
        ]
    }
    tools["cursor"] = shutil.which("cursor-agent") or shutil.which("agent")
    return {key: v for key, v in tools.items() if v}


def launch(p):
    tools = programs()
    st = k.state(p)
    tool = st["tool"]
    if tool not in ["manual", *tools]:
        tool = (
            input("选择 " + ", ".join([*tools, "manual"]) + "，默认手动 > ").strip()
            or "manual"
        )
        if tool not in ["manual", *tools]:
            raise ValueError("未安装此工具")
        st["tool"] = tool
        k.record(p, st, "选择工具 " + tool)
    print(k.task(p))
    prompt = f"请阅读 AGENTS.md 和 projects/{p.name}/docs/本阶段任务.md，在该项目完成当前任务。把验收和切换阶段留给用户。"
    semi = tool in ["kimi", "mimo", "zcode", "manual"]
    if semi:
        print(prompt)
        if shutil.which("pbcopy"):
            subprocess.run(["pbcopy"], input=prompt, text=True, check=True)
    if tool != "manual":
        args = (
            []
            if semi
            else {"gemini": ["-i", prompt], "opencode": ["--prompt", prompt]}.get(
                tool, [prompt]
            )
        )
        if subprocess.call([tools[tool], *args], cwd=k.ROOT):
            print("编码工具已退出，请检查实际完成情况。")
    if input("运行自检？[Y/n] ").lower() not in ("n", "否"):
        c.verify(p)


def interactive():
    names = []
    for n in k.products():
        try:
            stage = k.state(k.select(n))["stage"]
        except (ValueError, KeyError, OSError):
            print(n, "状态异常，请先核对文件")
            continue
        names.append(n)
        print(len(names), n, stage)
    answer = input("输入序号继续，或输入新产品名创建 > ").strip()
    p = (
        k.select(names[int(answer) - 1])
        if answer.isdigit() and 1 <= int(answer) <= len(names)
        else k.create(answer)
    )
    if migration.legacy(p):
        print("已识别旧记录。迁移前自动备份，直接回车将保持原样。")
        if input("输入迁移确认 > ") != "迁移":
            return
        migration.migrate(p, input("真实阶段，留空沿用记录 > ").strip() or None)
    k.init(p)
    while True:
        status(p)
        op = input(
            "1 开工  2 自检  3 确认通过  4 回到  5 换工具  6 访谈  7 导入  8 退回  9 方案  0 退出 > "
        )
        if op in ["0", ""]:
            break
        try:
            if op == "1":
                launch(p)
            elif op == "2":
                c.verify(p)
            elif op == "3":
                choices = k.options(k.state(p)["stage"], p)
                target = (
                    choices[0]
                    if len(choices) == 1
                    else input("目标阶段 " + ", ".join(choices) + " > ")
                )
                if input("确认核对本轮并通过？[y/N] ").lower() == "y":
                    c.advance(p, target)
            elif op == "4":
                c.back(p, input("目标阶段 > "))
            elif op == "5":
                reset_tool(p)
            elif op == "6":
                print(planning.interview(p))
            elif op == "8":
                c.reject(p, input("未通过原因 > "))
            elif op == "9":
                print(planning.plan(p))
            elif op == "7":
                k.import_prd(p, Path(input("文件 > ").strip()).expanduser())
        except (OSError, ValueError) as e:
            print(e)


def reset_tool(p):
    st = k.state(p)
    st["tool"] = ""
    k.record(p, st, "重新选择工具")
    return "已清除工具偏好"


def main(args):
    if not args:
        interactive()
        return 0
    op, *args = args
    if op in ("-h", "--help", "帮助"):
        print(HELP)
        return 0
    if op == "列表":
        for name in k.products():
            try:
                status(k.select(name))
            except (ValueError, OSError, KeyError):
                print(name, "请核对状态文件")
        return 0
    if op == "工作台":
        from .desk import serve

        serve(int(args[0]) if args else 8765)
        return 0
    if op == "新建" and len(args) == 1:
        print(k.create(args[0]))
        return 0
    if op in ("迁移", "退回", "方案", "路径", "评分", "归档", "提醒"):
        p = k.select(args.pop(0) if args and args[0] in k.products() else None)
        if len(args) > 1 or (op in ("退回", "路径", "评分", "提醒") and not args):
            raise ValueError(HELP)
        val = args[0] if args else None
        if op == "迁移":
            print(migration.migrate(p, val))
            return 0
        k.init(p)
        actions = {
            "方案": lambda: planning.plan(p),
            "路径": lambda: planning.route(p, val),
            "评分": lambda: planning.score(p, Path(val)),
            "退回": lambda: c.reject(p, val),
            "归档": lambda: planning.backup(p),
            "提醒": lambda: planning.reminder(p, val),
        }
        print(actions[op]())
        return 0
    if op not in [
        "状态",
        "任务",
        "自检",
        "复核",
        "通过",
        "回到",
        "生成",
        "访谈",
        "导入",
        "评审",
        "换工具",
        "冒烟",
    ]:
        raise ValueError(HELP)
    p = k.select(args.pop(0) if args and args[0] in k.products() else None)
    if (
        len(args) > 1
        or (args and op not in ("复核", "通过", "回到", "生成", "评审", "导入"))
        or (not args and op in ("回到", "导入", "评审"))
    ):
        raise ValueError(HELP)
    if op != "状态":
        k.init(p)
    val = args[0] if args else None
    if op == "状态":
        status(p)
        return 0
    if op in ("自检", "复核"):
        return 0 if c.verify(p, val) else 1
    if op == "生成":
        k.scaffold(p, val or "all")
        print("已补齐缺失文件", p)
        return 0
    actions = {
        "任务": lambda: k.task(p),
        "通过": lambda: c.advance(p, val),
        "回到": lambda: c.back(p, val),
        "访谈": lambda: planning.interview(p),
        "导入": lambda: k.import_prd(p, Path(val).expanduser()),
        "评审": lambda: assessment(p, Path(val).expanduser().read_text()),
        "冒烟": lambda: c.smoke(p),
        "换工具": lambda: reset_tool(p),
    }
    print(actions[op]())
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (KeyboardInterrupt, EOFError):
        sys.exit(130)
    except (
        ValueError,
        KeyError,
        OSError,
        zipfile.BadZipFile,
        subprocess.SubprocessError,
    ) as exc:
        print("未完成：", exc, file=sys.stderr)
        sys.exit(2)
