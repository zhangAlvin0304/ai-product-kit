"""Build a disposable copy, exercise real persistence, never call a provider."""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from forge import checks as c
from forge import project as k


def main():
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "product"
        k.scaffold(p, "all")
        cache = os.environ.get("KIT_DEPENDENCIES")
        if cache:
            shutil.copytree(cache, p / "frontend/node_modules", symlinks=True)
        else:
            subprocess.run(
                ["npm", "ci", "--no-fund", "--no-audit"], cwd=p / "frontend", check=True
            )
        for test in (c.tests, c.restart, c.web, c.secret_scan):
            print(test(p), flush=True)
        for key in list(os.environ):
            if key.startswith(("MODEL_", "REST_")):
                os.environ.pop(key)
        try:
            c.procedure(p / "backend", [sys.executable, "smoke.py"])
        except ValueError:
            print("已确认缺失凭据时，真实模型检查会终止")
        else:
            raise RuntimeError("缺少配置时不应视为模型实测成功")


if __name__ == "__main__":
    main()
