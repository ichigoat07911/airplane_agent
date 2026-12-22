"""Exercise the real tool schemas without calling Ollama or the database."""
import json
import unittest
from unittest.mock import patch

import agent


class ConfirmationTests(unittest.TestCase):
    def setUp(self):
        self.state = {"messages": [], "pending_action": None}
        self.infer = self.enterContext(patch("agent.inference"))
        self.book = self.enterContext(patch("tools.book_tickets"))
        self.cancel = self.enterContext(patch("tools.cancel_tickets"))

    def propose(self, name, **arguments):
        call = json.dumps({"name": name, "arguments": arguments})
        self.infer.return_value = f"<tool_call>{call}</tool_call>"
        return agent.run_agent("test request", self.state)

    def test_cancel_once(self):
        self.assertIn("ABC123", self.propose("canceltickets", pnr="ABC123"))
        self.cancel.assert_not_called()
        self.cancel.return_value = dict(success=True, pnr="ABC123", refund_amount=50)
        self.assertIn("50", agent.run_agent(" YES ", self.state))
        self.assertIsNone(self.state["pending_action"])
        agent.handle_confirmation("yes", self.state)
        self.cancel.assert_called_once_with(pnr="ABC123")
        self.infer.assert_called_once()

    def test_book_after_ambiguous_reply(self):
        details = dict(schedule_id=8, passenger_name="Test User", passenger_age=25)
        self.assertIn("schedule 8", self.propose("book_ticket", **details))
        agent.run_agent("maybe", self.state)
        self.book.assert_not_called()
        self.book.return_value = dict(success=True, pnr="XYZ789", total_fare=100)
        self.assertIn("XYZ789", agent.run_agent("confirm", self.state))
        self.book.assert_called_once_with(**details, seats_required=1)
        self.infer.assert_called_once()

    def test_rejection(self):
        for reply in ("no", "N", "cancel"):
            self.propose("canceltickets", pnr="ABC123")
            self.assertEqual(agent.run_agent(reply, self.state), "Action cancelled.")
            self.assertIsNone(self.state["pending_action"])
        self.cancel.assert_not_called()

    def test_invalid_request(self):
        self.propose("book_ticket", schedule_id=8)
        self.assertIsNone(self.state["pending_action"])
        self.book.assert_not_called()

    def test_service_rejection(self):
        self.propose("canceltickets", pnr="ABC123")
        self.cancel.return_value = dict(success=False, message="Already cancelled")
        self.assertEqual(agent.run_agent("yes", self.state), "Already cancelled")
        self.assertIsNone(self.state["pending_action"])

    def test_unknown_outcome(self):
        self.propose("canceltickets", pnr="ABC123")
        self.cancel.side_effect = TimeoutError
        self.assertIn("before retrying", agent.run_agent("yes", self.state))
        self.assertIsNone(self.state["pending_action"])
