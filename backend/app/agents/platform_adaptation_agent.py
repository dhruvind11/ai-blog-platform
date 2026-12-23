from pydantic import BaseModel

from app import prompts
from app.core.text import plain_text, split_sections
from app.models import BlogArticle, PublishingPlatform
from app.services.llm.provider_manager import get_llm

# Formats that need the whole article. Short formats get a digest instead.
LONG_FORMATS = {"html_article", "article", "newsletter", "markdown_article"}


class Community(BaseModel):
    name: str
    reason: str


class AdaptedContent(BaseModel):
    suitable: bool
    skip_reason: str
    title: str
    subtitle: str
    body_markdown: str
    tags: list[str]
    meta_description: str
    image_suggestion: str
    call_to_action: str
    target_questions: list[str]
    communities: list[Community]


def digest(article: BlogArticle, per_section: int = 350) -> str:
    """Opening sentences of each section: enough for short posts at a fraction of the tokens."""
    parts = []
    for section in split_sections(article.content_markdown):
        body = " ".join(plain_text(section.body).split())
        parts.append(f"{section.heading or 'Introduction'}: {body[:per_section]}")
    return "\n".join(parts)


def run(article: BlogArticle, platform: PublishingPlatform, instructions: str = "") -> AdaptedContent:
    long_form = platform.content_format in LONG_FORMATS
    source = article.content_markdown if long_form else digest(article)
    prompt = (
        f"Platform: {platform.name} ({platform.category})\nAudience: {platform.audience}\n"
        f"Format: {platform.structure}\nLength: {platform.min_words} to {platform.max_words} words\n"
        f"Links: {platform.link_guidance}\nLanguage: {article.language}\n"
        + (f"Extra instructions: {instructions}\n" if instructions else "")
        + "Fill target_questions only for Q&A platforms and communities only for community platforms.\n"
        f"Article title: {article.title}\nArticle:\n{source}"
    )
    return get_llm().generate(
        agent="platform_adaptation",
        system=prompts.PLATFORM_ADAPTATION,
        prompt=prompt,
        schema=AdaptedContent,
        tier="heavy" if long_form else "light",
        max_output_tokens=int(platform.max_words * 3) + 1500,
        use_cache=False,
    )
