from app.agents.customer_agent import CustomerAgent
from app.audit import AuditLog
from app.channels.whatsapp import WhatsAppChannel
from app.runtime import CustomerMessageRuntime
from app.server import create_app


class FakeChannel(WhatsAppChannel):
    def __init__(self):
        super().__init__("token", "phone", "secret")

    def send_text(self, phone, text):
        return {"ok": True}


def test_dashboard_and_summary_are_available(tmp_path):
    database = str(tmp_path / "dashboard.db")
    audit = AuditLog(database)
    runtime = CustomerMessageRuntime(CustomerAgent([], audit), FakeChannel(), database, audit)
    client = create_app(runtime, "verify").test_client()

    page = client.get("/dashboard")
    assert page.status_code == 200
    assert "إعدادات API" in page.get_data(as_text=True)
    assert client.get("/manus-routes.json").json["routes"][0]["path"] == "/dashboard"
    summary = client.get("/api/dashboard/summary")
    assert summary.status_code == 200
    assert summary.json["customers"] == 0
    assert summary.json["channels"]["whatsapp"] is True

