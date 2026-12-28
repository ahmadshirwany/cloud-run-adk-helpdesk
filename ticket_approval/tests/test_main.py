from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any, Callable
import uuid

from fastapi.testclient import TestClient
from google.api_core import exceptions as gcp_exceptions
from google.cloud import firestore
import pytest


class FakeDocumentSnapshot:
    def __init__(self, doc_id: str, data: dict[str, Any] | None) -> None:
        self.id = doc_id
        self._data = deepcopy(data) if data is not None else None
        self.exists = data is not None

    def to_dict(self) -> dict[str, Any] | None:
        return deepcopy(self._data) if self._data is not None else None


class FakeDocumentReference:
    def __init__(
        self,
        client: "FakeFirestoreClient",
        collection_name: str,
        doc_id: str,
    ) -> None:
        self._client = client
        self._collection_name = collection_name
        self.id = doc_id

    @property
    def path(self) -> tuple[str, str]:
        return (self._collection_name, self.id)

    def get(self, transaction: Any = None) -> FakeDocumentSnapshot:
        self._client.read_count += 1
        data = self._client.collections.get(self._collection_name, {}).get(self.id)
        return FakeDocumentSnapshot(self.id, data)


class FakeQuery:
    def __init__(
        self,
        client: "FakeFirestoreClient",
        collection_name: str,
        filters: list[tuple[str, str, Any]],
    ) -> None:
        self._client = client
        self._collection_name = collection_name
        self._filters = filters

    def where(self, field: str, op: str, value: Any) -> "FakeQuery":
        return FakeQuery(
            self._client,
            self._collection_name,
            [*self._filters, (field, op, value)],
        )

    def stream(self) -> list[FakeDocumentSnapshot]:
        self._client.read_count += 1
        docs = self._client.collections.get(self._collection_name, {})
        results: list[FakeDocumentSnapshot] = []
        for doc_id, data in docs.items():
            matched = True
            for field, op, value in self._filters:
                if op == "==":
                    if data.get(field) != value:
                        matched = False
                        break
                else:
                    raise NotImplementedError(f"Unsupported filter op: {op}")
            if matched:
                results.append(FakeDocumentSnapshot(doc_id, data))
        return results


class FakeCollection:
    def __init__(self, client: "FakeFirestoreClient", name: str) -> None:
        self._client = client
        self._name = name

    def document(self, doc_id: str | None = None) -> FakeDocumentReference:
        if doc_id is None:
            doc_id = uuid.uuid4().hex
        return FakeDocumentReference(self._client, self._name, doc_id)

    def where(self, field: str, op: str, value: Any) -> FakeQuery:
        return FakeQuery(self._client, self._name, [(field, op, value)])


class FakeTransaction:
    def __init__(self, client: "FakeFirestoreClient") -> None:
        self._client = client
        self._id: bytes | None = None
        self._max_attempts = 5
        self._read_only = False
        self._ops: list[tuple[str, FakeDocumentReference, dict[str, Any]]] = []

    def _clean_up(self) -> None:
        self._ops = []

    def _begin(self, retry_id: bytes | None = None) -> None:
        self._id = uuid.uuid4().bytes
        self._ops = []

    def create(self, reference: FakeDocumentReference, document_data: dict[str, Any]) -> None:
        self._ops.append(("create", reference, deepcopy(document_data)))

    def set(self, reference: FakeDocumentReference, document_data: dict[str, Any]) -> None:
        self._ops.append(("set", reference, deepcopy(document_data)))

    def update(self, reference: FakeDocumentReference, field_updates: dict[str, Any]) -> None:
        self._ops.append(("update", reference, deepcopy(field_updates)))

    def _commit(self) -> None:
        self._client.commit_attempts += 1
        if self._client.on_commit_hook is not None:
            self._client.on_commit_hook(self._client.commit_attempts)

        staged: dict[str, dict[str, dict[str, Any]]] = deepcopy(self._client.collections)
        for op, ref, payload in self._ops:
            col = staged.setdefault(ref._collection_name, {})
            if op == "create":
                if ref.id in col:
                    raise gcp_exceptions.AlreadyExists(f"Document already exists: {ref.path}")
                col[ref.id] = deepcopy(payload)
            elif op == "set":
                col[ref.id] = deepcopy(payload)
            elif op == "update":
                if ref.id not in col:
                    raise gcp_exceptions.NotFound(f"Document not found: {ref.path}")
                col[ref.id].update(deepcopy(payload))

        self._client.collections = staged
        self._ops = []

    def _rollback(self) -> None:
        self._ops = []


class FakeFirestoreClient:
    def __init__(self, project: str | None = None, database: str | None = None) -> None:
        self.project = project
        self.database = database
        self.collections: dict[str, dict[str, dict[str, Any]]] = {}
        self.read_count = 0
        self.transaction_count = 0
        self.commit_attempts = 0
        self.on_commit_hook: Callable[[int], None] | None = None

    def reset(self) -> None:
        self.collections = {}
        self.read_count = 0
        self.transaction_count = 0
        self.commit_attempts = 0
        self.on_commit_hook = None

    def collection(self, name: str) -> FakeCollection:
        return FakeCollection(self, name)

    def transaction(self) -> FakeTransaction:
        self.transaction_count += 1
        return FakeTransaction(self)


# Patch firestore.Client BEFORE importing main, because main creates db on import.
TICKET_APPROVAL_DIR = Path(__file__).resolve().parent.parent
if str(TICKET_APPROVAL_DIR) not in sys.path:
    sys.path.insert(0, str(TICKET_APPROVAL_DIR))

fake_db = FakeFirestoreClient()
_original_client = firestore.Client
firestore.Client = lambda project=None, database=None: fake_db  # type: ignore[assignment]
try:
    import main
finally:
    firestore.Client = _original_client  # type: ignore[assignment]


PIN = "482913"


@pytest.fixture(autouse=True)
def clean_env_and_db(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_db.reset()
    monkeypatch.setenv("APPROVER_PIN", PIN)


@pytest.fixture
def client() -> TestClient:
    return TestClient(main.app)


def seed_pending(
    pending_id: str,
    *,
    employee: str = "alice@nordicdemo.fi",
    title: str = "Laptop battery issue",
    description: str = "Battery drains in 30 minutes.",
    category: str = "hardware",
    created: datetime | None = None,
    state: str = "awaiting_approval",
) -> None:
    fake_db.collections.setdefault("pending_tickets", {})[pending_id] = {
        "employee": employee,
        "title": title,
        "description": description,
        "category": category,
        "created": created or datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc),
        "state": state,
    }


def _parse_single_json_line(output: str) -> dict[str, Any]:
    lines = [line for line in output.splitlines() if line.strip()]
    assert len(lines) == 1
    return json.loads(lines[0])


def test_get_index_returns_html_page(client: TestClient) -> None:
    res = client.get("/")
    assert res.status_code == 200
    assert "text/html" in res.headers["content-type"]
    html = res.text
    assert "Nordic Demo Oy - Ticket approvals" in html
    for forbidden in (
        "innerHTML",
        "insertAdjacentHTML",
        "localStorage",
        "sessionStorage",
        "document.cookie",
        "alert(",
        "confirm(",
    ):
        assert forbidden not in html


def test_pending_returns_only_awaiting_sorted_oldest_first(client: TestClient) -> None:
    seed_pending(
        "newest",
        title="Newest",
        created=datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc),
    )
    seed_pending(
        "oldest",
        title="Oldest",
        created=datetime(2026, 12, 1, 8, 30),  # naive UTC timestamp
    )
    seed_pending(
        "middle",
        title="Middle",
        created=datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc),
    )
    seed_pending("already-done", title="Done", state="approved")

    res = client.get("/pending")
    assert res.status_code == 200
    items = res.json()
    assert [item["id"] for item in items] == ["oldest", "middle", "newest"]
    for field in ("id", "employee", "title", "description", "category", "created", "state"):
        assert field in items[0]


def test_missing_pin_returns_401_without_reading_firestore(client: TestClient) -> None:
    seed_pending("p1")
    for path in ("/approve/p1", "/reject/p1"):
        res = client.post(path, json={"approver": "lead@nordicdemo.fi"})
        assert res.status_code == 401
    assert fake_db.read_count == 0


def test_wrong_pin_returns_401_without_reading_firestore(client: TestClient) -> None:
    seed_pending("p1")
    for path in ("/approve/p1", "/reject/p1"):
        res = client.post(
            path,
            json={"approver": "lead@nordicdemo.fi"},
            headers={"X-Approver-Pin": "000000"},
        )
        assert res.status_code == 401
    assert fake_db.read_count == 0


@pytest.mark.parametrize("configured_pin", [None, "", "   "])
def test_unset_or_empty_server_pin_returns_503_without_reading_firestore(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    configured_pin: str | None,
) -> None:
    seed_pending("p1")
    if configured_pin is None:
        monkeypatch.delenv("APPROVER_PIN", raising=False)
    else:
        monkeypatch.setenv("APPROVER_PIN", configured_pin)

    for path in ("/approve/p1", "/reject/p1"):
        res = client.post(path, json={"approver": "lead@nordicdemo.fi"})
        assert res.status_code == 503
    assert fake_db.read_count == 0


def test_server_pin_whitespace_is_stripped(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed_pending("p1")
    monkeypatch.setenv("APPROVER_PIN", f"  {PIN}\n")
    res = client.post(
        "/approve/p1",
        json={"approver": "lead@nordicdemo.fi"},
        headers={"X-Approver-Pin": PIN},
    )
    assert res.status_code == 200
    assert res.json() == {"ok": True}


@pytest.mark.parametrize(
    "payload,query",
    [
        ({"approver": ""}, ""),
        ({"approver": "   "}, ""),
        ({"approver": "a" * 201}, ""),
        (None, ""),
        (None, "?approver=lead@nordicdemo.fi"),
    ],
)
def test_empty_or_too_long_approver_returns_422(
    client: TestClient,
    payload: dict[str, str] | None,
    query: str,
) -> None:
    seed_pending("p1")
    res = client.post(
        f"/approve/p1{query}",
        json=payload,
        headers={"X-Approver-Pin": PIN},
    )
    assert res.status_code == 422
    assert fake_db.read_count == 0


def test_approve_creates_ticket_updates_pending_and_logs_safely(
    client: TestClient,
    capsys: pytest.CaptureFixture[str],
) -> None:
    created_at = datetime(2026, 12, 10, 9, 15, tzinfo=timezone.utc)
    seed_pending(
        "p1",
        employee="employee@nordicdemo.fi",
        title="Secret laptop issue",
        description="Confidential serial 12345",
        category="hardware",
        created=created_at,
    )

    res = client.post(
        "/approve/p1",
        json={"approver": "  lead@nordicdemo.fi  "},
        headers={"X-Approver-Pin": PIN},
    )
    assert res.status_code == 200
    assert res.json() == {"ok": True}
    assert fake_db.transaction_count == 1

    tickets = fake_db.collections.get("tickets", {})
    assert list(tickets.keys()) == ["p1"]
    ticket = tickets["p1"]
    assert "state" not in ticket
    assert ticket["employee"] == "employee@nordicdemo.fi"
    assert ticket["title"] == "Secret laptop issue"
    assert ticket["description"] == "Confidential serial 12345"
    assert ticket["category"] == "hardware"
    assert ticket["created"] == created_at
    assert ticket["status"] == "open"
    assert ticket["approved_by"] == "lead@nordicdemo.fi"

    pending = fake_db.collections["pending_tickets"]["p1"]
    assert pending["state"] == "approved"
    assert pending["approved_by"] == "lead@nordicdemo.fi"
    assert isinstance(pending["decided_at"], datetime)
    assert pending["decided_at"].tzinfo == timezone.utc

    out = capsys.readouterr().out
    log_entry = _parse_single_json_line(out)
    assert log_entry == {
        "event": "ticket_decision",
        "pending_id": "p1",
        "action": "approve",
        "result": "approved",
    }
    for sensitive in (
        PIN,
        "lead@nordicdemo.fi",
        "employee@nordicdemo.fi",
        "Secret laptop issue",
        "Confidential serial 12345",
    ):
        assert sensitive not in out


def test_second_approve_returns_409_and_only_one_ticket(client: TestClient) -> None:
    seed_pending("p1")
    first = client.post(
        "/approve/p1",
        json={"approver": "first@nordicdemo.fi"},
        headers={"X-Approver-Pin": PIN},
    )
    assert first.status_code == 200

    second = client.post(
        "/approve/p1",
        json={"approver": "second@nordicdemo.fi"},
        headers={"X-Approver-Pin": PIN},
    )
    assert second.status_code == 409
    assert len(fake_db.collections.get("tickets", {})) == 1


def test_concurrent_approve_retry_prevents_duplicate_ticket(client: TestClient) -> None:
    seed_pending("p1")

    def simulate_racing_approval(attempt: int) -> None:
        if attempt == 1:
            fake_db.collections.setdefault("tickets", {})["p1"] = {
                "employee": "alice@nordicdemo.fi",
                "title": "Laptop battery issue",
                "description": "Battery drains in 30 minutes.",
                "category": "hardware",
                "created": fake_db.collections["pending_tickets"]["p1"]["created"],
                "status": "open",
                "approved_by": "other@nordicdemo.fi",
            }
            fake_db.collections["pending_tickets"]["p1"]["state"] = "approved"
            fake_db.collections["pending_tickets"]["p1"]["approved_by"] = "other@nordicdemo.fi"
            raise gcp_exceptions.Aborted("Simulated transaction conflict")

    fake_db.on_commit_hook = simulate_racing_approval

    res = client.post(
        "/approve/p1",
        json={"approver": "late@nordicdemo.fi"},
        headers={"X-Approver-Pin": PIN},
    )
    assert res.status_code == 409
    assert fake_db.commit_attempts == 1
    assert len(fake_db.collections.get("tickets", {})) == 1
    assert fake_db.collections["tickets"]["p1"]["approved_by"] == "other@nordicdemo.fi"


def test_reject_updates_pending_never_writes_tickets_and_logs_safely(
    client: TestClient,
    capsys: pytest.CaptureFixture[str],
) -> None:
    seed_pending(
        "p1",
        employee="employee@nordicdemo.fi",
        title="Sensitive title",
        description="Sensitive description",
    )

    res = client.post(
        "/reject/p1",
        json={"approver": "lead@nordicdemo.fi"},
        headers={"X-Approver-Pin": PIN},
    )
    assert res.status_code == 200
    assert res.json() == {"ok": True}
    assert fake_db.transaction_count == 1
    assert len(fake_db.collections.get("tickets", {})) == 0

    pending = fake_db.collections["pending_tickets"]["p1"]
    assert pending["state"] == "rejected"
    assert pending["rejected_by"] == "lead@nordicdemo.fi"
    assert isinstance(pending["decided_at"], datetime)
    assert pending["decided_at"].tzinfo == timezone.utc

    out = capsys.readouterr().out
    log_entry = _parse_single_json_line(out)
    assert log_entry == {
        "event": "ticket_decision",
        "pending_id": "p1",
        "action": "reject",
        "result": "rejected",
    }
    for sensitive in (
        PIN,
        "lead@nordicdemo.fi",
        "employee@nordicdemo.fi",
        "Sensitive title",
        "Sensitive description",
    ):
        assert sensitive not in out

    again_reject = client.post(
        "/reject/p1",
        json={"approver": "lead@nordicdemo.fi"},
        headers={"X-Approver-Pin": PIN},
    )
    assert again_reject.status_code == 409
    again_approve = client.post(
        "/approve/p1",
        json={"approver": "lead@nordicdemo.fi"},
        headers={"X-Approver-Pin": PIN},
    )
    assert again_approve.status_code == 409
    assert len(fake_db.collections.get("tickets", {})) == 0


def test_unknown_id_returns_404(client: TestClient) -> None:
    for path in ("/approve/does-not-exist", "/reject/does-not-exist"):
        res = client.post(
            path,
            json={"approver": "lead@nordicdemo.fi"},
            headers={"X-Approver-Pin": PIN},
        )
        assert res.status_code == 404
