from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.server import create_app
from app.agents.customer_agent import CustomerAgent
from app.audit import AuditLog
from app.channels.whatsapp import WhatsAppChannel
from app.runtime import CustomerMessageRuntime

DATABASE = "/tmp/company-agent-preview.db"
audit = AuditLog(DATABASE)
agent = CustomerAgent([], audit)
channel = WhatsAppChannel("preview-token", "preview-phone", "preview-secret")
runtime = CustomerMessageRuntime(agent, channel, DATABASE, audit)
app = create_app(runtime, "preview-verify")
app.run(host="0.0.0.0", port=5000)
