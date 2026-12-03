import io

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


def test_dashboard_data_endpoints_return_real_runtime_data(tmp_path):
    database = str(tmp_path / "dashboard-data.db")
    audit = AuditLog(database)
    agent = CustomerAgent([{"Product Name": "منتج حقيقي", "Price": 25}], audit)
    runtime = CustomerMessageRuntime(agent, FakeChannel(), database, audit)
    client = create_app(runtime, "verify").test_client()

    messages = client.get("/api/dashboard/messages")
    products = client.get("/api/dashboard/products")
    status = client.get("/api/dashboard/settings-status")

    assert messages.status_code == 200
    assert messages.json["messages"] == []
    assert products.json["products"] == [{"Product Name": "منتج حقيقي", "Price": 25}]
    assert status.json["whatsapp"] is False
    assert "WHATSAPP_TOKEN" not in status.get_data(as_text=True)


def test_dashboard_can_create_and_read_a_product(tmp_path):
    database = str(tmp_path / "dashboard-products.db")
    audit = AuditLog(database)
    runtime = CustomerMessageRuntime(CustomerAgent([], audit), FakeChannel(), database, audit)
    client = create_app(runtime, "verify").test_client()

    created = client.post("/api/dashboard/products", json={
        "product_name": "باقة أعمال", "price": 199, "stock": "متاح", "category": "خدمات"
    })
    assert created.status_code == 201
    products = client.get("/api/dashboard/products")
    assert products.json["products"] == [{
        "Product Name": "باقة أعمال", "Category": "خدمات", "Price": 199.0,
        "Stock": "متاح", "Description": ""
    }]
    assert runtime.agent.products[-1]["Product Name"] == "باقة أعمال"


def test_data_status_reports_unconfigured_sources_truthfully(tmp_path, monkeypatch):
    database = str(tmp_path / "dashboard-status.db")
    audit = AuditLog(database)
    runtime = CustomerMessageRuntime(CustomerAgent([], audit), FakeChannel(), database, audit)
    monkeypatch.delenv("DATA_API_URL", raising=False)
    client = create_app(runtime, "verify").test_client()

    status = client.get("/api/dashboard/data-status")
    assert status.status_code == 200
    assert status.json["company_file"]["records"] == 0
    assert status.json["json_api"]["configured"] is False
    assert client.post("/api/dashboard/products/sync").status_code == 400


def test_dashboard_imports_multiple_products_from_json(tmp_path):
    database = str(tmp_path / "dashboard-import.db")
    audit = AuditLog(database)
    runtime = CustomerMessageRuntime(CustomerAgent([], audit), FakeChannel(), database, audit)
    client = create_app(runtime, "verify").test_client()

    response = client.post("/api/dashboard/products/import", json=[
        {"name": "منتج 1", "price": 10, "stock": 4},
        {"name": "سجل غير صالح", "price": "ليس رقمًا"},
    ])
    assert response.status_code == 201
    assert response.json == {"status": "imported", "imported": 1, "rejected": 1}
    assert len(client.get("/api/dashboard/products").json["products"]) == 1


def test_dashboard_imports_external_json_file(tmp_path):
    database = str(tmp_path / "dashboard-file.db")
    audit = AuditLog(database)
    runtime = CustomerMessageRuntime(CustomerAgent([], audit), FakeChannel(), database, audit)
    client = create_app(runtime, "verify").test_client()

    response = client.post("/api/dashboard/products/import-file", data={
        "file": (io.BytesIO('[{"name":"ملف خارجي","price":55,"stock":8}]'.encode("utf-8")), "products.json")
    }, content_type="multipart/form-data")
    assert response.status_code == 201
    assert response.json["imported"] == 1
    assert client.get("/api/dashboard/products").json["products"][0]["Product Name"] == "ملف خارجي"


def test_company_policy_is_saved_and_loaded_into_agent_context(tmp_path):
    database = str(tmp_path / "dashboard-policy.db")
    audit = AuditLog(database)
    runtime = CustomerMessageRuntime(CustomerAgent([], audit), FakeChannel(), database, audit)
    client = create_app(runtime, "verify").test_client()

    response = client.post("/api/dashboard/policies", json={
        "title": "الاسترجاع", "content": "يسمح بالاسترجاع خلال 14 يومًا مع الفاتورة."
    })
    assert response.status_code == 201
    policies = client.get("/api/dashboard/policies").json["policies"]
    assert policies[0]["title"] == "الاسترجاع"
    assert "14 يومًا" in runtime.agent._company_policies()[0]["content"]
