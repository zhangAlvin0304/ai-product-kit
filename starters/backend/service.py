"""A newly built container only serves health checks until configured."""

import os

from fastapi import FastAPI

if os.getenv("MODE") in ("production", "local"):
    from main import app
else:
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)

    @app.get("/health")
    def pending():
        return {"ready": False, "reason": "configuration required"}
