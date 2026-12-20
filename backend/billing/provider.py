"""Asaas transport. Never log request payloads, credentials or provider responses."""
import json
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from django.conf import settings


class ProviderError(Exception):
    def __init__(self, status=None):
        self.status = status
        super().__init__("Não foi possível concluir a operação no Asaas.")


def ready():
    return bool(settings.ASAAS_API_KEY and len(settings.ASAAS_WEBHOOK_TOKEN) >= 32)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def call(method, path, payload=None, **query):
    if not ready():
        raise ProviderError()
    url = settings.ASAAS_BASE_URL + path
    if query:
        url += "?" + urlencode(query)
    req = Request(url, method=method, data=json.dumps(payload).encode() if payload is not None else None,
                  headers={"access_token": settings.ASAAS_API_KEY, "Content-Type": "application/json", "User-Agent": "AsterCoach/1.0"})
    try:
        with build_opener(NoRedirect()).open(req, timeout=15) as response:
            return json.loads(response.read(2_000_000))
    except HTTPError as exc:
        raise ProviderError(exc.code) from None
    except (OSError, URLError, ValueError):
        raise ProviderError() from None


def invoice_link(value):
    if not isinstance(value, str):
        return ""
    parsed = urlsplit(value)
    host = parsed.hostname or ""
    return value if parsed.scheme == "https" and (host == "asaas.com" or host.endswith(".asaas.com")) and not parsed.username and not parsed.password else ""
