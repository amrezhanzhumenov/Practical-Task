import os
import sys
import sqlite3
import requests
from langchain_ollama import ChatOllama
from langchain_core.tools import tool
from langchain.agents import create_agent
from langgraph.checkpoint.sqlite import SqliteSaver

ADMIN_URL = "http://127.0.0.1:8001"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CHECKPOINT_DB = os.path.join(BASE_DIR, "sql_db", "admin_checkpoints.db")


@tool
def list_pending() -> str:
    """List all reservation requests that are waiting for a decision."""
    rows = requests.get(f"{ADMIN_URL}/requests/pending", timeout=10).json()
    if not rows:
        return "There are no pending requests."
    return "\n".join(
        f"id={r['reservation_id']} | {r['first_name']} {r['last_name']} | "
        f"plate {r['car_number']} | {r['start_time']} -> {r['end_time']}"
        for r in rows
    )
@tool
def decide(reservation_id: int, approve: bool, reason: str = "") -> str:
    """Approve (approve=true) or reject (approve=false) a reservation by id.
    Only call this when the administrator explicitly asks for it."""
    try:
        resp = requests.post(
            f"{ADMIN_URL}/requests/{reservation_id}/decision",
            json={"approve": approve, "reason": reason},
            timeout=60,
        )
    except requests.RequestException:
        return "ERROR: the admin server is not reachable."
    if resp.status_code == 404:
        return f"ERROR: no request with id {reservation_id}."
    if resp.status_code == 409:
        return f"ERROR: request {reservation_id} was already decided."
    resp.raise_for_status()

    r = resp.json()
    msg = (f"({r['first_name']} {r['last_name']}) is now {r['status']}.")
    if approve:
        msg += (" Recorded in the file."
                if r.get("file_written")
                else f"file write failed ({r.get('file_message')}).")
    return msg


SYSTEM = (
    "You are an assistant for a parking administrator. "
    "Use list_pending to show requests waiting for a decision. "
    "Use decide ONLY when the administrator clearly asks to approve or "
    "reject a specific id. Never guess an id and never decide on your own. "
    "Report results exactly as the tools return them. Be brief."
)


def build_agent():
    os.makedirs(os.path.dirname(CHECKPOINT_DB), exist_ok=True)
    conn = sqlite3.connect(CHECKPOINT_DB, check_same_thread=False)
    checkpointer = SqliteSaver(conn)  #todo inmemorysaver
    return create_agent(
        model=ChatOllama(model="qwen2.5:7b", temperature=0),
        tools=[list_pending, decide],
        system_prompt=SYSTEM,
        checkpointer=checkpointer,
    )


def main():
    thread_id = sys.argv[1] if len(sys.argv) > 1 else "admin-main"
    config = {"configurable": {"thread_id": thread_id}}
    agent = build_agent()
    past = agent.get_state(config).values.get("messages", [])
    print(f"Admin chat | thread: {thread_id} " f"({'resuming, ' + str(len(past)) + ' messages' if past else 'new'})")
    print("Type 'exit' to quit.\n")

    while True:
        q = input("Admin: ").strip()
        if q.lower() == "exit":
            break
        if not q:
            continue
        result = agent.invoke(
            {"messages": [{"role": "user", "content": q}]},
            config=config,
        )
        print(f"\nAssistant: {result['messages'][-1].content}\n")


if __name__ == "__main__":
    main()