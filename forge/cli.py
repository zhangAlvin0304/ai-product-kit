"""Interactive and noninteractive entry points."""

import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from . import checks as c
from . import project as k

HELP = """bash kit.sh 列表 | 新建 名称 | 工作台 [端口]
bash kit.sh 访谈 | 状态 | 任务 | 自检 | 换工具 | 冒烟  后接产品名
bash kit.sh 导入 [产品名] 需求文件
bash kit.sh 生成 [产品名] [backend|frontend|all]
bash kit.sh 通过 [产品名] [下一阶段]
bash kit.sh 回到 [产品名] 阶段名
bash kit.sh 评审 [产品名] 工作台导出的.json
bash verify.sh [产品名] [阶段名]
单产品可省略产品名。冒烟会使用配置的模型并可能产生费用。"""


def assessment(p, raw):
    if len(raw) > 2_000_000:
        raise ValueError("评审内容超过 2 MB")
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
        report = run("--markdown")
        summary = json.loads(run("--json"))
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
    finally:
        draft.unlink(missing_ok=True)


def interview(p):
    path = p / "docs/PRD/需求访谈.md"
    if path.exists():
        raise ValueError("已有访谈记录，请直接编辑")
    parts = []
    for i, (name, q) in enumerate(k.QUESTIONS, 1):
        print(f"{i} / {len(k.QUESTIONS)}  {name} · {q}")
        parts.append("## " + name + "\n\n" + (input("> ").strip() or "待确认"))
    k.atomic(path, "\n\n".join(parts))
    return path


def status(p):
    st = k.state(p)
    print(p.name, st["stage"], st["status"], st["tool"] or "尚未选择工具")
    for row in st["events"][-8:]:
        print(*row)
    for issue in st.get("errors", []):
        print("·", issue)
    print("后续", *k.options(st["stage"]))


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
    if input("代码与人工项均已准备好，运行自检？[y/N] ").lower() == "y":
        c.verify(p)


def interactive():
    names = k.products()
    for i, n in enumerate(names, 1):
        print(i, n, k.state(k.select(n))["stage"])
    answer = input("输入序号继续，或输入新产品名创建 > ").strip()
    p = (
        k.select(names[int(answer) - 1])
        if answer.isdigit() and 1 <= int(answer) <= len(names)
        else k.create(answer)
    )
    k.init(p)
    while True:
        status(p)
        op = input(
            "1 开工  2 自检  3 确认通过  4 回到  5 换工具  6 访谈  7 导入  0 退出 > "
        )
        if op in ["0", ""]:
            break
        try:
            if op == "1":
                launch(p)
            elif op == "2":
                c.verify(p)
            elif op == "3":
                choices = k.options(k.state(p)["stage"])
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
                interview(p)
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
            status(k.select(name))
        return 0
    if op == "工作台":
        from .desk import serve

        serve(int(args[0]) if args else 8765)
        return 0
    if op == "新建" and len(args) == 1:
        print(k.create(args[0]))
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
        "访谈": lambda: interview(p),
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
