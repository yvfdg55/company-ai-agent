import sqlite3

from app.agents.customer_agent import CustomerAgent
from app.audit import AuditLog
from app.channels.whatsapp import WhatsAppChannel
from app.models import IncomingMessage
from app.runtime import CustomerMessageRuntime
from app.server import create_app
from management_agent import ManagementAgent, ManagementConfig, ManagementDataProvider


class FakeChannel(WhatsAppChannel):
    def __init__(self):
        super().__init__("token", "phone-id", "secret")
        self.sent = []

    def send_text(self, phone, text):
        self.sent.append((phone, text))
        return {"ok": True}


def test_runtime_records_customer_messages_and_sqlite_management_snapshot(tmp_path):
    database = str(tmp_path / "agent.db")
    audit = AuditLog(database)
    channel = FakeChannel()
    runtime = CustomerMessageRuntime(CustomerAgent([], audit), channel, database, audit)
    runtime.handle(IncomingMessage("m1", "201", "مرحبا"))

    with sqlite3.connect(database) as db:
        assert db.execute("SELECT message_count FROM customers WHERE phone='201'").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM messages WHERE phone='201'").fetchone()[0] == 2

    provider = ManagementDataProvider(ManagementConfig(provider="sqlite", database=database))
    snapshot = provider.snapshot(30)
    assert snapshot["overview"]["total_customers"] == 1
    assert snapshot["overview"]["messages"] == 1


def test_management_api_requires_token_and_answers_read_only_question(tmp_path):
    database = str(tmp_path / "agent.db")
    audit = AuditLog(database)
    runtime = CustomerMessageRuntime(CustomerAgent([], audit), FakeChannel(), database, audit)
    management = ManagementAgent(ManagementDataProvider(ManagementConfig(provider="sqlite", database=database)))
    client = create_app(runtime, "verify", management, "manager-secret").test_client()

    assert client.post("/management/answer", json={"question": "كم عدد العملاء؟", "use_llm": False}).status_code == 401
    response = client.post(
        "/management/answer",
        json={"question": "كم عدد العملاء؟", "use_llm": False},
        headers={"Authorization": "Bearer manager-secret"},
    )
    assert response.status_code == 200
    assert "عدد العملاء" in response.json["answer"]

