# ticket_approval/main.py (separate Cloud Run service)
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import secrets
from typing import Annotated, Any

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from google.cloud import firestore
from pydantic import BaseModel, StringConstraints


app = FastAPI()
PROJECT_ID = os.environ.get("GOOGLE_CLOUD_PROJECT", "helpdesk-agent-demo-8492")
DATABASE = os.environ.get("FIRESTORE_DATABASE", "hepdeskdemo")
db = firestore.Client(project=PROJECT_ID, database=DATABASE)

INDEX_HTML_PATH = Path(__file__).resolve().parent / "index.html"


class DecisionRequest(BaseModel):
    approver: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=200),
    ]


def _verify_pin(x_approver_pin: str | None) -> None:
    expected = os.environ.get("APPROVER_PIN", "").strip()
    if not expected:
        raise HTTPException(
            status_code=503,
            detail="Approval PIN is not configured on the server",
        )
    provided = (x_approver_pin or "").strip()
    if not provided or not secrets.compare_digest(
        provided.encode("utf-8"),
        expected.encode("utf-8"),
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing approval PIN",
        )


def _log_decision(pending_id: str, action: str, result: str) -> None:
    print(
        json.dumps(
            {
                "event": "ticket_decision",
                "pending_id": pending_id,
                "action": action,
                "result": result,
            }
        ),
        flush=True,
    )


def _created_sort_key(item: dict[str, Any]) -> tuple[int, datetime]:
    created = item.get("created")
    if isinstance(created, datetime):
        if created.tzinfo is None:
            return (0, created.replace(tzinfo=timezone.utc))
        return (0, created.astimezone(timezone.utc))
    if isinstance(created, str):
        try:
            parsed = datetime.fromisoformat(created.replace("Z", "+00:00"))
        except ValueError:
            return (1, datetime.max.replace(tzinfo=timezone.utc))
        if parsed.tzinfo is None:
            return (0, parsed.replace(tzinfo=timezone.utc))
        return (0, parsed.astimezone(timezone.utc))
    return (1, datetime.max.replace(tzinfo=timezone.utc))


def _approve_in_tx(
    transaction: Any,
    pending_ref: Any,
    ticket_ref: Any,
    approver: str,
) -> None:
    snap = pending_ref.get(transaction=transaction)
    if not snap.exists:
        raise HTTPException(status_code=404, detail="Pending ticket not found")
    data = snap.to_dict() or {}
    if data.get("state") != "awaiting_approval":
        raise HTTPException(status_code=400, detail="Ticket is not awaiting approval")

    ticket_data = {k: v for k, v in data.items() if k != "state"}
    ticket_data["status"] = "open"
    ticket_data["approved_by"] = approver
    decided_at = datetime.now(timezone.utc)

    transaction.create(ticket_ref, ticket_data)
    transaction.update(
        pending_ref,
        {
            "state": "approved",
            "approved_by": approver,
            "decided_at": decided_at,
        },
    )


def _reject_in_tx(
    transaction: Any,
    pending_ref: Any,
    approver: str,
) -> None:
    snap = pending_ref.get(transaction=transaction)
    if not snap.exists:
        raise HTTPException(status_code=404, detail="Pending ticket not found")
    data = snap.to_dict() or {}
    if data.get("state") != "awaiting_approval":
        raise HTTPException(status_code=409, detail="Ticket is not awaiting approval")

    decided_at = datetime.now(timezone.utc)
    transaction.update(
        pending_ref,
        {
            "state": "rejected",
            "rejected_by": approver,
            "decided_at": decided_at,
        },
    )


@app.get("/")
def index() -> FileResponse:
    return FileResponse(INDEX_HTML_PATH, media_type="text/html; charset=utf-8")


@app.get("/pending")
def pending() -> list[dict[str, Any]]:
    items = [
        {"id": d.id, **d.to_dict()}
        for d in db.collection("pending_tickets")
        .where("state", "==", "awaiting_approval")
        .stream()
    ]
    return sorted(items, key=_created_sort_key)


@app.post("/approve/{pending_id}")
def approve(
    pending_id: str,
    body: DecisionRequest,
    x_approver_pin: str | None = Header(default=None, alias="X-Approver-Pin"),
) -> dict[str, bool]:
    try:
        _verify_pin(x_approver_pin)
    except HTTPException as exc:
        result = "pin_not_configured" if exc.status_code == 503 else "unauthorized"
        _log_decision(pending_id, "approve", result)
        raise

    pending_ref = db.collection("pending_tickets").document(pending_id)
    ticket_ref = db.collection("tickets").document(pending_id)
    tx_fn = firestore.transactional(_approve_in_tx)
    try:
        tx_fn(db.transaction(), pending_ref, ticket_ref, body.approver)
    except HTTPException as exc:
        if exc.status_code == 404:
            _log_decision(pending_id, "approve", "not_found")
        elif exc.status_code == 409:
            _log_decision(pending_id, "approve", "conflict")
        raise

    _log_decision(pending_id, "approve", "approved")
    return {"ok": True}


@app.post("/reject/{pending_id}")
def reject(
    pending_id: str,
    body: DecisionRequest,
    x_approver_pin: str | None = Header(default=None, alias="X-Approver-Pin"),
) -> dict[str, bool]:
    try:
        _verify_pin(x_approver_pin)
    except HTTPException as exc:
        result = "pin_not_configured" if exc.status_code == 503 else "unauthorized"
        _log_decision(pending_id, "reject", result)
        raise

    pending_ref = db.collection("pending_tickets").document(pending_id)
    tx_fn = firestore.transactional(_reject_in_tx)
    try:
        tx_fn(db.transaction(), pending_ref, body.approver)
    except HTTPException as exc:
        if exc.status_code == 404:
            _log_decision(pending_id, "reject", "not_found")
        elif exc.status_code == 409:
            _log_decision(pending_id, "reject", "conflict")
        raise

    _log_decision(pending_id, "reject", "rejected")
    return {"ok": True}
# Run locally: uvicorn main:app --port 8081