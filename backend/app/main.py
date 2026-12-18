import logging

from fastapi import FastAPI

from app.api import admin, auth, glossary, kb, learning, pitch, projects, radar, templates, toolkits, users
from app.worker import registry  # noqa: F401  (job handlers must be registered before enqueueing)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

from app.config import get_settings  # noqa: E402

_s = get_settings()
if _s.jwt_secret == "change-me-in-env" or len(_s.jwt_secret) < 32:
    if _s.app_env != "dev":
        raise RuntimeError("JWT_SECRET must be set to at least 32 random characters")
    logging.getLogger(__name__).warning("JWT_SECRET is weak or default; fine for local dev only")

app = FastAPI(title="AM Pitch Assistant API", version="0.5.0")

for r in (auth.router, users.router, toolkits.router, kb.router, glossary.router, templates.router, admin.router,
          projects.router, pitch.router, radar.router, radar.notifications_router, learning.router):
    app.include_router(r)
