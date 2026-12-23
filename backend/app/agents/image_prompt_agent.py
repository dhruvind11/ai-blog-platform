"""Generates prompts only. Images are always made manually by a person."""

from typing import Literal

from pydantic import BaseModel

from app import prompts
from app.services.llm.provider_manager import get_llm

AspectRatio = Literal["16:9", "4:3", "1:1", "3:2"]
DIMENSIONS: dict[str, tuple[int, int]] = {
    "16:9": (1200, 675),
    "4:3": (1200, 900),
    "1:1": (1080, 1080),
    "3:2": (1200, 800),
}


class ImageIdea(BaseModel):
    prompt: str
    placement: str
    visual_style: str
    aspect_ratio: AspectRatio
    alt_text: str


class ImagePlan(BaseModel):
    featured: ImageIdea
    in_article: list[ImageIdea]


def run(
    *, title: str, summary: str, outline: list[str], in_article: int, use_cache: bool = True
) -> ImagePlan:
    return get_llm().generate(
        agent="image_prompt",
        system=prompts.IMAGE_PROMPT,
        prompt=f"Title: {title}\nSummary: {summary}\nSections: {' | '.join(outline)}\n"
        f"Write one featured image and {in_article} in-article images. "
        "For placement, name the section each image belongs to.",
        schema=ImagePlan,
        max_output_tokens=350 * (in_article + 1) + 600,
        use_cache=use_cache,
    )
