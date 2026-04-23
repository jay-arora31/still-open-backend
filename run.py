"""Entry point for running the backend API server.

Usage:
    uv run run.py
"""
from __future__ import annotations

import uvicorn

from src.config import settings


def main() -> None:
    uvicorn.run(
        "src.api:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level=settings.log_level.lower(),
    )


if __name__ == "__main__":
    main()
