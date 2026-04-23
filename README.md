# Still Open — Backend

FastAPI backend that predicts whether a restaurant is currently open using AI agents.

## Requirements

- Python 3.11+
- [uv](https://docs.astral.sh/uv/getting-started/installation/)

## Setup

**1. Clone the repo**

```bash
git clone https://github.com/jay-arora31/still-open-backend.git
cd still-open-backend
```

**2. Install dependencies**

```bash
uv sync
```

**3. Configure environment**

```bash
cp .env.example .env
```

Fill in your API keys in `.env`:

| Variable | Description |
|---|---|
| `OPENAI_API_KEY` | OpenAI API key |
| `GOOGLE_PLACES_API_KEY` | Google Places API key |
| `SERPAPI_KEY` | SerpApi key |
| `LOGFIRE_API_KEY` | Logfire observability key |
| `ALLOWED_ORIGINS` | Comma-separated allowed CORS origins |

**4. Run the server**

```bash
uv run run.py
```

API is available at `http://localhost:8000`.  
Interactive docs at `http://localhost:8000/docs`.

## Docker

```bash
docker build -t still-open-backend .
docker run -p 8000:8000 --env-file .env still-open-backend
```
