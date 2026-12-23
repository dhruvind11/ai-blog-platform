from pydantic import BaseModel

from app import prompts
from app.services.llm.provider_manager import get_llm


class InternalLink(BaseModel):
    page: int
    anchor_text: str
    reason: str


class SeoMetadata(BaseModel):
    seo_title: str
    meta_description: str
    slug: str
    focus_keyword: str
    secondary_keywords: list[str]
    internal_links: list[InternalLink]
    suggested_faqs: list[str]
    missing_elements: list[str]
    featured_image_alt: str


def run(
    *,
    title: str,
    introduction: str,
    outline: list[str],
    primary_keyword: str,
    secondary_keywords: list[str],
    language: str,
    site_pages: list[dict],
    feedback: list[str],
    use_cache: bool = True,
) -> SeoMetadata:
    """Sends the outline and introduction only, never the full article."""
    pages = "\n".join(f"{i}. {p['title']}: {p['description']}" for i, p in enumerate(site_pages[:30], 1))
    prompt = (
        f"Title: {title}\nLanguage: {language}\nPrimary keyword: {primary_keyword or 'choose one'}\n"
        f"Secondary keywords: {', '.join(secondary_keywords)}\nOutline: {' | '.join(outline)}\n"
        f"Introduction: {introduction[:900]}\nSite pages:\n{pages or 'none'}"
        + (f"\nFix these problems: {'; '.join(feedback)}" if feedback else "")
    )
    return get_llm().generate(
        agent="seo",
        system=prompts.SEO,
        prompt=prompt,
        schema=SeoMetadata,
        max_output_tokens=1800,
        use_cache=use_cache,
    )
