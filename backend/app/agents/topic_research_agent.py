from typing import Literal

from pydantic import BaseModel

from app import prompts
from app.services.llm.provider_manager import get_llm

Intent = Literal["informational", "commercial", "transactional", "navigational"]


class TopicIdea(BaseModel):
    title: str
    summary: str
    category: str
    target_audience: str
    search_intent: Intent
    primary_keyword: str
    secondary_keywords: list[str]
    questions: list[str]
    source_indexes: list[int]


class TopicIdeas(BaseModel):
    topics: list[TopicIdea]


def run(
    *, niche: str, audience: str, language: str, count: int, signals: list[dict], avoid: list[str]
) -> TopicIdeas:
    lines = "\n".join(f"{i}. {s['title']} ({s['publisher']}, {s['date']})" for i, s in enumerate(signals, 1))
    prompt = (
        f"Niche: {niche}\nAudience: {audience or 'general readers'}\nLanguage: {language}\n"
        f"Topics wanted: {count}\n"
        + (f"Already covered, avoid: {'; '.join(avoid)}\n" if avoid else "")
        + f"<source>\n{lines or 'No headlines were found. Suggest evergreen topics.'}\n</source>"
    )
    return get_llm().generate(
        agent="topic_research",
        system=prompts.TOPIC_RESEARCH,
        prompt=prompt,
        schema=TopicIdeas,
        max_output_tokens=400 * count + 500,
    )
