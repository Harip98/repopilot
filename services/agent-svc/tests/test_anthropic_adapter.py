import json
import unittest

import httpx

from repopilot.llm.anthropic import AnthropicChat
from repopilot.llm.types import ProviderError, ToolSpec


class TestAnthropic(unittest.IsolatedAsyncioTestCase):
    async def test_native_tool_call(self):
        def response(req):
            body = json.loads(req.content)
            self.assertEqual(body["tools"][0]["input_schema"], {"type": "object"})
            self.assertEqual(body["system"], "policy")
            self.assertEqual(req.headers["x-api-key"], "fake")
            return httpx.Response(
                200,
                json={
                    "content": [
                        {"type": "tool_use", "id": "t1", "name": "read", "input": {"path": "a"}}
                    ],
                    "stop_reason": "tool_use",
                    "usage": {
                        "input_tokens": 100,
                        "output_tokens": 20,
                        "cache_read_input_tokens": 10,
                    },
                },
            )

        chat = AnthropicChat("fake", "claude-test", 1, transport=httpx.MockTransport(response))
        result = await chat.chat(
            [{"role": "system", "content": "policy"}, {"role": "user", "content": "fix"}],
            [ToolSpec(name="read", description="read", parameters={"type": "object"})],
        )
        self.assertEqual(result.message.tool_calls[0].id, "t1")
        self.assertEqual(result.usage.prompt_tokens, 110)
        self.assertEqual(result.usage.cache_read_tokens, 10)
        self.assertEqual(result.message.to_dict()["claude_content"][0]["type"], "tool_use")

    async def test_http_failure_redacted(self):
        chat = AnthropicChat(
            "fake",
            "claude-test",
            1,
            transport=httpx.MockTransport(lambda req: httpx.Response(429, text="sensitive")),
        )
        with self.assertRaisesRegex(ProviderError, "HTTP 429"):
            await chat.chat([{"role": "user", "content": "fix"}])


def test_provider_selection(monkeypatch):
    from repopilot.config import Settings
    from repopilot.llm import client
    from repopilot.llm.claude_code import ClaudeCodeChat

    monkeypatch.setattr(
        client,
        "get_settings",
        lambda: Settings(
            _env_file=None,
            llm_provider="anthropic",
            llm_model="claude-test",
            anthropic_api_key="fake",
        ),
    )
    assert isinstance(client.get_chat_model(), AnthropicChat)
    monkeypatch.setattr(
        client,
        "get_settings",
        lambda: Settings(_env_file=None, llm_provider="claude_code", llm_model="sonnet"),
    )
    assert isinstance(client.get_chat_model(), ClaudeCodeChat)
