"""AI provider abstraction.

Order of preference:
  1. Ollama     (local, free — tried first; a short timeout treats "too slow" as failure)
  2. Anthropic  (if ANTHROPIC_API_KEY is set — used when Ollama fails or times out)

`complete_json` returns (parsed_dict, provider_name). Raises AIUnavailableError
only when every provider fails — callers decide how to degrade.
"""
import json
import logging
import re

import httpx

from .. import config

logger = logging.getLogger("ai")


class AIUnavailableError(Exception):
    """No AI provider could produce a response."""


def _extract_json(text: str) -> dict:
    """Pull the first JSON object out of a model response, tolerating fences/prose."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError(f"no JSON object in response: {text[:200]!r}")
    return json.loads(text[start : end + 1])


def _call_anthropic(system: str, user: str, model: str, max_tokens: int) -> str:
    import anthropic  # imported lazily so the app runs without the package configured

    client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    response = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    return "".join(block.text for block in response.content if block.type == "text")


def _call_ollama(system: str, user: str, max_tokens: int, *, json_format: bool) -> str:
    payload = {
        "model": config.OLLAMA_MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "stream": False,
        "options": {"num_predict": max_tokens},
    }
    if json_format:
        payload["format"] = "json"
    response = httpx.post(
        f"{config.OLLAMA_BASE_URL}/api/chat",
        json=payload,
        timeout=config.OLLAMA_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    return response.json()["message"]["content"]


def complete_json(
    system: str, user: str, *, smart: bool = False, max_tokens: int = 2000
) -> tuple[dict, str]:
    """Get a JSON response from the best available provider. Tries free/local
    Ollama first; if it errors or is too slow (OLLAMA_TIMEOUT_SECONDS), falls
    back to Anthropic when a key is configured.

    smart=True uses the higher-quality Anthropic model (resume analysis,
    cover letters) if that fallback is needed; smart=False uses the fast
    model (bulk job matching).
    """
    errors: list[str] = []

    try:
        return _extract_json(_call_ollama(system, user, max_tokens, json_format=True)), "ollama"
    except Exception as exc:
        errors.append(f"ollama: {exc}")
        logger.warning("Ollama call failed or too slow: %s", exc)

    if config.ANTHROPIC_API_KEY:
        model = config.ANTHROPIC_MODEL_SMART if smart else config.ANTHROPIC_MODEL_FAST
        try:
            return _extract_json(_call_anthropic(system, user, model, max_tokens)), "anthropic"
        except Exception as exc:
            errors.append(f"anthropic: {exc}")
            logger.warning("Anthropic fallback also failed: %s", exc)

    raise AIUnavailableError("; ".join(errors))


def complete_text(system: str, user: str, *, smart: bool = True, max_tokens: int = 1500) -> tuple[str, str]:
    """Plain-text completion (cover letters). Same fallback chain."""
    errors: list[str] = []

    try:
        return _call_ollama(system, user, max_tokens, json_format=False).strip(), "ollama"
    except Exception as exc:
        errors.append(f"ollama: {exc}")
        logger.warning("Ollama call failed or too slow: %s", exc)

    if config.ANTHROPIC_API_KEY:
        model = config.ANTHROPIC_MODEL_SMART if smart else config.ANTHROPIC_MODEL_FAST
        try:
            return _call_anthropic(system, user, model, max_tokens).strip(), "anthropic"
        except Exception as exc:
            errors.append(f"anthropic: {exc}")
            logger.warning("Anthropic fallback also failed: %s", exc)

    raise AIUnavailableError("; ".join(errors))
