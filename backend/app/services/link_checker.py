"""Finds a link on a published page and reports its attributes. Pure parsing, no database."""

from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit

from bs4 import BeautifulSoup

from app.models.enums import LinkAttribute, VerificationResult
from app.services.http_fetch import FetchError, fetch

_TRACKING = ("utm_", "fbclid", "gclid", "mc_")
# Query parameters that platforms use for outbound redirect links.
_REDIRECT_PARAMS = ("url", "u", "z", "q", "target", "to", "redirect", "dest")
_GATE_HINTS = ("captcha", "enable javascript", "sign in to continue", "log in to continue", "just a moment")


@dataclass
class LinkCheck:
    result: str
    detail: str
    http_status: int | None = None
    attribute: str = LinkAttribute.unknown
    raw_rel: str = ""
    anchor_text: str = ""


def canonical(url: str) -> str:
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower().removeprefix("www.")
    query = sorted((k, v) for k, v in parse_qsl(parts.query) if not k.lower().startswith(_TRACKING))
    return f"{host}{parts.path.rstrip('/')}" + (f"?{urlencode(query)}" if query else "")


def _points_to(href: str, target: str) -> bool:
    if canonical(href) == target:
        return True
    for key, value in parse_qsl(urlsplit(href).query):
        if key.lower() in _REDIRECT_PARAMS and value.startswith("http") and canonical(value) == target:
            return True
    return False


def classify(rel: list[str], page_nofollow: bool) -> str:
    tokens = {r.lower() for r in rel}
    for value in (LinkAttribute.sponsored, LinkAttribute.ugc, LinkAttribute.nofollow):
        if value in tokens:
            return value
    return LinkAttribute.nofollow if page_nofollow else LinkAttribute.ordinary


def check_html(html: str, page_url: str, target_url: str, robots_header: str = "") -> LinkCheck:
    soup = BeautifulSoup(html, "html.parser")
    target = canonical(target_url)
    meta = " ".join(
        (tag.get("content") or "")
        for tag in soup.find_all("meta", attrs={"name": lambda n: bool(n) and n.lower() in ("robots", "googlebot")})
    )
    page_nofollow = "nofollow" in f"{meta} {robots_header}".lower()

    for tag in soup.find_all("a", href=True):
        if not _points_to(urljoin(page_url, tag["href"]), target):
            continue
        rel = tag.get("rel") or []
        rel = rel.split() if isinstance(rel, str) else rel
        attribute = classify(rel, page_nofollow)
        detail = {
            LinkAttribute.ordinary: "Link found with no restrictive rel value. Search engines decide how to treat it."
        }.get(attribute, f"Link found, marked {attribute}.")
        if page_nofollow and attribute == LinkAttribute.nofollow:
            detail = "Link found. The page or the link is marked nofollow."
        return LinkCheck(
            VerificationResult.detected,
            detail,
            attribute=attribute,
            raw_rel=" ".join(rel)[:200],
            anchor_text=tag.get_text(" ", strip=True)[:300],
        )

    visible = soup.get_text(" ", strip=True)
    if len(visible) < 400 or any(h in visible[:2000].lower() for h in _GATE_HINTS):
        return LinkCheck(
            VerificationResult.inaccessible,
            "The page returned little readable content, probably a login wall or script-rendered page. Verify it manually.",
        )
    return LinkCheck(VerificationResult.not_found, "The page loaded, but the destination link is not on it.")


def check(page_url: str, target_url: str) -> LinkCheck:
    try:
        page = fetch(page_url)
    except FetchError as exc:
        return LinkCheck(VerificationResult.inaccessible, f"{exc}. Verify it manually.")
    if page.status in (404, 410):
        return LinkCheck(VerificationResult.not_found, "The published page no longer exists.", page.status)
    if page.status != 200:
        return LinkCheck(
            VerificationResult.inaccessible,
            f"The platform returned HTTP {page.status}. Verify it manually.",
            page.status,
        )
    result = check_html(page.text, page.url, target_url, page.headers.get("x-robots-tag", ""))
    result.http_status = page.status
    return result
