import json
import random
# Keep sample dates in the future and use the same carriers as the service.
from datetime import timedelta
from timezoneind import now_ist
from services import AIRLINE_NAMES
from langchain_core.utils.function_calling import convert_to_openai_tool
from tools import ALL_TOOLS
random.seed(42)
tools_schema = [convert_to_openai_tool(t) for t in ALL_TOOLS]

system_prompt=(
    "You are a helpful flight reservation assistant. You help users search domestic flights, book flight tickets, inspect PNR statuses, and cancel existing bookings.\n\n"
    "# Tools\n"
    "You have access to the following tools:\n"
    f"{json.dumps(tools_schema, indent=2)}\n\n"
    "When calling a tool, respond with a JSON object within <tool_call></tool_call> tags:\n"
    "<tool_call>\n"
    '{"name": "<tool_name>", "arguments": <args_dict>}\n'
    "</tool_call>"

)

def sample_date():
    # Choose a future IST date each time the generator runs.
    return (now_ist() + timedelta(days=14)).date()

STATIONS = [
    ("Delhi", "DEL"),
    ("Mumbai", "BOM"),
    ("Bengaluru", "BLR"),
    ("Chennai", "MAA"),
    ("Hyderabad", "HYD"),
    ("Kolkata", "CCU"),
    ("Thiruvananthapuram", "TRV"),
    ("Ahmedabad", "AMD"),
]

PASSENGERS = [
    "Aarav Sharma", "Priya Nair", "Rohan Mehta", "Ananya Iyer",
    "Vikram Patel", "Sneha Reddy", "Arjun Das", "Neha Verma",
    "Kavya Pillai", "Rahul Kapoor", "M S Srikar", "Deepak Gupta"
]

def make_flight_pnr():
    suffix = "".join(random.choices("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", k=6))
    return suffix

#creating a booking sample
def make_search_sample():
    origin_city, origin_air = random.choice(STATIONS)
    dest_opt = [s for s in STATIONS if s[0] != origin_city]
    dest_city, dest_air  = random.choice(dest_opt)    
    mode = "FLIGHT"
    o_code, d_code = origin_air, dest_air
    query = random.choice([
        f"Show me flights from {origin_city} to {dest_city}?",
        f"Search flights between {origin_city} and {dest_city}.",
        f"Check flight options from {origin_city} to {dest_city}."
    ])
    call_args = {"origin": o_code, "destination": d_code}

    sched_id = random.randint(101, 899)
    seats = random.randint(4, 52)
    # Use one travel date and quotes compatible with Python 3.11.
    travel_date = sample_date()
    departure_time = f"{travel_date} {random.choice(['08:30:00','12:30:00'])}"
    arrival_time = f"{travel_date} {random.choice(['14:15:00','16:35:00'])}"

    carrier = random.choice(list(AIRLINE_NAMES))  # Same list as PNR examples.


    identifier = f"{carrier}-{random.randint(100, 9999)} ({(AIRLINE_NAMES.get(carrier,carrier))})"
    travel_class = random.choice(["ECONOMY","BUSINESS"])
    base_fare = random.choice([3200.0, 4800.0, 6500.0, 9200.0])

    tool_response = [{
        "success":True,
        "id": sched_id,
        "mode": mode,
        "identifier": identifier,
        "origin": o_code,
        "destination": d_code,
        "departure_time": departure_time,
        "arrival_time": arrival_time,
        "travel_class": travel_class,
        "base_fare": base_fare,
        "available_seats": seats
    }]

    assistant_reply = (
        f"I found {mode.lower()} options from {o_code} to {d_code}. "
        f"{identifier} in {travel_class} class has {seats} seats available at ₹{base_fare:,.2f}, "
        f"departing at {departure_time} and arriving at {arrival_time}. "
        f"Would you like me to book it (Schedule ID: {sched_id})?"
    )

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": query},
        {
            "role": "assistant",
            "content": f"<tool_call>\n{json.dumps({'name': 'search_route', 'arguments': call_args})}\n</tool_call>"
        },
        {"role": "tool", "name": "search_route", "content": json.dumps(tool_response)},
        {"role": "assistant", "content": assistant_reply}
    ]

def make_booking_sample():
    name = random.choice(PASSENGERS)
    age = random.randint(2, 90)  # Match PNR samples and tool validation.
    sched_id = random.randint(101, 899)
    available_seats = random.randint(0, 15)  # Intentionally allow low/zero seat scenarios
    requested_seats = random.randint(1, 5)
    pnr =  make_flight_pnr()
    mode ="FLIGHT"
    query=random.choice([
            f"Book {requested_seats} tickets at schedule ID {sched_id} for {name}, age {age}.",
            f"Please confirm {requested_seats} tickets on schedule {sched_id} under {name}, age {age}.",
            f"Reserve {requested_seats} seats on schedule {sched_id}. Passenger name is {name} and age is {age}."
        ])
    call_args=({
        "schedule_id":sched_id,
        "passenger_name":name,
        "passenger_age":age,
        "seats_required":requested_seats
    })
    if available_seats<requested_seats:
        tool_response={
            "success":False,
            "status":"FAILED",
            # Match the service even when only part of the group would fit.
            "message":"Not enough seats available.",
            "available_seats":available_seats,
            "seats_required":requested_seats
        }

        assistant_reply=(
            f"ticket could not be booked because there are not enough tickets available. "
            f"requested tickets- {requested_seats} "
            f"available tickets- {available_seats} "
        )

    else:
    
        travel_class= random.choice(["ECONOMY","BUSINESS"])
        fare=random.choice([3200.0, 4800.0, 6500.0, 9200.0])



        tool_response={
            "success":True,
            "pnr":pnr,
            "mode":mode,
            "passenger":name,
            "passenger_age":age,
            "total_fare":fare*requested_seats,
            "seats_required":requested_seats,
            "travel_class":travel_class,
            "status":"CONFIRMED"

        }

        assistant_reply=(
            # Report the actual seat count for group bookings.
            f"Booking confirmed for {requested_seats} seat{'s' if requested_seats != 1 else ''} with PNR {pnr} travelling by {mode}. "
            f"Passenger name- {name} and passenger age- {age}. "
            f"total fare- {fare*requested_seats}. "
            f"travel_class- {travel_class}. "
    )
    return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": query},
            {
                "role": "assistant",
                "content": f"<tool_call>\n{json.dumps({'name': 'book_ticket', 'arguments': call_args})}\n</tool_call>"
            },
            {"role": "tool", "name": "book_ticket", "content": json.dumps(tool_response)},
            {"role": "assistant", "content": assistant_reply}
        ]

def search_pnr_sample():
    is_found=random.random()>0.15
    pnr= make_flight_pnr()

    query=random.choice([
        f"Check status for PNR {pnr}.",
        f"What is the status of my booking {pnr}?",
        f"Can you track PNR {pnr}?",
        f"Show journey details for booking reference {pnr}."
    ])

    call_args={"pnr":pnr}

    if is_found:
        name=random.choice(PASSENGERS)
        age=random.randint(2,90)
        status = random.choice(["CONFIRMED", "CANCELLED"])
        origin_city, origin_air= random.choice(STATIONS)
        dest_opt = [s for s in STATIONS if s[0] != origin_city]
        dest_city, dest_air = random.choice(dest_opt)

        carrier = random.choice(list(AIRLINE_NAMES))  # Same list as search.
        identifier = f"{carrier}-{random.randint(100, 999)} ({(AIRLINE_NAMES.get(carrier,carrier))})"
        route = f"{origin_air} -> {dest_air}"

        departure = f"{sample_date()} 10:30"  # Keep the journey date current.
        refund_amount = 0.0
        # Simulate the refund stored at cancellation, including the zero-refund tier.
        if status == "CANCELLED":
            fare = random.choice([3200.0, 4800.0, 6500.0, 9200.0])
            refund_amount = round(fare * random.choice([0.90, 0.50, 0.25, 0.0]), 2)

        tool_response = {
            "success": True,
            "pnr": pnr,
            "status": status,
            "passenger": name,
            "age": age,
            "identifier": identifier,
            "route": route,
            "departure": departure,
            "refund_amount": refund_amount
        }

        if status == "CONFIRMED":
            assistant_reply = (
                f"Booking {pnr} is CONFIRMED for {name} (Age: {age}). "
                f"Route: {route} on {identifier}, departing at {departure}."
            )
        elif status == "CANCELLED":
            assistant_reply = (
                f"Booking {pnr} is CANCELLED for {name}. "
                f"Route: {route} on {identifier}. Refund: ₹{refund_amount:,.2f}."  # Use the recorded amount.
            )
    else:
        tool_response = {
            "success": False,
            "message": f"pnr-{pnr} not found"
        }
        assistant_reply = (
            f"No booking found for PNR {pnr}. Please check the reference number and try again."
        )

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": query},
        {
            "role": "assistant",
            "content": f"<tool_call>\n{json.dumps({'name': 'getpnr_status', 'arguments': call_args})}\n</tool_call>"
        },
        {"role": "tool", "name": "getpnr_status", "content": json.dumps(tool_response)},
        {"role": "assistant", "content": assistant_reply}
    ]

def cancel_sample():
    is_found=random.random()>0.15
    status=random.choice(["CONFIRMED","CANCELLED"])
    pnr= make_flight_pnr()
    query = random.choice([
        f"Cancel my booking with PNR {pnr}.",
        f"Please cancel ticket {pnr}.",
        f"I want to cancel my reservation {pnr}."
    ])

    call_args={"pnr":pnr}
    if is_found:
        if status=="CANCELLED":
            tool_response={
                "success":False,
                # Match the service response for a repeat cancellation.
                "message":"the booking has already been cancelled or it has failed"
            }
            assistant_reply=(
                f"your ticket with pnr-{pnr} has already been cancelled "
            )
        else:
            total_fare=random.choice([1500.0,2234.0,830.0,6000.1])
            hours_to_departure=random.choice([24,12,4,1])
            if hours_to_departure==24:
                refund_rate = 0.90
                policy_note = "Cancelled >= 24h prior: 90% refund."
            elif hours_to_departure==12:
                refund_rate = 0.50
                policy_note = "Cancelled between 12h-24h prior: 50% refund."
            elif hours_to_departure==4:
                refund_rate = 0.25
                policy_note ="Cancelled between 4h-12h prior: 25% refund."
            elif hours_to_departure==1:
                refund_rate=0
                policy_note="Cancelled < 4h: 0% refund."
            tool_response={
                "success": True,
                "pnr": pnr,
                "status": "CANCELLED",
                "hours_before_departure": round(hours_to_departure, 1),
                "refund_rate": f"{int(refund_rate * 100)}%",
                "refund_amount": round(refund_rate*total_fare,2),
                "policy": policy_note,
                # Successful cancellations must agree with the service and assistant reply.
                "message": "Booking cancelled successfully. Seat returned to inventory."
            }
            assistant_reply=(
                # The policy already contains the percentage. Format the amount as currency.
                f"Your ticket with PNR {pnr} has been cancelled. "
                f"{policy_note} Your refund is ₹{tool_response['refund_amount']:,.2f}."
                
            )
    else:
        tool_response = {
            "success": False,
            "message": f"there is no booking of this {pnr} found"
        }
        assistant_reply = (
            f"No booking found for PNR- {pnr}. Please check the reference number and try again."
        )

    return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": query},
            {
                "role": "assistant",
                "content": f"<tool_call>\n{json.dumps({'name': 'canceltickets', 'arguments': call_args})}\n</tool_call>"
            },
            {"role": "tool", "name": "canceltickets", "content": json.dumps(tool_response)},
            {"role": "assistant", "content": assistant_reply}
        ]

            










