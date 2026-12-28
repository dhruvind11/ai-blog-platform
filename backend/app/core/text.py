"""Deterministic text helpers. Everything done here costs zero LLM tokens."""

import hashlib
import re
import unicodedata
from dataclasses import dataclass

import markdown as md
import nh3

ARTICLE_URL = "{{ARTICLE_URL}}"

_LINK = re.compile(r"(?<!!)\[([^\]\n]+)\]\(([^)\s]+)\)")
_WORD = re.compile(r"\w+(?:['’-]\w+)*")
_FENCE = re.compile(r"^\s*(```|~~~)")


def content_hash(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()[:32]


def plain_text(markdown_text: str) -> str:
    text = re.sub(r"```.*?```", " ", markdown_text, flags=re.S)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    return re.sub(r"[#*_`>|]", "", text)


def words(text: str) -> list[str]:
    return _WORD.findall(text.lower())


def word_count(markdown_text: str) -> int:
    return len(_WORD.findall(plain_text(markdown_text)))


def slugify(value: str, limit: int = 80) -> str:
    ascii_value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_value).strip("-")
    if len(slug) > limit:
        slug = slug[:limit].rsplit("-", 1)[0]
    return slug or "article"


def normalise(value: str) -> str:
    value = value.replace("’", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", value).strip().lower()


def clip(value: str, limit: int) -> str:
    """Trim to a limit on a word boundary."""
    value = value.strip()
    return value if len(value) <= limit else value[:limit].rsplit(" ", 1)[0].rstrip(" ,.;:-")


@dataclass
class Section:
    key: str
    heading: str
    body: str


def split_sections(content: str) -> list[Section]:
    """Split on H2 headings, ignoring fenced code. Text before the first H2 is
    the introduction."""
    sections = [Section("introduction", "", "")]
    buffer: list[str] = []
    in_fence = False

    def flush():
        sections[-1].body = "\n".join(buffer).strip()
        buffer.clear()

    for line in content.splitlines():
        if _FENCE.match(line):
            in_fence = not in_fence
        if not in_fence and line.startswith("## "):
            flush()
            sections.append(Section(f"section-{len(sections)}", line[3:].strip(), ""))
        else:
            buffer.append(line)
    flush()
    return sections


def join_sections(sections: list[Section]) -> str:
    parts = [f"## {s.heading}\n\n{s.body}" if s.heading else s.body for s in sections]
    return "\n\n".join(p.strip() for p in parts if p.strip()) + "\n"


def replace_section(content: str, key: str, body: str) -> str:
    sections = split_sections(content)
    for section in sections:
        if section.key == key:
            section.body = body.strip()
            return join_sections(sections)
    raise KeyError(key)


def headings(content: str) -> list[tuple[int, str]]:
    found, in_fence = [], False
    for line in content.splitlines():
        if _FENCE.match(line):
            in_fence = not in_fence
        elif not in_fence and (match := re.match(r"^(#{1,6})\s+(.+)", line)):
            found.append((len(match[1]), match[2].strip()))
    return found


def links(content: str) -> list[tuple[str, str]]:
    return _LINK.findall(content)


def resolve_links(content: str, references: dict[str, str]) -> str:
    """Map reference ids such as S1 to real URLs and unlink anything unknown.

    Models cite by id, so an invented URL can never reach an article.
    """
    allowed = set(references.values())

    def swap(match: re.Match) -> str:
        label, target = match[1], match[2]
        if target in references:
            return f"[{label}]({references[target]})"
        return match[0] if target in allowed else label

    return _LINK.sub(swap, content)


@dataclass(frozen=True)
class Sentence:
    text: str
    line: int | None  # sentences of one paragraph share a line
    quoted: bool = False
    field: str = ""  # set for text outside the body, such as the title


def sentences(content: str) -> list[Sentence]:
    """Every sentence, heading and table row, as exact substrings of `content`. Skips code."""
    found: list[Sentence] = []
    in_fence = False
    for number, line in enumerate(content.splitlines()):
        if _FENCE.match(line):
            in_fence = not in_fence
            continue
        if in_fence or not line.strip():
            continue
        if line.startswith(("#", "|")):
            found.append(Sentence(line.strip(), number))
            continue
        text = re.sub(r"^\s*(?:[-*+]|\d+\.|>)\s+", "", line).strip()
        quoted = line.lstrip().startswith(">")
        for sentence in re.split(r"(?<=[.!?])\s+(?=[\"'“(\[*]?[A-Z0-9])", text):
            found.append(Sentence(sentence, number, quoted))
    return found


_CLAIM_HINT = re.compile(
    r"\d|%|\b(according to|study|studies|survey|report(?:s|ed)?|research(?:ers)?|percent|million|billion|"
    r"largest|fastest|first|founded|launched|released|acquired|announced|law|regulation)\b",
    re.I,
)
_PROPER_NOUN = re.compile(r"(?<=[a-z,] )[A-Z][a-zA-Z]{2,}")


def claim_sentences(content: str, limit: int = 60, everything: bool = False) -> list[str]:
    """Sentences that look like checkable claims, as exact substrings of `content`."""
    found: list[str] = []
    for sentence in (s.text for s in sentences(content)):
        if sentence.startswith("#") or len(sentence) < 20 or sentence in found:
            continue
        if everything or _CLAIM_HINT.search(sentence) or _PROPER_NOUN.search(sentence):
            found.append(sentence)
    return found[:limit]


def similarity(a: str, b: str, size: int = 5) -> float:
    """Share of `a`'s word shingles that also occur in `b` (0 to 1)."""

    def shingles(text: str) -> set[tuple[str, ...]]:
        words = _WORD.findall(plain_text(text).lower())
        return {tuple(words[i : i + size]) for i in range(len(words) - size + 1)}

    left, right = shingles(a), shingles(b)
    return len(left & right) / len(left) if left else 0.0


def to_html(content: str) -> str:
    """Render Markdown to sanitised HTML."""
    raw = md.markdown(content, extensions=["extra", "sane_lists"])
    return nh3.clean(raw, link_rel=None)


def relevant_passages(text: str, query: str, limit: int) -> str:
    """Pick the paragraphs that best match the query, in original order."""
    terms = query_terms(query)
    paragraphs = [p.strip() for p in text.split("\n") if len(p.strip()) > 60]
    scored = []
    for index, paragraph in enumerate(paragraphs):
        lowered = paragraph.lower()
        score = sum(2 for t in terms if t in lowered) + (1 if re.search(r"\d", paragraph) else 0)
        score += 1 if index < 3 else 0
        scored.append((score, index, paragraph[:900]))
    picked, used = [], 0
    for score, index, paragraph in sorted(scored, key=lambda s: (-s[0], s[1])):
        if score <= 0 or used + len(paragraph) > limit:
            continue
        picked.append((index, paragraph))
        used += len(paragraph)
    return "\n".join(p for _, p in sorted(picked))


_STOPWORDS = set(
    "a an and are as at be best by can do for from guide how in into is it of on or than that the "
    "their this to top vs what when which who why will with your you".split()
)


def query_terms(query: str) -> list[str]:
    words = [w.lower() for w in _WORD.findall(query)]
    return list(dict.fromkeys(w for w in words if len(w) > 1 and w not in _STOPWORDS))
