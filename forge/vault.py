"""Private local objects, immutable snapshots and restore into new paths only."""

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import time
import zipfile
from pathlib import Path

from . import project as k


def sha(path):
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for data in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(data)
    return digest.hexdigest()


def put(p, path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("请选择普通文件")
    name = sha(path)
    dest = p / ".kit/objects" / name
    dest.parent.mkdir(exist_ok=True, parents=True)
    if not dest.exists():
        with dest.open("xb") as out, path.open("rb") as src:
            shutil.copyfileobj(src, out)
    if sha(dest) != name:
        raise ValueError("文件校验不一致")
    return name


def get(p, name, target):
    if not re.fullmatch("[a-f0-9]{64}", name):
        raise ValueError("对象编号错误")
    src = p / ".kit/objects" / name
    if src.is_symlink() or sha(src) != name:
        raise ValueError("对象已损坏")
    with target.open("xb") as out, src.open("rb") as stream:
        shutil.copyfileobj(stream, out)


def snapshot(p):
    src = p / "backend/data/tasks.db"
    if src.is_symlink() or not src.is_file():
        raise ValueError("没有默认 SQLite 数据库")
    dest = p / ".kit/backups" / (str(time.time_ns()) + ".db")
    dest.parent.mkdir(exist_ok=True, parents=True)
    with sqlite3.connect(src) as db, sqlite3.connect(dest) as backup:
        db.backup(backup)
        if backup.execute("pragma integrity_check").fetchone()[0] != "ok":
            raise ValueError("数据库完整性检查失败")
    k.atomic(dest.with_suffix(".json"), json.dumps({"sha256": sha(dest)}))
    return dest.name


def restore(src, target):
    if target.exists() or target.is_symlink():
        raise ValueError("请选择尚不存在的新路径")
    if src.suffix == ".db":
        if sha(src) != json.loads(src.with_suffix(".json").read_text())["sha256"]:
            raise ValueError("备份摘要不匹配")
        with src.open("rb") as f, target.open("xb") as out:
            shutil.copyfileobj(f, out)
        return
    with zipfile.ZipFile(src) as z:
        files = z.infolist()
        if sum(x.file_size for x in files) > 512 * 1024**2 or any(
            Path(x.filename).is_absolute()
            or ".." in Path(x.filename).parts
            or "\\" in x.filename
            for x in files
        ):
            raise ValueError("压缩包路径或大小不合法")
        if z.testzip():
            raise ValueError("归档校验失败")
        target.mkdir(parents=True)
        z.extractall(target)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("product")
    parser.add_argument("action", choices=["put", "get", "snapshot", "restore"])
    parser.add_argument("args", nargs="*")
    a = parser.parse_args()
    p = k.select(a.product)
    if len(a.args) != {"get": 2, "put": 1, "snapshot": 0, "restore": 2}[a.action]:
        parser.error("请核对文件或目标路径参数")
    if a.action == "snapshot":
        print(snapshot(p))
    elif a.action == "put":
        print(put(p, Path(a.args[0])))
    elif a.action == "get":
        get(p, a.args[0], Path(a.args[1]))
    else:
        name = a.args[0]
        if Path(name).name != name or Path(name).suffix not in (".db", ".zip"):
            raise ValueError("请选择 .kit/backups 中的文件名")
        restore(p / ".kit/backups" / name, Path(a.args[1]))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, zipfile.BadZipFile, sqlite3.Error) as exc:
        sys.exit(str(exc))
