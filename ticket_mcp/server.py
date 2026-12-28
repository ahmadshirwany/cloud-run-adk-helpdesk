import datetime
from mcp.server.mcpserver import MCPServer
from google.cloud import firestore
import os

mcp = MCPServer("tickets")
DATABASE = os.environ.get("FIRESTORE_DATABASE", "hepdeskdemo")
PROJECT_ID = os.environ.get("GOOGLE_CLOUD_PROJECT", "helpdesk-agent-demo-8492")

db = firestore.Client(project=PROJECT_ID, database=DATABASE)


@mcp.tool()
def list_tickets(employee_email: str, status: str = "open") -> list[dict]:
 """List an employee's tickets. status is 'open' or 'closed'."""
 q = (db.collection("tickets").where("employee", "==", employee_email)
 .where("status", "==", status).limit(20))
 return [{"id": d.id, **d.to_dict()} for d in q.stream()]

@mcp.tool()
def propose_ticket(employee_email: str, title: str, description: str,
    category: str) -> dict:
    """Propose a new IT ticket. It is NOT created until a person approves
    it."""
    ref = db.collection("pending_tickets").document()
    ref.set({"employee": employee_email, "title": title[:120],
    "description": description[:2000], "category": category,
    "created": datetime.datetime.utcnow(), "state":
    "awaiting_approval"})
    return {"pending_id": ref.id, "message": "Proposed. Waiting for approval."}

if __name__ == "__main__":
 mcp.run(transport="streamable-http", host="0.0.0.0", port=int(os.environ.get("PORT", 8000)), stateless_http=True,)
