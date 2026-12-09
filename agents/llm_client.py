"""Shared LLM client with JSON parsing, schema validation, and retry self-repair.

This is the layer that makes the pipeline actually *generate* rather than replay a
single hard-coded example. Every agent's ``generate()`` should:

    1. Build its instruction via ``prompt(context)``.
    2. Call :func:`call_llm` (which parses JSON, validates against a schema, and
       retries with the validator's error message fed back into the prompt).
    3. Fall back to a deterministic draft when no LLM endpoint is configured, so
       the pipeline stays runnable end-to-end and can be validated offline.

Configuration (environment variables):
    LLM_API_KEY     — API key for an OpenAI-compatible endpoint (optional; not needed
                     for the local bonsai server)
    LLM_BASE_URL    — base URL (default http://127.0.0.1:8088/v1, the local bonsai-mirix
                     llama-server)
    LLM_MODEL       — model id (default "bonsai")
    LLM_TEMPERATURE — sampling temperature (default 0.3)
    LLM_MAX_TOKENS  — response token cap (default 8192; a full arc plan needs ~6k+)
    LLM_THINKING    — "on"/"off" (default "off"; off keeps output clean JSON and
                      avoids the model spending its whole budget on hidden reasoning)

The default target is the *local* bonsai-mirix llama-server that DeepSeek Harness
itself runs (``http://127.0.0.1:8088``), which exposes an OpenAI-compatible
``/v1/chat/completions`` endpoint and needs no API key. That is the same model this
harness uses, without the MIRIX memory wrapper.

When neither an API key nor a reachable local server is present, :func:`is_configured`
returns False and agents use their deterministic fallback. This keeps the repo green
offline while remaining a drop-in for production.
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
import urllib.error
from pathlib import Path

try:
    import jsonschema
except ImportError:  # pragma: no cover - jsonschema is bundled in the runtime
    jsonschema = None

ROOT = Path(__file__).resolve().parent.parent


def get_config() -> dict:
    """Return the LLM configuration parsed from environment variables.

    Defaults point at the local bonsai-mirix llama-server (``127.0.0.1:8088``), which
    is the model DeepSeek Harness runs and which needs no API key. Any of the values
    can be overridden via environment variables to target a remote endpoint.
    """
    return {
        "api_key": os.environ.get("LLM_API_KEY", ""),
        "base_url": os.environ.get("LLM_BASE_URL", "http://127.0.0.1:8088/v1"),
        "model": os.environ.get("LLM_MODEL", "bonsai"),
        "temperature": float(os.environ.get("LLM_TEMPERATURE", "0.3")),
        "max_tokens": int(os.environ.get("LLM_MAX_TOKENS", "8192")),
        "thinking": os.environ.get("LLM_THINKING", "off").lower(),
    }


def load_schema(name: str) -> dict | None:
    """Load a JSON schema by filename from the schemas/ directory.

    Returns the parsed schema dict, or None when the file is missing so callers
    can fall back to unvalidated generation.
    """
    path = ROOT / "schemas" / name
    if not path.exists():
        return None
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _local_server_healthy() -> bool:
    """True when the local bonsai llama-server answers its /health endpoint.

    The base URL may be ``http://127.0.0.1:8088/v1`` (default) or simply
    ``http://127.0.0.1:8088``; in both cases the health endpoint is at the root
    of the server. A short timeout keeps this cheap when the server is idle.
    """
    base = get_config()["base_url"].rstrip("/")
    # Strip a trailing /v1 so we hit <root>/health, not <root>/v1/health.
    root = base[:-3] if base.endswith("/v1") else base
    url = f"{root}/health"
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=1500) as resp:
            return resp.status == 200
    except Exception:
        return False


def is_configured() -> bool:
    """True when an LLM endpoint is available (i.e. LLM mode is active).

    This is the case when either an API key is present or the local bonsai
    server is reachable. When neither holds, agents fall back to their
    deterministic draft so the pipeline stays runnable offline.
    """
    cfg = get_config()
    if cfg["api_key"]:
        return True
    # No key: only use LLM mode when the local server is actually up.
    return _local_server_healthy()


def _extract_json(text: str):
    """Extract a JSON value from an LLM response, tolerating markdown fences and prose.

    Returns the parsed JSON value, or None when no valid JSON object/array is found.
    """
    if not text:
        return None
    text = text.strip()

    # 1) Try the whole thing directly.
    try:
        return json.loads(text)
    except Exception:
        pass

    # 2) Strip markdown code fences and retry.
    fence = re.search(r"```(?:json)?\s*\n(.*?)```", text, re.S)
    if fence:
        body = fence.group(1).strip()
        try:
            return json.loads(body)
        except Exception:
            pass

    # 3) Find the first balanced {…} or […] block and parse it.
    for m in re.finditer(r"\{|\[", text):
        start = m.start()
        depth = 0
        i = start
        while i < len(text):
            c = text[i]
            if c in "{[":
                depth += 1
            elif c in "}]":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        candidate = text[start:i + 1]
        try:
            return json.loads(candidate)
        except Exception:
            continue
    return None


def _validate(data, schema: dict | None):
    """Validate ``data`` against a JSON schema.

    Returns (ok, error_message). When no schema is supplied the check is trivially
    true. When jsonschema is unavailable it falls back to a structural sanity check.
    """
    if schema is None:
        return True, ""
    if jsonschema is not None:
        try:
            jsonschema.validate(instance=data, schema=schema)
            return True, ""
        except jsonschema.ValidationError as e:
            return False, f"schema: {e.message} (at {list(e.absolute_path)})"
    # Fallback: just require a dict.
    if not isinstance(data, dict):
        return False, "expected a JSON object"
    return True, ""


def call_llm(prompt: str, schema: dict | None = None, retries: int = 3,
             max_tokens: int | None = None) -> dict:
    """Call the LLM and return a validated JSON object.

    On parse or validation failure the error is appended to the prompt and the call
    is retried (self-repair loop). Returns a dict with keys:

        ok          — bool, whether a valid JSON object was produced
        data        — the parsed/validated object (or the last attempt)
        error       — the last error message ("" when ok)
        attempts    — how many attempts were made

    When no LLM is configured, this returns ``ok=False`` so callers can fall back to
    their deterministic draft.
    """
    cfg = get_config()
    if not is_configured():
        return {"ok": False, "data": None, "error": "", "attempts": 0}

    url = cfg["base_url"].rstrip("/") + "/chat/completions"
    max_tokens = cfg["max_tokens"] if max_tokens is None else max_tokens
    current_prompt = prompt
    last_data = None
    last_error = ""
    # When a schema is supplied, embed it in the system prompt so the model sees the
    # exact field names (including nested ones) and includes every required key on
    # the first attempt. The retry loop still appends specific validation errors for
    # any remaining mismatch.
    if schema is not None:
        system_content = (
            "Return a single JSON object. No prose, no code fences.\n"
            "Match this JSON schema exactly:\n" + json.dumps(schema, indent=2)
        )
    else:
        system_content = "Return a single JSON object. No prose, no code fences."
    for attempt in range(1, retries + 1):
        headers = {"Content-Type": "application/json"}
        # The local bonsai server needs no key; a remote endpoint may.
        if cfg["api_key"]:
            headers["Authorization"] = f"Bearer {cfg['api_key']}"
        payload = {
            "model": cfg["model"],
            "temperature": cfg["temperature"],
            "max_tokens": max_tokens,
            "messages": [
                {"role": "system", "content": system_content},
                {"role": "user", "content": current_prompt},
            ],
        }
        # The local llama-server defaults to thinking-on, which spends the whole
        # budget on hidden reasoning and returns empty content. Disable it so the
        # visible output is clean JSON. (Harmless on OpenAI endpoints.)
        payload["chat_template_kwargs"] = {"enable_thinking": cfg["thinking"] == "on"}
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url, data=body, headers=headers,
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            content = raw["choices"][0]["message"]["content"]
        except Exception as e:  # network / HTTP / malformed response
            last_error = f"llm call failed: {e}"
            current_prompt = f"{current_prompt}\n\n[Retry: previous attempt error: {last_error}]"
            continue

        data = _extract_json(content)
        if data is None:
            last_error = "no JSON found in response"
            current_prompt = f"{current_prompt}\n\n[Retry: {last_error}]"
            continue

        ok, err = _validate(data, schema)
        if not ok:
            last_error = err
            current_prompt = f"{current_prompt}\n\n[Retry: {err}]"
            continue

        last_data = data
        return {"ok": True, "data": data, "error": "", "attempts": attempt}

    return {"ok": False, "data": last_data, "error": last_error, "attempts": retries}


def generate_with_fallback(prompt: str, schema: dict | None, fallback: dict,
                           retries: int = 3) -> tuple[dict, dict]:
    """Run the LLM with a deterministic fallback.

    Returns ``(result, meta)`` where ``result`` is the artifact dict (LLM output when
    available, otherwise ``fallback``) and ``meta`` is the client result dict. The
    fallback guarantees a schema-valid draft so the pipeline is always runnable.
    """
    res = call_llm(prompt, schema=schema, retries=retries)
    if res["ok"]:
        return res["data"], res
    # Fall back to the deterministic draft but surface that it was used.
    return fallback, res


if __name__ == "__main__":
    print("LLM configured:", is_configured())
    print("config:", {k: v for k, v in get_config().items() if k != "api_key"})
