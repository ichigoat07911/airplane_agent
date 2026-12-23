"""Run the real tools and reservation services against a temporary SQLite database."""
import json
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import agent
import services
from initsql import Base
from models import Booking, Schedule


class AgentLifecycleTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.sessions = sessionmaker(bind=engine, autoflush=False)
        self.enterContext(patch.object(services, "Session_local", self.sessions))
        self.enterContext(patch.object(services, "TRAVELPAYOUTS_TOKEN", ""))
        self.infer = self.enterContext(patch.object(agent, "inference"))
        self.state = {"messages": [], "pending_action": None}

        # Fix the clock so the same refund tier applies on every run.
        now = datetime(2027, 1, 1, 10)
        self.enterContext(patch.object(services, "now_ist", return_value=now))
        with self.sessions.begin() as db:
            db.add(Schedule(
                id=8, mode="FLIGHT", identifier="TEST-8", origin="MAA",
                destination="HYD", departure_time=now + timedelta(hours=30),
                arrival_time=now + timedelta(hours=32), travel_class="ECONOMY",
                base_fare=1000, available_seats=3,
            ))

    def turn(self, query):
        reply = agent.run_agent(query, self.state)
        self.state["messages"].append({"role": "assistant", "content": reply})
        return reply

    def request(self, query, name, **arguments):
        # Only the model's responses are scripted. Inspect the actual tool output.
        call = json.dumps({"name": name, "arguments": arguments})
        self.infer.side_effect = [f"<tool_call>{call}</tool_call>", "Results received"]
        return self.turn(query)

    def propose_booking(self):
        return self.request("Book two seats on schedule 8", "book_ticket",
                            schedule_id=8, passenger_name="Test Passenger",
                            passenger_age=25, seats_required=2)

    def assert_inventory(self, seats, bookings):
        # A fresh session sees what the service actually committed.
        with self.sessions() as db:
            self.assertEqual(db.get(Schedule, 8).available_seats, seats)
            self.assertEqual(db.query(Booking).count(), bookings)

    def test_search_book_status_and_cancel(self):
        self.request("Chennai to Hyderabad", "search_route", origin="MAA", destination="HYD")
        result = json.loads(self.state["messages"][-2]["content"])
        flights=result["flights"]
        self.assertEqual([flight["id"] for flight in flights], [8])

        self.assertIn("schedule 8", self.propose_booking())
        self.assert_inventory(3, 0)
        receipt = self.turn("yes")
        self.assert_inventory(1, 1)
        with self.sessions() as db:
            booking = db.query(Booking).one()
            pnr = booking.pnr
            self.assertIn(pnr, receipt)
            self.assertEqual(booking.total_fare, 2000)

        self.request(f"Check {pnr}", "getpnr_status", pnr=pnr.lower())
        status = json.loads(self.state["messages"][-2]["content"])
        self.assertEqual(status["status"], "CONFIRMED")
        self.assertIn(pnr, self.request(f"Cancel {pnr}", "canceltickets", pnr=pnr))
        self.assert_inventory(1, 1)
        self.assertIn("1800", self.turn("confirm"))
        self.assert_inventory(3, 1)
        with self.sessions() as db:
            booking = db.query(Booking).one()
            self.assertEqual(booking.status, "CANCELLED")
            self.assertEqual(booking.refund_amount, 1800)

        # A second cancellation must never restore the same seats twice.
        self.request(f"Cancel {pnr}", "canceltickets", pnr=pnr)
        self.turn("yes")
        self.assert_inventory(3, 1)

    def test_reject_booking(self):
        self.propose_booking()
        self.turn("no")
        self.assertIsNone(self.state["pending_action"])
        self.assert_inventory(3, 0)

    def test_seats_change_before_confirmation(self):
        self.propose_booking()
        # Another passenger books before the first user approves.
        other = services.book_tickets(8, "Other Passenger", 30, 2)
        self.assertTrue(other["success"])
        self.assertIn("Not enough seats", self.turn("yes"))
        self.assertIsNone(self.state["pending_action"])
        self.assert_inventory(1, 1)
