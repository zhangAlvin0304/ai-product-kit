"""Regression cases. The only executable visible as tcb is our local recorder."""

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from forge import agent, cli, cloud, migration, planning, vault
from forge import checks as c
from forge import project as k


class Delivery(unittest.TestCase):
    def setUp(self):
        lab = tempfile.TemporaryDirectory()
        self.addCleanup(lab.cleanup)
        self.d = Path(lab.name)
        h = patch.object(k, "HOME", self.d / "projects")
        h.start()
        self.addCleanup(h.stop)
        self.p = k.create("测试")
        k.atomic(
            self.p / "docs/PRD/范围.md", "用户找不到导出入口，验证找到入口的首用时长。"
        )
        self.review = json.loads((k.ROOT / "docs/example.json").read_text())
        self.review.update(name=self.p.name, demo=False, checks=[True] * 4)

    def test_read_old_name(self):
        p = k.HOME / "有 空格"
        f = p / "docs/流程状态.txt"
        k.atomic(f, "阶段=阶段3-1\n开工次数=5")
        h = p / "docs/流程历史.txt"
        k.atomic(h, "保留我")
        before = [v.read_bytes() for v in (f, h)]
        with contextlib.redirect_stdout(io.StringIO()):
            cli.main(["列表"])
            cli.main(["状态", p.name])
        self.assertEqual(k.state(p)["stage"], "阶段3-1")
        with self.assertRaises(ValueError):
            k.task(p)
        self.assertEqual([v.read_bytes() for v in (f, h)], before)
        migration.migrate(p)
        archive = next((p / ".kit/backups").iterdir())
        self.assertEqual([(archive / v.name).read_bytes() for v in (f, h)], before)
        self.assertEqual(k.state(p)["starts"], 5)
        self.assertIn("保留我", h.read_text())

    def test_interview_and_plan(self):
        p = self.p
        with (
            contextlib.redirect_stdout(io.StringIO()),
            patch("builtins.input", side_effect=[""] + ["按推荐"] * 8),
        ):
            planning.interview(p)
            with self.assertRaises(ValueError):
                planning.brief(p)
            planning.interview(p)
        planning.brief(p)
        planning.plan(p)
        self.assertIn("导出", (p / "docs/规划/方案对照.md").read_text())
        self.assertIn("[阻断]", (p / k.mdpath("阶段0")).read_text())

    def test_return_stale(self):
        p = self.p
        k.task(p)
        sheet = p / "docs/evidence/阶段0/是否表.md"
        k.atomic(sheet, sheet.read_text().replace("待验", "通过"))
        k.atomic(p / k.mdpath("阶段0"), "第一个需求文档，暂时合格。")
        with (
            contextlib.redirect_stdout(io.StringIO()),
            patch.object(c, "secret_scan", return_value="OK"),
        ):
            self.assertTrue(c.verify(p))
        k.atomic(p / k.mdpath("阶段0"), "需求发生重大变化。")
        self.assertEqual(migration.overview(p)["status"], "需重验")
        c.reject(p, "缺少反例")
        self.assertIn("缺少反例", (p / "docs/本阶段任务.md").read_text())
        self.assertEqual(c.sheet(p, "阶段0")[1], "待验")
        self.assertTrue(list((p / ".kit/rounds").glob("*/阶段0/是否表.md")))

    def test_secret_output(self):
        for target in [
            "backend/dist/file.js",
            "frontend/.next/server/a.js",
            "frontend/out/a.js",
        ]:
            f = self.p / target
            k.atomic(f, "sk-" + "A" * 24)
            with self.assertRaises(ValueError):
                c.secret_scan(self.p)
            k.atomic(f, "after-task-async-storage")
            c.secret_scan(self.p)

    def test_assessment_and_grading(self):
        p = self.p
        cli.assessment(p, json.dumps(self.review))
        with self.assertRaises(ValueError):
            c.release_ready(p)
        goal = p / "docs/PRD/工作台需求.md"
        before = goal.read_text()
        with self.assertRaises(ValueError):
            cli.assessment(p, json.dumps(dict(self.review, goal="")))
        self.assertEqual(goal.read_text(), before)
        with self.assertRaises(ValueError):
            cli.assessment(p, json.dumps(self.review), "expired")
        for item in self.review["items"]:
            item["b"]["label"] = item["expected"]
        cli.assessment(p, json.dumps(self.review))
        c.release_ready(p)
        data = [
            dict(
                编号="1",
                复核人="测试",
                依据="缺少指标",
                准确=3,
                执行=1,
                约束=3,
                表达=3,
                红线=False,
            )
        ]
        f = self.d / "score.json"
        k.atomic(f, json.dumps(data))
        planning.score(p, f)
        with self.assertRaises(ValueError):
            c.release_ready(p)
        data[0]["执行"] = 2
        k.atomic(f, json.dumps(data))
        planning.score(p, f)
        c.release_ready(p)

    def test_agent(self):
        p = self.p
        out = agent.search(p, "导出")
        self.assertEqual(out[0]["source"], "范围.md")
        self.assertEqual(out[0]["line"], 1)
        request = dict(
            method="tools/call",
            params=dict(name="search", arguments=dict(query="导出")),
        )
        self.assertIn("入口", agent.rpc(p, request)["content"][0]["text"])
        request["params"]["name"] = "write"
        with self.assertRaises(ValueError):
            agent.rpc(p, request)

    def test_vault(self):
        z = self.d / "invalid.zip"
        with zipfile.ZipFile(z, "w") as handle:
            handle.writestr("../escaped", "no")
        with self.assertRaises(ValueError):
            vault.restore(z, self.d / "target")

    def test_cloud_cli_offline(self):
        log = self.d / "calls"
        dummy = self.d / "tcb"
        k.atomic(
            dummy,
            """#!/usr/bin/env node
const a=process.argv.slice(2),fs=require('fs');
fs.appendFileSync(process.env.KIT_LOG,JSON.stringify(a.slice(0,a.indexOf('--body')<0?a.length:a.indexOf('--body')))+'\\n')
let data={};
if(a[1]==='list')data=[{EnvId:'sandbox'}]
if(a[1]==='usage')data={summary:{totalCreditsValue:70,totalCredits:100}}
if(a[2]==='DescribeCloudRunDeployRecord')data={DeployRecords:[{ImageUrl:'fixture',DeployTime:1}]}
if(a[2]==='UpdateCloudRunServer')data={TaskId:'test'}
if(a[2]==='DescribeServerManageTask')data={Status:'finished'}
console.log(JSON.stringify({data}))
""",
        )
        dummy.chmod(0o700)
        (self.d / "node").symlink_to(shutil.which("node"))
        p = self.p
        k.scaffold(p, "backend")

        def invoke(op, *args, env="sandbox"):
            argv = [
                "cloud",
                op,
                "--project",
                p.name,
                "--env-id",
                env,
                "--service",
                "test",
                "--port",
                "8000",
                "--apply",
                *args,
            ]
            with patch.object(sys, "argv", argv):
                cloud.main()

        out = io.StringIO()
        with (
            contextlib.redirect_stdout(out),
            patch.dict(os.environ, {"PATH": str(self.d), "KIT_LOG": str(log)}),
        ):
            src = ["--source", str(p / "backend")]
            with self.assertRaises(ValueError):
                invoke("deploy", *src)
            self.assertFalse(log.exists())
            with patch.object(c, "release_guard", return_value="stamp"):
                with self.assertRaises(ValueError):
                    invoke("deploy", *src, env="other")
                self.assertNotIn('"deploy"', log.read_text())
                invoke("deploy", *src, "--access", "VPC", "--warn-bytes", "20")
                self.assertTrue((p / ".kit/published.json").exists())
                invoke("configure", "--set", "MODE=production")
                invoke("deploy", *src, "--canary")
                self.assertFalse((p / ".kit/published.json").exists())
                for q in ("10", "promote"):
                    invoke("traffic", "--change", q)
                self.assertTrue((p / ".kit/published.json").exists())
                invoke("traffic", "--change", "rollback")
        rows = [json.loads(line) for line in log.read_text().splitlines()]
        self.assertTrue(any("VPC" in row and "--wait" in row for row in rows))
        self.assertTrue(any("--traffic" in row and "--wait" not in row for row in rows))
        self.assertTrue(any("90" in row and "10" in row for row in rows))
        self.assertIn("大文件", out.getvalue())
        self.assertIn("70% 预警", out.getvalue())
        self.assertFalse((p / ".kit/published.json").exists())

    def test_editor(self):
        with (
            patch.dict(os.environ, {"KIT_EDITOR": "edit -i '{prompt}'"}),
            patch.object(cli.subprocess, "call", return_value=0) as run,
            patch("builtins.input", side_effect=["y", "n", "n"]),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            cli.launch(self.p)
            args = run.call_args[0][0]
            self.assertEqual(args[:2], ["edit", "-i"])
            self.assertIn(self.p.name, args[2])
            cli.reset_tool(self.p)
            os.environ["KIT_EDITOR"] = ""
            cli.launch(self.p)
            run.assert_called_once()

    def test_project_checks(self):
        p = self.p
        st = k.state(p)
        st.update(stage="阶段2-1", route="api")
        k.record(p, st, "fixture")
        k.scaffold(p, "backend")
        path = p / "docs/验收规则.json"
        rules = json.loads(path.read_text())
        rules["人工项"] = ["脱敏导出可回读"]
        k.atomic(path, json.dumps(rules))
        k.task(p)
        sheet = p / "docs/evidence/阶段2-1/是否表.md"
        self.assertNotIn("移动端", sheet.read_text())
        self.assertIn("脱敏导出", sheet.read_text())
        k.atomic(
            sheet,
            sheet.read_text()
            .replace("待验", "是")
            .replace("脱敏导出可回读 | 是", "脱敏导出可回读 | 待验"),
        )
        with self.assertRaisesRegex(ValueError, "11"):
            c.manual(p, "阶段2-1")
        k.atomic(sheet, sheet.read_text().replace("待验", "通过"))
        c.manual(p, "阶段2-1")
        out = "\n".join(case + " PASSED" for case in rules["场景"].values())
        with patch.object(c, "procedure", return_value=out):
            self.assertIn("2 条", c.tests(p))
        with patch.object(
            c,
            "procedure",
            return_value=out.replace("invalid PASSED", "invalid SKIPPED"),
        ):
            with self.assertRaisesRegex(ValueError, "失败边界"):
                c.tests(p)
        rules["人工项"] = ["另一个条件"]
        k.atomic(path, json.dumps(rules))
        with self.assertRaises(ValueError):
            c.sheet(p, "阶段2-1")
        k.task(p)
        self.assertEqual(c.sheet(p, "阶段2-1")[11], "待验")

    def test_history_and_layout(self):
        p = self.p
        k.task(p)
        f = p / k.mdpath("阶段0")
        k.atomic(f, "文档内容仅供测试使用")
        with patch.object(k, "ROOT", self.d):
            (self.d / "docs").mkdir()
            k.atomic(self.d / "docs/产品.md", "附加说明允许存在")
            for path in [self.d / "app.py", self.d / "docs/项目状态.md"]:
                k.atomic(path, "位置错误")
                with self.assertRaises(ValueError):
                    c.layout(p, "阶段0")
                path.unlink()
            c.layout(p, "阶段0")
        prior = k.state(p)
        prior.update(accepted=["阶段0"], stage="阶段1")
        k.record(p, prior, "fixture")
        k.task(p)
        k.atomic(p / k.mdpath("阶段1"), "新的阶段文档内容")
        k.atomic(f, "")
        with self.assertRaises(ValueError):
            c.layout(p, "阶段1")

    def test_cli_smoke_history(self):
        p = self.p
        st = k.state(p)
        st["stage"] = "阶段2-1"
        k.record(p, st, "fixture")
        for rid in ["first", "second"]:
            meta = dict(
                model="fixture",
                request_id=rid,
                ms=4,
                retries=0,
                demo=False,
                persisted=True,
                schema_ok=True,
                input_tokens=1,
                output_tokens=2,
            )
            with patch.object(c, "procedure", return_value=json.dumps(meta)):
                c.smoke(p)
        self.assertIn("second", c.live_check(p, "阶段2-1"))
        self.assertIn("first", (p / "docs/evidence/阶段2-1/冒烟记录.md").read_text())
        st.update(accepted=["阶段2-1"], stage="阶段3-1")
        k.record(p, st, "fixture")
        k.atomic(p / "frontend/app/page.tsx", "UI change")
        with patch("time.time", return_value=9999999999):
            self.assertIn("second", c.live_check(p, "阶段3-1"))
        k.atomic(p / "backend/product.py", "changed")
        with self.assertRaises(ValueError):
            c.live_check(p, "阶段3-1")

    def test_only_local_release(self):
        p = self.p
        st = k.state(p)
        st.update(stage="阶段4", status="等待验收")
        k.record(p, st, "fixture")
        k.task(p)
        sheet = p / "docs/evidence/阶段4/是否表.md"
        k.atomic(sheet, sheet.read_text().replace("待验", "通过"))
        for item in self.review["items"]:
            item["b"]["label"] = item["expected"]
        cli.assessment(p, json.dumps(self.review))
        state = k.state(p)
        state.update(status="等待验收", stamp=k.revision(p))
        k.record(p, state, "fixture")
        with patch.object(c, "live_check"):
            c.release_guard(p)
            k.atomic(p / "README.md", "变动")
            with self.assertRaises(ValueError):
                c.release_guard(p)

    def test_conflicts(self):
        self.assertEqual(
            len(planning.conflicts(["匿名访问", "必须登录", "禁止外发", "发送到外部"])),
            2,
        )

    def test_starter_is_product_neutral(self):
        p = self.p
        k.scaffold(p, "all")
        ui = json.loads((p / "frontend/app/product.json").read_text())
        self.assertEqual(ui["title"], p.name)
        self.assertEqual(set(ui["fields"]), {"result", "basis"})
        self.assertNotIn("反馈", (p / "backend/product.py").read_text())
        self.assertNotIn("实验", (p / "frontend/app/page.tsx").read_text())
        with self.assertRaises(ValueError):
            k.scaffold(p, "example")

    def test_refresh_plan(self):
        planning.plan(self.p)
        dest = self.p / "docs/规划/方案对照.md"
        k.atomic(dest, dest.read_text().replace("|待复核|", "|采用|") + "\n补充说明")
        k.atomic(self.p / "docs/PRD/新增.md", "新的要求")
        planning.plan(self.p)
        self.assertIn("采用", dest.read_text())
        self.assertIn("补充说明", dest.read_text())
        self.assertIn("新的要求", dest.read_text())
        self.assertEqual(len(list(dest.parent.iterdir())), 1)
