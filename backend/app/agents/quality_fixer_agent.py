from pydantic import BaseModel

from app import prompts
from app.services.llm.provider_manager import get_llm


class Edit(BaseModel):
    passage: int
    replacement: str


class Edits(BaseModel):
    edits: list[Edit]


def run(*, passages: list[tuple[str, str]], facts: list[str], keyword: str, language: str) -> dict[int, str]:
    """`passages` are (text, problem) pairs. Returns {index: replacement}."""
    listed = "\n\n".join(f"{n}. {text}\nProblem: {note}" for n, (text, note) in enumerate(passages, 1))
    size = sum(len(text) for text, _ in passages)
    result = get_llm().generate(
        agent="quality_fixer",
        system=prompts.QUALITY_FIXER,
        prompt=f"Language: {language}\nPrimary keyword: {keyword}\nFacts:\n{chr(10).join(facts) or 'none'}\n"
        f"Passages:\n{listed}",
        schema=Edits,
        max_output_tokens=size // 2 + 60 * len(passages) + 1500,
        # Pressing the button again should give a new attempt.
        use_cache=False,
    )
    return {e.passage - 1: e.replacement for e in result.edits if 1 <= e.passage <= len(passages)}
