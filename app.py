import os
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse

app = FastAPI(title="PB YouTube Automation")

@app.get("/", response_class=HTMLResponse)
def home():
    return """<!doctype html><html><head><title>PB YouTube Automation</title></head><body><h1>PB YouTube Automation</h1><p>Service is running.</p><p><a href='/health'>Health check</a></p></body></html>"""

@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/oauth/callback")
def oauth_callback(request: Request):
    return JSONResponse({"status": "received", "query": dict(request.query_params)})
