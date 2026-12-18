"""Import every module that registers a job handler, so API and worker share one registry."""
from app.services.ingest import pipeline  # noqa: F401
