from typing import Literal

from pydantic import BaseModel

from app import prompts
from app.services.llm.provider_manager import get_llm

Verdict = Literal[
    "supported", "common_knowledge", "unsupported", "conflicting", "outdated", "needs_review"
]
PROBLEMS = ("unsupported", "conflicting", "outdated")


class ClaimVerdict(BaseModel):
    sentence: int
    verdict: Verdict
    fact_ids: list[str]
    note: str


class Verdicts(BaseModel):
    verdicts: list[ClaimVerdict]


class Correction(BaseModel):
    sentence: int
    replacement: str


class Corrections(BaseModel):
    corrections: list[Correction]


def _numbered(items: list[str]) -> str:
    return "\n".join(f"{i}. {item}" for i, item in enumerate(items, 1))


def check(
    sentences: list[str], facts: list[str], outdated: list[str], use_cache: bool = True
) -> list[dict]:
    """Returns one row per sentence. Sentences the model skips need review."""
    result = get_llm().generate(
        agent="fact_checker",
        system=prompts.FACT_CHECKER,
        prompt=f"Facts:\n{chr(10).join(facts) or 'none'}\nOutdated: {'; '.join(outdated) or 'none'}\n"
        f"Sentences:\n{_numbered(sentences)}",
        schema=Verdicts,
        max_output_tokens=60 * len(sentences) + 1000,
        use_cache=use_cache,
    )
    by_index = {v.sentence: v for v in result.verdicts}
    known = {line.split(" ", 1)[0] for line in facts}
    rows = []
    for number, sentence in enumerate(sentences, 1):
        found = by_index.get(number)
        row = {"sentence": sentence, "verdict": "needs_review", "facts": [], "note": "Not assessed by the model."}
        if found:
            cited = [f for f in found.fact_ids if f in known]
            row = {"sentence": sentence, "verdict": found.verdict, "facts": cited, "note": found.note}
            if found.verdict == "supported" and not cited:
                row |= {"verdict": "needs_review", "note": "Marked supported without citing a known fact."}
        rows.append(row)
    return rows


def correct(flagged: list[dict], facts: list[str]) -> dict[str, str]:
    """Returns {original sentence: replacement}, touching only flagged sentences."""
    items = [f"{row['sentence']} (Problem: {row['verdict']}. {row['note']})" for row in flagged]
    result = get_llm().generate(
        agent="fact_checker",
        system=prompts.FACT_CORRECTION,
        prompt=f"Facts:\n{chr(10).join(facts) or 'none'}\nSentences:\n{_numbered(items)}",
        schema=Corrections,
        max_output_tokens=150 * len(flagged) + 800,
    )
    return {
        flagged[c.sentence - 1]["sentence"]: c.replacement.strip()
        for c in result.corrections
        if 1 <= c.sentence <= len(flagged)
    }
