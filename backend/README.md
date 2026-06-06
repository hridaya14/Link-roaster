# Link Roaster — Backend

FastAPI backend that scrapes URLs and generates AI-powered summaries and roasts using NVIDIA NIM (Llama 3.3 70B).

## Requirements

- Python 3.12+
- PostgreSQL (or a Neon serverless connection string)
- NVIDIA API key from [build.nvidia.com](https://build.nvidia.com)

## Setup

**1. Clone and enter the directory**

```bash
cd backend
```

**2. Create a virtual environment and install dependencies**

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

**3. Configure environment variables**

```bash
cp .env.example .env
```

Open `.env` and fill in the required values:

```env
POSTGRES_DATABASE_URL=postgresql://user:pass@host/dbname?sslmode=require
NVIDIA_API_KEY=nvapi-...
```

**4. Run the server**

```bash
uvicorn src.main:app --reload --port 8000
```

The API will be available at `http://localhost:8000`.  
Interactive docs: `http://localhost:8000/docs`

## Docker

```bash
docker build -t link-roaster-backend .
docker run -p 8000:8000 --env-file .env link-roaster-backend
```

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/api/v1/roasts/` | Submit a URL for roasting |
| `GET`  | `/api/v1/roasts/` | List past roasts (paginated) |
| `GET`  | `/api/v1/roasts/{id}` | Fetch a single roast by ID |

## Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `POSTGRES_DATABASE_URL` | PostgreSQL connection string | — |
| `NVIDIA_API_KEY` | NVIDIA NIM API key | — |
| `LLM_MODEL` | Model to use | `meta/llama-3.3-70b-instruct` |
| `LLM_MAX_TOKENS` | Max tokens in LLM response | `1024` |
| `LLM_TEMPERATURE` | LLM temperature | `0.6` |
| `DEBUG` | Enable debug mode | `false` |

> **Note:** Tables are created automatically on first startup via `Base.metadata.create_all()`.
