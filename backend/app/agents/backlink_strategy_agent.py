from pydantic import BaseModel

from app import prompts
from app.services.llm.provider_manager import get_llm


class LinkSuggestion(BaseModel):
    platform: str
    target: int
    anchor_text: str
    context: str
    placement: str
    purpose: str
    spam_risk: str


class BacklinkPlan(BaseModel):
    suggestions: list[LinkSuggestion]
    resource_opportunities: list[str]


def run(
    *,
    article_title: str,
    keyword: str,
    targets: list[str],
    platforms: list[dict],
    used_anchors: list[str],
    use_cache: bool = True,
) -> BacklinkPlan:
    """`platforms` items need slug, title, outline and link_guidance."""
    blocks = "\n".join(
        f"- {p['slug']}: \"{p['title']}\". Outline: {p['outline']}. Link rules: {p['link_guidance']}"
        for p in platforms
    )
    numbered = "\n".join(f"{i}. {t}" for i, t in enumerate(targets))
    return get_llm().generate(
        agent="backlink_strategy",
        system=prompts.BACKLINK_STRATEGY,
        prompt=f"Article: {article_title}\nPrimary keyword: {keyword}\nTargets:\n{numbered}\n"
        f"Platforms:\n{blocks}\nAnchors already used: {'; '.join(used_anchors) or 'none'}",
        schema=BacklinkPlan,
        max_output_tokens=350 * len(platforms) + 800,
        use_cache=use_cache,
    )
