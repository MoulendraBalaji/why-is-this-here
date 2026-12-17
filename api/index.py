"""Vercel Python entrypoint exposing FastAPI `app`."""

from api.main import app

__all__ = ["app"]
