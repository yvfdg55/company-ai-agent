"""Runtime bridge between channels and agents."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from .audit import AuditLog
from .channels.whatsapp import WhatsAppChannel
from .models import IncomingMessage


class CustomerMessageRuntime:
    def __init__(self, agent: object, channel: WhatsAppChannel, database: str, audit: AuditLog):
        """Bridge a customer channel to any object exposing ``respond(message)``.

        This permits the central orchestrator to sit between WhatsApp and the
        customer agent while retaining compatibility with the original agent.
        """
        self.agent = agent
        self.channel = channel
        self.database = database
        self.audit = audit
        self._initialize()

    def _initialize(self) -> None:
        with sqlite3.connect(self.database) as db:
            db.execute("CREATE TABLE IF NOT EXISTS processed_messages (message_id TEXT PRIMARY KEY, status TEXT NOT NULL)")
            db.execute("""CREATE TABLE IF NOT EXISTS customers (
                phone TEXT PRIMARY KEY,
                name TEXT NOT NULL DEFAULT '',
                city TEXT NOT NULL DEFAULT '',
                message_count INTEGER NOT NULL DEFAULT 0,
                last_seen TEXT NOT NULL
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                message_id TEXT NOT NULL UNIQUE,
                phone TEXT NOT NULL,
                role TEXT NOT NULL,
                text TEXT NOT NULL,
                created_at TEXT NOT NULL
            )""")
            db.commit()

    def _record_incoming(self, message: IncomingMessage) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with sqlite3.connect(self.database) as db:
            db.execute(
                """INSERT INTO customers(phone, message_count, last_seen)
                   VALUES (?, 1, ?)
                   ON CONFLICT(phone) DO UPDATE SET
                     message_count = customers.message_count + 1,
                     last_seen = excluded.last_seen""",
                (message.phone, now),
            )
            db.execute(
                """INSERT OR IGNORE INTO messages(message_id, phone, role, text, created_at)
                   VALUES (?, ?, 'user', ?, ?)""",
                (message.message_id, message.phone, message.text, now),
            )
            db.commit()

    def _record_outgoing(self, message: IncomingMessage, answer: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with sqlite3.connect(self.database) as db:
            db.execute(
                """INSERT OR IGNORE INTO messages(message_id, phone, role, text, created_at)
                   VALUES (?, ?, 'assistant', ?, ?)""",
                (f"reply:{message.message_id}", message.phone, answer, now),
            )
            db.commit()

    def handle(self, message: IncomingMessage) -> str | None:
        with sqlite3.connect(self.database) as db:
            inserted = db.execute("INSERT OR IGNORE INTO processed_messages (message_id, status) VALUES (?, ?)", (message.message_id, "processing")).rowcount
            if inserted != 1:
                return None
        self._record_incoming(message)
        try:
            answer = self.agent.respond(message)
            self.channel.send_text(message.phone, answer)
            self._record_outgoing(message, answer)
            status = "completed"
            return answer
        finally:
            with sqlite3.connect(self.database) as db:
                db.execute("UPDATE processed_messages SET status=? WHERE message_id=?", (status, message.message_id))
                db.commit()
