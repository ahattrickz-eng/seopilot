"""Sign in with Google, so customers connect Google products without handling key files.

The browser opens Google's own page and comes back to FRONTEND_ORIGIN/insights/google with a
one-time code. That page hands the code to us with the customer's login. A code is accepted only
from the customer who started the sign-in, once, within ten minutes. The long-lived token is
stored encrypted and is never sent to the browser. All access is used for reading only.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import threading
import time
from urllib.parse import urlencode

import httpx

from app.analytics.types import AnalyticsError
from app.analytics.vault import decrypt, encrypt
from app.config.settings import settings
from app.database.ids import InvalidId, ObjectId

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
STATE_SECONDS = 600
MAX_ACCOUNTS = 20
AGAIN = "Google access has ended. Choose Sign in with Google again, with the same Google account"

_tokens: dict[str, tuple[float, str]] = {}  # account id -> (valid until, access token)
_lock = threading.Lock()


def _client() -> httpx.Client:
    return httpx.Client(timeout=60)


def ready() -> bool:
    return bool(settings.GOOGLE_OAUTH_CLIENT_ID and settings.GOOGLE_OAUTH_CLIENT_SECRET)


def redirect_uri() -> str:
    return f"{settings.FRONTEND_ORIGIN.rstrip('/')}/insights/google"


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _forget(account_id: str) -> None:
    with _lock:
        _tokens.pop(account_id, None)


def start(db, user_id: str, scope: str) -> str:
    """The address of Google's sign-in page."""
    if not ready():
        raise AnalyticsError("Google sign-in is not set up yet. An administrator can do that in Platform settings")
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
    db.insight_google_states.delete_many({"user_id": user_id})  # only the latest attempt counts
    db.insight_google_states.insert_one({
        "state": _hash(state), "user_id": user_id, "verifier": encrypt(verifier), "scope": scope,
        "expires": int(time.time()) + STATE_SECONDS})
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return f"{AUTH_URL}?" + urlencode({
        "client_id": settings.GOOGLE_OAUTH_CLIENT_ID, "redirect_uri": redirect_uri(), "response_type": "code",
        "scope": f"openid email {scope}", "state": state, "code_challenge": challenge, "code_challenge_method": "S256",
        "access_type": "offline", "prompt": "consent select_account", "include_granted_scopes": "true"})


def _post(url: str, data: dict) -> tuple[int, dict]:
    try:
        with _client() as client:
            answer = client.post(url, data=data)
            body = answer.json() if answer.content else {}
    except (httpx.HTTPError, ValueError):
        raise AnalyticsError("Google did not answer. Try again in a moment")
    return answer.status_code, body if isinstance(body, dict) else {}


def _credentials() -> dict:
    return {"client_id": settings.GOOGLE_OAUTH_CLIENT_ID, "client_secret": settings.GOOGLE_OAUTH_CLIENT_SECRET}


def finish(db, user_id: str, state: str, code: str) -> dict:
    """Trade the one-time code for access, and save the Google account."""
    query = {"state": _hash(state), "user_id": user_id}
    started = db.insight_google_states.find_one(query)
    # Deleting is the claim: of two requests with the same code, only one gets past this line
    if not started or not db.insight_google_states.delete_one(query).deleted_count or started["expires"] < time.time():
        raise AnalyticsError("This sign-in is no longer valid. Start again")
    status, body = _post(TOKEN_URL, {
        **_credentials(), "grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri(),
        "code_verifier": decrypt(started["verifier"])})
    if status >= 400 or not body.get("access_token"):
        raise AnalyticsError(f"Google refused the sign-in: {body.get('error_description') or body.get('error') or status}"[:300])
    granted = set(str(body.get("scope") or "").split())
    if started["scope"] not in granted:
        raise AnalyticsError("Access was not given. Sign in again, and tick the box that lets SEO Pilot see your data")
    try:  # straight from Google over HTTPS, so the signature needs no second check
        part = body["id_token"].split(".")[1]
        person = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
        sub, email = str(person["sub"]), str(person.get("email") or "Google account")
    except (KeyError, IndexError, ValueError, AttributeError, TypeError):
        raise AnalyticsError("Google did not say which account this is. Try again")
    if not body.get("refresh_token"):
        raise AnalyticsError("Google did not give lasting access. Sign in again")

    mine = {"user_id": user_id, "sub": sub}
    values = {"email": email, "refresh_token": encrypt(body["refresh_token"]), "scopes": sorted(granted),
              "client_id": settings.GOOGLE_OAUTH_CLIENT_ID, "connected_at": int(time.time())}
    account = db.insight_google_accounts.find_one(mine)
    if account:  # the same account again repairs the data sources that already use it
        db.insight_google_accounts.update_one({"_id": account["_id"]}, {"$set": values})
    else:
        if db.insight_google_accounts.count_documents({"user_id": user_id}) >= MAX_ACCOUNTS:
            raise AnalyticsError(f"You can connect up to {MAX_ACCOUNTS} Google accounts")
        db.insight_google_accounts.insert_one({"_id": ObjectId(), **mine, **values})
    account = db.insight_google_accounts.find_one(mine)
    _forget(str(account["_id"]))
    return view(account)


def view(account: dict) -> dict:
    return {"id": str(account["_id"]), "email": account["email"], "scopes": account["scopes"]}


def accounts(db, user_id: str) -> list[dict]:
    return [view(a) for a in db.insight_google_accounts.find({"user_id": user_id})]


def find(db, user_id: str, account_id: str) -> dict:
    try:
        account = db.insight_google_accounts.find_one({"_id": ObjectId(account_id), "user_id": user_id})
    except (InvalidId, TypeError):
        account = None
    if not account:
        raise AnalyticsError("This Google account is not connected. Sign in with Google")
    return account


def access_token(db, user_id: str, account_id: str, scope: str) -> str:
    account = find(db, user_id, account_id)
    if scope not in account["scopes"]:
        raise AnalyticsError("This Google account has not given access to this product yet. Choose Sign in with Google")
    with _lock:
        until, token = _tokens.get(account_id, (0, ""))
    if until > time.time():
        return token
    if not ready():
        raise AnalyticsError("Google sign-in is turned off. Ask an administrator")
    if account.get("client_id") != settings.GOOGLE_OAUTH_CLIENT_ID:
        raise AnalyticsError(AGAIN)
    status, body = _post(TOKEN_URL, {
        **_credentials(), "grant_type": "refresh_token", "refresh_token": decrypt(account["refresh_token"])})
    if body.get("error") == "invalid_grant":
        raise AnalyticsError(AGAIN)
    if status >= 400 or not body.get("access_token"):
        raise AnalyticsError(f"Google refused: {body.get('error_description') or body.get('error') or status}"[:300])
    with _lock:
        _tokens[account_id] = (time.time() + int(body.get("expires_in") or 3600) - 120, body["access_token"])
    return body["access_token"]


def _revoke(account: dict) -> None:
    """Best effort: our copy is deleted anyway."""
    _forget(str(account["_id"]))
    try:
        _post(REVOKE_URL, {"token": decrypt(account["refresh_token"])})
    except AnalyticsError:
        pass


def disconnect(db, user_id: str, account_id: str) -> None:
    account = find(db, user_id, account_id)
    users = [s["name"] for s in db.insight_sources.find({"user_id": user_id}) if s["config"].get("account") == account_id]
    if users:
        raise AnalyticsError(f"Still used by: {', '.join(users[:5])}. Delete those data sources first")
    db.insight_google_accounts.delete_one({"_id": account["_id"]})
    _revoke(account)


def delete_everything(db, user_id: str) -> int:
    found = list(db.insight_google_accounts.find({"user_id": user_id}))
    db.insight_google_states.delete_many({"user_id": user_id})
    count = db.insight_google_accounts.delete_many({"user_id": user_id}).deleted_count
    for account in found:
        _revoke(account)
    return count
