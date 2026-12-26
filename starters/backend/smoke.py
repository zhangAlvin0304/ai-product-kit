"""Explicitly chargeable probe. Print only operational metadata."""

import json
import sys
import uuid

from dotenv import load_dotenv
from engine import generate
from product import PROBE_INPUTS, encode
from store import Store


def probe():
    load_dotenv()
    owner = "smoke-" + uuid.uuid4().hex
    plan, usage = generate(encode(PROBE_INPUTS), live=True)
    db = Store()
    rid = db.write(owner, plan, "probe")
    if db.rows(owner, rid, "probe")[0]["payload"] != plan:
        raise ValueError()
    return dict(usage, persisted=True, schema_ok=True)


if __name__ == "__main__":
    try:
        print(json.dumps(probe()))
    except Exception:  # noqa: BLE001 - do not expose upstream errors at this public boundary
        sys.exit("检查模型参数、网络、数据库及响应格式。")
