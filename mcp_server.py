"""
MCP Server - Exposes salon tools via Model Context Protocol
In production, this runs as a separate service that agents call.
For demo, it's just a wrapper around tools/* for standardized access.
"""
from fastapi import FastAPI
from pydantic import BaseModel
from tools.calendar_tool import check_availability, book_appointment, get_booked_appointments
from tools.rag_tool import answer_faq
from tools.crm_tool import log_lead, handoff_to_human, get_leads

app = FastAPI(title="Glow Salon MCP Server", version="1.0")

class AvailabilityReq(BaseModel):
    date: str
    service: str = "haircut"

class BookingReq(BaseModel):
    name: str
    date: str
    time: str
    service: str
    phone: str = ""

class FaqReq(BaseModel):
    question: str

class LeadReq(BaseModel):
    name: str = ""
    phone: str = ""
    inquiry: str

@app.get("/health")
def health():
    return {"status": "ok", "service": "Glow Salon MCP Server", "tools": ["check_availability", "book_appointment", "answer_faq", "log_lead", "handoff_to_human"]}

@app.post("/tools/check_availability")
def mcp_check_availability(req: AvailabilityReq):
    return check_availability(req.date, req.service)

@app.post("/tools/book_appointment")
def mcp_book(req: BookingReq):
    return book_appointment(req.name, req.date, req.time, req.service, req.phone)

@app.post("/tools/answer_faq")
def mcp_faq(req: FaqReq):
    return answer_faq(req.question)

@app.post("/tools/log_lead")
def mcp_log(req: LeadReq):
    return log_lead(req.name, req.phone, req.inquiry)

@app.get("/crm/leads")
def crm_leads():
    return get_leads()

@app.get("/calendar/appointments")
def cal_appointments():
    return get_booked_appointments()

if __name__ == "__main__":
    import uvicorn
    print("Starting MCP Server on http://localhost:8001")
    uvicorn.run(app, host="0.0.0.0", port=8001)
