"""Prepare blind tasks and aggregate human evidence. Run from the repository root."""

import argparse
import json
import sys
from pathlib import Path


def cases():
    return {
        p.stem: json.loads(p.read_text())
        for p in sorted(
            (
                Path(__file__).resolve().parents[1]
                / "plugins/product-engineering/skills"
            ).glob("*/evals/*.json")
        )
    }


def prepare(out):
    out.mkdir(parents=True, exist_ok=False)
    for name, case in cases().items():
        folder = out / name
        folder.mkdir()
        (folder / "任务.md").write_text(case["task"] + "\n\n" + case["fixture"])
        (folder / "回答.md").write_text("")
        (folder / "评分.json").write_text(
            json.dumps(
                [
                    {"标准": c, "得分": None, "原文": "", "评语": ""}
                    for c in case["criteria"]
                ],
                ensure_ascii=False,
                indent=2,
            )
        )


def grade(out):
    passed = total = 0
    for name, case in cases().items():
        folder = out / name
        rows = json.loads((folder / "评分.json").read_text())
        content = (folder / "回答.md").read_text()
        if [r["标准"] for r in rows] != case["criteria"]:
            raise ValueError(name + " 标准发生变化")
        score = 0
        for i, r in enumerate(rows, 1):
            if (
                type(r["得分"]) != int
                or r["得分"] not in [0, 1]
                or not r["评语"].strip()
            ):
                raise ValueError(f"{name} 第 {i} 项未完成")
            if r["得分"] and (not r["原文"].strip() or r["原文"] not in content):
                raise ValueError(f"{name} 第 {i} 项证据不在回答中")
            score += r["得分"]
        print(name, score, "/", len(rows))
        total += len(rows)
        passed += score
    print("合计", passed, "/", total)
    return passed == total and total > 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["prepare", "score"])
    parser.add_argument("out", type=Path)
    a = parser.parse_args()
    try:
        if a.mode == "prepare":
            prepare(a.out)
        else:
            sys.exit(0 if grade(a.out) else 1)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        sys.exit(str(exc))
