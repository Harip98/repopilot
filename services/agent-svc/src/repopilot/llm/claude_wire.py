"""Translate checkpointed chat histories to Anthropic Messages API content blocks."""

import json


class ClaudeProtocolError(RuntimeError):
    """Malformed or unsupported model response/history; do not execute its tools."""


def messages_payload(history: list[dict]) -> tuple[str, list[dict]]:
    system: list[str] = []
    messages: list[dict] = []
    pending: list[tuple[str, str]] = []

    def add(role, blocks):
        if not blocks:
            blocks = [{"type": "text", "text": "(empty response)"}]
        if messages and messages[-1]["role"] == role:
            messages[-1]["content"].extend(blocks)
        else:
            messages.append({"role": role, "content": blocks})

    for m in history:
        role = m["role"]
        if role == "system":
            if messages:
                raise ClaudeProtocolError("system message after conversation start")
            system.append(m["content"])
            continue
        if role == "tool":
            if not pending:
                raise ClaudeProtocolError("tool result without pending call")
            ident, name = pending.pop(0)
            if m.get("tool_call_id", ident) != ident or m.get("tool_name", name) != name:
                raise ClaudeProtocolError("tool result does not match preceding call")
            add(
                "user",
                [
                    {
                        "type": "tool_result",
                        "tool_use_id": ident,
                        "content": m["content"] or "(empty result)",
                    }
                ],
            )
            continue
        if pending:
            raise ClaudeProtocolError("missing tool results")
        if role not in ("user", "assistant"):
            raise ClaudeProtocolError("unsupported message role")
        blocks = []
        if role == "assistant" and m.get("claude_content") is not None:
            # Preserve provider-native blocks, including any signed reasoning blocks.
            blocks = list(m["claude_content"])
        else:
            if m.get("content"):
                blocks.append({"type": "text", "text": m["content"]})
            for call in m.get("tool_calls") or []:
                fn = call["function"]
                args = fn["arguments"]
                args = json.loads(args) if isinstance(args, str) else args
                blocks.append(
                    {"type": "tool_use", "id": call["id"], "name": fn["name"], "input": args}
                )
        if role == "assistant":
            pending = [(b["id"], b["name"]) for b in blocks if b["type"] == "tool_use"]
        add(role, blocks)
    if pending:
        raise ClaudeProtocolError("missing final tool results")
    if not messages or messages[0]["role"] != "user":
        raise ClaudeProtocolError("conversation must begin with user input")
    return "\n\n".join(system), messages


def decode_response(response: dict) -> tuple[str, list[dict], list[dict], str, dict]:
    """Reject truncated/unsupported turns rather than execute partially generated calls."""
    blocks = response["content"]
    reason = response["stop_reason"]
    if reason not in ("end_turn", "tool_use", "stop_sequence"):
        raise ClaudeProtocolError(f"incomplete Claude response: {reason}")
    text = "\n".join(b["text"] for b in blocks if b["type"] == "text")
    calls = []
    for b in blocks:
        if b["type"] == "tool_use":
            if (
                not isinstance(b["input"], dict)
                or not isinstance(b["id"], str)
                or not isinstance(b["name"], str)
            ):
                raise ClaudeProtocolError("invalid Claude tool call")
            calls.append(
                {
                    "id": b["id"],
                    "type": "function",
                    "function": {
                        "name": b["name"],
                        "arguments": json.dumps(b["input"], allow_nan=False),
                    },
                }
            )
        elif b["type"] not in ("text", "thinking", "redacted_thinking"):
            raise ClaudeProtocolError("unexpected Claude response block")
    if len({c["id"] for c in calls}) != len(calls) or bool(calls) != (reason == "tool_use"):
        raise ClaudeProtocolError("inconsistent Claude tool calls")
    usage = response["usage"]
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
    return text, calls, blocks, reason, counts


def input_total(counts: dict) -> int:
    return (
        counts["input_tokens"]
        + counts["cache_read_input_tokens"]
        + counts["cache_creation_input_tokens"]
    )
