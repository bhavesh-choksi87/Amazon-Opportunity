"""Thin wrapper around the Anthropic Claude API.

Rules for every AI feature in this app:
* No API key -> the feature is OFF and says so. We never show placeholder or made-up AI output.
* Claude only sees facts we send it, and we store those facts with the answer (AIRun), so every AI
  opinion can be traced back to its inputs.
* Counts, percentages and money are computed by our own code, never trusted from the model.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TypeVar

import anthropic
from pydantic import BaseModel

from app.core.config import get_settings

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AIUnavailable(Exception):
    """No API key configured."""


class AIError(Exception):
    """The call failed or returned nothing usable. The message is safe to show the user."""


@dataclass
class AIResult:
    parsed: BaseModel
    model: str
    input_tokens: int | None
    output_tokens: int | None


_client: anthropic.Anthropic | None = None
_client_key: str | None = None


def get_client() -> anthropic.Anthropic:
    """Tests replace this function with one that returns a fake client."""
    global _client, _client_key
    key = get_settings().anthropic_api_key
    if not key:
        raise AIUnavailable("AI is switched off: add ANTHROPIC_API_KEY to the backend .env file and restart.")
    if _client is None or _client_key != key:
        _client, _client_key = anthropic.Anthropic(api_key=key, timeout=300.0), key
    return _client


def ask_structured(system: str, prompt: str, output: type[T], max_tokens: int = 16000) -> AIResult:
    """One Claude call whose answer must match the `output` schema."""
    settings = get_settings()
    client = get_client()
    try:
        resp = client.beta.messages.parse(
            model=settings.ai_model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_format=output,
            output_config={"effort": settings.ai_effort},
            # If Claude declines for a safety reason, the API retries on a suitable fallback model in the same call.
            betas=[FALLBACK_BETA],
            fallbacks="default",
        )
    except anthropic.AuthenticationError as e:
        raise AIError("The Anthropic API key was rejected. Check ANTHROPIC_API_KEY.") from e
    except anthropic.PermissionDeniedError as e:
        raise AIError("The Anthropic API key does not have access to this model.") from e
    except anthropic.RateLimitError as e:
        raise AIError("Claude is rate-limited right now. Try again in a minute.") from e
    except anthropic.BadRequestError as e:
        raise AIError(f"Claude rejected the request: {e.message}") from e
    except anthropic.APIStatusError as e:
        raise AIError(f"Claude API error {e.status_code}. Try again later.") from e
    except anthropic.APIConnectionError as e:
        raise AIError("Could not reach the Claude API (network problem).") from e

    if resp.stop_reason == "refusal":
        raise AIError("Claude declined this request.")
    if resp.stop_reason == "max_tokens":
        raise AIError("Claude's answer was too long and got cut off. Try with fewer reviews or products.")
    parsed = resp.parsed_output
    if parsed is None:
        raise AIError("Claude's answer did not match the expected format.")
    usage = resp.usage
    return AIResult(parsed, resp.model, getattr(usage, "input_tokens", None), getattr(usage, "output_tokens", None))
