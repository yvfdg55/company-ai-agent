"""First company agent: controlled customer-response agent."""
from __future__ import annotations

import sqlite3
from typing import Any, Iterable

from ..audit import AuditLog
from ..config import Settings
from ..data.company import CompanyDataStore
from ..llm.ollama import OllamaClient
from .providers import ExternalAPIProvider, provider_from_env
from ..models import IncomingMessage
from ..tool_registry import ToolRegistry
from ..tools.customer_actions import create_support_ticket, save_order_draft
from ..tools.products import calculate_product, search_products
from ..search import rank_records


class CustomerAgent:
    """Small, testable customer agent; model orchestration can be added later."""

    def __init__(self, products: Iterable[dict[str, Any]], audit: AuditLog, llm: OllamaClient | None = None):
        self.products = list(products)
        self.audit = audit
        self.llm = llm
        self.tools = ToolRegistry(audit)
        self.tools.register("search_products", lambda query: search_products(self.products, query))
        self.tools.register("calculate_product", lambda product_name, quantity: calculate_product(self.products, product_name, quantity))
        self.tools.register("create_support_ticket", lambda phone, subject, details: create_support_ticket(phone, subject, details, database=audit.database))
        self.tools.register("save_order_draft", lambda phone, details: save_order_draft(phone, details, database=audit.database))

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> "CustomerAgent":
        settings = settings or Settings()
        settings.validate()
        store = CompanyDataStore(excel_file=settings.company_data_file)
        store.load_excel()
        validation = store.validate()
        if not validation["ok"]:
            raise ValueError("Company data validation failed: " + "; ".join(validation["errors"]))
        provider_settings = provider_from_env("customer", settings.customer_agent_provider)
        if provider_settings.mode == "external_api":
            llm = ExternalAPIProvider(provider_settings)
        else:
            llm = OllamaClient(settings.ollama_url, settings.ollama_model)
        agent = cls(store.all(), AuditLog(settings.database), llm=llm)
        try:
            with sqlite3.connect(settings.database) as db:
                rows = db.execute(
                    "SELECT product_name, category, price, stock, description FROM dashboard_products ORDER BY id"
                ).fetchall()
            existing = {(str(item.get("Product Name", "")), str(item.get("Price", ""))) for item in agent.products}
            for row in rows:
                if (row[0], str(row[2])) not in existing:
                    agent.products.append({"Product Name": row[0], "Category": row[1], "Price": row[2], "Stock": row[3], "Description": row[4]})
        except sqlite3.OperationalError:
            pass
        return agent

    def respond(self, message: IncomingMessage) -> str:
        text = message.text.strip()
        low = text.casefold()
        if not text:
            return "من فضلك اكتب سؤالك أو طلبك."
        if any(word in low for word in ["شكوى", "مشكلة", "دعم", "support", "ticket"]):
            result = self.tools.call("create_support_ticket", actor="customer_agent", phone=message.phone, subject="طلب دعم من العميل", details=text)
            return "تم تسجيل طلب الدعم للمراجعة البشرية." if result.ok else f"تعذر تسجيل طلب الدعم: {result.error}"
        if any(word in low for word in ["طلب", "order", "شراء"]):
            result = self.tools.call("save_order_draft", actor="customer_agent", phone=message.phone, details=text)
            return "تم حفظ مسودة الطلب للمراجعة، ولم يتم تأكيد الشراء." if result.ok else f"تعذر حفظ مسودة الطلب: {result.error}"
        if any(word in low for word in ["سعر", "price", "منتج", "product", "متاح"]):
            result = self.tools.call("search_products", actor="customer_agent", phone=message.phone, query=text)
            if not result.data.get("products"):
                return "لم أجد منتجًا مطابقًا في بيانات الشركة."
            names = [str(row.get("Product Name", row.get("product_name", ""))) for row in result.data["products"][:5]]
            return "المنتجات المطابقة في بيانات الشركة: " + ", ".join(name for name in names if name)
        if self.llm and self.llm.health():
            context = rank_records(self.products, text, 8)
            try:
                with sqlite3.connect(self.audit.database) as db:
                    policy_rows = db.execute(
                        "SELECT title, content, category FROM company_policy_data ORDER BY id DESC LIMIT 50"
                    ).fetchall()
                context.extend(
                    {
                        "source": "company_policy_data",
                        "title": title,
                        "content": content,
                        "category": category,
                    }
                    for title, content, category in policy_rows
                )
            except sqlite3.OperationalError:
                pass
            try:
                return self.llm.answer(text, context)
            except Exception:
                pass
        return "أستطيع مساعدتك في المنتجات والأسعار أو تسجيل طلب دعم أو حفظ مسودة طلب للمراجعة."
