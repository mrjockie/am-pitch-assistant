import logging

from fastapi import FastAPI

from app.api import admin, auth, glossary, kb, templates, toolkits, users
from app.worker import registry  # noqa: F401  (job handlers must be registered before enqueueing)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

app = FastAPI(title="AM Pitch Assistant API", version="0.1.0")

for r in (auth.router, users.router, toolkits.router, kb.router, glossary.router, templates.router, admin.router):
    app.include_router(r)
