from dataclasses import dataclass

from pydantic import BaseModel

from app import prompts
from app.core.text import Section, join_sections, resolve_links
from app.services.llm.provider_manager import get_llm


@dataclass(frozen=True)
class Brief:
    topic: str
    audience: str
    tone: str
    language: str
    category: str
    primary_keyword: str
    secondary_keywords: list[str]
    target_words: int
    questions: list[str]


@dataclass(frozen=True)
class ResearchContext:
    """Facts as compact lines, plus the S-ids the model may cite."""

    facts: list[str]
    references: dict[str, str]

    @property
    def block(self) -> str:
        return "\n".join(self.facts) or "(no verified facts; write only general guidance)"


class DraftSection(BaseModel):
    heading: str
    body_markdown: str


class Faq(BaseModel):
    question: str
    answer: str


class ArticleDraft(BaseModel):
    title: str
    introduction: str
    sections: list[DraftSection]
    conclusion_heading: str
    conclusion: str
    faq_heading: str
    faqs: list[Faq]


class Rewrite(BaseModel):
    text: str


def research_context(facts: list[dict], sources: list) -> ResearchContext:
    references = {f"S{i}": source.url for i, source in enumerate(sources, 1)}
    by_url = {url: ref for ref, url in references.items()}
    lines = []
    for number, fact in enumerate(facts, 1):
        flag = "; time-sensitive" if fact.get("time_sensitive") else ""
        lines.append(f"F{number} [{by_url.get(fact['source_url'], '?')}{flag}]: {fact['claim']}")
    return ResearchContext(lines, references)


def write(brief: Brief, research: ResearchContext) -> tuple[str, str]:
    """Returns (title, content_markdown)."""
    prompt = (
        f"Topic: {brief.topic}\nAudience: {brief.audience or 'general readers'}\nTone: {brief.tone}\n"
        f"Language: {brief.language}\nCategory: {brief.category}\nPrimary keyword: {brief.primary_keyword}\n"
        f"Secondary keywords: {', '.join(brief.secondary_keywords)}\n"
        f"Length: about {brief.target_words} words in total\n"
        f"Reader questions: {' | '.join(brief.questions[:6])}\n"
        "Include 2 to 5 FAQs only if they add something new, otherwise return none.\n"
        f"Facts:\n{research.block}"
    )
    draft = get_llm().generate(
        agent="blog_writer",
        system=prompts.BLOG_WRITER,
        prompt=prompt,
        schema=ArticleDraft,
        tier="heavy",
        # About 1.4 tokens per English word. Generous headroom covers JSON
        # overhead, thinking tokens and denser languages.
        max_output_tokens=int(brief.target_words * 3.5) + 2500,
        use_cache=False,
    )
    sections = [Section("", "", draft.introduction)]
    sections += [Section("", s.heading.lstrip("# "), s.body_markdown) for s in draft.sections]
    if draft.conclusion.strip():
        sections.append(Section("", draft.conclusion_heading.lstrip("# ") or "Conclusion", draft.conclusion))
    if draft.faqs:
        body = "\n\n".join(f"### {f.question}\n\n{f.answer}" for f in draft.faqs)
        sections.append(Section("", draft.faq_heading.lstrip("# ") or "Frequently asked questions", body))
    return draft.title.strip(), resolve_links(join_sections(sections), research.references)


def rewrite_section(
    *,
    title: str,
    outline: list[str],
    section: Section,
    instructions: str,
    tone: str,
    language: str,
    research: ResearchContext,
) -> str:
    """Rewrites one part, sending only that part, the outline and the facts."""
    prompt = (
        f"Article: {title}\nOutline: {' | '.join(outline)}\nTone: {tone}\nLanguage: {language}\n"
        f"Part to rewrite: {section.heading or 'Introduction'}\n"
        f"Instructions: {instructions or 'Improve clarity, specificity and usefulness.'}\n"
        f"Current text:\n{section.body}\n\nFacts:\n{research.block}"
    )
    result = get_llm().generate(
        agent="blog_writer",
        system=prompts.SECTION_WRITER,
        prompt=prompt,
        schema=Rewrite,
        tier="heavy",
        max_output_tokens=4000,
        use_cache=False,
    )
    return resolve_links(result.text, research.references)


def rewrite_title(*, title: str, outline: list[str], keyword: str, language: str, instructions: str) -> str:
    result = get_llm().generate(
        agent="blog_writer",
        system="You write specific, honest blog headlines without clickbait. Return one headline.",
        prompt=f"Current: {title}\nOutline: {' | '.join(outline)}\nKeyword: {keyword}\n"
        f"Language: {language}\nInstructions: {instructions or 'Offer a clearer alternative.'}",
        schema=Rewrite,
        max_output_tokens=600,
        use_cache=False,
    )
    return result.text.strip().strip('"')
