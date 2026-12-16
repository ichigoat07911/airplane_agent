from initsql import Session_local
import os
import logging  # Log failures without exposing database details to callers.
from models import Schedule,Booking
from datetime import timedelta
import datetime
from dotenv import load_dotenv
import requests
import random
from inventory import insert_schedule
from ids import make_pnr
from timezoneind import now_ist,IST

load_dotenv()

TRAVELPAYOUTS_TOKEN=os.getenv("TRAVEL_PAYOUTS_TOKEN", "")

AIRLINE_NAMES = {
    "6E": "IndiGo",
    "AI": "Air India",
    "IX": "Air India Express",
    "QP": "Akasa Air",
    "SG": "SpiceJet",
    # Only active carriers are used for generated examples.
}

# Keep the direct service and tool limits in sync.
MAX_SEATS = 9

def parse_offer(item, origin, destination, now):
    if not isinstance(item, dict):
        return None
    code, number = item["airline"], item["flight_number"]
    if not code or not number:
        return None
    identifier = f"{code}-{number} ({AIRLINE_NAMES.get(code, code)})"
    departure = datetime.datetime.fromisoformat(item["departure_at"])
    if departure.tzinfo:
        departure = departure.astimezone(IST).replace(tzinfo=None)
    minutes = int(item.get("duration") or item.get("duration_to"))
    price = float(item["price"])
    if departure <= now or minutes <= 0 or not 0 < price <= 3.4e38 or len(identifier) > 50:
        return None
    return Schedule(
        mode="FLIGHT", identifier=identifier, origin=origin, destination=destination,
        departure_time=departure, arrival_time=departure + timedelta(minutes=minutes),
        travel_class="ECONOMY", base_fare=price, available_seats=random.randint(15, 50),
    )


def search_routes(origin:str,destination:str):
    db=Session_local()
    try:
        origin_code=origin.strip().upper()
        dest_code=destination.strip().upper()
        now=now_ist()
        mode="FLIGHT"
        current_month = now.strftime("%Y-%m")
        next_month_date = (now.replace(day=1) + timedelta(days=32))
        next_month = next_month_date.strftime("%Y-%m")
        months_to_fetch = [current_month, next_month]

        if TRAVELPAYOUTS_TOKEN:
            # Finish each month separately so a later timeout cannot undo earlier results.
            for month in months_to_fetch:
                try:
                    response = requests.get(
                        "https://api.travelpayouts.com/aviasales/v3/prices_for_dates",
                        headers={"x-access-token": TRAVELPAYOUTS_TOKEN},
                        params={"origin": origin_code, "destination": dest_code,
                                "departure_at": month, "currency": "INR", "sorting": "price",
                                "limit": 5, "direct": "true"},
                        timeout=5,
                    )
                    response.raise_for_status()
                    data = response.json()
                except (requests.RequestException, ValueError):
                    logging.warning("Flight lookup failed for %s", month)
                    continue

                if not isinstance(data, dict) or not data.get("success") or not isinstance(data.get("data"), list):
                    continue
                for item in data["data"]:
                    # A malformed offer should only cost us that one flight.
                    try:
                        flight = parse_offer(item, origin_code, dest_code, now)
                    except (ValueError, TypeError, OverflowError, KeyError):
                        logging.warning("Skipping invalid flight offer for %s", month)
                        continue
                    if flight is not None:
                        insert_schedule(db, flight)
                db.commit()

        query=db.query(Schedule).filter(
            Schedule.origin==origin_code,
            Schedule.destination==dest_code,
            Schedule.available_seats>0,
            Schedule.departure_time>now
        )
        query=query.filter(
            Schedule.mode==mode.upper()
            )
        # Return up to 20 upcoming flights in departure order, or [] for no matches.
        results=query.order_by(Schedule.departure_time, Schedule.id).limit(20).all()
        return [
            {
               "success":True,
               "id":s.id,
               "mode":s.mode,
               "identifier":s.identifier,
               "origin":s.origin,
               "destination":s.destination,
               "departure_time":s.departure_time,
               "arrival_time":s.arrival_time,
               "travel_class":s.travel_class,
               "base_fare":s.base_fare,
               "available_seats":s.available_seats


            }
        for s in results]
    finally:
        db.close()


def book_tickets(schedule_id:int,passenger_name:str,passenger_age:int,seats_required :int=1):
    # Direct callers bypass the tool schema, so validate before locking or spending seats.
    passenger_name = passenger_name.strip() if isinstance(passenger_name, str) else ""
    if not 2 <= len(passenger_name) <= 100:
        return {"success": False, "status": "FAILED", "message": "Enter a passenger name of 2 to 100 characters."}
    db=Session_local()
    try:
        schedule=db.query(Schedule).filter(Schedule.id==schedule_id).with_for_update().first()
        if not schedule:
            return {
            "success": False,
            "status": "FAILED",
            "message": f"Schedule id {schedule_id} not found"
            }
        if schedule.departure_time <= now_ist():
            return {"success": False, "status": "FAILED","message": "The flight has already departed"}
        # Guard direct service calls too, before changing the seat count.
        if not 1 <= seats_required <= MAX_SEATS:
            return {"success":False,"status":"FAILED","message":f"Request between 1 and {MAX_SEATS} seats."}
        if schedule.available_seats-seats_required<0:
            # Some seats may still be available for a smaller group.
            return {"success":False,"status":"FAILED","message":"Not enough seats available.","available_seats":schedule.available_seats,"seats_required":seats_required}
        schedule.available_seats-=seats_required
        pnr=make_pnr()
        new_booking=Booking(
            pnr=pnr,
            mode=schedule.mode,
            schedule_id=schedule.id,
            passenger_name=passenger_name,
            passenger_age=passenger_age,
            seats_required=seats_required,
            travel_class=schedule.travel_class,
            total_fare=schedule.base_fare*seats_required,
            status="CONFIRMED"
        )
        db.add(new_booking)
        db.commit()
        db.refresh(new_booking)

        return {
            "success":True,
            "pnr": new_booking.pnr,
            "mode": new_booking.mode,
            "passenger": new_booking.passenger_name,
            "passenger_age":new_booking.passenger_age,
            "total_fare": new_booking.total_fare,
            "seats_required":seats_required,
            "travel_class": new_booking.travel_class,
            "status": new_booking.status
        }
    except Exception as e:
        db.rollback()
        # SQL exception text may include passenger details and query parameters.
        logging.error("Booking failed (%s)", type(e).__name__)
        return {"success": False, "message": "Booking failed. Please check your booking before retrying."}
    finally:
        db.close()


def pnr_status(pnr:str):
    db=Session_local()
    try:
        booking=db.query(Booking).filter(Booking.pnr==pnr.upper()).first()
        if not booking:
            return {"success":False,"message":f"pnr-{pnr} not found"}

        return {
            "success":True,
            "pnr":booking.pnr,
            "status":booking.status,
            "passenger": booking.passenger_name,
            "age": booking.passenger_age,
            "identifier": booking.schedule.identifier,
            "route": f"{booking.schedule.origin} -> {booking.schedule.destination}",
            "departure": booking.schedule.departure_time.strftime("%Y-%m-%d %H:%M"),
            "refund_amount": booking.refund_amount
        }
    finally:
        db.close()

def cancel_tickets(pnr:str):
    db=Session_local()
    try:
        booking=db.query(Booking).filter(Booking.pnr==pnr.upper()).with_for_update().first()
        if not booking:
            return {"success":False,"message":f"there is no booking of this {pnr} found"}
        if booking.status!="CONFIRMED":
            return {"success":False,"message":f"the booking has already been cancelled or it has failed"}
        now=now_ist()
        # Lock the schedule before reading it so concurrent cancellations don't lose seats.
        schedule=db.query(Schedule).filter(Schedule.id==booking.schedule_id).with_for_update().first()
        if not schedule:
            return {"success": False, "status": "FAILED", "message": "Associated schedule not found"}
        departure_time=schedule.departure_time
        time_diff=departure_time-now
        hours_to_departure=time_diff.total_seconds()/3600.0
        if hours_to_departure >= 24:
            refund_rate = 0.90
            policy_note = "Cancelled >= 24h prior: 90% refund."
        elif hours_to_departure >= 12 :
            refund_rate = 0.50
            policy_note = "Cancelled between 12h-24h prior: 50% refund."
        elif hours_to_departure >= 4:
            refund_rate = 0.25
            policy_note = "Cancelled between 4h-12h prior: 25% refund."
        elif hours_to_departure>0:
            refund_rate = 0.00
            policy_note = "Cancelled < 4h: 0% refund."
        else:
            return {"success":False , "message":"The flight has already left you cannot cancel. "}
        refund_ammount=round(booking.total_fare*refund_rate,2)
        booking.status="CANCELLED"
        booking.refund_amount=refund_ammount
        # Restore seats on the same locked row.
        schedule.available_seats+=booking.seats_required
        db.commit()
        return {
            "success": True,
            "pnr": booking.pnr,
            "status": booking.status,
            "hours_before_departure": round(hours_to_departure, 1),
            "refund_rate": f"{int(refund_rate * 100)}%",
            "refund_amount": booking.refund_amount,
            "policy": policy_note,
            "message": "Booking cancelled successfully. Seat returned to inventory."
        }
    except Exception as e:
        db.rollback()
        # Keep database details out of the tool reply and logs.
        logging.error("Cancellation failed (%s)", type(e).__name__)
        return {"success":False,"message":"Cancellation failed. Please check your booking status."}
    finally:
        db.close()
