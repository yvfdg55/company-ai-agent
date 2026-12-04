"""Flask application for the new customer-agent runtime."""
from __future__ import annotations

import os
import hmac
import sqlite3
import csv
import io
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, render_template, request
import requests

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
        database = getattr(active_runtime, "database", "")
        products = list(getattr(agent, "products", []) or [])
        if database:
            with sqlite3.connect(database) as db:
                db.execute("""CREATE TABLE IF NOT EXISTS dashboard_products (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_name TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT '',
                    price REAL NOT NULL,
                    stock TEXT NOT NULL DEFAULT '',
                    description TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                )""")
                rows = db.execute(
                    "SELECT id, product_name, category, price, stock, description FROM dashboard_products ORDER BY id"
                ).fetchall()
            existing = {(str(item.get("Product Name", item.get("product_name", ""))), str(item.get("Price", item.get("price", "")))) for item in products}
            for row in rows:
                key = (row[1], str(row[3]))
                if key not in existing:
                    products.append({
                        "id": row[0], "Product Name": row[1], "Category": row[2], "Price": row[3],
                        "Stock": row[4], "Description": row[5]
                    })
                    existing.add(key)
                else:
                    for item in products:
                        if (str(item.get("Product Name", item.get("product_name", ""))), str(item.get("Price", item.get("price", "")))) == key:
                            item.setdefault("id", row[0])
                            break
        company_file_exists = Path(os.getenv("EXCEL_FILE", "company.xlsx")).expanduser().exists()
        source = "company_data" if company_file_exists and products else ("database" if products else "none")
        return jsonify({"products": products, "source": source})

    @app.get("/api/dashboard/data-status")
    def dashboard_data_status() -> Any:
        active_runtime = runtime or telegram_runtime
        database = getattr(active_runtime, "database", "")
        agent = getattr(active_runtime, "agent", None)
        products = list(getattr(agent, "products", []) or [])
        company_file = os.getenv("EXCEL_FILE", "company.xlsx")
        api_url = os.getenv("DATA_API_URL", "").strip()
        return jsonify({
            "company_file": {"configured": bool(company_file), "exists": Path(company_file).expanduser().exists(), "records": len(products)},
            "database": {"configured": bool(database), "exists": bool(database and Path(database).expanduser().exists())},
            "json_api": {"configured": bool(api_url), "url": api_url if api_url else "", "records": 0},
        })

    @app.get("/api/dashboard/policies")
    def dashboard_policies() -> Any:
        active_runtime = runtime or telegram_runtime
        database = getattr(active_runtime, "database", "")
        if not database:
            return jsonify({"policies": []})
        with sqlite3.connect(database) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS company_policy_data (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )""")
            db.row_factory = sqlite3.Row
            rows = db.execute("SELECT id, title, content, category, created_at FROM company_policy_data ORDER BY id DESC").fetchall()
        return jsonify({"policies": [dict(row) for row in rows]})

    @app.post("/api/dashboard/policies/import-file")
    def import_dashboard_policy_file() -> Any:
        if management_token and not _management_token_is_valid(management_token):
            return jsonify({"error": "management_authentication_required"}), 401
        upload = request.files.get("file")
        if upload is None or not upload.filename:
            return jsonify({"error": "file_required"}), 400
        if request.content_length and request.content_length > 10 * 1024 * 1024:
            return jsonify({"error": "file_too_large"}), 413
        suffix = Path(upload.filename).suffix.lower()
        try:
            if suffix == ".csv":
                text = io.TextIOWrapper(upload.stream, encoding="utf-8-sig")
                records = list(csv.DictReader(text))
            elif suffix in {".xlsx", ".xlsm"}:
                from openpyxl import load_workbook
                workbook = load_workbook(upload.stream, read_only=True, data_only=True)
                rows = list(workbook.active.iter_rows(values_only=True))
                workbook.close()
                headers = [str(value or "").strip() for value in (rows[0] if rows else [])]
                records = [{headers[i]: row[i] if i < len(row) else "" for i in range(len(headers)) if headers[i]} for row in rows[1:]]
            else:
                return jsonify({"error": "unsupported_file_type", "allowed": [".csv", ".xlsx", ".xlsm"]}), 400
        except (ValueError, UnicodeDecodeError, KeyError) as exc:
            return jsonify({"error": "file_parse_error", "detail": str(exc)}), 400
        active_runtime = runtime or telegram_runtime
        database = getattr(active_runtime, "database", "")
        if not database:
            return jsonify({"error": "database_unavailable"}), 503
        imported = rejected = 0
        with sqlite3.connect(database) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS company_policy_data (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )""")
            for item in records:
                if not isinstance(item, dict):
                    rejected += 1
                    continue
                title = str(item.get("title", item.get("Title", item.get("question", item.get("السؤال", ""))))).strip()
                content = str(item.get("content", item.get("Content", item.get("answer", item.get("الإجابة", ""))))).strip()
                category = str(item.get("category", item.get("Category", item.get("التصنيف", "")))).strip()
                if not title or not content:
                    rejected += 1
                    continue
                db.execute("INSERT INTO company_policy_data(title, content, category, created_at) VALUES (?, ?, ?, ?)", (title, content, category, datetime.now(timezone.utc).isoformat()))
                imported += 1
            db.commit()
        return jsonify({"status": "imported", "filename": upload.filename, "imported": imported, "rejected": rejected}), 201

    @app.get("/api/dashboard/policies/training-status")
    def dashboard_policy_training_status() -> Any:
        active_runtime = runtime or telegram_runtime
        database = getattr(active_runtime, "database", "")
        if not database:
            return jsonify({"status": "unavailable", "records": 0})
        with sqlite3.connect(database) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS policy_training_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                status TEXT NOT NULL,
                records INTEGER NOT NULL DEFAULT 0,
                completed_at TEXT,
                error TEXT
            )""")
            row = db.execute("SELECT status, records, completed_at, error FROM policy_training_runs ORDER BY id DESC LIMIT 1").fetchone()
        return jsonify({"status": row[0], "records": row[1], "completed_at": row[2], "error": row[3]}) if row else jsonify({"status": "not_started", "records": 0})

    @app.post("/api/dashboard/policies/train")
    def train_dashboard_policies() -> Any:
        if management_token and not _management_token_is_valid(management_token):
            return jsonify({"error": "management_authentication_required"}), 401
        active_runtime = runtime or telegram_runtime
        database = getattr(active_runtime, "database", "")
        if not database:
            return jsonify({"error": "database_unavailable"}), 503
        completed_at = datetime.now(timezone.utc).isoformat()
        with sqlite3.connect(database) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS company_policy_data (
                id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
                content TEXT NOT NULL, category TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS policy_training_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT, status TEXT NOT NULL,
                records INTEGER NOT NULL DEFAULT 0, completed_at TEXT, error TEXT
            )""")
            records = int(db.execute("SELECT COUNT(*) FROM company_policy_data").fetchone()[0])
            if records == 0:
                return jsonify({"error": "no_policy_data"}), 400
            db.execute("INSERT INTO policy_training_runs(status, records, completed_at) VALUES (?, ?, ?)", ("completed", records, completed_at))
            db.commit()
        return jsonify({"status": "completed", "records": records, "completed_at": completed_at}), 200

    @app.post("/api/dashboard/products/sync")
    def sync_dashboard_products() -> Any:
        if management_token and not _management_token_is_valid(management_token):
            return jsonify({"error": "management_authentication_required"}), 401
        api_url = os.getenv("DATA_API_URL", "").strip()
        if not api_url:
            return jsonify({"error": "DATA_API_URL_not_configured"}), 400
        headers = {}
        key_env = os.getenv("DATA_API_KEY_ENV", "").strip()
        if key_env and os.getenv(key_env):
            headers["Authorization"] = f"Bearer {os.getenv(key_env)}"
        try:
            response = requests.get(api_url, headers=headers, timeout=int(os.getenv("DATA_API_TIMEOUT", "20")))
            response.raise_for_status()
            payload = response.json()
        except (requests.RequestException, ValueError) as exc:
            return jsonify({"error": "data_api_unavailable", "detail": str(exc)}), 502
        records = payload.get("data", payload.get("records", payload)) if isinstance(payload, dict) else payload
        if not isinstance(records, list):
            return jsonify({"error": "data_api_must_return_array"}), 400
        active_runtime = runtime or telegram_runtime
        agent = getattr(active_runtime, "agent", None)
        database = getattr(active_runtime, "database", "")
        imported = 0
        if database:
            with sqlite3.connect(database) as db:
                db.execute("""CREATE TABLE IF NOT EXISTS dashboard_products (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, product_name TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT '', price REAL NOT NULL,
                    stock TEXT NOT NULL DEFAULT '', description TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
                )""")
                for item in records:
                    if not isinstance(item, dict):
                        continue
                    name = str(item.get("Product Name", item.get("name", item.get("title", "")))).strip()
                    if not name:
                        continue
                    try:
                        price = float(item.get("Price", item.get("price", 0)))
                    except (TypeError, ValueError):
                        continue
                    product = {"Product Name": name, "Category": str(item.get("Category", item.get("category", ""))), "Price": price, "Stock": str(item.get("Stock", item.get("stock", ""))), "Description": str(item.get("Description", item.get("description", "")))}
                    db.execute("INSERT INTO dashboard_products(product_name, category, price, stock, description, created_at) VALUES (?, ?, ?, ?, ?, ?)", (product["Product Name"], product["Category"], product["Price"], product["Stock"], product["Description"], datetime.now(timezone.utc).isoformat()))
                    if hasattr(agent, "products"):
                        agent.products.append(product)
                    imported += 1
                db.commit()
        return jsonify({"status": "synced", "imported": imported}), 200

    @app.post("/api/dashboard/products/import")
    def import_dashboard_products() -> Any:
        if management_token and not _management_token_is_valid(management_token):
            return jsonify({"error": "management_authentication_required"}), 401
        active_runtime = runtime or telegram_runtime
        database = getattr(active_runtime, "database", "")
        if not database:
            return jsonify({"error": "database_unavailable"}), 503
        body = request.get_json(silent=True)
        records = body.get("data", body.get("records", body)) if isinstance(body, dict) else body
        if not isinstance(records, list):
            return jsonify({"error": "expected_json_array"}), 400
        agent = getattr(active_runtime, "agent", None)
        imported = 0
        rejected = 0
        with sqlite3.connect(database) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS dashboard_products (
                id INTEGER PRIMARY KEY AUTOINCREMENT, product_name TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT '', price REAL NOT NULL,
                stock TEXT NOT NULL DEFAULT '', description TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
            )""")
            for item in records:
                if not isinstance(item, dict):
                    rejected += 1
                    continue
                name = str(item.get("Product Name", item.get("name", item.get("title", "")))).strip()
                try:
                    price = float(item.get("Price", item.get("price")))
                except (TypeError, ValueError):
                    rejected += 1
                    continue
                if not name or price < 0:
                    rejected += 1
                    continue
                product = {"Product Name": name, "Category": str(item.get("Category", item.get("category", ""))).strip(), "Price": price, "Stock": str(item.get("Stock", item.get("stock", ""))).strip(), "Description": str(item.get("Description", item.get("description", ""))).strip()}
                db.execute("INSERT INTO dashboard_products(product_name, category, price, stock, description, created_at) VALUES (?, ?, ?, ?, ?, ?)", (product["Product Name"], product["Category"], product["Price"], product["Stock"], product["Description"], datetime.now(timezone.utc).isoformat()))
                if hasattr(agent, "products"):
                    agent.products.append(product)
                imported += 1
            db.commit()
        return jsonify({"status": "imported", "imported": imported, "rejected": rejected}), 201

    @app.post("/api/dashboard/products/import-file")
    def import_dashboard_product_file() -> Any:
        if management_token and not _management_token_is_valid(management_token):
            return jsonify({"error": "management_authentication_required"}), 401
        upload = request.files.get("file")
        if upload is None or not upload.filename:
            return jsonify({"error": "file_required"}), 400
        if request.content_length and request.content_length > 10 * 1024 * 1024:
            return jsonify({"error": "file_too_large"}), 413
        suffix = Path(upload.filename).suffix.lower()
        try:
            if suffix == ".csv":
                text = io.TextIOWrapper(upload.stream, encoding="utf-8-sig")
                records = list(csv.DictReader(text))
            elif suffix in {".xlsx", ".xlsm"}:
                from openpyxl import load_workbook
                workbook = load_workbook(upload.stream, read_only=True, data_only=True)
                rows = list(workbook.active.iter_rows(values_only=True))
                workbook.close()
                headers = [str(value or "").strip() for value in (rows[0] if rows else [])]
                records = [{headers[i]: row[i] if i < len(row) else "" for i in range(len(headers)) if headers[i]} for row in rows[1:]]
            else:
                return jsonify({"error": "unsupported_file_type", "allowed": [".csv", ".xlsx", ".xlsm"]}), 400
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError, KeyError) as exc:
            return jsonify({"error": "file_parse_error", "detail": str(exc)}), 400
        if not isinstance(records, list):
            return jsonify({"error": "file_must_contain_array"}), 400
        active_runtime = runtime or telegram_runtime
        database = getattr(active_runtime, "database", "")
        agent = getattr(active_runtime, "agent", None)
        if not database:
            return jsonify({"error": "database_unavailable"}), 503
        imported = rejected = 0
        with sqlite3.connect(database) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS dashboard_products (
                id INTEGER PRIMARY KEY AUTOINCREMENT, product_name TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT '', price REAL NOT NULL,
                stock TEXT NOT NULL DEFAULT '', description TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
            )""")
            for item in records:
                if not isinstance(item, dict):
                    rejected += 1
                    continue
                name = str(item.get("Product Name", item.get("name", item.get("title", "")))).strip()
                try:
                    price = float(item.get("Price", item.get("price")))
                except (TypeError, ValueError):
                    rejected += 1
                    continue
                if not name or price < 0:
                    rejected += 1
                    continue
                product = {"Product Name": name, "Category": str(item.get("Category", item.get("category", ""))).strip(), "Price": price, "Stock": str(item.get("Stock", item.get("stock", ""))).strip(), "Description": str(item.get("Description", item.get("description", ""))).strip()}
                db.execute("INSERT INTO dashboard_products(product_name, category, price, stock, description, created_at) VALUES (?, ?, ?, ?, ?, ?)", (product["Product Name"], product["Category"], product["Price"], product["Stock"], product["Description"], datetime.now(timezone.utc).isoformat()))
                if hasattr(agent, "products"):
                    agent.products.append(product)
                imported += 1
            db.commit()
        return jsonify({"status": "imported", "filename": upload.filename, "imported": imported, "rejected": rejected}), 201

    @app.delete("/api/dashboard/products/<int:product_id>")
    def delete_dashboard_product(product_id: int) -> Any:
        if management_token and not _management_token_is_valid(management_token):
            return jsonify({"error": "management_authentication_required"}), 401
        active_runtime = runtime or telegram_runtime
        database = getattr(active_runtime, "database", "")
        if not database:
            return jsonify({"error": "database_unavailable"}), 503
        with sqlite3.connect(database) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS dashboard_products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_name TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT '',
                price REAL NOT NULL,
                stock TEXT NOT NULL DEFAULT '',
                description TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )""")
            row = db.execute("SELECT product_name, price FROM dashboard_products WHERE id = ?", (product_id,)).fetchone()
            if row is None:
                return jsonify({"error": "product_not_found"}), 404
            db.execute("DELETE FROM dashboard_products WHERE id = ?", (product_id,))
            db.commit()
        agent = getattr(active_runtime, "agent", None)
        if hasattr(agent, "customer_agent"):
            agent = agent.customer_agent
        if hasattr(agent, "products"):
            agent.products[:] = [item for item in agent.products if not (
                str(item.get("Product Name", item.get("product_name", ""))) == str(row[0])
                and str(item.get("Price", item.get("price", ""))) == str(row[1])
            )]
        return jsonify({"status": "deleted", "product_id": product_id}), 200

    @app.post("/api/dashboard/products")
    def add_dashboard_product() -> Any:
        if management_token and not _management_token_is_valid(management_token):
            return jsonify({"error": "management_authentication_required"}), 401
        active_runtime = runtime or telegram_runtime
        database = getattr(active_runtime, "database", "")
        if not database:
            return jsonify({"error": "database_unavailable"}), 503
        body = request.get_json(silent=True) or {}
        name = str(body.get("product_name", body.get("Product Name", ""))).strip()
        category = str(body.get("category", body.get("Category", ""))).strip()
        description = str(body.get("description", body.get("Description", ""))).strip()
        stock = str(body.get("stock", body.get("Stock", ""))).strip()
        try:
            price = float(body.get("price", body.get("Price")))
        except (TypeError, ValueError):
            return jsonify({"error": "price_must_be_numeric"}), 400
        if not name:
            return jsonify({"error": "product_name_required"}), 400
        if price < 0:
            return jsonify({"error": "price_must_be_non_negative"}), 400
        created_at = datetime.now(timezone.utc).isoformat()
        with sqlite3.connect(database) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS dashboard_products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_name TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT '',
                price REAL NOT NULL,
                stock TEXT NOT NULL DEFAULT '',
                description TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )""")
            db.execute(
                "INSERT INTO dashboard_products(product_name, category, price, stock, description, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (name, category, price, stock, description, created_at),
            )
            db.commit()
        agent = getattr(active_runtime, "agent", None)
        if hasattr(agent, "customer_agent"):
            agent = agent.customer_agent
        if hasattr(agent, "products"):
            agent.products.append({"Product Name": name, "Category": category, "Price": price, "Stock": stock, "Description": description})
        return jsonify({"status": "created", "product": {"Product Name": name, "Category": category, "Price": price, "Stock": stock, "Description": description}}), 201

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
