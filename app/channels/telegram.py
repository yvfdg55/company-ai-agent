"""Telegram Bot API adapter for the customer-agent runtime."""
from __future__ import annotations

import hmac
from typing import Any

import requests

from ..models import IncomingMessage


class TelegramChannel:
    """Read text updates and send replies using a Telegram bot.

    Telegram webhook requests are authenticated with the secret token configured
    when Telegram's setWebhook method is called. The bot token is only used for
    outbound Bot API calls and is never included in parsed message data.
    """

    def __init__(self, bot_token: str, webhook_secret: str, api_base: str = "https://api.telegram.org"):
        self.bot_token = bot_token
        self.webhook_secret = webhook_secret
        self.api_base = api_base.rstrip("/")

    def verify_signature(self, raw_body: bytes, signature: str) -> bool:
        """Validate Telegram's X-Telegram-Bot-Api-Secret-Token value."""
        del raw_body  # Telegram authenticates this header, not a body digest.
        return bool(self.webhook_secret) and hmac.compare_digest(self.webhook_secret, signature or "")

    def parse_messages(self, body: dict[str, Any]) -> list[IncomingMessage]:
        message = body.get("message") or body.get("edited_message") or {}
        text = str(message.get("text", "")).strip()
        chat = message.get("chat") or {}
        chat_id = str(chat.get("id", "")).strip()
        message_id = str(message.get("message_id", body.get("update_id", ""))).strip()
        if not text or not chat_id or not message_id:
            return []
        return [IncomingMessage(message_id=f"telegram:{message_id}", phone=chat_id, text=text, channel="telegram")]

    def send_text(self, phone: str, text: str) -> dict[str, Any]:
        if not self.bot_token:
            raise RuntimeError("Telegram bot token is missing")
        response = requests.post(
            f"{self.api_base}/bot{self.bot_token}/sendMessage",
            json={"chat_id": phone, "text": str(text)[:4096]},
            timeout=30,
        )
        response.raise_for_status()
        payload = response.json()
        if not payload.get("ok", False):
            raise RuntimeError("Telegram rejected the message")
        return payload
