"""Flask application for the new customer-agent runtime."""
from __future__ import annotations

import os
import hmac
import sqlite3
from typing import Any

from flask import Flask, jsonify, render_template, request

from .agents.customer_agent import CustomerAgent
from .audit import AuditLog
from .channels.whatsapp import WhatsAppChannel
from .channels.telegram import TelegramChannel
from .config import Settings
from .runtime import CustomerMessageRuntime


def _management_token_is_valid(expected: str) -> bool:
    supplied = request.headers.get("X-Management-Token", "")
    if not supplied:
        authorization = request.headers.get("Authorization", "")
        if authorization.startswith("Bearer "):
            supplied = authorization[7:]
    return bool(expected) and hmac.compare_digest(expected, supplied)


def create_app(
    runtime: CustomerMessageRuntime | None,
    verify_token: str,
    management_agent: Any | None = None,
    management_token: str = "",
    telegram_runtime: CustomerMessageRuntime | None = None,
    telegram_secret: str = "",
) -> Flask:
    """Create a webhook app around an already configured runtime."""
    app = Flask(__name__)

    @app.get("/health")
    def health() -> Any:
        return jsonify({"status": "ok", "service": "company-customer-agent"})

    @app.get("/dashboard")
    def dashboard() -> Any:
        return render_template("dashboard.html")

    @app.get("/manus-routes.json")
    def route_manifest() -> Any:
        return jsonify({"routes": [
            {"path": "/dashboard", "title": "مركز التحكم"},
        ]})

    @app.get("/api/dashboard/summary")
    def dashboard_summary() -> Any:
        active_runtime = runtime or telegram_runtime
        database = getattr(active_runtime, "database", "")
        counts = {"messages": 0, "customers": 0, "orders": 0, "tickets": 0}
        if database:
            with sqlite3.connect(database) as db:
                for key, table in (("messages", "messages"), ("customers", "customers"), ("orders", "order_drafts"), ("tickets", "support_tickets")):
                    try:
                        counts[key] = int(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
                    except sqlite3.OperationalError:
                        counts[key] = 0
        return jsonify({**counts, "channels": {
            "whatsapp": runtime is not None,
            "telegram": telegram_runtime is not None,
        }})

    @app.get("/api/dashboard/messages")
    def dashboard_messages() -> Any:
        active_runtime = runtime or telegram_runtime
        database = getattr(active_runtime, "database", "")
        if not database:
            return jsonify({"messages": []})
        with sqlite3.connect(database) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                "SELECT message_id, phone, role, text, created_at FROM messages ORDER BY id DESC LIMIT 100"
            ).fetchall()
        return jsonify({"messages": [dict(row) for row in rows]})

    @app.get("/api/dashboard/products")
    def dashboard_products() -> Any:
        active_runtime = runtime or telegram_runtime
        agent = getattr(active_runtime, "agent", None)
        if hasattr(agent, "customer_agent"):
            agent = agent.customer_agent
        products = getattr(agent, "products", []) or []
        return jsonify({"products": products})

    @app.get("/api/dashboard/settings-status")
    def dashboard_settings_status() -> Any:
        external_api = os.getenv("CUSTOMER_AGENT_PROVIDER", "local") == "external_api"
        return jsonify({
            "whatsapp": bool(os.getenv("WHATSAPP_TOKEN") and os.getenv("PHONE_NUMBER_ID") and os.getenv("WHATSAPP_APP_SECRET") and os.getenv("WHATSAPP_VERIFY_TOKEN")),
            "telegram": bool(os.getenv("TELEGRAM_BOT_TOKEN") and os.getenv("TELEGRAM_WEBHOOK_SECRET")),
            "ollama": bool(os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")),
            "external_api": external_api and bool(os.getenv("CUSTOMER_AGENT_API_URL") and os.getenv("CUSTOMER_AGENT_API_MODEL")),
            "model": os.getenv("OLLAMA_MODEL", "qwen3:8b"),
            "database": getattr(runtime or telegram_runtime, "database", ""),
        })

    @app.get("/webhook")
    def verify_webhook() -> Any:
        mode = request.args.get("hub.mode")
        token = request.args.get("hub.verify_token")
        challenge = request.args.get("hub.challenge")
        if mode == "subscribe" and token == verify_token and challenge:
            return challenge, 200
        return jsonify({"error": "verification_failed"}), 403

    @app.post("/webhook")
    def receive_webhook() -> Any:
        if runtime is None:
            return jsonify({"error": "whatsapp_not_configured"}), 404
        raw_body = request.get_data()
        signature = request.headers.get("X-Hub-Signature-256", "")
        if not runtime.channel.verify_signature(raw_body, signature):
            return jsonify({"error": "unauthorized"}), 401
        body = request.get_json(silent=True) or {}
        messages = runtime.channel.parse_messages(body)
        handled = 0
        duplicates = 0
        for message in messages:
            answer = runtime.handle(message)
            if answer is None:
                duplicates += 1
            else:
                handled += 1
        return jsonify({"status": "EVENT_RECEIVED", "handled": handled, "duplicates": duplicates}), 200

    @app.post("/telegram/webhook")
    def receive_telegram_webhook() -> Any:
        if telegram_runtime is None:
            return jsonify({"error": "telegram_not_configured"}), 404
        raw_body = request.get_data()
        signature = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if not telegram_runtime.channel.verify_signature(raw_body, signature) or not hmac.compare_digest(telegram_secret, signature):
            return jsonify({"error": "unauthorized"}), 401
        body = request.get_json(silent=True) or {}
        messages = telegram_runtime.channel.parse_messages(body)
        handled = 0
        duplicates = 0
        for message in messages:
            answer = telegram_runtime.handle(message)
            if answer is None:
                duplicates += 1
            else:
                handled += 1
        return jsonify({"status": "EVENT_RECEIVED", "handled": handled, "duplicates": duplicates}), 200

    @app.get("/management/health")
    def management_health() -> Any:
        if management_agent is None or not _management_token_is_valid(management_token):
            return jsonify({"error": "management_authentication_required"}), 401
        provider = getattr(management_agent, "provider", None)
        health = provider.health() if provider is not None and hasattr(provider, "health") else {"ok": True}
        return jsonify(health)

    @app.post("/management/answer")
    def management_answer() -> Any:
        if management_agent is None or not _management_token_is_valid(management_token):
            return jsonify({"error": "management_authentication_required"}), 401
        body = request.get_json(silent=True) or {}
        question = str(body.get("question", "")).strip()
        if not question:
            return jsonify({"error": "question_required"}), 400
        try:
            days = int(body.get("days", 30))
            answer = management_agent.answer(question, days=days, use_llm=bool(body.get("use_llm", True)))
        except (TypeError, ValueError) as exc:
            return jsonify({"error": str(exc)}), 400
        except Exception:
            return jsonify({"error": "management_data_unavailable"}), 503
        return jsonify({"answer": answer, "days": days}), 200

    return app


def create_app_from_environment() -> Flask:
    """Build the real runtime from environment variables."""
    settings = Settings()
    settings.validate()
    token = os.getenv("WHATSAPP_TOKEN", "")
    phone_number_id = os.getenv("PHONE_NUMBER_ID", "")
    app_secret = os.getenv("WHATSAPP_APP_SECRET", "")
    verify_token = os.getenv("WHATSAPP_VERIFY_TOKEN", "")
    api_version = os.getenv("WA_API_VERSION", "v20.0")
    agent = CustomerAgent.from_settings(settings)
    audit = AuditLog(settings.database)
    runtime = None
    if any([token, phone_number_id, app_secret, verify_token]):
        if not all([token, phone_number_id, app_secret, verify_token]):
            raise RuntimeError("WhatsApp configuration is incomplete: set WHATSAPP_TOKEN, PHONE_NUMBER_ID, WHATSAPP_APP_SECRET and WHATSAPP_VERIFY_TOKEN")
        runtime = CustomerMessageRuntime(agent, WhatsAppChannel(token, phone_number_id, app_secret, api_version), settings.database, audit)
    telegram_runtime = None
    telegram_token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    telegram_secret = os.getenv("TELEGRAM_WEBHOOK_SECRET", "")
    if any([telegram_token, telegram_secret]):
        if not all([telegram_token, telegram_secret]):
            raise RuntimeError("Telegram configuration is incomplete: set TELEGRAM_BOT_TOKEN and TELEGRAM_WEBHOOK_SECRET")
        telegram_runtime = CustomerMessageRuntime(agent, TelegramChannel(telegram_token, telegram_secret), settings.database, audit)
    if runtime is None and telegram_runtime is None:
        raise RuntimeError("Configure WhatsApp or Telegram credentials")
    management_agent = None
    if os.getenv("MANAGEMENT_API_ENABLED", "false").casefold() == "true":
        from management_agent import ManagementAgent, ManagementConfig, ManagementDataProvider
        provider = ManagementDataProvider(ManagementConfig(database=settings.database))
        management_agent = ManagementAgent(provider)
    return create_app(runtime, verify_token, management_agent, settings.management_auth_token, telegram_runtime, telegram_secret)


if __name__ == "__main__":
    application = create_app_from_environment()
    application.run(host=os.getenv("WEBHOOK_HOST", "127.0.0.1"), port=int(os.getenv("WEBHOOK_PORT", "5000")))
