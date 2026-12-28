from pydantic import BaseModel

from app import prompts
from app.core.text import normalise
from app.services.llm.provider_manager import get_llm


class ExtractedFact(BaseModel):
    claim: str
    source: int
    quote: str
    time_sensitive: bool


class ValidatedResearch(BaseModel):
    summary: str
    facts: list[ExtractedFact]
    assumptions: list[str]
    conflicts: list[str]
    outdated: list[str]


def run(*, query: str, sources: list[dict], today: str, use_cache: bool = True) -> ValidatedResearch:
    """`sources` items need title, publisher, published_on and extract."""
    blocks = "\n".join(
        f'<source n="{i}" title="{_attr(s["title"])}" publisher="{_attr(s["publisher"])}" '
        f'date="{s["published_on"] or "unknown"}">\n{_strip_tags(s["extract"])}\n</source>'
        for i, s in enumerate(sources, 1)
    )
    result = get_llm().generate(
        agent="research_validation",
        system=prompts.RESEARCH_VALIDATION,
        prompt=(
            f"Topic: {query}\nToday: {today}\nExtract up to 20 useful facts. "
            f"Take facts from every source that has relevant ones, not only the best one.\n{blocks}"
        ),
        schema=ValidatedResearch,
        use_cache=use_cache,
    )
    return _demote_unquoted(result, sources)


def _demote_unquoted(result: ValidatedResearch, sources: list[dict]) -> ValidatedResearch:
    """A fact only counts as verified if its quote really appears in the source."""
    verified = []
    for fact in result.facts:
        in_range = 1 <= fact.source <= len(sources)
        quote = normalise(fact.quote).strip(" .\"'…")
        if in_range and len(quote) >= 12 and quote in normalise(sources[fact.source - 1]["extract"]):
            verified.append(fact)
        else:
            result.assumptions.append(fact.claim)
    result.facts = verified
    return result


def _attr(value: str) -> str:
    return value.replace('"', "'").replace("<", "").replace(">", "")[:150]


def _strip_tags(value: str) -> str:
    """Stop page text from closing the <source> wrapper early."""
    return value.replace("<source", "(source").replace("</source", "(/source")
