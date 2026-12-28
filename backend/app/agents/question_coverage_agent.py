from typing import Literal

from pydantic import BaseModel

from app import prompts
from app.core.text import normalise, plain_text
from app.services.llm.provider_manager import get_llm


class Answer(BaseModel):
    question: int
    verdict: Literal["answered", "partly_answered", "missing"]
    quote: str
    fact_ids: list[str]
    note: str


class Coverage(BaseModel):
    answers: list[Answer]


def run(*, questions: list[str], title: str, content: str, facts: list[str], use_cache: bool = True) -> list[dict]:
    """Returns one row per question. An answer only counts if its quote is in the article."""
    text = plain_text(content)
    numbered = "\n".join(f"{n}. {q}" for n, q in enumerate(questions, 1))
    result = get_llm().generate(
        agent="question_coverage",
        system=prompts.QUESTION_COVERAGE,
        prompt=f"Questions:\n{numbered}\nFacts:\n{chr(10).join(facts) or 'none'}\nArticle: {title}\n{text}",
        schema=Coverage,
        max_output_tokens=150 * len(questions) + 1000,
        use_cache=use_cache,
    )
    by_index = {a.question: a for a in result.answers}
    known = {line.split(" ", 1)[0] for line in facts}
    haystack = normalise(text)
    rows = []
    for number, question in enumerate(questions, 1):
        row = {"question": question, "verdict": "needs_review", "quote": "", "facts": [], "note": "Not assessed by the model."}
        if found := by_index.get(number):
            row |= {"verdict": found.verdict, "facts": [f for f in found.fact_ids if f in known], "note": found.note}
            quote = normalise(plain_text(found.quote)).strip(" .…\"'")
            if found.verdict != "missing":
                if quote and quote in haystack:
                    row["quote"] = found.quote.strip()
                else:
                    row |= {"verdict": "needs_review", "note": "The AI could not point to the answer in the article."}
        rows.append(row)
    return rows
