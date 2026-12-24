import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from repopilot.llm.claude_code import PROPOSAL_SCHEMA, CodeOutputError, parse_proposals, propose
from repopilot.llm.claude_wire import (
    ClaudeProtocolError,
    decode_response,
    input_total,
    messages_payload,
)


class TestWire(unittest.TestCase):
    def test_tool_round_trip_and_native_blocks(self):
        blocks = [
            {"type": "text", "text": "checking"},
            {"type": "tool_use", "id": "one", "name": "read", "input": {"path": "a"}},
            {"type": "tool_use", "id": "two", "name": "read", "input": {"path": "b"}},
        ]
        response = {
            "content": blocks,
            "stop_reason": "tool_use",
            "usage": {"input_tokens": 5, "output_tokens": 10, "cache_read_input_tokens": 20},
        }
        text, calls, native, reason, counts = decode_response(response)
        self.assertEqual((text, reason, input_total(counts)), ("checking", "tool_use", 25))
        system, history = messages_payload(
            [
                {"role": "system", "content": "policy"},
                {"role": "user", "content": "question"},
                {
                    "role": "assistant",
                    "content": text,
                    "tool_calls": calls,
                    "claude_content": native,
                },
                {"role": "tool", "tool_call_id": "one", "content": "a"},
                {"role": "tool", "tool_name": "read", "content": "b"},
                {"role": "user", "content": "continue"},
            ]
        )
        self.assertEqual(system, "policy")
        self.assertEqual(history[1]["content"], blocks)
        self.assertEqual(
            [b["type"] for b in history[2]["content"]], ["tool_result", "tool_result", "text"]
        )
        self.assertEqual(history[2]["content"][1]["tool_use_id"], "two")

    def test_truncated_response_never_dispatches(self):
        with self.assertRaises(ClaudeProtocolError):
            decode_response({"content": [], "stop_reason": "max_tokens", "usage": {}})

    def test_tool_result_without_call_rejected(self):
        with self.assertRaises(ClaudeProtocolError):
            messages_payload([{"role": "tool", "content": "unexpected"}])

    def test_cli_flags_and_usage(self):
        def run(args, **kwargs):
            self.assertIn("--restricted", args)
            self.assertEqual(args[args.index("--tools") + 1], "")
            self.assertIn("--strict-mcp-config", args)
            self.assertIn("--no-session-persistence", args)
            self.assertEqual(args[args.index("--max-turns") + 1], "1")
            self.assertNotIn("secret", args)
            self.assertEqual(kwargs["input"], "secret")
            self.assertNotIn("GITHUB_TOKEN", kwargs["env"])
            return SimpleNamespace(
                returncode=0,
                stdout=json.dumps(
                    {
                        "subtype": "success",
                        "structured_output": {
                            "content": "",
                            "tool_calls": [{"name": "read", "arguments": "{}"}],
                        },
                        "usage": {
                            "input_tokens": 10,
                            "output_tokens": 5,
                            "cache_read_input_tokens": 20,
                        },
                    }
                ),
            )

        with patch("repopilot.llm.claude_code.shutil.which", return_value="/usr/bin/claude"):
            data, inp, out, _ = propose("sonnet", "secret", PROPOSAL_SCHEMA, 10, run=run)
        self.assertEqual((inp, out), (30, 5))
        self.assertEqual(parse_proposals(data), ("", [("read", "{}")]))

    def test_bad_proposal_is_rejected(self):
        with self.assertRaises(CodeOutputError):
            parse_proposals({"content": "", "tool_calls": [{"name": "read", "arguments": "[]"}]})
