"""
Calendar Tool - Mock + Real Google Calendar integration
"""
from datetime import datetime, timedelta
import random
import os

MOCK_MODE = os.getenv("MOCK_MODE", "true").lower() == "true"

# Mock availability - in production, replace with Google Calendar API
MOCK_SLOTS = {
    "haircut": ["10:00 AM", "11:30 AM", "2:00 PM", "4:30 PM", "6:00 PM"],
    "facial": ["10:30 AM", "1:00 PM", "3:30 PM", "5:00 PM"],
    "hair_color": ["11:00 AM", "2:30 PM"],
    "spa": ["10:00 AM", "3:00 PM", "5:30 PM"],
    "default": ["10:00 AM", "2:00 PM", "4:30 PM"]
}

BOOKED_APPOINTMENTS = []

def check_availability(date: str, service: str = "haircut"):
    """
    Check available slots for a given date and service.
    Demo mode: always returns mock slots so Ava never loops "no slots".
    In production, calls Google Calendar API.
    """
    print(f"[TOOL] check_availability called: date={date}, service={service}")
    
    service_key = service.lower().replace(" ", "_")
    slots = MOCK_SLOTS.get(service_key, MOCK_SLOTS["default"])
    # For demo: always return 3 slots (deterministic, not random empty)
    # Hash date to pick stable subset so same date always shows same slots
    import hashlib
    h = int(hashlib.md5(date.encode()).hexdigest(), 16)
    available = [slots[(h + i) % len(slots)] for i in range(min(3, len(slots)))]
    return {
        "date": date,
        "service": service,
        "available_slots": sorted(available),
        "message": f"Available on {date}: {', '.join(sorted(available))}"
    }

def book_appointment(name: str, date: str, time: str, service: str, phone: str = ""):
    """
    Book an appointment. In production, creates Google Calendar event + sends SMS.
    """
    print(f"[TOOL] book_appointment called: {name} - {service} on {date} at {time}")
    
    appointment = {
        "id": f"APT-{len(BOOKED_APPOINTMENTS)+1:04d}",
        "name": name,
        "date": date,
        "time": time,
        "service": service,
        "phone": phone,
        "status": "confirmed",
        "created_at": datetime.now().isoformat()
    }
    BOOKED_APPOINTMENTS.append(appointment)
    
    if not MOCK_MODE:
        # TODO: Create Google Calendar event
        # TODO: Send confirmation SMS via Twilio
        pass
    
    return {
        "success": True,
        "appointment_id": appointment["id"],
        "message": f"Booked {service} for {name} on {date} at {time}. Confirmation ID: {appointment['id']}",
        "details": appointment
    }

def get_booked_appointments():
    return BOOKED_APPOINTMENTS
