"""AGENT 0 — Semantic Advisor (M2, Phase 1).

Inputs : state_schema.json (ontology), optional config hints.
Outputs: candidate CDA (3-5, differing irony level), controlling idea
         (Value + Cause), genre combinations with hybridization risk.

The human picks one CDA + controlling idea + genre set; that becomes the
frozen config_vector.json. The LLM only proposes — it never decides.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import Agent
from .llm_client import generate_with_fallback, load_schema

ROOT = Path(__file__).resolve().parent.parent


class SemanticAdvisor(Agent):
    name = "AGENT 0 — Semantic Advisor"
    description = ("Proposes CDA variants (with irony level), controlling ideas "
                   "(Value+Cause) and genre combinations; flags hybridization "
                   "risk. Human selects and freezes the config vector.")

    def prompt(self, context: dict) -> str:
        schema = context.get("state_schema", {})
        chars = list(schema.get("characters", {}).keys())
        return (
            "You are a senior screenwriter advising on the semantic core of an "
            "interactive novel. Given the character set {chars} and the state "
            "schema, produce:\n"
            "1) 3-5 CDA variants with DIFFERENT irony levels (deep / moderate / flat). "
            "Each CDA must be a two-sided debatable claim (Meyzin) grounded in an "
            "irony/paradox of human existence.\n"
            "2) A controlling idea (MacKey) as Value + Cause. The Value is the "
            "positive/negative pole established at the end; the Cause is the main "
            "factor that caused the change. It must be proven by action in the "
            "climax, not stated.\n"
            "3) Genre combinations (external + internal) and flag risk of mutual "
            "cancellation of mandatory scenes (P4.3 hybridization).\n"
            "Return JSON with keys: cda_candidates[], controlling_idea_candidates[], "
            "genre_combinations[]."
        ).format(chars=chars)

    def generate(self, context: dict) -> dict:
        """Candidate generation — LLM-backed when configured, deterministic fallback otherwise.

        Returns a dict of candidates for the human to choose from.
        """
        schema = context.get("state_schema", {})
        chars = list(schema.get("characters", {}).keys())

        # Deterministic fallback (always schema-valid so the pipeline runs offline).
        cda_candidates = [
            {
                "cda": "чем глубже ты держишься за другого, тем больше тебе нужно отпустить себя",
                "irony_level": "deep",
                "sides_balanced": True,
            },
            {
                "cda": "доверие — это не отсутствие страха, а решение действовать несмотря на него",
                "irony_level": "moderate",
                "sides_balanced": True,
            },
            {
                "cda": "если стараться, сможешь всё",
                "irony_level": "flat",
                "sides_balanced": False,
            },
        ]

        controlling_idea_candidates = [
            {"value": "свобода выбора", "cause": "научиться любить без контроля"},
            {"value": "искренность", "cause": "признать свою ложь"},
            {"value": "равенство в паре", "cause": "отпустить статусную иерархию"},
        ]

        genre_combinations = [
            {
                "external": ["Love"],
                "internal": ["Status"],
                "hybridization": 2,
                "audit_required": True,
                "risk": "Love and Status share the 'recognition' beat; ensure the "
                        "romantic climax is not simply a status win.",
            },
            {
                "external": ["Love"],
                "internal": ["Moral"],
                "hybridization": 1,
                "audit_required": False,
                "risk": "Clean; moral arc drives the romance.",
            },
        ]

        fallback = {
            "cda_candidates": cda_candidates,
            "controlling_idea_candidates": controlling_idea_candidates,
            "genre_combinations": genre_combinations,
        }
        # LLM-backed when configured; otherwise the deterministic fallback is used.
        result, _meta = generate_with_fallback(self.prompt(context), None, fallback)
        return result


if __name__ == "__main__":
    adv = SemanticAdvisor()
    schema = json.loads((ROOT / "out" / "data" / "state_schema.json").read_text(encoding="utf-8"))
    result = adv.generate({"state_schema": schema})
    print(json.dumps(result, ensure_ascii=False, indent=2))
