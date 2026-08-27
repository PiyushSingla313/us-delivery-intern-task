"""
Thin wrapper around the Google Gemini SDK (google-genai).

Key design decisions:
- Structured output is obtained via Gemini's native JSON-schema-constrained
  generation (response_mime_type="application/json" + response_schema),
  which is Gemini's equivalent of Anthropic's forced tool-call approach.
  It guarantees schema-valid JSON without regex-stripping markdown fences.
- Prompt schemas in this project are written in standard JSON-Schema style
  (e.g. "type": ["string", "null"] for nullable fields), inherited from the
  original Anthropic tool-calling implementation. Gemini's response_schema
  does not support type arrays — it uses a separate "nullable": true flag
  instead. `_to_gemini_schema` below recursively converts any input schema
  so prompt files don't need to be rewritten by hand.
- temperature=0 everywhere by default for determinism (Task 2 requires
  deterministic output for the same input). As with Anthropic, Gemini gives
  no hard reproducibility guarantee at temperature=0 — this limitation is
  called out in the design note.
- Every prompt lives in src/prompts/ as its own versioned module
  (PROMPT_VERSION constant + CHANGELOG) so behaviour changes are auditable.
- The free tier for gemini-3.6-flash is rate-limited (as low as 5 requests/
  minute on some projects). Running the eval harness fires many calls back
  to back, so `_call_with_backoff` retries on 429 RESOURCE_EXHAUSTED with an
  exponential wait before giving up, rather than letting a transient quota
  hiccup fail a whole test case.
"""
from __future__ import annotations

import json
import time
from typing import Any

from src.config import settings


def _to_gemini_schema(schema: Any) -> Any:
    """Recursively converts a standard-JSON-Schema dict into the subset Gemini's
    response_schema accepts. Handles:
    - "type": [<type>, "null"] -> "type": <type>, "nullable": True
    - Recurses into "properties", "items", and lists of schemas.
    Unknown/unsupported keys (e.g. "$ref", "oneOf") are passed through as-is;
    if your prompt schemas start using those, this converter will need extending.
    """
    if isinstance(schema, list):
        return [_to_gemini_schema(s) for s in schema]

    if not isinstance(schema, dict):
        return schema

    result: dict[str, Any] = {}
    type_val = schema.get("type")

    if isinstance(type_val, list):
        non_null_types = [t for t in type_val if t != "null"]
        is_nullable = "null" in type_val or len(non_null_types) == 0
        result["type"] = non_null_types[0] if non_null_types else "string"
        if is_nullable:
            result["nullable"] = True
    elif type_val is not None:
        result["type"] = type_val

    for key, value in schema.items():
        if key == "type":
            continue
        elif key == "properties" and isinstance(value, dict):
            result["properties"] = {k: _to_gemini_schema(v) for k, v in value.items()}
        elif key == "items":
            result["items"] = _to_gemini_schema(value)
        else:
            result[key] = value

    return result


def _call_with_backoff(fn, *, max_attempts: int = 6, base_delay: float = 10.0):
    """Calls `fn()` and retries on Gemini's 429 RESOURCE_EXHAUSTED (free-tier
    rate limit) with exponential backoff. Other exceptions propagate immediately.
    Retries: 10s, 20s, 40s, 80s, 160s (5 retries -> 6 total attempts) before
    giving up, which comfortably clears a per-minute quota window."""
    from google.genai import errors

    attempt = 0
    while True:
        try:
            return fn()
        except errors.ClientError as e:
            is_rate_limit = getattr(e, "code", None) == 429 or getattr(e, "status_code", None) == 429
            attempt += 1
            if not is_rate_limit or attempt >= max_attempts:
                raise
            delay = base_delay * (2 ** (attempt - 1))
            print(f"[llm_client] Rate limited (attempt {attempt}/{max_attempts}); "
                  f"waiting {delay:.0f}s before retrying...")
            time.sleep(delay)


class LLMClient:
    def __init__(self):
        self._client = None  # lazy import + init so this module can be imported without the SDK/key present

    @property
    def client(self):
        if self._client is None:
            from google import genai

            self._client = genai.Client(api_key=settings.require_api_key())
        return self._client

    def structured_call(
        self,
        *,
        system: str,
        user_content: str,
        tool_name: str,
        tool_description: str,
        input_schema: dict[str, Any],
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> dict[str, Any]:
        """Requests JSON matching `input_schema` (converted to Gemini's schema
        dialect) and returns the parsed dict. Raises ValueError if the model did
        not produce valid JSON (should be rare with response_schema enforced).

        `tool_name` / `tool_description` are kept as parameters for call-site
        compatibility with the old Anthropic-based signature but are not used
        by Gemini's JSON-mode (no equivalent concept)."""
        from google.genai import types

        gemini_schema = _to_gemini_schema(input_schema)

        def _do_call():
            return self.client.models.generate_content(
                model=settings.model,
                contents=user_content,
                config=types.GenerateContentConfig(
                    system_instruction=system,
                    temperature=settings.temperature if temperature is None else temperature,
                    max_output_tokens=max_tokens or settings.max_tokens,
                    response_mime_type="application/json",
                    response_schema=gemini_schema,
                    # Structured classification doesn't benefit from extended thinking, and
                    # thinking tokens are drawn from the same max_output_tokens budget as the
                    # visible JSON output — keeping thinking_level low avoids truncated/invalid
                    # JSON. Gemini 3.x replaced the legacy thinking_budget param with this
                    # string-enum thinking_level; the two cannot be mixed in one request.
                    thinking_config=types.ThinkingConfig(thinking_level="low"),
                ),
            )

        response = _call_with_backoff(_do_call)
        text = response.text
        if not text:
            raise ValueError(f"Model did not return any content for '{tool_name}': {response}")
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            raise ValueError(f"Model returned invalid JSON for '{tool_name}': {text}") from e

    def text_call(self, *, system: str, user_content: str, max_tokens: int | None = None,
                   temperature: float | None = None, stream: bool = False):
        """Plain text completion (used for the draft first-response message, which is
        prose rather than structured data). If stream=True, returns a generator of text
        deltas — used to demonstrate the streaming bonus. Backoff retry is only applied
        to the non-streaming path; a stream that starts successfully is allowed to run."""
        from google.genai import types

        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=settings.temperature if temperature is None else temperature,
            max_output_tokens=max_tokens or settings.max_tokens,
            thinking_config=types.ThinkingConfig(thinking_level="low"),
        )

        if stream:
            def _gen():
                for chunk in self.client.models.generate_content_stream(
                    model=settings.model,
                    contents=user_content,
                    config=config,
                ):
                    if chunk.text:
                        yield chunk.text
            return _gen()

        def _do_call():
            return self.client.models.generate_content(
                model=settings.model,
                contents=user_content,
                config=config,
            )

        response = _call_with_backoff(_do_call)
        return response.text or ""


llm = LLMClient()