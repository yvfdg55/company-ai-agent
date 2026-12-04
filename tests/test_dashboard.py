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
        "id": 1, "Product Name": "باقة أعمال", "Category": "خدمات", "Price": 199.0,
        "Stock": "متاح", "Description": ""
    }]
    assert runtime.agent.products[-1]["Product Name"] == "باقة أعمال"

    deleted = client.delete("/api/dashboard/products/1")
    assert deleted.status_code == 200
    assert client.get("/api/dashboard/products").json["products"] == []
    assert runtime.agent.products == []


def test_dashboard_delete_missing_product_returns_not_found_on_new_database(tmp_path):
    database = str(tmp_path / "dashboard-empty-delete.db")
    audit = AuditLog(database)
    runtime = CustomerMessageRuntime(CustomerAgent([], audit), FakeChannel(), database, audit)
    client = create_app(runtime, "verify").test_client()

    response = client.delete("/api/dashboard/products/999")
    assert response.status_code == 404
    assert response.json["error"] == "product_not_found"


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


def test_dashboard_imports_external_csv_file(tmp_path):
    database = str(tmp_path / "dashboard-file.db")
    audit = AuditLog(database)
    runtime = CustomerMessageRuntime(CustomerAgent([], audit), FakeChannel(), database, audit)
    client = create_app(runtime, "verify").test_client()

    response = client.post("/api/dashboard/products/import-file", data={
        "file": (io.BytesIO("name,price,stock\nملف خارجي,55,8\n".encode("utf-8")), "products.csv")
    }, content_type="multipart/form-data")
    assert response.status_code == 201
    assert response.json["imported"] == 1
    assert client.get("/api/dashboard/products").json["products"][0]["Product Name"] == "ملف خارجي"


def test_dashboard_rejects_json_upload_after_switch_to_tabular_files(tmp_path):
    database = str(tmp_path / "dashboard-file-type.db")
    audit = AuditLog(database)
    runtime = CustomerMessageRuntime(CustomerAgent([], audit), FakeChannel(), database, audit)
    client = create_app(runtime, "verify").test_client()

    response = client.post("/api/dashboard/products/import-file", data={
        "file": (io.BytesIO('[{"name":"غير مدعوم","price":1}]'.encode("utf-8")), "products.json")
    }, content_type="multipart/form-data")
    assert response.status_code == 400
    assert response.json["allowed"] == [".csv", ".xlsx", ".xlsm"]


def test_dashboard_imports_company_policy_data_from_csv(tmp_path):
    database = str(tmp_path / "dashboard-policy-data.db")
    audit = AuditLog(database)
    runtime = CustomerMessageRuntime(CustomerAgent([], audit), FakeChannel(), database, audit)
    client = create_app(runtime, "verify").test_client()

    response = client.post("/api/dashboard/policies/import-file", data={
        "file": (io.BytesIO("السؤال,الإجابة,التصنيف\nما سياسة الاسترجاع؟,الاسترجاع خلال 14 يومًا,المبيعات\n".encode("utf-8")), "policies.csv")
    }, content_type="multipart/form-data")
    assert response.status_code == 201
    assert response.json["imported"] == 1
    policies = client.get("/api/dashboard/policies").json["policies"]
    assert policies[0]["title"] == "ما سياسة الاسترجاع؟"
    assert "14 يومًا" in policies[0]["content"]

    training = client.post("/api/dashboard/policies/train")
    assert training.status_code == 200
    assert training.json["status"] == "completed"
    assert training.json["records"] == 1
    assert client.get("/api/dashboard/policies/training-status").json["status"] == "completed"
