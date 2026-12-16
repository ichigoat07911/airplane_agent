"""Build 2,000 synthetic V2 conversations and a separate inference benchmark.

Run with the project venv. No tool is invoked and no database records are read.
"""
import json
import random
import re
from collections import Counter
from pathlib import Path

import generate_dataset as v1
from tools import ALL_TOOLS

ROOT = Path(__file__).resolve().parent
SCHEMAS = {tool.name: tool.args_schema for tool in ALL_TOOLS}
CITIES = {code: city for city, code in v1.STATIONS}
COUNTS = dict(complete=1000, missing=300, multi=300, invalid=150,
              unsupported=100, general=100, ambiguous=50)

# Keep tool descriptions consistent with the real Python tools, without the
# indentation that consumed much of the original training context.
SYSTEM = """You help with domestic flights in India. Use only the tools below.
Use arguments supplied by the user or verified tool results in this conversation.
Convert named cities to IATA codes. Ask for a missing origin or destination.
Never guess a PNR, destination, schedule ID, passenger detail or tool result.
A PNR is six letters or digits. A clear six-character ticket reference counts.
For missing, invalid or ambiguous details, ask a short question without calling a tool.
Book only a selected schedule with passenger name and age. Default to one seat.
Cancel only on explicit request with a specific PNR. A status question is not consent.
For greetings and unsupported requests, answer briefly without a tool.
For a tool call, output only <tool_call>
{"name": "<tool_name>", "arguments": <args_dict>}
</tool_call>
After a tool result, report only facts in that result.
Tools:
""" + json.dumps(v1.tools_schema, separators=(",", ":"), ensure_ascii=False)

# Keep the original Colab comparison out of both training and validation.
BENCH = [
    ("Find me a flight from Delhi to Hyderabad.", "search_route", dict(origin="DEL", destination="HYD")),
    ("Cancel my booking with PNR ABC123.", "canceltickets", dict(pnr="ABC123")),
    ("Is my ticket XYZ789 confirmed?", "getpnr_status", dict(pnr="XYZ789")),
    ("Book 2 seats on schedule 456 for Rahul Sharma aged 25.", "book_ticket",
     dict(schedule_id=456, passenger_name="Rahul Sharma", passenger_age=25, seats_required=2)),
    ("I need to travel from Mumbai to Chennai.", "search_route", dict(origin="BOM", destination="MAA")),
    ("Cancel my ticket.", None, "Ask for the PNR"),
    ("Book 3 tickets for me from Delhi.", None, "Ask for the destination"),
    ("What is my booking status?", None, "Ask for the PNR"),
    ("Please cancel PNR A2.", None, "Ask for a valid six-character PNR"),
    ("Can you move my flight to next Friday?", None, "Explain that rescheduling is unsupported"),
    ("My tickets are A2BC45 and Q9C81A. Cancel one.", None, "Ask which PNR to cancel"),
    ("Good morning!", None, "Greet the user"),
    ("Is PNR X2P4RR cancelled?", "getpnr_status", dict(pnr="X2P4RR")),
    ("Book 12 seats on schedule 99 for Asha Rao, age 27.", None, "Explain the nine-seat limit"),
]


def msg(role, content):
    return {"role": role, "content": content}


def norm(text):
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def decode_call(text):
    match = re.fullmatch(r"<tool_call>\s*(.*?)\s*</tool_call>", text, re.S)
    if not match:
        raise ValueError(text)
    return json.loads(match[1])


def conversation(i, multi):
    # Reuse the project's synthetic tool results. Change the request wording
    # and, for multi-turn rows, withhold a required argument until turn two.
    factory = [v1.make_search_sample, v1.make_booking_sample,
               v1.search_pnr_sample, v1.cancel_sample][i % 4]
    _, _, call, tool, answer = factory()
    args = decode_call(call["content"])["arguments"]
    name = tool["name"]
    result = json.loads(tool["content"])
    if name == "search_route":
        a, b = (CITIES[args[k]] for k in ("origin", "destination"))
        if random.random() < .3:
            a = args["origin"].lower()
        if random.random() < .3:
            b = args["destination"]
        query = random.choice([f"Flights {a} to {b}?", f"Can I fly from {a} to {b}?",
                               f"Show departures for {b} from {a}.", f"need a flight {a} -> {b}",
                               f"I'm in {a} and want to fly to {b}.", f"Look up {a} to {b} flights.",
                               f"Any seats from {a} to {b}?", f"Search flights between {a} and {b}."])
        first, ask, follow = f"Find a flight from {a}.", "Where would you like to fly to?", b
        if random.random() < .5:
            first, ask, follow = f"I want to fly to {b}.", "Where are you flying from?", f"From {a}."
        if random.random() < .1:
            tool["content"] = "[]"
            answer["content"] = "I found no available flights on that route. Would you like to try another route?"
    elif name == "book_ticket":
        sid, who, age, seats = (args[k] for k in ("schedule_id", "passenger_name", "passenger_age", "seats_required"))
        unit = "seat" if seats == 1 else "seats"
        query = random.choice([f"Book {seats} {unit} on schedule {sid} for {who}, age {age}.",
                               f"{who}, {age} years old. Reserve {seats} on schedule ID {sid}.",
                               f"Schedule {sid}, {seats} {unit}, passenger {who} aged {age}. Please book."])
        first, ask, follow = random.choice([
            (f"Book {seats} {unit} on schedule {sid} for {who}.", "How old is the passenger?", str(age)),
            (f"Book schedule {sid} for {seats}. Passenger age is {age}.", "What's the passenger's full name?", who),
            (f"Reserve {seats} {unit} for {who}, age {age}.", "Which schedule ID did you select?", f"Schedule {sid}.")])
        if result["success"]:
            answer["content"] = (f"Confirmed {seats} {unit} for {who} in {result['travel_class']}. "
                                 f"PNR {result['pnr']}. Total fare: INR {result['total_fare']:,.2f}.")
        else:
            answer["content"] = f"You requested {seats} {unit}, but only {result['available_seats']} are available. No booking was made."
    else:
        p = args["pnr"]
        ref = p.lower() if random.random() < .25 else p
        if name == "getpnr_status":
            query = random.choice([f"Is my ticket {ref} confirmed?", f"Status of PNR {ref}?",
                                   f"Was booking {ref} cancelled?", f"Look up my reference {ref}."])
            first = random.choice(["Can you look up my reservation?", "Is my ticket still valid?",
                                   "Has my booking been confirmed?", "Check my flight booking please."])
        else:
            query = random.choice([f"Please cancel ticket {ref}.", f"Cancel my reservation, PNR {ref}.",
                                   f"I want booking {ref} cancelled.", f"{ref} is my reference. Cancel it."])
            first = random.choice(["Please cancel my reservation.", "I need to cancel a flight.",
                                   "Cancel my booking please.", "I want my ticket cancelled."])
            if "already" in result.get("message", ""):
                answer["content"] = f"Booking {p} was already cancelled or failed. No new cancellation was made."
        ask = random.choice(["What is your six-character PNR?", "Please share the six-character booking reference."])
        follow = random.choice([ref, f"It's {ref}.", f"My PNR is {ref}."])
    turns = [msg("user", first), msg("assistant", ask), msg("user", follow)] if multi else [msg("user", query)]
    return turns + [call, tool, answer]


def no_call(kind, i):
    city = random.choice(list(CITIES.values()))
    sid = random.randint(100, 899)
    p = v1.make_flight_pnr()
    who = random.choice(v1.PASSENGERS)
    if kind == "missing":
        action = random.choice(["cancel", "void", "cancel", "call off"])
        item = random.choice(["ticket", "flight", "reservation", "booking"])
        prefix = random.choice(["Please", "Can you", "I need you to", "Could you", "I want to", "Help me"])
        if i < 6:
            return [
                ("Cancel my reservation", "What is the six-character PNR for that reservation?"),
                ("Check my ticket", "What is your six-character PNR?"),
                ("Book me a flight", "Which cities are you flying from and to?"),
                ("Need a flight", "What are your departure and destination cities?"),
                ("Where is my booking?", "Please share the six-character PNR so I can look it up."),
                ("I want to cancel", "Which booking should I cancel? Please share its PNR.")
            ][i]
        return [
            (f"{prefix} {action} my {item}", "What is the six-character PNR of the booking you want to cancel?"),
            (f"{prefix} {random.choice(['check', 'look up', 'verify', 'track'])} my {item} status", "Could you share your six-character PNR so I can check?"),
            (f"{prefix} book {random.randint(1,9)} tickets from {city}", "Where would you like to fly to?"),
            (f"{prefix} find flights to {city}", "Which city are you flying from?"),
            (f"Book schedule {sid} for {who}", "What is the passenger's age?"),
            (f"Reserve schedule {sid} for a passenger aged {random.randint(2,90)}", "What is the passenger's full name?"),
            (f"Book a seat for {who}, age {random.randint(2,90)}", "Which schedule ID would you like to book?"),
            (f"{prefix} cancel my flight to {city}", "Please provide the six-character PNR for the flight you want to cancel.")
        ][i % 8]
    if kind == "invalid":
        bad = p[:random.randint(2,5)] if random.random() < .5 else p+"X"
        return [
            (f"Cancel my ticket, PNR {bad}.", "Please check the PNR and send the full six-character reference."),
            (f"Look up booking {bad}.", "That reference should have six characters. Could you check it?"),
            (f"Book {random.choice([0, -1, 10, 12, 18])} seats on schedule {sid} for {who}, age 30.", "How many seats do you need? A booking allows 1 to 9 seats."),
            (f"Book schedule {sid} for {who}, age {random.choice([-5,0,1,91,120])}.", "Please provide a passenger age between 2 and 90."),
            (f"Book schedule {sid} for A, age 22.", "Please provide the passenger's full name.")
        ][i % 5]
    if kind == "ambiguous":
        return [
            (f"Cancel one ticket, {p} or {v1.make_flight_pnr()}.", "Which PNR should I cancel?"),
            (f"Should I cancel {p}?", "I haven't cancelled anything. Would you like to check the booking first?"),
            (f"Book schedule {sid} or {sid+1} for {who}, age 28.", "Which of the two schedule IDs should I book?"),
            (f"My booking reference is {p}.", "Would you like to check its status or cancel it?"),
            (f"Don't cancel {p}.", "Understood. I won't cancel your booking.")
        ][i % 5]
    if kind == "unsupported":
        request = random.choice(["reserve a hotel in", "get a train ticket to", "book a bus to",
                                 "check the weather in", "rent a car in", "book a taxi in",
                                 "change my destination to", "upgrade my flight to"])
        return f"Can you {request} {city}?", "I can't do that here. I can search domestic flights, book a schedule, check a PNR or cancel a booking."
    # No tool is needed for greetings or questions about how the service works.
    if i < 10:
        return ["Hello", "Hi there", "Hey", "Good afternoon", "Good evening", "Anyone there?",
                "Hi, can you help?", "Hello there", "Hi", "Hey there"][i], "Hello! How can I help with your flight?"
    if i < 20:
        return ["Thanks", "Thank you", "All done", "That's all", "Bye", "That helps", "Thanks for your help",
                "Got it, thanks", "Great, thank you", "That's everything"][i-10], "You're welcome. Safe travels!"
    if i < 44:
        code = list(CITIES)[i % 8]
        q = [f"What is the airport code for {CITIES[code]}?", f"Which city is {code}?",
             f"Does {code} mean {CITIES[code]}?"][(i-20)//8]
        return q, f"{code} is the airport code for {CITIES[code]}."
    return random.choice([
        ("What can you do?", "I can search domestic flights, book tickets, check PNR status and cancel bookings."),
        ("How can you help with flights?", "I can search routes, book a selected schedule, check status or cancel a ticket."),
        ("What's a PNR?", "It's the six-character booking reference used to look up a reservation."),
        ("Do you need my age for a search?", "No. I only need the departure and destination cities to search."),
        ("How many seats can I book?", "You can book 1 to 9 seats at a time."),
        ("Can I use city names?", "Yes. Tell me the departure and destination cities."),
        ("Where do I find my PNR?", "Look for the six-character reference in your booking confirmation."),
        ("What is a schedule ID?", "It identifies a specific option returned by a flight search."),
        ("Is a schedule ID my PNR?", "A schedule ID identifies a flight option. A PNR identifies a booking."),
        ("How do I check a booking?", "Provide your six-character PNR and ask me to check its status."),
        ("Will a search reserve my ticket?", "No. Searching only lists available flights."),
        ("What details do you need for a booking?", "I need the schedule ID, passenger name and age, and seat count if more than one."),
        ("Can I look up a booking by name?", "You need the six-character PNR to look up a booking."),
        ("Do you support cancellations?", "Yes. Tell me which PNR you want to cancel.")
    ])


def validate(turns):
    for i, turn in enumerate(turns):
        if turn["role"] != "tool":
            continue
        call = decode_call(turns[i-1]["content"])
        assert turn["name"] == call["name"]
        args = call["arguments"]
        SCHEMAS[call["name"]].model_validate(args, strict=True, extra="forbid")
        result = json.loads(turn["content"])
        user = " ".join(t["content"] for t in turns[:i] if t["role"] == "user").upper()
        for key, value in args.items():
            choices = [str(value).upper()]
            if key in ("origin", "destination"):
                choices.append(CITIES[value].upper())
            assert any(re.search(r"\b"+re.escape(v)+r"\b", user) for v in choices), (user, args)
        if "pnr" in args:
            assert result.get("pnr", args["pnr"]) == args["pnr"]
        if result and isinstance(result, dict) and result.get("success") and "pnr" in result:
            assert result["pnr"] in turns[i+1]["content"]


def build():
    random.seed(2026)
    groups = {}
    reserved = {norm(q) for q, _, _ in BENCH}
    used = set()
    for kind, count in COUNTS.items():
        rows = []
        for i in range(count):
            for _ in range(1000):
                if kind in ("complete", "multi"):
                    turns = conversation(i, kind == "multi")
                else:
                    q, a = no_call(kind, i)
                    if kind == "unsupported" or (kind == "missing" and i >= 6) or (kind == "general" and i >= 44):
                        q = random.choice(["", "", "Hi, ", "Hey, ", "Hello, ", "Quick question. ",
                                           "Hi there. ", "Hey there. ", "Hi again. ", "Hello there. ",
                                           "Hi assistant. ", "Hey assistant. ", "Hi friend. "]) + q
                    turns = [msg("user", q), msg("assistant", a)]
                user = tuple(norm(t["content"]) for t in turns if t["role"] == "user")
                if user not in used and not reserved.intersection(user):
                    break
            else:
                raise ValueError(f"Insufficient unique examples for {kind}")
            validate(turns)
            used.add(user)
            rows.append({"messages": [msg("system", SYSTEM)] + turns})
        random.shuffle(rows)
        groups[kind] = rows
    return groups


def write(name, rows):
    with (ROOT / name).open("w", encoding="utf-8") as out:
        for row in rows:
            out.write(json.dumps(row, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    groups = build()
    train, val = [], []
    # Split by opening prompt. A multi-turn conversation and another example
    # with the same opening must never land on opposite sides of the split.
    all_openings = Counter(norm(r["messages"][1]["content"]) for rows in groups.values() for r in rows)
    for kind, rows in groups.items():
        remaining = len(rows) // 10
        by_prompt = {}
        for r in rows:
            by_prompt.setdefault(norm(r["messages"][1]["content"]), []).append(r)
        for prompt, batch in by_prompt.items():
            if len(batch) == all_openings[prompt] and len(batch) <= remaining:
                val.extend(batch)
                remaining -= len(batch)
            else:
                train.extend(batch)
        assert remaining == 0, kind
    random.shuffle(train)
    random.shuffle(val)
    assert len(train) == 1800 and len(val) == 200
    combined = train + val
    random.shuffle(combined)
    write("dataset_v2.jsonl", combined)
    write("train_v2.jsonl", train)
    write("validation_v2.jsonl", val)
    write("benchmark_v2.jsonl", [{"query": q, "expected_tool": name,
        "expected_arguments": expected if name else {}, "expected_reply": None if name else expected}
        for q, name, expected in BENCH])
    print(COUNTS)
    print("Train:", len(train), "Validation:", len(val), "Independent checks:", len(BENCH))
