"""Optional one-time upgrade for the original MySQL schema. Never run by seed_data.py."""
from sqlalchemy import inspect, text
from initsql import engine
from models import SCHEDULE_KEY


def upgrade(connection):
    schema = inspect(connection)
    columns = {c["name"]: c["type"] for c in schema.get_columns("bookings")}
    checks = {c["name"] for c in schema.get_check_constraints("schedules")}
    indexes = schema.get_indexes("schedules")
    key = ", ".join(SCHEDULE_KEY)
    schedules, bookings = [], []

    # Check existing data before any ALTER. MySQL commits DDL automatically, and
    # merging duplicate inventories could silently invalidate existing bookings.
    if not any(i["unique"] and tuple(i["column_names"]) == SCHEDULE_KEY for i in indexes):
        if connection.execute(text(f"SELECT 1 FROM schedules GROUP BY {key} HAVING COUNT(*) > 1 LIMIT 1")).first():
            raise ValueError("Resolve duplicate departures before adding the unique key.")
        schedules.append(f"ADD CONSTRAINT uq_schedule_departure_class UNIQUE ({key})")
    if "chk_available_seats_nonnegative" not in checks:
        if connection.execute(text("SELECT 1 FROM schedules WHERE available_seats < 0 LIMIT 1")).first():
            raise ValueError("Correct negative seat counts before migrating.")
        schedules.append("ADD CONSTRAINT chk_available_seats_nonnegative CHECK (available_seats >= 0)")

    # create_all only creates missing tables. Bring older booking tables up to
    # the tool's name limit without shortening any wider existing column.
    if columns["passenger_name"].length < 100:
        bookings.append("MODIFY passenger_name VARCHAR(100) NOT NULL")
    missing = {"seats_required", "refund_amount"} - columns.keys()
    if missing and connection.execute(text("SELECT 1 FROM bookings LIMIT 1")).first():
        raise ValueError("Backfill historical seat counts and refunds before migrating.")
    if "seats_required" in missing:
        bookings.append("ADD seats_required INT NOT NULL DEFAULT 1")
    if "refund_amount" in missing:
        bookings.append("ADD refund_amount FLOAT NOT NULL DEFAULT 0")

    for table, changes in (("schedules", schedules), ("bookings", bookings)):
        if changes:
            connection.execute(text(f"ALTER TABLE {table} " + ", ".join(changes)))


if __name__ == "__main__":
    with engine.begin() as connection:
        upgrade(connection)
