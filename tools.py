from pydantic import Field, BaseModel, StringConstraints
from typing import Annotated
import json
from langchain_core.tools import tool

from services import search_routes,book_tickets,cancel_tickets,pnr_status,MAX_SEATS  # Share the service limit.

class Searchroutesinput(BaseModel):
    origin: str=Field(
        ...,
        pattern=r"^[A-Za-z]{3}$", min_length=3, max_length=3,  # Validate IATA codes before uppercasing.
        description="3-letter uppercase IATA code of the departure airport (e.g., 'DEL', 'BLR')."
    )
    destination: str=Field(
        ...,
        pattern=r"^[A-Za-z]{3}$", min_length=3, max_length=3,  # Validate IATA codes before uppercasing.
        description="3-letter uppercase IATA code of the arrival airport (e.g., 'DEL', 'TRV')."
    )

class BookticketsInput(BaseModel):
    schedule_id:int=Field(
            ...,
            description="The integer database ID of the selected schedule from search results."
        )
    # Trim before checking length so spaces cannot pass validation and become an empty name.
    passenger_name: Annotated[str, StringConstraints(strip_whitespace=True)] = Field(
            ...,
            min_length=2,
            max_length=100,
            description="Full name of the passenger."
        )
    passenger_age:int=Field(
        ...,
        ge=2,
        le=90,
        description="Age of the person (must be at between 2 and 90)."
    )
    seats_required:int=Field(
        default=1,
        ge=1,
        le=MAX_SEATS,  # Reject oversized groups before querying the database.
        description=f"Number of seats to reserve (1 to {MAX_SEATS})."
    )

class getpnrInput(BaseModel):
    pnr:str=Field(
        ...,
        min_length=6,
        max_length=6,
        description="The unique 6 character booking reference string (e.g., 'T4F8A1')."

        )

class cancelticketInput(BaseModel):
    pnr:str=Field(
        ...,
        min_length=6,
        max_length=6,
        description="The unique 6 character booking reference string (e.g., 'T4F8A1')."
        )

@tool(args_schema=Searchroutesinput)
def search_route(origin:str,destination:str):
    """Search available flights between origin and destination codes. Returns schedule IDs, times, fares, and available seats."""
    result=search_routes(origin=origin.upper(),destination=destination.upper())
    return json.dumps(result,default=str)

@tool(args_schema=BookticketsInput)
def book_ticket(schedule_id:int,passenger_name:str,passenger_age:int,seats_required: int=1):
    """Book a confirmed seat on a schedule ID for a named passenger. Decrements inventory and outputs a confirmed PNR."""
    result=book_tickets(schedule_id=schedule_id,passenger_name=passenger_name,passenger_age=passenger_age,seats_required=seats_required)
    return json.dumps(result,default=str)

    
@tool(args_schema=getpnrInput)
def getpnr_status(pnr:str):
    """Retrieve journey timings, passenger details, route, and current status for an existing PNR."""
    result=pnr_status(pnr=pnr.strip().upper())
    return json.dumps(result,default=str)

@tool(args_schema=cancelticketInput)
def canceltickets(pnr:str):
    """Cancel an active booking using its PNR, restore seat inventory, and calculate tiered refund."""
    result = cancel_tickets(pnr=pnr.strip().upper())
    return json.dumps(result, default=str)

ALL_TOOLS = [search_route, book_ticket, getpnr_status, canceltickets]
for t in ALL_TOOLS:
    t.handle_validation_error = True
