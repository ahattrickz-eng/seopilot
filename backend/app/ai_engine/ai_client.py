"""The one place where the AI tools talk to an AI provider.

Claude answers first and OpenAI is the backup. "Default AI provider" in
Admin -> Platform Settings can put OpenAI or a local Ollama first instead.
There is no canned answer: when nobody can answer, AIUnavailable is raised, so
callers can say so and refund the credits.
"""

import json

import anthropic
import httpx
import openai

from app.config.settings import settings
from app.utils.logger import logger

READ_TIMEOUT_SECONDS = 120
OPENAI_MAX_OUTPUT_TOKENS = 16000


class AIUnavailable(RuntimeError):
    """No provider answered. str() is safe to show to customers; `reasons` is for admins."""

    def __init__(self, reasons: list[str]):
        super().__init__("The AI could not answer right now. No credits were used. Please try again later.")
        self.reasons = reasons


class _BadAnswer(RuntimeError):
    """The provider replied, but the reply cannot be used."""


# JSON schema builders. Both Claude and OpenAI need every field listed as required.
TEXT = {"type": "string"}


def obj(**properties) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def many(item: dict) -> dict:
    return {"type": "array", "items": item}


def _claude(system, prompt, schema, max_tokens, effort):
    model = settings.ANTHROPIC_MODEL.strip()
    client = anthropic.Anthropic(
        api_key=settings.ANTHROPIC_API_KEY.strip(),
        timeout=anthropic.Timeout(READ_TIMEOUT_SECONDS, connect=10.0),
        max_retries=1,
    )
    output_config = {}
    if not any(old in model for old in ("haiku-4", "sonnet-4-5")):  # these reject "effort"
        output_config["effort"] = effort
    if schema:
        output_config["format"] = {"type": "json_schema", "schema": schema}
    with client.messages.stream(
        model=model,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": prompt}],
        **({"output_config": output_config} if output_config else {}),
    ) as stream:
        message = stream.get_final_message()
    if message.stop_reason in ("refusal", "max_tokens"):
        raise _BadAnswer(f"stopped early ({message.stop_reason})")
    text = "".join(block.text for block in message.content if block.type == "text")
    return text, f"Claude ({message.model})", message.usage.input_tokens, message.usage.output_tokens


def _openai(system, prompt, schema, max_tokens, effort):
    options = {"api_key": settings.OPENAI_API_KEY.strip(), "timeout": READ_TIMEOUT_SECONDS, "max_retries": 1}
    if settings.OPENAI_BASE_URL.strip():
        options["base_url"] = settings.OPENAI_BASE_URL.strip()
    request = {}
    if schema:
        request["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": "answer", "strict": True, "schema": schema},
        }
    response = openai.OpenAI(**options).chat.completions.create(
        model=settings.OPENAI_MODEL.strip(),
        max_completion_tokens=min(max_tokens, OPENAI_MAX_OUTPUT_TOKENS),
        messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        **request,
    )
    choice = response.choices[0]
    if choice.finish_reason != "stop":
        raise _BadAnswer(f"stopped early ({choice.finish_reason})")
    usage = response.usage
    return (choice.message.content or "", f"OpenAI ({response.model})",
            usage.prompt_tokens if usage else 0, usage.completion_tokens if usage else 0)


def _ollama(system, prompt, schema, max_tokens, effort):
    payload = {
        "model": settings.OLLAMA_MODEL.strip(),
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        "stream": False,
    }
    if schema:
        payload["format"] = schema
    response = httpx.post(
        f"{settings.OLLAMA_BASE_URL.strip().rstrip('/')}/api/chat",
        json=payload,
        timeout=httpx.Timeout(max(30, int(settings.OLLAMA_TIMEOUT_SECONDS)), connect=3.0),
    )
    response.raise_for_status()
    body = response.json()
    return ((body.get("message") or {}).get("content") or "", f"Ollama ({payload['model']})",
            body.get("prompt_eval_count") or 0, body.get("eval_count") or 0)


def _providers() -> list[tuple[str, object]]:
    """Configured providers in the order they are tried."""
    chosen = settings.AI_DEFAULT_PROVIDER
    ready = []
    if (settings.ANTHROPIC_API_KEY or "").strip():
        ready.append(("claude", _claude))
    if (settings.OPENAI_API_KEY or "").strip():
        ready.append(("openai", _openai))
    if chosen == "ollama":
        ready.append(("ollama", _ollama))
    return sorted(ready, key=lambda item: item[0] != chosen)


def ai_is_configured() -> bool:
    return bool(_providers())


def _reason(error: Exception) -> str:
    # Provider messages can repeat part of the key, so only the kind of error is kept.
    if isinstance(error, _BadAnswer):
        return str(error)
    status = getattr(error, "status_code", None)
    return f"{type(error).__name__}{f' (HTTP {status})' if status else ''}"


def ask_ai(system: str, prompt: str, *, schema: dict | None = None, max_tokens: int = 8000, effort: str = "low") -> dict:
    """Return {"answer": dict or str, "engine", "input_tokens", "output_tokens"}."""
    reasons = []
    for name, call in _providers():
        try:
            text, engine, input_tokens, output_tokens = call(system, prompt, schema, max_tokens, effort)
            if not text.strip():
                raise _BadAnswer("empty answer")
            answer = json.loads(text) if schema else text.strip()
            return {"answer": answer, "engine": engine, "input_tokens": input_tokens, "output_tokens": output_tokens}
        except Exception as error:  # any failure means: try the next provider
            reasons.append(f"{name}: {_reason(error)}")
            logger.warning("AI provider failed - %s", reasons[-1])
    raise AIUnavailable(reasons or ["no AI key is set in Platform Settings"])
