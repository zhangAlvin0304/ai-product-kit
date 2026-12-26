"""Project artifacts and transitions. All state belongs to a product directory."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
HOME = ROOT / "projects"
DEFAULT = "我的第一个产品"
FOLDERS = {
    "PRD": "放入需求草稿、设计约束和备选方案。支持 Markdown、TXT、DOCX 与文字 PDF。",
    "设计参考": "在这里放用户授权的截图、原型和设计变量。",
    "阶段文档": "保存技术选择、接口约定、迭代范围、部署与交付决定。",
    "evidence": "每次迭代单独存放操作路径、验收表、自检输出、样例和截图。",
}
QUESTIONS = [
    ("使用者与任务", "列出典型用户、发生频率、当前完成方式及其问题。"),
    ("输入和结果", "提供一对脱敏的输入与期望结果，注明结果要保存多久。"),
    ("产品流程", "列出需要模型判断、工具执行和人工确认的步骤。"),
    ("质量红线", "哪一类错误会导致整次任务作废？写一条失败例子。"),
    ("范围与优先级", "首版必须跑通什么，哪些能力后续再做？"),
    ("模型与花费", "可选供应商、单次预算、月度上限、响应时间。"),
    ("数据边界", "哪些材料不能出域、入日志或长期保留？"),
    ("访问与交付", "本地或线上、用户角色、账号隔离、灰度和回退条件。"),
]
DECISIONS = [
    "用户任务",
    "质量标准",
    "可接受偏差",
    "供应商与预算",
    "登录与角色",
    "留存周期",
    "隐私边界",
    "人工确认点",
    "交付与资源",
]
CHECKS = [
    "范围与决定一致",
    "测试通过",
    "真实模型结果",
    "前端构建",
    "密钥排查",
    "重启恢复",
    "桌面与移动端",
    "启动和回退说明",
    "状态已更新",
    "交付材料",
]
STEPS = {
    "阶段0": (
        "需求评审",
        "核对输入、场景、优先级和反例，把已确认事项记入决策台账。",
        "docs/discovery.md",
        "阶段0-PRD补全清单",
    ),
    "阶段1": (
        "技术方案",
        "说明模型和存储选型、接口、费用。确定后端和前端各轮目标及验收人。",
        "docs/engineering.md",
        "技术适配声明",
    ),
    "阶段2": (
        "后端迭代",
        "先跑通一个真实任务，补齐归属、持久化、契约、失败恢复与测试。",
        "docs/engineering.md",
        "",
    ),
    "阶段3-0": (
        "交互方案",
        "画出路径和状态，确定界面、接口、响应式及异常恢复的约定。",
        "docs/interface.md",
        "前端适配声明",
    ),
    "阶段3": (
        "前端迭代",
        "用真实接口交付当前用户路径，复核刷新、取消、失败恢复与触屏。",
        "docs/interface.md",
        "",
    ),
    "阶段4": (
        "上线",
        "默认本机 Docker，记录环境与回退方式。授权后发布，核对访问隔离、数据与模型。",
        "docs/operations.md",
        "上线方案摘要",
    ),
    "阶段5": (
        "交付",
        "整理安装、运行、重启、回退、验收及交接。已部署时复核退出登录后的服务。",
        "docs/handoff.md",
        "交接记录",
    ),
    "完成": ("已交付", "新需求先回到对应阶段。", "README.md", ""),
}
SKIP = {"阶段0", "阶段1", "阶段3-0"}


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def phase(stage):
    if stage in set(STEPS) - {"阶段2", "阶段3"}:
        return stage
    if re.fullmatch(r"阶段[23]-[1-9]\d*", stage):
        return stage[:3]
    raise ValueError(
        "阶段格式应为 阶段0、阶段1、阶段2-1、阶段3-0、阶段3-1、阶段4 或 阶段5"
    )


def options(s, p=None):
    kind = phase(s)
    if kind in ("阶段2", "阶段3"):
        n = int(s.split("-")[1])
        if kind == "阶段2" and p and api_only(p):
            return (
                [kind + "-" + str(n + 1)]
                + ([] if state(p).get("route") == "api" else ["阶段3-0"])
                + ["阶段4", "阶段5"]
            )
        return [kind + "-" + str(n + 1)] + (
            ["阶段3-0"] if kind == "阶段2" else ["阶段4", "阶段5"]
        )
    return {
        "阶段0": ["阶段1"],
        "阶段1": ["阶段2-1"],
        "阶段3-0": ["阶段3-1"],
        "阶段4": ["阶段5"],
        "阶段5": ["完成"],
        "完成": [],
    }[s]


def mdpath(s):
    return "docs/阶段文档/" + (STEPS[phase(s)][3] or s + "技术开发文档") + ".md"


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        dir=path.parent, mode="w", encoding="utf-8", delete=False
    ) as f:
        f.write(data.rstrip() + "\n")
    os.replace(f.name, path)


def put(path, text):
    if not path.exists():
        atomic(path, text)


def products():
    return (
        sorted(
            d.name
            for d in HOME.iterdir()
            if d.is_dir() and not d.is_symlink() and not d.name.startswith(".")
        )
        if HOME.exists()
        else []
    )


def api_only(p):
    mode = state(p).get("route", "auto")
    return mode == "api" or (
        mode == "auto" and (p / "backend").is_dir() and not (p / "frontend").is_dir()
    )


def locate(name):
    if not re.fullmatch(r"[\w\u4e00-\u9fff][\w\u4e00-\u9fff.-]{0,59}", name):
        raise ValueError("产品名使用中英文、数字、点、横线或下划线，最多 60 字。")
    p = HOME / name
    if HOME.is_symlink() or p.is_symlink():
        raise ValueError("产品目录不能为符号链接")
    return p


def select(name=None):
    names = products()
    if name is None and len(names) == 1:
        name = names[0]
    if name not in names:
        raise ValueError(
            "请指定产品。已有：" + ", ".join(names) + "。也可用 bash kit.sh 新建 产品名"
        )
    if any(ord(ch) < 32 for ch in name) or HOME.is_symlink():
        raise ValueError("项目目录名格式无效")
    p = HOME / name
    if any(
        f.is_symlink()
        for f in [p / "docs", p / ".kit", p / "backend", p / "frontend", p / "scripts"]
    ):
        raise ValueError("工作目录不能链接到其他项目")
    return p


def state(p):
    f = p / ".kit/state.json"
    from .migration import legacy, read

    data = (
        json.loads(f.read_text())
        if f.exists()
        else {
            "stage": "阶段0",
            "status": "待启动",
            "accepted": [],
            "events": [],
            "tool": "",
            "checks": {},
            "revision": 0,
        }
    )

    return read(p, data) if legacy(p) else data


def record(p, s, event):
    if s.get("legacy"):
        raise ValueError("旧项目请先运行 bash kit.sh 迁移 产品名，原文件保持不变")
    s["revision"] += 1
    s["events"].append([now(), s["stage"], event])
    atomic(p / ".kit/state.json", json.dumps(s, ensure_ascii=False, indent=2))
    atomic(p / "docs/流程历史.txt", "\n".join(" | ".join(v) for v in s["events"]))
    atomic(
        p / "docs/流程状态.txt",
        f"阶段={s['stage']}\n状态={s['status']}\n工具={s['tool']}",
    )


def init(p):
    from .migration import legacy

    if legacy(p):
        raise ValueError("请先迁移项目，未改动文件")
    for folder, desc in FOLDERS.items():
        put(p / "docs" / folder / "说明.md", f"# {folder}\n\n{desc}")
    put(
        p / "docs/项目状态.md",
        f"# {p.name} · 决策记录\n\n进度以同目录的流程状态和历史为准。请更新最近变更、验收人和未决项。\n\n## 业务决定\n\n|编号|主题|结论|来源与日期|\n|---|---|---|---|\n"
        + "\n".join(f"| D{i} | {v} | 待确认 | |" for i, v in enumerate(DECISIONS, 1))
        + "\n\n## 新增决定与风险\n\n从 D10 继续。记录问题、备选方案、推荐依据和放弃条件。\n\n## 资源与交付\n\n不要写入任何凭据。\n\n|环境别名|表前缀|服务名与地址|套餐与月用量|负责人|续期日|密钥轮换日|\n|---|---|---|---|---|---|---|\n|本地|pilot|未上线|按实际记录|待指派|不适用|不适用|\n\n## 访问发放记录\n\n|日期|角色或代号|访问范围|到期日|撤销日期|\n|---|---|---|---|---|\n\n## 阶段证据\n\n详见流程历史，每轮按阶段名索引 docs/evidence。",
    )
    if not (p / ".kit/state.json").exists():
        st = state(p)
        st.pop("legacy", None)
        st["status"] = "待启动"
        record(p, st, "初始化")


def create(name):
    p = locate(name)
    if p.exists():
        raise ValueError("同名项目已存在")
    d = HOME / DEFAULT
    if (
        DEFAULT in products()
        and not (d / ".kit/state.json").exists()
        and not (d / "docs/项目状态.md").exists()
        and not (d / "backend").exists()
    ):
        d.rename(p)
    else:
        p.mkdir(parents=True)
    init(p)
    return p


def template():
    return "# 需求说明\n\n" + "\n\n".join(
        f"## {i}. {name}\n\n{q}\n\n答复：" for i, (name, q) in enumerate(QUESTIONS, 1)
    )


def material(src):
    if not src.is_file() or src.stat().st_size > 20 * 1024 * 1024:
        raise ValueError("资料须为 20 MB 内的文件")
    ext = src.suffix.lower()
    if ext in [".md", ".txt"]:
        return src.read_text(encoding="utf-8-sig")
    if ext == ".docx":
        with zipfile.ZipFile(src) as z:
            part = "word/document.xml"
            if z.getinfo(part).file_size > 30 * 1024 * 1024:
                raise ValueError("文档解压体积超限")
            root = ElementTree.fromstring(z.read(part))
            return "\n".join(
                "".join(t.text or "" for t in node.iter() if t.tag.endswith("}t"))
                for node in root.iter()
                if node.tag.endswith("}p")
            )
    if ext == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            if not shutil.which("pdftotext"):
                raise ValueError("请给运行工具包的 Python 安装 pypdf 或提供 pdftotext")
            return subprocess.check_output(
                ["pdftotext", str(src.resolve()), "-"], text=True, timeout=40
            )
        return "\n".join(page.extract_text() or "" for page in PdfReader(src).pages)
    raise ValueError(
        "需要 Markdown、TXT、DOCX 或有文字层的 PDF。旧版 Word 请另存为 DOCX。"
    )


def import_prd(p, src):
    text = material(src)
    if not text.strip():
        raise ValueError("未提取到文本，扫描文档需先 OCR")
    name = p / "docs/PRD" / (src.stem + ".md")
    if name.exists():
        raise ValueError("已有同名材料，请先更换文件名")
    atomic(name, text)
    return name


def requirements(s):
    paths = ["docs/项目状态.md", mdpath(s), f"docs/evidence/{s}/是否表.md"]
    if s not in SKIP:
        paths += ["README.md", f"docs/evidence/{s}/照着做清单.md"]
    return paths


def rules(p):
    path = p / "docs/验收规则.json"
    data = json.loads(path.read_text()) if path.is_file() else {}
    if not isinstance(data, dict) or set(data) - {"场景", "人工项"}:
        raise ValueError("请核对验收规则的场景和人工项")
    cases = data.get("场景", {})
    extra = data.get("人工项", [])
    if (
        not isinstance(cases, dict)
        or (cases and not {"核心路径", "失败边界"} <= set(cases))
        or any(not isinstance(v, str) or "::" not in v for v in cases.values())
        or len(set(cases.values())) != len(cases)
        or not isinstance(extra, list)
        or any(
            not isinstance(v, str) or not v.strip() or any(c in v for c in "|\r\n")
            for v in extra
        )
        or len(set(extra)) != len(extra)
    ):
        raise ValueError("请配置不同的核心路径与失败边界测试，并检查人工项格式")
    return cases, extra


def needs_ui(p, s):
    return phase(s) in ("阶段3", "阶段4", "阶段5") and not api_only(p)


def checklist(p, s):
    items = dict(enumerate(CHECKS, 1))
    if not needs_ui(p, s):
        del items[7]
    if s in SKIP:
        del items[8]
    else:
        items.update(enumerate(rules(p)[1], 11))
    return items


def task(p):
    init(p)
    st = state(p)
    s = st["stage"]
    if s == "完成":
        return "项目已交付。使用 回到 开启新迭代。"
    title, goal, guide, _ = STEPS[phase(s)]
    evidence = p / "docs/evidence" / s
    path = evidence / "是否表.md"
    old = path.read_text() if path.exists() else ""
    saved = {}
    for line in old.splitlines():
        parts = line.split("|")
        if len(parts) >= 6 and parts[1].strip().isdigit():
            saved[int(parts[1]), parts[2].strip()] = line
    rows = checklist(p, s)
    if set(saved) != set(rows.items()):
        if old:
            atomic(p / ".kit/sheets" / s / (str(time.time_ns()) + ".md"), old)
        atomic(
            path,
            "# 验收表 · "
            + s
            + "\n\n|序号|检查项|判定|依据|\n|---|---|---|---|\n"
            + "\n".join(
                saved.get((i, name), f"| {i} | {name} | 待验 | |")
                for i, name in rows.items()
            ),
        )
    from shlex import quote

    from .planning import prompts

    notes = [
        "# " + p.name + " · " + s + " " + title,
        goal,
        *prompts(p, s),
        "请按根目录 AGENTS.md 与 " + guide + " 处理。只实现本轮范围。",
        "## 本轮交付",
        *["- " + v for v in requirements(s)],
    ]
    if s not in SKIP:
        proof = (
            "界面截图（PNG 或 JPEG）"
            if needs_ui(p, s)
            else "接口验证记录（JSON、TXT、MD 或截图）"
        )
        notes += [f"- 本轮{proof}、与当前模型配置匹配的实测记录及自检输出。"]
    if s == "阶段0":
        inputs = sorted(
            f.name
            for f in (p / "docs/PRD").iterdir()
            if f.is_file() and f.name != "说明.md"
        )
        notes += [
            "资料："
            + (
                "、".join(inputs)
                if inputs
                else "暂无。先按 docs/brief.md 访谈用户，每轮不超过五问。"
            )
        ]
    if (p / "docs/评审报告.md").is_file():
        notes.append(
            "审阅 docs/评审报告.md 与 docs/评审.json。上线前逐条核对未满足的指标和回退条件。"
        )
    if st.get("errors"):
        notes += ["## 上次未通过", *["- " + i for i in st["errors"]]]
    notes += [
        "## 下一步",
        "运行 bash kit.sh 自检 "
        + quote(p.name)
        + "，用户逐项核对并确认后再推进。可选后续阶段："
        + ", ".join(options(s, p)),
    ]
    content = "\n\n".join(notes)
    atomic(p / "docs/本阶段任务.md", content)
    if st["status"] == "等待验收" and st.get("stamp") == revision(p):
        return "已通过机器检查，请验收或执行 退回。\n" + content
    if st["status"] != "等待验收" or st.get("stamp") != revision(p):
        st["starts"] = st.get("starts", 0) + 1
        st["status"] = "进行中"
        record(p, st, "生成任务 · 第 " + str(st["starts"]) + " 次")
    return content


def scaffold(p, component):
    if component not in ("backend", "frontend", "all"):
        raise ValueError("请选择 backend、frontend 或 all")
    targets = {
        "backend": ["backend", "scripts"],
        "frontend": ["frontend"],
        "all": ["backend", "scripts", "frontend"],
    }[component]
    for k in targets:
        for src in walk(
            ROOT / "starters" / k,
            {
                ".venv",
                "node_modules",
                "__pycache__",
                ".pytest_cache",
                ".next",
                "dist",
                ".git",
                ".ruff_cache",
                "data",
                "out",
            },
        ):
            if (
                not src.is_file()
                or src.is_symlink()
                or {
                    "node_modules",
                    ".venv",
                    "__pycache__",
                    ".next",
                    ".pytest_cache",
                    "data",
                    ".git",
                    "dist",
                }.intersection(src.parts)
                or (src.name.startswith(".env") and src.name != ".env.example")
            ):
                continue
            target = p / src.relative_to(ROOT / "starters")
            if p.resolve() not in target.resolve().parents:
                raise ValueError("目标越界")
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                if target == p / "frontend/app/product.json":
                    settings = json.loads(src.read_text())
                    settings["title"] = p.name
                    atomic(target, json.dumps(settings, ensure_ascii=False, indent=2))
                else:
                    shutil.copy2(src, target)
    if "backend" in targets and (p / "backend/tests/test_api.py").exists():
        put(
            p / "docs/验收规则.json",
            json.dumps(
                {
                    "场景": {
                        "核心路径": "tests/test_api.py::test_job_success",
                        "失败边界": "tests/test_api.py::test_job_invalid",
                    },
                    "人工项": [],
                },
                ensure_ascii=False,
                indent=2,
            ),
        )
    put(
        p / "README.md",
        f"# {p.name}\n\n请按仓库 docs/starter.md 配置、启动和验证。根据 docs/PRD 的已确认输入和期望输出修改 backend/product.py、frontend/app/product.json 及对应测试。交付前补充实际启动与恢复步骤。",
    )


def walk(root, skip=()):
    for current, dirs, names in os.walk(root):
        dirs[:] = sorted(
            n for n in dirs if n not in skip and not (Path(current) / n).is_symlink()
        )
        for n in sorted(names):
            f = Path(current) / n
            if f.is_file() and not f.is_symlink():
                yield f


def sources(p):
    for path in ["backend", "frontend", "scripts"]:
        for f in walk(
            p / path,
            {
                ".venv",
                "node_modules",
                "__pycache__",
                ".pytest_cache",
                ".next",
                "dist",
                ".git",
                ".ruff_cache",
                "data",
                "out",
            },
        ):
            if {
                ".venv",
                "node_modules",
                "__pycache__",
                ".pytest_cache",
                ".next",
                "dist",
                ".git",
                ".ruff_cache",
                "data",
                "out",
            }.intersection(f.parts):
                continue
            if (
                f.is_file()
                and not f.is_symlink()
                and not f.name.startswith(".env")
                and f.suffix not in {".pyc", ".tsbuildinfo", ".log"}
                and f.name not in ["next-env.d.ts", ".DS_Store"]
            ):
                yield f


def fingerprint(p, files):
    h = hashlib.sha256()
    for f in files:
        h.update(str(f.relative_to(p)).encode() + b"\0")
        h.update(hashlib.sha256(f.read_bytes()).digest())
    return h.hexdigest()


def inputs(p):
    files = list(sources(p))
    for d in (p / "backend", p / "frontend"):
        files += sorted(
            f for f in d.glob(".env*") if f.is_file() and not f.is_symlink()
        )
    return files


def revision(p):
    files = inputs(p)
    files += sorted(
        f
        for f in (p / "docs").rglob("*")
        if f.is_file()
        and not f.is_symlink()
        and f.name
        not in {"本阶段任务.md", "流程状态.txt", "流程历史.txt", "verify-输出.txt"}
    )
    if (p / "README.md").exists():
        files.append(p / "README.md")
    return fingerprint(p, files)
