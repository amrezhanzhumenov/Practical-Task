import os
import sqlite3
from contextlib import contextmanager
from fastapi import FastAPI, HTTPException
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from langchain_ollama import ChatOllama
from langchain_core.messages import SystemMessage, HumanMessage

from MCP_stuff import write_confirmed_reservation

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),"sql_db", "parking.db")
app = FastAPI(title="Parking Admin Agent")
llm = ChatOllama(model="qwen2.5:7b", temperature=0)
@contextmanager
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()

def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    with db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS reservations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                first_name TEXT NOT NULL,
                last_name TEXT NOT NULL,
                car_number TEXT NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL,
                admin_note TEXT
            )
        """)
        try:
            conn.execute("ALTER TABLE reservations ADD COLUMN admin_note TEXT")
        except sqlite3.OperationalError:
            pass


init_db()
def to_api(row):
    d = dict(row)
    d["reservation_id"] = d["id"]
    d["user_message"] = d.get("admin_note") or ""
    return d


def get_row(conn, reservation_id):
    return conn.execute("SELECT * FROM reservations WHERE id=?",(reservation_id,)).fetchone()

def ask_llm(system, human, fallback):
    return llm.invoke([SystemMessage(content=system), HumanMessage(content=human)]).content.strip()

def describe(r):
    return (f"Reservation #{r['reservation_id']}: {r['first_name']} "
            f"{r['last_name']}, plate {r['car_number']}, "
            f"from {r['start_time']} to {r['end_time']}")


class NewRequest(BaseModel):
    reservation_id: int
    first_name: str
    last_name: str
    car_number: str
    start_time: str
    end_time: str

class Decision(BaseModel):
    approve: bool
    reason: str = ""


@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse("/docs")

@app.post("/requests")
def create_request(req: NewRequest):
    data = req.model_dump()
    data["admin_message"] = ask_llm(
        "You help a parking administrator. Write a short, polite message "
        "(maximum of 3 sentences) asking them to approve or reject this reservation. "
        "Use only the details given. Do not invent anything.",
        describe(data),
        fallback=f"New request. {describe(data)}. Please approve or reject.",
    )
    print(f"\n[NEW] {data['admin_message']}\n")
    return data


@app.get("/requests/pending")
def list_pending():
    with db() as conn:
        rows = conn.execute("SELECT * FROM reservations WHERE status='pending' ORDER BY id").fetchall()
    return [to_api(r) for r in rows]


@app.post("/requests/{reservation_id}/decision")
def decide(reservation_id: int, decision: Decision):
    with db() as conn:
        r = get_row(conn, reservation_id)
    if r is None:
        raise HTTPException(404, "No such request")
    if r["status"] != "pending":
        raise HTTPException(409, "Already decided")

    new_status = "approved" if decision.approve else "rejected"
    user_message = ask_llm(
        "Write a friendly 1-2 sentence message to a parking customer about "
        "their reservation. Use only the facts given. Do not invent anything.",
        f"Customer: {r['first_name']}. Reservation #{reservation_id} was "
        f"{new_status}. Reason from administrator: "
        f"{decision.reason or 'none given'}.",
        fallback=f"Your reservation #{reservation_id} was {new_status}. " f"{decision.reason}".strip(),
    )
    with db() as conn:
        conn.execute(
            "UPDATE reservations SET status=?, admin_note=? WHERE id=?",
            (new_status, user_message, reservation_id),
        )
        result = to_api(get_row(conn, reservation_id))

    if decision.approve:
        ok, msg = write_confirmed_reservation(result)
        result["file_written"] = ok
        result["file_message"] = msg
    return result


@app.get("/requests/{reservation_id}")
def get_request(reservation_id: int):
    with db() as conn:
        r = get_row(conn, reservation_id)
    if r is None:
        raise HTTPException(404, "No such request")
    return to_api(r)