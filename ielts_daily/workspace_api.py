"""Private n8n bridge. No public port, arbitrary commands, destination overrides or secret responses."""
import hmac
import json
import logging
import os
import threading
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from .ai import AIError, Tutor
from .bot import Bot
from .config import TEHRAN, Settings
from .content import ContentUnavailable, get_lesson
from .delivery import send_lesson
from .formatting import render_messages
from .storage import Store
from .telegram import Telegram, TelegramError

LOG = logging.getLogger(__name__)


class Bridge:
    def __init__(self, settings):
        self.settings = settings
        self.lock = threading.Lock()

    def execute(self, action, payload):
        if not isinstance(payload, dict):
            raise ValueError("Expected JSON object")
        allowed = {"status": set(), "preview": {"date"}, "send": set(), "check-ai": set(),
                   "configure": set(), "test-telegram": set(), "reset-history": set()}
        if action not in allowed or set(payload) - allowed[action]:
            raise ValueError("Unknown action or unexpected input")
        # The API is the sole workspace writer; SQLite connections are never shared between threads.
        with self.lock:
            settings = self.settings
            api = Telegram(settings.token)
            tutor = Tutor(settings.api_key, settings.model, settings.base_url) if settings.api_key else None
            if action == "status":
                return {"timezone": "Asia/Tehran", "model": settings.model,
                        "ai_key_configured": bool(settings.api_key), "delivery_mode": settings.delivery_mode,
                        "listener_health": "not monitored by this API",
                        "date": datetime.now(TEHRAN).date().isoformat()}
            if action == "check-ai":
                if not tutor:
                    raise ValueError("COARENA_API_KEY is not configured")
                tutor.check()
                return {"ok": True, "model": settings.model, "provider_confirmed": True}
            if action == "test-telegram":
                api.send_text(settings.chat_id, "🧪 تست اتصال از محیط مدیریت n8n؛ ارسال پیام برقرار است.")
                return {"ok": True, "telegram_accepted": True}
            store = Store(settings.data_dir)
            try:
                if action == "configure":
                    Bot(settings, api, store, tutor).configure()
                    return {"ok": True, "note": "Menu configured; listener must run separately"}
                if action == "reset-history":
                    store.clear(settings.chat_id)
                    store.set("mode", "chat")
                    store.set("quiz", None)
                    return {"ok": True, "note": "Local conversation history deleted; backups/provider not affected"}
                day = datetime.now(TEHRAN).date()
                if action == "preview" and "date" in payload:
                    day = date.fromisoformat(payload["date"])
                lesson = get_lesson(day, settings.data_dir / "lessons", tutor)
                if action == "preview":
                    sample, analysis = render_messages(lesson)
                    return {"date": lesson["date"], "task": lesson["task"], "topic": lesson["topic"],
                            "source": lesson["source"], "model": settings.model,
                            "sample_html": sample, "analysis_html": analysis, "chart": lesson["chart"],
                            "note": "Preview is cached and reserves the topic; nothing sent to Telegram"}
                result = send_lesson(api, settings.chat_id, lesson, settings.data_dir / "charts", store)
                return {"ok": True, "date": lesson["date"], "task": lesson["task"], **result}
            finally:
                store.db.close()


def handler_for(bridge, token):
    if len(token) < 32:
        raise ValueError("WORKSPACE_API_TOKEN must be a random secret of at least 32 characters")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            # Avoid logging headers, tokens, query strings, user content or raw exceptions.
            pass

        def respond(self, status, body):
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self.respond(405, {"error": "POST only"})

        def do_POST(self):
            supplied = self.headers.get("Authorization", "")
            if not hmac.compare_digest(supplied.encode(), ("Bearer " + token).encode()):
                self.respond(401, {"error": "Unauthorized"})
                return
            path = urlsplit(self.path)
            if path.query or path.fragment or not path.path.startswith("/v1/"):
                self.respond(404, {"error": "Unknown endpoint"})
                return
            if self.headers.get_content_type() != "application/json":
                self.respond(415, {"error": "application/json required"})
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 <= size <= 2048:
                    self.respond(413, {"error": "Request too large"})
                    return
                payload = json.loads(self.rfile.read(size) or b"{}")
                result = bridge.execute(path.path.removeprefix("/v1/"), payload)
                self.respond(200, result)
            except ContentUnavailable:
                self.respond(503, {"error": "Fresh content unavailable; review AI configuration and topic history"})
            except (AIError, TelegramError):
                self.respond(502, {"error": "Provider request failed; check credentials, credit and connectivity"})
            except (ValueError, TypeError):
                self.respond(400, {"error": "Invalid action, input or configuration"})
            except Exception:
                LOG.error("Workspace action failed (details suppressed for privacy)")
                self.respond(500, {"error": "Internal error; inspect server configuration"})

    return Handler


class Server(HTTPServer):
    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(10)
        return connection, address


def main():
    settings = Settings.load()
    if settings.delivery_mode != "actions":
        raise ValueError("Use DAILY_DELIVERY_MODE=actions: only n8n schedules workspace delivery")
    token = Path(os.environ["WORKSPACE_API_TOKEN_FILE"]).read_text().strip()
    host = os.getenv("WORKSPACE_API_HOST", "0.0.0.0")
    if host not in {"0.0.0.0", "127.0.0.1"}:
        raise ValueError("Unsupported workspace API bind address")
    server = Server((host, 8080), handler_for(Bridge(settings), token))
    LOG.info("Private workspace bridge started")
    server.serve_forever()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
