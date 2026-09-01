import hashlib
import hmac
import json
import os
import secrets
import urllib.parse
import urllib.request

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

app = FastAPI(title="PB YouTube Automation")

# IMPORTANT: use the ONE OAuth client configured in Google Cloud.
# Do not hard-code a client ID here; Render supplies it as an environment variable.
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "").strip()
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()

# This must exactly match the Authorized redirect URI in the same Google OAuth client.
REDIRECT_URI = "https://pb-youtube-automation.onrender.com/oauth/callback"

OAUTH_STATE_SECRET = os.getenv("OAUTH_STATE_SECRET", "").strip()
if not OAUTH_STATE_SECRET:
    # A random value is fine for a single process, but Render should set this as a
    # persistent environment variable for stable OAuth sessions across restarts.
    OAUTH_STATE_SECRET = secrets.token_hex(32)

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
YOUTUBE_SCOPE = "https://www.googleapis.com/auth/youtube.upload"

_latest_token = None


def make_state() -> str:
    nonce = secrets.token_urlsafe(32)
    signature = hmac.new(
        OAUTH_STATE_SECRET.encode(), nonce.encode(), hashlib.sha256
    ).hexdigest()
    return f"{nonce}.{signature}"


def valid_state(state: str) -> bool:
    try:
        nonce, signature = state.rsplit(".", 1)
    except ValueError:
        return False
    expected = hmac.new(
        OAUTH_STATE_SECRET.encode(), nonce.encode(), hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(signature, expected)


@app.get("/", response_class=HTMLResponse)
def home():
    status = "connected" if _latest_token else "not connected"
    return f"""<!doctype html>
<html><head><title>PB YouTube Automation</title></head>
<body>
<h1>PB YouTube Automation</h1>
<p>Service is running.</p>
<p>Google OAuth: <strong>{status}</strong></p>
<p><a href='/auth/google'>Connect YouTube with Google</a></p>
<p><a href='/health'>Health check</a></p>
</body></html>"""


@app.get("/health")
def health():
    return {
        "status": "ok",
        "google_oauth_configured": bool(GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET),
        "redirect_uri": REDIRECT_URI,
    }


@app.get("/auth/google")
def auth_google():
    if not GOOGLE_CLIENT_ID or not GOOGLE_CLIENT_SECRET:
        return JSONResponse(
            {"error": "GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET must be configured on Render."},
            status_code=500,
        )

    state = make_state()
    params = {
        "client_id": GOOGLE_CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": YOUTUBE_SCOPE,
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
    }
    url = GOOGLE_AUTH_URL + "?" + urllib.parse.urlencode(params)
    redirect = RedirectResponse(url=url, status_code=302)
    redirect.set_cookie(
        "oauth_state",
        state,
        httponly=True,
        secure=True,
        samesite="lax",
        max_age=600,
    )
    return redirect


@app.get("/oauth/callback")
def oauth_callback(request: Request):
    global _latest_token

    error = request.query_params.get("error")
    if error:
        return JSONResponse({"status": "denied", "error": error}, status_code=400)

    code = request.query_params.get("code")
    state = request.query_params.get("state", "")
    saved_state = request.cookies.get("oauth_state", "")

    if not code:
        return JSONResponse({"error": "Missing OAuth authorization code."}, status_code=400)
    if not state or not saved_state or not hmac.compare_digest(state, saved_state):
        return JSONResponse({"error": "Invalid OAuth state."}, status_code=400)
    if not valid_state(state):
        return JSONResponse({"error": "Invalid OAuth state signature."}, status_code=400)
    if not GOOGLE_CLIENT_ID or not GOOGLE_CLIENT_SECRET:
        return JSONResponse({"error": "OAuth client is not configured."}, status_code=500)

    payload = urllib.parse.urlencode(
        {
            "code": code,
            "client_id": GOOGLE_CLIENT_ID,
            "client_secret": GOOGLE_CLIENT_SECRET,
            "redirect_uri": REDIRECT_URI,
            "grant_type": "authorization_code",
        }
    ).encode()

    try:
        req = urllib.request.Request(
            GOOGLE_TOKEN_URL,
            data=payload,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as response:
            token = json.loads(response.read().decode())
    except Exception as exc:
        return JSONResponse(
            {"error": "Google token exchange failed", "detail": str(exc)},
            status_code=502,
        )

    if "access_token" not in token:
        return JSONResponse(
            {"error": "Google did not return an access token", "response": token},
            status_code=502,
        )

    _latest_token = token
    return JSONResponse(
        {
            "status": "connected",
            "scope": token.get("scope", YOUTUBE_SCOPE),
            "refresh_token_received": bool(token.get("refresh_token")),
        }
    )


@app.get("/oauth/status")
def oauth_status():
    if not _latest_token:
        return {"connected": False}
    return {
        "connected": True,
        "scope": _latest_token.get("scope", YOUTUBE_SCOPE),
        "has_refresh_token": bool(_latest_token.get("refresh_token")),
        "token_type": _latest_token.get("token_type"),
    }
