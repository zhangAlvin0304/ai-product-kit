"""Use temporary products only. Unit tests stub external stages explicitly."""

import io
import json
import os
import subprocess
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from forge import checks as c
from forge import cli, cloud
from forge import project as k


class Lifecycle(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.home = self.dir / "projects"
        home = patch.object(k, "HOME", self.home)
        home.start()
        self.addCleanup(home.stop)
        self.p = k.create("试点")
        k.atomic(self.p / "docs/PRD/需求.md", "记录登录失败的现象、原因和恢复动作")

    def step(self, stage):
        p = self.p
        self.assertEqual(k.state(p)["stage"], stage)
        k.task(p)
        for file in k.requirements(stage):
            k.put(p / file, "本轮验收用文档样本 · " + stage)
        e = p / "docs/evidence" / stage
        if stage not in k.SKIP:
            (e / "browser.png").write_bytes(
                (k.ROOT / "docs/lifecycle.png").read_bytes()
            )
        sheet = e / "是否表.md"
        k.atomic(sheet, sheet.read_text().replace("待验", "是"))

    def check(self):
        with redirect_stdout(io.StringIO()):
            return c.verify(self.p)

    def test_routes(self):
        for launch in [False, True]:
            if launch:
                self.p = k.create("线上试点")
                k.atomic(self.p / "docs/PRD/需求.md", "用户反馈并验证恢复")
            route = (
                [
                    "阶段0",
                    "阶段1",
                    "阶段2-1",
                    "阶段2-2",
                    "阶段3-0",
                    "阶段3-1",
                    "阶段3-2",
                ]
                + (["阶段4"] if launch else [])
                + ["阶段5", "完成"]
            )
            with (
                patch.object(c, "release_ready", return_value="stub"),
                patch.object(c, "tests", return_value="stub"),
                patch.object(c, "web", return_value="stub"),
                patch.object(c, "restart", return_value="stub"),
                patch.object(c, "live_check", return_value="stub"),
                patch.object(c, "secret_scan", return_value="stub"),
            ):
                for idx, cur in enumerate(route[:-1]):
                    nxt = route[idx + 1]
                    self.step(cur)
                    self.assertTrue(self.check())
                    if cur == "阶段4":
                        k.atomic(
                            self.p / ".kit/published.json",
                            json.dumps({"stamp": k.revision(self.p)}),
                        )
                    self.assertEqual(c.advance(self.p, nxt), nxt)
                self.assertEqual(k.state(self.p)["accepted"], route[:-1])
                c.back(self.p, "阶段2-2")
                self.assertEqual(k.state(self.p)["accepted"], route[:3])
                with self.assertRaises(ValueError):
                    c.back(self.p, "阶段4")

    def test_invalid_jump_and_stale(self):
        self.step("阶段0")
        self.assertTrue(self.check())
        with self.assertRaises(ValueError):
            c.advance(self.p, "阶段4")
        k.atomic(self.p / k.mdpath("阶段0"), "范围发生了变化，请重新核验")
        with self.assertRaises(ValueError):
            c.advance(self.p)
        self.assertTrue(self.check())
        self.assertEqual(c.advance(self.p), "阶段1")

    def test_requires_person(self):
        k.task(self.p)
        k.atomic(self.p / k.mdpath("阶段0"), "文档仅用于验收流程测试")
        self.assertTrue(self.check())
        with self.assertRaises(ValueError):
            c.advance(self.p)

    def test_incomplete(self):
        k.task(self.p)
        self.assertFalse(self.check())
        with self.assertRaises(ValueError):
            c.advance(self.p)
        with self.assertRaises(ValueError):
            c.live_check(self.p, "阶段2-1")
        self.assertFalse(c.valid({"demo": True}))

    def test_many(self):
        k.create("另一个产品")
        with self.assertRaises(ValueError):
            k.select()
        for name in ("../bad", "/", "x y", "-r", ".secret"):
            with self.assertRaises(ValueError):
                k.create(name)
        self.assertNotEqual(k.select("试点"), k.select("另一个产品"))

    def test_load(self):
        file = self.dir / "brief.docx"
        with zipfile.ZipFile(file, "w") as z:
            z.writestr(
                "word/document.xml", '<r xmlns:w="w"><w:p><w:t>访谈输入</w:t></w:p></r>'
            )
        self.assertEqual(k.import_prd(self.p, file).read_text().strip(), "访谈输入")
        with self.assertRaises(ValueError):
            k.import_prd(self.p, file)
        blank = self.dir / "empty.txt"
        k.atomic(blank, "")
        with self.assertRaises(ValueError):
            k.import_prd(self.p, blank)

    def test_scaffold_no_clobber(self):
        file = self.p / "backend/main.py"
        k.atomic(file, "print(42)")
        k.scaffold(self.p, "all")
        self.assertEqual(file.read_text().strip(), "print(42)")
        self.assertTrue((self.p / "frontend/app/page.tsx").is_file())
        self.assertFalse((self.p / "frontend/.env").exists())

    def test_review(self):
        example = json.loads((k.ROOT / "docs/example.json").read_text())
        with self.assertRaises(ValueError):
            cli.assessment(self.p, json.dumps(example))
        example.update(demo=False, items=[], name=self.p.name)
        self.assertEqual(cli.assessment(self.p, json.dumps(example)), "等待样本")
        self.assertTrue((self.p / "docs/PRD/工作台需求.md").is_file())
        with self.assertRaises(ValueError):
            cli.assessment(self.p, "{")
        self.assertEqual(
            json.loads((self.p / "docs/评审.json").read_text())["name"], self.p.name
        )

    def test_leak(self):
        with patch.object(k, "ROOT", self.dir):
            secret = os.urandom(22).hex()
            k.atomic(self.p / "backend/.env", "MODEL_API_KEY=" + secret)
            k.atomic(
                self.p / "frontend/.next/static/out.js", 'const value="' + secret + '"'
            )
            with self.assertRaises(ValueError) as exc:
                c.secret_scan(self.p)
            self.assertNotIn(secret, str(exc.exception))
            (self.p / "frontend/.next/static/out.js").unlink()
            c.secret_scan(self.p)
            subprocess.run(["git", "init", "-q"], cwd=self.dir, check=True)
            subprocess.run(
                ["git", "add", "-f", str(self.p / "backend/.env")],
                cwd=self.dir,
                check=True,
            )
            with self.assertRaises(ValueError):
                c.secret_scan(self.p)

    def test_upload(self):
        src = self.dir / "source"
        out = self.dir / "preview"
        k.atomic(src / "Dockerfile", "FROM scratch")
        k.atomic(src / ".dockerignore", "temp/*\n!temp/test")
        k.atomic(src / "temp/remove", "sample")
        k.atomic(src / "temp/test", "include")
        k.atomic(src / ".env", "MODEL_API_KEY=" + os.urandom(12).hex())
        (src / "link").symlink_to(src / ".env")
        self.assertEqual(cloud.prepare(src, out, []), 3)
        self.assertFalse((out / ".env").exists())
        self.assertTrue((out / "temp/test").is_file())
        k.atomic(src / "foo", "sk-" + "a" * 32)
        with self.assertRaises(ValueError):
            cloud.prepare(src, out, [])

    def test_environment(self):
        f = self.dir / ".env"
        secret = os.urandom(20).hex()
        k.atomic(f, "MODEL_API_KEY=" + secret)
        args = SimpleNamespace(
            from_file=[f],
            keys="MODEL_API_KEY",
            set=["MODE=production"],
            apply=True,
            env_id="tmp",
            service="pilot",
            port=8000,
            min=0,
            max=1,
            cpu=0.25,
            mem=0.5,
            image=None,
        )
        out = io.StringIO()
        with (
            patch.object(
                cloud,
                "invoke",
                side_effect=[
                    {
                        "DeployRecords": [
                            {"ImageUrl": "v2", "DeployTime": 2},
                            {"ImageUrl": "v1", "DeployTime": 1},
                        ]
                    },
                    {"TaskId": "job"},
                    {"Status": "finished"},
                ],
            ) as call,
            redirect_stdout(out),
        ):
            cloud.configure(args)
            body = call.call_args_list[1].args[1]
            self.assertEqual(body["DeployInfo"]["ImageUrl"], "v2")
            self.assertIn("EnvParam", [v["Key"] for v in body["Items"]])
            self.assertNotIn(secret, out.getvalue())
        args.set = ["MODEL_API_KEY=foo"]
        with self.assertRaises(ValueError):
            cloud.configure(args)

    def test_credentials_stdin(self):
        with (
            patch.object(cloud.shutil, "which", return_value="/fake/tcb"),
            patch.object(
                cloud.subprocess,
                "run",
                return_value=SimpleNamespace(
                    returncode=0, stdout='cli\n{"data":{"TaskId":1}}'
                ),
            ) as run,
        ):
            cloud.invoke("UpdateCloudRunServer", {"value": "sensitive"})
            self.assertNotIn("sensitive", str(run.call_args.args[0]))
            self.assertIn("sensitive", run.call_args.kwargs["input"])

    def test_clipboard(self):
        secret = os.urandom(14).hex()
        f = self.dir / ".env"
        with (
            patch.object(k, "ROOT", self.dir),
            patch.object(cloud.shutil, "which", return_value="pbpaste"),
            patch.object(c, "procedure", return_value=secret),
            patch.object(cloud.subprocess, "run") as clear,
            redirect_stdout(io.StringIO()),
        ):
            cloud.clipboard(f, "REST_TOKEN", 20)
            self.assertEqual(f.stat().st_mode & 0o777, 0o600)
            self.assertEqual(cloud.read_env([f])["REST_TOKEN"], secret)
            clear.assert_called_once()

    def test_first_project(self):
        home = self.home / k.DEFAULT
        k.atomic(home / "docs/PRD/brief.md", "首次输入")
        named = k.create("首个项目")
        self.assertFalse(home.exists())
        self.assertTrue((named / "docs/PRD/brief.md").exists())

    def test_live_record_validation(self):
        p = self.p
        st = k.state(p)
        st["stage"] = "阶段2-1"
        k.record(p, st, "隔离验证")
        meta = {
            "model": "fixture",
            "request_id": "fixture",
            "input_tokens": 1,
            "output_tokens": 3,
            "demo": False,
            "persisted": True,
            "schema_ok": True,
            "retries": 0,
            "ms": 12,
        }
        with patch.object(c, "procedure", return_value=json.dumps(meta)):
            c.smoke(p)
        c.live_check(p, st["stage"])
        k.atomic(p / "backend/.env", "MODEL_NAME=changed")
        with self.assertRaises(ValueError):
            c.live_check(p, st["stage"])
        self.assertFalse(c.valid({**meta, "demo": True}))
        self.assertFalse(c.valid({**meta, "request_id": ""}))

    def test_prerequisite(self):
        self.step("阶段0")
        self.assertTrue(self.check())
        c.advance(self.p)
        self.step("阶段1")
        (self.p / k.mdpath("阶段0")).unlink()
        self.assertFalse(self.check())

    def test_stage_name(self):
        for bad in ("阶段1-0", "阶段3", "阶段2-0", "阶段3-001", "../"):
            with self.assertRaises(ValueError):
                k.phase(bad)


if __name__ == "__main__":
    unittest.main()
