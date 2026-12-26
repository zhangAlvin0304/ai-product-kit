"""One cancellable inference process. Input stays off the command line."""

import json
import os
import sys

from engine import generate

if __name__ == "__main__":
    value, meta = generate(sys.stdin.read(), live=os.getenv("MODE") == "production")
    print(
        json.dumps(
            {**value, "review_hint": meta.get("review_hint", ""), "demo": meta["demo"]}
        )
    )
