"""OAuth2 authentication flow for Gmail accounts."""

import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build

from config import CREDENTIALS_FILE, DATA_DIR, SCOPES


class _OAuthCallbackHandler(BaseHTTPRequestHandler):
    """Minimal HTTP handler that captures the OAuth callback code."""

    auth_code: str | None = None
    error: str | None = None

    def do_GET(self):
        params = parse_qs(urlparse(self.path).query)
        if "code" in params:
            _OAuthCallbackHandler.auth_code = params["code"][0]
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"<h2>Authentication successful! You can close this tab.</h2>")
        elif "error" in params:
            _OAuthCallbackHandler.error = params.get("error", ["unknown"])[0]
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b"<h2>Authentication failed. Check the terminal for details.</h2>")
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, *args):  # suppress request logs
        pass


def _run_local_server(port: int = 8080) -> str:
    """Start a one-shot local HTTP server and wait for the OAuth callback code."""
    _OAuthCallbackHandler.auth_code = None
    _OAuthCallbackHandler.error = None
    server = HTTPServer(("localhost", port), _OAuthCallbackHandler)
    server.handle_request()  # blocks until exactly one request arrives
    if _OAuthCallbackHandler.error:
        raise RuntimeError(f"OAuth error: {_OAuthCallbackHandler.error}")
    if not _OAuthCallbackHandler.auth_code:
        raise RuntimeError("No auth code received from OAuth callback.")
    return _OAuthCallbackHandler.auth_code


def token_path(account_id: str) -> Path:
    return DATA_DIR / f"token_{account_id}.json"


def load_credentials(account_id: str) -> Credentials | None:
    """Load saved credentials for an account, refreshing if expired."""
    path = token_path(account_id)
    if not path.exists():
        return None
    creds = Credentials.from_authorized_user_file(str(path), SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        _save_credentials(account_id, creds)
    return creds if creds.valid else None


def _save_credentials(account_id: str, creds: Credentials) -> None:
    path = token_path(account_id)
    path.write_text(creds.to_json())


def run_oauth_flow(account_id: str, port: int = 8080) -> tuple[Credentials, str]:
    """
    Run the full OAuth2 browser flow for a new account.

    Returns (credentials, email_address).
    Raises FileNotFoundError if credentials.json is missing.
    """
    if not CREDENTIALS_FILE.exists():
        raise FileNotFoundError(
            f"Google OAuth credentials file not found at {CREDENTIALS_FILE}.\n"
            "Download it from the Google Cloud Console (APIs & Services → Credentials → "
            "OAuth 2.0 Client IDs → Download JSON) and place it there, or set the "
            "GMAIL_MCP_CREDENTIALS environment variable."
        )

    redirect_uri = f"http://localhost:{port}"
    flow = Flow.from_client_secrets_file(
        str(CREDENTIALS_FILE),
        scopes=SCOPES,
        redirect_uri=redirect_uri,
    )

    auth_url, _ = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",  # force refresh token to always be returned
    )

    print(f"\nOpening browser for account '{account_id}'...")
    print(f"If the browser does not open automatically, visit:\n  {auth_url}\n")
    webbrowser.open(auth_url)

    code = _run_local_server(port)
    flow.fetch_token(code=code)
    creds = flow.credentials

    # Discover the email address for labeling this account
    service = build("oauth2", "v2", credentials=creds)
    user_info = service.userinfo().get().execute()
    email = user_info["email"]

    _save_credentials(account_id, creds)
    return creds, email


def revoke_credentials(account_id: str) -> None:
    """Delete saved token for an account."""
    path = token_path(account_id)
    if path.exists():
        path.unlink()
