"""
CRM Tool - Logs leads to memory + Notion/Airtable in production
"""
from datetime import datetime
import os

LEADS = []
MOCK_MODE = os.getenv("MOCK_MODE", "true").lower() == "true"

def log_lead(name: str, phone: str, inquiry: str, status: str = "new"):
    """Log lead to CRM"""
    print(f"[TOOL] log_lead called: {name} - {inquiry}")
    lead = {
        "id": f"LEAD-{len(LEADS)+1:04d}",
        "name": name or "Unknown Caller",
        "phone": phone or "Not provided",
        "inquiry": inquiry,
        "status": status,
        "timestamp": datetime.now().isoformat()
    }
    LEADS.append(lead)
    
    if not MOCK_MODE:
        # TODO: Notion API
        # import requests
        # requests.post("https://api.notion.com/v1/pages", json={...})
        pass
    
    return {"success": True, "lead_id": lead["id"], "message": f"Logged lead {lead['id']}"}

def handoff_to_human(reason: str):
    """Transfer call to human"""
    print(f"[TOOL] handoff_to_human called: {reason}")
    return {
        "action": "transfer",
        "message": "Let me connect you to our manager. Please hold for a moment.",
        "reason": reason,
        "transfer_number": "+91 98765 43210"
    }

def get_leads():
    return LEADS
