"""Connect the user's Gmail and send email through it.

The user signs in with Google in their normal browser (the "installed app" flow with PKCE): Google sends
them back to a one-time address on this computer (127.0.0.1), the app swaps the code for a token, and keeps
the long-lived refresh token in Windows Credential Manager (the keyring on Linux). The app asks only for permission to send email
and to know the account's name and address. It cannot read, change or delete anything in the inbox.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import secrets
import sys
import threading
import time
import webbrowser
from collections.abc import Callable, Mapping
from email.message import EmailMessage
from email.utils import formataddr
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

import requests

import config
from core.secret_store import GMAIL_TOKEN_KEY, STORE_NAME, get_secret, set_secret

logger = logging.getLogger(__name__)

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
SCOPES = "openid email profile https://www.googleapis.com/auth/gmail.send"
SIGN_IN_TIMEOUT_SECONDS = 180

_BASE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
CLIENT_FILE = _BASE / "assets" / "google_oauth_client.json"


class GmailError(RuntimeError):
    """Something went wrong; the message is written for the user."""


class GmailDisconnected(GmailError):
    """Google no longer accepts the saved sign-in (the user removed access, or it expired)."""


def client_credentials() -> tuple[str, str] | None:
    """The Google sign-in client: from the environment, else from the file shipped with the app."""
    if config.GOOGLE_OAUTH_CLIENT_ID:
        return config.GOOGLE_OAUTH_CLIENT_ID, config.GOOGLE_OAUTH_CLIENT_SECRET
    try:
        installed = json.loads(CLIENT_FILE.read_text(encoding="utf-8"))["installed"]
        return str(installed["client_id"]), str(installed.get("client_secret", ""))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def is_available() -> bool:
    return client_credentials() is not None


def is_connected() -> bool:
    return bool(config.GMAIL_ADDRESS and get_secret(GMAIL_TOKEN_KEY))


_PAGE = """<!doctype html><meta charset="utf-8"><title>Naukri Job Assistant</title>
<body style="margin:0;display:grid;place-items:center;height:100vh;background:#edf1ef;font-family:Segoe UI,sans-serif;color:#16302a">
<div style="background:#fff;border:1px solid #d5ddd9;border-radius:14px;padding:28px 32px;max-width:420px;text-align:center">
<div style="width:44px;height:44px;margin:0 auto 12px;border-radius:22px;background:{bg};color:{fg};font-size:24px;line-height:44px">{mark}</div>
<h1 style="font-size:20px;margin:0 0 6px">{title}</h1><p style="margin:0;color:#52665f">{note}</p></div></body>"""


def _wait_for_code(server: HTTPServer, state: str) -> dict[str, str]:
    """Serve requests on the loopback address until Google redirects back with this sign-in's state."""
    result: dict[str, str] = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 (name set by http.server)
            query = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
            if query.get("state") != state:
                self.send_response(404)
                self.end_headers()
                return
            result.update(query)
            ok = "code" in query
            page = _PAGE.format(
                bg="#dcebe5" if ok else "#f9e1dc",
                fg="#0d5c4a" if ok else "#a83426",
                mark="✓" if ok else "!",
                title="Gmail is connected" if ok else "Gmail was not connected",
                note="You can close this tab and go back to Naukri Job Assistant." if ok else "Go back to the app and try again.",
            )
            body = page.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args: object) -> None:
            pass

    server.RequestHandlerClass = Handler
    server.timeout = 1
    deadline = time.monotonic() + SIGN_IN_TIMEOUT_SECONDS
    while not result and time.monotonic() < deadline:
        server.handle_request()
    return result


def connect(open_url: Callable[[str], object] = webbrowser.open) -> tuple[str, str]:
    """Sign in with Google in the browser. Returns (address, name) and keeps the token in Credential Manager."""
    creds = client_credentials()
    if creds is None:
        raise GmailError("Gmail sign-in is not set up in this copy of the app.")
    client_id, client_secret = creds
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(24)
    with HTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler) as server:
        redirect_uri = f"http://127.0.0.1:{server.server_address[1]}/"
        params = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": SCOPES,
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "access_type": "offline",
            "prompt": "consent",
        }
        open_url(f"{AUTH_URL}?{urlencode(params)}")
        reply = _wait_for_code(server, state)
    if not reply:
        raise GmailError("No answer from Google within 3 minutes. Try Connect Gmail again.")
    if "code" not in reply:
        raise GmailError("Google did not give permission, so Gmail was not connected.")
    if "gmail.send" not in reply.get("scope", "gmail.send"):
        raise GmailError("Please tick the box that lets the app send email, then connect again.")

    tokens = _post(TOKEN_URL, {
        "client_id": client_id,
        "client_secret": client_secret,
        "code": reply["code"],
        "code_verifier": verifier,
        "grant_type": "authorization_code",
        "redirect_uri": redirect_uri,
    })
    refresh = str(tokens.get("refresh_token") or "")
    if not refresh:
        raise GmailError("Google did not return a lasting sign-in. Remove the app's access in your Google account and connect again.")
    info = requests.get(USERINFO_URL, headers={"Authorization": f"Bearer {tokens['access_token']}"}, timeout=20)
    info.raise_for_status()
    profile = info.json()
    address = str(profile.get("email") or "")
    if not address:
        raise GmailError("Google did not share the account's email address.")
    if not set_secret(GMAIL_TOKEN_KEY, refresh):
        raise GmailError(f"Could not save the Gmail sign-in to {STORE_NAME}.")
    _cache.update(token=str(tokens["access_token"]), expires=time.monotonic() + int(tokens.get("expires_in", 3600)) - 60)
    logger.info("Gmail connected for %s", address)
    return address, str(profile.get("given_name") or profile.get("name") or "")


def disconnect() -> None:
    """Forget the sign-in here and ask Google to cancel it too."""
    token = get_secret(GMAIL_TOKEN_KEY)
    if token:
        try:
            requests.post(REVOKE_URL, data={"token": token}, timeout=15)
        except requests.RequestException as exc:
            logger.warning("Could not tell Google to cancel the Gmail sign-in: %s", type(exc).__name__)
    set_secret(GMAIL_TOKEN_KEY, "")
    _cache.clear()


_cache: dict[str, object] = {}
_lock = threading.Lock()


def _post(url: str, data: dict[str, str]) -> dict:
    try:
        resp = requests.post(url, data=data, timeout=20)
    except requests.RequestException as exc:
        raise GmailError("Could not reach Google. Check the internet connection.") from exc
    body = resp.json() if resp.headers.get("Content-Type", "").startswith("application/json") else {}
    if resp.status_code >= 400:
        if body.get("error") == "invalid_grant":
            raise GmailDisconnected("Gmail access was removed or has expired. Connect Gmail again in Settings.")
        raise GmailError(f"Google refused the request ({body.get('error') or resp.status_code}).")
    return body


def _access_token() -> str:
    with _lock:
        if _cache.get("token") and time.monotonic() < float(_cache.get("expires", 0)):  # type: ignore[arg-type]
            return str(_cache["token"])
        creds = client_credentials()
        refresh = get_secret(GMAIL_TOKEN_KEY)
        if creds is None or not refresh:
            raise GmailDisconnected("Gmail is not connected.")
        tokens = _post(TOKEN_URL, {"client_id": creds[0], "client_secret": creds[1], "refresh_token": refresh, "grant_type": "refresh_token"})
        _cache.update(token=str(tokens["access_token"]), expires=time.monotonic() + int(tokens.get("expires_in", 3600)) - 60)
        return str(_cache["token"])


def build_message(*, sender: str, sender_name: str, to: str, subject: str, html: str, text: str, images: Mapping[str, bytes]) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = formataddr((sender_name or "Naukri Job Assistant", sender))
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    # The templates show their pictures from these attachments (cid:name), so nothing is fetched from the web.
    html_part = msg.get_body(preferencelist=("html",))
    if isinstance(html_part, EmailMessage):
        for name, data in images.items():
            html_part.add_related(data, "image", "png", cid=f"<{name}>", filename=f"{name}.png", disposition="inline")
    return msg


def send(*, to: str, subject: str, html: str, text: str, images: Mapping[str, bytes] | None = None) -> None:
    if not config.GMAIL_ADDRESS:
        raise GmailDisconnected("Gmail is not connected.")
    msg = build_message(sender=config.GMAIL_ADDRESS, sender_name="Naukri Job Assistant", to=to, subject=subject, html=html, text=text, images=images or {})
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    try:
        resp = requests.post(SEND_URL, json={"raw": raw}, headers={"Authorization": f"Bearer {_access_token()}"}, timeout=30)
    except requests.RequestException as exc:
        raise GmailError("Could not reach Gmail. Check the internet connection.") from exc
    if resp.status_code == 401:
        _cache.clear()
        raise GmailDisconnected("Gmail access was removed or has expired. Connect Gmail again in Settings.")
    if resp.status_code >= 400:
        raise GmailError(f"Gmail did not send the email (error {resp.status_code}).")
    logger.info("Sent email '%s' through Gmail", subject)
