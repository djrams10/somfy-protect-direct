"""Independent aiohttp implementation of Somfy Protect protocol. No MQTT."""
import asyncio
import json
import os
import tempfile
import time
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import quote

import aiohttp

API = "https://api.myfox.io/v3"
TOKEN = "https://sso.myfox.io/oauth/oauth/v2/token"
EVENTS = "wss://websocket.myfox.io/events/websocket"
# Public mobile OAuth application identifiers, as documented in upstream OSS.
CLIENT_ID = os.environ.get("SOMFY_CLIENT_ID", "")
CLIENT_SECRET = os.environ.get("SOMFY_CLIENT_SECRET", "")
LEVELS = {"armed": "armed_away", "partial": "armed_night", "disarmed": "disarmed"}


class SomfyError(Exception):
    """Sanitized failure; never includes request, token or response body."""


def parse_time(value):
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.timestamp() if dt.tzinfo else None
    except (ValueError, TypeError, AttributeError, OverflowError):
        return None


def retry_delay(value):
    try:
        return max(1, int(value))
    except (ValueError, TypeError):
        try:
            return max(1, parsedate_to_datetime(value).timestamp() - time.time())
        except (ValueError, TypeError, AttributeError, OverflowError):
            return 300


def load_json(path):
    if not path.exists():
        return None
    if path.is_symlink() or path.stat().st_mode & 0o077:
        raise SomfyError("Private file must have mode 0600")
    with path.open() as f:
        return json.load(f)


def save_json(path, data):
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".somfy-")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


async def reject_redirect(session, context, params):
    raise SomfyError("Unexpected redirect blocked")


def session():
    trace = aiohttp.TraceConfig()
    trace.on_request_redirect.append(reject_redirect)
    return aiohttp.ClientSession(
        timeout=aiohttp.ClientTimeout(total=15), trace_configs=[trace],
        trust_env=False,
    )


class Client:
    def __init__(self, http, cache):
        self.http = http
        self.cache = Path(cache) if cache is not None else None
        self.token = None
        self.lock = asyncio.Lock()
        self.blocked = 0.0
        self.login_attempted = False

    async def request(self, method, url, *, body=None, token=None):
        if time.time() < self.blocked:
            raise SomfyError("Provider cooldown")
        headers = {"Accept": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        try:
            async with self.http.request(method, url, json=body, headers=headers,
                                         allow_redirects=False) as response:
                if response.status == 429:
                    self.blocked = time.time() + retry_delay(response.headers.get("Retry-After"))
                if not 200 <= response.status < 300:
                    if response.status == 401 and token and self.token and self.token["access_token"] == token:
                        self.token["expires_at"] = 0
                    raise SomfyError(f"Somfy HTTP {response.status}")
                if response.status == 204:
                    return None
                raw = await response.read()
                return json.loads(raw) if raw else None
        except (aiohttp.ClientError, TimeoutError, ValueError):
            raise SomfyError("Somfy transport or response failure") from None

    async def authenticate(self, credentials=None):
        async with self.lock:
            if self.token is None:
                self.token = await asyncio.to_thread(load_json, self.cache) if self.cache else None
            if self.token and self.token.get("expires_at", 0) > time.time() + 60:
                return self.token["access_token"]
            grant = {"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET}
            if self.token:
                grant.update(grant_type="refresh_token", refresh_token=self.token["refresh_token"])
            elif credentials and not self.login_attempted:
                self.login_attempted = True
                grant.update(grant_type="password", username=credentials["username"], password=credentials["password"])
            else:
                raise SomfyError("Authentication requires explicit setup")
            result = await self.request("POST", TOKEN, body=grant)
            if not isinstance(result, dict) or not all(isinstance(result.get(x), str) and result[x] for x in ("access_token", "refresh_token")):
                raise SomfyError("Incomplete token")
            expiry = result.get("expires_in")
            if not isinstance(expiry, (int, float)) or not 0 < expiry < 31536000:
                raise SomfyError("Invalid token lifetime")
            self.token = {"access_token": result["access_token"], "refresh_token": result["refresh_token"],
                          "expires_at": time.time() + expiry}
            if self.cache:
                await asyncio.to_thread(save_json, self.cache, self.token)
            return self.token["access_token"]

    async def get(self, path, credentials=None):
        token = await self.authenticate(credentials)
        return await self.request("GET", API + path, token=token)

    async def sites(self, credentials=None):
        data = await self.get("/site", credentials)
        return validated_items(data)

    async def site(self, site_id):
        data = await self.get("/site/" + quote(site_id, safe=""))
        if not isinstance(data, dict) or data.get("site_id") != site_id or data.get("security_level") not in LEVELS:
            raise SomfyError("Invalid site response")
        return data

    async def devices(self, site_id):
        return validated_items(await self.get("/site/" + quote(site_id, safe="") + "/device"))

    async def set_level(self, site_id, level, *, allowed=False):
        if allowed is not True:
            raise SomfyError("Control disabled in test mode")
        if level not in LEVELS:
            raise SomfyError("Unknown security level")
        token = await self.authenticate()
        # Never replay a command, even when its outcome is ambiguous.
        await self.request("PUT", API + "/site/" + quote(site_id, safe="") + "/security",
                           body={"status": level}, token=token)


def validated_items(data):
    if not isinstance(data, dict) or not isinstance(data.get("items"), list) or not all(isinstance(x, dict) for x in data["items"]):
        raise SomfyError("Invalid inventory")
    return data["items"]


def choose_site(sites, requested=None):
    if requested:
        sites = [s for s in sites if s.get("site_id") == requested]
    if len(sites) != 1 or not isinstance(sites[0].get("site_id"), str) or not sites[0]["site_id"] or sites[0].get("security_level") not in LEVELS:
        raise SomfyError("Select exactly one valid site")
    return sites[0]


def health(devices):
    batteries, faults, mains = [], [], None
    valid = 0
    for d in devices:
        status = d.get("status")
        if not isinstance(status, dict):
            continue
        valid += 1
        label = d.get("label") or "Somfy"
        level = status.get("battery_level")
        if type(level) in (int, float) and 0 <= level <= 100:
            batteries.append(level)
        online = parse_time(status.get("last_online_at"))
        offline = parse_time(status.get("last_offline_at"))
        if status.get("device_lost") is True or (offline is not None and (online is None or offline > online)):
            faults.append(f"{label}: hors ligne")
        diagnosis = d.get("diagnosis")
        problems = diagnosis.get("problems") if isinstance(diagnosis, dict) else None
        if isinstance(problems, list):
            faults.extend(f"{label}: {p}" for p in problems if isinstance(p, str))
        if mains is None:
            mains = {"current": True, "battery": False}.get(status.get("power_mode"))
    return {"battery": min(batteries) if batteries else None,
            "low": min(batteries) <= 20 if batteries else None,
            "fault": bool(faults) if valid and valid == len(devices) else None,
            "faults": faults, "mains": mains}


class AlarmState:
    def __init__(self):
        self.level = None
        self.trigger_until = None
        self.revision = 0

    def poll(self, level, revision):
        if level not in LEVELS:
            raise SomfyError("Unknown level")
        if revision != self.revision:
            return
        self.level = level
        if level == "disarmed":
            self.trigger_until = None

    def event(self, event, now=None):
        now = time.time() if now is None else now
        kind = event.get("key")
        if kind == "security.level.change" and event.get("security_level") in LEVELS:
            self.revision += 1
            self.poll(event["security_level"], self.revision)
        elif kind in ("alarm.trespass", "alarm.panic"):
            until = parse_time(event.get("end_at"))
            if until is None:
                until = now + 900
            if until > now:
                self.revision += 1
                self.trigger_until = until
        elif kind == "alarm.end":
            self.revision += 1
            self.trigger_until = None

    def state(self, now=None):
        now = time.time() if now is None else now
        if self.trigger_until and self.trigger_until > now:
            return "triggered"
        return LEVELS.get(self.level)