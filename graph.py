import time
from typing import TypedDict, Optional, Dict, Any
import requests
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver
from guardrails import apply_input_guard, BLOCK_MESSAGE
from MCP_stuff import write_confirmed_reservation
from parking_dude import (
    ADMIN_URL,
    WANTS_TO_RESERVE,
    new_flow,
    start_reservation,
    handle_reservation,
    answer,
    check_updates,
    save_reservation,
    set_status,
    send_to_admin,
)


class GraphState(TypedDict):
    user_input: str
    reply: str
    flow: Dict[str, Any]
    pending_rid: Optional[int]
    reservation_data: Optional[Dict[str, Any]]
    decision: Optional[str]
    record_result: Optional[str]


def user_node(state: GraphState):
    flow = dict(state.get("flow") or new_flow())
    flow["data"] = dict(flow.get("data") or {})
    text = state["user_input"]

    updates = check_updates()
    verdict, clean = apply_input_guard(text)

    if verdict == "block":
        reply = BLOCK_MESSAGE
    elif flow.get("confirming") and text.strip().lower() in {"yes", "y", "confirm", "ok", "sure"}:
        rid = save_reservation(flow["data"])
        res_data = dict(flow["data"])
        flow = new_flow()
        reply = f"Reservation #{rid} saved and sent to the administrator for review."
        out = f"{updates}\n\n{reply}" if updates else reply
        return {
            "reply": out,
            "flow": flow,
            "pending_rid": rid,
            "reservation_data": res_data,
            "decision": None,
            "record_result": None,
        }
    elif flow.get("active"):
        reply = handle_reservation(text, flow)
    elif WANTS_TO_RESERVE.search(clean):
        reply = start_reservation(flow)
    else:
        reply = answer(clean)["answer"]

    final_reply = f"{updates}\n\n{reply}" if updates else reply
    return {
        "reply": final_reply,
        "flow": flow,
        "pending_rid": None,
    }


def route_after_user(state: GraphState):
    if state.get("pending_rid") is not None:
        return "admin_node"
    return END


def admin_node(state: GraphState):
    rid = state["pending_rid"]
    data = state.get("reservation_data") or {}

    sent = send_to_admin(rid, data)
    if not sent:
        return {
            "decision": None,
            "reply": state["reply"] + "\n(Could not reach admin server; stays pending.)",
        }

    deadline = time.time() + 120
    while time.time() < deadline:
        try:
            r = requests.get(f"{ADMIN_URL}/requests/{rid}", timeout=5).json()
            status = r.get("status")
            if status in ("approved", "rejected"):
                set_status(rid, status)
                msg = r.get("user_message") or f"Reservation #{rid} was {status}."
                return {
                    "decision": status,
                    "reply": state["reply"] + f"\nAdmin update: {msg}",
                }
        except requests.RequestException:
            pass
        time.sleep(2)

    return {
        "decision": None,
        "reply": state["reply"] + f"\nReservation #{rid} is still pending admin review.",
    }


def route_after_admin(state: GraphState):
    if state.get("decision") == "approved":
        return "record_node"
    return END


def record_node(state: GraphState):
    row = {
        "reservation_id": state["pending_rid"],
        **(state.get("reservation_data") or {}),
    }
    ok, msg = write_confirmed_reservation(row)
    status_line = f"MCP record: {'recorded' if ok else 'failed'} ({msg})"
    return {
        "record_result": status_line,
        "reply": state["reply"] + f"\n{status_line}",
        "pending_rid": None,
    }


def build_workflow():
    graph = StateGraph(GraphState)
    graph.add_node("user_node", user_node)
    graph.add_node("admin_node", admin_node)
    graph.add_node("record_node", record_node)

    graph.add_edge(START, "user_node")
    graph.add_conditional_edges("user_node", route_after_user, {
        "admin_node": "admin_node",
        END: END,
    })
    graph.add_conditional_edges("admin_node", route_after_admin, {
        "record_node": "record_node",
        END: END,
    })
    graph.add_edge("record_node", END)

    return graph.compile(checkpointer=MemorySaver())