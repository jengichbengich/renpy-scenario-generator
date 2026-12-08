"""LLM-agent package.

Each agent is a Python module implementing the Agent base class. An agent's job
is to produce a schema-valid artifact. Agents call `generate_with_fallback`
(from `llm_client`): when an LLM endpoint is configured (`LLM_API_KEY` +
`LLM_BASE_URL` + `LLM_MODEL`) they send `prompt()` to the model, parse the JSON
response, validate it against the relevant schema, and retry with the
validator's error on failure (self-repair loop). When no key is set, `generate()`
returns a deterministic, schema-valid fallback draft so the pipeline can run
end-to-end and be validated — i.e. by default the LLM is not called.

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
