"""Shared inventory writes for the seed script and flight searches."""
from sqlalchemy.exc import IntegrityError

from models import Schedule, SCHEDULE_KEY


def insert_schedule(db, flight):
    key = {field: getattr(flight, field) for field in SCHEDULE_KEY}
    existing = db.query(Schedule.id).filter_by(**key)
    if existing.first():
        return False

    # Another request can insert after the lookup. The unique key settles that race.
    # Roll back just this insert and keep the winner's real seat count and fare.
    try:
        with db.begin_nested():
            db.add(flight)
            db.flush()
    except IntegrityError:
        # A locking read sees the concurrent commit even under MySQL REPEATABLE READ.
        if existing.with_for_update().first():
            return False
        raise  # Never hide an unrelated constraint failure.
    return True
