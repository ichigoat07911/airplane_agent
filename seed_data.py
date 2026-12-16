from datetime import timedelta
from timezoneind import now_ist  # Use the same clock as bookings.
from initsql import Session_local
from models import Schedule
from inventory import insert_schedule

def seed_database():
    db = Session_local()
    try:
        # Take one IST timestamp so relative flight times stay consistent.
        now = now_ist()

        print("Seeding flight schedules into MySQL...")

        # Base departure time set to tomorrow morning at 06:00 AM
        base_time = now.replace(hour=6, minute=0, second=0, microsecond=0) + timedelta(days=1)

        schedules = [
            Schedule(
                mode="FLIGHT",
                identifier="6E-2044 (IndiGo)",
                origin="DEL",
                destination="BOM",
                departure_time=base_time + timedelta(hours=2),           # 08:00
                arrival_time=base_time + timedelta(hours=4, minutes=15),    # 10:15
                travel_class="ECONOMY",
                base_fare=4500.0,
                available_seats=45
            ),
            Schedule(
                mode="FLIGHT",
                identifier="SG-204 (SpiceJet)",
                origin="DEL",
                destination="BOM",
                departure_time=base_time + timedelta(hours=2),           # 08:00
                arrival_time=base_time + timedelta(hours=4, minutes=15),    # 10:15
                travel_class="ECONOMY",
                base_fare=4500.0,
                available_seats=45
            ),
            Schedule(
                mode="FLIGHT",
                identifier="AI-805 (Air India)",
                origin="DEL",
                destination="BLR",
                departure_time=base_time + timedelta(hours=8),           # 14:00
                arrival_time=base_time + timedelta(hours=10, minutes=20),   # 16:20
                travel_class="BUSINESS",
                base_fare=12500.0,
                available_seats=12
            ),
            Schedule(
                mode="FLIGHT",
                identifier="QP-1302 (Akasa Air)",
                origin="BLR",
                destination="DEL",
                departure_time=base_time + timedelta(hours=5),           # 11:00
                arrival_time=base_time + timedelta(hours=7, minutes=50),    # 13:50
                travel_class="ECONOMY",
                base_fare=5200.0,
                available_seats=30
            ),

            # Sold-out flight for testing.
            Schedule(
                mode="FLIGHT",
                identifier="AI-506 (Air India)",
                origin="DEL",
                destination="HYD",
                departure_time=base_time + timedelta(hours=14),
                arrival_time=base_time + timedelta(hours=16, minutes=15),
                travel_class="ECONOMY",
                base_fare=4200.0,
                available_seats=0
            ),

        ]

        # Keep the original example until departure, even when its refund tier changes.
        example = dict(mode="FLIGHT", identifier="6E-5512 (IndiGo)", origin="DEL",
                       destination="BLR", travel_class="ECONOMY")
        upcoming = db.query(Schedule.id).filter_by(**example).filter(
            Schedule.departure_time > now,
        ).first()
        if upcoming is None:
            departure = (now + timedelta(hours=6)).replace(microsecond=0)
            schedules.append(Schedule(
                **example, departure_time=departure,
                arrival_time=departure + timedelta(hours=2, minutes=45),
                base_fare=5800.0, available_seats=15,
            ))

        # Match the exact departure and class so today's flight cannot block tomorrow's.
        inserted = sum(insert_schedule(db, flight) for flight in schedules)
        db.commit()
        print(f" Successfully inserted {inserted} schedules into MySQL!")

    except Exception as e:
        db.rollback()
        print(f" Error seeding database: {e}")
    finally:
        db.close()

if __name__ == "__main__":
    seed_database()
