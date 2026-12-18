"""Import every module that registers a job handler, so API and worker share one registry."""
from app.services.ingest import pipeline  # noqa: F401
from app.services.projects import research  # noqa: F401
from app.services.pitch import generate  # noqa: F401
from app.services.radar import run as radar_run  # noqa: F401
