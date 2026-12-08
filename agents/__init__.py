"""LLM-agent package.

Each agent is a Python module implementing the Agent base class. An agent's job
is to produce a schema-valid artifact. In production the LLM fills in the
`prompt()` instruction; here `generate()` produces a deterministic,
schema-valid draft so the pipeline can run end-to-end and be validated.

The human remains in charge of semantic decisions (CDA, controlling idea,
genre, arc type, budget) — those are the "frozen" values that the agents
consume rather than invent.
"""
from __future__ import annotations


class Agent:
    """Base class for all pipeline agents."""

    name = "agent"
    description = ""

    def prompt(self, context: dict) -> str:
        """Return the LLM instruction for this agent given the input context.

        `context` contains the relevant input artifacts (as dicts). The returned
        string is what would be sent to an LLM in production.
        """
        raise NotImplementedError

    def generate(self, context: dict) -> dict:
        """Produce the output artifact (dict) for this agent.

        Must be schema-valid against the corresponding JSON schema.
        """
        raise NotImplementedError
