# PB YouTube Automation

Render-ready FastAPI service for the PB YouTube Automation project.

## Run locally

```bash
pip install -r requirements.txt
uvicorn app:app --reload
```

## Render

The included `render.yaml` uses:

- Build: `pip install -r requirements.txt`
- Start: `uvicorn app:app --host 0.0.0.0 --port $PORT`

Do not commit OAuth client secrets. Store them as Render environment variables.
