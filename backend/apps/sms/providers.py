"""SMS providers.

mock  - records the message and pretends delivery (default; used for demos and tests).
http  - a generic HTTP gateway adapter driven ENTIRELY by environment variables, so a real provider (Ethio telecom, an
        aggregator, or any gateway that accepts an HTTP request) can be connected without code changes once you have its
        documentation and credentials. It has NOT been tested against any real gateway: test with SMS -> "Send test SMS".

Environment variables for SMS_PROVIDER=http (set them in backend/.env, see backend/.env.example):
  SMS_GATEWAY_URL      endpoint that sends one message (required)
  SMS_GATEWAY_METHOD   POST (default) or GET
  SMS_GATEWAY_FORMAT   json (default), form (application/x-www-form-urlencoded) or query (values sent in the URL; for GET gateways)
  SMS_GATEWAY_BODY     JSON template of the fields to send. Default {"to":"{to}","message":"{message}","from":"{sender}"}
  SMS_GATEWAY_HEADERS  JSON object of HTTP headers. Default {"Authorization":"Bearer {token}"}
  SMS_GATEWAY_TOKEN    API key / token (placeholder {token}); SMS_GATEWAY_USERNAME / SMS_GATEWAY_PASSWORD (placeholders {username}, {password})
  SMS_GATEWAY_SENDER   sender id / short code (placeholder {sender})
  SMS_GATEWAY_SUCCESS_MATCH  optional text that must appear in the response body for the send to count as successful
  SMS_GATEWAY_TIMEOUT  seconds (default 15)
Placeholders available in the body, headers and URL: {to} {message} {sender} {token} {username} {password}.
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from itertools import count

from django.conf import settings

from apps.core.exceptions import DomainError

_counter = count(1)


class MockProvider:
    name = "mock"

    def send(self, to: str, body: str) -> str:
        return f"mock-{next(_counter)}"


def _env(name, default=""):
    return os.environ.get(name, default)


def _fill(value, ctx):
    if isinstance(value, str):
        for k, v in ctx.items():
            value = value.replace("{" + k + "}", v)
        return value
    if isinstance(value, dict):
        return {k: _fill(v, ctx) for k, v in value.items()}
    if isinstance(value, list):
        return [_fill(v, ctx) for v in value]
    return value


class HttpGatewayProvider:
    name = "http"
    DEFAULT_BODY = {"to": "{to}", "message": "{message}", "from": "{sender}"}
    DEFAULT_HEADERS = {"Authorization": "Bearer {token}"}

    def __init__(self):
        problems = self.problems()
        if problems:
            raise DomainError("SMS gateway is not configured: " + "; ".join(problems))
        self.url = _env("SMS_GATEWAY_URL").strip()
        self.method = (_env("SMS_GATEWAY_METHOD") or "POST").upper()
        self.format = (_env("SMS_GATEWAY_FORMAT") or "json").lower()
        body, headers = json.loads(_env("SMS_GATEWAY_BODY") or "null"), json.loads(_env("SMS_GATEWAY_HEADERS") or "null")
        self.body = self.DEFAULT_BODY if body is None else body
        self.headers = self.DEFAULT_HEADERS if headers is None else headers
        self.success_match = _env("SMS_GATEWAY_SUCCESS_MATCH")
        self.timeout = float(_env("SMS_GATEWAY_TIMEOUT") or 15)
        self.static = {"sender": _env("SMS_GATEWAY_SENDER"), "token": _env("SMS_GATEWAY_TOKEN"),
                       "username": _env("SMS_GATEWAY_USERNAME"), "password": _env("SMS_GATEWAY_PASSWORD")}

    @staticmethod
    def problems():
        out = []
        url = _env("SMS_GATEWAY_URL").strip()
        if not url:
            out.append("SMS_GATEWAY_URL is not set")
        else:
            u = urllib.parse.urlparse(url)
            if u.scheme not in ("http", "https") or not u.netloc:
                out.append("SMS_GATEWAY_URL must start with https://")
            elif u.scheme == "http" and u.hostname not in ("localhost", "127.0.0.1") and not settings.DEBUG:
                out.append("SMS_GATEWAY_URL must use https:// in production")
        if (_env("SMS_GATEWAY_METHOD") or "POST").upper() not in ("POST", "GET"):
            out.append("SMS_GATEWAY_METHOD must be POST or GET")
        if (_env("SMS_GATEWAY_FORMAT") or "json").lower() not in ("json", "form", "query"):
            out.append("SMS_GATEWAY_FORMAT must be json, form or query")
        for name in ("SMS_GATEWAY_BODY", "SMS_GATEWAY_HEADERS"):
            raw = _env(name)
            if raw:
                try:
                    if not isinstance(json.loads(raw), dict):
                        out.append(f"{name} must be a JSON object")
                except ValueError:
                    out.append(f"{name} is not valid JSON")
        return out

    def send(self, to: str, body: str) -> str:
        ctx = {**self.static, "to": to, "message": body}
        fields = _fill(self.body, ctx)
        headers = {k: str(v) for k, v in _fill(self.headers, ctx).items()}
        url, data = _fill(self.url, ctx), None
        if self.format == "query" or self.method == "GET":
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(fields)
        elif self.format == "form":
            data = urllib.parse.urlencode(fields).encode()
            headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
        else:
            data = json.dumps(fields).encode()
            headers.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(url, data=data, headers=headers, method=self.method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                status, text = r.status, r.read(4000).decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"Gateway returned HTTP {e.code}: {e.read(200).decode('utf-8', 'replace')}")
        except Exception as e:
            raise RuntimeError(f"Gateway unreachable: {e}")
        if not 200 <= status < 300:
            raise RuntimeError(f"Gateway returned HTTP {status}: {text[:200]}")
        if self.success_match and self.success_match not in text:
            raise RuntimeError(f"Gateway reply did not contain the expected text: {text[:200]}")
        try:
            j = json.loads(text)
            if isinstance(j, dict):
                for k in ("message_id", "messageId", "id", "reference", "ref", "sid"):
                    if j.get(k):
                        return str(j[k])[:100]
        except ValueError:
            pass
        return text.strip()[:100] or f"http-{status}"


PROVIDERS = {"mock": MockProvider, "http": HttpGatewayProvider}


def get_provider():
    name = getattr(settings, "SMS_PROVIDER", "mock")
    cls = PROVIDERS.get(name)
    if cls is None:
        raise DomainError(f"SMS provider '{name}' is not implemented. Available: {', '.join(PROVIDERS)}.")
    return cls()


def provider_status():
    """Safe-to-display summary (never includes secrets)."""
    name = getattr(settings, "SMS_PROVIDER", "mock")
    if name == "mock":
        return {"provider": "mock", "ready": True, "live": False, "problems": [], "note": "Test mode: messages are recorded but NOT delivered."}
    if name == "http":
        problems = HttpGatewayProvider.problems()
        host = urllib.parse.urlparse(_env("SMS_GATEWAY_URL")).netloc
        return {"provider": "http", "ready": not problems, "live": not problems, "problems": problems, "gateway_host": host,
                "sender": _env("SMS_GATEWAY_SENDER"), "note": "Live gateway. Use 'Send test SMS' to verify before relying on it."}
    return {"provider": name, "ready": False, "live": False, "problems": [f"Unknown provider '{name}'"], "note": ""}
