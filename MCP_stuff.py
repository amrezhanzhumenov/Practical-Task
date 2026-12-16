
import asyncio
import os
import re
import threading
import time
from datetime import datetime
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "reservations_data")
FILE_PATH = os.path.join(DATA_DIR, "confirmed_reservations.txt")

SERVER_COMMAND = "npx"
SERVER_ARGS = ["-y", "@modelcontextprotocol/server-filesystem", DATA_DIR]

TIME_FORMAT = "%Y-%m-%d %H:%M"

NAME_PATTERN = re.compile(r"[^\W\d_]+(?:[ '-][^\W\d_]+)*")
PLATE_PATTERN = re.compile(r"[A-Z0-9]{5,10}")

file_lock = threading.Lock()


def validate_name(value, field_name):
    value = value.strip()

    if not value or len(value) > 40:
        raise ValueError(f"Invalid {field_name}.")

    if not NAME_PATTERN.fullmatch(value):
        raise ValueError(f"Invalid {field_name}.")

    return value


def validate_plate(value):
    value = re.sub(r"[\s-]", "", value).upper()

    if not PLATE_PATTERN.fullmatch(value) or not re.search(r"\d", value):
        raise ValueError("Invalid car number.")

    return value


def validate_time(value, field_name):
    try:
        date = datetime.strptime(value.strip(), TIME_FORMAT)
        return date.strftime(TIME_FORMAT)
    except ValueError:
        raise ValueError(f"Invalid {field_name}.")


def get_text(result):
    if isinstance(result, str):
        return result

    if isinstance(result, list):
        text = ""

        for item in result:
            if isinstance(item, dict):
                text += item.get("text", "")
            else:
                text += str(item)

        return text

    return str(result)


def get_error_message(error):
    while getattr(error, "exceptions", None):
        error = error.exceptions[0]

    return f"{type(error).__name__}: {error}"


async def append_reservation(prefix, line):
    os.makedirs(DATA_DIR, exist_ok=True)

    client = MultiServerMCPClient({
        "fs": {
            "transport": "stdio",
            "command": SERVER_COMMAND,
            "args": SERVER_ARGS
        }
    })

    async with client.session("fs") as session:
        available_tools = await load_mcp_tools(session)
        tools = {tool.name: tool for tool in available_tools}

        files = get_text(
            await tools["list_directory"].ainvoke({"path": DATA_DIR})
        )

        existing = ""

        if os.path.basename(FILE_PATH) in files:
            existing = get_text(
                await tools["read_text_file"].ainvoke({"path": FILE_PATH})
            )

            if existing.startswith(("ENOENT", "Access denied - path")):
                raise RuntimeError(existing)

        for saved_line in existing.splitlines():
            if saved_line.startswith(prefix):
                return "duplicate: already recorded"

        if existing and not existing.endswith("\n"):
            existing += "\n"

        new_content = existing + line + "\n"

        result = get_text(
            await tools["write_file"].ainvoke({
                "path": FILE_PATH,
                "content": new_content
            })
        )

        if not result.startswith("Successfully wrote"):
            raise RuntimeError(result)

        return "recorded"


def write_confirmed_reservation(row, attempts=3):
    try:
        first_name = validate_name(row["first_name"], "first name")
        last_name = validate_name(row["last_name"], "last name")
        car_number = validate_plate(row["car_number"])
        start_time = validate_time(row["start_time"], "start time")
        end_time = validate_time(row["end_time"], "end time")

        if end_time <= start_time:
            raise ValueError("The end must be after the start.")

    except ValueError as error:
        return False, str(error)

    name = f"{first_name} {last_name}"

    prefix = (f"{name} | {car_number} | {start_time} -> {end_time} | ")

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = prefix + timestamp

    last_error = ""

    for attempt in range(attempts):
        try:
            with file_lock:
                result = asyncio.run(
                    asyncio.wait_for(
                        append_reservation(prefix, line),
                        timeout=60
                    )
                )

            return True, result
        except Exception as error:
            last_error = get_error_message(error)
            time.sleep(1 + attempt)

    return False, last_error
