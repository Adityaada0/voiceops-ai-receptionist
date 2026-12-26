"""One appointment per service and start time in the sample salon."""
import os
import re
import sqlite3
from contextlib import closing
from datetime import date as Date, datetime, time as Time
from pathlib import Path

SCHEDULE = {
    "haircut": ["10:00 AM", "11:30 AM", "2:00 PM", "4:30 PM", "6:00 PM"],
    "facial": ["10:30 AM", "1:00 PM", "3:30 PM", "5:00 PM"],
    "hair color": ["11:00 AM", "2:30 PM"],
    "spa": ["10:00 AM", "3:00 PM", "5:30 PM"],
    "manicure": ["10:00 AM", "2:00 PM", "4:30 PM"],
    "pedicure": ["10:00 AM", "2:00 PM", "4:30 PM"],
    "beard": ["10:00 AM", "2:00 PM", "4:30 PM"],
}


def connect():
    path = os.getenv("VOICEOPS_DB") or Path(__file__).resolve().parents[1] / "voiceops.sqlite3"
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS appointments (
        id INTEGER PRIMARY KEY, name TEXT, date TEXT, time TEXT, service TEXT,
        phone TEXT, created_at TEXT, UNIQUE(date, service, time))""")
    return db


def service_key(value):
    key = " ".join(value.lower().replace("_", " ").split())
    return {"hair spa": "spa", "hair colour": "hair color", "beard trim": "beard"}.get(key, key)


def parse_clock(value):
    match = re.fullmatch(r"(0?[1-9]|1[0-2])(?::([0-5]\d))?\s*([ap])m", value.strip(), re.I)
    if not match:
        return None
    hour, minute, period = match.groups()
    return Time(int(hour) % 12 + (12 if period.lower() == "p" else 0), int(minute or 0))


def check_availability(date: str, service: str = "haircut"):
    key = service_key(service)
    result = {"date": date, "service": key, "available_slots": []}
    now = datetime.now()
    try:
        day = Date.fromisoformat(date)
        if day.isoformat() != date:
            raise ValueError
    except ValueError:
        return dict(result, message="Please use a valid date in YYYY-MM-DD format.")
    if day < now.date():
        return dict(result, message="That date has passed. Please choose a future date.")
    if day.weekday() == 6:
        return dict(result, message="We're closed on Sundays. Please choose Monday to Saturday.")
    if key not in SCHEDULE:
        return dict(result, message="Please choose a service: " + ", ".join(SCHEDULE))
    with closing(connect()) as db:
        taken = {row[0] for row in db.execute(
            "SELECT time FROM appointments WHERE date=? AND service=?", (date, key))}
    slots = [slot for slot in SCHEDULE[key] if slot not in taken
             and datetime.combine(day, parse_clock(slot)) > now]
    message = (f"Available for {key} on {date}: {', '.join(slots)}. Which time works for you?"
               if slots else f"No more {key} slots on {date}. Please choose another day.")
    return dict(result, available_slots=slots, message=message)


def record(row):
    return dict(dict(row), id=f"APT-{row['id']:04d}", status="confirmed")


def book_appointment(name: str, date: str, time: str, service: str, phone: str = ""):
    options = check_availability(date, service)
    service = options["service"]
    clock = parse_clock(time)
    slot = next((s for s in options["available_slots"] if parse_clock(s) == clock), None)
    if not slot:
        return dict(options, success=False, message="Not booked. " + options["message"])
    with closing(connect()) as db, db:
        cursor = db.execute("""INSERT INTO appointments(name,date,time,service,phone,created_at)
            VALUES(?,?,?,?,?,?) ON CONFLICT(date,service,time) DO NOTHING""",
                            (name, date, slot, service, phone, datetime.now().isoformat()))
        if not cursor.rowcount:
            return {"success": False, "message": "That slot was just taken. Please check availability again."}
        item = record(db.execute("SELECT * FROM appointments WHERE id=?", (cursor.lastrowid,)).fetchone())
    return {"success": True, "appointment_id": item["id"], "details": item,
            "message": f"Booked {service} for {name} on {date} at {slot}. Confirmation ID: {item['id']}"}


def get_booked_appointments():
    with closing(connect()) as db:
        return [record(row) for row in db.execute("SELECT * FROM appointments ORDER BY id")]
