"""Entry point for running the backend API server.

Usage:
    uv run run.py
"""
from __future__ import annotations

import os

import uvicorn

from src.config import settings


def main() -> None:
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run(
        "src.api:app",
        host="0.0.0.0",
        port=port,
        reload=False,
        log_level=settings.log_level.lower(),
    )


if __name__ == "__main__":
    main()
