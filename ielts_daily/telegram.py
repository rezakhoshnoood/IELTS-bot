"""Small Bot API client. Errors deliberately never contain URLs, tokens or response bodies."""
import time
from pathlib import Path

import requests

from .formatting import check_message


class TelegramError(RuntimeError):
    pass


def split_text(text, limit=3900):
    # Telegram limits are measured conservatively in UTF-16 units (emoji use two).
    if limit < 2:
        raise ValueError("limit must be at least 2")
    parts, current, size = [], [], 0
    for char in text:
        units = len(char.encode("utf-16-le")) // 2
        if size + units > limit:
            parts.append("".join(current))
            current, size = [], 0
        current.append(char)
        size += units
    if current:
        parts.append("".join(current))
    return parts


class Telegram:
    def __init__(self, token, session=None):
        self._base = f"https://api.telegram.org/bot{token}/"
        self.session = session or requests.Session()

    def call(self, method, payload=None, files=None, timeout=40):
        for attempt in range(3):
            try:
                kwargs = {"data" if files else "json": payload or {}}
                response = self.session.post(self._base + method, files=files,
                                             timeout=(10, timeout), **kwargs)
                body = response.json()
            except (requests.RequestException, ValueError):
                # A send may already have succeeded. Do not blindly retry ambiguous sends.
                raise TelegramError(f"Telegram {method}: network or invalid-response error") from None
            if body.get("ok"):
                return body.get("result")
            code = body.get("error_code", response.status_code)
            if code == 429 and attempt < 2:
                delay = min(max(int(body.get("parameters", {}).get("retry_after", 1)), 1), 60)
                time.sleep(delay)
                if files:
                    for file in files.values():
                        file.seek(0)
                continue
            raise TelegramError(f"Telegram {method} failed (code {code})")
        raise TelegramError(f"Telegram {method}: retry limit")

    def send_text(self, chat_id, text, keyboard=None):
        for part in split_text(text):
            payload = {"chat_id": chat_id, "text": part}
            if keyboard:
                payload["reply_markup"] = keyboard
            self.call("sendMessage", payload)

    def send_html(self, chat_id, html):
        # Do not split HTML tags or separate a writing question from its answer.
        check_message(html)
        return self.call("sendMessage", {"chat_id": chat_id, "text": html, "parse_mode": "HTML"})

    def send_photo(self, chat_id, path, caption):
        with Path(path).open("rb") as photo:
            self.call("sendPhoto", {"chat_id": chat_id, "caption": caption}, files={"photo": photo})
