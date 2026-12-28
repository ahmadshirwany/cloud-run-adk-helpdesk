from google.cloud import firestore

import os
from google.cloud import firestore

PROJECT_ID = os.environ.get("GOOGLE_CLOUD_PROJECT", "helpdesk-agent-demo-8492")
DATABASE = os.environ.get("FIRESTORE_DATABASE", "hepdeskdemo")

db = firestore.Client(project=PROJECT_ID, database=DATABASE)

sample_tickets = [
    {
        "employee": "matti.virtanen@nordicdemo.fi",
        "title": "VPN disconnects every 15 minutes",
        "description": "GlobalProtect drops connection when working from home.",
        "category": "network",
        "status": "open",
    },
    {
        "employee": "matti.virtanen@nordicdemo.fi",
        "title": "Password reset for ERP",
        "description": "Account locked after too many login attempts.",
        "category": "access",
        "status": "closed",
    },
    {
        "employee": "anna.korhonen@nordicdemo.fi",
        "title": "Office printer paper jam",
        "description": "3rd floor Ricoh printer shows jam code even after clearing tray 2.",
        "category": "hardware",
        "status": "open",
    },
    {
        "employee": "anna.korhonen@nordicdemo.fi",
        "title": "New laptop request",
        "description": "Current laptop battery lasts less than 45 minutes.",
        "category": "hardware",
        "status": "open",
    },
    {
        "employee": "mikko.nieminen@nordicdemo.fi",
        "title": "MFA app not syncing",
        "description": "Changed phone and need Microsoft Authenticator re-enrolled.",
        "category": "access",
        "status": "open",
    },
    {
        "employee": "mikko.nieminen@nordicdemo.fi",
        "title": "Teams audio crackling",
        "description": "Bluetooth headset cuts out during video calls.",
        "category": "software",
        "status": "closed",
    },
]

for ticket in sample_tickets:
    db.collection("tickets").add(ticket)

print(f"Added {len(sample_tickets)} sample tickets.")