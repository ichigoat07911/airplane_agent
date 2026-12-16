"""Regression tests use in-memory tables and mock all network requests."""
import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import requests
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Query, sessionmaker
from inventory import insert_schedule

import seed_data
import services
from initsql import Base
from models import Schedule
from tools import BookticketsInput
from migrate_inventory import upgrade


class InventoryTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        sessions = sessionmaker(bind=engine, autoflush=False)
        self.db = sessions()
        self.addCleanup(self.db.close)
        self.now = datetime(2026, 12, 16, 18)
        for module in (seed_data, services):
            self.enterContext(patch.object(module, "Session_local", sessions))
            self.enterContext(patch.object(module, "now_ist", lambda: self.now))

    def test_seed_repeats_and_rollover(self):
        seed_data.seed_database()
        seed_data.seed_database()
        rows = self.db.query(Schedule)
        self.assertEqual(rows.count(), 6)
        flight = rows.filter_by(departure_time=self.now + timedelta(hours=6)).one()
        booking = services.book_tickets(flight.id, "Test Passenger", 25)
        self.assertEqual(services.cancel_tickets(booking["pnr"])["refund_rate"], "25%")
        self.now += timedelta(hours=3)
        seed_data.seed_database()
        self.assertEqual(rows.count(), 6)
        self.assertEqual(rows.filter_by(identifier=flight.identifier).one().departure_time,
                         self.now + timedelta(hours=3))
        self.now += timedelta(hours=10)
        seed_data.seed_database()
        self.assertEqual(rows.filter(Schedule.departure_time >= datetime(2026, 12, 18)).count(), 5)

    def test_blank_name(self):
        with self.assertRaises(ValidationError):
            BookticketsInput(schedule_id=1, passenger_name="   ", passenger_age=25)
        self.assertFalse(services.book_tickets(1, "  ", 25)["success"])

    def test_duplicate_after_initial_lookup(self):
        seed_data.seed_database()
        flight = self.db.query(Schedule).first()
        self.db.expunge(flight)
        from sqlalchemy.orm import make_transient
        make_transient(flight)
        flight.id = None
        flight.available_seats = 999
        # Simulate a stale initial lookup, then let the real unique key reject the insert.
        with patch.object(Query, "first", side_effect=[None, (1,)]):
            self.assertFalse(insert_schedule(self.db, flight))
        self.assertEqual(self.db.query(Schedule).count(), 6)
        self.assertFalse(self.db.query(Schedule).filter_by(available_seats=999).first())

    def test_unique_inventory(self):
        seed_data.seed_database()
        flight = self.db.query(Schedule).first()
        values = {c.name: getattr(flight, c.name) for c in Schedule.__table__.columns if c.name != "id"}
        self.db.add(Schedule(**values))
        with self.assertRaises(IntegrityError):
            self.db.flush()
        self.db.rollback()
        values["travel_class"] = "BUSINESS"
        self.db.add(Schedule(**values))
        self.db.commit()

    @patch.object(services, "TRAVELPAYOUTS_TOKEN", "test")
    @patch.object(services.requests, "get")
    def test_partial_api_failure(self, get):
        offer = dict(airline="AI", flight_number="123", departure_at="2026-12-18T08:00:00",
                     duration=90, price=3500)
        response = Mock()
        response.json.return_value = {"success": True, "data": [offer, dict(offer, price="bad"), offer]}
        for responses in ([response, requests.Timeout()], [requests.Timeout(), response]):
            get.side_effect = responses
            self.assertEqual(len(services.search_routes("DEL", "BOM")), 1)
            self.assertEqual(self.db.query(Schedule).count(), 1)

    @patch("migrate_inventory.inspect")
    def test_legacy_migration_plan(self, inspect):
        # Capture SQL without connecting to the configured MySQL database.
        schema = inspect.return_value
        schema.get_columns.return_value = [{"name": "passenger_name", "type": Mock(length=30)}]
        schema.get_indexes.return_value = schema.get_check_constraints.return_value = []
        connection = Mock()
        connection.execute.return_value.first.return_value = None
        upgrade(connection)
        sql = [str(call.args[0]) for call in connection.execute.call_args_list]
        self.assertIn("UNIQUE", sql[-2])
        self.assertIn("CHECK", sql[-2])
        for field in ("VARCHAR(100)", "seats_required", "refund_amount"):
            self.assertIn(field, sql[-1])
