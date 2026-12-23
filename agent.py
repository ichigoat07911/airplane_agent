import json
import re
from pydantic import ValidationError
from tools import search_route, book_ticket, canceltickets, getpnr_status
from llm import INPUT_BUDGET, LLMError, estimate_tokens, inference, system_prompt, trim_messages
def parse_tool_call(response):
    match=re.search(
        r"<tool_call>(.*?)</tool_call>",
        response,
        re.DOTALL
    )
    if match is None:
        return None
    try:
     
        return json.loads(match.group(1)) 
    except json.JSONDecodeError:
        return None
TOOL_REGISTRY={
        "search_route":search_route,
        "book_ticket":book_ticket,
        "getpnr_status":getpnr_status,
        "canceltickets":canceltickets
    }
CONFIRMATION_TOOLS = {"book_ticket", "canceltickets"}

def read_function(data):
    if not isinstance(data,dict):
        return None
    name=data.get("name")
    if not isinstance(name,str):
        return None
    tool = TOOL_REGISTRY.get(name)
    if tool is None:
         return None
    arg=data.get("arguments")
    if not isinstance(arg,dict):
        return None
    if name in CONFIRMATION_TOOLS:
        return "Confirmation required"
    result = tool.invoke(arg)
    return result

def limit_search_results(tool_result, messages,offset=0):
    try:
        flights = json.loads(tool_result)
    except json.JSONDecodeError as exc:
        raise LLMError("The flight search returned invalid JSON.") from exc
    if not isinstance(flights, list):
        return tool_result

    total = len(flights)
    remaining=total-offset
    best_page = None
    for count in range(1 if remaining else 0, remaining + 1):
        page = json.dumps({
            "total_results": total,
            "showing": count,
            "has_more": count < remaining,
            "flights": flights[offset:offset+count],
        }, separators=(",", ":"))
        tool_message = {"role": "tool", "name": "search_route", "content": page}

        prompt = trim_messages(messages + [tool_message])
        if estimate_tokens(prompt) > INPUT_BUDGET:
            break
        best_page = page

    if best_page is None:
        raise LLMError("The search results exceed the context window. Please shorten your request.")
    return best_page


def run_agent(query, state):
    """Keep the conversation consistent if either inference call fails."""
    messages = state["messages"]
    turn_start = len(messages)
    try:
        return _run_turn(query, state)
    except LLMError:
        # Only undo messages appended this turn. Never retry a tool automatically.
        del messages[turn_start:]
        raise


def _run_turn(query, state):

    state["messages"].append({"role": "user", "content": query})
    # Resolve the user's decision before asking the model for another action.
    if state.get("pending_action") is not None:
            return handle_confirmation(query, state)

    if query.strip().lower() in ("show more", "show me more", "next"):
        return show_more(state)
    
    

    result1=inference(state["messages"])
    parsedresult=parse_tool_call(result1)
    if not isinstance(parsedresult,dict):
        return result1
    
    tool_result=read_function(parsedresult)
    if tool_result is None:
        return "Unable to execute the requested tool."
    if tool_result == "Confirmation required":
        name = parsedresult["name"]
        # Validate before showing the prompt, including the default seat count.
        try:
            schema = TOOL_REGISTRY[name].args_schema
            args = schema.model_validate(parsedresult["arguments"]).model_dump()
        except ValidationError:
            return "Invalid booking or cancellation details. Please check your request."

        if name == "canceltickets":
            summary = f"Cancel booking {args['pnr']}?"
        else:
            summary = (f"Book {args['seats_required']} seat(s) on schedule "
                       f"{args['schedule_id']} for {args['passenger_name']} "
                       f"(age {args['passenger_age']})?")
        state["pending_action"] = {"name": name, "arguments": args}
        return f"{summary} Reply yes or no."

    
    state["messages"].append({"role": "assistant", "content": result1})
    if parsedresult.get("name")=="search_route":
        state["search_results"]=json.loads(tool_result)
        state["offset"] = 0
        state["search_tool_call"]=result1
        tool_result=limit_search_results(tool_result,state["messages"],state["offset"])



    state["messages"].append({
        "role": "tool",
        "name": parsedresult.get("name"),
        "content": tool_result
    })
    final_response = inference(state["messages"])
    if parsedresult.get("name")=="search_route":
        page = json.loads(tool_result)
        state["offset"] += page["showing"]
    return final_response

def show_more(state):
    flights=state.get("search_results")
    offset=state.get("offset",0)
    if flights is None:
        return "Please search for flights first."

    if offset >= len(flights):
        return "There are no more flights to display."
    state["messages"].append({
    "role": "assistant",
    "content": state["search_tool_call"]
})
    page = limit_search_results(
    json.dumps(flights),
    state["messages"],
    offset
)
    state["messages"].append({"role": "tool", "name": "search_route", "content": page})
    result=inference(state["messages"])
    page = json.loads(page)
    state["offset"]=offset + page["showing"]
    return result






def handle_confirmation(query, state):
    """Resolve one pending booking or cancellation without another model call."""
    pending = state.get("pending_action")
    if pending is None:
        return "There is no action awaiting confirmation."

    reply = query.strip().lower()
    if reply in ("no", "n", "cancel"):
        state["pending_action"] = None
        return "Action cancelled."
    if reply not in ("yes", "y", "confirm"):
        return "Please reply yes to proceed or no to discard the pending action."

    # Consume the request before invoking it so a repeated yes cannot replay it.
    state["pending_action"] = None
    if not isinstance(pending, dict):
        return "Invalid pending action. Please start again."
    name = pending.get("name")
    args = pending.get("arguments")
    if not isinstance(name, str) or name not in CONFIRMATION_TOOLS or not isinstance(args, dict):
        return "Invalid pending action. Please start again."

    # Report the service outcome directly so the model cannot invent a PNR or refund.
    try:
        result = json.loads(TOOL_REGISTRY[name].invoke(args))
        if not result.get("success"):
            return result.get("message", "The action failed. Check your booking status.")
        if name == "book_ticket":
            return f"Booking confirmed. PNR {result['pnr']}. Total fare ₹{result['total_fare']}."
        return f"Booking {result['pnr']} cancelled. Refund ₹{result['refund_amount']}."
    except Exception:
        # A failure after a database commit does not mean it is safe to retry.
        return "Could not verify the outcome. Check your booking before retrying."
    

if __name__ == "__main__":
    state={
    "messages":[
        {"role": "system", "content": system_prompt}],
        "pending_action":None,
        "offset":0,
        "search_results": None,
        "search_tool_call": None
        }
    l1=[]
    while True:
        query = input("You: ").strip()
        if not query:
            continue
        if query.lower() in ("exit","quit"):
            break
        
        try:
            a=len(state["messages"])
            response = run_agent(query, state)
            l1.append(a)
        except LLMError as e:
            # Display the error locally and skip saving it as an assistant reply.
            print("Error:", e)
            continue
        state["messages"].append({"role":"assistant","content":response})
        if len(l1)>=4:
            idx=l1[-4]
            del state["messages"][1:idx]
            l1 = [i - (idx - 1) for i in l1[-4:]]
        else:
            idx=l1[0]

        print("Assistant:", response)

