"""Fetching untrusted URLs.

Guards against SSRF by resolving each host once, rejecting any non-public
address, then connecting to that exact address, so DNS cannot change between
the check and the request. Redirects are followed manually and re-checked.
"""

import ipaddress
import socket
import time
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from app.core.config import get_settings
from app.services import cache_service

MAX_REDIRECTS = 5


class FetchError(Exception):
    pass


class BlockedUrl(FetchError):
    pass


@dataclass
class FetchedPage:
    url: str
    status: int
    text: str
    content_type: str = ""
    headers: dict[str, str] = field(default_factory=dict)


def _public_address(host: str, port: int) -> str:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as exc:
        raise FetchError(f"Could not resolve {host}") from exc
    addresses = [info[4][0] for info in infos]
    for address in addresses:
        ip = ipaddress.ip_address(address.split("%")[0])
        mapped = getattr(ip, "ipv4_mapped", None)
        if not (mapped or ip).is_global or ip.is_multicast:
            raise BlockedUrl(f"{host} resolves to a non-public address")
    # Prefer IPv4: container networks often have no IPv6 route.
    return next((a for a in addresses if ":" not in a), addresses[0])


def _get_once(client: httpx.Client, url: str, accept: str) -> tuple[httpx.Response, str]:
    cfg = get_settings()
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise BlockedUrl("Only http and https URLs are allowed")
    if parts.username or parts.password:
        raise BlockedUrl("URLs with credentials are not allowed")
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError as exc:
        raise BlockedUrl("Invalid port") from exc
    if port not in (80, 443):
        raise BlockedUrl("Only ports 80 and 443 are allowed")

    host = parts.hostname
    target = httpx.URL(url).copy_with(host=_public_address(host, port))
    request = client.build_request(
        "GET",
        target,
        headers={
            "Host": host.encode("idna").decode() if not host.isascii() else host,
            "User-Agent": cfg.http_user_agent,
            "Accept": accept,
        },
        extensions={"sni_hostname": host},
    )
    deadline = time.monotonic() + cfg.fetch_timeout_seconds * 2
    response = client.send(request, stream=True)
    try:
        body = bytearray()
        if not response.is_redirect:
            for chunk in response.iter_bytes():
                body += chunk
                if len(body) > cfg.fetch_max_bytes:
                    raise FetchError("Page is too large")
                if time.monotonic() > deadline:
                    raise FetchError("Page took too long to download")
    finally:
        response.close()
    encoding = response.charset_encoding or "utf-8"
    try:
        return response, bytes(body).decode(encoding, errors="replace")
    except LookupError:
        return response, bytes(body).decode("utf-8", errors="replace")


def fetch(url: str, accept: str = "text/html,application/xhtml+xml,*/*;q=0.5") -> FetchedPage:
    """Raises FetchError when the page cannot be reached. HTTP error codes are returned."""
    timeout = get_settings().fetch_timeout_seconds
    try:
        with httpx.Client(timeout=timeout, follow_redirects=False, trust_env=False) as client:
            for _ in range(MAX_REDIRECTS + 1):
                response, text = _get_once(client, url, accept)
                if response.is_redirect:
                    url = urljoin(url, response.headers.get("location", ""))
                    continue
                return FetchedPage(
                    url=url,
                    status=response.status_code,
                    text=text,
                    content_type=response.headers.get("content-type", ""),
                    headers={k.lower(): v for k, v in response.headers.items()},
                )
    except (httpx.HTTPError, httpx.InvalidURL, UnicodeError) as exc:
        raise FetchError(f"Request failed: {type(exc).__name__}") from exc
    raise FetchError("Too many redirects")


def robots_allows(url: str) -> bool:
    """Honour robots.txt for research crawling. A missing file means allowed."""
    parts = urlsplit(url)
    origin = f"{parts.scheme}://{parts.netloc}"
    key = f"robots:{origin}"
    rules = cache_service.get(key)
    if rules is None:
        try:
            page = fetch(f"{origin}/robots.txt", accept="text/plain")
            rules = page.text[:100_000] if page.status == 200 else ""
        except FetchError:
            rules = ""
        cache_service.put(key, rules, 86400)
    parser = RobotFileParser()
    parser.parse(rules.splitlines())
    return parser.can_fetch(get_settings().http_user_agent, url)
