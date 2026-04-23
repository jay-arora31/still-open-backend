FROM python:3.11-slim

WORKDIR /app

RUN pip install uv

COPY pyproject.toml uv.lock ./

RUN uv sync --frozen --no-dev

COPY run.py ./
COPY src/ ./src/

EXPOSE 8000

CMD ["uv", "run", "run.py"]
