"""Simulate Ollama responses without contacting the model or the database."""
import json
import unittest
from unittest.mock import patch

import requests

import agent
import llm


def response(body, status=200):
    result = requests.Response()
    result.status_code = status
    result._content = body.encode()
    return result


def reply(text):
    return response(json.dumps({"message": {"content": text}}))


class InferenceTests(unittest.TestCase):
    def setUp(self):
        self.post = self.enterContext(patch("llm.requests.post"))
        self.state = {"messages": [{"role": "system", "content": "Test"}],
                      "pending_action": None}

    def test_request_errors_keep_the_original_cause(self):
        for error in (requests.Timeout(), requests.ConnectionError(), requests.RequestException()):
            with self.subTest(error=type(error)):
                self.post.side_effect = error
                with self.assertRaises(llm.LLMError) as caught:
                    llm.inference([])
                self.assertIs(caught.exception.__cause__, error)

    def test_bad_responses(self):
        for bad, reason in [
            (response("server error", 500), "HTTP 500"),
            (response("invalid"), "invalid JSON"),
            (response("{}"), "message format"),
            (response('{"message":null}'), "message format"),
            (reply(None), "no usable text"),
            (reply("  "), "no usable text"),
        ]:
            with self.subTest(reason=reason):
                self.post.return_value = bad
                with self.assertRaisesRegex(llm.LLMError, reason):
                    llm.inference([])

    def test_first_call_fails_then_chat_recovers(self):
        self.post.side_effect = [requests.Timeout(), reply("Ready")]
        with self.assertRaises(llm.LLMError):
            agent.run_agent("Failed question", self.state)
        self.assertEqual(agent.run_agent("Next question", self.state), "Ready")
        messages = self.post.call_args.kwargs["json"]["messages"]
        self.assertEqual([m["content"] for m in messages], ["Test", "Next question"])

    def test_second_call_fails_after_search(self):
        messages = self.state["messages"]
        messages.extend([{"role": "user", "content": "Hi"},
                         {"role": "assistant", "content": "Hello"}])
        before = messages.copy()
        call = {"name": "search_route", "arguments": {"origin": "MAA", "destination": "HYD"}}
        self.post.side_effect = [reply(f"<tool_call>{json.dumps(call)}</tool_call>"),
                                 requests.Timeout()]
        with patch("tools.search_routes", return_value=[]) as search:
            with self.assertRaises(llm.LLMError):
                agent.run_agent("Find flights", self.state)
            search.assert_called_once()
        self.assertEqual(self.state["messages"], before)
