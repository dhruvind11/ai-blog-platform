"""Rule-based quality checks: figures against the sources, and copied wording.

Costs no tokens, so it runs again after every edit. Both checks only see the passages
saved with the research, not the whole page, so a flag means "confirm this", not "wrong".
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.text import Sentence, plain_text, sentences, words
from app.models import BlogArticle, BlogTopic
from app.models.enums import ArticleStatus

COPY_WORDS = 10
OWN_ARTICLES = 200
META_FIELDS = {"title": "title", "seo_title": "SEO title", "meta_description": "meta description"}

# ── figures ──────────────────────────────────────────────────────────────────

_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MONTH = (
    r"(?P<month>Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|"
    r"Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?|"
    r"JAN(?:UARY)?|FEB(?:RUARY)?|MAR(?:CH)?|APR(?:IL)?|MAY|JUNE?|JULY?|AUG(?:UST)?|"
    r"SEPT?(?:EMBER)?|OCT(?:OBER)?|NOV(?:EMBER)?|DEC(?:EMBER)?)\b"
)
_RANGE = r"\s?(?:-|–|—|to|and)\s?"
_DAY = r"(?P<{}>\d{{1,2}})(?!\d)(?:st|nd|rd|th)?"
_DAYS = _DAY.format("first") + f"(?:{_RANGE}{_DAY.format('last')})?"
_DATES = (
    re.compile(rf"(?<![\d.,])(?:{_DAYS})\s+(?:of\s+)?{_MONTH}"),
    re.compile(rf"\b{_MONTH}\.?\s+(?:{_DAYS})(?![%.]\d|\s?%)"),
)
_ISO_DATE = re.compile(r"(?<!\d)(?P<year>\d{4})-(?P<a>\d{2})-(?P<b>\d{2})(?!\d)")
_NUMERIC_DATE = re.compile(r"(?<!\d)(?P<a>\d{1,2})[/.-](?P<b>\d{1,2})[/.-](?P<year>\d{4})(?!\d)")

_FIGURE = re.compile(
    r"(?<![A-Za-z_\d.,])(?<![A-Za-z]-)"
    r"(?P<currency>(?:US\$|[₹$€£]|Rs\.?|INR|USD|EUR|GBP)\s?)?"
    r"(?P<number>\d+(?:,\d+)*(?:\.\d+)?)"
    r"(?P<unit>\s?%|[\s-]?(?:percent|per\s?cent|crores?|cr|lakhs?|lacs?|thousand|million|mn|billion|bn|trillion|tn)\b"
    r"|[kKmMbB]\b)?"
    r"(?!\w|[.,]\d)"
)
_MULTIPLIER = {
    "thousand": 10**3, "k": 10**3, "lakh": 10**5, "lac": 10**5, "million": 10**6, "mn": 10**6, "m": 10**6,
    "crore": 10**7, "cr": 10**7, "billion": 10**9, "bn": 10**9, "b": 10**9, "trillion": 10**12, "tn": 10**12,
}  # fmt: skip
_NUMBER_WORDS = {
    w: str(n)
    for n, w in enumerate(
        "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
        "seventeen eighteen nineteen twenty".split(),
        1,
    )
} | {"thirty": "30", "forty": "40", "fifty": "50", "sixty": "60", "seventy": "70", "eighty": "80", "ninety": "90"}
_NUMBER_WORD = re.compile(rf"\b({'|'.join(_NUMBER_WORDS)})\b", re.I)
_URL = re.compile(r"https?://\S+")
# The writer may invent numbers for an example, as long as it says so.
_EXAMPLE = re.compile(
    r"\b(suppose|imagine|hypothetical(?:ly)?|let['’]?s (?:say|assume)|say you|assum(?:e you|e that|ing)|illustrative)\b",
    re.I,
)


@dataclass(frozen=True)
class Figure:
    text: str
    keys: frozenset  # any one of these in a source is a match
    notable: bool  # small bare numbers such as "3 steps" are not worth checking


def figures(text: str) -> list[Figure]:
    """Amounts, percentages, dates and larger numbers, in comparable form."""
    text = _URL.sub(" ", text).replace("24/7", " ")
    found: list[Figure] = []

    def numeric_date(match: re.Match) -> str:
        a, b = int(match["a"]), int(match["b"])
        # 03/04/2026 can be either order, so both count.
        found.append(Figure(match[0], frozenset({("date", a, b), ("date", b, a)}), True))
        return match["year"].ljust(len(match[0]))

    def named_date(match: re.Match) -> str:
        month = _MONTHS.index(match["month"][:3].lower()) + 1
        for day in filter(None, (match["first"], match["last"])):
            found.append(Figure(" ".join(match[0].split()), frozenset({("date", month, int(day))}), True))
        return " " * len(match[0])

    text = _ISO_DATE.sub(numeric_date, text)
    text = _NUMERIC_DATE.sub(numeric_date, text)
    for pattern in _DATES:
        text = pattern.sub(named_date, text)

    matches = list(_FIGURE.finditer(text))
    for index, match in enumerate(matches):
        unit = _unit(match)
        number = Decimal(match["number"].replace(",", ""))
        keys = {_key(number, unit)}
        if not unit and index + 1 < len(matches):
            # In "10 to 15%" the unit belongs to both numbers.
            following = matches[index + 1]
            if re.fullmatch(_RANGE, text[match.end() : following.start()]) and (shared := _unit(following)):
                keys.add(_key(number, shared))
        notable = bool(match["currency"] or unit) or number >= 10 or "." in match["number"]
        found.append(Figure(match[0].strip(), frozenset(keys), notable))
    return found


def _unit(match: re.Match) -> str:
    unit = re.sub(r"[\s-]", "", (match["unit"] or "").lower())
    if unit in ("%", "percent"):
        return "%"
    if len(unit) == 1 and not match["currency"]:
        return ""  # "5m" is metres unless it is money
    return unit if unit in _MULTIPLIER else unit.removesuffix("s")


def _key(number: Decimal, unit: str) -> tuple:
    if unit == "%":
        return ("percent", number.normalize())
    return ("number", (number * _MULTIPLIER.get(unit, 1)).normalize())


def _known_figures(texts: Iterable[str]) -> set:
    known = set()
    for text in texts:
        digits = _NUMBER_WORD.sub(lambda m: _NUMBER_WORDS[m[1].lower()], text)
        for version in {text, digits}:
            for figure in figures(version):
                known |= figure.keys
    return known


def check_figures(article: BlogArticle, topic_title: str = "") -> dict:
    label = "Figures match the sources"
    sources = article.research.sources if article.research else []
    if not sources:
        return _result("figures", label, "not_checked", "This article has no saved sources to compare with.")
    known = _known_figures(
        [
            topic_title,
            *(f"{s.title}\n{s.extract}\n{s.published_on or ''}" for s in sources),
            *(f["quote"] for f in article.research.facts),
        ]
    )
    known.add(("number", Decimal(datetime.now(UTC).year).normalize()))

    checked = examples = 0
    issues = []
    example_line = None
    for sentence in [*_meta(article), *sentences(article.content_markdown)]:
        if _EXAMPLE.search(sentence.text):
            example_line = sentence.line
        found = [f for f in figures(plain_text(sentence.text)) if f.notable]
        # An example runs to the end of its paragraph.
        if found and sentence.line is not None and sentence.line == example_line:
            examples += len(found)
            continue
        checked += len(found)
        missing = list(dict.fromkeys(f.text for f in found if not f.keys & known))
        if missing:
            issues.append(
                {
                    "field": sentence.field,
                    "text": sentence.text,
                    "note": f"Not in the saved sources: {', '.join(missing)}",
                    "source_title": "",
                    "source_url": "",
                }
            )
    detail = f"{checked} figures compared with {len(sources)} sources."
    if examples:
        detail += f" {examples} in examples marked as hypothetical were not checked."
    return _result("figures", label, "needs_review" if issues else "passed", detail, issues)


def _meta(article: BlogArticle) -> list[Sentence]:
    return [Sentence(value, None, False, field) for field in META_FIELDS if (value := getattr(article, field))]


# ── copied wording ───────────────────────────────────────────────────────────


def check_copying(article: BlogArticle, own: Iterable[BlogArticle] = ()) -> dict:
    """Finds runs of COPY_WORDS or more words shared with a source or an approved article."""
    label = "Original wording"
    sources = article.research.sources if article.research else []
    others = [(s.title or s.url, s.url, s.extract) for s in sources]
    others += [(f"Your article: {a.title}", "", plain_text(a.content_markdown)) for a in own]
    if not others:
        return _result("copying", label, "not_checked", "There are no saved sources or approved articles to compare with.")

    body = [s for s in sentences(article.content_markdown) if not s.text.lstrip().startswith("#") and not s.quoted]
    tokens: list[str] = []
    owner: list[int] = []
    for index, sentence in enumerate(body):
        # Text in quotation marks is a quotation, not copying.
        found = words(re.sub(r"“[^”]*”|\"[^\"]*\"", " ___ ", plain_text(sentence.text)))
        tokens += found
        owner += [index] * len(found)

    issues = []
    for title, url, text in others:
        for start, end in _shared_runs(tokens, words(text)):
            for index in sorted(set(owner[start:end])):
                part = [t for t, o in zip(tokens[start:end], owner[start:end], strict=True) if o == index]
                # Skips a word or two that spill into the next sentence.
                if len(part) >= COPY_WORDS // 2:
                    issues.append(
                        {
                            "field": "",
                            "text": body[index].text,
                            "note": f"{end - start} words in a row match: “{' '.join(part)}”",
                            "source_title": title,
                            "source_url": url,
                        }
                    )
    unique = list({(i["text"], i["source_title"]): i for i in issues}.values())
    detail = f"Compared with {len(others)} sources and approved articles. {COPY_WORDS} matching words in a row are flagged."
    return _result("copying", label, "needs_review" if unique else "passed", detail, unique)


def _shared_runs(tokens: list[str], source: list[str], size: int = COPY_WORDS) -> list[tuple[int, int]]:
    known = {tuple(source[i : i + size]) for i in range(len(source) - size + 1)}
    runs: list[tuple[int, int]] = []
    for i in range(len(tokens) - size + 1):
        if tuple(tokens[i : i + size]) in known:
            if runs and i <= runs[-1][1]:
                runs[-1] = (runs[-1][0], i + size)
            else:
                runs.append((i, i + size))
    return runs


# ── report ───────────────────────────────────────────────────────────────────


def _result(id_: str, label: str, status: str, detail: str, issues: list[dict] | None = None) -> dict:
    return {"id": id_, "label": label, "status": status, "detail": detail, "issues": issues or []}


def review(db: Session, article: BlogArticle) -> dict:
    topic = db.get(BlogTopic, article.topic_id) if article.topic_id else None
    own = db.scalars(
        select(BlogArticle)
        .where(BlogArticle.status == ArticleStatus.approved, BlogArticle.id != article.id)
        .order_by(BlogArticle.created_at.desc())
        .limit(OWN_ARTICLES)
    )
    checks = [check_figures(article, topic.title if topic else ""), check_copying(article, own)]
    statuses = {c["status"] for c in checks}
    status = next((s for s in ("needs_review", "not_checked") if s in statuses), "passed")
    return {"status": status, "problems": sum(len(c["issues"]) for c in checks), "checks": checks}
