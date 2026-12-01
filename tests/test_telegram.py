import json

from app.agents.customer_agent import CustomerAgent
from app.audit import AuditLog
from app.channels.telegram import TelegramChannel
from app.models import IncomingMessage
from app.runtime import CustomerMessageRuntime
from app.server import create_app


class FakeTelegramChannel(TelegramChannel):
    def __init__(self):
        super().__init__("token", "secret")
        self.sent = []

    def send_text(self, phone, text):
        self.sent.append((phone, text))
        return {"ok": True}


def test_telegram_channel_verifies_and_parses_text_update():
    channel = TelegramChannel("token", "secret")
    body = {"update_id": 7, "message": {"message_id": 11, "chat": {"id": 12345}, "text": "مرحبا"}}
    assert channel.verify_signature(b"ignored", "secret")
    messages = channel.parse_messages(body)
    assert messages == [IncomingMessage("telegram:11", "12345", "مرحبا", "telegram")]
    assert channel.parse_messages({"update_id": 8, "message": {"message_id": 12, "chat": {"id": 1}}}) == []


def test_telegram_webhook_replies_and_deduplicates(tmp_path):
    database = str(tmp_path / "telegram.db")
    audit = AuditLog(database)
    channel = FakeTelegramChannel()
    runtime = CustomerMessageRuntime(CustomerAgent([], audit), channel, database, audit)
    app = create_app(None, "", telegram_runtime=runtime, telegram_secret="secret")
    client = app.test_client()
    body = {"update_id": 7, "message": {"message_id": 11, "chat": {"id": 12345}, "text": "مرحبا"}}
    raw = json.dumps(body, ensure_ascii=False).encode()
    headers = {"Content-Type": "application/json", "X-Telegram-Bot-Api-Secret-Token": "secret"}
    response = client.post("/telegram/webhook", data=raw, headers=headers)
    assert response.status_code == 200
    assert response.json["handled"] == 1
    duplicate = client.post("/telegram/webhook", data=raw, headers=headers)
    assert duplicate.json["duplicates"] == 1
    assert len(channel.sent) == 1


def test_telegram_webhook_rejects_wrong_secret(tmp_path):
    database = str(tmp_path / "telegram-auth.db")
    audit = AuditLog(database)
    runtime = CustomerMessageRuntime(CustomerAgent([], audit), FakeTelegramChannel(), database, audit)
    client = create_app(None, "", telegram_runtime=runtime, telegram_secret="secret").test_client()
    response = client.post("/telegram/webhook", data=b"{}", headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"})
    assert response.status_code == 401
