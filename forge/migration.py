"""Read legacy records without modifying them. Migration archives exact bytes."""

import re
import shutil
import time

from . import project as k


def legacy(p):
    f = p / "docs/流程状态.txt"
    if (p / ".kit/state.json").exists():
        return False
    return (
        f.exists()
        or (p / "docs/流程历史.txt").exists()
        or (p / "docs/项目状态.md").exists()
    )


def read(p, st):
    f = p / "docs/流程状态.txt"
    fields = {}
    if f.exists():
        fields = dict(
            line.split("=", 1)
            for line in f.read_text(encoding="utf-8-sig").splitlines()
            if "=" in line
        )
    stage = fields.get("阶段", "").strip()
    try:
        k.phase(stage)
    except ValueError:
        stage = "阶段0"
    st.update(
        stage=stage,
        legacy=True,
        status="待迁移",
        tool=fields.get("工具", ""),
        starts=int(fields.get("开工次数") or 0)
        if fields.get("开工次数", "").isdigit()
        else 0,
    )
    hist = p / "docs/流程历史.txt"
    if hist.exists():
        st["events"] = [
            ["历史", "迁移前", line]
            for line in hist.read_text(errors="replace").splitlines()
            if line.strip()
        ]
    return st


def prior(p, target):
    kind = k.phase(target)
    chain = ["阶段0", "阶段1"]
    files = {f.name for f in (p / "docs/阶段文档").glob("*.md")}
    for n in [2, 3]:
        if n == 3:
            chain.append("阶段3-0")
        nums = [
            int(m[1])
            for f in files
            if (m := re.fullmatch(f"阶段{n}-([1-9][0-9]*)技术开发文档.md", f))
        ]
        if kind == f"阶段{n}":
            nums.append(int(target.split("-")[-1]))
        high = max(nums + [1])
        if high > 10000:
            raise ValueError("轮次数异常，请检查阶段文件名")
        chain.extend(f"阶段{n}-{i}" for i in range(1, high + 1))
    if (
        target in ("阶段4", "阶段5", "完成")
        and k.api_only(p)
        and "前端适配声明.md" not in files
    ):
        chain = [step for step in chain if not step.startswith("阶段3")]
    if target == "阶段4" or "上线方案摘要.md" in files:
        chain.append("阶段4")
    chain += ["阶段5", "完成"]
    return chain[: chain.index(target)]


def migrate(p, stage=None):
    if not legacy(p):
        raise ValueError("没有需要迁移的旧流程，现有状态保持不变")
    st = k.state(p)
    if not stage and (
        not (p / "docs/流程状态.txt").exists()
        or not re.search(
            r"(?m)^阶段=" + re.escape(st["stage"]) + r"\s*$",
            (p / "docs/流程状态.txt").read_text(encoding="utf-8-sig"),
        )
    ):
        raise ValueError("请用 迁移 产品名 阶段名 指定真实进度")
    target = stage or st["stage"]
    previous = prior(p, target)
    if target == "完成":
        target = "阶段5"
        previous = previous[:-1]
    folder = p / ".kit/backups" / str(time.time_ns())
    folder.mkdir(parents=True)
    for name in ["流程状态.txt", "流程历史.txt", "项目状态.md", "本阶段任务.md"]:
        src = p / "docs" / name
        if src.is_file():
            shutil.copy2(src, folder / name)
    st.pop("legacy", None)
    if target.startswith("阶段3") or "阶段3-0" in previous:
        st["route"] = "web"
    st.update(
        stage=target,
        status="需复核",
        accepted=previous,
        imported=previous,
        checks={},
        stamp="",
    )
    k.record(p, st, "接续历史，验收需重新核对。备份 " + folder.name)
    k.init(p)
    return "已接续 " + target + "，原文备份 " + str(folder)


def overview(p):
    st = k.state(p)
    if st["status"] == "等待验收" and st.get("stamp") != k.revision(p):
        st["status"] = "需重验"
    return st
