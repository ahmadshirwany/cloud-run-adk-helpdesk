# ticket_approval/main.py (separate Cloud Run service)
from fastapi import FastAPI, HTTPException
from google.cloud import firestore
import os


app = FastAPI()
PROJECT_ID = os.environ.get("GOOGLE_CLOUD_PROJECT", "helpdesk-agent-demo-8492")
DATABASE = os.environ.get("FIRESTORE_DATABASE", "hepdeskdemo")
db = firestore.Client(project=PROJECT_ID, database=DATABASE)

@app.get("/pending")
def pending():
    return [{"id": d.id, **d.to_dict()} for d in
    db.collection("pending_tickets").where("state", "==",
    "awaiting_approval").stream()]

@app.post("/approve/{pending_id}")
def approve(pending_id: str, approver: str):
    ref = db.collection("pending_tickets").document(pending_id)
    snap = ref.get()
    if not snap.exists:
        raise HTTPException(404)
    data = snap.to_dict()
    if data.get("state") != "awaiting_approval":
        raise HTTPException(409, "Ticket is not awaiting approval")
    data.pop("state", None)
    db.collection("tickets").add({**data, "status": "open", "approved_by": approver})
    ref.update({"state": "approved", "approved_by": approver})
    return {"ok": True}


@app.post("/reject/{pending_id}")
def reject(pending_id: str, approver: str):
    ref = db.collection("pending_tickets").document(pending_id)
    snap = ref.get()
    if not snap.exists:
        raise HTTPException(404)
    data = snap.to_dict()
    if data.get("state") != "awaiting_approval":
        raise HTTPException(409, "Ticket is not awaiting approval")
    ref.update({"state": "rejected", "rejected_by": approver})
    return {"ok": True}
# Run locally: uvicorn main:app --port 8081