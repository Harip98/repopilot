"""Native Anthropic client. Only the harness executes tools; no server-side tools."""

import httpx

from repopilot.llm.claude_wire import (
    ClaudeProtocolError,
    decode_response,
    input_total,
    messages_payload,
)
from repopilot.llm.types import (
    AssistantMessage,
    ChatResult,
    ProviderError,
    ToolCall,
    ToolSpec,
    Usage,
)

ENDPOINT = "https://api.anthropic.com/v1/messages"


class AnthropicChat:
    def __init__(self, api_key: str, model: str, timeout_s: float, *, transport=None):
        if not api_key or not model.startswith("claude-"):
            raise ValueError("anthropic provider requires an API key and explicit Claude model ID")
        self.model, self._key, self._timeout, self._transport = model, api_key, timeout_s, transport

    async def chat(
        self, messages: list[dict], tools: list[ToolSpec] | None = None, max_tokens: int = 2048
    ) -> ChatResult:
        try:
            system, history = messages_payload(messages)
            request = {
                "model": self.model,
                "max_tokens": max_tokens,
                "system": system,
                "messages": history,
            }
            if tools:
                request["tools"] = [
                    {"name": t.name, "description": t.description, "input_schema": t.parameters}
                    for t in tools
                ]
            async with httpx.AsyncClient(
                timeout=self._timeout, transport=self._transport
            ) as client:
                response = await client.post(
                    ENDPOINT,
                    json=request,
                    headers={"x-api-key": self._key, "anthropic-version": "2023-06-01"},
                )
                response.raise_for_status()
                raw = response.json()
                reason = raw.get("stop_reason")
                if reason in ("max_tokens", "model_context_window_exceeded", "refusal"):
                    # Count a capped/refused model turn without dispatching partial tools or
                    # labeling it as a transport failure. The graph may nudge, then fail.
                    usage = raw.get("usage", {})
                    counts = {
                        k: usage.get(k, 0)
                        for k in (
                            "input_tokens",
                            "output_tokens",
                            "cache_read_input_tokens",
                            "cache_creation_input_tokens",
                        )
                    }
                    if any(type(v) is not int or v < 0 for v in counts.values()):
                        raise ClaudeProtocolError("invalid Claude token usage")
                    text, calls, blocks = "", [], None
                else:
                    text, calls, blocks, reason, counts = decode_response(raw)
        except httpx.HTTPStatusError as exc:
            raise ProviderError(f"anthropic HTTP {exc.response.status_code}") from None
        except (
            httpx.HTTPError,
            KeyError,
            TypeError,
            ValueError,
            AttributeError,
            ClaudeProtocolError,
        ) as exc:
            raise ProviderError(f"anthropic {type(exc).__name__}") from None
        return ChatResult(
            message=AssistantMessage(
                content=text or None,
                claude_content=blocks,
                tool_calls=[
                    ToolCall(
                        id=c["id"], name=c["function"]["name"], arguments=c["function"]["arguments"]
                    )
                    for c in calls
                ],
            ),
            usage=Usage(
                prompt_tokens=input_total(counts),
                completion_tokens=counts["output_tokens"],
                cache_read_tokens=counts["cache_read_input_tokens"],
                cache_write_tokens=counts["cache_creation_input_tokens"],
            ),
            finish_reason=reason,
        )
