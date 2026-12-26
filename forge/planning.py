"""Project-specific plans, interview cards, handoff and repeatable scoring."""

import json
import re

from . import project as k

EXAMPLES = [
    ("经办人需要从资料中提取关键信息", "新用户还是付费用户？", "无法选择验证对象"),
    (
        "输入已脱敏的材料，输出结果和可核对的依据",
        "是否需要批量导入？",
        "无法确定数据契约",
    ),
    ("录入、生成建议、人工复核、保存", "哪些动作要先确认？", "误操作难以撤销"),
    ("不得捏造用户数据或自动发布", "哪些错误必须拦截？", "缺少验收红线"),
    ("先交付单次生成，批量延后", "一期只做哪条路径？", "无法约束成本和工期"),
    ("本地推理，外部预算为零", "可否发送到外部模型？", "可能超预算或数据出域"),
    ("只保存脱敏的业务样本，七天后清理", "需要长期保存吗？", "难以制定删除规则"),
    ("个人本地试用，联调后再邀请", "本地、接口服务还是网页？", "无法确定交付形态"),
]
GUIDE = {
    "阶段0": (
        "核对目标用户、一条反例和最低成功标准，标明证据来源。",
        "八项访谈无空答或已导入有效需求，关键冲突已解决。",
    ),
    "阶段1": (
        "确认成本、数据授权和每轮目标，在方案对照表记录采用与舍弃理由。",
        "技术选型、测试入口、每轮交付和退出条件明确。",
    ),
    "阶段2": (
        "用实际输入调用接口，查看错误、重启后的记录和用户隔离。",
        "至少五条后端测试、实测读回、关键接口截图齐全。",
    ),
    "阶段3-0": (
        "查看代表页面和空态、异常、恢复的路径。",
        "用户确认信息层级、接口、视口和键盘路径。",
    ),
    "阶段3": (
        "在桌面与窄屏完成提交、取消、刷新和回看。",
        "类型、测试、构建通过，附两种布局的操作证据。",
    ),
    "阶段4": (
        "核对评审、环境、预算、回滚目标与发布后的健康状态。",
        "评审可提交，实际服务读写正常，责任人确认访问范围。",
    ),
    "阶段5": (
        "在另一目录复现启动，核对备份恢复、续期责任与回滚记录。",
        "接手人能独立启动；已部署时再核对退出命令行后的服务。",
    ),
}


def prompts(p, s):
    pm, gate = GUIDE[k.phase(s)]
    return [
        "## 验收人操作",
        pm,
        "## 通过条件",
        gate,
        "本轮只写文档，不生成产品代码。"
        if s in k.SKIP
        else "保留真实运行证据，未核验的操作不能判定为通过。",
        "使用 bash kit.sh 方案 生成需求对照、可编辑提纲和交接表。",
    ]


def interview(p):
    f = p / ".kit/interview.json"
    parts = json.loads(f.read_text()) if f.exists() else {}
    if not parts and (p / "docs/PRD/需求访谈.md").exists():
        raise ValueError("已有人工访谈，请直接维护文档")
    ask = [i for i in range(8) if not parts.get(str(i)) or parts[str(i)] == "待确认"][
        :5
    ]
    if not ask:
        return "访谈已完成，请在需求访谈.md 维护后续决定"
    for i in ask:
        label, q = k.QUESTIONS[i]
        example, option, risk = EXAMPLES[i]
        print(
            f"{i + 1}/8 · {label}\n{q} {option}\n建议示例　{example}\n暂缓影响　{risk}"
        )
        try:
            ans = input("输入决定、按推荐，或留空暂缓 > ").strip()
        except EOFError:
            break
        parts[str(i)] = example if ans == "按推荐" else ans or "待确认"
        k.atomic(f, json.dumps(parts, ensure_ascii=False))
        k.atomic(
            p / "docs/PRD/需求访谈.md",
            "\n\n".join(
                "## " + name + "\n\n" + parts.get(str(n), "待确认")
                for n, (name, _) in enumerate(k.QUESTIONS)
            ),
        )
    for question in conflicts(parts.values()):
        print("需要追问 · " + question)
    return (
        "已记录。还有未决项，请再次执行访谈。"
        if any(parts.get(str(i), "待确认") == "待确认" for i in range(8))
        else "八项已记录，请复核需求访谈.md"
    )


def inputs(p):
    return sorted(
        f
        for f in k.walk(p / "docs/PRD")
        if f.name != "说明.md" and f.suffix.lower() in (".md", ".txt", ".pdf", ".docx")
    )


def brief(p):
    docs = inputs(p)
    if not docs:
        raise ValueError("请先导入需求或完成访谈")
    text = []
    for f in docs:
        raw = k.material(f).strip()
        if not raw:
            raise ValueError("需求材料为空 " + f.name)
        if re.search(
            r"(?m)^\s*(?:答复[：:]\s*)?(?:待确认|待补充|TBD|\[阻断\])\s*$|^\s*答复[：:]\s*$|^\s*\[阻断\]",
            raw,
        ):
            raise ValueError("需求仍有待确认项 " + f.name)
        text.append((f.name, raw))
    if len("".join(re.sub(r"\s", "", t) for _, t in text)) < 6:
        raise ValueError("请补充可验收的需求")
    return text


def conflicts(material):
    text = "\n".join(material)
    pairs = [
        (
            r"不出域|禁止外发|仅限本地",
            r"上传至云|发送到外部|调用外部模型",
            "哪些字段获准发送到外部，是否要改用本地模型？",
        ),
        (
            r"不留存|不落盘",
            r"永久保存|长期保存|保留历史",
            "历史保留多久，能否仅保留匿名指标？",
        ),
        (
            r"无需登录|匿名访问",
            r"必须登录|仅限受邀",
            "哪些页面允许匿名访问，哪些需要登录？",
        ),
    ]
    return [
        q
        for left, right, q in pairs
        if re.search(left, text) and re.search(right, text)
    ]


def plan(p):
    directory = p / "docs/规划"
    docs = inputs(p)
    if not docs:
        raise ValueError("请先导入需求")
    table = [
        "# " + p.name + " · 需求与方案对照",
        "",
        "|来源|原始决定或组件|处置|理由|验收证据|",
        "|---|---|---|---|---|",
    ]
    for f in docs:
        for line in k.material(f).splitlines():
            if not line.strip() or set(line.strip()) <= set("|-: "):
                continue
            table.append(
                "|"
                + f.name
                + "|"
                + line.strip().replace("|", " / ")[:240]
                + "|待复核| | |"
            )
    questions = conflicts(table)
    if questions:
        table.extend(["", "## 可能冲突，请核对上下文", *["- " + q for q in questions]])
    table.extend(
        [
            "",
            "## 推荐验证顺序",
            "1. 依据原始决定准备成功样本、边界输入和越权反例。",
            "2. 先交付 API，验证配额、保存、重启和回滚。",
        ]
    )
    if not k.api_only(p):
        table.append("3. 用真实浏览器联调，检查窄屏、断网与取消。")
    k.atomic(directory / "材料提取.md", "\n".join(table))
    k.put(
        directory / "方案对照.md",
        "\n".join(table) + "\n\n复核相同事项是否冲突。记录保留、调整或暂缓及理由。",
    )
    for src in (k.ROOT / "docs/templates").glob("*.md"):
        k.put(directory / src.name, src.read_text().replace("{{产品}}", p.name))
    s = k.state(p)["stage"]
    if s != "完成":
        kind = k.phase(s)
        title, goal, _, _ = k.STEPS[kind]
        k.put(
            p / k.mdpath(s),
            "# "
            + p.name
            + " · "
            + s
            + " "
            + title
            + "\n\n"
            + goal
            + "\n\n"
            + (
                directory
                / (
                    "技术方案.md"
                    if kind in ("阶段1", "阶段2")
                    else "体验与接口.md"
                    if kind.startswith("阶段3")
                    else "交付记录.md"
                    if kind in ("阶段4", "阶段5")
                    else "需求确认.md"
                )
            ).read_text(),
        )
        if s not in k.SKIP:
            k.put(
                p / "docs/evidence" / s / "照着做清单.md",
                "# "
                + s
                + " · 复验路径\n\n"
                + GUIDE[kind][0]
                + "\n\n"
                + (
                    "启动 /health，向 /api/generate 提交一条脱敏的业务样本，按编号查询历史。"
                    if k.api_only(p)
                    else "打开当前阶段交付入口，输入脱敏的业务样本，确认结果保存并在刷新后读回。"
                )
                + "\n\n记录实际操作、截图、失败与恢复情况。",
            )
    return (
        "已提取资料并补齐缺少的模板。请编辑 docs/规划 与本轮交付文件，关闭 [阻断] 项。"
    )


def route(p, target):
    st = k.state(p)
    if target not in ["api", "web", "auto"]:
        raise ValueError("交付形态请选择 api、web 或 auto")
    if st["stage"] in ("阶段4", "阶段5", "完成") or k.phase(st["stage"]).startswith(
        "阶段3"
    ):
        raise ValueError("改变形态前请回到后端轮次")
    st.update(route=target, status="需重验", stamp="")
    k.record(p, st, "切换交付形态 " + target)
    return target


def grade(items):
    if not isinstance(items, list) or not items:
        raise ValueError("请提供评分数组")
    keys = ["准确", "约束", "执行", "表达"]
    rows = []
    identities = set()
    for item in items:
        if (
            not isinstance(item, dict)
            or not all(type(item.get(k)) is int and 1 <= item[k] <= 3 for k in keys)
            or not isinstance(item.get("红线"), bool)
            or not all(
                isinstance(item.get(k), str) and item[k].strip()
                for k in ["编号", "复核人", "依据"]
            )
        ):
            raise ValueError("每项需要编号、复核人、依据、红线和四个 1–3 整数分数")
        if item["编号"] in identities:
            raise ValueError("编号重复")
        identities.add(item["编号"])
        rows.append(
            [
                item["编号"],
                sum(item[q] for q in keys),
                not item["红线"] and min(item[q] for q in keys) >= 2,
            ]
        )
    out = {
        "通过": all(x[-1] for x in rows),
        "平均总分": round(sum(x[1] for x in rows) / len(rows), 2),
        "结果": rows,
        "样本": items,
    }
    return out


def score(p, path):
    out = grade(json.loads(path.read_text()))
    k.atomic(p / "docs/生成质量.json", json.dumps(out, ensure_ascii=False, indent=2))
    return f"平均 {out['平均总分']}/12，" + ("通过" if out["通过"] else "暂停发布")


def backup(p):
    import time
    import zipfile

    path = p / ".kit/backups" / ("handoff-" + str(time.time_ns()) + ".zip")
    path.parent.mkdir(parents=True, exist_ok=True)
    from .checks import secret_scan

    secret_scan(p)
    with zipfile.ZipFile(path, "x", compression=zipfile.ZIP_DEFLATED) as z:
        for f in k.sources(p):
            if f.suffix not in (".db", ".sqlite", ".pem", ".key", ".p12", ".zip"):
                z.write(f, f.relative_to(p))
        for f in p.glob("*/.env.example"):
            z.write(f, f.relative_to(p))
        if (p / "README.md").is_file():
            z.write(p / "README.md", "README.md")
        z.write(k.ROOT / "docs/starter.md", "启动参考.md")
    return str(path)


def reminder(p, date):
    import uuid
    from datetime import date as day
    from datetime import timedelta

    when = day.fromisoformat(date)
    rows = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Product Kit//ZH"]
    for days, label in [(30, "核对资源续期与预算"), (14, "轮换访问凭据并复验服务")]:
        rows.extend(
            [
                "BEGIN:VEVENT",
                "UID:" + uuid.uuid4().hex + "@product-kit",
                "DTSTAMP:"
                + __import__("time").strftime(
                    "%Y%m%dT%H%M%SZ", __import__("time").gmtime()
                ),
                "DTSTART;VALUE=DATE:"
                + (when - timedelta(days=days)).strftime("%Y%m%d"),
                "SUMMARY:" + p.name + " " + label,
                "END:VEVENT",
            ]
        )
    rows += ["END:VCALENDAR", ""]
    path = p / ".kit/提醒.ics"
    path.write_bytes("\r\n".join(rows).encode())
    return "可导入日历 " + str(path)
